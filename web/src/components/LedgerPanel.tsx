import { useRef, useState, type ChangeEvent, type FormEvent } from "react";
import {
  CalendarCheck2,
  CalendarClock,
  Check,
  PlusCircle,
  Receipt,
  RotateCcw,
  Scale,
  Sparkles,
  Upload,
  X,
} from "lucide-react";
import { formatLocalNoonIso, previewPiiSafeStatementCsv, previewRowToCreatePayload } from "../csvImport";
import { parseMajorToMinor } from "../money";
import { usePreferences } from "../preferences";
import type {
  CategorySuggestResponse,
  CsvPreviewResult,
  ObligationCreatePayload,
  ObligationItem,
  ReconcileResponse,
  TransactionCreatePayload,
  TransactionItem,
  TxType,
} from "../types";
import { InfoTip } from "./InfoTip";

const QUICK_CATEGORIES = [
  { id: "food_groceries", essential: true },
  { id: "health_insurance", essential: true },
  { id: "housing_utilities", essential: true },
  { id: "transport", essential: false },
  { id: "education_work", essential: false },
  { id: "shopping_leisure", essential: false },
  { id: "debt_obligations", essential: true },
  { id: "other_unknown", essential: false },
];

interface LedgerPanelProps {
  currency: string;
  dateFormat?: string;
  hasBudget: boolean;
  transactions: TransactionItem[];
  obligations: ObligationItem[];
  onAddTransaction: (payload: TransactionCreatePayload) => Promise<void>;
  onImportTransactions: (payloads: TransactionCreatePayload[]) => Promise<{ created: number; deduplicated: number }>;
  onReverseTransaction: (txId: string) => Promise<void>;
  onCorrectTransactionCategory: (txId: string, categoryId: string) => Promise<void>;
  onSuggestCategory: (description: string) => Promise<CategorySuggestResponse>;
  onConfirmZeroDay: (dateIso: string) => Promise<void>;
  onAddObligation: (payload: ObligationCreatePayload) => Promise<void>;
  onUpdateObligationStatus: (obId: string, status: "paid" | "cancelled") => Promise<void>;
  onReconcileCash: (totalCashMinor: number, earmarkedMinor: number) => Promise<ReconcileResponse>;
}

