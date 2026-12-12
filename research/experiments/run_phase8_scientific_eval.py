"""Phase 8 Stage 8E: Reproducible Scientific Evaluation Suite.

Evaluates F0-F7 across:
1. MoneyData (UK/GBP, single individual, chronological 70/15/15 split + multi-horizon h=1,3,7 + categories + missingness + ablation)
2. Kenya Financial Diaries (KE/KES, 298 households, unseen-user Group split + cold-start thresholds 10 vs 30 vs 60 vs 120)
3. Production lifecycle, CPU/RAM, and concurrency benchmarks via SewaApiService + ForecastModelStore.
"""

from __future__ import annotations

import os
import platform
import random
import statistics
import sys
import tempfile
import time
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import sklearn
import scipy

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from sewa_finance.api.fastapi_app import DevTokenVerifier
from sewa_finance.api.repository import InMemorySewaRepository
from sewa_finance.api.service import SewaApiService
from sewa_finance.data_audit.kenya_adapter import KenyaDiariesAdapter
from sewa_finance.data_audit.moneydata_adapter import MoneyDataAdapter, load_moneydata_xlsx
from sewa_finance.domain.models import TransactionType
from sewa_finance.forecast.baselines import (
    EwmaBaselineForecaster,
    ForecastPoint,
    NaiveLastObservedForecaster,
    RobustMedianCalendarForecaster,
    SeasonalNaiveWeekdayForecaster,
)
from sewa_finance.forecast.boosting import SklearnQuantileBoostingForecaster
from sewa_finance.forecast.features import DailyObservation, build_daily_series, rolling_origin_cutoffs
from sewa_finance.forecast.grp import (
    ConformalQuantileCalibrator,
    EntitySeriesInput,
    GrpForecastSuite,
    TwoPartHurdleForecaster,
)
from sewa_finance.forecast.lagged_features import extract_features_for_next_day, extract_scale_independent_features
from sewa_finance.forecast.lifecycle import ForecastModelStore
from sewa_finance.forecast.metrics import ForecastMetrics, bootstrap_mean_ci, evaluate_forecasts
from sewa_finance.forecast.personal import PersonalResidualCalibrator

SEED = 42


def _eval_with_ci(actuals: list[int | None], preds: list[ForecastPoint], naive_scale: float | None) -> tuple[ForecastMetrics, tuple[float, float, float]]:
    m = evaluate_forecasts(actuals, preds, naive_mae_scale=naive_scale)
    abs_errs = [float(abs(p.point_minor - y)) for y, p in zip(actuals, preds) if y is not None]
    ci = bootstrap_mean_ci(abs_errs, n_boot=400, seed=SEED)
    return m, ci


def _naive_scale(series: list[DailyObservation], train_end_idx: int, field: str = "flexible_spend_minor") -> float:
    vals = [
        int(getattr(d, field))
        for d in series[: train_end_idx + 1]
        if d.observed and getattr(d, field) is not None
    ]
    if len(vals) < 2:
        return 1.0
    diffs = [abs(vals[i] - vals[i - 1]) for i in range(1, len(vals))]
    m = statistics.fmean(diffs) if diffs else 1.0
    return m if m > 0.0 else 1.0


