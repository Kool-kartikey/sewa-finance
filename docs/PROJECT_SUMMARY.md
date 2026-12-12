# S.E.W.A. Finance — Engineering & Research Work Summary

**Date:** 2026-12-12  
**Live Frontend:** https://sewa-finance.web.app (Firebase Hosting)  
**Live Backend API:** https://sewa-finance.onrender.com (Render Docker)  
**Repository:** https://github.com/Kool-kartikey/sewa-finance (`origin/main` at `774248f`)  
**Total Cloud / API Spend:** ₹0

---

## 1. Initial Diagnosis & Root-Cause Fixes (`1679002`)

1. **Resolved the `₹0` Safe Cap & `₹0` Advisory Forecast:**
   - **Root causes identified:** `BudgetForm.tsx` omitted `future_variable_essentials_minor` (causing `PlanStatus.INCOMPLETE` → `₹0`) and hardcoded `opening_allocated_minor: 0` (causing `realized_balance_minor = 0` → `PlanStatus.INFEASIBLE` → `₹0`), while `_get_forecasts` passed `observed_dates={as_of_date}` and always used `EwmaBaselineForecaster`.
   - **Fixes:** Added **Opening Cash Balance** and **Estimated Future Essentials** inputs in [`web/src/components/BudgetForm.tsx`](../web/src/components/BudgetForm.tsx), expanded `GET /v1/budget/current` in [`src/sewa_finance/api/service.py`](../src/sewa_finance/api/service.py), fixed `observed_dates` to include historical period transactions, and wired `forecast_next_day` (`F2_hist_gbr_quantile` with `q10`/`q50`/`q90` uncertainty range + `F1_ewma` cold-start fallback).

---

## 2. Dataset Audit & Indian-Context Grounding (`2afbd5e`, `2170067`)

All candidate sources are governed by [`data/manifests/sources.csv`](../data/manifests/sources.csv) and [`src/sewa_finance/data_audit/audit.py`](../src/sewa_finance/data_audit/audit.py):

| Source ID | Scope & License | Gate Decision | Purpose & Honest Scope |
|---|---|---|---|
| `moneydata_mendeley` | UK/GBP retail account, 8,314 rows (2015–2022), `CC BY 4.0` | `approved_for_task` | Sole daily-ledger ML forecasting benchmark |
| `phonepe_pulse_india` | India/INR UPI quarterly aggregates (2018–2024), `CDLA-Permissive-2.0` | `context_only` | Justifies Indian UPI/merchant/bill-pay category taxonomy |
| `india_upi_ecosystem_hf` | India/INR NPCI/PhonePe/RBI monthly aggregates (2018–2025), `CDLA-Permissive-2.0` | `context_only` | Indian macro payment volume & seasonality context |
| `mospi_hces_esankhyiki` | MoSPI HCES 2023–24 (`261,953` Indian households), public-use microdata | `context_only` | Indian household consumption & MPCE reference |
| `indian_upi_student_survey` | `n=3,000` Indian university students on UPI & mental accounting, `CC BY 4.0` | `blocked_unverified` (metadata verified) | Behavioral justification for daily caps (raw CSV Cloudflare-gated) |
| `zenodo_digital_payments_17092322` | 15,060 rows (`IDR`), `CC BY 4.0` | `rejected` | Rejected by audit gate after raw inspection found unmasked PII (`phone_number`, emails, names) |

Also updated [`README.md`](../README.md) with live URLs, architecture, dataset table, and local setup instructions.

---

## 3. Phase 7 Hardening, Integration & Reproducibility (`a72d8e1`)

### Priority 0 — Production Security
- **Fail-closed container & runtime configuration:** [`Dockerfile`](../Dockerfile) defaults to `SEWA_ENV=production`, `SEWA_AUTH_MODE=firebase`, and `SEWA_STORAGE_MODE=firestore`. [`fastapi_app.py`](../src/sewa_finance/api/fastapi_app.py) fails closed on missing/dev auth or in-memory storage in production and validates `SEWA_ENV`.
- **Token revocation, rate limits & malformed JSON:** `FirebaseTokenVerifier` enforces `check_revoked=True`; added thread-safe `SlidingWindowRateLimiter` (`429` + `Retry-After`); malformed/non-object JSON returns `400`.
- **Atomic idempotency, concurrency & account deletion:** Added per-`uid` `RLock` in `SewaApiService`, `create_transaction_atomic` across `InMemorySewaRepository` and `FirestoreSewaRepository` (`201` created, `200` deduplicated, `409` payload mismatch), synced [`firestore.rules`](../firestore.rules) (`savings_transfer`, `debt_proceed`, server-only `idempotency`), and ensured `DELETE /v1/account` purges all collections including `audit_logs` and ML artifacts with zero orphan records.

### Priority 1 — ML Connected to Rolling-Horizon Optimizer
- **Multi-day causal profile:** Added `forecast_horizon_profile` in [`boosting.py`](../src/sewa_finance/forecast/boosting.py) operating strictly on `flexible_spend_minor` (never essentials/obligations), using adaptive `min_samples_leaf`, `F1_ewma_seasonal_blend` on short series, and an `INSUFFICIENT_DISCRETIONARY_HISTORY` gate when `< 3` positive discretionary days exist.
- **Anti-overspend calibration:** Added `build_safe_target_profile` (`<= 1.75 × equal_cap`, total `<= free_flexible_budget_minor`) and `compute_bounded_uncertainty_buffer` (`<= 25%` of `free_flexible_budget_minor`) in [`rolling.py`](../src/sewa_finance/optimizer/rolling.py).
- **Measured `P0`–`P3` behavior ([`run_phase7_p1_forecast_optimizer_eval.py`](../research/experiments/run_phase7_p1_forecast_optimizer_eval.py)):**
  - `WeekendHeavy_9k` vs `WeekdayHeavy_9k` (identical `21,000 INR` remaining balance): `P0_equal` gives `1100.00 INR` to both, whereas `P2`/`P3` differentiate Saturday caps (`1100.00` / `1055.06 INR` vs `817.37 INR`) with `0` constraint violations.

