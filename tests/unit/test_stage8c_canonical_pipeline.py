"""Stage 8C verification: canonical adapters, observation states, and causal CSV reconstruction."""

from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

TESTS_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = TESTS_DIR.parent / "src"
sys.path.insert(0, str(SRC_DIR))
sys.path.insert(0, str(TESTS_DIR))

from sewa_finance.api.fastapi_app import DevTokenVerifier
from sewa_finance.api.repository import InMemorySewaRepository
from sewa_finance.api.service import SewaApiService
from sewa_finance.data_audit.kenya_adapter import KenyaDiariesAdapter
from sewa_finance.data_audit.quality_report import format_quality_report_markdown
from sewa_finance.domain.models import Transaction, TransactionStatus, TransactionType
from sewa_finance.forecast.features import DailyObservationState, build_daily_series

IST = ZoneInfo("Asia/Kolkata")


class TestStage8cCanonicalPipeline(unittest.TestCase):
    def test_historical_csv_imports_included_while_late_live_entries_remain_causal(self) -> None:
        # Scenario: today is Dec 12. User imports a Nov 1..Nov 20 bank CSV on Dec 12
        # (effective_at = Nov 5, source_observed_at = Nov 5, recorded_at = Dec 12).
        # Also a late-reported live entry for Nov 6 was only observed/recorded on Nov 9.
        csv_tx = Transaction(
            transaction_id="csv-nov5",
            uid="u1",
            effective_at=datetime(2026, 11, 5, 12, 0, tzinfo=IST),
            recorded_at=datetime(2026, 12, 12, 10, 0, tzinfo=IST),
            source_observed_at=datetime(2026, 11, 5, 12, 0, tzinfo=IST),
            tx_type=TransactionType.EXPENSE,
            status=TransactionStatus.SETTLED,
            amount_minor=40000,
            currency="INR",
            category_id="shopping_leisure",
            essential_flag=False,
        )
        late_tx = Transaction(
            transaction_id="live-late-nov6",
            uid="u1",
            effective_at=datetime(2026, 11, 6, 12, 0, tzinfo=IST),
            recorded_at=datetime(2026, 11, 9, 10, 0, tzinfo=IST),
            source_observed_at=datetime(2026, 11, 9, 10, 0, tzinfo=IST),
            tx_type=TransactionType.EXPENSE,
            status=TransactionStatus.SETTLED,
            amount_minor=99900,
            currency="INR",
            category_id="shopping_leisure",
            essential_flag=False,
        )

        # Evaluate series as of Dec 12
        series = build_daily_series(
            [csv_tx, late_tx],
            start_date=date(2026, 11, 5),
            end_date=date(2026, 11, 10),
            tz_name="Asia/Kolkata",
            observed_dates={date(2026, 11, 5), date(2026, 11, 6), date(2026, 11, 7)},
            confirmed_zero_dates={date(2026, 11, 7)},
            as_of_cutoff=datetime(2026, 12, 12, 11, 0, tzinfo=IST),
        )
        by_day = {obs.day: obs for obs in series}

        # Historical CSV import MUST be included for Nov 5 even though recorded_at is Dec 12!
        self.assertEqual(by_day[date(2026, 11, 5)].flexible_spend_minor, 40000)
        # Never assume a day is COMPLETE merely because 1 tx was recorded
        self.assertEqual(by_day[date(2026, 11, 5)].observation_state, DailyObservationState.PARTIAL)

        # Late live entry for Nov 6 (source_observed_at = Nov 9) MUST NOT leak into Nov 6!
        self.assertEqual(by_day[date(2026, 11, 6)].flexible_spend_minor, 0)

        # Confirmed zero day vs missing day
        self.assertEqual(by_day[date(2026, 11, 7)].observation_state, DailyObservationState.CONFIRMED_ZERO)
        self.assertTrue(by_day[date(2026, 11, 7)].is_complete_for_training)
        self.assertEqual(by_day[date(2026, 11, 8)].observation_state, DailyObservationState.MISSING)
        self.assertFalse(by_day[date(2026, 11, 8)].observed)

    def test_api_csv_commit_historical_rows_appear_in_ledger_series(self) -> None:
        svc = SewaApiService(DevTokenVerifier(), repository=InMemorySewaRepository())
        hdr = {"Authorization": "Bearer dev:hist_csv"}
        svc.handle(
            "PUT",
            "/v1/budget/current",
            hdr,
            {
                "period_start": "2026-12-01",
                "period_end": "2026-12-31",
                "initial_declared_income_minor": 5000000,
                "future_variable_essentials_minor": 1000000,
            },
        )
        # Import a November historical CSV on Dec 12
        csv_lines = ["Date,Description,Debit,Credit"]
        for d in range(1, 16):
            csv_lines.append(f"2026-11-{d:02d},Cafe Spend,250.00,")
        prev = svc.handle("POST", "/v1/transactions/import/preview", hdr, {"csv_text": "\n".join(csv_lines)}).body
        commit = svc.handle(
            "POST",
            "/v1/transactions/import/commit",
            hdr,
            {"rows": [{**r, "tx_type": r["proposed_type"]} for r in prev["ready_rows"]]},
        )
        self.assertEqual(commit.status_code, 200)
        self.assertEqual(commit.body["created"], 15)

        ledger = svc._load_ledger("hist_csv")
        user = svc._get_or_init_user("hist_csv")
        assert ledger is not None
        series = svc._build_ledger_series(ledger, user, datetime(2026, 12, 12, 12, 0, tzinfo=IST))
        nov_spend = [obs.flexible_spend_minor for obs in series if date(2026, 11, 1) <= obs.day <= date(2026, 11, 15)]
        self.assertEqual(len(nov_spend), 15)
        self.assertTrue(all(v == 25000 for v in nov_spend))

    def test_kenya_adapter_separates_timestamps_granularity_and_quality_report(self) -> None:
        rows = [
            "\t".join([
                "hh_ids", "first_trx_date_hh", "last_trx_date_hh", "interview_designation",
                "int_date", "trx_id", "trx_date", "trx_class_desc", "trx_family_desc",
                "trx_direction", "trx_value_kes",
            ]),
            "\t".join([
                "HH001", "01oct2012", "04oct2012", "04=Diaries Interview",
                "05oct2012", "TX1", "01oct2012",
                "Operational (Personal or household) expenditure for any purpose", "Food",
                "Outflow", "150.50",
            ]),
            "\t".join([
                "HH001", "01oct2012", "04oct2012", "06=Cleaning interview",
                "10oct2012", "TX2", "03oct2012",
                "Income (includes agricultural or business expenses) from any source", "Casual/temp employment",
                "Inflow", "500.00",
            ]),
            "\t".join([
                "HH001", "01oct2012", "04oct2012", "04=Diaries Interview",
                "05oct2012", "TX3", "04oct2012",
                "Operational (Personal or household) expenditure for any purpose", "Transportation",
                "Inflow", "75.00",
            ]),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tab_path = Path(tmp) / "kenya_sample.tab"
            tab_path.write_text("\n".join(rows), encoding="utf-8")

            res = KenyaDiariesAdapter(tab_path).load()
            self.assertEqual(res.entity_granularity, "household")
            self.assertEqual(res.quality_report.parsed_rows, 3)
            self.assertEqual(res.quality_report.correction_event_rows, 1)
            self.assertEqual(res.quality_report.unknown_type_rows, 1)
            self.assertEqual(res.quality_report.partial_days, 1)
            self.assertEqual(res.quality_report.missing_days, 3)

            tx_by_id = {t.transaction_id: t for t in res.transactions}
            self.assertEqual(tx_by_id["TX1"].original_currency, "KES")
            self.assertEqual(tx_by_id["TX1"].original_amount_minor, 15050)
            self.assertIsNone(tx_by_id["TX1"].user_confirmed_essential)
            self.assertEqual(tx_by_id["TX1"].global_category, "food_groceries")
            self.assertEqual(tx_by_id["TX1"].regional_subcategory, "food")
            self.assertIsNone(tx_by_id["TX1"].corrected_at)
            self.assertIsNotNone(tx_by_id["TX2"].corrected_at)
            self.assertEqual(tx_by_id["TX3"].tx_type, "unknown")

            md = format_quality_report_markdown([res.quality_report])
            self.assertIn("kenya_financial_diaries", md)
            self.assertIn("household", md)


if __name__ == "__main__":
    unittest.main()
