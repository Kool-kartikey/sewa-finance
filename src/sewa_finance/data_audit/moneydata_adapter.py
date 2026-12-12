"""Source-specific adapter for MoneyData (Mendeley DOI 10.17632/dnxtg6n4rv.1)."""

from __future__ import annotations

import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

from sewa_finance.data_audit.canonical import (
    CanonicalLoadResult,
    CanonicalTransaction,
    DataQualityReport,
)
from sewa_finance.domain.models import Transaction, TransactionStatus, TransactionType
from sewa_finance.forecast.features import DailyObservationState, build_daily_series

UK_TZ = ZoneInfo("Europe/London")

_CATEGORY_MAP: dict[str, str] = {
    "groceries": "food_groceries",
    "food shopping": "food_groceries",
    "dine out": "food_groceries",
    "travel": "transport",
    "bills": "housing_utilities",
    "rent": "housing_utilities",
    "mortgage": "debt_obligations",
    "home improvement": "housing_utilities",
    "services/home improvement": "housing_utilities",
    "services": "other_unknown",
    "insurance": "health_insurance",
    "health": "health_insurance",
    "fitness": "health_insurance",
    "amazon": "shopping_leisure",
    "other shopping": "shopping_leisure",
    "entertainment": "shopping_leisure",
    "clothes": "shopping_leisure",
    "hotels": "shopping_leisure",
    "others": "other_unknown",
}

_ESSENTIAL_RAW_CATEGORIES = {
    "groceries",
    "food shopping",
    "bills",
    "rent",
    "mortgage",
    "insurance",
    "health",
}


@dataclass(frozen=True)
class MoneyDataLoadResult:
    """Normalized MoneyData transactions plus audit counts."""

    transactions: list[Transaction]
    total_raw_rows: int
    skipped_empty_rows: int
    date_min: date | None
    date_max: date | None
    observed_dates: set[date]


def _to_pence(raw_val: str) -> int:
    s = raw_val.strip()
    if not s:
        return 0
    try:
        dec = Decimal(s)
    except InvalidOperation:
        return 0
    return int((dec * Decimal("100")).to_integral_value())


def load_moneydata_xlsx(xlsx_path: str | Path, uid: str = "moneydata_uk_01") -> MoneyDataLoadResult:
    """Parse laramee26openBankTransactionData.xlsx into canonical GBP Transactions."""
    path = Path(xlsx_path)
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(path) as zf:
        ss = [
            "".join(si.itertext())
            for si in ET.fromstring(zf.read("xl/sharedStrings.xml")).findall(".//m:si", ns)
        ]
        rows = ET.fromstring(zf.read("xl/worksheets/sheet1.xml")).findall(".//m:row", ns)

    transactions: list[Transaction] = []
    observed_dates: set[date] = set()
    skipped = 0

    for idx, row in enumerate(rows[1:], start=1):
        cells: dict[str, str] = {}
        for c in row.findall("m:c", ns):
            ref = "".join(ch for ch in c.attrib["r"] if ch.isalpha())
            t = c.attrib.get("t")
            v = c.find("m:v", ns)
            cells[ref] = (ss[int(v.text)] if t == "s" else v.text) if v is not None else ""

        d_str = cells.get("B", "").strip()
        if not d_str:
            skipped += 1
            continue
        try:
            tx_date = datetime.strptime(d_str, "%d/%m/%Y").date()
        except ValueError:
            skipped += 1
            continue

        debit_p = _to_pence(cells.get("E", ""))
        credit_p = _to_pence(cells.get("F", ""))
        if debit_p == 0 and credit_p == 0:
            skipped += 1
            continue

        raw_cat = cells.get("H", "").strip()
        raw_cat_l = raw_cat.lower()
        raw_type = cells.get("C", "").strip().upper()

        if raw_cat_l == "savings":
            tx_type = TransactionType.SAVINGS_TRANSFER
            amount_p = debit_p if debit_p > 0 else credit_p
        elif raw_cat_l == "account transfer" or raw_type == "TFR":
            tx_type = TransactionType.TRANSFER
            amount_p = debit_p if debit_p > 0 else credit_p
        elif raw_cat_l in {"travel reimbursement", "safety deposit return"}:
            tx_type = TransactionType.REFUND
            amount_p = credit_p if credit_p > 0 else debit_p
        elif credit_p > 0 and debit_p == 0:
            tx_type = TransactionType.INCOME
            amount_p = credit_p
        else:
            tx_type = TransactionType.EXPENSE
            amount_p = debit_p

        dt = datetime.combine(tx_date, time(12, 0), tzinfo=UK_TZ)
        observed_dates.add(tx_date)
        transactions.append(
            Transaction(
                transaction_id=f"md_{cells.get('A', '').strip() or idx}",
                uid=uid,
                effective_at=dt,
                recorded_at=dt,
                tx_type=tx_type,
                status=TransactionStatus.SETTLED,
                amount_minor=amount_p,
                currency="GBP",
                category_id=_CATEGORY_MAP.get(raw_cat_l, "other_unknown"),
                essential_flag=(raw_cat_l in _ESSENTIAL_RAW_CATEGORIES),
                description=raw_cat,
            )
        )

    return MoneyDataLoadResult(
        transactions=transactions,
        total_raw_rows=max(0, len(rows) - 1),
        skipped_empty_rows=skipped,
        date_min=min(observed_dates) if observed_dates else None,
        date_max=max(observed_dates) if observed_dates else None,
        observed_dates=observed_dates,
    )


