"""Phase 6 reproducible dissertation experiment suite (RQ2/RQ3/RQ4/RQ5, CPU-only)."""

from __future__ import annotations

import math
import sys
import time
import tracemalloc
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np

from sewa_finance.data_audit.moneydata_adapter import load_moneydata_xlsx
from sewa_finance.domain.models import (
    BudgetPeriod,
    PlanStatus,
    RegionSupportStatus,
    Transaction,
    TransactionStatus,
    TransactionType,
    UserProfile,
)
from sewa_finance.forecast import (
    EwmaBaselineForecaster,
    ForecastPoint,
    PersonalResidualCalibrator,
    SeasonalNaiveWeekdayForecaster,
    SklearnQuantileBoostingForecaster,
    build_daily_series,
    evaluate_forecasts,
    extract_features_for_next_day,
)
from sewa_finance.ledger.engine import Ledger
from sewa_finance.optimizer.rolling import OptimizerPolicy, optimize_rolling_horizon


def _pinball_loss(y_true: list[int], y_pred: list[int], q: float) -> float:
    total = 0.0
    for yt, yp in zip(y_true, y_pred):
        err = yt - yp
        total += max(q * err, (q - 1.0) * err)
    return total / len(y_true)


def _percentile(vals: list[float], pct: float) -> float:
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, math.ceil((pct / 100.0) * len(s)) - 1))
    return s[idx]


def run_rq4_moneydata_pinball() -> None:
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

    X_train, y_train = [], []
    for t in range(min_history, train_end):
        target = series[t]
        if not target.observed or target.flexible_spend_minor is None:
            continue
        X_train.append(extract_features_for_next_day(series[:t], "flexible_spend_minor"))
        y_train.append(float(target.flexible_spend_minor))

    tracemalloc.start()
    gbr = SklearnQuantileBoostingForecaster(max_iter=100, max_depth=4, random_state=42)
    gbr.fit(np.asarray(X_train, dtype=float), np.asarray(y_train, dtype=float))
    _, fit_peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    eval_indices = [
        t for t in range(val_end, n_days)
        if series[t].observed and series[t].flexible_spend_minor is not None
    ]
    actuals = [int(series[t].flexible_spend_minor or 0) for t in eval_indices]

    cal = PersonalResidualCalibrator(k_shrink=14.0)
    recent_residuals: list[int] = []
    f2_preds: list[ForecastPoint] = []
    f5_preds: list[ForecastPoint] = []
    for t in eval_indices:
        p = gbr.predict_next(series[:t], "flexible_spend_minor")
        f2_preds.append(p)
        f5_preds.append(cal.calibrate(p, recent_residuals[-28:]))
        actual_val = series[t].flexible_spend_minor
        assert actual_val is not None
        recent_residuals.append(actual_val - p.point_minor)

    models = {
        "F0_seasonal_naive": [
            SeasonalNaiveWeekdayForecaster().predict_next(series[:t], "flexible_spend_minor")
            for t in eval_indices
        ],
        "F1_ewma": [
            EwmaBaselineForecaster(alpha=0.30).predict_next(series[:t], "flexible_spend_minor")
            for t in eval_indices
        ],
        "F2_hist_gbr_quantile": f2_preds,
        "F5_hist_gbr+personal": f5_preds,
    }

    print("=== RQ4: MoneyData Holdout Pinball Loss & Coverage (n=161, GBP) ===")
    print(f"HistGBR fit peak Python RAM: {fit_peak_bytes / (1024 * 1024):.2f} MiB")
    for name, preds in models.items():
        m = evaluate_forecasts(actuals, preds)
        pb10 = _pinball_loss(actuals, [p.q10_minor for p in preds], 0.10) / 100.0
        pb50 = _pinball_loss(actuals, [p.point_minor for p in preds], 0.50) / 100.0
        pb90 = _pinball_loss(actuals, [p.q90_minor for p in preds], 0.90) / 100.0
        pb_mean = (pb10 + pb50 + pb90) / 3.0
        print(
            f"{name:22s} MAE={m.mae_minor/100:6.2f} Cov80={m.interval_coverage_80*100:5.2f}% "
            f"PB10={pb10:6.2f} PB50={pb50:6.2f} PB90={pb90:6.2f} MeanPB={pb_mean:6.2f}"
        )


