"""Synthetic scenario fixtures for Phase 1 deterministic testing (NOT real-world evidence)."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sewa_finance.domain.models import (
    BudgetPeriod,
    Obligation,
    ObligationStatus,
    Transaction,
    TransactionStatus,
    TransactionType,
    UserProfile,
)

IST = ZoneInfo("Asia/Kolkata")


def make_indian_user(uid: str = "user_in_001") -> UserProfile:
    """Create a synthetic India-first user profile."""
    return UserProfile(
        uid=uid,
        country="IN",
        locale="en-IN",
        currency="INR",
        timezone="Asia/Kolkata",
    )


def make_30_day_period(
    uid: str = "user_in_001",
    initial_income_inr: int = 15000,
    opening_inr: int = 0,
    future_essentials_inr: int | None = 2000,
    emergency_reserve_inr: int = 0,
) -> BudgetPeriod:
    """Create a synthetic 30-day INR budget period (Nov 1 - Nov 30, 2026)."""
    return BudgetPeriod(
        uid=uid,
        period_start=date(2026, 11, 1),
        period_end=date(2026, 11, 30),
        initial_declared_income_minor=initial_income_inr * 100,
        currency="INR",
        opening_allocated_minor=opening_inr * 100,
        savings_rate=Decimal("0.20"),
        emergency_reserve_minor=emergency_reserve_inr * 100,
        future_variable_essentials_minor=(
            None if future_essentials_inr is None else future_essentials_inr * 100
        ),
    )


def ist_dt(year: int, month: int, day: int, hour: int = 12, minute: int = 0) -> datetime:
    """Construct an IST-aware datetime."""
    return datetime(year, month, day, hour, minute, tzinfo=IST)


def utc_dt(year: int, month: int, day: int, hour: int = 12, minute: int = 0) -> datetime:
    """Construct a UTC-aware datetime."""
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


def make_tx(
    tx_id: str,
    tx_type: TransactionType,
    amount_inr: int,
    effective_at: datetime,
    recorded_at: datetime | None = None,
    status: TransactionStatus = TransactionStatus.SETTLED,
    uid: str = "user_in_001",
    currency: str = "INR",
    idempotency_key: str | None = None,
    linked_ref_id: str | None = None,
) -> Transaction:
    """Helper to build a synthetic Transaction in whole INR (converted to paise)."""
    return Transaction(
        transaction_id=tx_id,
        uid=uid,
        effective_at=effective_at,
        recorded_at=recorded_at or effective_at,
        tx_type=tx_type,
        status=status,
        amount_minor=amount_inr * 100,
        currency=currency,
        idempotency_key=idempotency_key,
        linked_ref_id=linked_ref_id,
    )


def make_obligation(
    ob_id: str,
    due_date: date,
    amount_inr: int,
    uid: str = "user_in_001",
    currency: str = "INR",
    status: ObligationStatus = ObligationStatus.PENDING,
) -> Obligation:
    """Helper to build a synthetic Obligation in whole INR (converted to paise)."""
    return Obligation(
        obligation_id=ob_id,
        uid=uid,
        due_date=due_date,
        amount_minor=amount_inr * 100,
        currency=currency,
        status=status,
    )
