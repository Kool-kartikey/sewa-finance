# S.E.W.A. Finance — Dissertation & Portfolio Evidence Report

**Date:** 2026-12-12  
**Total Cloud / API Spend:** ₹0 (100% local CPU + Docker; Firebase/Render free tiers)  
**Environment & Versions:** `Python 3.14.3`, `Windows-11-10.0.26300-SP0` (`12` logical CPUs, `AMD64`), `numpy 2.3.5`, `scipy 1.16.3`, `scikit-learn 1.7.2`, `fastapi 0.167.0`, `joblib 1.5.2`, `Node v24.13.1` (`npm 11.19.0`).  
**Datasets:**
- Primary daily-ledger benchmark: `moneydata_mendeley` (`laramee26openBankTransactionData.xlsx`, SHA-256 `716eaf9ad4a3cf60dc9c9c8a20ed9a917c545a1b5f139f40ed91d2104faa3ff7`, `CC BY 4.0`, `8,314` rows, `2015-07-27` to `2022-07-25`).
- Indian-context `context_only` benchmarks: `phonepe_pulse_india` (`CDLA-Permissive-2.0`, SHA-256 `ab9ffae8...9827e7`), `india_upi_ecosystem_hf` (`CDLA-Permissive-2.0`, SHA-256 `43666092...4d5f1f`), `mospi_hces_esankhyiki` (`HCES 2023–24`, `261,953` households), `indian_upi_student_survey` (`CC BY 4.0`, `n=3,000`).
**Scripts:**
- [`research/experiments/run_moneydata_benchmark.py`](../experiments/run_moneydata_benchmark.py)
- [`research/experiments/run_phase5_latency_benchmark.py`](../experiments/run_phase5_latency_benchmark.py)
- [`research/experiments/run_phase6_policy_and_rq_suite.py`](../experiments/run_phase6_policy_and_rq_suite.py)
- [`research/experiments/run_phase7_p1_forecast_optimizer_eval.py`](../experiments/run_phase7_p1_forecast_optimizer_eval.py)
- [`research/experiments/run_phase7_p2_lifecycle_benchmark.py`](../experiments/run_phase7_p2_lifecycle_benchmark.py)

---

## 1. Research Questions & Verified Findings

| RQ | Question | Verified Result / Finding |
|---|---|---|
| **RQ1** | Regional features (`F3`/`F4`) | **Blocked (Honest Gap):** Only MoneyData (single UK/GBP account, `8,314` rows, `2015-07-27` to `2022-07-25`) passed the data audit gate. No India (`IN`) or multi-region transaction dataset is available yet; no regional generalization is claimed. |
| **RQ2** | Personal adaptation (`F5`) | **Negative Finding:** Adding `PersonalResidualCalibrator(k_shrink=14.0)` mean-residual shift to `F2_hist_gbr_quantile` degraded empirical 80% coverage from **`80.12%`** to **`52.80%`** and slightly increased MAE (`186.17` → `186.82` GBP). `F2` is retained without naive residual shifting. |
| **RQ3** | Policy feasibility (`P0`–`P3`) | All four policies achieved **`0` constraint violations** and **`2/2` zero-cap protection** under infeasible shock/delay scenarios (`S3`, `S4`). `P2`/`P3` (`SLSQP`) smoothly adapt daily caps (`140.01 INR` on `S1` vs `325.00 INR` equal split `P0`) while never exceeding `free_flexible_budget_minor`. |
| **RQ4** | Uncertainty calibration | On MoneyData holdout (`n=161`), `F2_hist_gbr_quantile` achieved **`80.12%` Cov80** and lowest mean pinball loss (**`73.72` GBP** vs `87.57` for `F0_seasonal_naive` and `87.46` for `F1_ewma`). |
| **RQ5** | CPU, RAM & Latency | `HistGBR` fits in `4.589s` using **`1.59 MiB`** peak Python RAM and infers in **`9.481 ms` p95**. Policy solve `p95` is `0.129 ms` (`P0`), `0.215 ms` (`P1`), `196.250 ms` (`P2`), `263.615 ms` (`P3`, `81.3 KiB` RAM). Local HTTP `/v1/recommendations/tomorrow` `p95` is **`24.63 ms`** (target `< 500 ms`). |

---

## 2. Quantitative Tables

### 2.1 Forecast Holdout, Bias, Coverage & Width (`n=161`, MoneyData GBP)

| Model | MAE (GBP) | RMSE (GBP) | Bias (GBP) | Cov80 | Width (GBP) | Mean Pinball | p95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `F0_naive` | 312.50 | 502.05 | -0.29 | 62.11% | 360.66 | 119.15 | 0.54 |
| `F0_seasonal_naive` | 236.44 | 399.90 | -68.68 | 70.81% | 343.32 | 87.58 | 0.54 |
| `F1_ewma` | 259.25 | 375.69 | +4.25 | 67.70% | 400.60 | 85.15 | 0.86 |
| `F2_hist_gbr_quantile(q50)` | **186.17** | 371.21 | -161.77 | 80.12% | 366.90 | 73.72 | 34.32 |
| `F2_hist_gbr_mean_point` *(negative)* | 337.17 | 431.58 | +124.99 | 80.12% | 366.90 | 73.72 | 4.86 |
| `F2_log1p_hist_gbr` *(negative)* | 196.25 | 384.75 | -180.80 | 80.12% | 366.90 | 73.72 | 4.04 |
| `Sklearn_GBR_quantile` | 185.87 | 369.28 | -163.05 | 69.57% | 208.23 | 77.32 | 2.02 |
| `F2_CQR_conformal(val_80)` | **186.17** | 371.21 | -161.77 | **81.37%** | 408.80 | **72.46** | 34.32 |
| `F5_personal_residual_shift` *(negative)* | 186.82 | **361.31** | -138.88 | 52.80% | 366.80 | 73.57 | 34.32 |

