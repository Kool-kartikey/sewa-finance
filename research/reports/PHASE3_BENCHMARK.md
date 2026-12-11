# Phase 3 Benchmark Report — MoneyData (Single UK/GBP Account)

**Date:** 2026-12-11  
**Script:** [`research/experiments/run_moneydata_benchmark.py`](../experiments/run_moneydata_benchmark.py)  
**Dataset:** `moneydata_mendeley` (`laramee26openBankTransactionData.xlsx`, SHA-256 `716eaf9ad4a3cf60dc9c9c8a20ed9a917c545a1b5f139f40ed91d2104faa3ff7`, CC BY 4.0)

## 1. Experimental Setup
- **Span:** `2015-07-27` to `2022-07-25` (`2,556` calendar days; `1,008` observed transaction dates).
- **Split:** First 70% calendar span (`676` observed targets) for training; next 15% reserved; final 15% (`161` observed targets) untouched temporal holdout.
- **Target:** Next-day `flexible_spend_minor` (GBP pence, converted to GBP for display).

## 2. Measured Holdout Results (CPU)

| Model | n | MAE (GBP) | RMSE (GBP) | Bias (GBP) | Cov80 | p50 (ms) | p95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `F0_naive` | 161 | 312.50 | 502.05 | -0.29 | 62.11% | 0.432 | 0.516 |
| `F0_seasonal_naive` | 161 | 236.44 | 399.90 | -68.68 | 70.81% | 0.339 | 0.473 |
| `F1_ewma` | 161 | 259.25 | 375.69 | +4.25 | 67.70% | 0.381 | 0.555 |
| `F2_hist_gbr_quantile` | 161 | **186.17** | 371.21 | -161.77 | **80.12%** | 6.812 | 9.481 |
| `F5_hist_gbr+personal` | 161 | 186.82 | **361.31** | -138.88 | 52.80% | 6.812 | 9.481 |

- **HistGBR CPU fit time:** `4.589s` (3 quantile models: `q10`, `q50`, `q90`).

## 3. Honest Findings & Limitations
- `F2_hist_gbr_quantile` outperformed all `F0`/`F1` baselines on MAE (`186.17` vs `236.44` GBP) and achieved `80.12%` empirical 80% interval coverage, with `<10 ms` p95 CPU inference latency.
- **Negative finding for `F5_hist_gbr+personal`:** Applying mean-residual shift to `q10`/`q90` degraded 80% coverage from `80.12%` to `52.80%` and slightly increased MAE (`186.82` GBP). Retain `F2_hist_gbr_quantile` without naive quantile shifting unless conformal/quantile-specific calibration is validated.
- **Scope limitation:** Single UK/GBP account only; provides **zero** evidence for India-regional (`IN`) or cross-region (`F3`/`F4`) generalization.
