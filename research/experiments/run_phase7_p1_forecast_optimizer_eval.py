"""Phase 7 Priority 1 evaluation: Forecast-connected P0-P3 policy comparison (CPU-only)."""

from __future__ import annotations

import sys
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from sewa_finance.domain.models import (
    BudgetPeriod,
    PlanStatus,
    RegionSupportStatus,
    Transaction,
    TransactionStatus,
    TransactionType,
    UserProfile,
)
from sewa_finance.forecast import build_daily_series, forecast_horizon_profile
from sewa_finance.ledger.engine import Ledger
from sewa_finance.optimizer.rolling import (
    OptimizerPolicy,
    compute_bounded_uncertainty_buffer,
    optimize_rolling_horizon,
)


def _build_user_scenario(
    uid: str,
    weekend_flex_inr: int,
    weekday_flex_inr: int,
    essential_inr: int = 0,
    days_elapsed: int = 20,
    income_inr: int = 30000,
):
    ist = ZoneInfo("Asia/Kolkata")
    user = UserProfile(
        uid=uid,
        country="IN",
        locale="en-IN",
        currency="INR",
        timezone="Asia/Kolkata",
        region_support_status=RegionSupportStatus.BASELINE_ONLY,
    )
    period = BudgetPeriod(
        uid=uid,
        period_start=date(2026, 11, 1),
        period_end=date(2026, 11, 30),
        initial_declared_income_minor=income_inr * 100,
        currency="INR",
        opening_allocated_minor=income_inr * 100,
        savings_rate=Decimal("0.20"),
        future_variable_essentials_minor=4000 * 100,
    )
    ledger = Ledger(user, period)
    observed: set[date] = set()
    for d_off in range(days_elapsed):
        day_dt = datetime(2026, 11, 1, 12, 0, tzinfo=ist) + timedelta(days=d_off)
        d = day_dt.date()
        observed.add(d)
        flex_amt = weekend_flex_inr if d.weekday() >= 5 else weekday_flex_inr
        if flex_amt > 0:
            ledger.add_transaction(
                Transaction(
                    transaction_id=f"{uid}_flex_{d_off}",
                    uid=uid,
                    effective_at=day_dt,
                    recorded_at=day_dt,
                    tx_type=TransactionType.EXPENSE,
                    status=TransactionStatus.SETTLED,
                    amount_minor=flex_amt * 100,
                    currency="INR",
                    category_id="dining_cafe",
                    essential_flag=False,
                )
            )
        if essential_inr > 0 and d_off == 0:
            ledger.add_transaction(
                Transaction(
                    transaction_id=f"{uid}_ess_{d_off}",
                    uid=uid,
                    effective_at=day_dt,
                    recorded_at=day_dt,
                    tx_type=TransactionType.EXPENSE,
                    status=TransactionStatus.SETTLED,
                    amount_minor=essential_inr * 100,
                    currency="INR",
                    category_id="food_groceries",
                    essential_flag=True,
                )
            )

    as_of = datetime(2026, 11, 1, 21, 0, tzinfo=ist) + timedelta(days=days_elapsed - 1)
    observed.add(as_of.date())
    summary = ledger.summarize(as_of)
    series = build_daily_series(
        list(ledger._transactions.values()),
        period.period_start,
        as_of.date(),
        user.timezone,
        observed,
    )
    return user, period, summary, series


def main() -> None:
    # 2026-11-01..2026-11-20 has 5 weekend days (Nov 1,7,8,14,15) and 15 weekdays:
    # Keep total flexible spend identical (9000 INR) for Weekend-heavy vs Weekday-heavy:
    # Weekend-heavy: 5*900 + 15*300 = 9000 INR; Weekday-heavy: 5*300 + 15*500 = 9000 INR.
    scenarios = [
        ("WeekendHeavy_9k", *_build_user_scenario("u_weekend", weekend_flex_inr=900, weekday_flex_inr=300)),
        ("WeekdayHeavy_9k", *_build_user_scenario("u_weekday", weekend_flex_inr=300, weekday_flex_inr=500)),
        ("ExcessiveSpender_22k", *_build_user_scenario("u_excess", weekend_flex_inr=1400, weekday_flex_inr=1000)),
        ("EssentialsOnly_9k", *_build_user_scenario("u_ess", weekend_flex_inr=0, weekday_flex_inr=0, essential_inr=9000)),
    ]

    print("=== Phase 7 Priority 1: Forecast-Connected Policy Comparison (P0-P3, INR) ===")
    for name, user, period, summary, series in scenarios:
        n = max(0, (period.period_end - summary.as_of_date).days)
        prof = forecast_horizon_profile(series, horizon_days=n, region_code=user.country)
        print(
            f"\nScenario={name} | L={summary.realized_balance_minor/100:.2f} INR | "
            f"Model={prof.model_name} | Reliable={prof.reliable} ({prof.fallback_reason}) | "
            f"Spread={prof.uncertainty_spread_minor/100:.2f} INR"
        )
        for pol in (
            OptimizerPolicy.P0_EQUAL,
            OptimizerPolicy.P1_NEEDS_WEIGHT,
            OptimizerPolicy.P2_ROLLING_OPT,
            OptimizerPolicy.P3_UNCERTAINTY_OPT,
        ):
            t0 = time.perf_counter()
            targets = list(prof.target_profile_minor) if prof.reliable else None
            # Peek deterministic budget to bound uncertainty buffer
            det = optimize_rolling_horizon(user, period, summary, policy=OptimizerPolicy.P0_EQUAL).recommendation
            buf = (
                compute_bounded_uncertainty_buffer(prof.uncertainty_spread_minor, det.free_flexible_budget_minor)
                if (prof.reliable and pol == OptimizerPolicy.P3_UNCERTAINTY_OPT)
                else 0
            )
            res = optimize_rolling_horizon(
                user,
                period,
                summary,
                policy=pol,
                target_profile_minor=targets,
                uncertainty_buffer_minor=buf,
            )
            dt_ms = (time.perf_counter() - t0) * 1000.0
            total_alloc = sum(res.daily_caps_minor)
            violated = (
                res.recommendation.status == PlanStatus.FEASIBLE
                and (total_alloc > res.recommendation.free_flexible_budget_minor or any(c < 0 for c in res.daily_caps_minor))
            )
            print(
                f"  {pol.value:18s} status={res.recommendation.status.value:10s} "
                f"next_cap={res.next_day_cap_minor/100:7.2f} INR "
                f"det_cap={res.recommendation.daily_discretionary_cap_minor/100:7.2f} INR "
                f"alloc_sum={total_alloc/100:8.2f} / {res.recommendation.free_flexible_budget_minor/100:8.2f} "
                f"buf={buf/100:6.2f} violated={violated} latency={dt_ms:6.2f}ms"
            )


if __name__ == "__main__":
    main()
