"""Personal residual calibration / shrinkage wrapper (F5)."""

from __future__ import annotations

import statistics

from sewa_finance.forecast.baselines import ForecastPoint, _repair_quantiles


class PersonalResidualCalibrator:
    """Shrinks per-user recent forecast bias toward 0 with k_shrink regularization."""

    def __init__(self, k_shrink: float = 14.0, max_abs_shift_ratio: float = 0.50) -> None:
        if k_shrink <= 0.0:
            raise ValueError("k_shrink must be > 0.")
        self.k_shrink = k_shrink
        self.max_abs_shift_ratio = max_abs_shift_ratio

    def calibrate(
        self,
        base_pred: ForecastPoint,
        recent_residuals_minor: list[int],
    ) -> ForecastPoint:
        """Adjust base_pred by shrunk mean residual (actual - predicted)."""
        n = len(recent_residuals_minor)
        if n == 0:
            return base_pred
        weight = n / (n + self.k_shrink)
        mean_res = statistics.fmean(recent_residuals_minor)
        raw_shift = int(round(weight * mean_res))
        max_shift = int(round(max(base_pred.point_minor, 100) * self.max_abs_shift_ratio))
        bounded_shift = max(-max_shift, min(max_shift, raw_shift))

        p, q10, q50, q90 = _repair_quantiles(
            base_pred.point_minor + bounded_shift,
            base_pred.q10_minor + bounded_shift,
            base_pred.q50_minor + bounded_shift,
            base_pred.q90_minor + bounded_shift,
        )
        return ForecastPoint(p, q10, q50, q90, f"{base_pred.model_name}+personal")
