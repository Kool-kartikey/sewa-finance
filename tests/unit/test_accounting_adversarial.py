"""Phase 7 Priority 3 adversarial accounting integrity tests."""

from __future__ import annotations

import sys
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = TESTS_DIR.parent / "src"
sys.path.insert(0, str(SRC_DIR))
sys.path.insert(0, str(TESTS_DIR))

import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from decimal import Decimal

from fixtures.scenarios import ist_dt, make_30_day_period, make_indian_user, make_obligation, make_tx, utc_dt

from sewa_finance.api import SewaApiService
from sewa_finance.api.fastapi_app import DevTokenVerifier
from sewa_finance.budget import recommend_daily_cap
from sewa_finance.domain import (
    BalanceSnapshot,
    BudgetPeriod,
    ObligationStatus,
    PlanStatus,
    TransactionStatus,
    TransactionType,
    ValidationError,
)
from sewa_finance.ledger import Ledger


class TestAccountingAdversarial(unittest.TestCase):
    def test_duplicate_and_excessive_refunds_capped_at_original_expense(self) -> None:
        user = make_indian_user()
        period = make_30_day_period(initial_income_inr=10000, future_essentials_inr=0)
        ledger = Ledger(user, period)
        ledger.add_transaction(make_tx("inc", TransactionType.INCOME, 10000, ist_dt(2026, 11, 1)))
        ledger.add_transaction(make_tx("exp1", TransactionType.EXPENSE, 1000, ist_dt(2026, 11, 2)))
        # Two partial refunds totaling 1200 INR against a 1000 INR expense -> capped at 1000 INR
        ledger.add_transaction(make_tx("ref1", TransactionType.REFUND, 600, ist_dt(2026, 11, 3), linked_ref_id="exp1"))
        ledger.add_transaction(make_tx("ref2", TransactionType.REFUND, 600, ist_dt(2026, 11, 4), linked_ref_id="exp1"))
        s = ledger.summarize(ist_dt(2026, 11, 5, 20))
        self.assertEqual(s.eligible_refunds_minor, 100000)
        self.assertEqual(s.realized_balance_minor, 1000000)

    def test_unlinked_refunds_never_create_phantom_income(self) -> None:
        user = make_indian_user()
        period = make_30_day_period(initial_income_inr=10000, future_essentials_inr=0)
        ledger = Ledger(user, period)
        ledger.add_transaction(make_tx("inc", TransactionType.INCOME, 10000, ist_dt(2026, 11, 1)))
        ledger.add_transaction(make_tx("ref_unlinked", TransactionType.REFUND, 5000, ist_dt(2026, 11, 2)))
        ledger.add_transaction(
            make_tx("ref_missing", TransactionType.REFUND, 3000, ist_dt(2026, 11, 2), linked_ref_id="does_not_exist")
        )
        s = ledger.summarize(ist_dt(2026, 11, 5, 20))
        self.assertEqual(s.eligible_refunds_minor, 0)
        self.assertEqual(s.realized_balance_minor, 1000000)

    def test_duplicate_concurrent_submissions_counted_once(self) -> None:
        svc = SewaApiService(DevTokenVerifier())
        hdr = {"Authorization": "Bearer dev:adv_conc"}
        svc.handle(
            "PUT",
            "/v1/budget/current",
            hdr,
            {
                "period_start": "2026-11-01",
                "period_end": "2026-11-30",
                "initial_declared_income_minor": 1000000,
                "opening_allocated_minor": 1000000,
                "future_variable_essentials_minor": 0,
            },
        )

        def post_exp(i: int):
            return svc.handle(
                "POST",
                "/v1/transactions",
                hdr,
                {
                    "transaction_id": f"conc-{i}",
                    "effective_at": ist_dt(2026, 11, 2, 12).isoformat(),
                    "tx_type": "expense",
                    "amount_minor": 200000,
                    "idempotency_key": "idem-conc-expense",
                },
            )

        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(post_exp, range(6)))

        rec = svc.handle("GET", "/v1/recommendations/tomorrow", hdr, as_of=ist_dt(2026, 11, 10, 20)).body
        # Free budget: 1,000,000 - 200,000 (expense once) - 200,000 (20% savings) = 600,000 over 20 days = 30,000
        self.assertEqual(rec["deterministic_cap_minor"], 30000)

    def test_opening_balance_and_earned_savings_separation_and_protected_transfer(self) -> None:
        user = make_indian_user()
        period = make_30_day_period(initial_income_inr=15000, opening_inr=10000, future_essentials_inr=2000)
        ledger = Ledger(user, period)
        # Savings transfer earmarks 3,000 INR without changing realized_balance (10,000 INR)
        ledger.add_transaction(make_tx("sav", TransactionType.SAVINGS_TRANSFER, 3000, ist_dt(2026, 11, 2)))
        s = ledger.summarize(ist_dt(2026, 11, 10, 20))
        rec = recommend_daily_cap(user, period, s)
        self.assertEqual(s.realized_balance_minor, 1000000)
        self.assertEqual(s.earmarked_savings_minor, 300000)
        self.assertEqual(rec.unfunded_savings_minor, 0)
        self.assertEqual(rec.earned_savings_minor, 0)  # Opening cash O is never counted as earned savings

    def test_obligation_settlement_and_month_rollover_isolation(self) -> None:
        svc = SewaApiService(DevTokenVerifier())
        hdr = {"Authorization": "Bearer dev:adv_ob"}
        svc.handle(
            "PUT",
            "/v1/budget/current",
            hdr,
            {
                "period_start": "2026-10-01",
                "period_end": "2026-10-31",
                "initial_declared_income_minor": 2000000,
                "opening_allocated_minor": 2000000,
                "future_variable_essentials_minor": 0,
            },
        )
        svc.handle(
            "POST",
            "/v1/obligations",
            hdr,
            {"obligation_id": "ob-oct-rent", "due_date": "2026-10-25", "amount_minor": 500000},
        )
        # Pay obligation via transaction + PATCH status=paid (no double-counting!)
        svc.handle(
            "POST",
            "/v1/transactions",
            hdr,
            {
                "transaction_id": "tx-oct-rent",
                "effective_at": ist_dt(2026, 10, 25, 11).isoformat(),
                "tx_type": "expense",
                "amount_minor": 500000,
            },
        )
        patch = svc.handle(
            "PATCH",
            "/v1/obligations/ob-oct-rent",
            hdr,
            {"status": "paid", "linked_transaction_id": "tx-oct-rent"},
        )
        self.assertEqual(patch.status_code, 200)
        rec_oct = svc.handle("GET", "/v1/recommendations/tomorrow", hdr, as_of=ist_dt(2026, 10, 26, 20)).body
        # Free: 2,000,000 - 500,000 (paid) - 400,000 (20% S) = 1,100,000 over 5 days = 220,000
        self.assertEqual(rec_oct["deterministic_cap_minor"], 220000)

        # Roll over to November: October expenses & obligations do not leak into November budget
        svc.handle(
            "PUT",
            "/v1/budget/current",
            hdr,
            {
                "period_start": "2026-11-01",
                "period_end": "2026-11-30",
                "initial_declared_income_minor": 2000000,
                "opening_allocated_minor": 2000000,
                "future_variable_essentials_minor": 0,
                "state_version": 2,
            },
        )
        rec_nov = svc.handle("GET", "/v1/recommendations/tomorrow", hdr, as_of=ist_dt(2026, 11, 10, 20)).body
        # Free: (2,000,000 - 400,000) / 20 = 80,000
        self.assertEqual(rec_nov["deterministic_cap_minor"], 80000)

    def test_savings_target_policy_override_enforcement(self) -> None:
        with self.assertRaises(ValidationError):
            BudgetPeriod(
                uid="u1",
                period_start=date(2026, 11, 1),
                period_end=date(2026, 11, 30),
                initial_declared_income_minor=1000000,
                currency="INR",
                savings_rate=Decimal("0.10"),
                savings_rate_override_confirmed=False,
            )
        ok = BudgetPeriod(
            uid="u1",
            period_start=date(2026, 11, 1),
            period_end=date(2026, 11, 30),
            initial_declared_income_minor=1000000,
            currency="INR",
            savings_rate=Decimal("0.10"),
            savings_rate_override_confirmed=True,
        )
        self.assertEqual(ok.savings_rate, Decimal("0.10"))

    def test_future_dated_and_backdated_transactions_and_timezone_boundary(self) -> None:
        user = make_indian_user()
        period = make_30_day_period(initial_income_inr=10000, opening_inr=10000, future_essentials_inr=0)
        ledger = Ledger(user, period)
        # Future-effective transaction (Nov 15) must not affect as_of Nov 10
        ledger.add_transaction(make_tx("fut", TransactionType.EXPENSE, 4000, ist_dt(2026, 11, 15, 10)))
        # Backdated transaction (Nov 3) recorded at Nov 9 -> affects as_of Nov 10
        ledger.add_transaction(
            make_tx("back", TransactionType.EXPENSE, 1000, ist_dt(2026, 11, 3, 10), recorded_at=ist_dt(2026, 11, 9, 10))
        )
        # Boundary UTC 18:29 = IST 23:59 on Nov 10 (included); UTC 18:30 = IST 00:00 on Nov 11 (excluded)
        ledger.add_transaction(make_tx("tz_in", TransactionType.EXPENSE, 500, utc_dt(2026, 11, 10, 18, 29)))
        ledger.add_transaction(make_tx("tz_out", TransactionType.EXPENSE, 900, utc_dt(2026, 11, 10, 18, 30)))

        s = ledger.summarize(ist_dt(2026, 11, 10, 23, 59))
        self.assertEqual(s.paid_expenses_minor, 150000)  # 1000 + 500 INR

    def test_cash_reconciliation_and_essentials_exceeding_income(self) -> None:
        svc = SewaApiService(DevTokenVerifier())
        hdr = {"Authorization": "Bearer dev:adv_rec"}
        svc.handle(
            "PUT",
            "/v1/budget/current",
            hdr,
            {
                "period_start": "2026-11-01",
                "period_end": "2026-11-30",
                "initial_declared_income_minor": 1000000,
                "opening_allocated_minor": 1000000,
                "future_variable_essentials_minor": 200000,
            },
        )
        # Reconcile actual cash lower than ledger balance (500,000 vs 1,000,000)
        rec_res = svc.handle(
            "POST",
            "/v1/reconcile",
            hdr,
            {
                "as_of": ist_dt(2026, 11, 10, 18).isoformat(),
                "total_allocated_cash_minor": 500000,
                "earmarked_savings_minor": 0,
            },
        )
        self.assertEqual(rec_res.status_code, 200)
        self.assertTrue(rec_res.body["reconciliation_mismatch"])

        rec = svc.handle("GET", "/v1/recommendations/tomorrow", hdr, as_of=ist_dt(2026, 11, 10, 20)).body
        # Conservative L = min(1,000,000, 500,000) = 500,000; D = 500,000 - 200,000 (S) - 200,000 (H) = 100,000 / 20 = 5,000
        self.assertIn("RECONCILIATION_MISMATCH", rec["explanation_codes"])
        self.assertEqual(rec["deterministic_cap_minor"], 5000)

        # Essentials exceeding resources -> ESSENTIALS_EXCEED_RESOURCES, cap=0, never forego essentials
        user = make_indian_user()
        period_ess = make_30_day_period(initial_income_inr=10000, opening_inr=5000, future_essentials_inr=8000)
        ledger_ess = Ledger(user, period_ess)
        rec_ess = recommend_daily_cap(user, period_ess, ledger_ess.summarize(ist_dt(2026, 11, 10, 20)))
        self.assertEqual(rec_ess.status, PlanStatus.INFEASIBLE)
        self.assertEqual(rec_ess.daily_discretionary_cap_minor, 0)
        self.assertIn("ESSENTIALS_EXCEED_RESOURCES", rec_ess.explanation_codes)

    def test_invalid_monetary_values_rejected_strictly(self) -> None:
        svc = SewaApiService(DevTokenVerifier())
        hdr = {"Authorization": "Bearer dev:adv_val"}
        svc.handle(
            "PUT",
            "/v1/budget/current",
            hdr,
            {
                "period_start": "2026-11-01",
                "period_end": "2026-11-30",
                "initial_declared_income_minor": 1000000,
                "future_variable_essentials_minor": 0,
            },
        )
        for bad_amt in (True, False, 12.5, -100, "100"):
            res = svc.handle(
                "POST",
                "/v1/transactions",
                hdr,
                {
                    "transaction_id": f"bad-{type(bad_amt).__name__}-{bad_amt}",
                    "effective_at": ist_dt(2026, 11, 2, 10).isoformat(),
                    "tx_type": "expense",
                    "amount_minor": bad_amt,
                },
            )
            self.assertEqual(res.status_code, 400)


if __name__ == "__main__":
    unittest.main()
