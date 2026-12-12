"""CPU-first scikit-learn quantile gradient boosting forecaster (Phase 3)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

if TYPE_CHECKING:  # pragma: no cover
    from sewa_finance.forecast.lifecycle import ForecastModelStore

from sewa_finance.forecast.baselines import (
    EwmaBaselineForecaster,
    ForecastPoint,
    SeasonalNaiveWeekdayForecaster,
    _repair_quantiles,
)
from sewa_finance.forecast.features import DailyObservation, rolling_origin_cutoffs
from sewa_finance.forecast.lagged_features import (
    DEFAULT_KNOWN_REGIONS,
    encode_region_onehot,
    extract_features_for_next_day,
)


class SklearnQuantileBoostingForecaster:
    """CPU-first quantile boosting model (F2/F3/F4) with quantile-crossing repair."""

    def __init__(
        self,
        model_name: str = "F2_hist_gbr_quantile",
        max_iter: int = 100,
        max_depth: int = 4,
        learning_rate: float = 0.05,
        random_state: int = 42,
        include_region_feature: bool = False,
        min_samples_leaf: int = 20,
        known_regions: tuple[str, ...] = DEFAULT_KNOWN_REGIONS,
    ) -> None:
        self.model_name = model_name
        self.include_region_feature = include_region_feature
        self.known_regions = known_regions
        common = dict(
            max_iter=max_iter,
            max_depth=max_depth,
            learning_rate=learning_rate,
            random_state=random_state,
            min_samples_leaf=min_samples_leaf,
            early_stopping=False,
        )
        self._m10 = HistGradientBoostingRegressor(loss="quantile", quantile=0.10, **common)
        self._m50 = HistGradientBoostingRegressor(loss="quantile", quantile=0.50, **common)
        self._m90 = HistGradientBoostingRegressor(loss="quantile", quantile=0.90, **common)
        self._fitted = False

    def _encode_region(self, region_code: str) -> list[float]:
        return encode_region_onehot(region_code, known_regions=self.known_regions)

    def fit(
        self,
        X: np.ndarray,
        y: np.ndarray,
    ) -> SklearnQuantileBoostingForecaster:
        if len(X) < 10:
            raise ValueError("Need at least 10 training rows to fit boosting models.")
        self._m10.fit(X, y)
        self._m50.fit(X, y)
        self._m90.fit(X, y)
        self._fitted = True
        return self

    def predict_from_features(self, feat_row: list[float], scale_multiplier: float = 1.0) -> ForecastPoint:
        if not self._fitted:
            raise RuntimeError("Model must be fitted before calling predict_from_features.")
        x_arr = np.asarray([feat_row], dtype=float)
        q10 = int(round(float(self._m10.predict(x_arr)[0]) * scale_multiplier))
        q50 = int(round(float(self._m50.predict(x_arr)[0]) * scale_multiplier))
        q90 = int(round(float(self._m90.predict(x_arr)[0]) * scale_multiplier))
        p, q10, q50, q90 = _repair_quantiles(q50, q10, q50, q90)
        return ForecastPoint(p, q10, q50, q90, self.model_name)

    def predict_next(
        self,
        history: list[DailyObservation],
        target_field: str = "flexible_spend_minor",
        region_code: str = "default",
        scale_divisor: float = 1.0,
    ) -> ForecastPoint:
        feats = extract_features_for_next_day(history, target_field=target_field, scale_divisor=scale_divisor)
        if self.include_region_feature:
            feats.extend(self._encode_region(region_code))
        return self.predict_from_features(feats, scale_multiplier=scale_divisor)


def forecast_next_day(
    history: list[DailyObservation],
    target_field: str = "flexible_spend_minor",
    region_code: str = "default",
    min_history_days: int = 7,
    min_train_rows: int = 10,
    model_store: ForecastModelStore | None = None,
    uid: str = "default",
    allow_background: bool = False,
    currency: str = "GLOBAL",
) -> ForecastPoint:
    """Forecast next-day spending with HistGBR quantile boosting, falling back to EWMA on cold start."""
    if not history:
        return ForecastPoint(0, 0, 0, 0, EwmaBaselineForecaster.model_name)

    if model_store is not None:
        model, _, _ = model_store.get_or_train(
            uid=uid,
            history=history,
            target_field=target_field,
            min_history_days=min_history_days,
            min_train_rows=min_train_rows,
            allow_background=allow_background,
            currency=currency,
        )
        if model is not None:
            return model.predict_next(history, target_field=target_field, region_code=region_code)
    elif len(history) > min_history_days:
        rows_x: list[list[float]] = []
        rows_y: list[float] = []
        for train_end_idx, target_idx in rolling_origin_cutoffs(len(history), min_train_days=min_history_days):
            target_obs = history[target_idx]
            target_val = getattr(target_obs, target_field)
            if not target_obs.observed or target_val is None:
                continue
            rows_x.append(extract_features_for_next_day(history[: train_end_idx + 1], target_field=target_field))
            rows_y.append(float(target_val))

        if len(rows_x) >= min_train_rows:
            leaf = max(2, min(20, len(rows_x) // 4))
            model = SklearnQuantileBoostingForecaster(
                model_name="F2_hist_gbr_quantile",
                max_iter=60,
                max_depth=3,
                learning_rate=0.05,
                min_samples_leaf=leaf,
            )
            model.fit(np.asarray(rows_x, dtype=float), np.asarray(rows_y, dtype=float))
            return model.predict_next(history, target_field=target_field, region_code=region_code)

    return EwmaBaselineForecaster().predict_next(history, target_field=target_field)


@dataclass(frozen=True)
class ForecastHorizonProfile:
    """Multi-day causal discretionary forecast profile with uncertainty metadata."""

    points: tuple[ForecastPoint, ...]
    target_profile_minor: tuple[int, ...]
    uncertainty_spread_minor: int
    model_name: str
    reliable: bool
    fallback_reason: str | None = None
    model_version: str | None = None
    cache_hit: bool = False


def forecast_horizon_profile(
    history: list[DailyObservation],
    horizon_days: int,
    target_field: str = "flexible_spend_minor",
    region_code: str = "default",
    min_history_days: int = 7,
    min_train_rows: int = 10,
    min_nonzero_days: int = 3,
    model_store: ForecastModelStore | None = None,
    uid: str = "default",
    allow_background: bool = False,
    currency: str = "GLOBAL",
) -> ForecastHorizonProfile:
    """Produce a causal multi-day discretionary spend profile over the remaining period.

    Uses ``model_store`` when provided so repeated API calls reuse cached artifacts
    instead of retraining inline.
    """
    if horizon_days <= 0 or not history:
        return ForecastHorizonProfile(
            points=(),
            target_profile_minor=(),
            uncertainty_spread_minor=0,
            model_name=EwmaBaselineForecaster.model_name,
            reliable=False,
            fallback_reason="EMPTY_HISTORY_OR_HORIZON",
        )

    observed_vals = [
        int(getattr(d, target_field))
        for d in history
        if d.observed and getattr(d, target_field) is not None
    ]
    nonzero_days = sum(1 for v in observed_vals if v > 0)
    if nonzero_days < min_nonzero_days:
        return ForecastHorizonProfile(
            points=(),
            target_profile_minor=(),
            uncertainty_spread_minor=0,
            model_name=EwmaBaselineForecaster.model_name,
            reliable=False,
            fallback_reason="INSUFFICIENT_DISCRETIONARY_HISTORY",
        )

    fitted_gbr: SklearnQuantileBoostingForecaster | None = None
    model_version: str | None = None
    cache_hit = False
    if model_store is not None:
        fitted_gbr, meta, cache_hit = model_store.get_or_train(
            uid=uid,
            history=history,
            target_field=target_field,
            min_history_days=min_history_days,
            min_train_rows=min_train_rows,
            allow_background=allow_background,
            currency=currency,
        )
        if meta is not None:
            model_version = meta.model_version
    elif len(history) > min_history_days:
        rows_x: list[list[float]] = []
        rows_y: list[float] = []
        for train_end_idx, target_idx in rolling_origin_cutoffs(len(history), min_train_days=min_history_days):
            target_obs = history[target_idx]
            target_val = getattr(target_obs, target_field)
            if not target_obs.observed or target_val is None:
                continue
            rows_x.append(extract_features_for_next_day(history[: train_end_idx + 1], target_field=target_field))
            rows_y.append(float(target_val))
        if len(rows_x) >= min_train_rows:
            leaf = max(2, min(20, len(rows_x) // 4))
            fitted_gbr = SklearnQuantileBoostingForecaster(
                model_name="F2_hist_gbr_quantile",
                max_iter=60,
                max_depth=3,
                learning_rate=0.05,
                min_samples_leaf=leaf,
            )
            fitted_gbr.fit(np.asarray(rows_x, dtype=float), np.asarray(rows_y, dtype=float))

    rollout = list(history)
    points: list[ForecastPoint] = []
    ewma = EwmaBaselineForecaster()
    seasonal = SeasonalNaiveWeekdayForecaster()

    for _ in range(horizon_days):
        if fitted_gbr is not None:
            pred = fitted_gbr.predict_next(rollout, target_field=target_field, region_code=region_code)
        elif len(rollout) >= 7:
            p_ewma = ewma.predict_next(rollout, target_field=target_field)
            p_seas = seasonal.predict_next(rollout, target_field=target_field)
            p_mix = int(round(0.5 * p_seas.point_minor + 0.5 * p_ewma.point_minor))
            q10_mix = int(round(0.5 * p_seas.q10_minor + 0.5 * p_ewma.q10_minor))
            q50_mix = int(round(0.5 * p_seas.q50_minor + 0.5 * p_ewma.q50_minor))
            q90_mix = int(round(0.5 * p_seas.q90_minor + 0.5 * p_ewma.q90_minor))
            pm, q10m, q50m, q90m = _repair_quantiles(p_mix, q10_mix, q50_mix, q90_mix)
            pred = ForecastPoint(pm, q10m, q50m, q90m, "F1_ewma_seasonal_blend")
        else:
            pred = ewma.predict_next(rollout, target_field=target_field)

        points.append(pred)
        next_day = rollout[-1].day + timedelta(days=1)
        if target_field == "flexible_spend_minor":
            rollout.append(
                DailyObservation(
                    day=next_day,
                    observed=True,
                    flexible_spend_minor=pred.point_minor,
                    essential_spend_minor=0,
                )
            )
        else:
            rollout.append(
                DailyObservation(
                    day=next_day,
                    observed=True,
                    flexible_spend_minor=0,
                    essential_spend_minor=pred.point_minor,
                )
            )

    targets = tuple(p.point_minor for p in points)
    if sum(targets) <= 0:
        return ForecastHorizonProfile(
            points=tuple(points),
            target_profile_minor=targets,
            uncertainty_spread_minor=0,
            model_name=points[0].model_name,
            reliable=False,
            fallback_reason="ZERO_PREDICTED_PROFILE",
        )

    upside_spreads = [max(0, p.q90_minor - p.q50_minor) for p in points]
    mean_upside = sum(upside_spreads) / len(upside_spreads)
    horizon_uncertainty = int(round(math.sqrt(horizon_days) * mean_upside))
    return ForecastHorizonProfile(
        points=tuple(points),
        target_profile_minor=targets,
        uncertainty_spread_minor=horizon_uncertainty,
        model_name=points[0].model_name,
        reliable=True,
        fallback_reason=None,
        model_version=model_version,
        cache_hit=cache_hit,
    )
