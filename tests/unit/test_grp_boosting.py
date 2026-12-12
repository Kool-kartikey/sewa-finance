"""Unit tests for Phase 3 GRP lagged features, quantile boosting, and personal calibration."""

from __future__ import annotations

import sys
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = TESTS_DIR.parent / "src"
sys.path.insert(0, str(SRC_DIR))
sys.path.insert(0, str(TESTS_DIR))

import unittest
from datetime import date, timedelta

import numpy as np
from fixtures.scenarios import ist_dt, make_tx

from sewa_finance.domain import Transaction, TransactionStatus, TransactionType
from sewa_finance.forecast import (
    FEATURE_NAMES,
    ForecastModelStore,
    ForecastPoint,
    PersonalResidualCalibrator,
    SklearnQuantileBoostingForecaster,
    build_daily_series,
    extract_features_for_next_day,
    forecast_horizon_profile,
    forecast_next_day,
)
from sewa_finance.forecast.lagged_features import DEFAULT_KNOWN_REGIONS


class TestGrpBoostingAndCalibration(unittest.TestCase):
    def test_lagged_features_shape_and_scaling(self) -> None:
        start = date(2026, 11, 1)
        end = date(2026, 11, 15)
        observed = {start + timedelta(days=i) for i in range(15)}
        txs = [make_tx(f"t{i}", TransactionType.EXPENSE, 100, ist_dt(2026, 11, 1 + i)) for i in range(15)]
        series = build_daily_series(txs, start, end, "Asia/Kolkata", observed)

        feats_raw = extract_features_for_next_day(series, "flexible_spend_minor", scale_divisor=1.0)
        feats_scaled = extract_features_for_next_day(series, "flexible_spend_minor", scale_divisor=10000.0)
        self.assertEqual(len(feats_raw), len(FEATURE_NAMES))
        self.assertAlmostEqual(feats_scaled[0], 1.0, places=5)  # 10000 paise / 10000

    def test_quantile_boosting_fit_and_quantile_order(self) -> None:
        rng = np.random.default_rng(42)
        X = rng.normal(size=(40, len(FEATURE_NAMES) + len(DEFAULT_KNOWN_REGIONS) + 1))
        y = np.maximum(0.0, 5000.0 + 1000.0 * X[:, 0] + rng.normal(scale=500.0, size=40))

        model = SklearnQuantileBoostingForecaster(max_iter=20, max_depth=3, include_region_feature=True)
        model.fit(X, y)

        start = date(2026, 11, 1)
        end = date(2026, 11, 10)
        observed = {start + timedelta(days=i) for i in range(10)}
        txs = [make_tx(f"d{i}", TransactionType.EXPENSE, 50 + i, ist_dt(2026, 11, 1 + i)) for i in range(10)]
        series = build_daily_series(txs, start, end, "Asia/Kolkata", observed)

        pred = model.predict_next(series, region_code="IN")
        self.assertGreaterEqual(pred.point_minor, 0)
        self.assertLessEqual(pred.q10_minor, pred.q50_minor)
        self.assertLessEqual(pred.q50_minor, pred.q90_minor)

    def test_personal_calibrator_shrinkage_and_empty_fallback(self) -> None:
        base = ForecastPoint(1000, 500, 1000, 1500, "F2_hist_gbr_quantile")
        cal = PersonalResidualCalibrator(k_shrink=14.0)
        self.assertEqual(cal.calibrate(base, []), base)

        shifted = cal.calibrate(base, [400] * 14)  # weight = 14 / 28 = 0.5 -> +200
        self.assertEqual(shifted.point_minor, 1200)
        self.assertEqual(shifted.q10_minor, 700)
        self.assertEqual(shifted.q90_minor, 1700)

    def test_forecast_next_day_cold_start_and_gbr_upgrade(self) -> None:
        start = date(2026, 11, 1)
        # Cold start (< 10 causal training rows after min_history_days=7) -> F1_ewma
        short_end = date(2026, 11, 10)
        short_obs = {start + timedelta(days=i) for i in range(10)}
        short_txs = [make_tx(f"s{i}", TransactionType.EXPENSE, 200, ist_dt(2026, 11, 1 + i)) for i in range(10)]
        short_series = build_daily_series(short_txs, start, short_end, "Asia/Kolkata", short_obs)
        cold_pred = forecast_next_day(short_series, region_code="IN")
        self.assertEqual(cold_pred.model_name, "F1_ewma")
        self.assertGreater(cold_pred.point_minor, 0)

        # Sufficient history (25 days -> 18 causal rows >= 10) -> F2_hist_gbr_quantile
        long_end = date(2026, 11, 25)
        long_obs = {start + timedelta(days=i) for i in range(25)}
        long_txs = [
            make_tx(f"l{i}", TransactionType.EXPENSE, 150 + (i % 5) * 20, ist_dt(2026, 11, 1 + i))
            for i in range(25)
        ]
        long_series = build_daily_series(long_txs, start, long_end, "Asia/Kolkata", long_obs)
        gbr_pred = forecast_next_day(long_series, region_code="IN")
        self.assertEqual(gbr_pred.model_name, "F2_hist_gbr_quantile")
        self.assertGreater(gbr_pred.point_minor, 0)
        self.assertLessEqual(gbr_pred.q10_minor, gbr_pred.q50_minor)
        self.assertLessEqual(gbr_pred.q50_minor, gbr_pred.q90_minor)

    def test_forecast_horizon_profile_causal_cold_start_and_essentials_isolation(self) -> None:
        start = date(2026, 11, 1)

        # Essential-only spending must not count as discretionary forecast history
        ess_obs = {start + timedelta(days=i) for i in range(10)}
        ess_txs = [
            Transaction(
                transaction_id=f"e{i}",
                uid="user_in_001",
                effective_at=ist_dt(2026, 11, 1 + i),
                recorded_at=ist_dt(2026, 11, 1 + i),
                tx_type=TransactionType.EXPENSE,
                status=TransactionStatus.SETTLED,
                amount_minor=30000,
                currency="INR",
                category_id="food_groceries",
                essential_flag=True,
            )
            for i in range(10)
        ]
        ess_series = build_daily_series(ess_txs, start, date(2026, 11, 10), "Asia/Kolkata", ess_obs)
        ess_prof = forecast_horizon_profile(ess_series, horizon_days=7, region_code="IN")
        self.assertFalse(ess_prof.reliable)
        self.assertEqual(ess_prof.fallback_reason, "INSUFFICIENT_DISCRETIONARY_HISTORY")

        # 10 days with weekday/weekend discretionary pattern -> F1_ewma_seasonal_blend
        mix_txs = [
            make_tx(
                f"w{i}",
                TransactionType.EXPENSE,
                400 if (start + timedelta(days=i)).weekday() >= 5 else 100,
                ist_dt(2026, 11, 1 + i),
            )
            for i in range(10)
        ]
        mix_series = build_daily_series(mix_txs, start, date(2026, 11, 10), "Asia/Kolkata", ess_obs)
        blend_prof = forecast_horizon_profile(mix_series, horizon_days=5, region_code="IN")
        self.assertTrue(blend_prof.reliable)
        self.assertEqual(blend_prof.model_name, "F1_ewma_seasonal_blend")
        self.assertEqual(len(blend_prof.target_profile_minor), 5)

        # 25 days -> F2_hist_gbr_quantile multi-day rollout
        long_obs = {start + timedelta(days=i) for i in range(25)}
        long_txs = [
            make_tx(
                f"g{i}",
                TransactionType.EXPENSE,
                350 if (start + timedelta(days=i)).weekday() >= 5 else 120,
                ist_dt(2026, 11, 1 + i),
            )
            for i in range(25)
        ]
        long_series = build_daily_series(long_txs, start, date(2026, 11, 25), "Asia/Kolkata", long_obs)
        gbr_prof = forecast_horizon_profile(long_series, horizon_days=5, region_code="IN")
        self.assertTrue(gbr_prof.reliable)
        self.assertEqual(gbr_prof.model_name, "F2_hist_gbr_quantile")
        self.assertEqual(len(gbr_prof.points), 5)
        for pt in gbr_prof.points:
            self.assertGreaterEqual(pt.point_minor, 0)
            self.assertLessEqual(pt.q10_minor, pt.q50_minor)
            self.assertLessEqual(pt.q50_minor, pt.q90_minor)

    def test_model_store_caches_persists_and_invalidates(self) -> None:
        import tempfile
        from unittest import mock

        start = date(2026, 11, 1)
        obs = {start + timedelta(days=i) for i in range(25)}
        txs = [make_tx(f"c{i}", TransactionType.EXPENSE, 150 + (i % 4) * 30, ist_dt(2026, 11, 1 + i)) for i in range(25)]
        series = build_daily_series(txs, start, date(2026, 11, 25), "Asia/Kolkata", obs)

        with tempfile.TemporaryDirectory() as tmpdir:
            store1 = ForecastModelStore(cache_dir=tmpdir)
            with mock.patch.object(
                SklearnQuantileBoostingForecaster,
                "fit",
                wraps=SklearnQuantileBoostingForecaster.fit,
                autospec=True,
            ) as spy_fit:
                p1 = forecast_horizon_profile(series, horizon_days=5, model_store=store1, uid="u1")
                self.assertFalse(p1.cache_hit)
                self.assertIsNotNone(p1.model_version)
                self.assertEqual(spy_fit.call_count, 1)

                # Second call with identical history must hit cache without calling fit()
                p2 = forecast_horizon_profile(series, horizon_days=5, model_store=store1, uid="u1")
                self.assertTrue(p2.cache_hit)
                self.assertEqual(p2.model_version, p1.model_version)
                self.assertEqual(spy_fit.call_count, 1)

                # New store instance loads persisted artifact from disk without retraining
                store2 = ForecastModelStore(cache_dir=tmpdir)
                p3 = forecast_horizon_profile(series, horizon_days=5, model_store=store2, uid="u1")
                self.assertTrue(p3.cache_hit)
                self.assertEqual(spy_fit.call_count, 1)

                # Adding a new day with allow_background=True serves cached model and retrains in background
                obs_ext = obs | {date(2026, 11, 26)}
                txs_ext = txs + [make_tx("c25", TransactionType.EXPENSE, 200, ist_dt(2026, 11, 26))]
                series_ext = build_daily_series(txs_ext, start, date(2026, 11, 26), "Asia/Kolkata", obs_ext)
                p4 = forecast_horizon_profile(
                    series_ext, horizon_days=5, model_store=store2, uid="u1", allow_background=True
                )
                self.assertTrue(p4.cache_hit)
                store2.wait_for_background_jobs()
                versions = store2.list_versions("u1")
                self.assertGreaterEqual(len(versions), 1)

                # Invalidation removes in-memory and disk artifacts
                store2.invalidate("u1")
                self.assertEqual(store2.list_versions("u1"), [])
                self.assertEqual(list(Path(tmpdir).glob("u1*")), [])


if __name__ == "__main__":
    unittest.main()
