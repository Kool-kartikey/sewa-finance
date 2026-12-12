"""Stage 8D tests: F0-F7 model families, scale-independent features, CQR, hurdle, and guards."""

from __future__ import annotations

import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

import numpy as np

TESTS_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = TESTS_DIR.parent / "src"
sys.path.insert(0, str(SRC_DIR))
sys.path.insert(0, str(TESTS_DIR))

from sewa_finance.domain.exceptions import ValidationError
from sewa_finance.forecast.baselines import ForecastPoint, RobustMedianCalendarForecaster
from sewa_finance.forecast.features import DailyObservation, DailyObservationState
from sewa_finance.forecast.grp import (
    ConformalQuantileCalibrator,
    EntitySeriesInput,
    GrpForecastSuite,
    TwoPartHurdleForecaster,
)
from sewa_finance.forecast.lagged_features import (
    encode_region_onehot,
    extract_scale_independent_features,
)


def _make_series(n_days: int, base: int, intermittent: bool = False) -> list[DailyObservation]:
    start = date(2026, 1, 1)
    out: list[DailyObservation] = []
    for i in range(n_days):
        d = start + timedelta(days=i)
        if intermittent and i % 3 != 0:
            flex = 0
        else:
            flex = base + (i % 7) * 50
        out.append(
            DailyObservation(
                day=d,
                observed=True,
                flexible_spend_minor=flex,
                essential_spend_minor=200,
                observation_state=DailyObservationState.PARTIAL,
            )
        )
    return out


class TestStage8dGrpForecasting(unittest.TestCase):
    def test_scale_independent_features_and_onehot_region_encoding(self) -> None:
        s = _make_series(30, base=1000)
        feats = extract_scale_independent_features(
            s,
            declared_income_minor=300000,
            daily_budget_cap_minor=2000,
            payday_day_of_month=1,
        )
        self.assertEqual(len(feats), 19)
        self.assertTrue(all(np.isfinite(feats)))
        # Essential share in [0, 1]
        self.assertGreater(feats[-3], 0.0)
        self.assertLess(feats[-3], 1.0)

        # One-hot region encoding avoids ordinal values
        self.assertEqual(encode_region_onehot("IN"), [1.0, 0.0, 0.0, 0.0, 0.0])
        self.assertEqual(encode_region_onehot("US"), [0.0, 1.0, 0.0, 0.0, 0.0])
        self.assertEqual(encode_region_onehot("JP"), [0.0, 0.0, 0.0, 0.0, 1.0])

    def test_f1_robust_median_and_f6_conformal_cqr(self) -> None:
        s = _make_series(35, base=1200)
        f1 = RobustMedianCalendarForecaster().predict_next(s)
        self.assertEqual(f1.model_name, "F1_robust_median")
        self.assertLessEqual(f1.q10_minor, f1.q50_minor)
        self.assertLessEqual(f1.q50_minor, f1.q90_minor)

        # Narrow predictions under-cover -> CQR widens them symmetrically
        preds = [ForecastPoint(100, 90, 100, 110, "F2") for _ in range(10)]
        y_true = [100, 105, 95, 130, 70, 100, 115, 85, 140, 60]
        cqr = ConformalQuantileCalibrator(alpha=0.20).fit(y_true, preds)
        self.assertGreater(cqr.delta_minor, 0)
        cal = cqr.calibrate(ForecastPoint(100, 90, 100, 110, "F2"))
        self.assertTrue(cal.model_name.endswith("+CQR"))
        self.assertLess(cal.q10_minor, 90)
        self.assertGreater(cal.q90_minor, 110)

    def test_f7_two_part_hurdle_models_occurrence_and_conditional_spend(self) -> None:
        rng = np.random.default_rng(42)
        X = rng.normal(size=(80, 6))
        # Positive spend when X[:, 0] > 0
        y = np.where(X[:, 0] > 0.0, np.maximum(100.0, 500.0 + 150.0 * X[:, 1]), 0.0)
        hurdle = TwoPartHurdleForecaster(min_samples_leaf=5).fit(X, y)

        p_high = hurdle.predict_occurrence_prob([2.0, 0.0, 0.0, 0.0, 0.0, 0.0])
        p_low = hurdle.predict_occurrence_prob([-2.0, 0.0, 0.0, 0.0, 0.0, 0.0])
        self.assertGreater(p_high, p_low)

        pred_low = hurdle.predict_from_features([-2.0, 0.0, 0.0, 0.0, 0.0, 0.0])
        self.assertGreaterEqual(pred_low.q10_minor, 0)
        self.assertLessEqual(pred_low.q10_minor, pred_low.q50_minor)
        self.assertLessEqual(pred_low.q50_minor, pred_low.q90_minor)

    def test_grp_granularity_guard_and_region_sufficiency_deferral(self) -> None:
        ind = EntitySeriesInput("u_uk", "GB", "individual", _make_series(40, 1000))
        hh = EntitySeriesInput("hh_ke", "KE", "household", _make_series(40, 1000))

        # Mixing individual and household targets without justification MUST fail
        suite = GrpForecastSuite()
        with self.assertRaises(ValidationError):
            suite.fit([ind, hh])

        # Single-user GB region (< 5 entities) defers F3 regional training honestly
        suite.fit([ind])
        self.assertFalse(suite.regional_decisions["GB"].sufficient_for_f3)
        f3_fb = suite.predict_next_f3(ind)
        self.assertIn("region_deferred", f3_fb.model_name)

        # Multi-user sufficient region trains F3, F4, F5 cleanly
        ke_entities = [
            EntitySeriesInput(f"hh_{i}", "KE", "household", _make_series(40, 500 + i * 100))
            for i in range(6)
        ]
        suite_ke = GrpForecastSuite(min_entities_per_region=5, min_rows_per_region=50).fit(ke_entities)
        self.assertTrue(suite_ke.regional_decisions["KE"].sufficient_for_f3)
        p3 = suite_ke.predict_next_f3(ke_entities[0])
        p4 = suite_ke.predict_next_f4(ke_entities[0])
        p5 = suite_ke.predict_next_f5(ke_entities[0], recent_residuals_minor=[50, -20, 40])
        self.assertEqual(p3.model_name, "F3_regional_KE")
        self.assertEqual(p4.model_name, "F4_global_region_onehot")
        self.assertEqual(p5.model_name, "F4_global_region_onehot+personal")


if __name__ == "__main__":
    unittest.main()
