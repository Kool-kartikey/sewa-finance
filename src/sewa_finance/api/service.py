"""Framework-independent /v1 API service with strict ownership & privacy controls."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import threading
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Callable, Protocol
from zoneinfo import ZoneInfo

from sewa_finance.api.repository import InMemorySewaRepository, SewaRepository
from sewa_finance.budget.engine import recommend_daily_cap
from sewa_finance.categorize.csv_import import parse_and_preview_csv
from sewa_finance.categorize.csv_safe import sanitize_csv_cell
from sewa_finance.categorize.rules import UNIVERSAL_CATEGORIES, RuleCategorizer
from sewa_finance.domain.exceptions import CurrencyMismatchError, ValidationError
from sewa_finance.domain.models import (
    BalanceSnapshot,
    BudgetPeriod,
    Obligation,
    ObligationStatus,
    PlanStatus,
    RegionSupportStatus,
    Transaction,
    TransactionStatus,
    TransactionType,
    UserProfile,
)
from sewa_finance.domain.regions import get_regional_subcategories, resolve_region_config
from sewa_finance.forecast.baselines import EwmaBaselineForecaster
from sewa_finance.forecast.boosting import ForecastHorizonProfile, forecast_horizon_profile, forecast_next_day
from sewa_finance.forecast.features import DailyObservation, build_daily_series
from sewa_finance.forecast.lifecycle import ForecastModelStore
from sewa_finance.ledger.engine import Ledger
from sewa_finance.optimizer.rolling import (
    OptimizerPolicy,
    compute_bounded_uncertainty_buffer,
    optimize_rolling_horizon,
)


def _require_strict_int(value: object, field_name: str) -> int:
    """Reject booleans, floats, and non-integer strings before converting to int."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field_name} must be an integer minor-unit amount.")
    return value


class AuthError(Exception):
    """Raised when authentication fails."""


