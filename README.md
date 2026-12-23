---
title: SEWA Finance API
emoji: 💰
colorFrom: green
colorTo: blue
sdk: docker
app_port: 7860
---

# SEWA Finance

A CPU-first personal finance planning engine (India-first, multi-currency) that separates **deterministic financial safety** from **advisory machine learning**.

- **Web App:** https://sewa-finance.web.app (Firebase Hosting)
- **API Service:** https://sewa-finance.onrender.com (`/v1/health`)
- **Portfolio & Case Study:** https://kartikey-sewa.web.app/ · [Project S.E.W.A.](https://kartikey-sewa.web.app/sewa) · [Interactive Demo](https://kartikey-sewa.web.app/demos?lab=finance)
- **Research & Engineering Context:** Reproducible ML engineering portfolio and M.Sc. Informatics dissertation work at IIC, University of Delhi (subject to programme/supervisor approval).

---

## Core Design

1. **Deterministic Safety Engine (`src/sewa_finance/ledger/`, `src/sewa_finance/budget/`):**
   - Uses exact integer minor units (paise/cents) and `Decimal` arithmetic—never floating-point currency math.
   - Protects the user's savings target (default `ceil(20% × income)` when feasible), scheduled obligations, emergency reserve, and estimated future essentials before computing tomorrow's floored discretionary spending cap.
   - Never double-counts transfers, opening balances, or refunds, and explicitly flags `INCOMPLETE` or `INFEASIBLE` plans with exact shortfalls.

2. **Rolling-Horizon Optimizer (`src/sewa_finance/optimizer/`):**
   - Smooths daily discretionary allocations over the remaining period using SciPy `SLSQP` (`P0`–`P3` policies), strictly bounded by the deterministic safety cap with automatic fallback on solver failure.

3. **Advisory ML Forecaster (`src/sewa_finance/forecast/`):**
   - Builds leakage-free daily spending series and causal lagged/calendar features.
   - Uses `HistGradientBoostingRegressor` quantile models (`q10`, `q50`, `q90`) once sufficient history is available (`>= 10` causal training rows), falling back to an exponentially weighted moving average (`F1_ewma`) during cold start.
   - Forecasts are strictly advisory and never override the deterministic cap.

4. **API & Frontend (`src/sewa_finance/api/`, `web/`):**
   - FastAPI `/v1` service with Firebase/dev auth verification, per-user ownership checks, CSV formula-injection protection, and deny-by-default [`firestore.rules`](firestore.rules).
   - React + TypeScript + Vite frontend tailored for India (`INR`, `en-IN`) with Light/Dark/System themes, guided onboarding, and compliance/privacy controls.

---

## Datasets & Audit Governance

Every external dataset is tracked in [`data/manifests/sources.csv`](data/manifests/sources.csv) and screened through the data audit gate (`src/sewa_finance/data_audit/`) for licensing, PII, provenance, and task suitability:

| Dataset | Scope & License | Audit Decision | Role |
|---|---|---|---|
| `moneydata_mendeley` | UK/GBP retail account, 8,314 rows (2015–2022), `CC BY 4.0` | `approved_for_task` | Next-day spend forecasting benchmark (`186.17 GBP` MAE, `80.12%` Cov80 on `n=161` holdout, `< 10 ms` p95 CPU) |
| `phonepe_pulse_india` | India/INR UPI quarterly aggregates (2018–2024), `CDLA-Permissive-2.0` | `context_only` | Justifies Indian UPI/merchant/bill-pay category taxonomy |
| `india_upi_ecosystem_hf` | India/INR NPCI/PhonePe/RBI monthly series (2018–2025), `CDLA-Permissive-2.0` | `context_only` | Indian macro payment volume & seasonality reference |
| `mospi_hces_esankhyiki` | MoSPI HCES 2023–24 (`261,953` Indian households), public-use microdata | `context_only` | Indian household consumption & MPCE reference |
| `indian_upi_student_survey` | `n=3,000` Indian students on UPI & mental accounting, `CC BY 4.0` | `blocked_unverified` (metadata verified) | Behavioral context for daily caps (raw download Cloudflare-gated) |
| `zenodo_digital_payments_17092322` | 15,060 digital payment rows (`IDR`), `CC BY 4.0` | `rejected` | Blocked by audit gate after raw inspection found unmasked PII |

---

## Local Development & Verification

```bash
# Run backend unit & security tests (62 tests)
python -m unittest discover -s tests -q

# Build frontend
npm --prefix web install
npm --prefix web run build

# Run local API server (dev auth mode)
uvicorn sewa_finance.api.fastapi_app:create_app --factory --port 8000
```

---

## Repository Structure

```text
sewa-finance/
  .github/workflows/    # Automated CI for backend tests and frontend build
  src/sewa_finance/     # Domain, ledger, budget, optimizer, forecast, data_audit, API
  web/                  # React + Vite + TypeScript frontend (Firebase Hosting)
  tests/                # Unit, security, and fixture tests
  research/             # Benchmark scripts and Phase 2 / 3 / 6 reports
  configs/              # Region configs (IN, US, default) and category taxonomy
  data/manifests/       # Audited dataset manifest (sources.csv)
  docs/                 # Master specification, decisions, research protocol
  firestore.rules       # Deny-by-default Firestore security rules
  Dockerfile            # Container build for Render / local staging
```

## Governing Rules

See [`AGENTS.md`](AGENTS.md) for permanent financial-safety, privacy, and research-integrity rules, and [`docs/MASTER_SPECIFICATION.md`](docs/MASTER_SPECIFICATION.md) for the full system specification.
