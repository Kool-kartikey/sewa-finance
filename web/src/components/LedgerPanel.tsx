import { useState, type FormEvent } from "react";
import { CalendarClock, PlusCircle, Receipt, RotateCcw } from "lucide-react";
import { parseMajorToMinor } from "../money";
import { usePreferences } from "../preferences";
import type {
  ObligationCreatePayload,
  ObligationItem,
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

function formatLocalNoonIso(isoDate: string): string {
  const offsetMin = -new Date().getTimezoneOffset();
  const sign = offsetMin >= 0 ? "+" : "-";
  const absMin = Math.abs(offsetMin);
  const hh = String(Math.floor(absMin / 60)).padStart(2, "0");
  const mm = String(absMin % 60).padStart(2, "0");
  return `${isoDate}T12:00:00${sign}${hh}:${mm}`;
}

interface LedgerPanelProps {
  currency: string;
  hasBudget: boolean;
  transactions: TransactionItem[];
  obligations: ObligationItem[];
  onAddTransaction: (payload: TransactionCreatePayload) => Promise<void>;
  onReverseTransaction: (txId: string) => Promise<void>;
  onAddObligation: (payload: ObligationCreatePayload) => Promise<void>;
}

export function LedgerPanel({
  currency,
  hasBudget,
  transactions,
  obligations,
  onAddTransaction,
  onReverseTransaction,
  onAddObligation,
}: LedgerPanelProps) {
  const { formatMoney } = usePreferences();
  const today = new Date().toISOString().slice(0, 10);

  const [txType, setTxType] = useState<TxType>("expense");
  const [txAmount, setTxAmount] = useState("");
  const [txCategory, setTxCategory] = useState("food_groceries");
  const [txEssential, setTxEssential] = useState(false);
  const [txDate, setTxDate] = useState(today);
  const [txDesc, setTxDesc] = useState("");
  const [txError, setTxError] = useState<string | null>(null);
  const [txBusy, setTxBusy] = useState(false);

  const [obAmount, setObAmount] = useState("");
  const [obDue, setObDue] = useState(today);
  const [obDesc, setObDesc] = useState("");
  const [obError, setObError] = useState<string | null>(null);
  const [obBusy, setObBusy] = useState(false);

  async function handleTxSubmit(e: FormEvent) {
    e.preventDefault();
    const minor = parseMajorToMinor(txAmount);
    if (minor === null || minor <= 0) {
      setTxError("Enter a positive amount (up to 2 decimal places).");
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
    } catch (err) {
      setTxError(err instanceof Error ? err.message : "Failed to record transaction.");
    } finally {
      setTxBusy(false);
    }
  }

  async function handleObSubmit(e: FormEvent) {
    e.preventDefault();
    const minor = parseMajorToMinor(obAmount);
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
          <span className="tag tabular">{transactions.length} entries</span>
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
                <option value="refund">Refund</option>
                <option value="opening_balance">Opening Balance</option>
                <option value="debt_proceeds">Debt Proceeds</option>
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
              <label htmlFor="tx-category">Category</label>
              <input
                id="tx-category"
                name="category"
                type="text"
                value={txCategory}
                onChange={(e) => setTxCategory(e.target.value)}
              />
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
              placeholder="Optional note"
              value={txDesc}
              onChange={(e) => setTxDesc(e.target.value)}
            />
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
                    <td>{t.category_id}</td>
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
              </tr>
            </thead>
            <tbody>
              {obligations.length === 0 ? (
                <tr>
                  <td colSpan={3} className="hint">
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
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
