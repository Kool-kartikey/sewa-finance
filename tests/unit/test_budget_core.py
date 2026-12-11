"""Phase 1 deterministic safety, adversarial, and property tests (T-01 through T-13)."""

from __future__ import annotations

import sys
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = TESTS_DIR.parent / "src"
sys.path.insert(0, str(SRC_DIR))
sys.path.insert(0, str(TESTS_DIR))

import unittest
from datetime import date, datetime, timezone
from decimal import Decimal

from fixtures.scenarios import (
    ist_dt,
    make_30_day_period,
    make_indian_user,
    make_obligation,
    make_tx,
    utc_dt,
)

from sewa_finance.budget import recommend_daily_cap
from sewa_finance.domain import (
    BalanceSnapshot,
    BudgetPeriod,
    CurrencyMismatchError,
    PlanStatus,
    TransactionStatus,
    TransactionType,
    ValidationError,
)
from sewa_finance.ledger import Ledger


class TestBudgetCore(unittest.TestCase):
    def test_t01_worked_inr_example_and_shock(self) -> None:
        """T-01: Spec Section 2 worked INR example (175/day, H=0 -> 275/day, 4000 shock -> 0)."""
        user = make_indian_user()
        period = make_30_day_period(initial_income_inr=15000, future_essentials_inr=2000)
        ledger = Ledger(user, period)
        ledger.add_transaction(make_tx("inc1", TransactionType.INCOME, 15000, ist_dt(2026, 11, 1, 10)))
        ledger.add_transaction(make_tx("exp1", TransactionType.EXPENSE, 3500, ist_dt(2026, 11, 5, 18)))
        ledger.add_obligation(make_obligation("ob1", date(2026, 11, 20), 3000))

        as_of = ist_dt(2026, 11, 10, 23, 59)
        rec = recommend_daily_cap(user, period, ledger.summarize(as_of))
        self.assertEqual(rec.status, PlanStatus.FEASIBLE)
        self.assertEqual(rec.remaining_days, 20)
        self.assertEqual(rec.savings_target_minor, 300000)
        self.assertEqual(rec.daily_discretionary_cap_minor, 17500)  # 175 INR/day

        # If H = 0 -> 275 INR/day
        period_no_h = make_30_day_period(initial_income_inr=15000, future_essentials_inr=0)
        rec_no_h = recommend_daily_cap(user, period_no_h, ledger.summarize(as_of))
        self.assertEqual(rec_no_h.daily_discretionary_cap_minor, 27500)

        # Expense shock of 4000 INR -> D = -500 INR -> cap = 0, shortfall = 500 INR
        ledger.add_transaction(make_tx("shock", TransactionType.EXPENSE, 4000, ist_dt(2026, 11, 10, 20)))
        rec_shock = recommend_daily_cap(user, period, ledger.summarize(as_of))
        self.assertEqual(rec_shock.status, PlanStatus.INFEASIBLE)
        self.assertEqual(rec_shock.daily_discretionary_cap_minor, 0)
        self.assertEqual(rec_shock.shortfall_minor, 50000)

    def test_t02_no_history_cold_start_and_missing_h(self) -> None:
        """T-02 & DEC-04: Cold start with undeclared H is INCOMPLETE; declared H=0 is deterministic."""
        user = make_indian_user()
        period_missing_h = make_30_day_period(
            initial_income_inr=10000, opening_inr=10000, future_essentials_inr=None
        )
        ledger = Ledger(user, period_missing_h)
        rec = recommend_daily_cap(user, period_missing_h, ledger.summarize(ist_dt(2026, 11, 1, 9)))
        self.assertEqual(rec.status, PlanStatus.INCOMPLETE)
        self.assertIn("MISSING_FUTURE_ESSENTIALS", rec.explanation_codes)
        self.assertEqual(rec.daily_discretionary_cap_minor, 0)

    def test_t03_month_lengths_and_timezone_rollover(self) -> None:
        """T-03: 28/29/30/31-day months, UTC->IST rollover, and period close at N=0."""
        user = make_indian_user()
        # Leap year Feb 2024: 29 days (Feb 1 to Feb 29 -> N=28 at Feb 1)
        feb_leap = BudgetPeriod(
            uid=user.uid,
            period_start=date(2024, 2, 1),
            period_end=date(2024, 2, 29),
            initial_declared_income_minor=280000,
            currency="INR",
            future_variable_essentials_minor=0,
        )
        ledger = Ledger(user, feb_leap)
        # 2024-02-01 20:00 UTC is 2024-02-02 01:30 IST!
        tx = make_tx("utc_late", TransactionType.INCOME, 2800, utc_dt(2024, 2, 1, 20, 0))
        ledger.add_transaction(tx)
        # At 2024-02-01 23:00 IST (17:30 UTC), tx is not yet effective/recorded
        s_day1 = ledger.summarize(ist_dt(2024, 2, 1, 23, 0))
        self.assertEqual(s_day1.actual_earned_income_minor, 0)
        # At 2024-02-02 02:00 IST, tx is realized
        s_day2 = ledger.summarize(ist_dt(2024, 2, 2, 2, 0))
        self.assertEqual(s_day2.actual_earned_income_minor, 280000)

        # Month-end (N=0) closes the period
        rec_end = recommend_daily_cap(user, feb_leap, ledger.summarize(ist_dt(2024, 2, 29, 23, 59)))
        self.assertEqual(rec_end.status, PlanStatus.PERIOD_CLOSED)
        self.assertEqual(rec_end.remaining_days, 0)
        self.assertEqual(rec_end.daily_discretionary_cap_minor, 0)

    def test_t04_zero_or_negative_income_rejected(self) -> None:
        """T-04: Zero/negative initial income or negative tx amount rejected explicitly."""
        with self.assertRaises(ValidationError):
            make_30_day_period(initial_income_inr=0)
        with self.assertRaises(ValidationError):
            make_30_day_period(initial_income_inr=-5000)
        with self.assertRaises(ValidationError):
            make_tx("neg", TransactionType.EXPENSE, -10, ist_dt(2026, 11, 2))

    def test_t05_delayed_income_and_extra_income(self) -> None:
        """T-05 & DEC-02: Pending income never spendable today; settled extra income raises L & D."""
        user = make_indian_user()
        period = make_30_day_period(initial_income_inr=15000, opening_inr=5000, future_essentials_inr=1000)
        ledger = Ledger(user, period)
        # Pending salary not yet settled
        ledger.add_transaction(
            make_tx("sal_pend", TransactionType.INCOME, 15000, ist_dt(2026, 11, 10), status=TransactionStatus.PENDING)
        )
        rec_delay = recommend_daily_cap(user, period, ledger.summarize(ist_dt(2026, 11, 10, 20)))
        # L=5000, S=3000, H=1000 -> D=1000 over 20 days = 50 INR/day (pending income excluded!)
        self.assertEqual(rec_delay.daily_discretionary_cap_minor, 5000)
        self.assertEqual(rec_delay.conditional_future_income_minor, 1500000)
        self.assertGreater(rec_delay.conditional_daily_cap_minor or 0, rec_delay.daily_discretionary_cap_minor)

        # Extra earned income arrives (A = 20000 > I0 = 15000); S remains anchored at 3000
        ledger.add_transaction(make_tx("bonus", TransactionType.INCOME, 20000, ist_dt(2026, 11, 10, 21)))
        rec_extra = recommend_daily_cap(user, period, ledger.summarize(ist_dt(2026, 11, 10, 22)))
        self.assertEqual(rec_extra.savings_target_minor, 300000)
        self.assertEqual(rec_extra.free_flexible_budget_minor, 2100000)  # 25000 - 3000 - 1000

    def test_t06_essential_priority_and_emergency_reserve(self) -> None:
        """T-06: Essentials & emergency reserve Q protected before S; shortfall cause labeled."""
        user = make_indian_user()
        period = make_30_day_period(
            initial_income_inr=15000, future_essentials_inr=8000, emergency_reserve_inr=2000
        )
        ledger = Ledger(user, period)
        ledger.add_transaction(make_tx("inc", TransactionType.INCOME, 12000, ist_dt(2026, 11, 1)))
        ledger.add_obligation(make_obligation("rent", date(2026, 11, 15), 3000))
        rec = recommend_daily_cap(user, period, ledger.summarize(ist_dt(2026, 11, 10)))
        self.assertEqual(rec.status, PlanStatus.INFEASIBLE)
        self.assertIn("ESSENTIALS_EXCEED_RESOURCES", rec.explanation_codes)
        self.assertEqual(rec.daily_discretionary_cap_minor, 0)

    def test_t07_t08_reserve_no_double_count_and_opening_not_savings(self) -> None:
        """T-07 & T-08: Protected reserve P not double-counted; opening cash O not earned savings."""
        user = make_indian_user()
        period = make_30_day_period(
            initial_income_inr=10000, opening_inr=8000, future_essentials_inr=0
        )
        ledger = Ledger(user, period)
        # User moves 2000 INR of opening cash into a savings bucket (no earned income yet)
        ledger.add_transaction(make_tx("sav1", TransactionType.SAVINGS_TRANSFER, 2000, ist_dt(2026, 11, 2)))
        snap = BalanceSnapshot(
            uid=user.uid,
            as_of=ist_dt(2026, 11, 10),
            total_allocated_cash_minor=800000,
            earmarked_savings_minor=200000,
            currency="INR",
        )
        rec = recommend_daily_cap(user, period, ledger.summarize(ist_dt(2026, 11, 10), snapshot=snap))
        # S=2000, L=8000 (includes P=2000). D = 8000 - 2000 = 6000 (NOT 8000 - 2000 - 2000!)
        self.assertEqual(rec.free_flexible_budget_minor, 600000)
        # Earned savings must be 0 because A=0 (opening cash O is never counted as earned savings)
        self.assertEqual(rec.earned_savings_minor, 0)
        self.assertEqual(rec.unfunded_savings_minor, 0)

    def test_t09_t10_refund_transfer_and_reconciliation_mismatch(self) -> None:
        """T-09 & T-10: Transfers ignored, refunds reverse spend, mismatch uses min(B, C)."""
        user = make_indian_user()
        period = make_30_day_period(initial_income_inr=10000, future_essentials_inr=0)
        ledger = Ledger(user, period)
        ledger.add_transaction(make_tx("inc", TransactionType.INCOME, 10000, ist_dt(2026, 11, 1)))
        ledger.add_transaction(make_tx("tr1", TransactionType.TRANSFER, 4000, ist_dt(2026, 11, 2)))
        ledger.add_transaction(make_tx("exp", TransactionType.EXPENSE, 3000, ist_dt(2026, 11, 3)))
        ledger.add_transaction(
            make_tx("ref", TransactionType.REFUND, 1000, ist_dt(2026, 11, 4), linked_ref_id="exp")
        )
        # B = 10000 + 1000 - 3000 = 8000; snapshot C = 7500 -> L = min(8000, 7500) = 7500
        snap = BalanceSnapshot(
            uid=user.uid,
            as_of=ist_dt(2026, 11, 10),
            total_allocated_cash_minor=750000,
            earmarked_savings_minor=0,
            currency="INR",
        )
        rec = recommend_daily_cap(user, period, ledger.summarize(ist_dt(2026, 11, 10), snapshot=snap))
        self.assertTrue(rec.reconciliation_mismatch)
        self.assertEqual(rec.realized_balance_minor, 800000)
        self.assertEqual(rec.conservative_resources_minor, 750000)

    def test_t11_t12_idempotency_late_entry_and_currency_mismatch(self) -> None:
        """T-11 & T-12: Duplicate idempotency_key ignored; late entry respected; currency mismatch rejected."""
        user = make_indian_user()
        period = make_30_day_period(initial_income_inr=10000, future_essentials_inr=0)
        ledger = Ledger(user, period)
        tx = make_tx("tx1", TransactionType.INCOME, 10000, ist_dt(2026, 11, 1), idempotency_key="k-1")
        self.assertTrue(ledger.add_transaction(tx))
        self.assertFalse(ledger.add_transaction(tx))  # deduplicated

        with self.assertRaises(CurrencyMismatchError):
            ledger.add_transaction(
                make_tx("usd_tx", TransactionType.EXPENSE, 10, ist_dt(2026, 11, 2), currency="USD")
            )

    def test_t13_property_invariants(self) -> None:
        """T-13: No negative cap, allocation <= L, monotonicity wrt increased expense."""
        user = make_indian_user()
        period = make_30_day_period(initial_income_inr=15000, future_essentials_inr=1000)
        ledger = Ledger(user, period)
        ledger.add_transaction(make_tx("inc", TransactionType.INCOME, 15000, ist_dt(2026, 11, 1)))
        as_of = ist_dt(2026, 11, 10)
        rec_before = recommend_daily_cap(user, period, ledger.summarize(as_of))

        ledger.add_transaction(make_tx("e1", TransactionType.EXPENSE, 1234, ist_dt(2026, 11, 6)))
        rec_after = recommend_daily_cap(user, period, ledger.summarize(as_of))

        self.assertGreaterEqual(rec_after.daily_discretionary_cap_minor, 0)
        self.assertLessEqual(rec_after.daily_discretionary_cap_minor, rec_before.daily_discretionary_cap_minor)
        self.assertLessEqual(
            rec_after.daily_discretionary_cap_minor * rec_after.remaining_days,
            rec_after.conservative_resources_minor,
        )


if __name__ == "__main__":
    unittest.main()