### Priority 2 — Predictive Model Lifecycle & Bias Investigation
- **Training/inference separation:** Added [`lifecycle.py`](../src/sewa_finance/forecast/lifecycle.py) (`ForecastModelStore` with SHA-256 data-fingerprinted artifacts, optional `joblib` disk cache, and background `ThreadPoolExecutor` retraining). Warm cached inference runs in **`14.519 ms` p50 / `19.788 ms` p95** vs **`739.52 ms`** cold fit+predict.
- **Cross-period history & zero-spend confirmation:** `_build_ledger_series` retains transactions across monthly budget rollovers while keeping `Ledger.summarize` period-scoped; added `POST /v1/days/confirm-zero` to separate confirmed `₹0` days from missing days.
- **MoneyData bias & CQR analysis ([`run_phase7_p2_lifecycle_benchmark.py`](../research/experiments/run_phase7_p2_lifecycle_benchmark.py)):**
  - Explained `-161.77 GBP` negative bias in `F2_hist_gbr_quantile(q50)` via heavy right-skewness (`holdout mean = 210.06 GBP` vs `median = 58.18 GBP`, `p90 = 522.60 GBP`).
  - Verified `F2_CQR_conformal(val_80)` improved 80% coverage to **`81.37%`** and lowered Mean Pinball Loss to **`72.46`**, whereas naive `F5_personal_residual_shift` degraded coverage to `52.80%`.
  - Learning curve established `n_train >= 10` for MAE gains (`200.71 GBP`) and `n_train >= 60` for stable 80% interval coverage (`89.44%`).

### Priority 3 — Financial Accounting Integrity
- **Linked-refund & anti-excess cap:** [`ledger/engine.py`](../src/sewa_finance/ledger/engine.py) requires `REFUND`s to reference a settled period `EXPENSE` via `linked_ref_id` and caps cumulative refunds at the original expense amount.
- **Savings policy & strict validation:** `BudgetPeriod` enforces `savings_rate >= 0.20` unless `savings_rate_override_confirmed=True`; `_require_strict_int` rejects `bool`/`float`/string coercion in API inputs; added `PATCH /v1/obligations/{id}` and `POST /v1/reconcile`.
- **Adversarial coverage:** Added 9 adversarial test suites in [`test_accounting_adversarial.py`](../tests/unit/test_accounting_adversarial.py) covering all 12 edge-case categories.

### Priority 4 — Regional & Categorization Intelligence
- **Region config loader:** Added [`domain/regions.py`](../src/sewa_finance/domain/regions.py) loading [`configs/regions/`](../configs/regions/) (`IN`, `US`, `default`), `GET/PUT /v1/profile`, `REGIONAL_SUBCATEGORIES`, and explicit `unsupported_ml` / `baseline_only` labeling.
- **English / Hindi / Hinglish categorization:** Updated [`categorize/rules.py`](../src/sewa_finance/categorize/rules.py) to preserve Devanagari (`\u0900-\u097F`), wired `RuleCategorizer` into `POST /v1/transactions` (`category_id="auto"`), added `POST /v1/categorize/suggest` & `overrides`, and persisted category corrections on `PATCH /v1/transactions/{id}`.

### Priority 5 — Research Reproducibility
- Added [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) (Python `3.11`/`3.12` backend tests + Node `24` frontend build).
- Updated [`docs/RESEARCH_PROTOCOL.md`](RESEARCH_PROTOCOL.md) with chronological + unseen-user (`GroupKFold`) validation rules and a consent-based human study protocol for IIC supervisor/ethics review.
- Synchronized [`research/reports/PHASE6_DISSERTATION_REPORT.md`](../research/reports/PHASE6_DISSERTATION_REPORT.md) with exact environment/hardware versions, full holdout metrics, negative findings, and **`62/62`** passing backend tests.

---

## 4. Full Frontend UI Integration (`774248f`)

- **PII-safe CSV statement importer:** [`web/src/csvImport.ts`](../web/src/csvImport.ts) strips UPI VPAs, emails, phone/reference numbers, and formula characters locally in-browser before importing transactions with deterministic `idempotency_key`s.
- **Interactive Ledger & Reconciliation:** [`web/src/components/LedgerPanel.tsx`](../web/src/components/LedgerPanel.tsx) now exposes **Import CSV**, **Confirm 0 Spend**, **Suggest** category (with abstention & regional hints), inline category correction dropdowns, **Paid / Cancel** buttons on pending obligations, and **Cash Reconciliation**.
- **Region Switcher & Cap Telemetry:** [`web/src/components/CustomizeDialog.tsx`](../web/src/components/CustomizeDialog.tsx), [`web/src/components/CapHero.tsx`](../web/src/components/CapHero.tsx), and [`web/src/App.tsx`](../web/src/App.tsx) expose `IN`/`US`/`GB` region switching, `region_support_status`, and forecast/fallback telemetry.

---

## 5. Latest Verification Status

- **Backend unit & security suite:** `python -m unittest discover -s tests -q` → **62/62 passed** (`0` failures, `0` skipped).
- **Frontend production build:** `npm.cmd run build --prefix web` (`tsc -b && vite build`) → **passed** (`dist/` built in `5.57s`).
- **Live deployments:** Firebase Hosting (`https://sewa-finance.web.app`) and Render (`https://sewa-finance.onrender.com/v1/health` → `200 OK`).