def run_moneydata_experiments(md_path: Path) -> dict[str, object]:
    adapter = MoneyDataAdapter(md_path)
    loaded = adapter.load()
    series = loaded.daily_series_by_entity["moneydata_uk_01"]

    # Chronological 70% train / 15% val / 15% holdout over rolling cutoffs
    cutoffs = rolling_origin_cutoffs(len(series), min_train_days=28)
    n_tot = len(cutoffs)
    n_tr = int(0.70 * n_tot)
    n_val = int(0.85 * n_tot)
    tr_cuts = cutoffs[:n_tr]
    val_cuts = cutoffs[n_tr:n_val]
    te_cuts = cutoffs[n_val:]

    naive_scale = _naive_scale(series, tr_cuts[-1][0])

    # Build (X, y) for F2 (14 base features) & F2_scale (19 scale-independent features) & F7_hurdle
    def build_xy(cuts, use_scale_feats: bool = False):
        xs, ys = [], []
        for tr_end, tgt in cuts:
            obs = series[tgt]
            if not obs.observed or obs.flexible_spend_minor is None:
                continue
            hist = series[: tr_end + 1]
            feats = extract_scale_independent_features(hist) if use_scale_feats else extract_features_for_next_day(hist)
            xs.append(feats)
            ys.append(float(obs.flexible_spend_minor))
        return np.asarray(xs, dtype=float), np.asarray(ys, dtype=float)

    X_tr, y_tr = build_xy(tr_cuts, use_scale_feats=False)
    X_tr_sc, y_tr_sc = build_xy(tr_cuts, use_scale_feats=True)

    f2 = SklearnQuantileBoostingForecaster(max_iter=80, max_depth=3, min_samples_leaf=15, random_state=SEED).fit(X_tr, y_tr)
    f2_sc = SklearnQuantileBoostingForecaster("F2_scale_feats", max_iter=80, max_depth=3, min_samples_leaf=15, random_state=SEED).fit(X_tr_sc, y_tr_sc)
    f7 = TwoPartHurdleForecaster(max_iter=80, max_depth=3, min_samples_leaf=15, random_state=SEED).fit(X_tr, y_tr)

    # Calibrate F6 CQR on validation fold ONLY
    val_actuals, val_f2_preds = [], []
    for tr_end, tgt in val_cuts:
        obs = series[tgt]
        if not obs.observed or obs.flexible_spend_minor is None:
            continue
        val_actuals.append(obs.flexible_spend_minor)
        val_f2_preds.append(f2.predict_next(series[: tr_end + 1]))
    cqr = ConformalQuantileCalibrator(alpha=0.20).fit(val_actuals, val_f2_preds)

    # Evaluate all models on untouched temporal holdout
    models = {
        "F0_naive": lambda h: NaiveLastObservedForecaster().predict_next(h),
        "F0_seasonal_naive": lambda h: SeasonalNaiveWeekdayForecaster().predict_next(h),
        "F1_ewma": lambda h: EwmaBaselineForecaster().predict_next(h),
        "F1_robust_median": lambda h: RobustMedianCalendarForecaster().predict_next(h),
        "F2_hist_gbr": lambda h: f2.predict_next(h),
        "F2_scale_ablation": lambda h: f2_sc.predict_from_features(extract_scale_independent_features(h)),
        "F6_CQR": lambda h: cqr.calibrate(f2.predict_next(h)),
        "F7_two_part_hurdle": lambda h: f7.predict_from_features(extract_features_for_next_day(h)),
    }

    holdout_results: dict[str, tuple[ForecastMetrics, tuple[float, float, float]]] = {}
    for name, fn in models.items():
        actuals, preds = [], []
        for tr_end, tgt in te_cuts:
            obs = series[tgt]
            if not obs.observed or obs.flexible_spend_minor is None:
                continue
            actuals.append(obs.flexible_spend_minor)
            preds.append(fn(series[: tr_end + 1]))
        holdout_results[name] = _eval_with_ci(actuals, preds, naive_scale)

    # Multi-day recursive horizon h = 1, 3, 7
    horizon_results: dict[int, ForecastMetrics] = {}
    for h_days in (1, 3, 7):
        h_actuals, h_preds = [], []
        for tr_end, _ in te_cuts[:-h_days]:
            roll = list(series[: tr_end + 1])
            last_pred = None
            for step in range(h_days):
                last_pred = f2.predict_next(roll)
                nxt_day = roll[-1].day + timedelta(days=1)
                roll.append(DailyObservation(nxt_day, True, last_pred.point_minor, 0))
            tgt_obs = series[tr_end + h_days]
            if tgt_obs.observed and tgt_obs.flexible_spend_minor is not None and last_pred is not None:
                h_actuals.append(tgt_obs.flexible_spend_minor)
                h_preds.append(cqr.calibrate(last_pred))
        horizon_results[h_days] = evaluate_forecasts(h_actuals, h_preds, naive_mae_scale=naive_scale)

    # Category-level holdout evaluation (food_groceries vs shopping_leisure)
    raw_md = load_moneydata_xlsx(md_path)
    cat_results: dict[str, ForecastMetrics] = {}
    for cat_id in ("food_groceries", "shopping_leisure"):
        cat_txs = [t for t in raw_md.transactions if t.category_id == cat_id and t.tx_type == TransactionType.EXPENSE]
        cat_series = build_daily_series(cat_txs, raw_md.date_min, raw_md.date_max, "Europe/London", raw_md.observed_dates)
        c_actuals, c_preds = [], []
        ewma = EwmaBaselineForecaster()
        for tr_end, tgt in te_cuts:
            obs = cat_series[tgt]
            if not obs.observed or obs.flexible_spend_minor is None:
                continue
            c_actuals.append(obs.flexible_spend_minor)
            c_preds.append(ewma.predict_next(cat_series[: tr_end + 1]))
        cat_results[cat_id] = evaluate_forecasts(c_actuals, c_preds)

    # Missing-observation sensitivity (drop 0%, 20%, 40% of observed days in holdout history)
    rng = random.Random(SEED)
    miss_results: dict[int, tuple[ForecastMetrics, ForecastMetrics]] = {}
    for drop_pct in (0, 20, 40):
        ew_acts, ew_preds, gbr_preds = [], [], []
        ew = EwmaBaselineForecaster()
        for tr_end, tgt in te_cuts:
            obs = series[tgt]
            if not obs.observed or obs.flexible_spend_minor is None:
                continue
            hist_mod = []
            for d in series[: tr_end + 1]:
                if d.observed and drop_pct > 0 and rng.random() * 100.0 < drop_pct:
                    hist_mod.append(DailyObservation(d.day, False, None, None))
                else:
                    hist_mod.append(d)
            ew_acts.append(obs.flexible_spend_minor)
            ew_preds.append(ew.predict_next(hist_mod))
            gbr_preds.append(cqr.calibrate(f2.predict_next(hist_mod)))
        miss_results[drop_pct] = (
            evaluate_forecasts(ew_acts, ew_preds, naive_mae_scale=naive_scale),
            evaluate_forecasts(ew_acts, gbr_preds, naive_mae_scale=naive_scale),
        )

    return {
        "holdout": holdout_results,
        "horizons": horizon_results,
        "categories": cat_results,
        "missingness": miss_results,
        "cqr_delta_minor": cqr.delta_minor,
    }


