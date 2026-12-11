"""Source-specific adapter for MoneyData (Mendeley DOI 10.17632/dnxtg6n4rv.1)."""

from __future__ import annotations

import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

from sewa_finance.domain.models import Transaction, TransactionStatus, TransactionType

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
