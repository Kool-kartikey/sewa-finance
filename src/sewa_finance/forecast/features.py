"""Leakage-free daily observation series and rolling-origin temporal splits."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import Enum
from zoneinfo import ZoneInfo

from sewa_finance.domain.models import Transaction, TransactionStatus, TransactionType


class DailyObservationState(str, Enum):
    """Explicit daily observation completeness semantics.

    Never assume a day is ``COMPLETE`` merely because one transaction was recorded.
    """

    COMPLETE = "complete"
    PARTIAL = "partial"
    CONFIRMED_ZERO = "confirmed_zero"
    MISSING = "missing"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class DailyObservation:
    """Daily spending observation distinguishing complete, partial, confirmed zero, and missing."""

    day: date
    observed: bool
    flexible_spend_minor: int | None
    essential_spend_minor: int | None
    observation_state: DailyObservationState = DailyObservationState.UNKNOWN

    @property
    def is_complete_for_training(self) -> bool:
        return self.observation_state in {
            DailyObservationState.COMPLETE,
            DailyObservationState.CONFIRMED_ZERO,
        }


def build_daily_series(
    transactions: list[Transaction],
    start_date: date,
    end_date: date,
    tz_name: str,
    observed_dates: set[date],
    *,
    complete_dates: set[date] | None = None,
    confirmed_zero_dates: set[date] | None = None,
    partial_dates: set[date] | None = None,
    as_of_cutoff: datetime | None = None,
) -> list[DailyObservation]:
    """Aggregate settled expenses per local day with causal historical reconstruction.

    Separates ingestion time (``recorded_at``) from source observation time
    (``source_observed_at``, defaulting to ``recorded_at``):
    - Historical imports ingested by ``as_of_cutoff`` (or ``end_date``) with
      ``source_observed_at <= end of day cur`` are causally included for day ``cur``.
    - Late-reported live entries with ``source_observed_at > end of day cur`` are
      excluded from day ``cur`` (preventing look-ahead leakage).
    - Days with recorded transactions but no explicit completeness confirmation
      are marked ``PARTIAL`` unless listed in ``complete_dates``.
    """
    tz = ZoneInfo(tz_name)
    model_as_of = as_of_cutoff or datetime.combine(end_date, time(23, 59, 59, 999999), tzinfo=tz)
    complete_set = complete_dates or set()
    zero_set = confirmed_zero_dates or set()
    partial_set = partial_dates or set()

    series: list[DailyObservation] = []
    cur = start_date
    while cur <= end_date:
        cutoff_dt = datetime.combine(cur, time(23, 59, 59, 999999), tzinfo=tz)

        if cur not in observed_dates and cur not in zero_set and cur not in complete_set and cur not in partial_set:
            series.append(
                DailyObservation(
                    day=cur,
                    observed=False,
                    flexible_spend_minor=None,
                    essential_spend_minor=None,
                    observation_state=DailyObservationState.MISSING,
                )
            )
            cur += timedelta(days=1)
            continue

        flex = 0
        ess = 0
        tx_count = 0
        for tx in transactions:
            if tx.status != TransactionStatus.SETTLED or tx.tx_type != TransactionType.EXPENSE:
                continue
            # Ingestion gate: never use records ingested after the forecast cutoff
            if tx.recorded_at > model_as_of:
                continue
            # Causal observation gate: exclude late-observed entries not yet known at end of day `cur`
            source_obs = tx.source_observed_at if tx.source_observed_at is not None else tx.recorded_at
            if source_obs > cutoff_dt:
                continue
            tx_day = tx.effective_at.astimezone(tz).date()
            if tx_day == cur:
                tx_count += 1
                if tx.essential_flag:
                    ess += tx.amount_minor
                else:
                    flex += tx.amount_minor

        if cur in zero_set and tx_count == 0:
            state = DailyObservationState.CONFIRMED_ZERO
        elif cur in complete_set:
            state = DailyObservationState.COMPLETE
        elif cur in partial_set:
            state = DailyObservationState.PARTIAL
        elif tx_count > 0:
            # Never assume a day is COMPLETE merely because >=1 transaction was recorded
            state = DailyObservationState.PARTIAL
        else:
            state = DailyObservationState.COMPLETE if cur in observed_dates else DailyObservationState.UNKNOWN

        series.append(
            DailyObservation(
                day=cur,
                observed=True,
                flexible_spend_minor=flex,
                essential_spend_minor=ess,
                observation_state=state,
            )
        )
        cur += timedelta(days=1)
    return series


def rolling_origin_cutoffs(
    series_len: int,
    min_train_days: int,
    step: int = 1,
) -> list[tuple[int, int]]:
    """Return (train_end_idx, target_idx) pairs for strictly causal next-day evaluation."""
    if min_train_days < 1 or step < 1:
        raise ValueError("min_train_days and step must be >= 1.")
    return [
        (t - 1, t)
        for t in range(min_train_days, series_len, step)
    ]