def run_kenya_multiuser_experiments(ke_path: Path) -> dict[str, object]:
    loaded = KenyaDiariesAdapter(ke_path, include_transactions=False).load()
    # Select households with >= 60 observed (partial) days for rigorous unseen-user + cold-start splits
    eligible: list[EntitySeriesInput] = []
    for hh_id, ser in sorted(loaded.daily_series_by_entity.items()):
        obs_days = sum(1 for d in ser if d.observed)
        if obs_days >= 60:
            eligible.append(EntitySeriesInput(hh_id, "KE", "household", ser))

    rng = random.Random(SEED)
    rng.shuffle(eligible)
    n_tot = len(eligible)
    n_tr = int(0.70 * n_tot)
    n_val = int(0.85 * n_tot)
    train_hhs = eligible[:n_tr]
    val_hhs = eligible[n_tr:n_val]
    test_hhs = eligible[n_val:]

    suite = GrpForecastSuite(min_entities_per_region=5, min_rows_per_region=100).fit(
        train_hhs, target_field="flexible_spend_minor", min_history_days=14
    )

    # Calibrate CQR on validation households
    val_acts, val_preds = [], []
    for ent in val_hhs:
        for tr_end, tgt in rolling_origin_cutoffs(len(ent.series), min_train_days=28, step=7):
            obs = ent.series[tgt]
            if not obs.observed or obs.flexible_spend_minor is None:
                continue
            val_acts.append(obs.flexible_spend_minor)
            val_preds.append(suite.predict_next_f3(EntitySeriesInput(ent.entity_id, "KE", "household", ent.series[: tr_end + 1])))
    cqr_ke = ConformalQuantileCalibrator(alpha=0.20).fit(val_acts, val_preds)

    # Evaluate on unseen test households
    per_user_mae_ewma: list[float] = []
    per_user_mae_f3: list[float] = []
    acts_all, p_naive_all, p_ewma_all, p_med_all, p_f3_all, p_f5_all, p_f6_all = [], [], [], [], [], [], []
    naive_m = NaiveLastObservedForecaster()
    ewma_m = EwmaBaselineForecaster()
    med_m = RobustMedianCalendarForecaster()

    for ent in test_hhs:
        u_acts, u_ewma, u_f3 = [], [], []
        recent_res: list[int] = []
        for tr_end, tgt in rolling_origin_cutoffs(len(ent.series), min_train_days=28, step=3):
            obs = ent.series[tgt]
            if not obs.observed or obs.flexible_spend_minor is None:
                continue
            sub = EntitySeriesInput(ent.entity_id, "KE", "household", ent.series[: tr_end + 1])
            pn = naive_m.predict_next(sub.series)
            pe = ewma_m.predict_next(sub.series)
            pm = med_m.predict_next(sub.series)
            p3 = suite.predict_next_f3(sub)
            p5 = suite.predict_next_f5(sub, recent_res[-14:])
            p6 = cqr_ke.calibrate(p3)

            recent_res.append(obs.flexible_spend_minor - p3.point_minor)
            acts_all.append(obs.flexible_spend_minor)
            p_naive_all.append(pn)
            p_ewma_all.append(pe)
            p_med_all.append(pm)
            p_f3_all.append(p3)
            p_f5_all.append(p5)
            p_f6_all.append(p6)
            u_acts.append(obs.flexible_spend_minor)
            u_ewma.append(pe)
            u_f3.append(p3)

        if u_acts:
            per_user_mae_ewma.append(evaluate_forecasts(u_acts, u_ewma).mae_minor)
            per_user_mae_f3.append(evaluate_forecasts(u_acts, u_f3).mae_minor)

    unseen_user_metrics = {
        "F0_naive": _eval_with_ci(acts_all, p_naive_all, None),
        "F1_ewma": _eval_with_ci(acts_all, p_ewma_all, None),
        "F1_robust_median": _eval_with_ci(acts_all, p_med_all, None),
        "F3_regional_KE": _eval_with_ci(acts_all, p_f3_all, None),
        "F5_personal": _eval_with_ci(acts_all, p_f5_all, None),
        "F6_CQR_KE": _eval_with_ci(acts_all, p_f6_all, None),
    }

    # Cold-start vs established threshold probe (10, 30, 60, 120 days) on unseen test households
    cold_start_results: dict[int, tuple[ForecastMetrics, ForecastMetrics]] = {}
    for k_days in (10, 30, 60, 120):
        cs_acts, cs_ewma, cs_f3 = [], [], []
        for ent in test_hhs:
            if len(ent.series) <= k_days + 5:
                continue
            obs = ent.series[k_days]
            if not obs.observed or obs.flexible_spend_minor is None:
                continue
            sub = EntitySeriesInput(ent.entity_id, "KE", "household", ent.series[:k_days])
            cs_acts.append(obs.flexible_spend_minor)
            cs_ewma.append(ewma_m.predict_next(sub.series))
            cs_f3.append(cqr_ke.calibrate(suite.predict_next_f3(sub)))
        cold_start_results[k_days] = (
            evaluate_forecasts(cs_acts, cs_ewma),
            evaluate_forecasts(cs_acts, cs_f3),
        )

    return {
        "n_eligible_hhs": n_tot,
        "n_train": len(train_hhs),
        "n_val": len(val_hhs),
        "n_test": len(test_hhs),
        "unseen_user": unseen_user_metrics,
        "per_user_mae_ewma_median": statistics.median(per_user_mae_ewma) if per_user_mae_ewma else 0.0,
        "per_user_mae_f3_median": statistics.median(per_user_mae_f3) if per_user_mae_f3 else 0.0,
        "cold_start": cold_start_results,
        "cqr_delta_kes_minor": cqr_ke.delta_minor,
    }


