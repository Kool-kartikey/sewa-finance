"""Stage 8E tests for MASE, MedianAE, interval width, and deterministic bootstrap CIs."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = TESTS_DIR.parent / "src"
sys.path.insert(0, str(SRC_DIR))

from sewa_finance.forecast.baselines import ForecastPoint
from sewa_finance.forecast.metrics import bootstrap_mean_ci, evaluate_forecasts


class TestStage8eMetrics(unittest.TestCase):
    def test_mase_median_ae_width_and_bootstrap_ci(self) -> None:
        actuals = [100, 200, 300, None, 400]
        preds = [
            ForecastPoint(110, 80, 110, 140, "M"),
            ForecastPoint(180, 150, 180, 210, "M"),
            ForecastPoint(300, 250, 300, 350, "M"),
            ForecastPoint(999, 900, 999, 1100, "M"),
            ForecastPoint(420, 350, 420, 450, "M"),
        ]
        m = evaluate_forecasts(actuals, preds, naive_mae_scale=25.0)
        self.assertEqual(m.n_evaluated, 4)
        # Errors: 10, 20, 0, 20 -> MAE=12.5, MedianAE=15.0, MASE=0.5
        self.assertAlmostEqual(m.mae_minor, 12.5)
        self.assertAlmostEqual(m.median_ae_minor, 15.0)
        self.assertIsNotNone(m.mase)
        self.assertAlmostEqual(m.mase or 0.0, 0.5)
        self.assertAlmostEqual(m.interval_coverage_80, 1.0)
        self.assertAlmostEqual(m.interval_width_80_minor, (60 + 60 + 100 + 100) / 4)

        mean_v, lo, hi = bootstrap_mean_ci([10.0, 20.0, 0.0, 20.0], n_boot=200, seed=42)
        self.assertAlmostEqual(mean_v, 12.5)
        self.assertLessEqual(lo, mean_v)
        self.assertGreaterEqual(hi, mean_v)


if __name__ == "__main__":
    unittest.main()
