"""Leakage-free lagged and calendar feature extraction for GRP forecasting."""

from __future__ import annotations

import calendar
import math
import statistics
from datetime import timedelta

from sewa_finance.forecast.features import DailyObservation

FEATURE_NAMES: tuple[str, ...] = (
    "lag_1",
    "lag_7",
    "lag_14",
    "lag_28",
    "roll_mean_7",
    "roll_median_7",
    "roll_std_7",
    "roll_mean_28",
    "roll_std_28",
    "target_weekday",
    "target_day_of_month",
    "target_is_weekend",
    "target_days_to_month_end",
    "obs_ratio_28",
)


def _safe_obs_val(history: list[DailyObservation], idx_from_end: int, field: str, fallback: float) -> float:
    if len(history) < idx_from_end:
        return fallback
    obs = history[-idx_from_end]
    val = getattr(obs, field)
    if not obs.observed or val is None:
        return fallback
    return float(val)


def extract_features_for_next_day(
    history: list[DailyObservation],
    target_field: str = "flexible_spend_minor",
    scale_divisor: float = 1.0,
) -> list[float]:
    """Build strictly causal features from history[:t+1] to predict day t+1."""
    if not history:
        raise ValueError("history must be non-empty.")
    scale = scale_divisor if scale_divisor > 0.0 else 1.0

    obs_vals = [
        float(getattr(d, target_field))
        for d in history
        if d.observed and getattr(d, target_field) is not None
    ]
    recent_mean = statistics.fmean(obs_vals[-7:]) if obs_vals else 0.0

    lag_1 = _safe_obs_val(history, 1, target_field, recent_mean) / scale
    lag_7 = _safe_obs_val(history, 7, target_field, recent_mean) / scale
    lag_14 = _safe_obs_val(history, 14, target_field, recent_mean) / scale
    lag_28 = _safe_obs_val(history, 28, target_field, recent_mean) / scale

    w7 = [
        float(getattr(d, target_field)) / scale
        for d in history[-7:]
        if d.observed and getattr(d, target_field) is not None
    ]
    w28 = [
        float(getattr(d, target_field)) / scale
        for d in history[-28:]
        if d.observed and getattr(d, target_field) is not None
    ]

    roll_mean_7 = statistics.fmean(w7) if w7 else 0.0
    roll_median_7 = statistics.median(w7) if w7 else 0.0
    roll_std_7 = statistics.pstdev(w7) if len(w7) > 1 else 0.0
    roll_mean_28 = statistics.fmean(w28) if w28 else 0.0
    roll_std_28 = statistics.pstdev(w28) if len(w28) > 1 else 0.0
    obs_ratio_28 = len(w28) / 28.0

    target_day = history[-1].day + timedelta(days=1)
    days_in_month = calendar.monthrange(target_day.year, target_day.month)[1]
    days_to_end = float(days_in_month - target_day.day)
    weekday = float(target_day.weekday())
    is_weekend = 1.0 if target_day.weekday() >= 5 else 0.0

    feats = [
        lag_1,
        lag_7,
        lag_14,
        lag_28,
        roll_mean_7,
        roll_median_7,
        roll_std_7,
        roll_mean_28,
        roll_std_28,
        weekday,
        float(target_day.day),
        is_weekend,
        days_to_end,
        obs_ratio_28,
    ]
    return [0.0 if (math.isnan(x) or math.isinf(x)) else x for x in feats]


SCALE_INDEPENDENT_FEATURE_NAMES: tuple[str, ...] = FEATURE_NAMES + (
    "income_norm_roll_mean_7",
    "budget_ratio_7",
    "essential_share_7",
    "essential_share_28",
    "income_cycle_position",
)

DEFAULT_KNOWN_REGIONS: tuple[str, ...] = ("IN", "US", "GB", "KE")


def encode_region_onehot(
    region_code: str,
    known_regions: tuple[str, ...] = DEFAULT_KNOWN_REGIONS,
) -> list[float]:
    """One-hot encode region identifier with an explicit 'OTHER' bucket (avoids ordinal bias)."""
    code = region_code.strip().upper()
    vec = [1.0 if code == r else 0.0 for r in known_regions]
    vec.append(0.0 if code in known_regions else 1.0)
    return vec


def extract_scale_independent_features(
    history: list[DailyObservation],
    target_field: str = "flexible_spend_minor",
    *,
    declared_income_minor: int | None = None,
    daily_budget_cap_minor: int | None = None,
    payday_day_of_month: int = 1,
) -> list[float]:
    """Extract dimensionless, scale-independent features for cross-currency/cross-user GRP models."""
    obs_vals = [
        float(getattr(d, target_field))
        for d in history
        if d.observed and getattr(d, target_field) is not None
    ]
    robust_scale = statistics.median(obs_vals[-28:]) if obs_vals else 1.0
    if robust_scale <= 0.0:
        robust_scale = statistics.fmean(obs_vals[-28:]) if obs_vals else 1.0
    if robust_scale <= 0.0:
        robust_scale = 1.0

    # Normalize by declared daily income if known, else robust personal median scale
    income_scale = (float(declared_income_minor) / 30.0) if declared_income_minor and declared_income_minor > 0 else robust_scale
    base = extract_features_for_next_day(history, target_field=target_field, scale_divisor=robust_scale)

    w7 = [d for d in history[-7:] if d.observed and getattr(d, target_field) is not None]
    w28 = [d for d in history[-28:] if d.observed and getattr(d, target_field) is not None]

    mean_7 = statistics.fmean(float(getattr(d, target_field)) for d in w7) if w7 else 0.0
    income_norm_7 = mean_7 / max(1.0, income_scale)
    budget_ratio_7 = mean_7 / max(1.0, float(daily_budget_cap_minor)) if daily_budget_cap_minor and daily_budget_cap_minor > 0 else income_norm_7

    def _ess_share(window: list[DailyObservation]) -> float:
        tot_flex = sum(float(d.flexible_spend_minor or 0) for d in window)
        tot_ess = sum(float(d.essential_spend_minor or 0) for d in window)
        denom = tot_flex + tot_ess
        return (tot_ess / denom) if denom > 0.0 else 0.0

    target_day = history[-1].day + timedelta(days=1)
    days_in_month = calendar.monthrange(target_day.year, target_day.month)[1]
    payday = max(1, min(days_in_month, payday_day_of_month))
    days_since_payday = (target_day.day - payday) % days_in_month
    cycle_pos = float(days_since_payday) / float(days_in_month)

    extra = [income_norm_7, budget_ratio_7, _ess_share(w7), _ess_share(w28), cycle_pos]
    return base + [0.0 if (math.isnan(x) or math.isinf(x)) else x for x in extra]
