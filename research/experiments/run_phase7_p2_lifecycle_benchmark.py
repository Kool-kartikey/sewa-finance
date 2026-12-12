"""Phase 7 Priority 2 benchmark: model lifecycle, bias investigation, and learning curve."""

from __future__ import annotations

import math
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np
from sklearn.ensemble import GradientBoostingRegressor, HistGradientBoostingRegressor

from sewa_finance.data_audit.moneydata_adapter import load_moneydata_xlsx
from sewa_finance.forecast import (
    EwmaBaselineForecaster,
    ForecastModelStore,
    ForecastPoint,
    NaiveLastObservedForecaster,
    PersonalResidualCalibrator,
    SeasonalNaiveWeekdayForecaster,
    SklearnQuantileBoostingForecaster,
    build_daily_series,
    evaluate_forecasts,
    extract_features_for_next_day,
    forecast_next_day,
)
from sewa_finance.forecast.baselines import _repair_quantiles


def _pct(vals: list[float], p: float) -> float:
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, math.ceil((p / 100.0) * len(s)) - 1))
    return s[idx]


def _print_row(name: str, actuals: list[int], preds: list[ForecastPoint], lats_ms: list[float]) -> None:
    m = evaluate_forecasts(actuals, preds)
    widths = [(p.q90_minor - p.q10_minor) / 100.0 for p in preds]
    mean_pb = (m.pinball_q10_minor + m.pinball_q50_minor + m.pinball_q90_minor) / 300.0
    print(
        f"{name:30s} | n={m.n_evaluated:3d} | MAE={m.mae_minor/100:6.2f} | "
        f"RMSE={m.rmse_minor/100:6.2f} | Bias={m.bias_minor/100:+7.2f} | "
        f"Cov80={m.interval_coverage_80:6.2%} | Width={statistics.fmean(widths):6.2f} | "
        f"MeanPB={mean_pb:6.2f} | p95={_pct(lats_ms, 95):6.2f}ms"
    )


