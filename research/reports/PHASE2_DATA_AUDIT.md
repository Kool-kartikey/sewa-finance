# Phase 2 Dataset Audit & Baseline Readiness Report

**Date:** 2026-12-11  
**Status:** Audit Gate Active (No raw external datasets downloaded or trained on yet)

## 1. Candidate Source Audit Status

| Source ID | Gate Decision | Key Reasons / Blockers |
|---|---|---|
| `moneydata_mendeley` | `approved_for_task` (single-account UK/GBP benchmark only) | Downloaded & inspected (`507,389` bytes, SHA-256 `716eaf9ad4a3cf60dc9c9c8a20ed9a917c545a1b5f139f40ed91d2104faa3ff7`, `CC BY 4.0`). **8,314 rows**, `2015-07-27` to `2022-07-25` (`1,008` unique dates), **1 UK/GBP retail account**. Limitations: single-user (no multi-user GRP/India claims), `1,771` blank categories, Excel float noise in `Balance`. |
| `bfa_india_diaries` | `blocked_unverified` | FinMark portal redirects; raw data, schema, and license unverified |
| `atlanta_fed_sdcpc` | `blocked_unverified` | Short multi-day diary window; raw files and terms not yet inspected |
| `mospi_hces_esankhyiki` | `context_only` | Household consumption survey / aggregate tables; not a daily personal ledger |

## 2. Phase 2 Pipeline Verification Scope

- Rule-based English/Hindi/Hinglish categorizer (`RuleCategorizer`) with user overrides, `other_unknown` abstention, and CSV formula-injection neutralization (`sanitize_csv_cell`) is implemented and unit-tested.
- Leakage-free daily series builder (`build_daily_series` enforcing `recorded_at <= cutoff` and distinguishing missing days from known zero-spend days), rolling-origin splitter, and `F0` (`NaiveLastObserved`, `SeasonalNaiveWeekday`) / `F1` (`EwmaBaseline`) forecasters with quantile-crossing repair are implemented and verified on synthetic fixtures.
- **Important:** Synthetic fixture checks verify code correctness only and are **not** real-world predictive accuracy evidence.
