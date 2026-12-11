"""Reproducible Phase 3 CPU benchmark on MoneyData (single UK/GBP retail account).

Strict temporal split:
- First 70% of calendar span: training set for F2 HistGBR quantile model
- Next 15% of calendar span: validation fold (unused for final tuning here)
- Final 15% of calendar span: untouched temporal holdout
Only days with verified observations (`observed=True`) are evaluated.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np

from sewa_finance.data_audit.moneydata_adapter import load_moneydata_xlsx
from sewa_finance.forecast import (
    EwmaBaselineForecaster,
    ForecastPoint,
    NaiveLastObservedForecaster,
    PersonalResidualCalibrator,
    SeasonalNaiveWeekdayForecaster,
    SklearnQuantileBoostingForecaster,
    build_daily_series,
    evaluate_forecasts,
    extract_features_for_next_day,
)


def main() -> None:
    xlsx_path = ROOT / "data/raw/moneydata_mendeley/laramee26openBankTransactionData.xlsx"
    if not xlsx_path.exists():
        raise FileNotFoundError(f"Missing raw dataset: {xlsx_path}")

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

    X_train, y_train = [], []
    for t in range(min_history, train_end):
        target = series[t]
        if not target.observed or target.flexible_spend_minor is None:
            continue
        X_train.append(extract_features_for_next_day(series[:t], "flexible_spend_minor"))
        y_train.append(float(target.flexible_spend_minor))

    X_arr = np.asarray(X_train, dtype=float)
    y_arr = np.asarray(y_train, dtype=float)

    t0 = time.perf_counter()
    gbr = SklearnQuantileBoostingForecaster(max_iter=100, max_depth=4, random_state=42)
    gbr.fit(X_arr, y_arr)
    train_sec = time.perf_counter() - t0

    eval_indices = [
        t for t in range(val_end, n_days)
        if series[t].observed and series[t].flexible_spend_minor is not None
    ]
    actuals = [series[t].flexible_spend_minor for t in eval_indices]

    baselines = [
        NaiveLastObservedForecaster(),
        SeasonalNaiveWeekdayForecaster(),
        EwmaBaselineForecaster(alpha=0.30),
    ]

    print(f"MoneyData span: {loaded.date_min} to {loaded.date_max} ({n_days} calendar days)")
    print(f"Train observed targets: {len(y_train)} | Holdout observed targets: {len(eval_indices)}")
    print(f"HistGBR fit time (CPU): {train_sec:.3f}s\n")

    for model in baselines:
        preds: list[ForecastPoint] = []
        lat_ms: list[float] = []
        for t in eval_indices:
            s = time.perf_counter()
            preds.append(model.predict_next(series[:t], "flexible_spend_minor"))
            lat_ms.append((time.perf_counter() - s) * 1000.0)
        m = evaluate_forecasts(actuals, preds)
        p50 = float(np.percentile(lat_ms, 50))
        p95 = float(np.percentile(lat_ms, 95))
        print(
            f"{model.model_name:24s} | n={m.n_evaluated:3d} | "
            f"MAE={m.mae_minor/100:7.2f} GBP | RMSE={m.rmse_minor/100:7.2f} GBP | "
            f"Bias={m.bias_minor/100:+6.2f} | Cov80={m.interval_coverage_80:5.2%} | "
            f"p50={p50:.3f}ms p95={p95:.3f}ms"
        )

    # F2: HistGBR Quantile & F5: Personal residual calibration
    gbr_preds: list[ForecastPoint] = []
    cal_preds: list[ForecastPoint] = []
    gbr_lat_ms: list[float] = []
    calibrator = PersonalResidualCalibrator(k_shrink=14.0)
    recent_residuals: list[int] = []

    for t in eval_indices:
        s = time.perf_counter()
        p = gbr.predict_next(series[:t], "flexible_spend_minor")
        gbr_lat_ms.append((time.perf_counter() - s) * 1000.0)
        gbr_preds.append(p)
        cal_preds.append(calibrator.calibrate(p, recent_residuals[-28:]))
        actual_val = series[t].flexible_spend_minor
        assert actual_val is not None
        recent_residuals.append(actual_val - p.point_minor)

    for name, plist in [("F2_hist_gbr_quantile", gbr_preds), ("F5_hist_gbr+personal", cal_preds)]:
        m = evaluate_forecasts(actuals, plist)
        p50 = float(np.percentile(gbr_lat_ms, 50))
        p95 = float(np.percentile(gbr_lat_ms, 95))
        print(
            f"{name:24s} | n={m.n_evaluated:3d} | "
            f"MAE={m.mae_minor/100:7.2f} GBP | RMSE={m.rmse_minor/100:7.2f} GBP | "
            f"Bias={m.bias_minor/100:+6.2f} | Cov80={m.interval_coverage_80:5.2%} | "
            f"p50={p50:.3f}ms p95={p95:.3f}ms"
        )


if __name__ == "__main__":
    main()
