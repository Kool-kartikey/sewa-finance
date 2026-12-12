import { parseMajorToMinor } from "./money";
import type {
  CsvPreviewResult,
  CsvPreviewRow,
  CsvProposedTxType,
  CsvRejectedRow,
  TransactionCreatePayload,
  TxType,
} from "./types";

const ESSENTIAL_AUTO_HINTS = new Set([
  "food_groceries",
  "health_insurance",
  "housing_utilities",
  "debt_obligations",
]);

const EARNED_INCOME_RE = /\b(salary|payroll|stipend|wages|honorarium|pension|paycheck|freelance\s+payout)\b/i;
const INTERNAL_TRANSFER_RE = /\b(self\s+transfer|own\s+account|internal\s+transfer|neft\s+self|imps\s+self|account\s+transfer|wallet\s+top\s*-?up|upi\s+lite|sweep\s+in|sweep\s+out|transfer\s+between)\b/i;
const SAVINGS_TRANSFER_RE = /\b(savings\s+transfer|savings\s+pot|recurring\s+deposit|fixed\s+deposit|\bfd\b|\brd\b|\bppf\b|\bsip\b|mutual\s+fund\s+sip|goal\s+transfer)\b/i;
const REFUND_RE = /\b(refund|reversal|reversed|chargeback|merchant\s+return|order\s+cancel(?:led)?\s+credit)\b/i;
const DEBT_PROCEED_RE = /\b(loan\s+disbursal|loan\s+proceeds?|borrowed\s+funds?|credit\s+line\s+draw|overdraft\s+draw|bnpl\s+disbursal|cash\s+advance)\b/i;

const CURRENCY_PATTERNS: Array<[RegExp, string]> = [
  [/₹|rs\.?|\bINR\b/i, "INR"],
  [/US\$|\$|\bUSD\b/i, "USD"],
  [/£|\bGBP\b/i, "GBP"],
  [/€|\bEUR\b/i, "EUR"],
  [/¥|\bJPY\b/i, "JPY"],
];

const MONTH_MAP: Record<string, number> = {
  jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6,
  jul: 7, aug: 8, sep: 9, sept: 9, oct: 10, nov: 11, dec: 12,
};

/**
 * Pattern-based local PII minimization and CSV formula neutralization before upload.
 * Note: regex redaction reduces personal identifiers (UPI IDs, emails, phone/account/PAN tokens)
 * but does NOT constitute complete anonymization.
 */
export function stripLocalPii(raw: string): string {
  return raw
    .replace(/\r?\n/g, " ")
    .replace(/[\w.+-]+@[\w.-]+/g, "[upi-or-email]")
    .replace(/\b[A-Z]{5}\d{4}[A-Z]\b/gi, "[id]")
    .replace(/\b(?:[xX*]{2,}\d{2,}|\+?\d[\d\s-]{5,}\d)\b/g, "[ref]")
    .replace(/^[=+\-@\t]+/, "")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 180);
}

/** Full RFC 4180 CSV parser supporting quoted multiline fields and escaped quotes. */
export function parseCsvRecords(csvText: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let inQuotes = false;

  for (let i = 0; i < csvText.length; i++) {
    const ch = csvText[i];
    if (inQuotes) {
      if (ch === '"') {
        if (csvText[i + 1] === '"') {
          cell += '"';
          i++;
        } else {
          inQuotes = false;
        }
      } else {
        cell += ch;
      }
      continue;
    }

    if (ch === '"') {
      inQuotes = true;
    } else if (ch === ",") {
      row.push(cell.trim());
      cell = "";
    } else if (ch === "\r" || ch === "\n") {
      if (ch === "\r" && csvText[i + 1] === "\n") {
        i++;
      }
      row.push(cell.trim());
      if (row.some((c) => c.length > 0)) {
        rows.push(row);
      }
      row = [];
      cell = "";
    } else {
      cell += ch;
    }
  }

  row.push(cell.trim());
  if (row.some((c) => c.length > 0)) {
    rows.push(row);
  }
  return rows;
}

