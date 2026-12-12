"""Core domain entities for S.E.W.A. Finance."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sewa_finance.domain.exceptions import ValidationError
from sewa_finance.domain.money import normalize_currency


class TransactionType(str, Enum):
    """Canonical ledger event types."""

    INCOME = "income"
    EXPENSE = "expense"
    TRANSFER = "transfer"
    SAVINGS_TRANSFER = "savings_transfer"
    REFUND = "refund"
    DEBT_PROCEED = "debt_proceed"


class TransactionStatus(str, Enum):
    """Settlement lifecycle of a transaction."""

    PENDING = "pending"
    SETTLED = "settled"
    REVERSED = "reversed"


class ObligationStatus(str, Enum):
    """Lifecycle of a confirmed obligation."""

    PENDING = "pending"
    PAID = "paid"
    CANCELLED = "cancelled"


class PlanStatus(str, Enum):
    """Deterministic budget recommendation status."""

    FEASIBLE = "feasible"
    INFEASIBLE = "infeasible"
    INCOMPLETE = "incomplete"
    PERIOD_CLOSED = "period_closed"


class RegionSupportStatus(str, Enum):
    """Regional model support classification."""

    BASELINE_ONLY = "baseline_only"
    UNSUPPORTED_ML = "unsupported_ml"
    VALIDATED = "validated"


def _require_non_bool_int(value: int, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field_name} must be an integer minor-unit amount.")
    return value


@dataclass(frozen=True)
class UserProfile:
    """User localization and regional configuration."""

    uid: str
    country: str
    locale: str
    currency: str
    timezone: str
    region_support_status: RegionSupportStatus = RegionSupportStatus.BASELINE_ONLY

    def __post_init__(self) -> None:
        if not self.uid.strip():
            raise ValidationError("uid must be non-empty.")
        object.__setattr__(self, "currency", normalize_currency(self.currency))
        try:
            ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError as exc:
            raise ValidationError(f"Invalid IANA timezone: {self.timezone!r}") from exc


@dataclass(frozen=True)
class BudgetPeriod:
    """Explicit monthly/periodic budget configuration."""

    uid: str
    period_start: date
    period_end: date
    initial_declared_income_minor: int
    currency: str
    opening_allocated_minor: int = 0
    savings_rate: Decimal = Decimal("0.20")
    emergency_reserve_minor: int = 0
    future_variable_essentials_minor: int | None = None
    state_version: int = 1
    savings_rate_override_confirmed: bool = False

    def __post_init__(self) -> None:
        if self.period_end < self.period_start:
            raise ValidationError("period_end must be on or after period_start.")
        _require_non_bool_int(self.initial_declared_income_minor, "initial_declared_income_minor")
        _require_non_bool_int(self.opening_allocated_minor, "opening_allocated_minor")
        _require_non_bool_int(self.emergency_reserve_minor, "emergency_reserve_minor")
        if self.initial_declared_income_minor <= 0:
            raise ValidationError("initial_declared_income_minor must be strictly positive.")
        if self.opening_allocated_minor < 0:
            raise ValidationError("opening_allocated_minor cannot be negative.")
        if self.emergency_reserve_minor < 0:
            raise ValidationError("emergency_reserve_minor cannot be negative.")
        if self.future_variable_essentials_minor is not None:
            _require_non_bool_int(
                self.future_variable_essentials_minor, "future_variable_essentials_minor"
            )
            if self.future_variable_essentials_minor < 0:
                raise ValidationError("future_variable_essentials_minor cannot be negative.")
        if not (Decimal("0") <= self.savings_rate <= Decimal("1")):
            raise ValidationError("savings_rate must be between 0 and 1.")
        if self.savings_rate < Decimal("0.20") and not self.savings_rate_override_confirmed:
            raise ValidationError(
                "Baseline savings_rate must be >= 0.20 unless savings_rate_override_confirmed is True."
            )
        object.__setattr__(self, "currency", normalize_currency(self.currency))


@dataclass(frozen=True)
class Transaction:
    """Immutable ledger transaction record."""

    transaction_id: str
    uid: str
    effective_at: datetime
    recorded_at: datetime
    tx_type: TransactionType
    status: TransactionStatus
    amount_minor: int
    currency: str
    category_id: str = "other_unknown"
    essential_flag: bool = False
    linked_ref_id: str | None = None
    idempotency_key: str | None = None
    description: str = ""
    source_observed_at: datetime | None = None
    corrected_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.transaction_id.strip() or len(self.transaction_id) > 128:
            raise ValidationError("transaction_id must be 1..128 non-whitespace characters.")
        if not self.category_id.strip() or len(self.category_id) > 64:
            raise ValidationError("category_id must be 1..64 characters.")
        if len(self.description) > 500:
            raise ValidationError("description cannot exceed 500 characters.")
        if self.linked_ref_id is not None and len(self.linked_ref_id) > 128:
            raise ValidationError("linked_ref_id cannot exceed 128 characters.")
        if self.idempotency_key is not None and len(self.idempotency_key) > 128:
            raise ValidationError("idempotency_key cannot exceed 128 characters.")
        if self.effective_at.tzinfo is None or self.recorded_at.tzinfo is None:
            raise ValidationError("effective_at and recorded_at must be timezone-aware datetimes.")
        if self.source_observed_at is not None and self.source_observed_at.tzinfo is None:
            raise ValidationError("source_observed_at must be a timezone-aware datetime.")
        if self.corrected_at is not None and self.corrected_at.tzinfo is None:
            raise ValidationError("corrected_at must be a timezone-aware datetime.")
        _require_non_bool_int(self.amount_minor, "amount_minor")
        if self.amount_minor < 0:
            raise ValidationError("amount_minor must be non-negative.")
        object.__setattr__(self, "currency", normalize_currency(self.currency))


@dataclass(frozen=True)
class Obligation:
    """Confirmed recurring or one-off obligation."""

    obligation_id: str
    uid: str
    due_date: date
    amount_minor: int
    currency: str
    status: ObligationStatus = ObligationStatus.PENDING
    linked_transaction_id: str | None = None
    description: str = ""

    def __post_init__(self) -> None:
        if not self.obligation_id.strip() or len(self.obligation_id) > 128:
            raise ValidationError("obligation_id must be 1..128 non-whitespace characters.")
        if len(self.description) > 500:
            raise ValidationError("description cannot exceed 500 characters.")
        if self.linked_transaction_id is not None and len(self.linked_transaction_id) > 128:
            raise ValidationError("linked_transaction_id cannot exceed 128 characters.")
        _require_non_bool_int(self.amount_minor, "amount_minor")
        if self.amount_minor < 0:
            raise ValidationError("amount_minor must be non-negative.")
        object.__setattr__(self, "currency", normalize_currency(self.currency))


@dataclass(frozen=True)
class BalanceSnapshot:
    """Reconciled cash snapshot at a point in time."""

    uid: str
    as_of: datetime
    total_allocated_cash_minor: int
    earmarked_savings_minor: int
    currency: str

    def __post_init__(self) -> None:
        if self.as_of.tzinfo is None:
            raise ValidationError("BalanceSnapshot.as_of must be timezone-aware.")
        _require_non_bool_int(self.total_allocated_cash_minor, "total_allocated_cash_minor")
        _require_non_bool_int(self.earmarked_savings_minor, "earmarked_savings_minor")
        if self.total_allocated_cash_minor < 0 or self.earmarked_savings_minor < 0:
            raise ValidationError("Snapshot balances cannot be negative.")
        if self.earmarked_savings_minor > self.total_allocated_cash_minor:
            raise ValidationError("earmarked_savings_minor cannot exceed total_allocated_cash_minor.")
        object.__setattr__(self, "currency", normalize_currency(self.currency))


@dataclass(frozen=True)
class DailyRecommendation:
    """Transparent deterministic daily spending cap recommendation."""

    uid: str
    as_of_date: date
    currency: str
    status: PlanStatus
    daily_discretionary_cap_minor: int
    remaining_days: int
    conservative_resources_minor: int
    realized_balance_minor: int
    reconciled_cash_minor: int
    savings_target_minor: int
    earmarked_savings_minor: int
    unfunded_savings_minor: int
    earned_savings_minor: int
    remaining_obligations_minor: int
    future_variable_essentials_minor: int | None
    emergency_reserve_minor: int
    free_flexible_budget_minor: int
    shortfall_minor: int
    tomorrow_planned_essential_minor: int
    tomorrow_planned_obligations_minor: int
    tomorrow_total_recommended_outflow_minor: int
    reconciliation_mismatch: bool
    explanation_codes: tuple[str, ...]
    explanation: str
    conditional_future_income_minor: int = 0
    conditional_daily_cap_minor: int | None = None
    rules_version: str = "1.0.0"
