"""Unit tests for exact Money arithmetic and domain validation."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

import unittest
from decimal import Decimal

from sewa_finance.domain import (
    CurrencyMismatchError,
    Money,
    ValidationError,
    ceil_multiply,
    floor_div,
)


class TestMoneyAndDomain(unittest.TestCase):
    def test_exact_minor_units_reject_floats(self) -> None:
        with self.assertRaises(ValidationError):
            Money.from_major(12.34, "INR")  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            Money(12.5, "INR")  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            Money(True, "INR")  # type: ignore[arg-type]

    def test_exact_major_roundtrip_and_currency_mismatch(self) -> None:
        m1 = Money.from_major(Decimal("175.50"), "inr")
        self.assertEqual(m1.amount_minor, 17550)
        self.assertEqual(m1.currency, "INR")
        self.assertEqual(m1.to_major(), Decimal("175.50"))

        m2 = Money.from_major("100", "USD")
        with self.assertRaises(CurrencyMismatchError):
            _ = m1 + m2

    def test_ceil_and_floor_invariants(self) -> None:
        # ceil(0.20 * 101 paise) = ceil(20.2) = 21 paise
        self.assertEqual(ceil_multiply(101, Decimal("0.20")), 21)
        # floor(101 / 3) = 33
        self.assertEqual(floor_div(101, 3), 33)


if __name__ == "__main__":
    unittest.main()