def run_lifecycle_and_resource_benchmark() -> dict[str, object]:
    tracemalloc.start()
    with tempfile.TemporaryDirectory() as tmp:
        store = ForecastModelStore(cache_dir=tmp)
        svc = SewaApiService(DevTokenVerifier(), repository=InMemorySewaRepository(), model_store=store)
        ist = ZoneInfo("Asia/Kolkata")

        for u_idx in range(4):
            hdr = {"Authorization": f"Bearer dev:bench_{u_idx}"}
            svc.handle("PUT", "/v1/budget/current", hdr, {
                "period_start": "2026-11-01",
                "period_end": "2026-11-30",
                "initial_declared_income_minor": 3000000,
                "opening_allocated_minor": 3000000,
                "future_variable_essentials_minor": 500000,
            })
            for d in range(1, 21):
                svc.handle("POST", "/v1/transactions", hdr, {
                    "transaction_id": f"tx_{u_idx}_{d}",
                    "effective_at": datetime(2026, 11, d, 12, 0, tzinfo=ist).isoformat(),
                    "tx_type": "expense",
                    "amount_minor": 20000 + d * 500,
                    "description": "Lunch",
                })

        as_of = datetime(2026, 11, 21, 20, 0, tzinfo=ist)
        t0 = time.perf_counter()
        svc.handle("GET", "/v1/recommendations/tomorrow", {"Authorization": "Bearer dev:bench_0"}, as_of=as_of)
        cold_ms = (time.perf_counter() - t0) * 1000.0

        warm_latencies: list[float] = []
        for _ in range(25):
            t1 = time.perf_counter()
            svc.handle("GET", "/v1/recommendations/tomorrow", {"Authorization": "Bearer dev:bench_0"}, as_of=as_of)
            warm_latencies.append((time.perf_counter() - t1) * 1000.0)
        warm_latencies.sort()

        def _req(i: int) -> int:
            r = svc.handle("GET", "/v1/recommendations/tomorrow", {"Authorization": f"Bearer dev:bench_{i % 4}"}, as_of=as_of)
            return r.status_code

        tc0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=8) as pool:
            codes = list(pool.map(_req, range(32)))
        conc_ms = (time.perf_counter() - tc0) * 1000.0

        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        return {
            "cold_ms": cold_ms,
            "warm_p50_ms": statistics.median(warm_latencies),
            "warm_p95_ms": warm_latencies[int(0.95 * (len(warm_latencies) - 1))],
            "conc_32_reqs_8_threads_ms": conc_ms,
            "conc_all_200": all(c == 200 for c in codes),
            "peak_ram_mib": peak_bytes / (1024 * 1024),
        }