function isValidCalendarDate(y: number, m: number, d: number): boolean {
  if (y < 1970 || y > 2100 || m < 1 || m > 12 || d < 1 || d > 31) return false;
  const dt = new Date(Date.UTC(y, m - 1, d));
  return dt.getUTCFullYear() === y && dt.getUTCMonth() === m - 1 && dt.getUTCDate() === d;
}

export function normalizeDateIso(rawDate: string, dateFormat: string = "DMY"): string | null {
  const s = rawDate.trim();
  if (!s) return null;

  const iso = /^(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[T\s].*)?$/.exec(s);
  if (iso) {
    const y = Number(iso[1]);
    const m = Number(iso[2]);
    const d = Number(iso[3]);
    if (!isValidCalendarDate(y, m, d)) return null;
    return `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
  }

  const mon = /^(\d{1,2})[-\s/]([A-Za-z]{3,4})[-\s/](\d{4})$/.exec(s);
  if (mon) {
    const d = Number(mon[1]);
    const m = MONTH_MAP[mon[2].toLowerCase()];
    const y = Number(mon[3]);
    if (!m || !isValidCalendarDate(y, m, d)) return null;
    return `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
  }

  const num = /^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$/.exec(s);
  if (num) {
    const a = Number(num[1]);
    const b = Number(num[2]);
    const y = Number(num[3]);
    const fmt = dateFormat.toUpperCase();
    const m = fmt === "MDY" ? a : b;
    const d = fmt === "MDY" ? b : a;
    if (!isValidCalendarDate(y, m, d)) return null;
    return `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
  }

  return null;
}

export function formatLocalNoonIso(isoDate: string): string {
  const [y, m, d] = isoDate.split("-").map(Number);
  const localNoon = new Date(y, (m || 1) - 1, d || 1, 12, 0, 0);
  const offsetMin = -localNoon.getTimezoneOffset();
  const sign = offsetMin >= 0 ? "+" : "-";
  const absMin = Math.abs(offsetMin);
  const hh = String(Math.floor(absMin / 60)).padStart(2, "0");
  const mm = String(absMin % 60).padStart(2, "0");
  return `${isoDate}T12:00:00${sign}${hh}:${mm}`;
}

function extractAmountCell(
  raw: string,
  targetCurrency: string
): { minor: number | null; sign: number; detectedCurrency: string | null } {
  let s = raw.trim();
  if (!s) return { minor: null, sign: 0, detectedCurrency: null };

  let sign = 1;
  if (s.startsWith("(") && s.endsWith(")")) {
    sign = -1;
    s = s.slice(1, -1).trim();
  }
  if (/\bDR\b$/i.test(s)) {
    sign = -1;
    s = s.replace(/\bDR\b$/i, "").trim();
  } else if (/\bCR\b$/i.test(s)) {
    sign = 1;
    s = s.replace(/\bCR\b$/i, "").trim();
  }
  if (s.startsWith("-")) {
    sign = -1;
    s = s.slice(1).trim();
  } else if (s.startsWith("+")) {
    sign = 1;
    s = s.slice(1).trim();
  }

  let detectedCurrency: string | null = null;
  for (const [pat, code] of CURRENCY_PATTERNS) {
    if (pat.test(s)) {
      detectedCurrency = code;
      s = s.replace(pat, "").trim();
      break;
    }
  }

  const minor = parseMajorToMinor(s, targetCurrency);
  return { minor, sign, detectedCurrency };
}

function classifySafeRow(
  direction: "credit" | "debit",
  explicitType: string,
  desc: string
): { proposedType: CsvProposedTxType; requiresConfirmation: boolean; reason: string | null } {
  const raw = explicitType.trim().toLowerCase();
  if (["income", "salary", "wages", "payroll", "earned_income"].includes(raw)) {
    return { proposedType: "income", requiresConfirmation: false, reason: null };
  }
  if (["transfer", "self_transfer", "internal_transfer"].includes(raw)) {
    return { proposedType: "transfer", requiresConfirmation: false, reason: null };
  }
  if (["savings_transfer", "savings"].includes(raw)) {
    return { proposedType: "savings_transfer", requiresConfirmation: false, reason: null };
  }
  if (["debt_proceed", "debt_proceeds", "loan"].includes(raw)) {
    return {
      proposedType: "debt_proceed",
      requiresConfirmation: true,
      reason: "Verify borrowed funds are debt proceeds, not earned income.",
    };
  }
  if (["refund", "reversal"].includes(raw)) {
    return {
      proposedType: "refund",
      requiresConfirmation: true,
      reason: "Confirm refund and link to an original expense if applicable.",
    };
  }
  if (["expense", "debit", "withdrawal"].includes(raw)) {
    if (INTERNAL_TRANSFER_RE.test(desc)) return { proposedType: "transfer", requiresConfirmation: false, reason: null };
    if (SAVINGS_TRANSFER_RE.test(desc)) return { proposedType: "savings_transfer", requiresConfirmation: false, reason: null };
    return { proposedType: "expense", requiresConfirmation: false, reason: null };
  }

  if (INTERNAL_TRANSFER_RE.test(desc)) return { proposedType: "transfer", requiresConfirmation: false, reason: null };
  if (SAVINGS_TRANSFER_RE.test(desc)) return { proposedType: "savings_transfer", requiresConfirmation: false, reason: null };
  if (DEBT_PROCEED_RE.test(desc)) {
    return {
      proposedType: "debt_proceed",
      requiresConfirmation: true,
      reason: "Description suggests debt/loan proceeds; confirm so borrowed cash is not counted as earned income.",
    };
  }
  if (REFUND_RE.test(desc)) {
    return {
      proposedType: "refund",
      requiresConfirmation: true,
      reason: "Description suggests a refund/reversal; confirm classification or link to an expense.",
    };
  }
  if (direction === "debit") {
    return { proposedType: "expense", requiresConfirmation: false, reason: null };
  }
  if (EARNED_INCOME_RE.test(desc)) {
    return { proposedType: "income", requiresConfirmation: false, reason: null };
  }

  return {
    proposedType: "unknown",
    requiresConfirmation: true,
    reason: "Generic credit entry cannot be assumed earned income. Confirm classification before importing.",
  };
}

function stableHashHex(input: string): string {
  // Deterministic 64-bit FNV-1a pair for browser-sync synchronous hashing without crypto.subtle await
  let h1 = 0x811c9dc5;
  let h2 = 0x9e3779b9;
  for (let i = 0; i < input.length; i++) {
    const c = input.charCodeAt(i);
    h1 ^= c;
    h1 = Math.imul(h1, 0x01000193);
    h2 ^= c;
    h2 = Math.imul(h2, 0x85ebca6b);
  }
  return (h1 >>> 0).toString(16).padStart(8, "0") + (h2 >>> 0).toString(16).padStart(8, "0");
}

export function previewPiiSafeStatementCsv(
  csvText: string,
  currency: string,
  dateFormat: string = "DMY"
): CsvPreviewResult {
  const expectedCurr = currency.trim().toUpperCase();
  const records = parseCsvRecords(csvText);
  if (records.length < 2) {
    return { total_rows: 0, ready_rows: [], unresolved_rows: [], rejected_rows: [] };
  }

  const headers = records[0].map((h) => h.toLowerCase());
  const idx = (names: string[]) =>
    headers.findIndex((h) => {
      const tokens = h.split(/[^a-z0-9]+/).filter(Boolean);
      return names.some((n) => (n.length <= 3 ? h === n || tokens.includes(n) : h.includes(n)));
    });

  const dateCol = idx(["date", "effective"]);
  const descCol = idx(["description", "narration", "particular", "remark", "note", "memo"]);
  const debitCol = idx(["debit", "withdrawal", "dr", "spent", "outflow"]);
  const creditCol = idx(["credit", "deposit", "cr", "inflow"]);
  const amountCol = idx(["amount"]);
  const typeCol = idx(["tx_type", "transaction_type", "type", "dr_cr"]);
  const catCol = idx(["category"]);
  const currCol = idx(["currency", "ccy"]);
  const refCol = idx(["utr", "reference", "ref_id", "txn_id", "transaction_id", "cheque"]);

  if (dateCol < 0 || (amountCol < 0 && debitCol < 0 && creditCol < 0)) {
    return {
      total_rows: records.length - 1,
      ready_rows: [],
      unresolved_rows: [],
      rejected_rows: [
        {
          row_number: 1,
          reason_code: "MISSING_REQUIRED_COLUMNS",
          reason: "CSV must include Date and Amount (or Debit/Credit) columns.",
          redacted_snippet: stripLocalPii(records[0].join(",")),
        },
      ],
    };
  }

  let hasSignedNegatives = false;
  if (amountCol >= 0 && debitCol < 0 && creditCol < 0) {
    for (let i = 1; i < records.length; i++) {
      const parsed = extractAmountCell(records[i][amountCol] ?? "", expectedCurr);
      if (parsed.sign < 0) {
        hasSignedNegatives = true;
        break;
      }
    }
  }

  const readyRows: CsvPreviewRow[] = [];
  const unresolvedRows: CsvPreviewRow[] = [];
  const rejectedRows: CsvRejectedRow[] = [];
  const dayBuckets = new Map<string, number>();

  for (let i = 1; i < records.length; i++) {
    const cols = records[i];
    const rowNumber = i + 1;
    const snippet = stripLocalPii(cols.filter(Boolean).join(" | "));
    const isoDate = normalizeDateIso(cols[dateCol] ?? "", dateFormat);
    if (!isoDate) {
      rejectedRows.push({
        row_number: rowNumber,
        reason_code: "INVALID_DATE",
        reason: `Unrecognized or invalid calendar date for ${dateFormat} format.`,
        redacted_snippet: snippet,
      });
      continue;
    }

    const rowCurrCell = currCol >= 0 ? (cols[currCol] ?? "").trim().toUpperCase() : "";
    if (rowCurrCell && rowCurrCell !== expectedCurr) {
      rejectedRows.push({
        row_number: rowNumber,
        reason_code: "CURRENCY_MISMATCH",
        reason: `Row currency ${rowCurrCell} does not match ledger currency ${expectedCurr}.`,
        redacted_snippet: snippet,
      });
      continue;
    }

    let direction: "credit" | "debit" = "debit";
    let amountMinor: number | null = null;
    let detectedCurr: string | null = null;

    if (debitCol >= 0 || creditCol >= 0) {
      const dr = debitCol >= 0 ? extractAmountCell(cols[debitCol] ?? "", expectedCurr) : { minor: null, sign: 0, detectedCurrency: null };
      const cr = creditCol >= 0 ? extractAmountCell(cols[creditCol] ?? "", expectedCurr) : { minor: null, sign: 0, detectedCurrency: null };
      const drPos = Boolean(dr.minor && dr.minor > 0);
      const crPos = Boolean(cr.minor && cr.minor > 0);
      if (drPos && crPos) {
        rejectedRows.push({
          row_number: rowNumber,
          reason_code: "AMBIGUOUS_DEBIT_AND_CREDIT",
          reason: "Both debit and credit columns contain positive amounts on the same row.",
          redacted_snippet: snippet,
        });
        continue;
      }
      if (crPos) {
        direction = "credit";
        amountMinor = cr.minor;
        detectedCurr = cr.detectedCurrency;
      } else if (drPos) {
        direction = "debit";
        amountMinor = dr.minor;
        detectedCurr = dr.detectedCurrency;
      }
    } else if (amountCol >= 0) {
      const rawAmt = cols[amountCol] ?? "";
      const amt = extractAmountCell(rawAmt, expectedCurr);
      if (amt.minor && amt.minor > 0) {
        amountMinor = amt.minor;
        detectedCurr = amt.detectedCurrency;
        const rawType = typeCol >= 0 ? (cols[typeCol] ?? "").toLowerCase().trim() : "";
        if (amt.sign < 0 || ["debit", "dr", "expense", "withdrawal"].includes(rawType)) {
          direction = "debit";
        } else if (
          rawAmt.trim().startsWith("+") ||
          (hasSignedNegatives && amt.sign > 0 && rawType === "") ||
          ["credit", "cr", "income", "refund", "transfer", "savings_transfer", "debt_proceed"].includes(rawType)
        ) {
          direction = "credit";
        } else {
          direction = "debit";
        }
      }
    }

    if (detectedCurr && detectedCurr !== expectedCurr) {
      rejectedRows.push({
        row_number: rowNumber,
        reason_code: "CURRENCY_MISMATCH",
        reason: `Amount currency ${detectedCurr} does not match ledger currency ${expectedCurr}.`,
        redacted_snippet: snippet,
      });
      continue;
    }

    if (!amountMinor || amountMinor <= 0) {
      rejectedRows.push({
        row_number: rowNumber,
        reason_code: "INVALID_AMOUNT",
        reason: "Row has missing, zero, or invalid minor-unit amount.",
        redacted_snippet: snippet,
      });
      continue;
    }

    const safeDesc = stripLocalPii(descCol >= 0 ? cols[descCol] ?? "" : "");
    const rawType = typeCol >= 0 ? cols[typeCol] ?? "" : "";
    const cls = classifySafeRow(direction, rawType, safeDesc);
    const rawCat = catCol >= 0 ? (cols[catCol] ?? "").trim() : "";
    const categoryId = rawCat || (cls.proposedType === "expense" ? "auto" : "other_unknown");

    const bankRef = refCol >= 0 ? (cols[refCol] ?? "").trim().toLowerCase() : "";
    let fpInput: string;
    if (bankRef) {
      fpInput = `ref|${isoDate}|${direction}|${amountMinor}|${expectedCurr}|${bankRef}`;
    } else {
      const normDesc = safeDesc.toLowerCase().replace(/\s+/g, " ").trim();
      const bucket = `${isoDate}|${direction}|${amountMinor}|${expectedCurr}|${normDesc}`;
      const seq = (dayBuckets.get(bucket) ?? 0) + 1;
      dayBuckets.set(bucket, seq);
      fpInput = `day|${bucket}|${seq}`;
    }
    const fp = stableHashHex(fpInput);
    const rowId = `csv-${isoDate}-${fp}`;

    const item: CsvPreviewRow = {
      row_number: rowNumber,
      transaction_id: rowId,
      idempotency_key: `idem-csv2-${fp}`,
      effective_at: formatLocalNoonIso(isoDate),
      iso_date: isoDate,
      direction,
      proposed_type: cls.proposedType,
      requires_confirmation: cls.requiresConfirmation,
      confirmation_reason: cls.reason,
      amount_minor: amountMinor,
      currency: expectedCurr,
      category_id: categoryId,
      essential_flag: cls.proposedType === "expense" && ESSENTIAL_AUTO_HINTS.has(categoryId),
      description: safeDesc,
    };

    if (cls.requiresConfirmation) {
      unresolvedRows.push(item);
    } else {
      readyRows.push(item);
    }
  }

  return {
    total_rows: records.length - 1,
    ready_rows: readyRows,
    unresolved_rows: unresolvedRows,
    rejected_rows: rejectedRows,
  };
}

export function previewRowToCreatePayload(
  row: CsvPreviewRow,
  resolvedType: TxType
): TransactionCreatePayload {
  return {
    transaction_id: row.transaction_id,
    effective_at: row.effective_at,
    tx_type: resolvedType,
    status: "settled",
    amount_minor: row.amount_minor,
    currency: row.currency,
    category_id: row.category_id,
    essential_flag: resolvedType === "expense" && (row.essential_flag || ESSENTIAL_AUTO_HINTS.has(row.category_id)),
    linked_ref_id: row.linked_ref_id ?? null,
    idempotency_key: row.idempotency_key,
    description: row.description,
  };
}
