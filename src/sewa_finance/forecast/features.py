"""Leakage-free daily observation series and rolling-origin temporal splits."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sewa_finance.domain.models import Transaction, TransactionStatus, TransactionType


@dataclass(frozen=True)
class DailyObservation:
    """Daily spending observation distinguishing known zero from missing day."""

    day: date
    observed: bool
    flexible_spend_minor: int | None
    essential_spend_minor: int | None


def build_daily_series(
    transactions: list[Transaction],
    start_date: date,
    end_date: date,
    tz_name: str,
    observed_dates: set[date],
) -> list[DailyObservation]:
    """Aggregate settled expenses per local day without future-recording leakage.

    Only transactions with recorded_at <= end of local day `d` are included for day `d`.
    Dates not in `observed_dates` are marked observed=False with None amounts.
    """
    tz = ZoneInfo(tz_name)
    series: list[DailyObservation] = []
    cur = start_date
    while cur <= end_date:
        if cur not in observed_dates:
            series.append(
                DailyObservation(
                    day=cur,
                    observed=False,
                    flexible_spend_minor=None,
                    essential_spend_minor=None,
                )
            )
            cur += timedelta(days=1)
            continue

        cutoff_dt = datetime.combine(cur, time(23, 59, 59, 999999), tzinfo=tz)
        flex = 0
        ess = 0
        for tx in transactions:
            if tx.status != TransactionStatus.SETTLED or tx.tx_type != TransactionType.EXPENSE:
                continue
            if tx.recorded_at > cutoff_dt:
                continue
            tx_day = tx.effective_at.astimezone(tz).date()
            if tx_day == cur:
                if tx.essential_flag:
                    ess += tx.amount_minor
                else:
                    flex += tx.amount_minor

        series.append(
            DailyObservation(
                day=cur,
                observed=True,
                flexible_spend_minor=flex,
                essential_spend_minor=ess,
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
