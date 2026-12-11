"""Unit tests for dataset audit gate and data cards."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

import unittest

from sewa_finance.data_audit import AuditScores, DataCard, GateDecision, evaluate_data_card


class TestDataAuditGate(unittest.TestCase):
    def test_unverified_source_is_blocked(self) -> None:
        card = DataCard(
            source_id="moneydata_mendeley",
            citation="Laramee, R. (2026)",
            url="https://doi.org/10.17632/dnxtg6n4rv.1",
            retrieved_at="2026-12-11",
            license_verified=False,
            privacy_pii_cleared=True,
            raw_inspected=False,
            task_suitable=True,
            country_evidence="unknown",
            currency="unknown",
            user_count="unknown",
            date_span="7 years",
            scores=AuditScores(15, 15, 5, 10, 0, 10, 5),
            limitations="Raw archive not inspected yet",
        )
        decision, reasons = evaluate_data_card(card)
        self.assertEqual(decision, GateDecision.BLOCKED_UNVERIFIED)
        self.assertIn("UNVERIFIED_LICENSE", reasons)
        self.assertIn("RAW_ARCHIVE_NOT_INSPECTED", reasons)

    def test_verified_context_only_source(self) -> None:
        card = DataCard(
            source_id="mospi_hces",
            citation="MoSPI HCES",
            url="https://esankhyiki.mospi.gov.in",
            retrieved_at="2026-12-11",
            license_verified=True,
            privacy_pii_cleared=True,
            raw_inspected=True,
            task_suitable=False,  # aggregate household survey, not daily personal ledger
            country_evidence="India",
            currency="INR",
            user_count="national_sample",
            date_span="2022-24",
            scores=AuditScores(15, 5, 0, 10, 10, 10, 10),
            limitations="Cross-sectional household survey",
        )
        decision, reasons = evaluate_data_card(card)
        self.assertEqual(decision, GateDecision.CONTEXT_ONLY)
        self.assertIn("TASK_SUITABILITY_NOT_MET", reasons)


if __name__ == "__main__":
    unittest.main()
