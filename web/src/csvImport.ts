import { parseMajorToMinor } from "./money";
import type { TransactionCreatePayload, TxType } from "./types";

const ESSENTIAL_AUTO_HINTS = new Set([
  "food_groceries",
  "health_insurance",
  "housing_utilities",
  "debt_obligations",
]);

/** Strip phone numbers, emails, UPI VPAs, and long account/reference numbers locally before upload. */
export function stripLocalPii(raw: string): string {
  return raw
    .replace(/[\w.+-]+@[\w.-]+/g, "[upi-id]")
    .replace(/\b(?:\+?\d[\d\s-]{8,}\d)\b/g, "[ref]")
    .replace(/^[=+\-@]+/, "")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 180);
}

function splitCsvLine(line: string): string[] {
  const cells: string[] = [];
  let cur = "";
  let inQuotes = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '"') {
      if (inQuotes && line[i + 1] === '"') {
        cur += '"';
        i++;
      } else {
        inQuotes = !inQuotes;
      }
    } else if (ch === "," && !inQuotes) {
      cells.push(cur.trim());
      cur = "";
    } else {
      cur += ch;
    }
  }
  cells.push(cur.trim());
  return cells;
}

function normalizeDateIso(rawDate: string): string | null {
  const s = rawDate.trim();
  if (/^\d{4}-\d{2}-\d{2}/.test(s)) {
    return s.slice(0, 10);
  }
  const dmy = /^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$/.exec(s);
  if (dmy) {
    const dd = dmy[1].padStart(2, "0");
    const mm = dmy[2].padStart(2, "0");
    return `${dmy[3]}-${mm}-${dd}`;
  }
  return null;
}

export function formatLocalNoonIso(isoDate: string): string {
  const offsetMin = -new Date().getTimezoneOffset();
  const sign = offsetMin >= 0 ? "+" : "-";
  const absMin = Math.abs(offsetMin);
  const hh = String(Math.floor(absMin / 60)).padStart(2, "0");
  const mm = String(absMin % 60).padStart(2, "0");
  return `${isoDate}T12:00:00${sign}${hh}:${mm}`;
}

export function parsePiiSafeStatementCsv(
  csvText: string,
  currency: string
): { payloads: TransactionCreatePayload[]; skipped: number } {
  const lines = csvText
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean);
  if (lines.length < 2) {
    return { payloads: [], skipped: 0 };
  }

  const headers = splitCsvLine(lines[0]).map((h) => h.toLowerCase());
  const idx = (names: string[]) => headers.findIndex((h) => names.some((n) => h.includes(n)));

  const dateCol = idx(["date", "effective"]);
  const descCol = idx(["description", "narration", "particular", "remark", "note"]);
  const debitCol = idx(["debit", "withdrawal", "dr", "spent", "outflow"]);
  const creditCol = idx(["credit", "deposit", "cr", "inflow"]);
  const amountCol = idx(["amount"]);
  const typeCol = idx(["tx_type", "type"]);
  const catCol = idx(["category"]);

  if (dateCol < 0 || (amountCol < 0 && debitCol < 0 && creditCol < 0)) {
    return { payloads: [], skipped: lines.length - 1 };
  }

  const payloads: TransactionCreatePayload[] = [];
  let skipped = 0;

  for (let i = 1; i < lines.length; i++) {
    const cols = splitCsvLine(lines[i]);
    const isoDate = normalizeDateIso(cols[dateCol] ?? "");
    if (!isoDate) {
      skipped++;
      continue;
    }

    let txType: TxType = "expense";
    let amountMinor: number | null = null;

    if (debitCol >= 0 || creditCol >= 0) {
      const dr = debitCol >= 0 ? parseMajorToMinor((cols[debitCol] ?? "").replace(/,/g, "")) : null;
      const cr = creditCol >= 0 ? parseMajorToMinor((cols[creditCol] ?? "").replace(/,/g, "")) : null;
      if (cr && cr > 0) {
        txType = "income";
        amountMinor = cr;
      } else if (dr && dr > 0) {
        txType = "expense";
        amountMinor = dr;
      }
    } else if (amountCol >= 0) {
      const rawAmt = (cols[amountCol] ?? "").replace(/,/g, "").trim();
      const neg = rawAmt.startsWith("-");
      const cleaned = rawAmt.replace(/^[-+]/, "");
      const parsed = parseMajorToMinor(cleaned);
      if (parsed && parsed > 0) {
        amountMinor = parsed;
        const rawType = typeCol >= 0 ? (cols[typeCol] ?? "").toLowerCase() : "";
        if (rawType === "income" || rawType === "credit" || (!neg && rawType === "cr")) {
          txType = "income";
        } else if (rawType === "refund") {
          txType = "refund";
        } else if (rawType === "transfer") {
          txType = "transfer";
        } else {
          txType = "expense";
        }
      }
    }

    if (!amountMinor || amountMinor <= 0) {
      skipped++;
      continue;
    }

    const safeDesc = stripLocalPii(descCol >= 0 ? cols[descCol] ?? "" : "");
    const rawCat = catCol >= 0 ? (cols[catCol] ?? "").trim() : "";
    const categoryId = rawCat || "auto";
    const rowId = `csv-${isoDate}-${txType}-${amountMinor}-${i}`;

    payloads.push({
      transaction_id: rowId,
      effective_at: formatLocalNoonIso(isoDate),
      tx_type: txType,
      status: "settled",
      amount_minor: amountMinor,
      currency,
      category_id: categoryId,
      essential_flag: ESSENTIAL_AUTO_HINTS.has(categoryId),
      idempotency_key: `idem-${rowId}`,
      description: safeDesc,
    });
  }

  return { payloads, skipped };
}
