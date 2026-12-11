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
