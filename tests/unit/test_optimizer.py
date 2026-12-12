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
from sewa_finance.optimizer import (
    OptimizerPolicy,
    build_safe_target_profile,
    compute_bounded_uncertainty_buffer,
    optimize_rolling_horizon,
)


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

    def test_safe_target_profile_anti_overspend_and_zero_fallback(self) -> None:
        # All-zero predicted profile must fall back to equal_cap instead of collapsing cap to 0
        self.assertEqual(build_safe_target_profile([0] * 10, 100000, 10), (10000,) * 10)
        # Missing or wrong-length profile falls back cleanly
        self.assertEqual(build_safe_target_profile(None, 100000, 10), (10000,) * 10)
        self.assertEqual(build_safe_target_profile([5000] * 5, 100000, 10), (10000,) * 10)
        # Single extreme spike (1,000,000) cannot starve remaining days; total <= free_budget
        spiked = [1000000] + [5000] * 9
        safe_spiked = build_safe_target_profile(spiked, 100000, 10)
        self.assertLessEqual(sum(safe_spiked), 100000)
        self.assertLessEqual(safe_spiked[0], 17500)  # <= 1.75 * equal_cap
        # Excessive total history ([80000]*10) is scaled down and never rewarded
        excessive = build_safe_target_profile([80000] * 10, 100000, 10)
        self.assertLessEqual(sum(excessive), 100000)
        self.assertEqual(compute_bounded_uncertainty_buffer(80000, 100000, max_fraction=0.25), 25000)

    def test_identical_balances_different_histories_yield_different_caps(self) -> None:
        user = make_indian_user()
        period = make_30_day_period(initial_income_inr=15000, future_essentials_inr=2000)
        ledger = Ledger(user, period)
        ledger.add_transaction(make_tx("inc", TransactionType.INCOME, 15000, ist_dt(2026, 11, 1)))
        ledger.add_transaction(make_tx("exp", TransactionType.EXPENSE, 3500, ist_dt(2026, 11, 5)))
        ledger.add_obligation(make_obligation("ob", date(2026, 11, 20), 3000))
        summary = ledger.summarize(ist_dt(2026, 11, 10, 23, 59))

        # User A expects higher need tomorrow (day 0); User B expects lower need tomorrow (day 0)
        prof_a = [26000] + [14000] * 19
        prof_b = [9000] + [18000] * 19
        for pol in (
            OptimizerPolicy.P1_NEEDS_WEIGHT,
            OptimizerPolicy.P2_ROLLING_OPT,
            OptimizerPolicy.P3_UNCERTAINTY_OPT,
        ):
            res_a = optimize_rolling_horizon(user, period, summary, policy=pol, target_profile_minor=prof_a, uncertainty_buffer_minor=15000 if pol == OptimizerPolicy.P3_UNCERTAINTY_OPT else 0)
            res_b = optimize_rolling_horizon(user, period, summary, policy=pol, target_profile_minor=prof_b, uncertainty_buffer_minor=15000 if pol == OptimizerPolicy.P3_UNCERTAINTY_OPT else 0)
            self.assertGreater(res_a.next_day_cap_minor, res_b.next_day_cap_minor)
            self.assertLessEqual(sum(res_a.daily_caps_minor), res_a.recommendation.free_flexible_budget_minor)
            self.assertLessEqual(sum(res_b.daily_caps_minor), res_b.recommendation.free_flexible_budget_minor)


if __name__ == "__main__":
    unittest.main()