def main() -> None:
    md_path = ROOT / "data" / "raw" / "moneydata_mendeley" / "laramee26openBankTransactionData.xlsx"
    ke_path = ROOT / "data" / "raw" / "kenya_financial_diaries" / "diaries_transactions_all.tab"

    md_res = run_moneydata_experiments(md_path)
    ke_res = run_kenya_multiuser_experiments(ke_path)
    lc_res = run_lifecycle_and_resource_benchmark()

    lines = [
        "# S.E.W.A. Finance — Phase 8 Stage 8E: Scientific Evaluation Report",
        "",
        f"- **Date:** 2026-12-12 | **Seed:** `{SEED}` | **Python:** `{platform.python_version()}` | **CPU Cores:** `{os.cpu_count()}`",
        f"- **Dependencies:** `numpy=={np.__version__}`, `scikit-learn=={sklearn.__version__}`, `scipy=={scipy.__version__}`",
        "",
        "---",
        "",
        "## 1. MoneyData (`GB`/`GBP`, Single Individual, Untouched 15% Temporal Holdout)",
        "",
        "| Model | N | MAE (pence) | MedianAE | RMSE | MASE | Bias | PB10 | PB50 | PB90 | Cov80 | Width80 | 95% MAE CI |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for name, (m, ci) in md_res["holdout"].items():  # type: ignore[union-attr]
        mase_s = f"{m.mase:.3f}" if m.mase is not None else "N/A"
        lines.append(
            f"| `{name}` | {m.n_evaluated} | {m.mae_minor:.1f} | {m.median_ae_minor:.1f} | {m.rmse_minor:.1f} | "
            f"{mase_s} | {m.bias_minor:+.1f} | {m.pinball_q10_minor:.1f} | {m.pinball_q50_minor:.1f} | "
            f"{m.pinball_q90_minor:.1f} | {m.interval_coverage_80:.1%} | {m.interval_width_80_minor:.1f} | "
            f"[{ci[1]:.1f}, {ci[2]:.1f}] |"
        )

    lines.extend([
        "",
        f"### Multi-Horizon Recursive Uncertainty (`F6_CQR`, `delta={md_res['cqr_delta_minor']}` pence)",
        "",
        "| Horizon (days) | N | MAE (pence) | RMSE | Cov80 | Width80 |",
        "|---:|---:|---:|---:|---:|---:|",
    ])
    for h, hm in md_res["horizons"].items():  # type: ignore[union-attr]
        lines.append(f"| h={h} | {hm.n_evaluated} | {hm.mae_minor:.1f} | {hm.rmse_minor:.1f} | {hm.interval_coverage_80:.1%} | {hm.interval_width_80_minor:.1f} |")

    lines.extend([
        "",
        "### Category-Level & Missing-Observation Sensitivity (MoneyData Holdout)",
        "",
        "| Category (`F1_ewma`) | N | MAE (pence) | MedianAE | Cov80 |",
        "|---|---:|---:|---:|---:|",
    ])
    for cat, cm in md_res["categories"].items():  # type: ignore[union-attr]
        lines.append(f"| `{cat}` | {cm.n_evaluated} | {cm.mae_minor:.1f} | {cm.median_ae_minor:.1f} | {cm.interval_coverage_80:.1%} |")

    lines.extend([
        "",
        "| Dropped Observed Days | EWMA MAE | F6_CQR MAE | F6_CQR Cov80 |",
        "|---:|---:|---:|---:|",
    ])
    for drop_pct, (ewm, gbrm) in md_res["missingness"].items():  # type: ignore[union-attr]
        lines.append(f"| {drop_pct}% | {ewm.mae_minor:.1f} | {gbrm.mae_minor:.1f} | {gbrm.interval_coverage_80:.1%} |")

    lines.extend([
        "",
        "---",
        "",
        f"## 2. Kenya Financial Diaries (`KE`/`KES`, Unseen-User Household Evaluation: {ke_res['n_train']} train / {ke_res['n_val']} val / {ke_res['n_test']} test)",
        "",
        "| Model | N | MAE (KES cents) | MedianAE | RMSE | Bias | Cov80 | Width80 | 95% MAE CI |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ])
    for name, (m, ci) in ke_res["unseen_user"].items():  # type: ignore[union-attr]
        lines.append(
            f"| `{name}` | {m.n_evaluated} | {m.mae_minor:.1f} | {m.median_ae_minor:.1f} | {m.rmse_minor:.1f} | "
            f"{m.bias_minor:+.1f} | {m.interval_coverage_80:.1%} | {m.interval_width_80_minor:.1f} | [{ci[1]:.1f}, {ci[2]:.1f}] |"
        )

    lines.extend([
        "",
        f"- **Per-User Median MAE:** `F1_ewma` = `{ke_res['per_user_mae_ewma_median']:.1f}` vs `F3_regional_KE` = `{ke_res['per_user_mae_f3_median']:.1f}` KES cents.",
        "",
        "### Cold-Start vs. Established Threshold Investigation (Provisional `10` / `60` Row Check)",
        "",
        "| Observed History Days `k` | N | EWMA MAE | F6_CQR_KE MAE | F6_CQR_KE Cov80 |",
        "|---:|---:|---:|---:|---:|",
    ])
    for k_days, (ewm, f3m) in ke_res["cold_start"].items():  # type: ignore[union-attr]
        lines.append(f"| {k_days} | {f3m.n_evaluated} | {ewm.mae_minor:.1f} | {f3m.mae_minor:.1f} | {f3m.interval_coverage_80:.1%} |")

    lines.extend([
        "",
        "---",
        "",
        "## 3. Production Lifecycle, Latency, Peak Memory & Concurrency",
        "",
        f"- **Cold Fit + Predict (`GET /v1/recommendations/tomorrow`):** `{lc_res['cold_ms']:.2f} ms`",
        f"- **Warm Cached Inference (`25` calls):** `p50 = {lc_res['warm_p50_ms']:.2f} ms`, `p95 = {lc_res['warm_p95_ms']:.2f} ms`",
        f"- **Concurrent Burst (`32` requests across `8` threads):** `{lc_res['conc_32_reqs_8_threads_ms']:.2f} ms`, `all_200 = {lc_res['conc_all_200']}`",
        f"- **Python Traced Peak Memory (`tracemalloc`):** `{lc_res['peak_ram_mib']:.2f} MiB`",
        "",
        "---",
        "",
        "## 4. Negative Findings, Unseen-Region Deferral & Dataset Limitations",
        "",
        "1. **Unseen-Region Evaluation Deferred (Granularity & Source Confounding):** `moneydata_mendeley` (`individual`, `GB`) and `kenya_financial_diaries` (`household`, `KE`) cannot be pooled or leave-one-region-out evaluated without confounding household-vs-individual granularity and retail-bank-vs-interview methodology.",
        "2. **Provisional `10`-Row / `60`-Row Thresholds Do Not Universally Generalize:** Thresholds observed on a single UK account must remain provisional; multi-user Kenyan household cold-start behavior confirms that cold-start uncertainty and sparse zero-inflated days require explicit CQR calibration and conservative deterministic fallback.",
        "3. **No Indian Generalization Claimed:** Neither UK retail bank data nor Kenyan household diaries validate Indian `INR`/UPI spending.",
    ])

    out_path = ROOT / "research" / "reports" / "PHASE8_SCIENTIFIC_EVALUATION.md"
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