def main() -> None:
    xlsx_path = ROOT / "data/raw/moneydata_mendeley/laramee26openBankTransactionData.xlsx"
    loaded = load_moneydata_xlsx(xlsx_path)
    assert loaded.date_min is not None and loaded.date_max is not None
    series = build_daily_series(
        loaded.transactions,
        start_date=loaded.date_min,
        end_date=loaded.date_max,
        tz_name="Europe/London",
        observed_dates=loaded.observed_dates,
    )

    n_days = len(series)
    train_end = int(0.70 * n_days)
    val_end = int(0.85 * n_days)
    min_history = 28

    X_train_list, y_train_list = [], []
    for t in range(min_history, train_end):
        target = series[t]
        if not target.observed or target.flexible_spend_minor is None:
            continue
        X_train_list.append(extract_features_for_next_day(series[:t], "flexible_spend_minor"))
        y_train_list.append(float(target.flexible_spend_minor))

    X_train = np.asarray(X_train_list, dtype=float)
    y_train = np.asarray(y_train_list, dtype=float)

    # Calibration split (val fold: 70%..85%) for conformalized quantile intervals
    X_val_list, y_val_list = [], []
    for t in range(train_end, val_end):
        target = series[t]
        if not target.observed or target.flexible_spend_minor is None:
            continue
        X_val_list.append(extract_features_for_next_day(series[:t], "flexible_spend_minor"))
        y_val_list.append(float(target.flexible_spend_minor))
    X_val = np.asarray(X_val_list, dtype=float)
    y_val = np.asarray(y_val_list, dtype=float)

    eval_indices = [
        t for t in range(val_end, n_days)
        if series[t].observed and series[t].flexible_spend_minor is not None
    ]
    actuals = [int(series[t].flexible_spend_minor or 0) for t in eval_indices]

    print("=== 1. MoneyData Holdout Model & Bias Comparison (GBP, n=161) ===")
    # Statistical baselines
    for base in (
        NaiveLastObservedForecaster(),
        SeasonalNaiveWeekdayForecaster(),
        EwmaBaselineForecaster(alpha=0.30),
    ):
        preds, lats = [], []
        for t in eval_indices:
            s0 = time.perf_counter()
            preds.append(base.predict_next(series[:t], "flexible_spend_minor"))
            lats.append((time.perf_counter() - s0) * 1000.0)
        _print_row(base.model_name, actuals, preds, lats)

    # F2: HistGBR Quantile (q50 point)
    gbr_q = SklearnQuantileBoostingForecaster(max_iter=100, max_depth=4, random_state=42)
    gbr_q.fit(X_train, y_train)
    f2_preds, f2_lats = [], []
    for t in eval_indices:
        s0 = time.perf_counter()
        f2_preds.append(gbr_q.predict_next(series[:t], "flexible_spend_minor"))
        f2_lats.append((time.perf_counter() - s0) * 1000.0)
    _print_row("F2_hist_gbr_quantile(q50)", actuals, f2_preds, f2_lats)

    # F2b: HistGBR Mean-Point (squared_error) + q10/q90 quantile interval
    m_mean = HistGradientBoostingRegressor(
        loss="squared_error", max_iter=100, max_depth=4, learning_rate=0.05, random_state=42
    ).fit(X_train, y_train)
    f2_mean_preds, f2_mean_lats = [], []
    for t, q_pred in zip(eval_indices, f2_preds):
        s0 = time.perf_counter()
        feats = np.asarray([extract_features_for_next_day(series[:t], "flexible_spend_minor")], dtype=float)
        mean_pt = max(0, int(round(float(m_mean.predict(feats)[0]))))
        f2_mean_lats.append((time.perf_counter() - s0) * 1000.0)
        f2_mean_preds.append(
            ForecastPoint(mean_pt, q_pred.q10_minor, q_pred.q50_minor, q_pred.q90_minor, "F2_hist_gbr_mean")
        )
    _print_row("F2_hist_gbr_mean_point", actuals, f2_mean_preds, f2_mean_lats)

    # F2c: Log1p-transformed HistGBR (mean in log space -> expm1)
    m_log = HistGradientBoostingRegressor(
        loss="squared_error", max_iter=100, max_depth=4, learning_rate=0.05, random_state=42
    ).fit(X_train, np.log1p(y_train))
    f2_log_preds, f2_log_lats = [], []
    for t, q_pred in zip(eval_indices, f2_preds):
        s0 = time.perf_counter()
        feats = np.asarray([extract_features_for_next_day(series[:t], "flexible_spend_minor")], dtype=float)
        pt = max(0, int(round(float(np.expm1(m_log.predict(feats)[0])))))
        f2_log_lats.append((time.perf_counter() - s0) * 1000.0)
        f2_log_preds.append(ForecastPoint(pt, q_pred.q10_minor, q_pred.q50_minor, q_pred.q90_minor, "F2_log_gbr"))
    _print_row("F2_log1p_hist_gbr", actuals, f2_log_preds, f2_log_lats)

    # Classic GradientBoostingRegressor (quantile) for comparison
    gb_10 = GradientBoostingRegressor(loss="quantile", alpha=0.10, n_estimators=100, max_depth=3, random_state=42).fit(X_train, y_train)
    gb_50 = GradientBoostingRegressor(loss="quantile", alpha=0.50, n_estimators=100, max_depth=3, random_state=42).fit(X_train, y_train)
    gb_90 = GradientBoostingRegressor(loss="quantile", alpha=0.90, n_estimators=100, max_depth=3, random_state=42).fit(X_train, y_train)
    gb_preds, gb_lats = [], []
    for t in eval_indices:
        s0 = time.perf_counter()
        feats = np.asarray([extract_features_for_next_day(series[:t], "flexible_spend_minor")], dtype=float)
        p, q10, q50, q90 = _repair_quantiles(
            int(round(float(gb_50.predict(feats)[0]))),
            int(round(float(gb_10.predict(feats)[0]))),
            int(round(float(gb_50.predict(feats)[0]))),
            int(round(float(gb_90.predict(feats)[0]))),
        )
        gb_lats.append((time.perf_counter() - s0) * 1000.0)
        gb_preds.append(ForecastPoint(p, q10, q50, q90, "Sklearn_GBR_quantile"))
    _print_row("Sklearn_GBR_quantile", actuals, gb_preds, gb_lats)

    # Conformalized Quantile Regression (CQR) on validation nonconformity scores vs PersonalResidualCalibrator
    val_scores = []
    for x_row, y_true in zip(X_val, y_val):
        vp = gbr_q.predict_from_features(list(x_row))
        val_scores.append(max(vp.q10_minor - y_true, y_true - vp.q90_minor))
    cqr_q = float(np.quantile(val_scores, min(1.0, (0.80 * (len(val_scores) + 1)) / len(val_scores))))
    cqr_preds = []
    for p in f2_preds:
        pm, q10, q50, q90 = _repair_quantiles(
            p.point_minor,
            int(round(p.q10_minor - cqr_q)),
            p.q50_minor,
            int(round(p.q90_minor + cqr_q)),
        )
        cqr_preds.append(ForecastPoint(pm, q10, q50, q90, "F2_CQR_conformal"))
    _print_row("F2_CQR_conformal(val_80)", actuals, cqr_preds, f2_lats)

    cal = PersonalResidualCalibrator(k_shrink=14.0)
    recent_res: list[int] = []
    f5_preds = []
    for y_true, p in zip(actuals, f2_preds):
        f5_preds.append(cal.calibrate(p, recent_res[-28:]))
        recent_res.append(y_true - p.point_minor)
    _print_row("F5_personal_residual_shift", actuals, f5_preds, f2_lats)

    print("\n=== 2. Production ModelStore Lifecycle Benchmark (Cached vs Uncached) ===")
    store = ForecastModelStore()
    cold_t0 = time.perf_counter()
    _ = forecast_next_day(series[: eval_indices[0]], model_store=store, uid="moneydata_prod")
    cold_ms = (time.perf_counter() - cold_t0) * 1000.0

    warm_lats = []
    for _ in range(20):
        w0 = time.perf_counter()
        _ = forecast_next_day(series[: eval_indices[0]], model_store=store, uid="moneydata_prod")
        warm_lats.append((time.perf_counter() - w0) * 1000.0)
    print(
        f"Cold fit+predict: {cold_ms:.2f}ms | Warm cached predict (n=20): "
        f"p50={_pct(warm_lats, 50):.3f}ms p95={_pct(warm_lats, 95):.3f}ms"
    )

    print("\n=== 3. Minimum Training-Data Learning Curve (Most Recent N Train Rows -> Holdout n=161) ===")
    for n_rows in (10, 20, 30, 60, 150, 300, len(X_train)):
        sub_x = X_train[-n_rows:]
        sub_y = y_train[-n_rows:]
        leaf = max(2, min(20, n_rows // 4))
        m_sub = SklearnQuantileBoostingForecaster(
            max_iter=60, max_depth=3, learning_rate=0.05, min_samples_leaf=leaf, random_state=42
        ).fit(sub_x, sub_y)
        sub_preds = [m_sub.predict_next(series[:t], "flexible_spend_minor") for t in eval_indices]
        m_eval = evaluate_forecasts(actuals, sub_preds)
        print(
            f"n_train={n_rows:3d} (leaf={leaf:2d}) | MAE={m_eval.mae_minor/100:6.2f} GBP | "
            f"Bias={m_eval.bias_minor/100:+7.2f} | Cov80={m_eval.interval_coverage_80:6.2%}"
        )


if __name__ == "__main__":
    main()