@dataclass(frozen=True)
class TokenClaims:
    """Verified caller identity and optional token issue timestamp (epoch seconds)."""

    uid: str
    issued_at: int | None = None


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
        model_store: ForecastModelStore | None = None,
    ) -> None:
        self._verifier = token_verifier
        self._repo: SewaRepository = repository or InMemorySewaRepository()
        self._model_store = model_store or ForecastModelStore(
            cache_dir=os.environ.get("SEWA_MODEL_CACHE_DIR") or None
        )
        self._locks_guard = threading.Lock()
        self._user_locks: dict[str, threading.RLock] = {}
        self._deleted_at_epoch: dict[str, int] = {}

    def _lock_for(self, uid: str) -> threading.RLock:
        with self._locks_guard:
            lock = self._user_locks.get(uid)
            if lock is None:
                lock = threading.RLock()
                self._user_locks[uid] = lock
            return lock

    def _session_tombstone_path(self, uid: str) -> Path | None:
        cache_dir = getattr(self._model_store, "_cache_dir", None)
        if cache_dir is None:
            return None
        uid_hash = hashlib.sha256(uid.encode("utf-8")).hexdigest()[:24]
        return Path(cache_dir) / ".tombstones" / f"{uid_hash}.session.json"

    def _get_deleted_at_epoch(self, uid: str) -> int | None:
        mem_ts = self._deleted_at_epoch.get(uid)
        tpath = self._session_tombstone_path(uid)
        disk_ts: int | None = None
        if tpath is not None and tpath.exists():
            try:
                disk_ts = int(json.loads(tpath.read_text(encoding="utf-8")).get("deleted_at_epoch", 0))
            except Exception:
                disk_ts = None
        if mem_ts is None:
            return disk_ts
        if disk_ts is None:
            return mem_ts
        return max(mem_ts, disk_ts)

    def _record_deleted_session_epoch(self, uid: str, deleted_ts: int) -> None:
        self._deleted_at_epoch[uid] = max(self._deleted_at_epoch.get(uid, 0), deleted_ts)
        tpath = self._session_tombstone_path(uid)
        if tpath is not None:
            tpath.parent.mkdir(parents=True, exist_ok=True)
            tmp = tpath.with_suffix(".tmp")
            tmp.write_text(json.dumps({"deleted_at_epoch": self._deleted_at_epoch[uid]}), encoding="utf-8")
            os.replace(tmp, tpath)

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
        user = self._repo.get_user(uid)
        if user is None:
            return None
        period = self._repo.get_budget_period(uid, currency=user.currency)
        if period is None:
            return None
        ledger = Ledger(user, period)
        for tx in self._repo.list_transactions(uid):
            if tx.currency == period.currency:
                ledger.add_transaction(tx)
        for ob in self._repo.list_obligations(uid):
            if ob.currency == period.currency:
                ledger.add_obligation(ob)
        return ledger

    def _authenticate(self, headers: dict[str, str]) -> str:
        auth = next((v for k, v in headers.items() if k.lower() == "authorization"), "")
        if not auth.startswith("Bearer "):
            raise AuthError("Missing or malformed Bearer token.")
        token = auth[len("Bearer "):].strip()
        if not token:
            raise AuthError("Empty Bearer token.")
        if hasattr(self._verifier, "verify_token_claims"):
            claims = self._verifier.verify_token_claims(token)  # type: ignore[attr-defined]
            uid = claims.uid
            issued_at = claims.issued_at
        else:
            uid = self._verifier.verify_token(token)
            issued_at = None
        if not uid:
            raise AuthError("Invalid token.")
        deleted_ts = self._get_deleted_at_epoch(uid)
        if deleted_ts is not None and issued_at is not None and issued_at <= deleted_ts:
            raise AuthError("Session invalidated by account deletion.")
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
            with self._lock_for(uid):
                return self._dispatch_authenticated(
                    uid=uid,
                    m=m,
                    path=path,
                    body=body,
                    as_of=as_of,
                    force_model_outage=force_model_outage,
                )
        except (ValidationError, CurrencyMismatchError, ValueError, KeyError) as exc:
            self._audit(uid, f"{m} {path}", 400)
            return ApiResponse(400, {"error": "invalid_input", "detail": str(exc)})

    def _dispatch_authenticated(
        self,
        uid: str,
        m: str,
        path: str,
        body: dict,
        as_of: datetime | None,
        force_model_outage: bool,
    ) -> ApiResponse:
        if path == "/v1/profile":
            if m == "GET":
                return self._get_profile(uid)
            if m == "PUT":
                return self._put_profile(uid, body)

        if m == "POST" and path == "/v1/categorize/suggest":
            return self._post_categorize_suggest(uid, body)

        if m == "POST" and path == "/v1/categorize/overrides":
            return self._post_categorize_override(uid, body)

        if path == "/v1/budget/current":
            if m == "PUT":
                return self._put_budget(uid, body)
            if m == "GET":
                return self._get_budget(uid)

        if path == "/v1/transactions":
            if m == "POST":
                return self._post_transaction(uid, body)
            if m == "GET":
                return self._get_transactions(uid, include_all_currencies=bool(body.get("include_all_currencies", False)))

        if m == "POST" and path == "/v1/transactions/import/preview":
            return self._post_csv_import_preview(uid, body)

        if m == "POST" and path == "/v1/transactions/import/commit":
            return self._post_csv_import_commit(uid, body)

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

        if path.startswith("/v1/obligations/"):
            ob_id = path.split("/v1/obligations/", 1)[1]
            if m == "PATCH":
                return self._patch_obligation(uid, ob_id, body)

        if m == "POST" and path == "/v1/reconcile":
            return self._post_reconcile(uid, body)

        if m == "GET" and path == "/v1/recommendations/tomorrow":
            policy_raw = body.get("policy")
            return self._get_recommendation(
                uid,
                as_of=as_of,
                force_model_outage=force_model_outage,
                policy_name=str(policy_raw) if policy_raw is not None else None,
            )

        if m == "GET" and path == "/v1/forecasts":
            return self._get_forecasts(uid, as_of=as_of, force_model_outage=force_model_outage)

        if m == "GET" and path == "/v1/export":
            fmt = str(body.get("format", "json")).lower()
            return self._export_user_data(uid, fmt=fmt)

        if m == "POST" and path == "/v1/consent":
            return self._post_consent(uid, body)

        if m == "POST" and path == "/v1/days/confirm-zero":
            return self._post_confirm_zero_day(uid, body)

        if m == "DELETE" and path == "/v1/account":
            return self._delete_account(uid)

        return ApiResponse(404, {"error": "not_found"})

    def _default_user_profile(self, uid: str) -> UserProfile:
        default_region = os.environ.get("SEWA_DEFAULT_REGION", "IN").strip() or "IN"
        default_curr = os.environ.get("SEWA_DEFAULT_CURRENCY") or None
        default_tz = os.environ.get("SEWA_DEFAULT_TIMEZONE") or None
        cfg, curr, tz_name, locale = resolve_region_config(
            default_region,
            currency=default_curr,
            timezone=default_tz,
        )
        return UserProfile(
            uid=uid,
            country=cfg.region_code,
            locale=locale,
            currency=curr,
            timezone=tz_name,
            region_support_status=cfg.support_status,
        )

    def _get_or_init_user(self, uid: str) -> UserProfile:
        user = self._repo.get_user(uid)
        if user is None:
            user = self._default_user_profile(uid)
            self._repo.save_user(user)
        return user

    def _profile_payload(self, user: UserProfile, cfg_date_format: str | None = None) -> dict:
        if cfg_date_format is None:
            cfg, _, _, _ = resolve_region_config(
                user.country,
                currency=user.currency,
                timezone=user.timezone,
                locale=user.locale,
            )
            cfg_date_format = cfg.date_format
        return {
            "uid": user.uid,
            "country": user.country,
            "locale": user.locale,
            "currency": user.currency,
            "timezone": user.timezone,
            "date_format": cfg_date_format,
            "region_support_status": user.region_support_status.value,
            "ml_validated": user.region_support_status == RegionSupportStatus.VALIDATED,
        }

    def _get_profile(self, uid: str) -> ApiResponse:
        user = self._repo.get_user(uid)
        if user is None:
            return ApiResponse(404, {"error": "profile_not_found", "detail": "User profile not initialized."})
        self._audit(uid, "GET /v1/profile", 200)
        return ApiResponse(200, self._profile_payload(user))

    def _put_profile(self, uid: str, body: dict) -> ApiResponse:
        cfg, curr, tz_name, locale = resolve_region_config(
            str(body["country"]),
            currency=str(body["currency"]) if body.get("currency") else None,
            timezone=str(body["timezone"]) if body.get("timezone") else None,
            locale=str(body["locale"]) if body.get("locale") else None,
        )
        existing_periods = self._repo.list_budget_periods(uid)
        existing_txs = self._repo.list_transactions(uid)
        other_currencies = sorted(
            ({p.currency for p in existing_periods} | {t.currency for t in existing_txs}) - {curr}
        )
        existing_user = self._repo.get_user(uid)
        currency_changing = (
            (existing_user is not None and existing_user.currency != curr and bool(other_currencies))
            or (existing_user is None and bool(other_currencies))
        )
        if currency_changing and not bool(body.get("confirm_currency_migration", False)):
            self._audit(uid, "PUT /v1/profile", 409)
            return ApiResponse(
                409,
                {
                    "error": "currency_migration_required",
                    "detail": (
                        f"Existing ledger records use {', '.join(other_currencies)}. "
                        f"Historical amounts are never silently reinterpreted as {curr}. "
                        f"Confirm migration (confirm_currency_migration=true) to switch to a separate {curr} ledger."
                    ),
                    "existing_currencies": other_currencies,
                    "target_currency": curr,
                },
            )

        user = UserProfile(
            uid=uid,
            country=cfg.region_code,
            locale=locale,
            currency=curr,
            timezone=tz_name,
            region_support_status=cfg.support_status,
        )
        self._repo.save_user(user)
        self._audit(uid, "PUT /v1/profile", 200)
        payload = self._profile_payload(user, cfg_date_format=cfg.date_format)
        if other_currencies:
            payload["preserved_currencies"] = other_currencies
            payload["currency_migrated"] = True
        return ApiResponse(200, payload)

    def _categorizer_for(self, uid: str) -> RuleCategorizer:
        return RuleCategorizer(user_overrides=self._repo.get_category_overrides(uid))

    def _post_categorize_suggest(self, uid: str, body: dict) -> ApiResponse:
        user = self._repo.get_user(uid) or self._default_user_profile(uid)
        desc = str(body.get("description", ""))
        pred = self._categorizer_for(uid).predict(desc)
        subcats = list(get_regional_subcategories(user.country, pred.category_id))
        return ApiResponse(
            200,
            {
                "category_id": pred.category_id,
                "confidence": str(pred.confidence),
                "abstained": pred.abstained,
                "matched_rule": pred.matched_rule,
                "regional_subcategories": subcats,
                "country": user.country,
            },
        )

    def _post_categorize_override(self, uid: str, body: dict) -> ApiResponse:
        if self._repo.get_user(uid) is None:
            return ApiResponse(404, {"error": "account_not_found", "detail": "Initialize account before saving overrides."})
        desc = str(body.get("description", "")).strip()
        cat_id = str(body.get("category_id", "")).strip()
        if not desc:
            raise ValidationError("description must be non-empty to save a category override.")
        if cat_id not in UNIVERSAL_CATEGORIES:
            raise ValidationError(f"Unknown universal category_id: {cat_id!r}")
        cat = self._categorizer_for(uid)
        cat.add_override(desc, cat_id)
        for norm_pat, mapped_cat in cat._overrides.items():
            self._repo.save_category_override(uid, norm_pat, mapped_cat)
        self._audit(uid, "POST /v1/categorize/overrides", 200)
        return ApiResponse(200, {"uid": uid, "category_id": cat_id, "saved": True})

    def _put_budget(self, uid: str, body: dict) -> ApiResponse:
        user = self._get_or_init_user(uid)
        req_currency = str(body.get("currency", user.currency)).strip().upper()
        if req_currency != user.currency:
            raise CurrencyMismatchError(
                f"Budget currency {req_currency} does not match active profile currency {user.currency}."
            )
        period = BudgetPeriod(
            uid=uid,
            period_start=date.fromisoformat(body["period_start"]),
            period_end=date.fromisoformat(body["period_end"]),
            initial_declared_income_minor=_require_strict_int(
                body["initial_declared_income_minor"], "initial_declared_income_minor"
            ),
            currency=req_currency,
            opening_allocated_minor=_require_strict_int(
                body.get("opening_allocated_minor", 0), "opening_allocated_minor"
            ),
            savings_rate=Decimal(str(body.get("savings_rate", "0.20"))),
            emergency_reserve_minor=_require_strict_int(
                body.get("emergency_reserve_minor", 0), "emergency_reserve_minor"
            ),
            future_variable_essentials_minor=(
                None
                if body.get("future_variable_essentials_minor") is None
                else _require_strict_int(
                    body["future_variable_essentials_minor"], "future_variable_essentials_minor"
                )
            ),
            state_version=_require_strict_int(body.get("state_version", 1), "state_version"),
            savings_rate_override_confirmed=bool(body.get("savings_rate_override_confirmed", False)),
        )
        # Validate via Ledger constructor before persisting
        Ledger(user, period)
        self._repo.save_budget_period(period)
        self._audit(uid, "PUT /v1/budget/current", 200)
        return ApiResponse(200, {"uid": uid, "state_version": period.state_version, "currency": period.currency})

    def _get_budget(self, uid: str) -> ApiResponse:
        user = self._repo.get_user(uid)
        if user is None:
            return ApiResponse(404, {"error": "budget_not_found"})
        p = self._repo.get_budget_period(uid, currency=user.currency)
        if p is None:
            archived = sorted({per.currency for per in self._repo.list_budget_periods(uid) if per.currency != user.currency})
            body: dict[str, object] = {"error": "budget_not_found", "active_currency": user.currency}
            if archived:
                body["preserved_currencies"] = archived
            return ApiResponse(404, body)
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
        with self._lock_for(uid):
            ledger = self._load_ledger(uid)
            if ledger is None:
                return ApiResponse(400, {"error": "budget_not_initialized"})
            desc = str(body.get("description", ""))
            raw_cat = body.get("category_id")
            cat_str = str(raw_cat).strip() if raw_cat is not None else ""
            categorization_abstained = False
            categorization_matched_rule: str | None = None
            if not cat_str or cat_str.lower() == "auto":
                pred = self._categorizer_for(uid).predict(desc)
                resolved_cat = pred.category_id
                categorization_abstained = pred.abstained
                categorization_matched_rule = pred.matched_rule
            else:
                resolved_cat = cat_str

            raw_eff = datetime.fromisoformat(body["effective_at"])
            raw_rec = datetime.fromisoformat(body["recorded_at"]) if body.get("recorded_at") else raw_eff
            raw_src_obs = (
                datetime.fromisoformat(body["source_observed_at"])
                if body.get("source_observed_at")
                else None
            )
            tx = Transaction(
                transaction_id=str(body["transaction_id"]),
                uid=uid,
                effective_at=raw_eff,
                recorded_at=raw_rec,
                tx_type=TransactionType(body["tx_type"]),
                status=TransactionStatus(body.get("status", "settled")),
                amount_minor=_require_strict_int(body["amount_minor"], "amount_minor"),
                currency=body.get("currency", ledger.period.currency),
                category_id=resolved_cat,
                essential_flag=bool(body.get("essential_flag", False)),
                linked_ref_id=body.get("linked_ref_id"),
                idempotency_key=body.get("idempotency_key"),
                description=desc,
                source_observed_at=raw_src_obs,
            )
            # Validate ledger invariants (e.g. currency match) before atomic persistence.
            Ledger(ledger.user, ledger.period).add_transaction(tx)
            outcome, stored_tx_id = self._repo.create_transaction_atomic(tx)
            if outcome == "forbidden":
                self._audit(uid, "POST /v1/transactions", 403)
                return ApiResponse(403, {"error": "forbidden"})
            if outcome == "conflict":
                self._audit(uid, "POST /v1/transactions", 409)
                return ApiResponse(409, {"error": "idempotency_conflict", "transaction_id": stored_tx_id})
            created = outcome == "created"
            self._audit(uid, "POST /v1/transactions", 201 if created else 200)
            return ApiResponse(
                201 if created else 200,
                {
                    "transaction_id": stored_tx_id,
                    "deduplicated": not created,
                    "category_id": resolved_cat,
                    "categorization_abstained": categorization_abstained,
                    "categorization_matched_rule": categorization_matched_rule,
                },
            )

    def _post_csv_import_preview(self, uid: str, body: dict) -> ApiResponse:
        ledger = self._load_ledger(uid)
        if ledger is None:
            return ApiResponse(400, {"error": "budget_not_initialized"})
        csv_text = str(body.get("csv_text", ""))
        if not csv_text.strip():
            raise ValidationError("csv_text must be non-empty.")
        user = self._get_or_init_user(uid)
        cfg, _, _, _ = resolve_region_config(
            user.country,
            currency=user.currency,
            timezone=user.timezone,
            locale=user.locale,
        )
        date_fmt = str(body.get("date_format") or cfg.date_format)
        preview = parse_and_preview_csv(
            csv_text=csv_text,
            target_currency=ledger.period.currency,
            timezone_name=user.timezone,
            date_format=date_fmt,
            categorizer=self._categorizer_for(uid),
        )
        self._audit(uid, "POST /v1/transactions/import/preview", 200)
        return ApiResponse(200, preview.to_dict())

    def _post_csv_import_commit(self, uid: str, body: dict) -> ApiResponse:
        ledger = self._load_ledger(uid)
        if ledger is None:
            return ApiResponse(400, {"error": "budget_not_initialized"})
        rows = body.get("rows")
        if not isinstance(rows, list):
            raise ValidationError("rows must be a list of confirmed import rows.")
        created = 0
        deduplicated = 0
        conflicts = 0
        results: list[dict[str, object]] = []
        for idx, row in enumerate(rows):
            if not isinstance(row, dict):
                raise ValidationError(f"rows[{idx}] must be an object.")
            raw_type = str(row.get("tx_type", "")).strip().lower()
            if not raw_type or raw_type == "unknown":
                raise ValidationError(
                    f"rows[{idx}] has unresolved tx_type={raw_type!r}; user confirmation is required before commit."
                )
            if raw_type == TransactionType.REFUND.value and not row.get("linked_ref_id") and not bool(row.get("confirm_unlinked_refund", False)):
                raise ValidationError(
                    f"rows[{idx}] is a refund without linked_ref_id; link an expense or confirm unlinked refund."
                )
            commit_row = dict(row)
            commit_row.setdefault("source_observed_at", commit_row.get("effective_at"))
            commit_row.setdefault("recorded_at", datetime.now(timezone.utc).isoformat())
            res = self._post_transaction(uid, commit_row)
            if res.status_code == 201:
                created += 1
            elif res.status_code == 200:
                deduplicated += 1
            elif res.status_code == 409:
                conflicts += 1
            else:
                return res
            results.append({"status_code": res.status_code, **(res.body if isinstance(res.body, dict) else {})})
        self._audit(uid, "POST /v1/transactions/import/commit", 200)
        return ApiResponse(
            200,
            {
                "created": created,
                "deduplicated": deduplicated,
                "conflicts": conflicts,
                "results": results,
            },
        )

    def _get_transactions(self, uid: str, include_all_currencies: bool = False) -> ApiResponse:
        user = self._repo.get_user(uid)
        txs = self._repo.list_transactions(uid)
        if user is not None and not include_all_currencies:
            txs = [t for t in txs if t.currency == user.currency]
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
        if user is not None:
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
        if ledger is None or existing.currency != ledger.period.currency:
            raise CurrencyMismatchError(
                f"Transaction currency {existing.currency} is not the active ledger currency."
            )
        updated = Transaction(
            transaction_id=existing.transaction_id,
            uid=uid,
            effective_at=existing.effective_at,
            recorded_at=existing.recorded_at,
            tx_type=existing.tx_type,
            status=TransactionStatus(body.get("status", existing.status.value)),
            amount_minor=(
                _require_strict_int(body["amount_minor"], "amount_minor")
                if "amount_minor" in body
                else existing.amount_minor
            ),
            currency=existing.currency,
            category_id=str(body.get("category_id", existing.category_id)),
            essential_flag=bool(body.get("essential_flag", existing.essential_flag)),
            linked_ref_id=existing.linked_ref_id,
            idempotency_key=existing.idempotency_key,
            description=str(body.get("description", existing.description)),
        )
        ledger.replace_transaction(updated)
        self._repo.save_transaction(updated)
        if (
            "category_id" in body
            and body.get("save_override", True)
            and updated.description.strip()
            and updated.category_id in UNIVERSAL_CATEGORIES
        ):
            cat = self._categorizer_for(uid)
            cat.add_override(updated.description, updated.category_id)
            for norm_pat, mapped_cat in cat._overrides.items():
                self._repo.save_category_override(uid, norm_pat, mapped_cat)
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
        if ledger is None or existing.currency != ledger.period.currency:
            raise CurrencyMismatchError(
                f"Transaction currency {existing.currency} is not the active ledger currency."
            )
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
            amount_minor=_require_strict_int(body["amount_minor"], "amount_minor"),
            currency=body.get("currency", ledger.period.currency),
            status=ObligationStatus(body.get("status", "pending")),
            linked_transaction_id=body.get("linked_transaction_id"),
            description=str(body.get("description", "")),
        )
        ledger.add_obligation(ob)
        self._repo.save_obligation(ob)
        self._audit(uid, "POST /v1/obligations", 201)
        return ApiResponse(201, {"obligation_id": ob.obligation_id})

    def _patch_obligation(self, uid: str, ob_id: str, body: dict) -> ApiResponse:
        existing = self._repo.get_obligation(uid, ob_id)
        if existing is None:
            return ApiResponse(404, {"error": "not_found"})
        updated = Obligation(
            obligation_id=existing.obligation_id,
            uid=uid,
            due_date=date.fromisoformat(body["due_date"]) if "due_date" in body else existing.due_date,
            amount_minor=(
                _require_strict_int(body["amount_minor"], "amount_minor")
                if "amount_minor" in body
                else existing.amount_minor
            ),
            currency=existing.currency,
            status=ObligationStatus(body.get("status", existing.status.value)),
            linked_transaction_id=body.get("linked_transaction_id", existing.linked_transaction_id),
            description=str(body.get("description", existing.description)),
        )
        self._repo.save_obligation(updated)
        self._audit(uid, "PATCH /v1/obligations", 200)
        return ApiResponse(200, {"obligation_id": ob_id, "status": updated.status.value})

    def _post_reconcile(self, uid: str, body: dict) -> ApiResponse:
        ledger = self._load_ledger(uid)
        if ledger is None:
            return ApiResponse(400, {"error": "budget_not_initialized"})
        user = self._get_or_init_user(uid)
        as_of_raw = body.get("as_of")
        snap_as_of = (
            datetime.fromisoformat(str(as_of_raw))
            if as_of_raw
            else datetime.now(ZoneInfo(user.timezone))
        )
        if snap_as_of.tzinfo is None:
            raise ValidationError("as_of must be timezone-aware.")
        snapshot = BalanceSnapshot(
            uid=uid,
            as_of=snap_as_of,
            total_allocated_cash_minor=_require_strict_int(
                body["total_allocated_cash_minor"], "total_allocated_cash_minor"
            ),
            earmarked_savings_minor=_require_strict_int(
                body.get("earmarked_savings_minor", 0), "earmarked_savings_minor"
            ),
            currency=str(body.get("currency", ledger.period.currency)),
        )
        summary = ledger.summarize(snap_as_of, snapshot=snapshot)
        self._repo.save_balance_snapshot(snapshot)
        self._audit(uid, "POST /v1/reconcile", 200)
        return ApiResponse(
            200,
            {
                "uid": uid,
                "reconciled_cash_minor": summary.reconciled_cash_minor,
                "realized_balance_minor": summary.realized_balance_minor,
                "reconciliation_mismatch": summary.reconciliation_mismatch,
            },
        )

    def _get_obligations(self, uid: str) -> ApiResponse:
        user = self._repo.get_user(uid)
        obs = self._repo.list_obligations(uid)
        if user is not None:
            obs = [ob for ob in obs if ob.currency == user.currency]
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
        if user is not None:
            self._audit(uid, "GET /v1/obligations", 200)
        return ApiResponse(200, {"obligations": items})

    def _build_ledger_series(
        self,
        ledger: Ledger,
        user: UserProfile,
        cutoff: datetime,
    ) -> list[DailyObservation]:
        """Build causal daily history across all retained budget periods up to ``cutoff``."""
        tz = ZoneInfo(user.timezone)
        as_of_date = cutoff.astimezone(tz).date()
        txs = list(ledger._transactions.values())
        history_start = ledger.period.period_start
        zero_dates: set[date] = set()
        observed_dates = {as_of_date}
        for zero_day in self._repo.list_confirmed_zero_dates(user.uid):
            if zero_day <= as_of_date:
                zero_dates.add(zero_day)
                observed_dates.add(zero_day)
                if zero_day < history_start:
                    history_start = zero_day
        for tx in txs:
            source_obs = tx.source_observed_at if tx.source_observed_at is not None else tx.recorded_at
            if tx.recorded_at <= cutoff and source_obs <= cutoff:
                tx_day = tx.effective_at.astimezone(tz).date()
                if tx_day <= as_of_date:
                    observed_dates.add(tx_day)
                    if tx_day < history_start:
                        history_start = tx_day
        return build_daily_series(
            txs,
            history_start,
            as_of_date,
            user.timezone,
            observed_dates,
            confirmed_zero_dates=zero_dates,
            as_of_cutoff=cutoff,
        )

    def _get_recommendation(
        self,
        uid: str,
        as_of: datetime | None = None,
        force_model_outage: bool = False,
        policy_name: str | None = None,
    ) -> ApiResponse:
        ledger = self._load_ledger(uid)
        if ledger is None:
            return ApiResponse(404, {"error": "budget_not_found"})
        user = self._get_or_init_user(uid)
        cutoff = as_of or datetime.now(ZoneInfo(user.timezone))
        snap = self._repo.get_balance_snapshot(uid, currency=ledger.period.currency)
        active_snap = (
            snap
            if snap is not None
            and snap.currency == ledger.period.currency
            and ledger.period.period_start <= snap.as_of.astimezone(ZoneInfo(user.timezone)).date() <= cutoff.astimezone(ZoneInfo(user.timezone)).date()
            else None
        )
        summary = ledger.summarize(cutoff, snapshot=active_snap)
        selected_policy = OptimizerPolicy(policy_name) if policy_name else OptimizerPolicy.P3_UNCERTAINTY_OPT

        base_rec = recommend_daily_cap(user, ledger.period, summary)
        target_profile: list[int] | None = None
        uncertainty_buffer = 0
        forecast_used = False
        forecast_model = EwmaBaselineForecaster.model_name
        forecast_version: str | None = None
        forecast_cache_hit = False
        fallback_reason: str | None = None

        if force_model_outage:
            fallback_reason = "FORECAST_OUTAGE_FALLBACK"
        elif base_rec.status != PlanStatus.FEASIBLE or base_rec.remaining_days <= 0:
            fallback_reason = f"BASE_STATUS_{base_rec.status.value.upper()}"
        else:
            try:
                series = self._build_ledger_series(ledger, user, cutoff)
                profile: ForecastHorizonProfile = forecast_horizon_profile(
                    series,
                    horizon_days=base_rec.remaining_days,
                    target_field="flexible_spend_minor",
                    region_code=user.country,
                    model_store=self._model_store,
                    uid=uid,
                    allow_background=True,
                    currency=ledger.period.currency,
                )
                forecast_model = profile.model_name
                forecast_version = profile.model_version
                forecast_cache_hit = profile.cache_hit
                if profile.reliable:
                    target_profile = list(profile.target_profile_minor)
                    if selected_policy == OptimizerPolicy.P3_UNCERTAINTY_OPT:
                        uncertainty_buffer = compute_bounded_uncertainty_buffer(
                            profile.uncertainty_spread_minor,
                            base_rec.free_flexible_budget_minor,
                        )
                    forecast_used = True
                else:
                    fallback_reason = profile.fallback_reason or "UNRELIABLE_FORECAST"
            except Exception:
                fallback_reason = "FORECAST_ERROR_FALLBACK"
                target_profile = None
                uncertainty_buffer = 0

        plan = optimize_rolling_horizon(
            user,
            ledger.period,
            summary,
            policy=selected_policy,
            target_profile_minor=target_profile,
            uncertainty_buffer_minor=uncertainty_buffer,
        )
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
                "policy": plan.policy.value,
                "optimizer_status": plan.optimizer_status,
                "used_fallback": plan.used_fallback,
                "forecast_used": forecast_used,
                "forecast_model": forecast_model,
                "forecast_model_version": forecast_version,
                "forecast_cache_hit": forecast_cache_hit,
                "forecast_fallback_reason": fallback_reason,
                "region_code": user.country,
                "region_support": user.region_support_status.value,
                "uncertainty_buffer_minor": uncertainty_buffer,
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
        series = self._build_ledger_series(ledger, user, cutoff)
        pred = forecast_next_day(
            series,
            region_code=user.country,
            model_store=self._model_store,
            uid=uid,
            allow_background=True,
            currency=ledger.period.currency,
        )
        self._audit(uid, "GET /v1/forecasts", 200)
        fc_status = (
            "ok"
            if user.region_support_status == RegionSupportStatus.VALIDATED
            else user.region_support_status.value
        )
        note = (
            "Predicted spending is NOT an affordable spending cap."
            if user.region_support_status == RegionSupportStatus.VALIDATED
            else (
                f"Region {user.country} ({user.region_support_status.value}) has no validated multi-user ML model; "
                "forecast is advisory only and never overrides deterministic caps."
            )
        )
        return ApiResponse(
            200,
            {
                "status": fc_status,
                "region_code": user.country,
                "region_support": user.region_support_status.value,
                "model_name": pred.model_name,
                "predicted_flexible_minor": pred.point_minor,
                "q10_minor": pred.q10_minor,
                "q50_minor": pred.q50_minor,
                "q90_minor": pred.q90_minor,
                "note": note,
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
            if self._repo.get_user(uid) is not None:
                self._audit(uid, "GET /v1/export?format=csv", 200)
            return ApiResponse(200, buf.getvalue(), content_type="text/csv")

        if self._repo.get_user(uid) is not None:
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
        if self._repo.get_user(uid) is None:
            return ApiResponse(404, {"error": "account_not_found", "detail": "Initialize account before saving consent."})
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

    def _post_confirm_zero_day(self, uid: str, body: dict) -> ApiResponse:
        if self._repo.get_user(uid) is None:
            return ApiResponse(404, {"error": "account_not_found", "detail": "Initialize account before confirming zero-spend days."})
        day_str = str(body.get("date", "")).strip()
        if not day_str:
            raise ValidationError("date is required in YYYY-MM-DD format.")
        day = date.fromisoformat(day_str)
        self._repo.add_confirmed_zero_date(uid, day)
        self._audit(uid, "POST /v1/days/confirm-zero", 200)
        return ApiResponse(200, {"uid": uid, "date": day.isoformat(), "confirmed_zero_spend": True})

    def _delete_account(self, uid: str) -> ApiResponse:
        with self._lock_for(uid):
            # Invalidate active sessions, cancel/tombstone ML jobs, and purge all stored user records.
            self._record_deleted_session_epoch(uid, int(time.time()))
            if hasattr(self._verifier, "revoke_user"):
                self._verifier.revoke_user(uid)  # type: ignore[attr-defined]
            self._repo.delete_user_data(uid)
            self._model_store.invalidate(uid)
        with self._locks_guard:
            self._user_locks.pop(uid, None)
        return ApiResponse(200, {"uid": uid, "deleted": True})