class MoneyDataAdapter:
    """Canonical FinancialDataAdapter for MoneyData (UK/GBP single retail account)."""

    source_id = "moneydata_mendeley"
    entity_granularity = "individual"

    def __init__(
        self,
        xlsx_path: str | Path,
        uid: str = "moneydata_uk_01",
        ingested_at: datetime | None = None,
    ) -> None:
        self.xlsx_path = Path(xlsx_path)
        self.uid = uid
        self.ingested_at = ingested_at or datetime(2026, 12, 11, 0, 0, tzinfo=timezone.utc)

    def load(self) -> CanonicalLoadResult:
        raw = load_moneydata_xlsx(self.xlsx_path, uid=self.uid)
        tx_type_counts: Counter[str] = Counter()
        category_counts: Counter[str] = Counter()
        canonical_txs: list[CanonicalTransaction] = []

        for tx in raw.transactions:
            tx_type_counts[tx.tx_type.value] += 1
            category_counts[tx.category_id] += 1
            canonical_txs.append(
                CanonicalTransaction(
                    transaction_id=tx.transaction_id,
                    entity_id=tx.uid,
                    entity_granularity="individual",
                    region_code="GB",
                    event_occurred_at=tx.effective_at,
                    source_observed_at=tx.effective_at,
                    ingested_at=self.ingested_at,
                    corrected_at=None,
                    tx_type=tx.tx_type.value,
                    original_currency=tx.currency,
                    original_amount_minor=tx.amount_minor,
                    user_confirmed_essential=None,
                    global_category=tx.category_id,
                    regional_subcategory=tx.description.lower().replace(" ", "_") or None,
                    observation_completeness=DailyObservationState.PARTIAL,
                    description=tx.description,
                )
            )

        series = (
            build_daily_series(
                raw.transactions,
                raw.date_min,
                raw.date_max,
                "Europe/London",
                raw.observed_dates,
                partial_dates=raw.observed_dates,
            )
            if raw.date_min is not None and raw.date_max is not None
            else []
        )
        state_counts = Counter(obs.observation_state for obs in series)
        span_days = float((raw.date_max - raw.date_min).days + 1) if raw.date_min and raw.date_max else 0.0

        report = DataQualityReport(
            source_id=self.source_id,
            entity_granularity="individual",
            region_code="GB",
            currency="GBP",
            total_raw_rows=raw.total_raw_rows,
            parsed_rows=len(raw.transactions),
            skipped_or_malformed_rows=raw.skipped_empty_rows,
            unknown_type_rows=0,
            correction_event_rows=0,
            distinct_entities=1,
            date_min=raw.date_min.isoformat() if raw.date_min else None,
            date_max=raw.date_max.isoformat() if raw.date_max else None,
            median_span_days=span_days,
            complete_days=state_counts.get(DailyObservationState.COMPLETE, 0),
            partial_days=state_counts.get(DailyObservationState.PARTIAL, 0),
            confirmed_zero_days=state_counts.get(DailyObservationState.CONFIRMED_ZERO, 0),
            missing_days=state_counts.get(DailyObservationState.MISSING, 0),
            unknown_days=state_counts.get(DailyObservationState.UNKNOWN, 0),
            tx_type_counts=dict(tx_type_counts),
            category_counts=dict(category_counts),
            notes=(
                "Single anonymized UK/GBP retail account (cannot support multi-user or India claims).",
                "Active transaction days are marked PARTIAL; absent days are marked MISSING (absent != confirmed zero).",
                "~1,771 rows lack raw category labels and map to other_unknown.",
            ),
        )
        return CanonicalLoadResult(
            source_id=self.source_id,
            entity_granularity="individual",
            transactions=tuple(canonical_txs),
            daily_series_by_entity={self.uid: series},
            quality_report=report,
        )
