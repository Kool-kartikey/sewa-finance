"""Pure-Python F0 (naive / seasonal naive) and F1 (EWMA) baseline forecasters."""

from __future__ import annotations

from dataclasses import dataclass

from sewa_finance.forecast.features import DailyObservation


@dataclass(frozen=True)
class ForecastPoint:
    """Nonnegative point and quantile forecast (with quantile crossing repaired)."""

    point_minor: int
    q10_minor: int
    q50_minor: int
    q90_minor: int
    model_name: str


def _repair_quantiles(point: int, q10: int, q50: int, q90: int) -> tuple[int, int, int, int]:
    p = max(0, point)
    vals = sorted([max(0, q10), max(0, q50), max(0, q90)])
    return p, vals[0], vals[1], vals[2]


def _residual_quantiles(residuals: list[int], point: int) -> tuple[int, int, int]:
    if not residuals:
        return point, point, point
    s = sorted(residuals)
    idx10 = max(0, int(0.10 * (len(s) - 1)))
    idx50 = max(0, int(0.50 * (len(s) - 1)))
    idx90 = min(len(s) - 1, int(0.90 * (len(s) - 1)))
    return point + s[idx10], point + s[idx50], point + s[idx90]


class NaiveLastObservedForecaster:
    """F0_naive: predicts the most recent observed non-missing day."""

    model_name = "F0_naive"

    def predict_next(
        self,
        history: list[DailyObservation],
        target_field: str = "flexible_spend_minor",
    ) -> ForecastPoint:
        obs = [getattr(d, target_field) for d in history if d.observed and getattr(d, target_field) is not None]
        if not obs:
            return ForecastPoint(0, 0, 0, 0, self.model_name)
        point = obs[-1]
        residuals = [obs[i] - obs[i - 1] for i in range(1, len(obs))]
        q10, q50, q90 = _residual_quantiles(residuals, point)
        p, q10, q50, q90 = _repair_quantiles(point, q10, q50, q90)
        return ForecastPoint(p, q10, q50, q90, self.model_name)


class SeasonalNaiveWeekdayForecaster:
    """F0_seasonal_naive: predicts same weekday 7 days ago, falling back to last observed."""

    model_name = "F0_seasonal_naive"

    def predict_next(
        self,
        history: list[DailyObservation],
        target_field: str = "flexible_spend_minor",
    ) -> ForecastPoint:
        obs = [getattr(d, target_field) for d in history if d.observed and getattr(d, target_field) is not None]
        if not obs:
            return ForecastPoint(0, 0, 0, 0, self.model_name)
        if len(history) >= 7 and history[-7].observed and getattr(history[-7], target_field) is not None:
            point = int(getattr(history[-7], target_field))
        else:
            point = int(obs[-1])
        residuals = [obs[i] - obs[i - 7] for i in range(7, len(obs))] or [obs[i] - obs[i - 1] for i in range(1, len(obs))]
        q10, q50, q90 = _residual_quantiles(residuals, point)
        p, q10, q50, q90 = _repair_quantiles(point, q10, q50, q90)
        return ForecastPoint(p, q10, q50, q90, self.model_name)


class EwmaBaselineForecaster:
    """F1_ewma: exponentially weighted moving average over observed days."""

    model_name = "F1_ewma"

    def __init__(self, alpha: float = 0.30) -> None:
        if not (0.0 < alpha <= 1.0):
            raise ValueError("alpha must be in (0, 1].")
        self.alpha = alpha

    def predict_next(
        self,
        history: list[DailyObservation],
        target_field: str = "flexible_spend_minor",
    ) -> ForecastPoint:
        obs = [getattr(d, target_field) for d in history if d.observed and getattr(d, target_field) is not None]
        if not obs:
            return ForecastPoint(0, 0, 0, 0, self.model_name)
        ewma = float(obs[0])
        residuals: list[int] = []
        for val in obs[1:]:
            residuals.append(int(round(val - ewma)))
            ewma = self.alpha * val + (1.0 - self.alpha) * ewma
        point = int(round(ewma))
        q10, q50, q90 = _residual_quantiles(residuals, point)
        p, q10, q50, q90 = _repair_quantiles(point, q10, q50, q90)
        return ForecastPoint(p, q10, q50, q90, self.model_name)


class RobustMedianCalendarForecaster:
    """F1_robust_median: rolling median baseline with MAD-calibrated residual intervals."""

    model_name = "F1_robust_median"

    def __init__(self, window: int = 28) -> None:
        if window < 1:
            raise ValueError("window must be >= 1.")
        self.window = window

    def predict_next(
        self,
        history: list[DailyObservation],
        target_field: str = "flexible_spend_minor",
    ) -> ForecastPoint:
        import statistics

        obs = [int(getattr(d, target_field)) for d in history if d.observed and getattr(d, target_field) is not None]
        if not obs:
            return ForecastPoint(0, 0, 0, 0, self.model_name)
        recent = obs[-self.window :]
        med = int(round(statistics.median(recent)))
        residuals = [v - med for v in recent]
        q10, q50, q90 = _residual_quantiles(residuals, med)
        p, q10, q50, q90 = _repair_quantiles(med, q10, q50, q90)
        return ForecastPoint(p, q10, q50, q90, self.model_name)
