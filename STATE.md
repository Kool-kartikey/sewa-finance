# S.E.W.A. Finance — State Checkpoint (2026-12-12)

- **Workspace & Git:** `c:\Users\atiwa\Downloads\SEWA FINANCE` (`master` -> `origin/main` at `1679002`; **₹0** spend).
- **Live URLs:** Frontend `https://sewa-finance.web.app` (Firebase Hosting, deployed); Backend `https://sewa-finance.onrender.com` (Render Docker, auto-deploying from `origin/main`).
- **ML & Budget Fixes (Done):** Added `Opening Cash Balance` & `Estimated Future Essentials` to `BudgetForm.tsx` (fixes `₹0` `INCOMPLETE`/`INFEASIBLE` cap); wired `forecast_next_day` (`F2_hist_gbr_quantile` with `q10`/`q50`/`q90` + `F1_ewma` cold-start fallback) and full period `observed_dates` in `/v1/forecasts`.
- **Datasets & Audit Gate:** `moneydata_mendeley` (`CC BY 4.0`, UK/GBP) remains sole daily-ledger training set; added Indian-context `context_only` benchmarks (`phonepe_pulse_india`, `india_upi_ecosystem_hf`, `indian_upi_student_survey`, `mospi_hces_esankhyiki` `HCES 2023-24`); rejected `zenodo_digital_payments_17092322` (`PII_OR_ETHICS_NOT_CLEARED`).
- **Verification:** `python -m unittest discover -s tests -q` -> **40/40 passed**; `npm.cmd run build --prefix web` -> **passed** (`dist/`).
- **Open TODOs:** Commit/push `STATE.md`, `sources.csv`, `PHASE2_DATA_AUDIT.md`, `PHASE6_DISSERTATION_REPORT.md` to `origin/main`; verify live `CapHero` & `/v1/forecasts` on `https://sewa-finance.web.app`.
