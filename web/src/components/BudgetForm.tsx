import { useState, type FormEvent } from "react";
import { Wallet } from "lucide-react";
import { minorToMajorInput, parseMajorToMinor } from "../money";
import { usePreferences } from "../preferences";
import type { BudgetPutPayload, BudgetResponse } from "../types";
import { InfoTip } from "./InfoTip";

interface BudgetFormProps {
  budget: BudgetResponse | null;
  defaultCurrency?: string;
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

export function BudgetForm({ budget, defaultCurrency = "INR", onSave }: BudgetFormProps) {
  const { formatMoney } = usePreferences();
  const defaults = defaultPeriodDates();
  const activeCurr = budget?.currency ?? defaultCurrency;
  const [periodStart, setPeriodStart] = useState(budget?.period_start ?? defaults.start);
  const [periodEnd, setPeriodEnd] = useState(budget?.period_end ?? defaults.end);
  const [incomeMajor, setIncomeMajor] = useState(
    budget ? minorToMajorInput(budget.initial_declared_income_minor, activeCurr) : "50000.00"
  );
  const [openingMajor, setOpeningMajor] = useState(
    budget?.opening_allocated_minor !== undefined
      ? minorToMajorInput(budget.opening_allocated_minor, activeCurr)
      : budget
        ? minorToMajorInput(budget.initial_declared_income_minor, activeCurr)
        : "50000.00"
  );
  const [openingTouched, setOpeningTouched] = useState(Boolean(budget));
  const [essentialsMajor, setEssentialsMajor] = useState(
    budget?.future_variable_essentials_minor !== undefined &&
      budget.future_variable_essentials_minor !== null
      ? minorToMajorInput(budget.future_variable_essentials_minor, activeCurr)
      : "15000.00"
  );
  const [currency, setCurrency] = useState(activeCurr);
  const [savingsPct, setSavingsPct] = useState(
    budget?.savings_rate ? String(Math.round(Number(budget.savings_rate) * 100)) : "20"
  );
  const [reserveMajor, setReserveMajor] = useState(
    budget?.emergency_reserve_minor !== undefined
      ? minorToMajorInput(budget.emergency_reserve_minor, activeCurr)
      : "0.00"
  );
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const incomeMinor = parseMajorToMinor(incomeMajor, currency);
    const openingMinor = parseMajorToMinor(openingMajor, currency);
    const essentialsMinor = parseMajorToMinor(essentialsMajor, currency);
    const reserveMinor = parseMajorToMinor(reserveMajor, currency);
    if (incomeMinor === null || incomeMinor <= 0) {
      setError("Declared monthly income must be a positive amount (max 2 decimals).");
      return;
    }
    if (openingMinor === null || openingMinor < 0) {
      setError("Opening cash balance must be a valid non-negative amount.");
      return;
    }
    if (essentialsMinor === null || essentialsMinor < 0) {
      setError("Estimated future essentials must be a valid non-negative amount.");
      return;
    }
    if (reserveMinor === null || reserveMinor < 0) {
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
        opening_allocated_minor: openingMinor,
        savings_rate: (pct / 100).toFixed(2),
        savings_rate_override_confirmed: pct < 20,
        emergency_reserve_minor: reserveMinor,
        future_variable_essentials_minor: essentialsMinor,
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
            v{budget.state_version} ({formatMoney(budget.initial_declared_income_minor, budget.currency)})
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
              onChange={(e) => {
                setIncomeMajor(e.target.value);
                if (!openingTouched) {
                  setOpeningMajor(e.target.value);
                }
              }}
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
              <option value="INR">INR (₹) India</option>
              <option value="USD">USD ($)</option>
              <option value="GBP">GBP (£)</option>
              <option value="EUR">EUR (€)</option>
              <option value="JPY">JPY (¥)</option>
            </select>
          </div>
        </div>

        <div className="form-grid">
          <div className="field">
            <label htmlFor="opening-balance">
              Opening Cash Balance
              <InfoTip
                label="About Opening Cash Balance"
                text="Cash already available in your account for this period. Set to 0 if you plan to log income transactions separately."
              />
            </label>
            <input
              id="opening-balance"
              name="openingBalance"
              type="text"
              inputMode="decimal"
              required
              value={openingMajor}
              onChange={(e) => {
                setOpeningTouched(true);
                setOpeningMajor(e.target.value);
              }}
            />
          </div>
          <div className="field">
            <label htmlFor="future-essentials">
              Estimated Future Essentials
              <InfoTip
                label="About Estimated Future Essentials"
                text="Expected spending on food, groceries, commute, and medical needs for the rest of the period. Protected before calculating your daily discretionary cap."
              />
            </label>
            <input
              id="future-essentials"
              name="futureEssentials"
              type="text"
              inputMode="decimal"
              required
              value={essentialsMajor}
              onChange={(e) => setEssentialsMajor(e.target.value)}
            />
          </div>
        </div>

        <div className="field">
          <label htmlFor="savings-rate">
            Savings Preference (%)
            <InfoTip
              label="About Savings Preference"
              text="Sets how much of your declared monthly income is protected for savings. 20% is recommended; lowering it requires your explicit choice."
            />
          </label>
          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.4rem", marginBottom: "0.4rem" }}>
            {["10", "15", "20", "25", "30"].map((preset) => (
              <button
                key={preset}
                type="button"
                className={`btn ${savingsPct === preset ? "btn-primary" : "btn-secondary"}`}
                style={{ padding: "0.3rem 0.65rem", fontSize: "0.8rem" }}
                onClick={() => setSavingsPct(preset)}
              >
                {preset}%{preset === "20" ? " (Default)" : ""}
              </button>
            ))}
          </div>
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
          <span className="hint">
            {Number(savingsPct) < 20
              ? "Lowered below the 20% default by your choice."
              : "20% is recommended. Choose any target from 0% to 80%."}
          </span>
        </div>

        <div className="field">
          <label htmlFor="emergency-reserve">
            Protected Reserve
            <InfoTip
              label="About Protected Reserve"
              text="An emergency buffer kept strictly separate from daily discretionary spending and never double-counted as available cash."
            />
          </label>
          <input
            id="emergency-reserve"
            name="emergencyReserve"
            type="text"
            inputMode="decimal"
            value={reserveMajor}
            onChange={(e) => setReserveMajor(e.target.value)}
          />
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
