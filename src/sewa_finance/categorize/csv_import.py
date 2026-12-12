"""Safe CSV statement parser, classifier, and preview/deduplication engine.

Note on privacy: pattern-based PII redaction removes common personal identifiers
(emails, UPI VPAs, phone/account numbers, PAN-like tokens) before storage or upload,
but regex redaction does NOT guarantee complete anonymization.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from sewa_finance.categorize.rules import UNIVERSAL_CATEGORIES, RuleCategorizer
from sewa_finance.domain.models import TransactionType
from sewa_finance.domain.money import minor_unit_factor, normalize_currency

_ESSENTIAL_CATEGORIES = frozenset(
    {"food_groceries", "health_insurance", "housing_utilities", "debt_obligations"}
)

_EARNED_INCOME_RE = re.compile(
    r"\b(salary|payroll|stipend|wages|honorarium|pension|paycheck|freelance\s+payout|stipend)\b",
    re.IGNORECASE,
)
_INTERNAL_TRANSFER_RE = re.compile(
    r"\b(self\s+transfer|own\s+account|internal\s+transfer|neft\s+self|imps\s+self|"
    r"account\s+transfer|wallet\s+top\s*-?up|upi\s+lite|sweep\s+in|sweep\s+out|transfer\s+between)\b",
    re.IGNORECASE,
)
_SAVINGS_TRANSFER_RE = re.compile(
    r"\b(savings\s+transfer|savings\s+pot|recurring\s+deposit|fixed\s+deposit|"
    r"\bfd\b|\brd\b|\bppf\b|\bsip\b|mutual\s+fund\s+sip|goal\s+transfer)\b",
    re.IGNORECASE,
)
_REFUND_RE = re.compile(
    r"\b(refund|reversal|reversed|chargeback|merchant\s+return|order\s+cancel(?:led)?\s+credit)\b",
    re.IGNORECASE,
)
_DEBT_PROCEED_RE = re.compile(
    r"\b(loan\s+disbursal|loan\s+proceeds?|borrowed\s+funds?|credit\s+line\s+draw|"
    r"overdraft\s+draw|bnpl\s+disbursal|cash\s+advance)\b",
    re.IGNORECASE,
)

_CURRENCY_SYMBOL_MAP: tuple[tuple[str, str], ...] = (
    ("₹", "INR"),
    ("RS.", "INR"),
    ("INR", "INR"),
    ("US$", "USD"),
    ("$", "USD"),
    ("USD", "USD"),
    ("£", "GBP"),
    ("GBP", "GBP"),
    ("€", "EUR"),
    ("EUR", "EUR"),
    ("¥", "JPY"),
    ("JPY", "JPY"),
)

_MONTH_NAMES = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}


def redact_csv_description(raw: str) -> str:
    """Pattern-based PII minimization and formula neutralization (not complete anonymization)."""
    cleaned = raw.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
    cleaned = re.sub(r"[\w.+-]+@[\w.-]+", "[upi-or-email]", cleaned)
    cleaned = re.sub(r"\b[A-Z]{5}\d{4}[A-Z]\b", "[id]", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(?:[xX*]{2,}\d{2,}|\+?\d[\d\s-]{5,}\d)\b", "[ref]", cleaned)
    cleaned = re.sub(r"^[=+\-@\t]+", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:180]


def parse_statement_date(raw: str, date_format: str = "DMY") -> date | None:
    """Parse ISO or regional statement dates with strict calendar validation."""
    s = raw.strip()
    if not s:
        return None

    # ISO YYYY-MM-DD or YYYY/MM/DD or full ISO datetime
    m_iso = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[T\s].*)?$", s)
    if m_iso:
        try:
            return date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        except ValueError:
            return None

    # DD-MMM-YYYY or DD MMM YYYY
    m_mon = re.match(r"^(\d{1,2})[-\s/]([A-Za-z]{3,4})[-\s/](\d{4})$", s)
    if m_mon:
        mon = _MONTH_NAMES.get(m_mon.group(2).lower())
        if mon is not None:
            try:
                return date(int(m_mon.group(3)), mon, int(m_mon.group(1)))
            except ValueError:
                return None

    # Numeric slash/dash date: DD/MM/YYYY or MM/DD/YYYY
    m_num = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$", s)
    if m_num:
        a, b, y = int(m_num.group(1)), int(m_num.group(2)), int(m_num.group(3))
        fmt = date_format.upper()
        if fmt == "MDY":
            month, day = a, b
        else:
            # DMY default for IN/GB; also if a > 12 it must be day
            day, month = a, b
        try:
            return date(y, month, day)
        except ValueError:
            return None

    return None


def _extract_amount_and_currency(raw: str) -> tuple[Decimal | None, str | None, int]:
    """Extract numeric magnitude, optional currency code, and sign (+1/-1) from an amount cell."""
    s = raw.strip()
    if not s:
        return None, None, 0

    sign = 1
    if s.startswith("(") and s.endswith(")"):
        sign = -1
        s = s[1:-1].strip()
    if re.search(r"\bDR\b$", s, re.IGNORECASE):
        sign = -1
        s = re.sub(r"\bDR\b$", "", s, flags=re.IGNORECASE).strip()
    elif re.search(r"\bCR\b$", s, re.IGNORECASE):
        sign = 1
        s = re.sub(r"\bCR\b$", "", s, flags=re.IGNORECASE).strip()

    if s.startswith("-"):
        sign = -1
        s = s[1:].strip()
    elif s.startswith("+"):
        sign = 1
        s = s[1:].strip()

    detected_curr: str | None = None
    upper_s = s.upper()
    for sym, code in _CURRENCY_SYMBOL_MAP:
        if sym in upper_s:
            detected_curr = code
            s = re.sub(re.escape(sym), "", s, flags=re.IGNORECASE).strip()
            break

    s = s.replace(",", "").replace(" ", "")
    if not re.match(r"^\d+(?:\.\d+)?$", s):
        return None, detected_curr, 0
    try:
        dec = Decimal(s)
    except InvalidOperation:
        return None, detected_curr, 0
    return dec, detected_curr, sign


def _to_minor_units(dec: Decimal, currency: str) -> int | None:
    factor = minor_unit_factor(currency)
    scaled = dec * Decimal(factor)
    if scaled != scaled.to_integral_value():
        return None
    return int(scaled)


@dataclass(frozen=True)
class CsvImportRow:
    """Single parsed and classified row ready for user review or commit."""

    row_number: int
    transaction_id: str
    idempotency_key: str
    effective_at: str
    iso_date: str
    direction: str  # "credit" | "debit"
    proposed_type: str  # TransactionType.value or "unknown"
    requires_confirmation: bool
    confirmation_reason: str | None
    amount_minor: int
    currency: str
    category_id: str
    essential_flag: bool
    description: str
    linked_ref_id: str | None = None


@dataclass(frozen=True)
class CsvRejectedRow:
    """Rejected CSV row with explicit error reason."""

    row_number: int
    reason_code: str
    reason: str
    redacted_snippet: str


@dataclass(frozen=True)
class CsvImportPreview:
    """Structured preview distinguishing safe ready rows, unresolved rows, and rejected rows."""

    total_rows: int
    ready_rows: tuple[CsvImportRow, ...]
    unresolved_rows: tuple[CsvImportRow, ...]
    rejected_rows: tuple[CsvRejectedRow, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "total_rows": self.total_rows,
            "ready_count": len(self.ready_rows),
            "unresolved_count": len(self.unresolved_rows),
            "rejected_count": len(self.rejected_rows),
            "ready_rows": [asdict(r) for r in self.ready_rows],
            "unresolved_rows": [asdict(r) for r in self.unresolved_rows],
            "rejected_rows": [asdict(r) for r in self.rejected_rows],
        }


def _classify_row(
    direction: str,
    explicit_type: str,
    description: str,
) -> tuple[str, bool, str | None]:
    """Classify a CSV transaction safely. Never silently treat generic credits as earned income."""
    raw_t = explicit_type.strip().lower()
    if raw_t in {"income", "salary", "wages", "payroll", "earned_income"}:
        return TransactionType.INCOME.value, False, None
    if raw_t in {"transfer", "self_transfer", "internal_transfer"}:
        return TransactionType.TRANSFER.value, False, None
    if raw_t in {"savings_transfer", "savings"}:
        return TransactionType.SAVINGS_TRANSFER.value, False, None
    if raw_t in {"debt_proceed", "debt_proceeds", "loan"}:
        return TransactionType.DEBT_PROCEED.value, True, "Verify borrowed funds are debt proceeds, not earned income."
    if raw_t in {"refund", "reversal"}:
        return TransactionType.REFUND.value, True, "Confirm refund and link to original expense transaction if applicable."
    if raw_t in {"expense", "debit", "withdrawal"}:
        if _INTERNAL_TRANSFER_RE.search(description):
            return TransactionType.TRANSFER.value, False, None
        if _SAVINGS_TRANSFER_RE.search(description):
            return TransactionType.SAVINGS_TRANSFER.value, False, None
        return TransactionType.EXPENSE.value, False, None

    # No explicit domain type provided -> inspect direction + description conservatively
    if _INTERNAL_TRANSFER_RE.search(description):
        return TransactionType.TRANSFER.value, False, None
    if _SAVINGS_TRANSFER_RE.search(description):
        return TransactionType.SAVINGS_TRANSFER.value, False, None
    if _DEBT_PROCEED_RE.search(description):
        return (
            TransactionType.DEBT_PROCEED.value,
            True,
            "Description suggests debt/loan proceeds; confirm so borrowed cash is not counted as earned income.",
        )
    if _REFUND_RE.search(description):
        return (
            TransactionType.REFUND.value,
            True,
            "Description suggests a refund/reversal; link to the original expense or confirm classification.",
        )

    if direction == "debit":
        return TransactionType.EXPENSE.value, False, None

    # Credit / positive inflow without explicit type
    if _EARNED_INCOME_RE.search(description):
        return TransactionType.INCOME.value, False, None

    return (
        "unknown",
        True,
        "Generic credit entry cannot be assumed earned income. Confirm whether it is Earned Income, Internal Transfer, Refund, Savings Transfer, or Debt Proceeds.",
    )


def parse_and_preview_csv(
    csv_text: str,
    target_currency: str,
    timezone_name: str = "Asia/Kolkata",
    date_format: str = "DMY",
    categorizer: RuleCategorizer | None = None,
) -> CsvImportPreview:
    """Parse RFC 4180 CSV statement safely into ready, unresolved, and rejected rows."""
    expected_currency = normalize_currency(target_currency)
    tz = ZoneInfo(timezone_name)
    cat_engine = categorizer or RuleCategorizer()

    reader = csv.reader(io.StringIO(csv_text))
    rows = [r for r in reader if any(cell.strip() for cell in r)]
    if len(rows) < 2:
        return CsvImportPreview(0, (), (), ())

    headers = [h.strip().lower() for h in rows[0]]

    def find_col(patterns: tuple[str, ...]) -> int:
        for idx, h in enumerate(headers):
            tokens = [t for t in re.split(r"[^a-z0-9]+", h) if t]
            for p in patterns:
                if len(p) <= 3:
                    if p in tokens or h == p:
                        return idx
                elif p in h:
                    return idx
        return -1

    date_col = find_col(("date", "effective"))
    desc_col = find_col(("description", "narration", "particular", "remark", "note", "memo"))
    debit_col = find_col(("debit", "withdrawal", "dr", "spent", "outflow"))
    credit_col = find_col(("credit", "deposit", "cr", "inflow"))
    amount_col = find_col(("amount",))
    type_col = find_col(("tx_type", "transaction_type", "type", "dr_cr"))
    cat_col = find_col(("category",))
    curr_col = find_col(("currency", "ccy"))
    ref_col = find_col(("utr", "reference", "ref_id", "txn_id", "transaction_id", "cheque"))

    if date_col < 0 or (amount_col < 0 and debit_col < 0 and credit_col < 0):
        return CsvImportPreview(
            total_rows=len(rows) - 1,
            ready_rows=(),
            unresolved_rows=(),
            rejected_rows=(
                CsvRejectedRow(
                    row_number=1,
                    reason_code="MISSING_REQUIRED_COLUMNS",
                    reason="CSV must include a Date column and Amount (or Debit/Credit) columns.",
                    redacted_snippet=redact_csv_description(",".join(rows[0])),
                ),
            ),
        )

    ready: list[CsvImportRow] = []
    unresolved: list[CsvImportRow] = []
    rejected: list[CsvRejectedRow] = []
    day_bucket_counts: dict[tuple[str, str, int, str, str], int] = {}

    has_signed_negatives = False
    if amount_col >= 0 and debit_col < 0 and credit_col < 0:
        for cols in rows[1:]:
            raw_amt_cell = cols[amount_col].strip() if amount_col < len(cols) else ""
            _, _, sgn = _extract_amount_and_currency(raw_amt_cell)
            if sgn < 0:
                has_signed_negatives = True
                break

    for row_idx, cols in enumerate(rows[1:], start=2):
        def cell(idx: int) -> str:
            return cols[idx].strip() if 0 <= idx < len(cols) else ""

        snippet = redact_csv_description(" | ".join(c for c in cols if c.strip()))
        parsed_date = parse_statement_date(cell(date_col), date_format=date_format)
        if parsed_date is None:
            rejected.append(
                CsvRejectedRow(
                    row_number=row_idx,
                    reason_code="INVALID_DATE",
                    reason=f"Unrecognized or invalid calendar date for {date_format} format.",
                    redacted_snippet=snippet,
                )
            )
            continue

        row_curr_cell = cell(curr_col)
        row_currency: str | None = None
        if row_curr_cell:
            try:
                row_currency = normalize_currency(row_curr_cell)
            except Exception:
                rejected.append(
                    CsvRejectedRow(
                        row_number=row_idx,
                        reason_code="INVALID_CURRENCY",
                        reason=f"Invalid currency code {row_curr_cell!r}.",
                        redacted_snippet=snippet,
                    )
                )
                continue
            if row_currency != expected_currency:
                rejected.append(
                    CsvRejectedRow(
                        row_number=row_idx,
                        reason_code="CURRENCY_MISMATCH",
                        reason=f"Row currency {row_currency} does not match ledger currency {expected_currency}.",
                        redacted_snippet=snippet,
                    )
                )
                continue

        direction = ""
        amount_dec: Decimal | None = None
        cell_curr: str | None = None

        if debit_col >= 0 or credit_col >= 0:
            dr_dec, dr_curr, _ = _extract_amount_and_currency(cell(debit_col)) if debit_col >= 0 else (None, None, 0)
            cr_dec, cr_curr, _ = _extract_amount_and_currency(cell(credit_col)) if credit_col >= 0 else (None, None, 0)
            dr_pos = dr_dec is not None and dr_dec > 0
            cr_pos = cr_dec is not None and cr_dec > 0
            if dr_pos and cr_pos:
                rejected.append(
                    CsvRejectedRow(
                        row_number=row_idx,
                        reason_code="AMBIGUOUS_DEBIT_AND_CREDIT",
                        reason="Both debit and credit columns contain positive amounts on the same row.",
                        redacted_snippet=snippet,
                    )
                )
                continue
            if cr_pos:
                direction = "credit"
                amount_dec = cr_dec
                cell_curr = cr_curr
            elif dr_pos:
                direction = "debit"
                amount_dec = dr_dec
                cell_curr = dr_curr
        elif amount_col >= 0:
            amt_dec, amt_curr, sign = _extract_amount_and_currency(cell(amount_col))
            if amt_dec is not None and amt_dec > 0:
                amount_dec = amt_dec
                cell_curr = amt_curr
                raw_t = cell(type_col).lower()
                if sign < 0 or raw_t in {"debit", "dr", "expense", "withdrawal"}:
                    direction = "debit"
                elif (
                    cell(amount_col).lstrip().startswith("+")
                    or (has_signed_negatives and sign > 0 and raw_t == "")
                    or raw_t in {"credit", "cr", "income", "refund", "transfer", "savings_transfer", "debt_proceed"}
                ):
                    direction = "credit"
                else:
                    direction = "debit"

        if amount_dec is None or amount_dec <= 0:
            rejected.append(
                CsvRejectedRow(
                    row_number=row_idx,
                    reason_code="INVALID_AMOUNT",
                    reason="Row has missing, zero, or unparseable amount.",
                    redacted_snippet=snippet,
                )
            )
            continue

        if cell_curr is not None and cell_curr != expected_currency:
            rejected.append(
                CsvRejectedRow(
                    row_number=row_idx,
                    reason_code="CURRENCY_MISMATCH",
                    reason=f"Amount currency {cell_curr} does not match ledger currency {expected_currency}.",
                    redacted_snippet=snippet,
                )
            )
            continue

        amount_minor = _to_minor_units(amount_dec, expected_currency)
        if amount_minor is None or amount_minor <= 0:
            rejected.append(
                CsvRejectedRow(
                    row_number=row_idx,
                    reason_code="INVALID_MINOR_PRECISION",
                    reason=f"Amount {amount_dec} exceeds minor-unit precision for {expected_currency}.",
                    redacted_snippet=snippet,
                )
            )
            continue

        safe_desc = redact_csv_description(cell(desc_col))
        explicit_type = cell(type_col)
        proposed_type, needs_confirm, confirm_reason = _classify_row(direction, explicit_type, safe_desc)

        raw_cat = cell(cat_col)
        if raw_cat and raw_cat in UNIVERSAL_CATEGORIES:
            category_id = raw_cat
        elif proposed_type == TransactionType.EXPENSE.value:
            category_id = cat_engine.predict(safe_desc).category_id
        elif proposed_type == TransactionType.DEBT_PROCEED.value:
            category_id = "debt_obligations"
        else:
            category_id = "other_unknown"

        iso_date = parsed_date.isoformat()
        effective_dt = datetime(parsed_date.year, parsed_date.month, parsed_date.day, 12, 0, tzinfo=tz)

        # Deterministic deduplication key invariant to overlapping/reordered statements,
        # while preserving genuine identical transactions on the same day via per-day occurrence seq.
        bank_ref = cell(ref_col)
        if bank_ref:
            fp_input = f"ref|{iso_date}|{direction}|{amount_minor}|{expected_currency}|{bank_ref.lower()}"
        else:
            norm_desc = re.sub(r"\s+", " ", safe_desc.lower()).strip()
            bucket_key = (iso_date, direction, amount_minor, expected_currency, norm_desc)
            seq = day_bucket_counts.get(bucket_key, 0) + 1
            day_bucket_counts[bucket_key] = seq
            fp_input = f"day|{iso_date}|{direction}|{amount_minor}|{expected_currency}|{norm_desc}|{seq}"

        fp_hash = hashlib.sha256(fp_input.encode("utf-8")).hexdigest()[:20]
        tx_id = f"csv-{iso_date}-{fp_hash}"
        idem_key = f"idem-csv2-{fp_hash}"

        item = CsvImportRow(
            row_number=row_idx,
            transaction_id=tx_id,
            idempotency_key=idem_key,
            effective_at=effective_dt.isoformat(),
            iso_date=iso_date,
            direction=direction,
            proposed_type=proposed_type,
            requires_confirmation=needs_confirm,
            confirmation_reason=confirm_reason,
            amount_minor=amount_minor,
            currency=expected_currency,
            category_id=category_id,
            essential_flag=(proposed_type == TransactionType.EXPENSE.value and category_id in _ESSENTIAL_CATEGORIES),
            description=safe_desc,
        )
        if needs_confirm:
            unresolved.append(item)
        else:
            ready.append(item)

    return CsvImportPreview(
        total_rows=len(rows) - 1,
        ready_rows=tuple(ready),
        unresolved_rows=tuple(unresolved),
        rejected_rows=tuple(rejected),
    )
