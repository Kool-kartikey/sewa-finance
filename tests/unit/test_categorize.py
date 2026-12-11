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


if __name__ == "__main__":
    unittest.main()
