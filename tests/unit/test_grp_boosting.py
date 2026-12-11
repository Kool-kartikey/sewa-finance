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

from sewa_finance.domain import TransactionType
from sewa_finance.forecast import (
    FEATURE_NAMES,
    ForecastPoint,
    PersonalResidualCalibrator,
    SklearnQuantileBoostingForecaster,
    build_daily_series,
    extract_features_for_next_day,
)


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
        X = rng.normal(size=(40, len(FEATURE_NAMES) + 1))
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


if __name__ == "__main__":
    unittest.main()
