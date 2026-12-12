"""Exact minor-unit monetary arithmetic (integer minor units + Decimal)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR

from sewa_finance.domain.exceptions import CurrencyMismatchError, ValidationError

MINOR_UNIT_FACTORS: dict[str, int] = {
    "INR": 100,
    "USD": 100,
    "EUR": 100,
    "GBP": 100,
    "CAD": 100,
    "AUD": 100,
    "SGD": 100,
    "AED": 100,
    "CHF": 100,
    "CNY": 100,
    "JPY": 1,
    "KRW": 1,
    "VND": 1,
    "BHD": 1000,
    "KWD": 1000,
    "OMR": 1000,
    "JOD": 1000,
}


def normalize_currency(currency: str) -> str:
    """Validate and normalize an ISO-4217 currency code."""
    code = currency.strip().upper()
    if len(code) != 3 or not code.isalpha():
        raise ValidationError(f"Invalid currency code: {currency!r}")
    return code


def minor_unit_factor(currency: str) -> int:
    """Return minor units per major unit for a currency (default 100)."""
    return MINOR_UNIT_FACTORS.get(normalize_currency(currency), 100)


def minor_unit_decimals(currency: str) -> int:
    """Return decimal places for a currency's minor unit (0, 2, or 3)."""
    factor = minor_unit_factor(currency)
    if factor == 1:
        return 0
    if factor == 1000:
        return 3
    return 2


def ceil_multiply(amount_minor: int, rate: Decimal) -> int:
    """Compute ceil(amount_minor * rate) using exact Decimal arithmetic."""
    if not isinstance(rate, Decimal):
        raise ValidationError("Rate must be a Decimal instance.")
    if amount_minor < 0 or rate < Decimal("0"):
        raise ValidationError("amount_minor and rate must be non-negative.")
    product = (Decimal(amount_minor) * rate).to_integral_value(rounding=ROUND_CEILING)
    return int(product)


def floor_div(amount_minor: int, divisor: int) -> int:
    """Compute floor(amount_minor / divisor) for positive integer divisor."""
    if divisor <= 0:
        raise ValidationError("Divisor must be strictly positive.")
    return int((Decimal(amount_minor) / Decimal(divisor)).to_integral_value(rounding=ROUND_FLOOR))


@dataclass(frozen=True)
class Money:
    """Immutable monetary value stored in integer minor units."""

    amount_minor: int
    currency: str

    def __post_init__(self) -> None:
        if isinstance(self.amount_minor, bool) or not isinstance(self.amount_minor, int):
            raise ValidationError("amount_minor must be an exact int (not bool or float).")
        object.__setattr__(self, "currency", normalize_currency(self.currency))

    @classmethod
    def from_major(cls, amount: Decimal | str | int, currency: str) -> Money:
        """Construct Money from a major-unit Decimal, string, or integer."""
        if isinstance(amount, float):
            raise ValidationError("Floats are forbidden for monetary amounts; use Decimal or int.")
        code = normalize_currency(currency)
        factor = minor_unit_factor(code)
        dec = Decimal(amount) if not isinstance(amount, Decimal) else amount
        scaled = dec * Decimal(factor)
        if scaled != scaled.to_integral_value():
            raise ValidationError(f"Amount {amount!r} has finer precision than {code} minor units.")
        return cls(amount_minor=int(scaled), currency=code)

    def to_major(self) -> Decimal:
        """Convert integer minor units back to exact major-unit Decimal."""
        factor = minor_unit_factor(self.currency)
        return Decimal(self.amount_minor) / Decimal(factor)

    def _require_same_currency(self, other: Money) -> None:
        if self.currency != other.currency:
            raise CurrencyMismatchError(
                f"Currency mismatch: cannot combine {self.currency} and {other.currency}."
            )

    def __add__(self, other: Money) -> Money:
        self._require_same_currency(other)
        return Money(self.amount_minor + other.amount_minor, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._require_same_currency(other)
        return Money(self.amount_minor - other.amount_minor, self.currency)
