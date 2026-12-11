"""Unit tests for rolling-horizon optimizer (P0-P3) and deterministic fallback."""

from __future__ import annotations

import sys
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = TESTS_DIR.parent / "src"
sys.path.insert(0, str(SRC_DIR))
sys.path.insert(0, str(TESTS_DIR))

import unittest
from datetime import date

from fixtures.scenarios import ist_dt, make_30_day_period, make_indian_user, make_obligation, make_tx

from sewa_finance.domain import PlanStatus, TransactionType
from sewa_finance.ledger import Ledger
from sewa_finance.optimizer import OptimizerPolicy, optimize_rolling_horizon


class TestRollingHorizonOptimizer(unittest.TestCase):
    def test_p2_and_p3_respect_budget_and_nonnegativity(self) -> None:
        user = make_indian_user()
        period = make_30_day_period(initial_income_inr=15000, future_essentials_inr=2000)
        ledger = Ledger(user, period)
        ledger.add_transaction(make_tx("inc", TransactionType.INCOME, 15000, ist_dt(2026, 11, 1)))
        ledger.add_transaction(make_tx("exp", TransactionType.EXPENSE, 3500, ist_dt(2026, 11, 5)))
        ledger.add_obligation(make_obligation("ob", date(2026, 11, 20), 3000))
        summary = ledger.summarize(ist_dt(2026, 11, 10, 23, 59))

        # Target profile tries to spend 500 INR/day (way above 175 INR/day budget) -> must be clamped!
        targets = [50000] * 20
        p2 = optimize_rolling_horizon(
            user, period, summary, policy=OptimizerPolicy.P2_ROLLING_OPT, target_profile_minor=targets
        )
        self.assertEqual(p2.recommendation.status, PlanStatus.FEASIBLE)
        self.assertFalse(p2.used_fallback)
        self.assertEqual(len(p2.daily_caps_minor), 20)
        self.assertTrue(all(c >= 0 for c in p2.daily_caps_minor))
        self.assertLessEqual(sum(p2.daily_caps_minor), p2.recommendation.free_flexible_budget_minor)

        p3 = optimize_rolling_horizon(
            user,
            period,
            summary,
            policy=OptimizerPolicy.P3_UNCERTAINTY_OPT,
            uncertainty_buffer_minor=50000,
        )
        self.assertLessEqual(
            sum(p3.daily_caps_minor),
            p3.recommendation.free_flexible_budget_minor - 50000,
        )

    def test_solver_outage_falls_back_to_deterministic_p0(self) -> None:
        user = make_indian_user()
        period = make_30_day_period(initial_income_inr=15000, future_essentials_inr=2000)
        ledger = Ledger(user, period)
        ledger.add_transaction(make_tx("inc", TransactionType.INCOME, 15000, ist_dt(2026, 11, 1)))
        summary = ledger.summarize(ist_dt(2026, 11, 10))

        res = optimize_rolling_horizon(
            user, period, summary, policy=OptimizerPolicy.P2_ROLLING_OPT, force_solver_failure=True
        )
        self.assertTrue(res.used_fallback)
        self.assertEqual(res.optimizer_status, "OPTIMIZER_FALLBACK_DETERMINISTIC")
        self.assertEqual(res.next_day_cap_minor, res.recommendation.daily_discretionary_cap_minor)

    def test_infeasible_plan_returns_zero_cap(self) -> None:
        user = make_indian_user()
        period = make_30_day_period(initial_income_inr=15000, future_essentials_inr=2000)
        ledger = Ledger(user, period)
        ledger.add_transaction(make_tx("inc", TransactionType.INCOME, 4000, ist_dt(2026, 11, 1)))
        summary = ledger.summarize(ist_dt(2026, 11, 10))

        res = optimize_rolling_horizon(user, period, summary, policy=OptimizerPolicy.P2_ROLLING_OPT)
        self.assertEqual(res.recommendation.status, PlanStatus.INFEASIBLE)
        self.assertEqual(res.next_day_cap_minor, 0)
        self.assertEqual(res.daily_caps_minor, ())


if __name__ == "__main__":
    unittest.main()
