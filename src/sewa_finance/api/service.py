"""Framework-independent /v1 API service with strict ownership & privacy controls."""

from __future__ import annotations

import csv
import io
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Callable, Protocol
from zoneinfo import ZoneInfo

from sewa_finance.api.repository import InMemorySewaRepository, SewaRepository
from sewa_finance.categorize.csv_safe import sanitize_csv_cell
from sewa_finance.domain.exceptions import CurrencyMismatchError, ValidationError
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
from sewa_finance.forecast.boosting import forecast_next_day
from sewa_finance.forecast.features import build_daily_series
from sewa_finance.ledger.engine import Ledger
from sewa_finance.optimizer.rolling import OptimizerPolicy, optimize_rolling_horizon


class AuthError(Exception):
    """Raised when authentication fails."""


class TokenVerifier(Protocol):
    """Protocol for verifying bearer tokens (e.g., Firebase ID tokens)."""

    def verify_token(self, token: str) -> str:
        """Return verified uid or raise AuthError."""


@dataclass(frozen=True)
class ConsentRecord:
    """Separate research/telemetry consent state."""

    uid: str
    consent_version: str
    research_sharing_granted: bool
    updated_at: datetime


@dataclass(frozen=True)
class ApiResponse:
    """Structured HTTP-like response."""

    status_code: int
    body: dict | str
    content_type: str = "application/json"


