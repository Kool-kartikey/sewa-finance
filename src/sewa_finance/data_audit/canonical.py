"""Canonical financial data adapter interface and data-quality reporting schema."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Literal, Protocol

from sewa_finance.domain.models import Transaction, TransactionStatus, TransactionType
from sewa_finance.forecast.features import DailyObservation, DailyObservationState


@dataclass(frozen=True)
class CanonicalTransaction:
    """Source-agnostic canonical transaction separating all 4 timestamps, types, and provenance."""

    transaction_id: str
    entity_id: str
    entity_granularity: Literal["individual", "household"]
    region_code: str
    event_occurred_at: datetime
    source_observed_at: datetime
    ingested_at: datetime
    corrected_at: datetime | None
    tx_type: str  # TransactionType.value or "unknown"
    original_currency: str
    original_amount_minor: int
    user_confirmed_essential: bool | None
    global_category: str
    regional_subcategory: str | None
    observation_completeness: DailyObservationState
    status: str = TransactionStatus.SETTLED.value
    description: str = ""

    def to_domain_transaction(self) -> Transaction | None:
        """Convert to domain Transaction when tx_type is a valid settled/pending/reversed type."""
        try:
            t_type = TransactionType(self.tx_type)
        except ValueError:
            return None
        return Transaction(
            transaction_id=self.transaction_id,
            uid=self.entity_id,
            effective_at=self.event_occurred_at,
            recorded_at=self.ingested_at,
            source_observed_at=self.source_observed_at,
            corrected_at=self.corrected_at,
            tx_type=t_type,
            status=TransactionStatus(self.status),
            amount_minor=self.original_amount_minor,
            currency=self.original_currency,
            category_id=self.global_category,
            essential_flag=bool(self.user_confirmed_essential) if self.user_confirmed_essential is not None else False,
            description=self.description,
        )


@dataclass(frozen=True)
class DataQualityReport:
    """Reproducible data-quality metrics for an audited dataset."""

    source_id: str
    entity_granularity: Literal["individual", "household"]
    region_code: str
    currency: str
    total_raw_rows: int
    parsed_rows: int
    skipped_or_malformed_rows: int
    unknown_type_rows: int
    correction_event_rows: int
    distinct_entities: int
    date_min: str | None
    date_max: str | None
    median_span_days: float
    complete_days: int
    partial_days: int
    confirmed_zero_days: int
    missing_days: int
    unknown_days: int
    tx_type_counts: dict[str, int]
    category_counts: dict[str, int]
    notes: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class CanonicalLoadResult:
    """Normalized records, per-entity daily observation series, and data-quality report."""

    source_id: str
    entity_granularity: Literal["individual", "household"]
    transactions: tuple[CanonicalTransaction, ...]
    daily_series_by_entity: dict[str, list[DailyObservation]]
    quality_report: DataQualityReport


class FinancialDataAdapter(Protocol):
    """Reusable adapter contract for external and internal financial datasets."""

    source_id: str
    entity_granularity: Literal["individual", "household"]

    def load(self) -> CanonicalLoadResult:
        """Load and normalize source records into canonical transactions and daily series."""
