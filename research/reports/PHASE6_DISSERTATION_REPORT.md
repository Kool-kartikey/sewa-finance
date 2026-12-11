# S.E.W.A. Finance — Phase 6 Dissertation & Portfolio Evidence Report

**Date:** 2026-12-11  
**Total Cloud / API Spend:** ₹0 (100% local CPU + Docker)  
**Scripts:**
- [`research/experiments/run_moneydata_benchmark.py`](../experiments/run_moneydata_benchmark.py)
- [`research/experiments/run_phase5_latency_benchmark.py`](../experiments/run_phase5_latency_benchmark.py)
- [`research/experiments/run_phase6_policy_and_rq_suite.py`](../experiments/run_phase6_policy_and_rq_suite.py)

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

### 2.1 Forecast Holdout & Pinball Loss (`n=161`, MoneyData GBP)

| Model | MAE (GBP) | Cov80 | PB10 | PB50 | PB90 | Mean Pinball |
|---|---:|---:|---:|---:|---:|---:|
| `F0_seasonal_naive` | 236.44 | 70.81% | 48.30 | 118.22 | 96.19 | 87.57 |
| `F1_ewma` | 259.25 | 67.70% | 34.25 | 129.62 | 98.51 | 87.46 |
| `F2_hist_gbr_quantile` | **186.17** | **80.12%** | **20.97** | **93.09** | 107.11 | **73.72** |
| `F5_hist_gbr+personal` | 186.82 | 52.80% | 22.33 | 93.41 | 104.98 | 73.57 |

### 2.2 Policy Comparison Across INR Scenarios (`P0`–`P3`)

| Policy | Violations | Infeasible Zero-Cap | `S1` Next-Day Cap (INR) | `p50` (ms) | `p95` (ms) | Peak RAM |
|---|---:|---:|---:|---:|---:|---:|
| `P0_equal` | 0 | 2/2 | 325.00 | 0.100 | 0.129 | 3.5 KiB |
| `P1_needs_weight` | 0 | 2/2 | 284.37 | 0.081 | 0.215 | 3.5 KiB |
| `P2_rolling_opt` | 0 | 2/2 | 140.01 | 0.124 | 196.250 | 98.2 KiB |
| `P3_uncertainty_opt` | 0 | 2/2 | 140.01 | 0.117 | 263.615 | 81.3 KiB |

---

## 3. Verification & Security Summary

- **Automated Test Suite:** `python -m unittest discover -s tests -v` → **32/32 passing** (`0` failures, `0` skipped), covering deterministic accounting (`T-01`–`T-13`), Hinglish categorization + CSV injection defense, data audit gates, FastAPI auth guards, quantile boosting, rolling optimizer fallback, and cross-user isolation.
- **Containerized Staging (₹0):** `sewa-finance:phase5` built on `python:3.11-slim` (non-root `sewa` user) and verified live on `/v1/health`, `/v1/budget/current`, `/v1/recommendations/tomorrow`, `/v1/export?format=csv`, and `/v1/account`.
- **Firestore Security Rules:** [`firestore.rules`](../../firestore.rules) enforces deny-by-default, `isOwner(uid)` isolation, strict integer minor-unit/schema validation, and backend-only writes for `recommendations` and `audit_logs`.

---

## 4. Verified Portfolio / Resume Evidence (Only Measured Claims)

- Built **S.E.W.A. Finance**, a CPU-first, zero-cloud-spend personal finance engine in Python (`Decimal`/integer minor-unit accounting, SciPy `SLSQP` rolling optimizer with deterministic fallback, FastAPI + Docker, and Cloud Firestore security rules), verified by **32/32** automated unit and security tests.
- Benchmarked `HistGradientBoostingRegressor` quantile models (`q10`/`q50`/`q90`) on `2,556`-day MoneyData holdout (`n=161`), reducing MAE from `236.44` to **`186.17 GBP`** (`80.12%` interval coverage, `73.72 GBP` mean pinball loss) at **`9.481 ms` p95** CPU inference latency and **`1.59 MiB`** peak fit RAM.
- Delivered `< 25 ms` p95 local HTTP API latency (`24.63 ms` on `/v1/recommendations/tomorrow`) and `0` constraint violations across `P0`–`P3` allocation policies.

---

## 5. Honest Limitations & Future Work

1. **No India (`IN`) Daily Personal Transaction Ledger Yet:** Regional generalization (`RQ1`) requires an audited, consented India daily-ledger dataset before claiming `IN` ML accuracy. However, four Indian-context sources in [`data/manifests/sources.csv`](../../data/manifests/sources.csv) (`phonepe_pulse_india` and `india_upi_ecosystem_hf` under `CDLA-Permissive-2.0`, `mospi_hces_esankhyiki` `HCES 2023–24`, and `indian_upi_student_survey` `n=3,000` on UPI mental accounting) provide verified `context_only` justification for S.E.W.A. Finance's `INR` currency handling, Indian UPI/bill-pay category taxonomy, and deterministic daily spending-cap design. Meanwhile, `zenodo_digital_payments_17092322` was **rejected** by the data audit gate after raw inspection caught unmasked PII (`phone_number`, emails, names), demonstrating active privacy governance.
2. **Offline Replay ≠ Behavioral Savings:** Constraint feasibility in simulation does not prove real-world user savings improvement; a supervisor-approved human pilot is required for behavioral outcomes.
3. **Live Deployment:** Frontend is live on Firebase Hosting (`https://sewa-finance.web.app`) and backend API on Render (`https://sewa-finance.onrender.com`).
