"""Storage repository protocol, in-memory implementation, and Firestore adapter."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Protocol

from sewa_finance.domain.models import (
    BudgetPeriod,
    Obligation,
    ObligationStatus,
    RegionSupportStatus,
    Transaction,
    TransactionStatus,
    TransactionType,
    UserProfile,
)


class SewaRepository(Protocol):
    """Persistence contract for SewaApiService (per-user isolated)."""

    def get_user(self, uid: str) -> UserProfile | None: ...
    def save_user(self, profile: UserProfile) -> None: ...

    def get_budget_period(self, uid: str) -> BudgetPeriod | None: ...
    def save_budget_period(self, period: BudgetPeriod) -> None: ...

    def list_transactions(self, uid: str) -> list[Transaction]: ...
    def get_transaction(self, uid: str, tx_id: str) -> Transaction | None: ...
    def save_transaction(self, tx: Transaction) -> None: ...
    def find_tx_owner(self, tx_id: str) -> str | None: ...

    def list_obligations(self, uid: str) -> list[Obligation]: ...
    def save_obligation(self, ob: Obligation) -> None: ...

    def get_consent(self, uid: str) -> dict[str, Any] | None: ...
    def save_consent(self, uid: str, record: dict[str, Any]) -> None: ...

    def append_audit_log(self, entry: dict[str, Any]) -> None: ...
    def list_audit_logs(self, uid: str | None = None) -> list[dict[str, Any]]: ...

    def delete_user_data(self, uid: str) -> None: ...


class InMemorySewaRepository:
    """Thread-safe-ready in-memory repository for unit tests and local dev."""

    def __init__(self) -> None:
        self._users: dict[str, UserProfile] = {}
        self._periods: dict[str, BudgetPeriod] = {}
        self._transactions: dict[str, dict[str, Transaction]] = {}
        self._tx_owner: dict[str, str] = {}
        self._obligations: dict[str, dict[str, Obligation]] = {}
        self._consents: dict[str, dict[str, Any]] = {}
        self._audit_logs: list[dict[str, Any]] = []

    def get_user(self, uid: str) -> UserProfile | None:
        return self._users.get(uid)

    def save_user(self, profile: UserProfile) -> None:
        self._users[profile.uid] = profile

    def get_budget_period(self, uid: str) -> BudgetPeriod | None:
        return self._periods.get(uid)

    def save_budget_period(self, period: BudgetPeriod) -> None:
        self._periods[period.uid] = period

    def list_transactions(self, uid: str) -> list[Transaction]:
        return list(self._transactions.get(uid, {}).values())

    def get_transaction(self, uid: str, tx_id: str) -> Transaction | None:
        return self._transactions.get(uid, {}).get(tx_id)

    def save_transaction(self, tx: Transaction) -> None:
        self._transactions.setdefault(tx.uid, {})[tx.transaction_id] = tx
        self._tx_owner[tx.transaction_id] = tx.uid

    def find_tx_owner(self, tx_id: str) -> str | None:
        return self._tx_owner.get(tx_id)

    def list_obligations(self, uid: str) -> list[Obligation]:
        return list(self._obligations.get(uid, {}).values())

    def save_obligation(self, ob: Obligation) -> None:
        self._obligations.setdefault(ob.uid, {})[ob.obligation_id] = ob

    def get_consent(self, uid: str) -> dict[str, Any] | None:
        return self._consents.get(uid)

    def save_consent(self, uid: str, record: dict[str, Any]) -> None:
        self._consents[uid] = dict(record)

    def append_audit_log(self, entry: dict[str, Any]) -> None:
        self._audit_logs.append(dict(entry))

    def list_audit_logs(self, uid: str | None = None) -> list[dict[str, Any]]:
        if uid is None:
            return list(self._audit_logs)
        return [e for e in self._audit_logs if e.get("uid") == uid]

    def delete_user_data(self, uid: str) -> None:
        self._users.pop(uid, None)
        self._periods.pop(uid, None)
        txs = self._transactions.pop(uid, {})
        for tx_id in txs:
            self._tx_owner.pop(tx_id, None)
        self._obligations.pop(uid, None)
        self._consents.pop(uid, None)


class FirestoreSewaRepository:
    """Cloud Firestore repository matching firestore.rules paths and exact minor-unit types.

    Accepts an optional pre-initialized Firestore client (for testing) or lazily
    initializes ``firebase_admin.firestore.client()``.
    """

    def __init__(self, client: Any | None = None) -> None:
        if client is not None:
            self._db = client
        else:  # pragma: no cover - requires live GCP/Firebase credentials
            import firebase_admin  # type: ignore[import-untyped]
            from firebase_admin import firestore  # type: ignore[import-untyped]

            if not firebase_admin._apps:
                firebase_admin.initialize_app()
            self._db = firestore.client()

    def _user_doc(self, uid: str) -> Any:
        return self._db.collection("users").document(uid)

    def get_user(self, uid: str) -> UserProfile | None:
        snap = self._user_doc(uid).get()
        if not snap.exists:
            return None
        d = snap.to_dict() or {}
        return UserProfile(
            uid=str(d["uid"]),
            country=str(d["country"]),
            locale=str(d.get("locale", "en-IN")),
            currency=str(d["currency"]),
            timezone=str(d["timezone"]),
            region_support_status=RegionSupportStatus(d.get("region_support_status", "baseline_only")),
        )

    def save_user(self, profile: UserProfile) -> None:
        self._user_doc(profile.uid).set(
            {
                "uid": profile.uid,
                "country": profile.country,
                "locale": profile.locale,
                "currency": profile.currency,
                "timezone": profile.timezone,
                "region_support_status": profile.region_support_status.value,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        )

    def get_budget_period(self, uid: str) -> BudgetPeriod | None:
        snap = self._user_doc(uid).collection("budget_periods").document("current").get()
        if not snap.exists:
            return None
        d = snap.to_dict() or {}
        fve = d.get("future_variable_essentials_minor")
        return BudgetPeriod(
            uid=str(d["uid"]),
            period_start=date.fromisoformat(str(d["period_start"])),
            period_end=date.fromisoformat(str(d["period_end"])),
            initial_declared_income_minor=int(d["initial_declared_income_minor"]),
            currency=str(d["currency"]),
            opening_allocated_minor=int(d.get("opening_allocated_minor", 0)),
            savings_rate=Decimal(str(d.get("savings_rate", "0.20"))),
            emergency_reserve_minor=int(d.get("emergency_reserve_minor", 0)),
            future_variable_essentials_minor=None if fve is None else int(fve),
            state_version=int(d.get("state_version", 1)),
        )

    def save_budget_period(self, period: BudgetPeriod) -> None:
        payload: dict[str, Any] = {
            "uid": period.uid,
            "period_start": period.period_start.isoformat(),
            "period_end": period.period_end.isoformat(),
            "initial_declared_income_minor": int(period.initial_declared_income_minor),
            "currency": period.currency,
            "opening_allocated_minor": int(period.opening_allocated_minor),
            "savings_rate": str(period.savings_rate),
            "emergency_reserve_minor": int(period.emergency_reserve_minor),
            "state_version": int(period.state_version),
        }
        if period.future_variable_essentials_minor is not None:
            payload["future_variable_essentials_minor"] = int(period.future_variable_essentials_minor)
        self._user_doc(period.uid).collection("budget_periods").document("current").set(payload)

    @staticmethod
    def _doc_to_tx(d: dict[str, Any]) -> Transaction:
        return Transaction(
            transaction_id=str(d["transaction_id"]),
            uid=str(d["uid"]),
            effective_at=datetime.fromisoformat(str(d["effective_at"])),
            recorded_at=datetime.fromisoformat(str(d["recorded_at"])),
            tx_type=TransactionType(d["tx_type"]),
            status=TransactionStatus(d["status"]),
            amount_minor=int(d["amount_minor"]),
            currency=str(d["currency"]),
            category_id=str(d["category_id"]),
            essential_flag=bool(d["essential_flag"]),
            linked_ref_id=d.get("linked_ref_id"),
            idempotency_key=d.get("idempotency_key"),
            description=str(d.get("description", "")),
        )

    def list_transactions(self, uid: str) -> list[Transaction]:
        snaps = self._user_doc(uid).collection("transactions").stream()
        return [self._doc_to_tx(s.to_dict() or {}) for s in snaps]

    def get_transaction(self, uid: str, tx_id: str) -> Transaction | None:
        snap = self._user_doc(uid).collection("transactions").document(tx_id).get()
        if not snap.exists:
            return None
        return self._doc_to_tx(snap.to_dict() or {})

    def save_transaction(self, tx: Transaction) -> None:
        payload: dict[str, Any] = {
            "transaction_id": tx.transaction_id,
            "uid": tx.uid,
            "effective_at": tx.effective_at.isoformat(),
            "recorded_at": tx.recorded_at.isoformat(),
            "tx_type": tx.tx_type.value,
            "status": tx.status.value,
            "amount_minor": int(tx.amount_minor),
            "currency": tx.currency,
            "category_id": tx.category_id,
            "essential_flag": bool(tx.essential_flag),
            "description": tx.description[:500],
        }
        if tx.linked_ref_id is not None:
            payload["linked_ref_id"] = tx.linked_ref_id
        if tx.idempotency_key is not None:
            payload["idempotency_key"] = tx.idempotency_key
        self._user_doc(tx.uid).collection("transactions").document(tx.transaction_id).set(payload)

    def find_tx_owner(self, tx_id: str) -> str | None:
        # Transactions live under /users/{uid}/transactions/{txId}; user-scoped paths prevent cross-user access.
        return None

    def list_obligations(self, uid: str) -> list[Obligation]:
        snaps = self._user_doc(uid).collection("obligations").stream()
        out: list[Obligation] = []
        for s in snaps:
            d = s.to_dict() or {}
            out.append(
                Obligation(
                    obligation_id=str(d["obligation_id"]),
                    uid=str(d["uid"]),
                    due_date=date.fromisoformat(str(d["due_date"])),
                    amount_minor=int(d["amount_minor"]),
                    currency=str(d["currency"]),
                    status=ObligationStatus(d["status"]),
                    description=str(d.get("description", "")),
                )
            )
        return out

    def save_obligation(self, ob: Obligation) -> None:
        self._user_doc(ob.uid).collection("obligations").document(ob.obligation_id).set(
            {
                "obligation_id": ob.obligation_id,
                "uid": ob.uid,
                "due_date": ob.due_date.isoformat(),
                "amount_minor": int(ob.amount_minor),
                "currency": ob.currency,
                "status": ob.status.value,
                "description": ob.description[:500],
            }
        )

    def get_consent(self, uid: str) -> dict[str, Any] | None:
        snap = self._user_doc(uid).collection("consents").document("current").get()
        return snap.to_dict() if snap.exists else None

    def save_consent(self, uid: str, record: dict[str, Any]) -> None:
        self._user_doc(uid).collection("consents").document("current").set(dict(record))

    def append_audit_log(self, entry: dict[str, Any]) -> None:
        uid = str(entry["uid"])
        self._user_doc(uid).collection("audit_logs").document().set(dict(entry))

    def list_audit_logs(self, uid: str | None = None) -> list[dict[str, Any]]:
        if uid is None:
            return []
        return [s.to_dict() or {} for s in self._user_doc(uid).collection("audit_logs").stream()]

    def delete_user_data(self, uid: str) -> None:
        user_ref = self._user_doc(uid)
        for sub in ("budget_periods", "transactions", "obligations", "consents", "recommendations", "audit_logs"):
            for snap in user_ref.collection(sub).stream():
                snap.reference.delete()
        user_ref.delete()
