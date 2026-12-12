import { useEffect, useRef, useState } from "react";
import { AlertTriangle, CalendarRange, CheckCircle2, ShieldCheck, TrendingUp } from "lucide-react";
import { usePreferences } from "../preferences";
import { playBankChime } from "../sound";
import type {
  BudgetResponse,
  ForecastResponse,
  RecommendationResponse,
  TransactionItem,
} from "../types";
import { InfoTip } from "./InfoTip";

interface CapHeroProps {
  budget: BudgetResponse | null;
  recommendation: RecommendationResponse | null;
  forecast: ForecastResponse | null;
  transactions: TransactionItem[];
  currency: string;
  loading: boolean;
}

function computePeriodProgress(startIso: string, endIso: string): {
  elapsedDays: number;
  totalDays: number;
  pct: number;
} | null {
  const start = Date.parse(`${startIso}T00:00:00Z`);
  const end = Date.parse(`${endIso}T00:00:00Z`);
  if (Number.isNaN(start) || Number.isNaN(end) || end < start) return null;
  const msPerDay = 86_400_000;
  const totalDays = Math.floor((end - start) / msPerDay) + 1;
  const now = new Date();
  const todayUtc = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
  const rawElapsed = Math.floor((todayUtc - start) / msPerDay) + 1;
  const elapsedDays = Math.max(0, Math.min(totalDays, rawElapsed));
  const pct = totalDays > 0 ? Math.round((elapsedDays / totalDays) * 100) : 0;
  return { elapsedDays, totalDays, pct };
}

