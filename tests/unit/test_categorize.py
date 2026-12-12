"""Unit tests for English/Hindi/Hinglish categorizer and CSV formula defense."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

import unittest

from sewa_finance.categorize import RuleCategorizer, sanitize_csv_cell


class TestCategorizeAndCsvSafe(unittest.TestCase):
    def test_hinglish_keywords_and_abstention(self) -> None:
        cat = RuleCategorizer()
        p1 = cat.predict("Ramesh Kirana Store milk")
        self.assertEqual(p1.category_id, "food_groceries")
        self.assertFalse(p1.abstained)

        p2 = cat.predict("Metro recharge smart card")
        self.assertEqual(p2.category_id, "transport")

        p3 = cat.predict("Dawai from medical store")
        self.assertEqual(p3.category_id, "health_insurance")

        p_unk = cat.predict("Random UPI payment 9876")
        self.assertEqual(p_unk.category_id, "other_unknown")
        self.assertTrue(p_unk.abstained)

    def test_user_override_and_ambiguous_abstention(self) -> None:
        cat = RuleCategorizer()
        # Matches both transport ('auto') and food ('chai') -> abstains
        p_amb = cat.predict("Auto fare and chai")
        self.assertTrue(p_amb.abstained)
        self.assertEqual(p_amb.category_id, "other_unknown")

        cat.add_override("Auto fare and chai", "transport")
        p_ov = cat.predict("Auto fare and chai")
        self.assertFalse(p_ov.abstained)
        self.assertEqual(p_ov.category_id, "transport")

    def test_csv_formula_injection_defense(self) -> None:
        self.assertEqual(sanitize_csv_cell("=CMD()"), "'=CMD()")
        self.assertEqual(sanitize_csv_cell("+1+1"), "'+1+1")
        self.assertEqual(sanitize_csv_cell("-100"), "'-100")
        self.assertEqual(sanitize_csv_cell("@SUM(A1)"), "'@SUM(A1)")
        self.assertEqual(sanitize_csv_cell("Kirana store"), "Kirana store")

    def test_hindi_devanagari_keywords_and_region_configs(self) -> None:
        from sewa_finance.domain import (
            RegionSupportStatus,
            get_regional_subcategories,
            resolve_region_config,
        )

        cat = RuleCategorizer()
        self.assertEqual(cat.predict("किराना दूध").category_id, "food_groceries")
        self.assertEqual(cat.predict("दवाई अस्पताल").category_id, "health_insurance")
        self.assertEqual(cat.predict("बिजली बिल").category_id, "housing_utilities")
        self.assertEqual(cat.predict("मेट्रो टिकट").category_id, "transport")

        in_cfg, in_curr, in_tz, in_loc = resolve_region_config("IN")
        self.assertEqual((in_curr, in_tz, in_loc), ("INR", "Asia/Kolkata", "en-IN"))
        self.assertEqual(in_cfg.support_status, RegionSupportStatus.BASELINE_ONLY)
        self.assertIn("kirana", get_regional_subcategories("IN", "food_groceries"))

        us_cfg, us_curr, us_tz, us_loc = resolve_region_config("US")
        self.assertEqual((us_curr, us_tz, us_loc), ("USD", "America/New_York", "en-US"))
        self.assertIn("supermarket", get_regional_subcategories("US", "food_groceries"))

        unk_cfg, unk_curr, unk_tz, _ = resolve_region_config("BR", currency="BRL", timezone="America/Sao_Paulo")
        self.assertEqual(unk_cfg.support_status, RegionSupportStatus.UNSUPPORTED_ML)
        self.assertEqual((unk_curr, unk_tz), ("BRL", "America/Sao_Paulo"))


if __name__ == "__main__":
    unittest.main()