- **Production `ForecastModelStore` lifecycle:** Cold `fit+predict` = `739.52 ms` vs warm cached inference (`n=20`) **`p50 = 14.519 ms`**, **`p95 = 19.788 ms`**.
- **Learning curve (`n_train` → holdout `n=161`):** `n_train=10` (`200.71 GBP` MAE, `47.83%` Cov80); `n_train=60` (`195.66 GBP` MAE, `89.44%` Cov80); `n_train=300` (`185.36 GBP` MAE, `85.09%` Cov80).

### 2.2 Policy Comparison Across INR Scenarios (`P0`–`P3`)

| Policy | Violations | Infeasible Zero-Cap | `S1` Next-Day Cap (INR) | `p50` (ms) | `p95` (ms) | Peak RAM |
|---|---:|---:|---:|---:|---:|---:|
| `P0_equal` | 0 | 2/2 | 325.00 | 0.100 | 0.129 | 3.5 KiB |
| `P1_needs_weight` | 0 | 2/2 | 284.37 | 0.081 | 0.215 | 3.5 KiB |
| `P2_rolling_opt` | 0 | 2/2 | 140.01 | 0.124 | 196.250 | 98.2 KiB |
| `P3_uncertainty_opt` | 0 | 2/2 | 140.01 | 0.117 | 263.615 | 81.3 KiB |

---

## 3. Verification & Security Summary

- **Automated Test Suite:** `python -m unittest discover -s tests -v` → **62/62 passing** (`0` failures, `0` skipped), covering deterministic accounting (`T-01`–`T-13`), 12 adversarial accounting scenarios (`test_accounting_adversarial.py`), English/Hindi/Hinglish categorization + CSV injection defense, data audit gates, FastAPI fail-closed auth/storage/rate-limit guards, `ForecastModelStore` caching, forecast-connected rolling optimizer (`P0`–`P3`), and cross-user isolation.
- **Automated CI:** [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml) runs backend unit/security tests (Python 3.11 & 3.12) and frontend `tsc -b && vite build` on push/PR.
- **Containerized Staging (₹0):** `sewa-finance:phase5` built on `python:3.11-slim` (non-root `sewa` user) and verified live on `/v1/health`, `/v1/budget/current`, `/v1/recommendations/tomorrow`, `/v1/export?format=csv`, and `/v1/account`.
- **Firestore Security Rules:** [`firestore.rules`](../../firestore.rules) enforces deny-by-default, `isOwner(uid)` isolation, strict integer minor-unit/schema validation, and backend-only writes for `recommendations` and `audit_logs`.

---

## 4. Verified Portfolio / Resume Evidence (Only Measured Claims)

- Built **S.E.W.A. Finance**, a CPU-first, zero-cloud-spend personal finance engine in Python (`Decimal`/integer minor-unit accounting, SciPy `SLSQP` rolling optimizer with deterministic fallback, FastAPI + Docker, and Cloud Firestore security rules), verified by **62/62** automated unit and security tests.
- Benchmarked `HistGradientBoostingRegressor` quantile models (`q10`/`q50`/`q90`) on `2,556`-day MoneyData holdout (`n=161`), reducing MAE from `236.44` to **`186.17 GBP`** (`80.12%` interval coverage, `73.72 GBP` mean pinball loss) at **`9.481 ms` p95** CPU inference latency and **`1.59 MiB`** peak fit RAM.
- Delivered `< 25 ms` p95 local HTTP API latency (`24.63 ms` on `/v1/recommendations/tomorrow`) and `0` constraint violations across `P0`–`P3` allocation policies.

---

## 5. Honest Limitations & Future Work

1. **No India (`IN`) Daily Personal Transaction Ledger Yet:** Regional generalization (`RQ1`) requires an audited, consented India daily-ledger dataset before claiming `IN` ML accuracy. However, four Indian-context sources in [`data/manifests/sources.csv`](../../data/manifests/sources.csv) (`phonepe_pulse_india` and `india_upi_ecosystem_hf` under `CDLA-Permissive-2.0`, `mospi_hces_esankhyiki` `HCES 2023–24`, and `indian_upi_student_survey` `n=3,000` on UPI mental accounting) provide verified `context_only` justification for S.E.W.A. Finance's `INR` currency handling, Indian UPI/bill-pay category taxonomy, and deterministic daily spending-cap design. Meanwhile, `zenodo_digital_payments_17092322` was **rejected** by the data audit gate after raw inspection caught unmasked PII (`phone_number`, emails, names), demonstrating active privacy governance.
2. **Offline Replay ≠ Behavioral Savings:** Constraint feasibility in simulation does not prove real-world user savings improvement; a supervisor-approved human pilot is required for behavioral outcomes.
3. **Live Deployment:** Frontend is live on Firebase Hosting (`https://sewa-finance.web.app`) and backend API on Render (`https://sewa-finance.onrender.com`).