export function CapHero({
  budget,
  recommendation,
  forecast,
  transactions,
  currency,
  loading,
}: CapHeroProps) {
  const { formatMoney, soundEnabled } = usePreferences();
  const [justUpdated, setJustUpdated] = useState(false);
  const lastPredKeyRef = useRef<string | null>(null);

  const predKey = recommendation
    ? `${recommendation.as_of_date}:${recommendation.cap_minor}:${recommendation.shortfall_minor}:${forecast?.predicted_flexible_minor ?? 0}`
    : null;

  useEffect(() => {
    if (!predKey) return;
    if (lastPredKeyRef.current === predKey) return;
    lastPredKeyRef.current = predKey;

    if (soundEnabled) {
      playBankChime();
    }
    setJustUpdated(true);
    const timer = window.setTimeout(() => setJustUpdated(false), 2600);
    return () => window.clearTimeout(timer);
  }, [predKey, soundEnabled]);

  const isInfeasible =
    recommendation?.status === "infeasible" || (recommendation?.shortfall_minor ?? 0) > 0;

  const progress = budget ? computePeriodProgress(budget.period_start, budget.period_end) : null;

  // Exact integer minor-unit tally of settled expenses minus settled refunds
  const netSpentMinor = transactions.reduce((acc, tx) => {
    if (tx.status !== "settled") return acc;
    if (tx.tx_type === "expense") return acc + tx.amount_minor;
    if (tx.tx_type === "refund") return acc - tx.amount_minor;
    return acc;
  }, 0);

  return (
    <section className="card col-7" aria-labelledby="cap-heading">
      <div className="card-header">
        <h2 id="cap-heading" className="card-title">
          <ShieldCheck size={18} aria-hidden="true" />
          Tomorrow&apos;s Safe Discretionary Cap
          <InfoTip
            label="About Tomorrow's Safe Discretionary Cap"
            text="Calculated in exact integer currency units after protecting your savings goal, upcoming essential needs, and scheduled bills. Always rounded down to the nearest whole rupee for safety."
          />
        </h2>
        {recommendation && (
          <div style={{ display: "flex", alignItems: "center", gap: "0.45rem", flexWrap: "wrap" }}>
            {justUpdated && (
              <span className="pred-updated-pill" role="status" aria-live="polite">
                <CheckCircle2 size={13} aria-hidden="true" />
                Predictions ready
              </span>
            )}
            <span className="tag">
              As of {recommendation.as_of_date} ({recommendation.optimizer_status})
            </span>
          </div>
        )}
      </div>

      {loading && !recommendation ? (
        <p className="hint">Calculating deterministic daily cap…</p>
      ) : !recommendation ? (
        <div className="alert info">
          Set up your current budget period to compute your safe daily discretionary cap.
        </div>
      ) : (
        <>
          <div className={`hero-amount tabular ${isInfeasible ? "infeasible" : ""}`}>
            {formatMoney(recommendation.cap_minor, recommendation.currency || currency)}
          </div>
          <p className="hint" style={{ marginTop: 0 }}>
            Calculated by rules engine {recommendation.rules_version}
            {recommendation.policy ? ` · ${recommendation.policy}` : ""}.
            {recommendation.forecast_used
              ? ` Forecast-guided (${recommendation.forecast_model ?? "ML"}${recommendation.forecast_cache_hit ? ", cached" : ""}).`
              : recommendation.forecast_fallback_reason
                ? ` Deterministic fallback (${recommendation.forecast_fallback_reason}).`
                : " Forecasts never override this limit."}
          </p>

          {progress && (
            <div className="period-progress" aria-label="Budget period timeline">
              <div className="period-progress-meta">
                <span>
                  <CalendarRange size={13} aria-hidden="true" style={{ verticalAlign: "-2px", marginRight: 4 }} />
                  Day {progress.elapsedDays} of {progress.totalDays} ({progress.pct}%)
                </span>
                <span className="tabular">
                  Net period spend:{" "}
                  <strong>{formatMoney(Math.max(0, netSpentMinor), recommendation.currency || currency)}</strong>
                </span>
              </div>
              <div
                className="progress-track"
                role="progressbar"
                aria-valuenow={progress.pct}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-label="Budget period elapsed"
              >
                <div className="progress-fill" style={{ width: `${progress.pct}%` }} />
              </div>
            </div>
          )}

          {isInfeasible && (
            <div className="alert danger" role="status">
              <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div>
                <strong>
                  Budget Infeasible: Shortfall{" "}
                  {formatMoney(recommendation.shortfall_minor, recommendation.currency)}
                </strong>
                <div>{recommendation.explanation}</div>
              </div>
            </div>
          )}

          {!isInfeasible && recommendation.explanation && (
            <div className="alert info">{recommendation.explanation}</div>
          )}

          <div className="metrics-row">
            <div className="metric-box">
              <div className="metric-label">
                Protected Savings Target
                <InfoTip
                  label="About Protected Savings Target"
                  text="20% of declared monthly income is protected by default when feasible, without ever sacrificing essential food, medical care, or mandatory bills."
                />
              </div>
              <div className="metric-value tabular">
                {formatMoney(recommendation.savings_target_minor, recommendation.currency)}
              </div>
            </div>
            <div className="metric-box">
              <div className="metric-label">Earned Savings</div>
              <div className="metric-value tabular">
                {formatMoney(recommendation.earned_savings_minor, recommendation.currency)}
              </div>
            </div>
            <div className="metric-box">
              <div className="metric-label">Tomorrow Essentials</div>
              <div className="metric-value tabular">
                {formatMoney(recommendation.tomorrow_planned_essential_minor, recommendation.currency)}
              </div>
            </div>
            <div className="metric-box">
              <div className="metric-label">Tomorrow Obligations</div>
              <div className="metric-value tabular">
                {formatMoney(recommendation.tomorrow_planned_obligations_minor, recommendation.currency)}
              </div>
            </div>
          </div>

          {forecast && (
            <div className="alert warn" style={{ marginTop: "1rem" }}>
              <TrendingUp size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div>
                <strong>
                  Advisory Forecast ({forecast.model_name ?? forecast.status}):{" "}
                  <span className="tabular">
                    {formatMoney(forecast.predicted_flexible_minor, recommendation.currency)}
                  </span>
                  {forecast.q10_minor !== undefined && forecast.q90_minor !== undefined && (
                    <span className="hint" style={{ marginLeft: "0.45rem", fontWeight: 400 }}>
                      (80% range: {formatMoney(forecast.q10_minor, recommendation.currency)} –{" "}
                      {formatMoney(forecast.q90_minor, recommendation.currency)})
                    </span>
                  )}
                  <InfoTip
                    label="About Advisory Forecast"
                    text="Statistical spending estimate based on recent history. It is strictly advisory and never overrides your deterministic safety cap."
                  />
                </strong>
                <div>{forecast.note}</div>
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}
