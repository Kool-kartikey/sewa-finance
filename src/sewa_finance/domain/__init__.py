"""Domain models, monetary arithmetic, and exceptions for S.E.W.A. Finance."""

from sewa_finance.domain.exceptions import (
    CurrencyMismatchError,
    SewaFinanceError,
    UnsupportedRegionError,
    ValidationError,
)
from sewa_finance.domain.models import (
    BalanceSnapshot,
    BudgetPeriod,
    DailyRecommendation,
    Obligation,
    ObligationStatus,
    PlanStatus,
    RegionSupportStatus,
    Transaction,
    TransactionStatus,
    TransactionType,
    UserProfile,
)
from sewa_finance.domain.money import Money, ceil_multiply, floor_div
from sewa_finance.domain.regions import (
    REGIONAL_SUBCATEGORIES,
    RegionConfig,
    get_regional_subcategories,
    list_supported_regions,
    resolve_region_config,
)

__all__ = [
    "BalanceSnapshot",
    "BudgetPeriod",
    "CurrencyMismatchError",
    "DailyRecommendation",
    "Money",
    "Obligation",
    "ObligationStatus",
    "PlanStatus",
    "REGIONAL_SUBCATEGORIES",
    "RegionConfig",
    "RegionSupportStatus",
    "SewaFinanceError",
    "Transaction",
    "TransactionStatus",
    "TransactionType",
    "UnsupportedRegionError",
    "UserProfile",
    "ValidationError",
    "ceil_multiply",
    "floor_div",
    "get_regional_subcategories",
    "list_supported_regions",
    "resolve_region_config",
]
