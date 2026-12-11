"""CPU-first scikit-learn quantile gradient boosting forecaster (Phase 3)."""

from __future__ import annotations

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

from sewa_finance.forecast.baselines import EwmaBaselineForecaster, ForecastPoint, _repair_quantiles
from sewa_finance.forecast.features import DailyObservation, rolling_origin_cutoffs
from sewa_finance.forecast.lagged_features import extract_features_for_next_day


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
    ) -> None:
        self.model_name = model_name
        self.include_region_feature = include_region_feature
        self._region_map: dict[str, float] = {}
        common = dict(
            max_iter=max_iter,
            max_depth=max_depth,
            learning_rate=learning_rate,
            random_state=random_state,
            early_stopping=False,
        )
        self._m10 = HistGradientBoostingRegressor(loss="quantile", quantile=0.10, **common)
        self._m50 = HistGradientBoostingRegressor(loss="quantile", quantile=0.50, **common)
        self._m90 = HistGradientBoostingRegressor(loss="quantile", quantile=0.90, **common)
        self._fitted = False

    def _encode_region(self, region_code: str) -> float:
        if region_code not in self._region_map:
            self._region_map[region_code] = float(len(self._region_map))
        return self._region_map[region_code]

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
            feats.append(self._encode_region(region_code))
        return self.predict_from_features(feats, scale_multiplier=scale_divisor)


def forecast_next_day(
    history: list[DailyObservation],
    target_field: str = "flexible_spend_minor",
    region_code: str = "default",
    min_history_days: int = 7,
    min_train_rows: int = 10,
) -> ForecastPoint:
    """Forecast next-day spending with HistGBR quantile boosting, falling back to EWMA on cold start."""
    if not history:
        return ForecastPoint(0, 0, 0, 0, EwmaBaselineForecaster.model_name)

    if len(history) > min_history_days:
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
            model = SklearnQuantileBoostingForecaster(
                model_name="F2_hist_gbr_quantile",
                max_iter=60,
                max_depth=3,
                learning_rate=0.05,
            )
            model.fit(np.asarray(rows_x, dtype=float), np.asarray(rows_y, dtype=float))
            return model.predict_next(history, target_field=target_field, region_code=region_code)

    return EwmaBaselineForecaster().predict_next(history, target_field=target_field)
