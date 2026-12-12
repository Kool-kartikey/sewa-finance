"""Staged rolling-horizon optimizer with strict deterministic safety invariants."""

from __future__ import annotations

import math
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


def build_safe_target_profile(
    raw_profile_minor: list[int] | tuple[int, ...] | None,
    free_budget_minor: int,
    remaining_days: int,
    max_day_multiplier: float = 1.75,
) -> tuple[int, ...]:
    """Convert raw causal spend predictions into a budget-safe daily allocation profile.

    - Falls back to uniform ``equal_cap`` if missing, wrong length, or all-zero.
    - Scales predicted shares proportionally to ``free_budget_minor`` so neither excessive
      nor ultra-low historical spend is blindly echoed as the affordable cap.
    - Clamps per-day targets to ``max_day_multiplier * equal_cap`` so outlier spikes
      cannot starve remaining days, while preserving ``sum(targets) <= free_budget_minor``.
    """
    if remaining_days <= 0:
        return ()
    equal_cap = floor_div(max(0, free_budget_minor), remaining_days)
    if (
        raw_profile_minor is None
        or len(raw_profile_minor) != remaining_days
        or free_budget_minor <= 0
    ):
        return tuple([equal_cap] * remaining_days)

    nonneg = [max(0, int(v)) for v in raw_profile_minor]
    raw_total = sum(nonneg)
    if raw_total <= 0:
        return tuple([equal_cap] * remaining_days)

    # Normalize predicted pattern to allocate the affordable free_budget_minor,
    # while bounding individual days at spike_cap.
    spike_cap = max(equal_cap, int(round(max_day_multiplier * equal_cap))) if equal_cap > 0 else free_budget_minor
    scaled = [min(spike_cap, max(0, int(math.floor((v / raw_total) * free_budget_minor)))) for v in nonneg]
    scaled_total = sum(scaled)
    if scaled_total <= 0:
        return tuple([equal_cap] * remaining_days)
    if scaled_total > free_budget_minor:
        shrink = free_budget_minor / float(scaled_total)
        scaled = [max(0, int(math.floor(v * shrink))) for v in scaled]
    return tuple(scaled)


def compute_bounded_uncertainty_buffer(
    uncertainty_spread_minor: int,
    free_budget_minor: int,
    max_fraction: float = 0.25,
) -> int:
    """Bound forecast-derived uncertainty reserve so P3 stays conservative without wiping feasibility."""
    if uncertainty_spread_minor <= 0 or free_budget_minor <= 0 or max_fraction <= 0.0:
        return 0
    max_buf = int(math.floor(free_budget_minor * max_fraction))
    return max(0, min(int(uncertainty_spread_minor), max_buf))


def _project_integer_caps(
    raw_caps: np.ndarray,
    budget_minor: int,
    max_day_cap: int | None = None,
) -> tuple[int, ...]:
    """Floor continuous caps to integer minor units, ensuring 0 <= c <= max_day_cap and sum <= budget_minor."""
    floored = [max(0, int(np.floor(float(x)))) for x in raw_caps]
    if max_day_cap is not None:
        floored = [min(max_day_cap, c) for c in floored]
    total = sum(floored)
    if total > budget_minor and total > 0:
        scale = budget_minor / total
        floored = [max(0, int(np.floor(x * scale))) for x in floored]
        if max_day_cap is not None:
            floored = [min(max_day_cap, c) for c in floored]
    return tuple(floored)


def optimize_rolling_horizon(
    user: UserProfile,
    period: BudgetPeriod,
    summary: LedgerSummary,
    policy: OptimizerPolicy = OptimizerPolicy.P2_ROLLING_OPT,
    target_profile_minor: list[int] | None = None,
    uncertainty_buffer_minor: int = 0,
    volatility_weight: float = 0.25,
    max_day_multiplier: float = 1.75,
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
    max_day_cap = max(equal_cap, int(round(max_day_multiplier * equal_cap))) if equal_cap > 0 else free_budget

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
        safe_targets = build_safe_target_profile(
            target_profile_minor, free_budget, n, max_day_multiplier=max_day_multiplier
        )
        targets = np.asarray(safe_targets, dtype=float)
    else:
        targets = np.full(n, float(equal_cap), dtype=float)

    if policy == OptimizerPolicy.P1_NEEDS_WEIGHT:
        t_sum = float(np.sum(targets))
        if t_sum <= 0.0:
            caps = p0_caps
        else:
            scaled = targets * (float(free_budget) / t_sum)
            caps = _project_integer_caps(scaled, free_budget, max_day_cap=max_day_cap)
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
        bounds = [(0.0, float(max_day_cap))] * n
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

        caps = _project_integer_caps(res.x, free_budget, max_day_cap=max_day_cap)
        if sum(caps) > free_budget or any(c < 0 or c > max_day_cap for c in caps):
            raise RuntimeError("Projected caps violated budget, anti-overspend bound, or nonnegativity.")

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
