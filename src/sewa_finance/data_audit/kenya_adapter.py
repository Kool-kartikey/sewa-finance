"""Canonical adapter for Kenya Financial Diaries (doi:10.7910/DVN/JF8YST).

License boundary: Academic/scientific research only; no redistribution or commercial
use without FSD Kenya written agreement. Raw files stay strictly in gitignored data/raw/.
"""

from __future__ import annotations

import csv
import statistics
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

from sewa_finance.data_audit.canonical import (
    CanonicalLoadResult,
    CanonicalTransaction,
    DataQualityReport,
)
from sewa_finance.domain.models import TransactionType
from sewa_finance.forecast.features import DailyObservation, DailyObservationState

KE_TZ = ZoneInfo("Africa/Nairobi")

_FAMILY_TO_GLOBAL: dict[str, str] = {
    "food": "food_groceries",
    "water": "housing_utilities",
    "energy": "housing_utilities",
    "housing": "housing_utilities",
    "rent": "housing_utilities",
    "communications": "housing_utilities",
    "cleaning materials": "housing_utilities",
    "transportation": "transport",
    "health": "health_insurance",
    "medical": "health_insurance",
    "education": "education_work",
    "self-employment": "education_work",
    "agriculture": "education_work",
    "casual/temp employment": "education_work",
    "regular employment": "education_work",
    "informal p2p": "family_support_gifts",
    "resources received": "family_support_gifts",
    "gifts": "family_support_gifts",
    "informal group": "debt_obligations",
    "mobile money": "other_unknown",
    "informal savings: keep money at home": "other_unknown",
    "cash": "other_unknown",
}

_ESSENTIAL_HINTS = frozenset({"food_groceries", "housing_utilities", "health_insurance"})


def _parse_ddmmmyyyy(raw: str) -> date | None:
    s = raw.strip()
    if not s:
        return None
    try:
        return datetime.strptime(s, "%d%b%Y").date()
    except ValueError:
        return None


def _to_kes_cents(raw: str) -> int | None:
    s = raw.strip()
    if not s:
        return None
    try:
        dec = Decimal(s)
    except InvalidOperation:
        return None
    if dec < 0:
        dec = -dec
    return int((dec * Decimal("100")).to_integral_value())


def _classify_kenya_row(class_desc: str, direction: str, family_desc: str) -> str:
    c = class_desc.lower()
    d = direction.strip().lower()
    f = family_desc.lower()

    if "borrowing, lending, savings" in c:
        if "savings" in f or "keep money at home" in f:
            return TransactionType.SAVINGS_TRANSFER.value
        if d == "inflow":
            return TransactionType.DEBT_PROCEED.value
        if d == "outflow":
            return TransactionType.TRANSFER.value
        return "unknown"

    if "cash (cash on hand" in c:
        return TransactionType.TRANSFER.value

    if "operational" in c:
        if d == "outflow":
            return TransactionType.EXPENSE.value
        if d == "inflow":
            return "unknown"
        return "unknown"

    if "income" in c:
        if d == "inflow":
            return TransactionType.INCOME.value
        if d == "outflow":
            # Agricultural or business operating expenses
            return TransactionType.EXPENSE.value
        return "unknown"

    if "asset purchase or sale" in c:
        if d == "outflow":
            return TransactionType.EXPENSE.value
        if d == "inflow":
            return "unknown"

    return "unknown"