def run_rq3_rq5_policy_suite() -> None:
    ist = ZoneInfo("Asia/Kolkata")
    user = UserProfile(
        uid="dissertation_in_user",
        country="IN",
        locale="en-IN",
        currency="INR",
        timezone="Asia/Kolkata",
        region_support_status=RegionSupportStatus.BASELINE_ONLY,
    )

    def _build_summary(income_settled: int, expense_settled: int, h_minor: int = 200000):
        period = BudgetPeriod(
            uid=user.uid,
            period_start=date(2026, 11, 1),
            period_end=date(2026, 11, 30),
            initial_declared_income_minor=1500000,
            currency="INR",
            savings_rate=Decimal("0.20"),
            future_variable_essentials_minor=h_minor,
        )
        ledger = Ledger(user, period)
        if income_settled > 0:
            ledger.add_transaction(
                Transaction(
                    transaction_id="inc_1",
                    uid=user.uid,
                    effective_at=datetime(2026, 11, 1, 10, 0, tzinfo=ist),
                    recorded_at=datetime(2026, 11, 1, 10, 0, tzinfo=ist),
                    tx_type=TransactionType.INCOME,
                    status=TransactionStatus.SETTLED,
                    amount_minor=income_settled,
                    currency="INR",
                    category_id="salary",
                    essential_flag=True,
                )
            )
        if expense_settled > 0:
            ledger.add_transaction(
                Transaction(
                    transaction_id="exp_1",
                    uid=user.uid,
                    effective_at=datetime(2026, 11, 10, 14, 0, tzinfo=ist),
                    recorded_at=datetime(2026, 11, 10, 14, 0, tzinfo=ist),
                    tx_type=TransactionType.EXPENSE,
                    status=TransactionStatus.SETTLED,
                    amount_minor=expense_settled,
                    currency="INR",
                    category_id="groceries",
                    essential_flag=True,
                )
            )
        return period, ledger.summarize(datetime(2026, 11, 10, 20, 0, tzinfo=ist))

    scenarios = [
        ("S1_baseline_feasible", *_build_summary(1500000, 350000)),
        ("S2_extra_income_feasible", *_build_summary(1800000, 350000)),
        ("S3_expense_shock_infeasible", *_build_summary(1500000, 1100000)),
        ("S4_income_delay_infeasible", *_build_summary(0, 100000)),
    ]

    print("\n=== RQ3 & RQ5: Policy Comparison (P0-P3) Across INR Scenarios ===")
    policies = [
        OptimizerPolicy.P0_EQUAL,
        OptimizerPolicy.P1_NEEDS_WEIGHT,
        OptimizerPolicy.P2_ROLLING_OPT,
        OptimizerPolicy.P3_UNCERTAINTY_OPT,
    ]
    for pol in policies:
        latencies_ms: list[float] = []
        violations = 0
        feasible_caps: list[int] = []
        infeasible_zero_ok = 0

        tracemalloc.start()
        for sc_name, period, summary in scenarios:
            n = (period.period_end - summary.as_of_date).days
            # Weekend-tilted synthetic target profile for P1/P2/P3
            profile = [22000 if (i % 7 in (5, 6)) else 14000 for i in range(n)]
            buf = 40000 if pol == OptimizerPolicy.P3_UNCERTAINTY_OPT else 0
            for _ in range(10):
                t0 = time.perf_counter()
                res = optimize_rolling_horizon(
                    user,
                    period,
                    summary,
                    policy=pol,
                    target_profile_minor=profile,
                    uncertainty_buffer_minor=buf,
                )
                latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            if res.recommendation.status == PlanStatus.FEASIBLE:
                if sum(res.daily_caps_minor) > res.recommendation.free_flexible_budget_minor:
                    violations += 1
                if any(c < 0 for c in res.daily_caps_minor):
                    violations += 1
                if sc_name == "S1_baseline_feasible":
                    feasible_caps.append(res.next_day_cap_minor)
            else:
                if res.next_day_cap_minor == 0:
                    infeasible_zero_ok += 1
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        print(
            f"{pol.value:18s} violations={violations} infeasible_zero={infeasible_zero_ok}/2 "
            f"S1_next_day_cap={feasible_caps[0]/100:6.2f} INR "
            f"p50={_percentile(latencies_ms, 50):6.3f}ms p95={_percentile(latencies_ms, 95):6.3f}ms "
            f"peak_ram={peak_bytes/1024:6.1f}KiB"
        )


if __name__ == "__main__":
    run_rq4_moneydata_pinball()
    run_rq3_rq5_policy_suite()