class SewaApiService:
    """Stateful /v1 API service backed by a pluggable SewaRepository."""

    def __init__(
        self,
        token_verifier: TokenVerifier,
        repository: SewaRepository | None = None,
    ) -> None:
        self._verifier = token_verifier
        self._repo: SewaRepository = repository or InMemorySewaRepository()

    @property
    def _audit_log(self) -> list[dict[str, str | int]]:
        return self._repo.list_audit_logs()

    def _audit(self, uid: str, action: str, status_code: int) -> None:
        # Never log transaction descriptions, amounts, or balances.
        self._repo.append_audit_log(
            {
                "uid": uid,
                "action": action,
                "status_code": status_code,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )

    def register_user(self, profile: UserProfile) -> None:
        """Provision a user profile (called on verified onboarding)."""
        self._repo.save_user(profile)

    def _load_ledger(self, uid: str) -> Ledger | None:
        period = self._repo.get_budget_period(uid)
        if period is None:
            return None
        user = self._get_or_init_user(uid)
        ledger = Ledger(user, period)
        for tx in self._repo.list_transactions(uid):
            ledger.add_transaction(tx)
        for ob in self._repo.list_obligations(uid):
            ledger.add_obligation(ob)
        return ledger

    def _authenticate(self, headers: dict[str, str]) -> str:
        auth = headers.get("Authorization") or headers.get("authorization") or ""
        if not auth.startswith("Bearer "):
            raise AuthError("Missing or malformed Bearer token.")
        token = auth[len("Bearer "):].strip()
        if not token:
            raise AuthError("Empty Bearer token.")
        uid = self._verifier.verify_token(token)
        if not uid:
            raise AuthError("Invalid token.")
        return uid

    def handle(
        self,
        method: str,
        path: str,
        headers: dict[str, str] | None = None,
        payload: dict | None = None,
        as_of: datetime | None = None,
        force_model_outage: bool = False,
    ) -> ApiResponse:
        """Dispatch a /v1 request with strict token verification and ownership checks."""
        hdrs = headers or {}
        body = payload or {}
        m = method.upper()

        if m == "GET" and path == "/v1/health":
            return ApiResponse(200, {"status": "ok", "version": "v1"})

        try:
            uid = self._authenticate(hdrs)
        except AuthError as exc:
            return ApiResponse(401, {"error": "unauthorized", "detail": str(exc)})

        try:
            if path == "/v1/budget/current":
                if m == "PUT":
                    return self._put_budget(uid, body)
                if m == "GET":
                    return self._get_budget(uid)

            if path == "/v1/transactions":
                if m == "POST":
                    return self._post_transaction(uid, body)
                if m == "GET":
                    return self._get_transactions(uid)

            if path.startswith("/v1/transactions/"):
                tx_id = path.split("/v1/transactions/", 1)[1]
                if m == "PATCH":
                    return self._patch_transaction(uid, tx_id, body)
                if m == "DELETE":
                    return self._delete_transaction(uid, tx_id)

            if path == "/v1/obligations":
                if m == "POST":
                    return self._post_obligation(uid, body)
                if m == "GET":
                    return self._get_obligations(uid)

            if m == "GET" and path == "/v1/recommendations/tomorrow":
                return self._get_recommendation(uid, as_of=as_of)

            if m == "GET" and path == "/v1/forecasts":
                return self._get_forecasts(uid, as_of=as_of, force_model_outage=force_model_outage)

            if m == "GET" and path == "/v1/export":
                fmt = str(body.get("format", "json")).lower()
                return self._export_user_data(uid, fmt=fmt)

            if m == "POST" and path == "/v1/consent":
                return self._post_consent(uid, body)

            if m == "DELETE" and path == "/v1/account":
                return self._delete_account(uid)

            return ApiResponse(404, {"error": "not_found"})
        except (ValidationError, CurrencyMismatchError, ValueError, KeyError) as exc:
            self._audit(uid, f"{m} {path}", 400)
            return ApiResponse(400, {"error": "invalid_input", "detail": str(exc)})

    def _get_or_init_user(self, uid: str) -> UserProfile:
        user = self._repo.get_user(uid)
        if user is None:
            user = UserProfile(
                uid=uid,
                country="IN",
                locale="en-IN",
                currency="INR",
                timezone="Asia/Kolkata",
                region_support_status=RegionSupportStatus.BASELINE_ONLY,
            )
            self._repo.save_user(user)
        return user

    def _put_budget(self, uid: str, body: dict) -> ApiResponse:
        user = self._get_or_init_user(uid)
        period = BudgetPeriod(
            uid=uid,
            period_start=date.fromisoformat(body["period_start"]),
            period_end=date.fromisoformat(body["period_end"]),
            initial_declared_income_minor=int(body["initial_declared_income_minor"]),
            currency=body.get("currency", user.currency),
            opening_allocated_minor=int(body.get("opening_allocated_minor", 0)),
            savings_rate=Decimal(str(body.get("savings_rate", "0.20"))),
            emergency_reserve_minor=int(body.get("emergency_reserve_minor", 0)),
            future_variable_essentials_minor=(
                None
                if body.get("future_variable_essentials_minor") is None
                else int(body["future_variable_essentials_minor"])
            ),
            state_version=int(body.get("state_version", 1)),
        )
        # Validate via Ledger constructor before persisting
        Ledger(user, period)
        self._repo.save_budget_period(period)
        self._audit(uid, "PUT /v1/budget/current", 200)
        return ApiResponse(200, {"uid": uid, "state_version": period.state_version, "currency": period.currency})

    def _get_budget(self, uid: str) -> ApiResponse:
        p = self._repo.get_budget_period(uid)
        if p is None:
            return ApiResponse(404, {"error": "budget_not_found"})
        self._audit(uid, "GET /v1/budget/current", 200)
        return ApiResponse(
            200,
            {
                "uid": uid,
                "period_start": p.period_start.isoformat(),
                "period_end": p.period_end.isoformat(),
                "initial_declared_income_minor": p.initial_declared_income_minor,
                "currency": p.currency,
                "opening_allocated_minor": p.opening_allocated_minor,
                "savings_rate": str(p.savings_rate),
                "emergency_reserve_minor": p.emergency_reserve_minor,
                "future_variable_essentials_minor": p.future_variable_essentials_minor,
                "state_version": p.state_version,
            },
        )

    def _post_transaction(self, uid: str, body: dict) -> ApiResponse:
        ledger = self._load_ledger(uid)
        if ledger is None:
            return ApiResponse(400, {"error": "budget_not_initialized"})
        tx = Transaction(
            transaction_id=str(body["transaction_id"]),
            uid=uid,
            effective_at=datetime.fromisoformat(body["effective_at"]),
            recorded_at=datetime.fromisoformat(body.get("recorded_at", body["effective_at"])),
            tx_type=TransactionType(body["tx_type"]),
            status=TransactionStatus(body.get("status", "settled")),
            amount_minor=int(body["amount_minor"]),
            currency=body.get("currency", ledger.period.currency),
            category_id=str(body.get("category_id", "other_unknown")),
            essential_flag=bool(body.get("essential_flag", False)),
            linked_ref_id=body.get("linked_ref_id"),
            idempotency_key=body.get("idempotency_key"),
            description=str(body.get("description", "")),
        )
        owner = self._repo.find_tx_owner(tx.transaction_id)
        if owner is not None and owner != uid:
            self._audit(uid, "POST /v1/transactions", 403)
            return ApiResponse(403, {"error": "forbidden"})
        created = ledger.add_transaction(tx)
        if created:
            self._repo.save_transaction(tx)
        self._audit(uid, "POST /v1/transactions", 201 if created else 200)
        return ApiResponse(201 if created else 200, {"transaction_id": tx.transaction_id, "deduplicated": not created})

    def _get_transactions(self, uid: str) -> ApiResponse:
        txs = self._repo.list_transactions(uid)
        items = [
            {
                "transaction_id": t.transaction_id,
                "tx_type": t.tx_type.value,
                "status": t.status.value,
                "amount_minor": t.amount_minor,
                "currency": t.currency,
                "category_id": t.category_id,
                "essential_flag": t.essential_flag,
                "effective_at": t.effective_at.isoformat(),
            }
            for t in txs
        ]
        self._audit(uid, "GET /v1/transactions", 200)
        return ApiResponse(200, {"transactions": items})

    def _patch_transaction(self, uid: str, tx_id: str, body: dict) -> ApiResponse:
        existing = self._repo.get_transaction(uid, tx_id)
        if existing is None:
            owner = self._repo.find_tx_owner(tx_id)
            if owner is not None and owner != uid:
                self._audit(uid, "PATCH /v1/transactions", 403)
                return ApiResponse(403, {"error": "forbidden"})
            return ApiResponse(404, {"error": "not_found"})
        ledger = self._load_ledger(uid)
        assert ledger is not None
        updated = Transaction(
            transaction_id=existing.transaction_id,
            uid=uid,
            effective_at=existing.effective_at,
            recorded_at=existing.recorded_at,
            tx_type=existing.tx_type,
            status=TransactionStatus(body.get("status", existing.status.value)),
            amount_minor=int(body.get("amount_minor", existing.amount_minor)),
            currency=existing.currency,
            category_id=str(body.get("category_id", existing.category_id)),
            essential_flag=bool(body.get("essential_flag", existing.essential_flag)),
            linked_ref_id=existing.linked_ref_id,
            idempotency_key=existing.idempotency_key,
            description=str(body.get("description", existing.description)),
        )
        ledger.replace_transaction(updated)
        self._repo.save_transaction(updated)
        self._audit(uid, "PATCH /v1/transactions", 200)
        return ApiResponse(200, {"transaction_id": tx_id, "updated": True})

    def _delete_transaction(self, uid: str, tx_id: str) -> ApiResponse:
        existing = self._repo.get_transaction(uid, tx_id)
        if existing is None:
            owner = self._repo.find_tx_owner(tx_id)
            if owner is not None and owner != uid:
                self._audit(uid, "DELETE /v1/transactions", 403)
                return ApiResponse(403, {"error": "forbidden"})
            return ApiResponse(404, {"error": "not_found"})
        ledger = self._load_ledger(uid)
        assert ledger is not None
        reversed_tx = Transaction(
            transaction_id=existing.transaction_id,
            uid=uid,
            effective_at=existing.effective_at,
            recorded_at=existing.recorded_at,
            tx_type=existing.tx_type,
            status=TransactionStatus.REVERSED,
            amount_minor=existing.amount_minor,
            currency=existing.currency,
            category_id=existing.category_id,
            essential_flag=existing.essential_flag,
            linked_ref_id=existing.linked_ref_id,
            idempotency_key=existing.idempotency_key,
            description=existing.description,
        )
        ledger.replace_transaction(reversed_tx)
        self._repo.save_transaction(reversed_tx)
        self._audit(uid, "DELETE /v1/transactions", 200)
        return ApiResponse(200, {"transaction_id": tx_id, "status": "reversed"})

    def _post_obligation(self, uid: str, body: dict) -> ApiResponse:
        ledger = self._load_ledger(uid)
        if ledger is None:
            return ApiResponse(400, {"error": "budget_not_initialized"})
        ob = Obligation(
            obligation_id=str(body["obligation_id"]),
            uid=uid,
            due_date=date.fromisoformat(body["due_date"]),
            amount_minor=int(body["amount_minor"]),
            currency=body.get("currency", ledger.period.currency),
            status=ObligationStatus(body.get("status", "pending")),
            description=str(body.get("description", "")),
        )
        ledger.add_obligation(ob)
        self._repo.save_obligation(ob)
        self._audit(uid, "POST /v1/obligations", 201)
        return ApiResponse(201, {"obligation_id": ob.obligation_id})

    def _get_obligations(self, uid: str) -> ApiResponse:
        obs = self._repo.list_obligations(uid)
        items = [
            {
                "obligation_id": ob.obligation_id,
                "due_date": ob.due_date.isoformat(),
                "amount_minor": ob.amount_minor,
                "currency": ob.currency,
                "status": ob.status.value,
            }
            for ob in obs
        ]
        self._audit(uid, "GET /v1/obligations", 200)
        return ApiResponse(200, {"obligations": items})

    def _get_recommendation(self, uid: str, as_of: datetime | None = None) -> ApiResponse:
        ledger = self._load_ledger(uid)
        if ledger is None:
            return ApiResponse(404, {"error": "budget_not_found"})
        user = self._get_or_init_user(uid)
        cutoff = as_of or datetime.now(ZoneInfo(user.timezone))
        summary = ledger.summarize(cutoff)
        plan = optimize_rolling_horizon(user, ledger.period, summary, policy=OptimizerPolicy.P2_ROLLING_OPT)
        rec = plan.recommendation
        self._audit(uid, "GET /v1/recommendations/tomorrow", 200)
        return ApiResponse(
            200,
            {
                "uid": uid,
                "as_of_date": rec.as_of_date.isoformat(),
                "currency": rec.currency,
                "status": rec.status.value,
                "cap_minor": plan.next_day_cap_minor,
                "deterministic_cap_minor": rec.daily_discretionary_cap_minor,
                "tomorrow_planned_essential_minor": rec.tomorrow_planned_essential_minor,
                "tomorrow_planned_obligations_minor": rec.tomorrow_planned_obligations_minor,
                "savings_target_minor": rec.savings_target_minor,
                "earned_savings_minor": rec.earned_savings_minor,
                "shortfall_minor": rec.shortfall_minor,
                "optimizer_status": plan.optimizer_status,
                "used_fallback": plan.used_fallback,
                "rules_version": rec.rules_version,
                "input_state_version": ledger.period.state_version,
                "explanation_codes": list(rec.explanation_codes),
                "explanation": rec.explanation,
            },
        )

    def _get_forecasts(
        self,
        uid: str,
        as_of: datetime | None = None,
        force_model_outage: bool = False,
    ) -> ApiResponse:
        ledger = self._load_ledger(uid)
        if ledger is None:
            return ApiResponse(404, {"error": "budget_not_found"})
        user = self._get_or_init_user(uid)
        cutoff = as_of or datetime.now(ZoneInfo(user.timezone))
        as_of_date = cutoff.astimezone(ZoneInfo(user.timezone)).date()
        if force_model_outage:
            self._audit(uid, "GET /v1/forecasts", 200)
            return ApiResponse(
                200,
                {
                    "status": "model_fallback",
                    "region_support": user.region_support_status.value,
                    "predicted_flexible_minor": 0,
                    "note": "Model unavailable; deterministic rules remain active.",
                },
            )
        txs = list(ledger._transactions.values())
        tz = ZoneInfo(user.timezone)
        observed_dates = {as_of_date}
        for tx in txs:
            if tx.recorded_at <= cutoff:
                tx_day = tx.effective_at.astimezone(tz).date()
                if ledger.period.period_start <= tx_day <= as_of_date:
                    observed_dates.add(tx_day)
        series = build_daily_series(
            txs,
            ledger.period.period_start,
            as_of_date,
            user.timezone,
            observed_dates,
        )
        pred = forecast_next_day(series, region_code=user.country)
        self._audit(uid, "GET /v1/forecasts", 200)
        return ApiResponse(
            200,
            {
                "status": "baseline_only" if user.region_support_status != RegionSupportStatus.VALIDATED else "ok",
                "region_support": user.region_support_status.value,
                "model_name": pred.model_name,
                "predicted_flexible_minor": pred.point_minor,
                "q10_minor": pred.q10_minor,
                "q50_minor": pred.q50_minor,
                "q90_minor": pred.q90_minor,
                "note": "Predicted spending is NOT an affordable spending cap.",
            },
        )

    def _export_user_data(self, uid: str, fmt: str = "json") -> ApiResponse:
        txs = self._repo.list_transactions(uid)
        if fmt == "csv":
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(["transaction_id", "effective_at", "tx_type", "status", "amount_minor", "currency", "category_id", "description"])
            for t in txs:
                writer.writerow(
                    [
                        sanitize_csv_cell(t.transaction_id),
                        t.effective_at.isoformat(),
                        t.tx_type.value,
                        t.status.value,
                        t.amount_minor,
                        t.currency,
                        sanitize_csv_cell(t.category_id),
                        sanitize_csv_cell(t.description),
                    ]
                )
            self._audit(uid, "GET /v1/export?format=csv", 200)
            return ApiResponse(200, buf.getvalue(), content_type="text/csv")

        self._audit(uid, "GET /v1/export?format=json", 200)
        return ApiResponse(
            200,
            {
                "uid": uid,
                "transactions": [
                    {
                        "transaction_id": t.transaction_id,
                        "amount_minor": t.amount_minor,
                        "currency": t.currency,
                        "tx_type": t.tx_type.value,
                    }
                    for t in txs
                ],
            },
        )

    def _post_consent(self, uid: str, body: dict) -> ApiResponse:
        now = datetime.now(timezone.utc)
        rec = ConsentRecord(
            uid=uid,
            consent_version=str(body.get("consent_version", "1.0")),
            research_sharing_granted=bool(body.get("research_sharing_granted", False)),
            updated_at=now,
        )
        self._repo.save_consent(
            uid,
            {
                "uid": rec.uid,
                "consent_version": rec.consent_version,
                "research_sharing_granted": rec.research_sharing_granted,
                "updated_at": rec.updated_at.isoformat(),
            },
        )
        self._audit(uid, "POST /v1/consent", 200)
        return ApiResponse(200, {"uid": uid, "research_sharing_granted": rec.research_sharing_granted})

    def _delete_account(self, uid: str) -> ApiResponse:
        self._repo.delete_user_data(uid)
        self._audit(uid, "DELETE /v1/account", 200)
        return ApiResponse(200, {"uid": uid, "deleted": True})
