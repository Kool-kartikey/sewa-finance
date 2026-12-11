"""Unit tests for leakage-free daily series, F0/F1 baselines, and evaluation metrics."""

from __future__ import annotations

import sys
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = TESTS_DIR.parent / "src"
sys.path.insert(0, str(SRC_DIR))
sys.path.insert(0, str(TESTS_DIR))

import unittest
from datetime import date, timedelta

from fixtures.scenarios import ist_dt, make_tx

from sewa_finance.domain import TransactionType
from sewa_finance.forecast import (
    EwmaBaselineForecaster,
    NaiveLastObservedForecaster,
    SeasonalNaiveWeekdayForecaster,
    build_daily_series,
    evaluate_forecasts,
    rolling_origin_cutoffs,
)


class TestForecastBaselines(unittest.TestCase):
    def test_leakage_free_cutoff_and_missing_vs_zero(self) -> None:
        start = date(2026, 11, 1)
        end = date(2026, 11, 5)
        # Nov 3 is unobserved (missing); Nov 2 is observed with 0 spend
        observed = {date(2026, 11, 1), date(2026, 11, 2), date(2026, 11, 4), date(2026, 11, 5)}
        txs = [
            make_tx("t1", TransactionType.EXPENSE, 100, ist_dt(2026, 11, 1, 14)),
            # Late-recorded tx for Nov 1 recorded on Nov 4 -> must NOT leak into Nov 1!
            make_tx(
                "t_late",
                TransactionType.EXPENSE,
                500,
                ist_dt(2026, 11, 1, 18),
                recorded_at=ist_dt(2026, 11, 4, 10),
            ),
        ]
        series = build_daily_series(txs, start, end, "Asia/Kolkata", observed)
        self.assertEqual(series[0].flexible_spend_minor, 10000)  # Nov 1: 100 INR only
        self.assertTrue(series[1].observed)
        self.assertEqual(series[1].flexible_spend_minor, 0)  # Nov 2: known zero
        self.assertFalse(series[2].observed)
        self.assertIsNone(series[2].flexible_spend_minor)  # Nov 3: missing, NOT zero

    def test_rolling_origin_f0_f1_nonnegative_and_quantile_order(self) -> None:
        start = date(2026, 11, 1)
        end = date(2026, 11, 20)
        observed = {start + timedelta(days=i) for i in range(20)}
        txs = [
            make_tx(
                f"d{i}",
                TransactionType.EXPENSE,
                100 + (i % 7) * 20,
                ist_dt(2026, 11, 1 + i, 12),
            )
            for i in range(20)
        ]
        series = build_daily_series(txs, start, end, "Asia/Kolkata", observed)
        cutoffs = rolling_origin_cutoffs(len(series), min_train_days=7, step=1)
        self.assertEqual(len(cutoffs), 13)

        models = [
            NaiveLastObservedForecaster(),
            SeasonalNaiveWeekdayForecaster(),
            EwmaBaselineForecaster(alpha=0.30),
        ]
        for model in models:
            actuals: list[int | None] = []
            preds = []
            for train_end, target_idx in cutoffs:
                p = model.predict_next(series[: train_end + 1])
                self.assertGreaterEqual(p.point_minor, 0)
                self.assertLessEqual(p.q10_minor, p.q50_minor)
                self.assertLessEqual(p.q50_minor, p.q90_minor)
                preds.append(p)
                actuals.append(series[target_idx].flexible_spend_minor)
            metrics = evaluate_forecasts(actuals, preds)
            self.assertEqual(metrics.n_evaluated, 13)
            self.assertGreaterEqual(metrics.mae_minor, 0.0)


if __name__ == "__main__":
    unittest.main()
