import { useState, type FormEvent } from "react";
import { Wallet } from "lucide-react";
import { formatMinor, parseMajorToMinor } from "../money";
import type { BudgetPutPayload, BudgetResponse } from "../types";

interface BudgetFormProps {
  budget: BudgetResponse | null;
  onSave: (payload: BudgetPutPayload) => Promise<void>;
}

function defaultPeriodDates() {
  const now = new Date();
  const y = now.getFullYear();
  const m = now.getMonth();
  const start = new Date(Date.UTC(y, m, 1)).toISOString().slice(0, 10);
  const end = new Date(Date.UTC(y, m + 1, 0)).toISOString().slice(0, 10);
  return { start, end };
}

export function BudgetForm({ budget, onSave }: BudgetFormProps) {
  const defaults = defaultPeriodDates();
  const [periodStart, setPeriodStart] = useState(budget?.period_start ?? defaults.start);
  const [periodEnd, setPeriodEnd] = useState(budget?.period_end ?? defaults.end);
  const [incomeMajor, setIncomeMajor] = useState(
    budget ? (budget.initial_declared_income_minor / 100).toFixed(2) : "50000.00"
  );
  const [currency, setCurrency] = useState(budget?.currency ?? "INR");
  const [savingsPct, setSavingsPct] = useState("20");
  const [reserveMajor, setReserveMajor] = useState("0.00");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const incomeMinor = parseMajorToMinor(incomeMajor);
    const reserveMinor = parseMajorToMinor(reserveMajor);
    if (incomeMinor === null || incomeMinor <= 0) {
      setError("Declared monthly income must be a positive amount (max 2 decimals).");
      return;
    }
    if (reserveMinor === null) {
      setError("Emergency reserve must be a valid non-negative amount.");
      return;
    }
    const pct = Number(savingsPct);
    if (Number.isNaN(pct) || pct < 0 || pct > 80) {
      setError("Savings rate must be between 0% and 80%.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await onSave({
        period_start: periodStart,
        period_end: periodEnd,
        initial_declared_income_minor: incomeMinor,
        currency,
        opening_allocated_minor: 0,
        savings_rate: (pct / 100).toFixed(2),
        emergency_reserve_minor: reserveMinor,
        state_version: (budget?.state_version ?? 0) + 1,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save budget.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="card col-5" aria-labelledby="budget-heading">
      <div className="card-header">
        <h2 id="budget-heading" className="card-title">
          <Wallet size={18} aria-hidden="true" />
          Budget Period
        </h2>
        {budget && (
          <span className="tag tabular">
            v{budget.state_version} · {formatMinor(budget.initial_declared_income_minor, budget.currency)}
          </span>
        )}
      </div>

      <form onSubmit={handleSubmit} noValidate>
        <div className="form-grid">
          <div className="field">
            <label htmlFor="period-start">Period Start</label>
            <input
              id="period-start"
              name="periodStart"
              type="date"
              required
              value={periodStart}
              onChange={(e) => setPeriodStart(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="period-end">Period End</label>
            <input
              id="period-end"
              name="periodEnd"
              type="date"
              required
              value={periodEnd}
              onChange={(e) => setPeriodEnd(e.target.value)}
            />
          </div>
        </div>

        <div className="form-grid">
          <div className="field">
            <label htmlFor="declared-income">Declared Income</label>
            <input
              id="declared-income"
              name="declaredIncome"
              type="text"
              inputMode="decimal"
              required
              value={incomeMajor}
              onChange={(e) => setIncomeMajor(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="budget-currency">Currency</label>
            <select
              id="budget-currency"
              name="currency"
              value={currency}
              onChange={(e) => setCurrency(e.target.value)}
            >
              <option value="INR">INR (₹)</option>
              <option value="GBP">GBP (£)</option>
              <option value="USD">USD ($)</option>
              <option value="EUR">EUR (€)</option>
            </select>
          </div>
        </div>

        <div className="form-grid">
          <div className="field">
            <label htmlFor="savings-rate">Savings Target (%)</label>
            <input
              id="savings-rate"
              name="savingsRate"
              type="number"
              min={0}
              max={80}
              step={1}
              value={savingsPct}
              onChange={(e) => setSavingsPct(e.target.value)}
            />
            <span className="hint">20% protected by default.</span>
          </div>
          <div className="field">
            <label htmlFor="emergency-reserve">Protected Reserve</label>
            <input
              id="emergency-reserve"
              name="emergencyReserve"
              type="text"
              inputMode="decimal"
              value={reserveMajor}
              onChange={(e) => setReserveMajor(e.target.value)}
            />
          </div>
        </div>

        {error && (
          <p className="error-text" role="alert" aria-live="polite">
            {error}
          </p>
        )}

        <button type="submit" className="btn btn-primary" disabled={saving}>
          {saving ? "Saving…" : budget ? "Update Budget Period" : "Initialize Budget"}
        </button>
      </form>
    </section>
  );
}
