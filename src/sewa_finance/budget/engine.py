"""Deterministic budget engine enforcing S.E.W.A. Finance safety invariants."""

from __future__ import annotations

from sewa_finance.domain.models import (
    BudgetPeriod,
    DailyRecommendation,
    PlanStatus,
    RegionSupportStatus,
    UserProfile,
)
from sewa_finance.domain.money import ceil_multiply, floor_div
from sewa_finance.ledger.engine import LedgerSummary


def recommend_daily_cap(
    user: UserProfile,
    period: BudgetPeriod,
    summary: LedgerSummary,
    confirmed_future_income_minor: int = 0,
) -> DailyRecommendation:
    """Compute next-day discretionary spending cap from reconciled ledger state.

    Guarantees:
    - Exact minor-unit arithmetic (ceil for savings target S, floor for daily cap).
    - Conservative resources L = min(realized_balance B, reconciled_cash C).
    - Protected reserves P are never double-counted.
    - Opening balance O is never counted as current-month earned savings.
    - Pending/future income is never treated as spendable today.
    """
    savings_target = ceil_multiply(period.initial_declared_income_minor, period.savings_rate)
    realized_balance = summary.realized_balance_minor
    reconciled_cash = summary.reconciled_cash_minor
    conservative_resources = min(realized_balance, reconciled_cash)

    earmarked_savings = summary.earmarked_savings_minor
    unfunded_savings = max(0, savings_target - earmarked_savings)

    remaining_obligations = summary.remaining_obligations_minor
    future_essentials = period.future_variable_essentials_minor
    emergency_reserve = period.emergency_reserve_minor

    remaining_days = max(0, (period.period_end - summary.as_of_date).days)
    codes: list[str] = []

    if summary.reconciliation_mismatch:
        codes.append("RECONCILIATION_MISMATCH")
    if user.region_support_status != RegionSupportStatus.VALIDATED:
        codes.append("BASELINE_ONLY_REGION")

    # Earned savings excludes opening balance O.
    earned_resources = max(0, conservative_resources - period.opening_allocated_minor)
    essentials_and_obligations = (
        remaining_obligations + (future_essentials or 0) + emergency_reserve
    )
    earned_savings = min(
        savings_target,
        max(0, earned_resources - essentials_and_obligations),
    )

    if remaining_days <= 0:
        codes.append("PERIOD_CLOSED")
        return DailyRecommendation(
            uid=user.uid,
            as_of_date=summary.as_of_date,
            currency=period.currency,
            status=PlanStatus.PERIOD_CLOSED,
            daily_discretionary_cap_minor=0,
            remaining_days=0,
            conservative_resources_minor=conservative_resources,
            realized_balance_minor=realized_balance,
            reconciled_cash_minor=reconciled_cash,
            savings_target_minor=savings_target,
            earmarked_savings_minor=earmarked_savings,
            unfunded_savings_minor=unfunded_savings,
            earned_savings_minor=earned_savings,
            remaining_obligations_minor=remaining_obligations,
            future_variable_essentials_minor=future_essentials,
            emergency_reserve_minor=emergency_reserve,
            free_flexible_budget_minor=0,
            shortfall_minor=0,
            tomorrow_planned_essential_minor=0,
            tomorrow_planned_obligations_minor=0,
            tomorrow_total_recommended_outflow_minor=0,
            reconciliation_mismatch=summary.reconciliation_mismatch,
            explanation_codes=tuple(codes),
            explanation="Budget period has ended; close period and start a new plan for tomorrow.",
        )

    if future_essentials is None:
        codes.append("MISSING_FUTURE_ESSENTIALS")
        return DailyRecommendation(
            uid=user.uid,
            as_of_date=summary.as_of_date,
            currency=period.currency,
            status=PlanStatus.INCOMPLETE,
            daily_discretionary_cap_minor=0,
            remaining_days=remaining_days,
            conservative_resources_minor=conservative_resources,
            realized_balance_minor=realized_balance,
            reconciled_cash_minor=reconciled_cash,
            savings_target_minor=savings_target,
            earmarked_savings_minor=earmarked_savings,
            unfunded_savings_minor=unfunded_savings,
            earned_savings_minor=earned_savings,
            remaining_obligations_minor=remaining_obligations,
            future_variable_essentials_minor=None,
            emergency_reserve_minor=emergency_reserve,
            free_flexible_budget_minor=0,
            shortfall_minor=0,
            tomorrow_planned_essential_minor=0,
            tomorrow_planned_obligations_minor=summary.tomorrow_obligations_minor,
            tomorrow_total_recommended_outflow_minor=summary.tomorrow_obligations_minor,
            reconciliation_mismatch=summary.reconciliation_mismatch,
            explanation_codes=tuple(codes),
            explanation=(
                "Plan incomplete: future variable essential needs (H) are undeclared. "
                "Provide an estimate before relying on a discretionary cap."
            ),
        )

    # P is a subset of L; subtract S once (never double-count P or S).
    free_flexible = (
        conservative_resources
        - savings_target
        - remaining_obligations
        - future_essentials
        - emergency_reserve
    )

    tomorrow_essential = floor_div(future_essentials, remaining_days)
    tomorrow_obligations = summary.tomorrow_obligations_minor

    total_conditional_income = summary.pending_income_minor + max(0, confirmed_future_income_minor)
    conditional_cap: int | None = None
    if total_conditional_income > 0:
        codes.append("CONDITIONAL_PLAN_AVAILABLE")
        conditional_cap = max(0, floor_div(free_flexible + total_conditional_income, remaining_days))

    if free_flexible < 0:
        shortfall = -free_flexible
        if conservative_resources < 0:
            codes.append("NEGATIVE_RESOURCES")
        elif conservative_resources - essentials_and_obligations < 0:
            codes.append("ESSENTIALS_EXCEED_RESOURCES")
        else:
            codes.append("SAVINGS_TARGET_INFEASIBLE")

        return DailyRecommendation(
            uid=user.uid,
            as_of_date=summary.as_of_date,
            currency=period.currency,
            status=PlanStatus.INFEASIBLE,
            daily_discretionary_cap_minor=0,
            remaining_days=remaining_days,
            conservative_resources_minor=conservative_resources,
            realized_balance_minor=realized_balance,
            reconciled_cash_minor=reconciled_cash,
            savings_target_minor=savings_target,
            earmarked_savings_minor=earmarked_savings,
            unfunded_savings_minor=unfunded_savings,
            earned_savings_minor=earned_savings,
            remaining_obligations_minor=remaining_obligations,
            future_variable_essentials_minor=future_essentials,
            emergency_reserve_minor=emergency_reserve,
            free_flexible_budget_minor=free_flexible,
            shortfall_minor=shortfall,
            tomorrow_planned_essential_minor=tomorrow_essential,
            tomorrow_planned_obligations_minor=tomorrow_obligations,
            tomorrow_total_recommended_outflow_minor=tomorrow_essential + tomorrow_obligations,
            reconciliation_mismatch=summary.reconciliation_mismatch,
            explanation_codes=tuple(codes),
            explanation=(
                f"Plan infeasible: shortfall of {shortfall} minor units after protecting "
                "essential needs, obligations, and the savings target."
            ),
            conditional_future_income_minor=total_conditional_income,
            conditional_daily_cap_minor=conditional_cap,
        )

    cap = floor_div(free_flexible, remaining_days)
    codes.append("FEASIBLE_DETERMINISTIC_CAP")
    return DailyRecommendation(
        uid=user.uid,
        as_of_date=summary.as_of_date,
        currency=period.currency,
        status=PlanStatus.FEASIBLE,
        daily_discretionary_cap_minor=cap,
        remaining_days=remaining_days,
        conservative_resources_minor=conservative_resources,
        realized_balance_minor=realized_balance,
        reconciled_cash_minor=reconciled_cash,
        savings_target_minor=savings_target,
        earmarked_savings_minor=earmarked_savings,
        unfunded_savings_minor=unfunded_savings,
        earned_savings_minor=earned_savings,
        remaining_obligations_minor=remaining_obligations,
        future_variable_essentials_minor=future_essentials,
        emergency_reserve_minor=emergency_reserve,
        free_flexible_budget_minor=free_flexible,
        shortfall_minor=0,
        tomorrow_planned_essential_minor=tomorrow_essential,
        tomorrow_planned_obligations_minor=tomorrow_obligations,
        tomorrow_total_recommended_outflow_minor=cap + tomorrow_essential + tomorrow_obligations,
        reconciliation_mismatch=summary.reconciliation_mismatch,
        explanation_codes=tuple(codes),
        explanation=(
            f"Feasible plan: {cap} minor units/day discretionary cap over {remaining_days} "
            "remaining days; essentials and savings target protected."
        ),
        conditional_future_income_minor=total_conditional_income,
        conditional_daily_cap_minor=conditional_cap,
    )
