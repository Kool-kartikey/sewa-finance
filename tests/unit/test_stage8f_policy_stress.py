"""Stage 8F tests: final-output anti-overspend bounds and policy stress invariants."""

from __future__ import annotations

import sys
import unittest
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

TESTS_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = TESTS_DIR.parent / "src"
sys.path.insert(0, str(SRC_DIR))

from sewa_finance.domain.models import BudgetPeriod, PlanStatus, Transaction, TransactionStatus, TransactionType, UserProfile
from sewa_finance.ledger.engine import Ledger
from sewa_finance.optimizer.rolling import OptimizerPolicy, optimize_rolling_horizon

IST = ZoneInfo("Asia/Kolkata")


class TestStage8fPolicyStress(unittest.TestCase):
    def test_final_optimization_outputs_enforce_anti_overspend_limit_under_irresponsible_forecast(self) -> None:
        user = UserProfile("p8f", "IN", "en-IN", "INR", "Asia/Kolkata")
        period = BudgetPeriod(
            uid="p8f",
            period_start=date(2026, 11, 1),
            period_end=date(2026, 11, 30),
            initial_declared_income_minor=3000000,
            currency="INR",
            opening_allocated_minor=3000000,
            future_variable_essentials_minor=500000,
        )
        as_of = datetime(2026, 11, 10, 20, 0, tzinfo=IST)
        summary = Ledger(user, period).summarize(as_of)

        # Free flexible budget = 30,000 - 6,000 - 5,000 = 19,000 INR = 1,900,000 paise
        # Remaining days = 20 -> equal_cap = 95,000 paise (950 INR/day)
        # 1.75 * equal_cap = 166,250 paise (1,662.50 INR/day)
        max_allowed = int(round(1.75 * 95000))
        irresponsible_forecast = [1500000 if i == 0 else 10000 for i in range(20)]

        for pol in (
            OptimizerPolicy.P1_NEEDS_WEIGHT,
            OptimizerPolicy.P2_ROLLING_OPT,
            OptimizerPolicy.P3_UNCERTAINTY_OPT,
        ):
            res = optimize_rolling_horizon(
                user,
                period,
                summary,
                policy=pol,
                target_profile_minor=irresponsible_forecast,
                uncertainty_buffer_minor=100000 if pol == OptimizerPolicy.P3_UNCERTAINTY_OPT else 0,
            )
            self.assertEqual(res.recommendation.status, PlanStatus.FEASIBLE)
            self.assertLessEqual(sum(res.daily_caps_minor), res.recommendation.free_flexible_budget_minor)
            self.assertTrue(all(0 <= c <= max_allowed for c in res.daily_caps_minor))

    def test_delayed_income_and_shock_infeasibility(self) -> None:
        user = UserProfile("p8f_shock", "IN", "en-IN", "INR", "Asia/Kolkata")
        period = BudgetPeriod(
            uid="p8f_shock",
            period_start=date(2026, 11, 1),
            period_end=date(2026, 11, 30),
            initial_declared_income_minor=1500000,
            currency="INR",
            opening_allocated_minor=500000,
            future_variable_essentials_minor=400000,
        )
        as_of = datetime(2026, 11, 10, 20, 0, tzinfo=IST)
        ledger = Ledger(user, period)
        ledger.add_transaction(
            Transaction(
                "pending_inc", "p8f_shock", as_of, as_of,
                TransactionType.INCOME, TransactionStatus.PENDING, 1000000, "INR"
            )
        )
        summary = ledger.summarize(as_of)
        res = optimize_rolling_horizon(user, period, summary, policy=OptimizerPolicy.P3_UNCERTAINTY_OPT)
        self.assertEqual(res.recommendation.status, PlanStatus.INFEASIBLE)
        self.assertEqual(res.next_day_cap_minor, 0)
        self.assertGreater(res.recommendation.shortfall_minor, 0)


if __name__ == "__main__":
    unittest.main()