class KenyaDiariesAdapter:
    """Adapter for Kenya Financial Diaries All Transactions (298 households, KES)."""

    source_id = "kenya_financial_diaries"
    entity_granularity = "household"

    def __init__(
        self,
        tab_path: str | Path,
        ingested_at: datetime | None = None,
        max_rows: int | None = None,
        include_transactions: bool = True,
    ) -> None:
        self.tab_path = Path(tab_path)
        self.ingested_at = ingested_at or datetime(2026, 12, 12, 5, 30, tzinfo=timezone.utc)
        self.max_rows = max_rows
        self.include_transactions = include_transactions

    def load(self) -> CanonicalLoadResult:
        transactions: list[CanonicalTransaction] = []
        tx_type_counts: Counter[str] = Counter()
        category_counts: Counter[str] = Counter()

        hh_bounds: dict[str, tuple[date | None, date | None]] = {}
        hh_day_spend: dict[str, dict[date, tuple[int, int]]] = defaultdict(lambda: defaultdict(lambda: (0, 0)))

        total_rows = 0
        parsed_rows = 0
        skipped_rows = 0
        unknown_type_rows = 0
        correction_rows = 0
        min_d: date | None = None
        max_d: date | None = None

        with self.tab_path.open("r", encoding="utf-8", errors="replace") as fh:
            reader = csv.DictReader(fh, delimiter="\t")
            for idx, row in enumerate(reader, start=1):
                if self.max_rows is not None and idx > self.max_rows:
                    break
                total_rows += 1

                hh_id = (row.get("hh_ids") or "").strip()
                trx_date = _parse_ddmmmyyyy(row.get("trx_date") or "")
                amt_minor = _to_kes_cents(row.get("trx_value_kes") or "")
                if not hh_id or trx_date is None or amt_minor is None or amt_minor <= 0:
                    skipped_rows += 1
                    continue

                parsed_rows += 1
                if min_d is None or trx_date < min_d:
                    min_d = trx_date
                if max_d is None or trx_date > max_d:
                    max_d = trx_date

                first_hh = _parse_ddmmmyyyy(row.get("first_trx_date_hh") or "") or trx_date
                last_hh = _parse_ddmmmyyyy(row.get("last_trx_date_hh") or "") or trx_date
                prev_b = hh_bounds.get(hh_id)
                if prev_b is None:
                    hh_bounds[hh_id] = (first_hh, last_hh)
                else:
                    hh_bounds[hh_id] = (
                        min(prev_b[0] or first_hh, first_hh, trx_date),
                        max(prev_b[1] or last_hh, last_hh, trx_date),
                    )

                int_date = _parse_ddmmmyyyy(row.get("int_date") or "") or trx_date
                is_cleaning = "06=cleaning" in (row.get("interview_designation") or "").lower()
                if is_cleaning:
                    correction_rows += 1

                class_desc = (row.get("trx_class_desc") or "").strip()
                family_desc = (row.get("trx_family_desc") or "").strip()
                direction = (row.get("trx_direction") or "").strip()

                tx_type = _classify_kenya_row(class_desc, direction, family_desc)
                if tx_type == "unknown":
                    unknown_type_rows += 1
                tx_type_counts[tx_type] += 1

                global_cat = _FAMILY_TO_GLOBAL.get(family_desc.lower(), "other_unknown")
                category_counts[global_cat] += 1

                if tx_type == TransactionType.EXPENSE.value:
                    prev_flex, prev_ess = hh_day_spend[hh_id][trx_date]
                    if global_cat in _ESSENTIAL_HINTS:
                        hh_day_spend[hh_id][trx_date] = (prev_flex, prev_ess + amt_minor)
                    else:
                        hh_day_spend[hh_id][trx_date] = (prev_flex + amt_minor, prev_ess)

                if self.include_transactions:
                    ev_dt = datetime.combine(trx_date, time(12, 0), tzinfo=KE_TZ)
                    obs_dt = datetime.combine(int_date, time(18, 0), tzinfo=KE_TZ)
                    corr_dt = obs_dt if is_cleaning else None
                    transactions.append(
                        CanonicalTransaction(
                            transaction_id=(row.get("trx_id") or "").strip() or f"ke_{idx}",
                            entity_id=hh_id,
                            entity_granularity="household",
                            region_code="KE",
                            event_occurred_at=ev_dt,
                            source_observed_at=obs_dt,
                            ingested_at=self.ingested_at,
                            corrected_at=corr_dt,
                            tx_type=tx_type,
                            original_currency="KES",
                            original_amount_minor=amt_minor,
                            user_confirmed_essential=None,
                            global_category=global_cat,
                            regional_subcategory=family_desc.lower().replace(" ", "_") or None,
                            observation_completeness=DailyObservationState.PARTIAL,
                            description=family_desc or class_desc,
                        )
                    )

        daily_series_by_entity: dict[str, list[DailyObservation]] = {}
        complete_days = 0
        partial_days = 0
        confirmed_zero_days = 0
        missing_days = 0
        unknown_days = 0
        spans: list[int] = []

        for hh_id, (start_d, end_d) in hh_bounds.items():
            if start_d is None or end_d is None:
                continue
            spans.append((end_d - start_d).days + 1)
            day_map = hh_day_spend[hh_id]
            series: list[DailyObservation] = []
            cur = start_d
            while cur <= end_d:
                if cur in day_map:
                    flex, ess = day_map[cur]
                    series.append(
                        DailyObservation(
                            day=cur,
                            observed=True,
                            flexible_spend_minor=flex,
                            essential_spend_minor=ess,
                            observation_state=DailyObservationState.PARTIAL,
                        )
                    )
                    partial_days += 1
                else:
                    # Fortnightly diary interviews do not confirm every absent day as true zero spend
                    series.append(
                        DailyObservation(
                            day=cur,
                            observed=False,
                            flexible_spend_minor=None,
                            essential_spend_minor=None,
                            observation_state=DailyObservationState.MISSING,
                        )
                    )
                    missing_days += 1
                cur += timedelta(days=1)
            daily_series_by_entity[hh_id] = series

        report = DataQualityReport(
            source_id=self.source_id,
            entity_granularity="household",
            region_code="KE",
            currency="KES",
            total_raw_rows=total_rows,
            parsed_rows=parsed_rows,
            skipped_or_malformed_rows=skipped_rows,
            unknown_type_rows=unknown_type_rows,
            correction_event_rows=correction_rows,
            distinct_entities=len(hh_bounds),
            date_min=min_d.isoformat() if min_d else None,
            date_max=max_d.isoformat() if max_d else None,
            median_span_days=float(statistics.median(spans)) if spans else 0.0,
            complete_days=complete_days,
            partial_days=partial_days,
            confirmed_zero_days=confirmed_zero_days,
            missing_days=missing_days,
            unknown_days=unknown_days,
            tx_type_counts=dict(tx_type_counts),
            category_counts=dict(category_counts),
            notes=(
                "Household-level diary observations (298 households, KES), not individual urban bank ledgers.",
                "Active transaction days are marked PARTIAL; unobserved days inside observation windows are marked MISSING rather than CONFIRMED_ZERO.",
                "user_confirmed_essential is None because dataset lacks user-confirmed essential flags.",
                "06=Cleaning interview rows carry corrected_at timestamps for post-hoc enumerator corrections.",
            ),
        )

        return CanonicalLoadResult(
            source_id=self.source_id,
            entity_granularity="household",
            transactions=tuple(transactions),
            daily_series_by_entity=daily_series_by_entity,
            quality_report=report,
        )
