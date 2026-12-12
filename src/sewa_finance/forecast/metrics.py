"""Native-currency forecast evaluation metrics (no MAPE near zero)."""

from __future__ import annotations

import math
import random
import statistics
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
    median_ae_minor: float = 0.0
    interval_width_80_minor: float = 0.0
    mase: float | None = None


def _pinball(y: int, q_hat: int, tau: float) -> float:
    diff = y - q_hat
    return max(tau * diff, (tau - 1.0) * diff)


def bootstrap_mean_ci(
    values: list[float],
    n_boot: int = 500,
    alpha: float = 0.05,
    seed: int = 42,
) -> tuple[float, float, float]:
    """Return (mean, ci_low, ci_high) via deterministic percentile bootstrap."""
    if not values:
        return 0.0, 0.0, 0.0
    if len(values) == 1:
        return float(values[0]), float(values[0]), float(values[0])
    rng = random.Random(seed)
    n = len(values)
    means: list[float] = []
    for _ in range(n_boot):
        sample = [values[rng.randrange(n)] for _ in range(n)]
        means.append(statistics.fmean(sample))
    means.sort()
    lo_idx = max(0, int((alpha / 2.0) * (n_boot - 1)))
    hi_idx = min(n_boot - 1, int((1.0 - alpha / 2.0) * (n_boot - 1)))
    return float(statistics.fmean(values)), float(means[lo_idx]), float(means[hi_idx])


def evaluate_forecasts(
    actuals: list[int | None],
    preds: list[ForecastPoint],
    naive_mae_scale: float | None = None,
) -> ForecastMetrics:
    """Compute MAE, MedianAE, RMSE, MASE, bias, pinball losses, and 80% interval metrics."""
    if len(actuals) != len(preds):
        raise ValueError("actuals and preds must have the same length.")

    pairs = [(y, p) for y, p in zip(actuals, preds) if y is not None]
    n = len(pairs)
    if n == 0:
        return ForecastMetrics(0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, None)

    abs_errors: list[float] = []
    widths: list[float] = []
    sq_err = 0.0
    err_sum = 0.0
    pb10 = 0.0
    pb50 = 0.0
    pb90 = 0.0
    covered = 0

    for y, p in pairs:
        e = p.point_minor - y
        ae = float(abs(e))
        abs_errors.append(ae)
        widths.append(float(max(0, p.q90_minor - p.q10_minor)))
        sq_err += e * e
        err_sum += e
        pb10 += _pinball(y, p.q10_minor, 0.10)
        pb50 += _pinball(y, p.q50_minor, 0.50)
        pb90 += _pinball(y, p.q90_minor, 0.90)
        if p.q10_minor <= y <= p.q90_minor:
            covered += 1

    mae = sum(abs_errors) / n
    mase = (mae / naive_mae_scale) if (naive_mae_scale is not None and naive_mae_scale > 0.0) else None
    return ForecastMetrics(
        n_evaluated=n,
        mae_minor=mae,
        rmse_minor=math.sqrt(sq_err / n),
        bias_minor=err_sum / n,
        pinball_q10_minor=pb10 / n,
        pinball_q50_minor=pb50 / n,
        pinball_q90_minor=pb90 / n,
        interval_coverage_80=covered / n,
        median_ae_minor=float(statistics.median(abs_errors)),
        interval_width_80_minor=sum(widths) / n,
        mase=mase,
    )
