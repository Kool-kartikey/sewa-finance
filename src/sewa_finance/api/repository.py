"""Storage repository protocol, in-memory implementation, and Firestore adapter."""

from __future__ import annotations

import hashlib
import threading
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Protocol

from sewa_finance.domain.models import (
    BalanceSnapshot,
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

    def get_budget_period(self, uid: str, currency: str | None = None) -> BudgetPeriod | None: ...
    def list_budget_periods(self, uid: str) -> list[BudgetPeriod]: ...
    def save_budget_period(self, period: BudgetPeriod) -> None: ...

    def list_transactions(self, uid: str) -> list[Transaction]: ...
    def get_transaction(self, uid: str, tx_id: str) -> Transaction | None: ...
    def save_transaction(self, tx: Transaction) -> None: ...
    def create_transaction_atomic(self, tx: Transaction) -> tuple[str, str]: ...
    def find_tx_owner(self, tx_id: str) -> str | None: ...

    def list_obligations(self, uid: str) -> list[Obligation]: ...
    def get_obligation(self, uid: str, ob_id: str) -> Obligation | None: ...
    def save_obligation(self, ob: Obligation) -> None: ...

    def get_balance_snapshot(self, uid: str, currency: str | None = None) -> BalanceSnapshot | None: ...
    def save_balance_snapshot(self, snapshot: BalanceSnapshot) -> None: ...

    def get_category_overrides(self, uid: str) -> dict[str, str]: ...
    def save_category_override(self, uid: str, pattern: str, category_id: str) -> None: ...

    def list_confirmed_zero_dates(self, uid: str) -> set[date]: ...
    def add_confirmed_zero_date(self, uid: str, day: date) -> None: ...

    def get_consent(self, uid: str) -> dict[str, Any] | None: ...
    def save_consent(self, uid: str, record: dict[str, Any]) -> None: ...

    def append_audit_log(self, entry: dict[str, Any]) -> None: ...
    def list_audit_logs(self, uid: str | None = None) -> list[dict[str, Any]]: ...

    def delete_user_data(self, uid: str) -> None: ...


def _tx_equivalent(existing: Transaction, incoming: Transaction) -> bool:
    """Return True if two transaction payloads represent the same ledger event."""
    return (
        existing.uid == incoming.uid
        and existing.tx_type == incoming.tx_type
        and existing.status == incoming.status
        and existing.amount_minor == incoming.amount_minor
        and existing.currency == incoming.currency
        and existing.effective_at == incoming.effective_at
        and existing.essential_flag == incoming.essential_flag
        and existing.linked_ref_id == incoming.linked_ref_id
    )


def _idempotency_doc_id(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


class InMemorySewaRepository:
    """Thread-safe in-memory repository for unit tests and local dev."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._users: dict[str, UserProfile] = {}
        self._periods: dict[str, BudgetPeriod] = {}
        self._periods_by_currency: dict[str, dict[str, BudgetPeriod]] = {}
        self._transactions: dict[str, dict[str, Transaction]] = {}
        self._idempotency: dict[str, dict[str, str]] = {}
        self._tx_owner: dict[str, str] = {}
        self._obligations: dict[str, dict[str, Obligation]] = {}
        self._snapshots: dict[str, BalanceSnapshot] = {}
        self._snapshots_by_currency: dict[str, dict[str, BalanceSnapshot]] = {}
        self._confirmed_zero_dates: dict[str, set[date]] = {}
        self._category_overrides: dict[str, dict[str, str]] = {}
        self._consents: dict[str, dict[str, Any]] = {}
        self._audit_logs: list[dict[str, Any]] = []

    def get_user(self, uid: str) -> UserProfile | None:
        with self._lock:
            return self._users.get(uid)

    def save_user(self, profile: UserProfile) -> None:
        with self._lock:
            self._users[profile.uid] = profile

    def get_budget_period(self, uid: str, currency: str | None = None) -> BudgetPeriod | None:
        with self._lock:
            if currency is not None:
                return self._periods_by_currency.get(uid, {}).get(currency.upper())
            return self._periods.get(uid)

    def list_budget_periods(self, uid: str) -> list[BudgetPeriod]:
        with self._lock:
            return list(self._periods_by_currency.get(uid, {}).values())

    def save_budget_period(self, period: BudgetPeriod) -> None:
        with self._lock:
            self._periods[period.uid] = period
            self._periods_by_currency.setdefault(period.uid, {})[period.currency] = period

    def list_transactions(self, uid: str) -> list[Transaction]:
        with self._lock:
            return list(self._transactions.get(uid, {}).values())

    def get_transaction(self, uid: str, tx_id: str) -> Transaction | None:
        with self._lock:
            return self._transactions.get(uid, {}).get(tx_id)

    def save_transaction(self, tx: Transaction) -> None:
        with self._lock:
            self._transactions.setdefault(tx.uid, {})[tx.transaction_id] = tx
            self._tx_owner[tx.transaction_id] = tx.uid
            if tx.idempotency_key is not None:
                self._idempotency.setdefault(tx.uid, {})[tx.idempotency_key] = tx.transaction_id

    def create_transaction_atomic(self, tx: Transaction) -> tuple[str, str]:
        with self._lock:
            owner = self._tx_owner.get(tx.transaction_id)
            if owner is not None and owner != tx.uid:
                return "forbidden", tx.transaction_id

            user_txs = self._transactions.setdefault(tx.uid, {})
            user_idem = self._idempotency.setdefault(tx.uid, {})

            if tx.idempotency_key is not None and tx.idempotency_key in user_idem:
                existing_id = user_idem[tx.idempotency_key]
                existing = user_txs.get(existing_id)
                if existing is not None and _tx_equivalent(existing, tx):
                    return "deduplicated", existing_id
                return "conflict", existing_id

            if tx.transaction_id in user_txs:
                existing = user_txs[tx.transaction_id]
                if _tx_equivalent(existing, tx):
                    return "deduplicated", existing.transaction_id
                return "conflict", existing.transaction_id

            user_txs[tx.transaction_id] = tx
            self._tx_owner[tx.transaction_id] = tx.uid
            if tx.idempotency_key is not None:
                user_idem[tx.idempotency_key] = tx.transaction_id
            return "created", tx.transaction_id

    def find_tx_owner(self, tx_id: str) -> str | None:
        with self._lock:
            return self._tx_owner.get(tx_id)

    def list_obligations(self, uid: str) -> list[Obligation]:
        with self._lock:
            return list(self._obligations.get(uid, {}).values())

    def get_obligation(self, uid: str, ob_id: str) -> Obligation | None:
        with self._lock:
            return self._obligations.get(uid, {}).get(ob_id)

    def save_obligation(self, ob: Obligation) -> None:
        with self._lock:
            self._obligations.setdefault(ob.uid, {})[ob.obligation_id] = ob

    def get_balance_snapshot(self, uid: str, currency: str | None = None) -> BalanceSnapshot | None:
        with self._lock:
            if currency is not None:
                return self._snapshots_by_currency.get(uid, {}).get(currency.upper())
            return self._snapshots.get(uid)

    def save_balance_snapshot(self, snapshot: BalanceSnapshot) -> None:
        with self._lock:
            self._snapshots[snapshot.uid] = snapshot
            self._snapshots_by_currency.setdefault(snapshot.uid, {})[snapshot.currency] = snapshot

    def get_category_overrides(self, uid: str) -> dict[str, str]:
        with self._lock:
            return dict(self._category_overrides.get(uid, {}))

    def save_category_override(self, uid: str, pattern: str, category_id: str) -> None:
        with self._lock:
            self._category_overrides.setdefault(uid, {})[pattern] = category_id

    def list_confirmed_zero_dates(self, uid: str) -> set[date]:
        with self._lock:
            return set(self._confirmed_zero_dates.get(uid, set()))

    def add_confirmed_zero_date(self, uid: str, day: date) -> None:
        with self._lock:
            self._confirmed_zero_dates.setdefault(uid, set()).add(day)

    def get_consent(self, uid: str) -> dict[str, Any] | None:
        with self._lock:
            return self._consents.get(uid)

    def save_consent(self, uid: str, record: dict[str, Any]) -> None:
        with self._lock:
            self._consents[uid] = dict(record)

    def append_audit_log(self, entry: dict[str, Any]) -> None:
        with self._lock:
            self._audit_logs.append(dict(entry))

    def list_audit_logs(self, uid: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if uid is None:
                return list(self._audit_logs)
            return [e for e in self._audit_logs if e.get("uid") == uid]

    def delete_user_data(self, uid: str) -> None:
        with self._lock:
            self._users.pop(uid, None)
            self._periods.pop(uid, None)
            self._periods_by_currency.pop(uid, None)
            txs = self._transactions.pop(uid, {})
            for tx_id in txs:
                self._tx_owner.pop(tx_id, None)
            self._idempotency.pop(uid, None)
            self._obligations.pop(uid, None)
            self._snapshots.pop(uid, None)
            self._snapshots_by_currency.pop(uid, None)
            self._confirmed_zero_dates.pop(uid, None)
            self._category_overrides.pop(uid, None)
            self._consents.pop(uid, None)
            self._audit_logs = [e for e in self._audit_logs if e.get("uid") != uid]


class FirestoreSewaRepository:
    """Cloud Firestore repository matching firestore.rules paths and exact minor-unit types.

    Accepts an optional pre-initialized Firestore client (for testing) or lazily
    initializes ``firebase_admin.firestore.client()``.
    """

    def __init__(self, client: Any | None = None) -> None:
        if client is not None:
            self._db = client
        else:  # pragma: no cover - requires live GCP/Firebase credentials
            from firebase_admin import firestore  # type: ignore[import-untyped]

            from sewa_finance.api.firebase_init import ensure_firebase_app

            ensure_firebase_app()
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

    @staticmethod
    def _doc_to_period(d: dict[str, Any]) -> BudgetPeriod:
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
            savings_rate_override_confirmed=bool(d.get("savings_rate_override_confirmed", False)),
        )

    def get_budget_period(self, uid: str, currency: str | None = None) -> BudgetPeriod | None:
        col = self._user_doc(uid).collection("budget_periods")
        if currency is not None:
            curr = currency.upper()
            snap = col.document(curr).get()
            if snap.exists:
                return self._doc_to_period(snap.to_dict() or {})
            cur_snap = col.document("current").get()
            if cur_snap.exists:
                period = self._doc_to_period(cur_snap.to_dict() or {})
                if period.currency == curr:
                    return period
            return None
        snap = col.document("current").get()
        if not snap.exists:
            return None
        return self._doc_to_period(snap.to_dict() or {})

    def list_budget_periods(self, uid: str) -> list[BudgetPeriod]:
        snaps = self._user_doc(uid).collection("budget_periods").stream()
        by_curr: dict[str, BudgetPeriod] = {}
        for s in snaps:
            d = s.to_dict() or {}
            if not d:
                continue
            p = self._doc_to_period(d)
            by_curr[p.currency] = p
        return list(by_curr.values())

    def save_budget_period(self, period: BudgetPeriod) -> None:
        payload: dict[str, Any] = {
            "uid": period.uid,
            "period_start": period.period_start.isoformat(),
            "period_end": period.period_end.isoformat(),
            "initial_declared_income_minor": int(period.initial_declared_income_minor),
            "currency": period.currency,
            "opening_allocated_minor": int(period.opening_allocated_minor),
            "savings_rate": str(period.savings_rate),
            "savings_rate_override_confirmed": bool(period.savings_rate_override_confirmed),
            "emergency_reserve_minor": int(period.emergency_reserve_minor),
            "state_version": int(period.state_version),
        }
        if period.future_variable_essentials_minor is not None:
            payload["future_variable_essentials_minor"] = int(period.future_variable_essentials_minor)
        col = self._user_doc(period.uid).collection("budget_periods")
        col.document(period.currency).set(payload)
        col.document("current").set(payload)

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

    def _tx_to_payload(self, tx: Transaction) -> dict[str, Any]:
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
        return payload

    def save_transaction(self, tx: Transaction) -> None:
        self._user_doc(tx.uid).collection("transactions").document(tx.transaction_id).set(
            self._tx_to_payload(tx)
        )

    def create_transaction_atomic(self, tx: Transaction) -> tuple[str, str]:
        user_ref = self._user_doc(tx.uid)
        tx_ref = user_ref.collection("transactions").document(tx.transaction_id)
        idem_ref = (
            user_ref.collection("idempotency").document(_idempotency_doc_id(tx.idempotency_key))
            if tx.idempotency_key is not None
            else None
        )
        payload = self._tx_to_payload(tx)

        def _apply(transaction: Any | None) -> tuple[str, str]:
            if idem_ref is not None:
                idem_snap = idem_ref.get(transaction=transaction) if transaction is not None else idem_ref.get()
                if idem_snap.exists:
                    existing_id = str((idem_snap.to_dict() or {}).get("transaction_id", ""))
                    if existing_id:
                        existing_ref = user_ref.collection("transactions").document(existing_id)
                        existing_snap = (
                            existing_ref.get(transaction=transaction)
                            if transaction is not None
                            else existing_ref.get()
                        )
                        if existing_snap.exists:
                            existing = self._doc_to_tx(existing_snap.to_dict() or {})
                            if _tx_equivalent(existing, tx):
                                return "deduplicated", existing_id
                            return "conflict", existing_id

            tx_snap = tx_ref.get(transaction=transaction) if transaction is not None else tx_ref.get()
            if tx_snap.exists:
                existing = self._doc_to_tx(tx_snap.to_dict() or {})
                if _tx_equivalent(existing, tx):
                    return "deduplicated", existing.transaction_id
                return "conflict", existing.transaction_id

            if transaction is not None:
                transaction.set(tx_ref, payload)
                if idem_ref is not None:
                    transaction.set(idem_ref, {"transaction_id": tx.transaction_id})
            else:
                tx_ref.set(payload)
                if idem_ref is not None:
                    idem_ref.set({"transaction_id": tx.transaction_id})
            return "created", tx.transaction_id

        if hasattr(self._db, "transaction"):  # pragma: no cover - live Firestore transactional path
            from firebase_admin import firestore  # type: ignore[import-untyped]

            fb_tx = self._db.transaction()

            @firestore.transactional
            def _run(transaction: Any) -> tuple[str, str]:
                return _apply(transaction)

            return _run(fb_tx)

        return _apply(None)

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
                    linked_transaction_id=d.get("linked_transaction_id"),
                    description=str(d.get("description", "")),
                )
            )
        return out

    def get_obligation(self, uid: str, ob_id: str) -> Obligation | None:
        snap = self._user_doc(uid).collection("obligations").document(ob_id).get()
        if not snap.exists:
            return None
        d = snap.to_dict() or {}
        return Obligation(
            obligation_id=str(d["obligation_id"]),
            uid=str(d["uid"]),
            due_date=date.fromisoformat(str(d["due_date"])),
            amount_minor=int(d["amount_minor"]),
            currency=str(d["currency"]),
            status=ObligationStatus(d["status"]),
            linked_transaction_id=d.get("linked_transaction_id"),
            description=str(d.get("description", "")),
        )

    def save_obligation(self, ob: Obligation) -> None:
        payload: dict[str, Any] = {
            "obligation_id": ob.obligation_id,
            "uid": ob.uid,
            "due_date": ob.due_date.isoformat(),
            "amount_minor": int(ob.amount_minor),
            "currency": ob.currency,
            "status": ob.status.value,
            "description": ob.description[:500],
        }
        if ob.linked_transaction_id is not None:
            payload["linked_transaction_id"] = ob.linked_transaction_id
        self._user_doc(ob.uid).collection("obligations").document(ob.obligation_id).set(payload)

    def get_balance_snapshot(self, uid: str, currency: str | None = None) -> BalanceSnapshot | None:
        col = self._user_doc(uid).collection("balance_snapshots")
        if currency is not None:
            curr = currency.upper()
            snap = col.document(curr).get()
            if snap.exists:
                d = snap.to_dict() or {}
                return BalanceSnapshot(
                    uid=str(d["uid"]),
                    as_of=datetime.fromisoformat(str(d["as_of"])),
                    total_allocated_cash_minor=int(d["total_allocated_cash_minor"]),
                    earmarked_savings_minor=int(d["earmarked_savings_minor"]),
                    currency=str(d["currency"]),
                )
        snap = col.document("current").get()
        if not snap.exists:
            return None
        d = snap.to_dict() or {}
        if currency is not None and str(d.get("currency", "")).upper() != currency.upper():
            return None
        return BalanceSnapshot(
            uid=str(d["uid"]),
            as_of=datetime.fromisoformat(str(d["as_of"])),
            total_allocated_cash_minor=int(d["total_allocated_cash_minor"]),
            earmarked_savings_minor=int(d["earmarked_savings_minor"]),
            currency=str(d["currency"]),
        )

    def save_balance_snapshot(self, snapshot: BalanceSnapshot) -> None:
        payload = {
            "uid": snapshot.uid,
            "as_of": snapshot.as_of.isoformat(),
            "total_allocated_cash_minor": int(snapshot.total_allocated_cash_minor),
            "earmarked_savings_minor": int(snapshot.earmarked_savings_minor),
            "currency": snapshot.currency,
        }
        col = self._user_doc(snapshot.uid).collection("balance_snapshots")
        col.document(snapshot.currency).set(payload)
        col.document("current").set(payload)

    def get_category_overrides(self, uid: str) -> dict[str, str]:
        snaps = self._user_doc(uid).collection("category_overrides").stream()
        out: dict[str, str] = {}
        for s in snaps:
            d = s.to_dict() or {}
            pat = d.get("pattern")
            cat = d.get("category_id")
            if pat and cat:
                out[str(pat)] = str(cat)
        return out

    def save_category_override(self, uid: str, pattern: str, category_id: str) -> None:
        doc_id = hashlib.sha256(pattern.encode("utf-8")).hexdigest()
        self._user_doc(uid).collection("category_overrides").document(doc_id).set(
            {"uid": uid, "pattern": pattern, "category_id": category_id}
        )

    def list_confirmed_zero_dates(self, uid: str) -> set[date]:
        snaps = self._user_doc(uid).collection("confirmed_zero_dates").stream()
        out: set[date] = set()
        for s in snaps:
            d = s.to_dict() or {}
            raw = d.get("day")
            if raw:
                out.add(date.fromisoformat(str(raw)))
        return out

    def add_confirmed_zero_date(self, uid: str, day: date) -> None:
        iso = day.isoformat()
        self._user_doc(uid).collection("confirmed_zero_dates").document(iso).set(
            {"uid": uid, "day": iso}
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
        for sub in (
            "budget_periods",
            "transactions",
            "obligations",
            "balance_snapshots",
            "category_overrides",
            "confirmed_zero_dates",
            "consents",
            "recommendations",
            "audit_logs",
            "idempotency",
        ):
            for snap in user_ref.collection(sub).stream():
                snap.reference.delete()
        user_ref.delete()
