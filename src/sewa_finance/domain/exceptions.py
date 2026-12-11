"""Domain-specific exceptions for S.E.W.A. Finance."""


class SewaFinanceError(Exception):
    """Base exception for all S.E.W.A. Finance domain errors."""


class ValidationError(SewaFinanceError):
    """Raised when an input violates financial or domain invariants."""


class CurrencyMismatchError(SewaFinanceError):
    """Raised when operations mix incompatible currencies without explicit FX."""


class UnsupportedRegionError(SewaFinanceError):
    """Raised when a requested region is invalid or unsupported."""
