import { AlertTriangle, ShieldCheck, TrendingUp } from "lucide-react";
import { formatMinor } from "../money";
import type { ForecastResponse, RecommendationResponse } from "../types";

interface CapHeroProps {
  recommendation: RecommendationResponse | null;
  forecast: ForecastResponse | null;
  currency: string;
  loading: boolean;
}

export function CapHero({ recommendation, forecast, currency, loading }: CapHeroProps) {
  const isInfeasible =
    recommendation?.status === "infeasible" || (recommendation?.shortfall_minor ?? 0) > 0;

  return (
    <section className="card col-7" aria-labelledby="cap-heading">
      <div className="card-header">
        <h2 id="cap-heading" className="card-title">
          <ShieldCheck size={18} aria-hidden="true" />
          Tomorrow&apos;s Safe Discretionary Cap
        </h2>
        {recommendation && (
          <span className="tag">
            As of {recommendation.as_of_date} · {recommendation.optimizer_status}
          </span>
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
            {formatMinor(recommendation.cap_minor, recommendation.currency || currency)}
          </div>
          <p className="hint" style={{ marginTop: 0 }}>
            Deterministic engine output (rules {recommendation.rules_version}). Forecasts never override this cap.
          </p>

          {isInfeasible && (
            <div className="alert danger" role="status">
              <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <div>
                <strong>Budget Infeasible — Shortfall {formatMinor(recommendation.shortfall_minor, recommendation.currency)}</strong>
                <div>{recommendation.explanation}</div>
              </div>
            </div>
          )}

          {!isInfeasible && recommendation.explanation && (
            <div className="alert info">{recommendation.explanation}</div>
          )}

          <div className="metrics-row">
            <div className="metric-box">
              <div className="metric-label">Savings Target (20% Protected)</div>
              <div className="metric-value tabular">
                {formatMinor(recommendation.savings_target_minor, recommendation.currency)}
              </div>
            </div>
            <div className="metric-box">
              <div className="metric-label">Earned Savings</div>
              <div className="metric-value tabular">
                {formatMinor(recommendation.earned_savings_minor, recommendation.currency)}
              </div>
            </div>
            <div className="metric-box">
              <div className="metric-label">Tomorrow Essentials</div>
              <div className="metric-value tabular">
                {formatMinor(recommendation.tomorrow_planned_essential_minor, recommendation.currency)}
              </div>
            </div>
            <div className="metric-box">
              <div className="metric-label">Tomorrow Obligations</div>
              <div className="metric-value tabular">
                {formatMinor(recommendation.tomorrow_planned_obligations_minor, recommendation.currency)}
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
                    {formatMinor(forecast.predicted_flexible_minor, recommendation.currency)}
                  </span>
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
