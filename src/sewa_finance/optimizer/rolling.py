"""Staged rolling-horizon optimizer with strict deterministic safety invariants."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import numpy as np
from scipy.optimize import minimize

from sewa_finance.budget.engine import recommend_daily_cap
from sewa_finance.domain.models import (
    BudgetPeriod,
    DailyRecommendation,
    PlanStatus,
    UserProfile,
)
from sewa_finance.domain.money import floor_div
from sewa_finance.ledger.engine import LedgerSummary


class OptimizerPolicy(str, Enum):
    """Supported allocation policies (Spec Section 8)."""

    P0_EQUAL = "P0_equal"
    P1_NEEDS_WEIGHT = "P1_needs_weight"
    P2_ROLLING_OPT = "P2_rolling_opt"
    P3_UNCERTAINTY_OPT = "P3_uncertainty_opt"


@dataclass(frozen=True)
class RollingPlanResult:
    """Rolling-horizon plan anchored on the deterministic safety recommendation."""

    recommendation: DailyRecommendation
    policy: OptimizerPolicy
    daily_caps_minor: tuple[int, ...]
    next_day_cap_minor: int
    used_fallback: bool
    optimizer_status: str


def _project_integer_caps(raw_caps: np.ndarray, budget_minor: int) -> tuple[int, ...]:
    """Floor continuous caps to integer minor units, ensuring sum <= budget_minor and >= 0."""
    floored = [max(0, int(np.floor(float(x)))) for x in raw_caps]
    total = sum(floored)
    if total > budget_minor and total > 0:
        scale = budget_minor / total
        floored = [max(0, int(np.floor(x * scale))) for x in floored]
    return tuple(floored)


def optimize_rolling_horizon(
    user: UserProfile,
    period: BudgetPeriod,
    summary: LedgerSummary,
    policy: OptimizerPolicy = OptimizerPolicy.P2_ROLLING_OPT,
    target_profile_minor: list[int] | None = None,
    uncertainty_buffer_minor: int = 0,
    volatility_weight: float = 0.25,
    force_solver_failure: bool = False,
) -> RollingPlanResult:
    """Solve staged feasibility + discretionary smoothing over remaining N days.

    Forecasts/targets never override deterministic safety:
    - If base deterministic plan is INFEASIBLE, INCOMPLETE, or PERIOD_CLOSED,
      return cap=0 immediately with explicit diagnostics.
    - Total allocated discretionary caps never exceed free_flexible_budget_minor.
    - If SciPy solver fails or violates constraints, fall back to deterministic P0.
    """
    base_rec = recommend_daily_cap(user, period, summary)
    n = base_rec.remaining_days

    if base_rec.status != PlanStatus.FEASIBLE or n <= 0:
        return RollingPlanResult(
            recommendation=base_rec,
            policy=policy,
            daily_caps_minor=(),
            next_day_cap_minor=0,
            used_fallback=False,
            optimizer_status=f"BASE_STATUS_{base_rec.status.value.upper()}",
        )

    free_budget = base_rec.free_flexible_budget_minor
    if policy == OptimizerPolicy.P3_UNCERTAINTY_OPT and uncertainty_buffer_minor > 0:
        # Uncertainty buffer can only tighten (never loosen) available flexible budget.
        free_budget = max(0, free_budget - uncertainty_buffer_minor)

    equal_cap = floor_div(free_budget, n)
    p0_caps = tuple([equal_cap] * n)

    if policy == OptimizerPolicy.P0_EQUAL:
        return RollingPlanResult(
            recommendation=base_rec,
            policy=policy,
            daily_caps_minor=p0_caps,
            next_day_cap_minor=equal_cap,
            used_fallback=False,
            optimizer_status="DETERMINISTIC_P0",
        )

    if target_profile_minor is not None and len(target_profile_minor) == n:
        targets = np.asarray([max(0, t) for t in target_profile_minor], dtype=float)
    else:
        targets = np.full(n, float(equal_cap), dtype=float)

    if policy == OptimizerPolicy.P1_NEEDS_WEIGHT:
        t_sum = float(np.sum(targets))
        if t_sum <= 0.0:
            caps = p0_caps
        else:
            scaled = targets * (float(free_budget) / t_sum)
            caps = _project_integer_caps(scaled, free_budget)
        return RollingPlanResult(
            recommendation=base_rec,
            policy=policy,
            daily_caps_minor=caps,
            next_day_cap_minor=caps[0],
            used_fallback=False,
            optimizer_status="DETERMINISTIC_P1",
        )

    # P2 / P3: Convex quadratic program via SciPy SLSQP with deterministic P0 fallback
    try:
        if force_solver_failure:
            raise RuntimeError("Simulated solver outage.")

        x0 = np.full(n, float(equal_cap), dtype=float)
        bounds = [(0.0, float(free_budget))] * n
        constraints = [{"type": "ineq", "fun": lambda c: float(free_budget) - float(np.sum(c))}]

        def objective(c: np.ndarray) -> float:
            dev = float(np.sum((c - targets) ** 2))
            vol = float(np.sum(np.diff(c) ** 2)) if n > 1 else 0.0
            return dev + volatility_weight * vol

        res = minimize(
            objective,
            x0,
            method="SLSQP",
            bounds=bounds,
            constraints=constraints,
            options={"maxiter": 200, "ftol": 1e-6},
        )
        if not res.success or np.any(np.isnan(res.x)):
            raise RuntimeError(f"SLSQP failed: {res.message}")

        caps = _project_integer_caps(res.x, free_budget)
        if sum(caps) > free_budget or any(c < 0 for c in caps):
            raise RuntimeError("Projected caps violated budget or nonnegativity.")

        return RollingPlanResult(
            recommendation=base_rec,
            policy=policy,
            daily_caps_minor=caps,
            next_day_cap_minor=caps[0],
            used_fallback=False,
            optimizer_status="OPTIMIZER_CONVERGED",
        )
    except Exception:
        return RollingPlanResult(
            recommendation=base_rec,
            policy=policy,
            daily_caps_minor=p0_caps,
            next_day_cap_minor=equal_cap,
            used_fallback=True,
            optimizer_status="OPTIMIZER_FALLBACK_DETERMINISTIC",
        )
