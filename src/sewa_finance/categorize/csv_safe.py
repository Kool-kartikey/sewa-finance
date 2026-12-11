"""Safe CSV export/import helpers with formula-injection defense."""

from __future__ import annotations

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_cell(value: str) -> str:
    """Neutralize spreadsheet formula injection by prefixing dangerous leading chars."""
    if value and value[0] in _FORMULA_PREFIXES:
        return "'" + value
    return value
