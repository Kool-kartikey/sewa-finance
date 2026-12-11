"""Native-currency forecast evaluation metrics (no MAPE near zero)."""

from __future__ import annotations

import math
from dataclasses import dataclass

from sewa_finance.forecast.baselines import ForecastPoint


@dataclass(frozen=True)
class ForecastMetrics:
    """Out-of-sample forecast evaluation summary with explicit denominator."""

    n_evaluated: int
    mae_minor: float
    rmse_minor: float
    bias_minor: float
    pinball_q10_minor: float
    pinball_q50_minor: float
    pinball_q90_minor: float
    interval_coverage_80: float


def _pinball(y: int, q_hat: int, tau: float) -> float:
    diff = y - q_hat
    return max(tau * diff, (tau - 1.0) * diff)


def evaluate_forecasts(
    actuals: list[int | None],
    preds: list[ForecastPoint],
) -> ForecastMetrics:
    """Compute MAE, RMSE, bias, pinball losses, and 80% interval coverage on observed targets."""
    if len(actuals) != len(preds):
        raise ValueError("actuals and preds must have the same length.")

    pairs = [(y, p) for y, p in zip(actuals, preds) if y is not None]
    n = len(pairs)
    if n == 0:
        return ForecastMetrics(0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

    abs_err = 0.0
    sq_err = 0.0
    err_sum = 0.0
    pb10 = 0.0
    pb50 = 0.0
    pb90 = 0.0
    covered = 0

    for y, p in pairs:
        e = p.point_minor - y
        abs_err += abs(e)
        sq_err += e * e
        err_sum += e
        pb10 += _pinball(y, p.q10_minor, 0.10)
        pb50 += _pinball(y, p.q50_minor, 0.50)
        pb90 += _pinball(y, p.q90_minor, 0.90)
        if p.q10_minor <= y <= p.q90_minor:
            covered += 1

    return ForecastMetrics(
        n_evaluated=n,
        mae_minor=abs_err / n,
        rmse_minor=math.sqrt(sq_err / n),
        bias_minor=err_sum / n,
        pinball_q10_minor=pb10 / n,
        pinball_q50_minor=pb50 / n,
        pinball_q90_minor=pb90 / n,
        interval_coverage_80=covered / n,
    )