export function LedgerPanel({
  currency,
  dateFormat = "DMY",
  hasBudget,
  transactions,
  obligations,
  onAddTransaction,
  onImportTransactions,
  onReverseTransaction,
  onCorrectTransactionCategory,
  onSuggestCategory,
  onConfirmZeroDay,
  onAddObligation,
  onUpdateObligationStatus,
  onReconcileCash,
}: LedgerPanelProps) {
  const { formatMoney } = usePreferences();
  const today = new Date().toISOString().slice(0, 10);
  const csvInputRef = useRef<HTMLInputElement | null>(null);

  const [txType, setTxType] = useState<TxType>("expense");
  const [txAmount, setTxAmount] = useState("");
  const [txCategory, setTxCategory] = useState("auto");
  const [txEssential, setTxEssential] = useState(false);
  const [txDate, setTxDate] = useState(today);
  const [txDesc, setTxDesc] = useState("");
  const [txError, setTxError] = useState<string | null>(null);
  const [txNotice, setTxNotice] = useState<string | null>(null);
  const [txBusy, setTxBusy] = useState(false);
  const [suggestion, setSuggestion] = useState<CategorySuggestResponse | null>(null);
  const [csvPreview, setCsvPreview] = useState<CsvPreviewResult | null>(null);
  const [csvResolutions, setCsvResolutions] = useState<Record<number, TxType | "skip">>({});

  const [obAmount, setObAmount] = useState("");
  const [obDue, setObDue] = useState(today);
  const [obDesc, setObDesc] = useState("");
  const [obError, setObError] = useState<string | null>(null);
  const [obBusy, setObBusy] = useState(false);

  const [recCashMajor, setRecCashMajor] = useState("");
  const [recSavingsMajor, setRecSavingsMajor] = useState("0.00");
  const [recResult, setRecResult] = useState<ReconcileResponse | null>(null);
  const [recError, setRecError] = useState<string | null>(null);
  const [recBusy, setRecBusy] = useState(false);

  async function handleSuggestClick() {
    if (!txDesc.trim()) {
      setTxError("Enter a description (English, Hindi, or Hinglish) to get a category suggestion.");
      return;
    }
    setTxError(null);
    try {
      const res = await onSuggestCategory(txDesc.trim());
      setSuggestion(res);
      setTxCategory(res.category_id);
      const match = QUICK_CATEGORIES.find((c) => c.id === res.category_id);
      if (match) {
        setTxEssential(match.essential);
      }
    } catch (err) {
      setTxError(err instanceof Error ? err.message : "Failed to suggest category.");
    }
  }

  async function handleCsvFile(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setTxError(null);
    setTxNotice(null);
    try {
      const text = await file.text();
      const preview = previewPiiSafeStatementCsv(text, currency, dateFormat);
      if (preview.ready_rows.length === 0 && preview.unresolved_rows.length === 0) {
        setCsvPreview(preview.rejected_rows.length > 0 ? preview : null);
        setTxError("No importable rows found. Check required Date/Amount columns or currency match.");
        return;
      }
      const initialResolutions: Record<number, TxType | "skip"> = {};
      for (const row of preview.unresolved_rows) {
        initialResolutions[row.row_number] =
          row.proposed_type === "unknown" ? "skip" : (row.proposed_type as TxType);
      }
      setCsvResolutions(initialResolutions);
      setCsvPreview(preview);
    } catch (err) {
      setTxError(err instanceof Error ? err.message : "CSV preview failed.");
    }
  }

  async function handleCommitCsvPreview() {
    if (!csvPreview) return;
    setTxBusy(true);
    setTxError(null);
    setTxNotice(null);
    try {
      const payloads: TransactionCreatePayload[] = csvPreview.ready_rows.map((r) =>
        previewRowToCreatePayload(r, r.proposed_type as TxType)
      );
      for (const row of csvPreview.unresolved_rows) {
        const chosen = csvResolutions[row.row_number] ?? "skip";
        if (chosen !== "skip") {
          payloads.push(previewRowToCreatePayload(row, chosen));
        }
      }
      if (payloads.length === 0) {
        setTxError("No rows selected for import (unresolved rows are skipped until confirmed).");
        return;
      }
      const { created, deduplicated } = await onImportTransactions(payloads);
      const skippedCount =
        csvPreview.rejected_rows.length +
        csvPreview.unresolved_rows.filter((r) => (csvResolutions[r.row_number] ?? "skip") === "skip").length;
      setCsvPreview(null);
      setCsvResolutions({});
      setTxNotice(
        `Imported ${created} new entries (${deduplicated} duplicate, ${skippedCount} skipped/rejected; local pattern redaction applied).`
      );
    } catch (err) {
      setTxError(err instanceof Error ? err.message : "CSV import failed.");
    } finally {
      setTxBusy(false);
    }
  }

  async function handleConfirmZeroClick() {
    setTxBusy(true);
    setTxError(null);
    setTxNotice(null);
    try {
      await onConfirmZeroDay(txDate);
      setTxNotice(`Confirmed zero discretionary spend for ${txDate}.`);
    } catch (err) {
      setTxError(err instanceof Error ? err.message : "Failed to confirm zero-spend day.");
    } finally {
      setTxBusy(false);
    }
  }

  async function handleReconcileSubmit(e: FormEvent) {
    e.preventDefault();
    const cashMinor = parseMajorToMinor(recCashMajor, currency);
    const savMinor = parseMajorToMinor(recSavingsMajor, currency);
    if (cashMinor === null || cashMinor < 0) {
      setRecError("Enter your current bank/wallet balance (non-negative).");
      return;
    }
    if (savMinor === null || savMinor < 0) {
      setRecError("Enter earmarked savings (non-negative).");
      return;
    }
    setRecBusy(true);
    setRecError(null);
    try {
      const res = await onReconcileCash(cashMinor, savMinor);
      setRecResult(res);
    } catch (err) {
      setRecError(err instanceof Error ? err.message : "Reconciliation failed.");
    } finally {
      setRecBusy(false);
    }
  }

  async function handleTxSubmit(e: FormEvent) {
    e.preventDefault();
    const minor = parseMajorToMinor(txAmount, currency);
    if (minor === null || minor <= 0) {
      setTxError("Enter a valid positive amount matching currency precision.");
      return;
    }
    setTxBusy(true);
    setTxError(null);
    try {
      const id = `tx-${crypto.randomUUID().slice(0, 8)}`;
      await onAddTransaction({
        transaction_id: id,
        effective_at: formatLocalNoonIso(txDate),
        tx_type: txType,
        status: "settled",
        amount_minor: minor,
        currency,
        category_id: txCategory.trim() || "other_unknown",
        essential_flag: txEssential,
        description: txDesc.trim(),
      });
      setTxAmount("");
      setTxDesc("");
      setSuggestion(null);
      setTxNotice("Transaction recorded.");
    } catch (err) {
      setTxError(err instanceof Error ? err.message : "Failed to record transaction.");
    } finally {
      setTxBusy(false);
    }
  }

  async function handleObSubmit(e: FormEvent) {
    e.preventDefault();
    const minor = parseMajorToMinor(obAmount, currency);
    if (minor === null || minor <= 0) {
      setObError("Enter a positive obligation amount.");
      return;
    }
    setObBusy(true);
    setObError(null);
    try {
      const id = `ob-${crypto.randomUUID().slice(0, 8)}`;
      await onAddObligation({
        obligation_id: id,
        due_date: obDue,
        amount_minor: minor,
        currency,
        status: "pending",
        description: obDesc.trim(),
      });
      setObAmount("");
      setObDesc("");
    } catch (err) {
      setObError(err instanceof Error ? err.message : "Failed to add obligation.");
    } finally {
      setObBusy(false);
    }
  }

  return (
    <>
      <section className="card col-7" aria-labelledby="tx-heading">
        <div className="card-header">
          <h2 id="tx-heading" className="card-title">
            <Receipt size={18} aria-hidden="true" />
            Transactions Ledger
          </h2>
          <div style={{ display: "flex", alignItems: "center", gap: "0.4rem", flexWrap: "wrap" }}>
            <input
              ref={csvInputRef}
              type="file"
              accept=".csv,text/csv"
              style={{ display: "none" }}
              onChange={handleCsvFile}
              aria-label="Import bank or UPI CSV statement"
            />
            <button
              type="button"
              className="btn btn-secondary"
              style={{ padding: "0.28rem 0.6rem", fontSize: "0.78rem" }}
              disabled={!hasBudget || txBusy}
              onClick={() => csvInputRef.current?.click()}
              title="Import CSV locally with automatic PII stripping"
            >
              <Upload size={13} aria-hidden="true" /> Import CSV
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              style={{ padding: "0.28rem 0.6rem", fontSize: "0.78rem" }}
              disabled={!hasBudget || txBusy}
              onClick={handleConfirmZeroClick}
              title="Confirm zero discretionary spending on selected date"
            >
              <CalendarCheck2 size={13} aria-hidden="true" /> Confirm 0 Spend
            </button>
            <span className="tag tabular">{transactions.length} entries</span>
          </div>
        </div>

        <form onSubmit={handleTxSubmit} noValidate>
          <div className="form-grid">
            <div className="field">
              <label htmlFor="tx-type">
                Type
                <InfoTip
                  label="About Transaction Types"
                  text="Account Transfers, Opening Balances, and Debt Proceeds are never double-counted as earned income. Refunds reverse spending cleanly."
                />
              </label>
              <select
                id="tx-type"
                name="txType"
                value={txType}
                onChange={(e) => setTxType(e.target.value as TxType)}
              >
                <option value="expense">Expense</option>
                <option value="income">Earned Income</option>
                <option value="transfer">Account Transfer (Neutral)</option>
                <option value="savings_transfer">Savings Transfer</option>
                <option value="refund">Refund</option>
                <option value="debt_proceed">Debt Proceeds</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="tx-amount">Amount ({currency})</label>
              <input
                id="tx-amount"
                name="amount"
                type="text"
                inputMode="decimal"
                placeholder="250.00"
                required
                value={txAmount}
                onChange={(e) => setTxAmount(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="tx-category">
                Category
                <InfoTip
                  label="About Auto-Categorization"
                  text="Leave as 'auto' or click Suggest to classify English, Hindi, or Hinglish descriptions. Uncertain entries abstain to other_unknown."
                />
              </label>
              <div style={{ display: "flex", gap: "0.35rem" }}>
                <input
                  id="tx-category"
                  name="category"
                  type="text"
                  value={txCategory}
                  onChange={(e) => setTxCategory(e.target.value)}
                />
                <button
                  type="button"
                  className="btn btn-secondary"
                  style={{ padding: "0.3rem 0.55rem", fontSize: "0.78rem", whiteSpace: "nowrap" }}
                  disabled={!hasBudget || txBusy}
                  onClick={handleSuggestClick}
                  title="Suggest category from description"
                >
                  <Sparkles size={13} aria-hidden="true" /> Suggest
                </button>
              </div>
            </div>
            <div className="field">
              <label htmlFor="tx-date">Date</label>
              <input
                id="tx-date"
                name="date"
                type="date"
                required
                value={txDate}
                onChange={(e) => setTxDate(e.target.value)}
              />
            </div>
          </div>

          <div className="field">
            <span className="hint" style={{ marginBottom: "0.25rem" }}>Quick categories:</span>
            <div className="chip-row">
              {QUICK_CATEGORIES.map((cat) => (
                <button
                  key={cat.id}
                  type="button"
                  className={`chip-btn ${txCategory === cat.id ? "active" : ""}`}
                  onClick={() => {
                    setTxCategory(cat.id);
                    setTxEssential(cat.essential);
                  }}
                >
                  {cat.id}
                </button>
              ))}
            </div>
          </div>

          <div className="field">
            <label htmlFor="tx-desc">Description</label>
            <input
              id="tx-desc"
              name="description"
              type="text"
              placeholder="e.g. kirana milk, किराना, metro recharge"
              value={txDesc}
              onChange={(e) => setTxDesc(e.target.value)}
            />
            {suggestion && (
              <span className="hint">
                {suggestion.abstained
                  ? `Uncertain match — abstained to ${suggestion.category_id}. Choose a category to save your preference.`
                  : `Matched ${suggestion.category_id} (${suggestion.matched_rule ?? "rule"}, confidence ${suggestion.confidence}).`}
                {suggestion.regional_subcategories.length > 0
                  ? ` Examples (${suggestion.country}): ${suggestion.regional_subcategories.slice(0, 3).join(", ")}.`
                  : ""}
              </span>
            )}
          </div>

          <div className="checkbox-row">
            <input
              id="tx-essential"
              type="checkbox"
              checked={txEssential}
              onChange={(e) => setTxEssential(e.target.checked)}
            />
            <label htmlFor="tx-essential">Essential spending (food, medical, utilities)</label>
          </div>

          {txNotice && (
            <div className="alert info" role="status" style={{ marginBottom: "0.6rem" }}>
              {txNotice}
            </div>
          )}

          {txError && (
            <p className="error-text" role="alert" aria-live="polite">
              {txError}
            </p>
          )}

          <button type="submit" className="btn btn-primary" disabled={!hasBudget || txBusy}>
            <PlusCircle size={15} aria-hidden="true" />
            {txBusy ? "Recording…" : "Add Transaction"}
          </button>
        </form>

        {csvPreview && (
          <div className="alert info" role="region" aria-label="CSV import preview" style={{ marginTop: "0.9rem" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
              <strong>
                CSV Preview ({csvPreview.ready_rows.length} ready · {csvPreview.unresolved_rows.length} need confirmation · {csvPreview.rejected_rows.length} rejected)
              </strong>
              <span className="hint">
                Local regex redaction minimizes common IDs before upload, but is not complete anonymization.
              </span>
            </div>

            {csvPreview.unresolved_rows.length > 0 && (
              <div className="table-wrap" style={{ marginTop: "0.6rem" }}>
                <table>
                  <thead>
                    <tr>
                      <th>Date</th>
                      <th>Description</th>
                      <th>Amount</th>
                      <th>Confirm Type</th>
                    </tr>
                  </thead>
                  <tbody>
                    {csvPreview.unresolved_rows.map((row) => (
                      <tr key={row.transaction_id}>
                        <td className="tabular">{row.iso_date}</td>
                        <td>
                          <div>{row.description || "(no description)"}</div>
                          {row.confirmation_reason && <div className="hint">{row.confirmation_reason}</div>}
                        </td>
                        <td className="tabular">{formatMoney(row.amount_minor, row.currency)}</td>
                        <td>
                          <select
                            aria-label={`Confirm type for row ${row.row_number}`}
                            value={csvResolutions[row.row_number] ?? "skip"}
                            onChange={(e) =>
                              setCsvResolutions((prev) => ({
                                ...prev,
                                [row.row_number]: e.target.value as TxType | "skip",
                              }))
                            }
                          >
                            <option value="skip">Skip (do not import)</option>
                            <option value="income">Earned Income</option>
                            <option value="transfer">Internal Transfer</option>
                            <option value="savings_transfer">Savings Transfer</option>
                            <option value="refund">Refund</option>
                            <option value="debt_proceed">Debt Proceeds</option>
                          </select>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {csvPreview.rejected_rows.length > 0 && (
              <ul className="hint" style={{ margin: "0.5rem 0 0.5rem 1.1rem", padding: 0 }}>
                {csvPreview.rejected_rows.slice(0, 5).map((rej) => (
                  <li key={`${rej.row_number}-${rej.reason_code}`}>
                    Row {rej.row_number} [{rej.reason_code}]: {rej.reason}
                  </li>
                ))}
              </ul>
            )}

            <div style={{ display: "flex", gap: "0.5rem", marginTop: "0.6rem", flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={txBusy}
                onClick={handleCommitCsvPreview}
              >
                Confirm &amp; Import
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={txBusy}
                onClick={() => {
                  setCsvPreview(null);
                  setCsvResolutions({});
                }}
              >
                Cancel
              </button>
            </div>
          </div>
        )}

        <div className="table-wrap" style={{ marginTop: "1rem" }}>
          <table>
            <thead>
              <tr>
                <th>Date</th>
                <th>Type</th>
                <th>Category</th>
                <th>Amount</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {transactions.length === 0 ? (
                <tr>
                  <td colSpan={6} className="hint">
                    No transactions recorded yet.
                  </td>
                </tr>
              ) : (
                transactions.map((t) => (
                  <tr key={t.transaction_id}>
                    <td className="tabular">{t.effective_at.slice(0, 10)}</td>
                    <td>
                      {t.tx_type}
                      {t.essential_flag ? " (essential)" : ""}
                    </td>
                    <td>
                      <select
                        aria-label={`Category for ${t.transaction_id}`}
                        value={t.category_id}
                        disabled={t.status === "reversed"}
                        onChange={(e) => onCorrectTransactionCategory(t.transaction_id, e.target.value)}
                        style={{ fontSize: "0.8rem", padding: "0.2rem 0.35rem" }}
                      >
                        {!QUICK_CATEGORIES.some((c) => c.id === t.category_id) && (
                          <option value={t.category_id}>{t.category_id}</option>
                        )}
                        <option value="food_groceries">food_groceries</option>
                        <option value="health_insurance">health_insurance</option>
                        <option value="housing_utilities">housing_utilities</option>
                        <option value="transport">transport</option>
                        <option value="education_work">education_work</option>
                        <option value="shopping_leisure">shopping_leisure</option>
                        <option value="debt_obligations">debt_obligations</option>
                        <option value="family_support_gifts">family_support_gifts</option>
                        <option value="taxes_fees">taxes_fees</option>
                        <option value="other_unknown">other_unknown</option>
                      </select>
                    </td>
                    <td className="tabular">{formatMoney(t.amount_minor, t.currency)}</td>
                    <td>
                      <span className={`tag ${t.status === "reversed" ? "reversed" : ""}`}>
                        {t.status}
                      </span>
                    </td>
                    <td>
                      {t.status !== "reversed" && (
                        <button
                          type="button"
                          className="btn btn-secondary"
                          style={{ padding: "0.25rem 0.55rem", fontSize: "0.78rem" }}
                          onClick={() => onReverseTransaction(t.transaction_id)}
                        >
                          <RotateCcw size={13} aria-hidden="true" /> Reverse
                        </button>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card col-5" aria-labelledby="ob-heading">
        <div className="card-header">
          <h2 id="ob-heading" className="card-title">
            <CalendarClock size={18} aria-hidden="true" />
            Mandatory Obligations
            <InfoTip
              label="About Mandatory Obligations"
              text="Upcoming rent, electricity, EMI, or tuition bills. Pending obligations are reserved ahead of their due date so your daily cap stays safe."
            />
          </h2>
          <span className="tag tabular">{obligations.length} scheduled</span>
        </div>

        <form onSubmit={handleObSubmit} noValidate>
          <div className="form-grid">
            <div className="field">
              <label htmlFor="ob-amount">Amount ({currency})</label>
              <input
                id="ob-amount"
                name="obAmount"
                type="text"
                inputMode="decimal"
                placeholder="1200.00"
                required
                value={obAmount}
                onChange={(e) => setObAmount(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="ob-due">Due Date</label>
              <input
                id="ob-due"
                name="obDue"
                type="date"
                required
                value={obDue}
                onChange={(e) => setObDue(e.target.value)}
              />
            </div>
          </div>

          <div className="field">
            <label htmlFor="ob-desc">Bill / Obligation</label>
            <input
              id="ob-desc"
              name="obDesc"
              type="text"
              placeholder="Rent, electricity, EMI"
              value={obDesc}
              onChange={(e) => setObDesc(e.target.value)}
            />
          </div>

          {obError && (
            <p className="error-text" role="alert" aria-live="polite">
              {obError}
            </p>
          )}

          <button type="submit" className="btn btn-secondary" disabled={!hasBudget || obBusy}>
            <PlusCircle size={15} aria-hidden="true" />
            {obBusy ? "Adding…" : "Add Obligation"}
          </button>
        </form>

        <div className="table-wrap" style={{ marginTop: "1rem" }}>
          <table>
            <thead>
              <tr>
                <th>Due Date</th>
                <th>Amount</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {obligations.length === 0 ? (
                <tr>
                  <td colSpan={4} className="hint">
                    No upcoming obligations.
                  </td>
                </tr>
              ) : (
                obligations.map((ob) => (
                  <tr key={ob.obligation_id}>
                    <td className="tabular">{ob.due_date}</td>
                    <td className="tabular">{formatMoney(ob.amount_minor, ob.currency)}</td>
                    <td>
                      <span className="tag">{ob.status}</span>
                    </td>
                    <td>
                      {ob.status === "pending" && (
                        <div style={{ display: "flex", gap: "0.25rem", flexWrap: "wrap" }}>
                          <button
                            type="button"
                            className="btn btn-secondary"
                            style={{ padding: "0.22rem 0.45rem", fontSize: "0.75rem" }}
                            onClick={() => onUpdateObligationStatus(ob.obligation_id, "paid")}
                          >
                            <Check size={12} aria-hidden="true" /> Paid
                          </button>
                          <button
                            type="button"
                            className="btn btn-secondary"
                            style={{ padding: "0.22rem 0.45rem", fontSize: "0.75rem" }}
                            onClick={() => onUpdateObligationStatus(ob.obligation_id, "cancelled")}
                          >
                            <X size={12} aria-hidden="true" /> Cancel
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <hr style={{ margin: "1.1rem 0", border: 0, borderTop: "1px solid var(--border)" }} />

        <div className="card-header" style={{ marginBottom: "0.6rem" }}>
          <h3 className="card-title" style={{ fontSize: "0.95rem" }}>
            <Scale size={16} aria-hidden="true" />
            Cash Reconciliation
            <InfoTip
              label="About Cash Reconciliation"
              text="Enter your actual bank/wallet cash on hand. If actual cash is lower than the ledger balance, the safety engine uses the conservative lower amount."
            />
          </h3>
        </div>
        <form onSubmit={handleReconcileSubmit} noValidate>
          <div className="form-grid">
            <div className="field">
              <label htmlFor="rec-cash">Actual Cash ({currency})</label>
              <input
                id="rec-cash"
                type="text"
                inputMode="decimal"
                placeholder="25000.00"
                value={recCashMajor}
                onChange={(e) => setRecCashMajor(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="rec-savings">Earmarked Savings</label>
              <input
                id="rec-savings"
                type="text"
                inputMode="decimal"
                value={recSavingsMajor}
                onChange={(e) => setRecSavingsMajor(e.target.value)}
              />
            </div>
          </div>
          {recError && (
            <p className="error-text" role="alert" aria-live="polite">
              {recError}
            </p>
          )}
          {recResult && (
            <div
              className={`alert ${recResult.reconciliation_mismatch ? "warn" : "info"}`}
              role="status"
              style={{ marginBottom: "0.6rem" }}
            >
              {recResult.reconciliation_mismatch
                ? `Mismatch detected: Actual ${formatMoney(recResult.reconciled_cash_minor, currency)} vs Ledger ${formatMoney(recResult.realized_balance_minor, currency)}. Using conservative lower amount.`
                : `Reconciled cleanly at ${formatMoney(recResult.reconciled_cash_minor, currency)}.`}
            </div>
          )}
          <button type="submit" className="btn btn-secondary" disabled={!hasBudget || recBusy}>
            <Scale size={14} aria-hidden="true" />
            {recBusy ? "Reconciling…" : "Reconcile Cash"}
          </button>
        </form>
      </section>
    </>
  );
}
