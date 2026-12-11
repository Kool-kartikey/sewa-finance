# Phase 2 Dataset Audit & Baseline Readiness Report

**Date:** 2026-12-11  
**Status:** Audit Gate Active (No raw external datasets downloaded or trained on yet)

## 1. Candidate Source Audit Status

| Source ID | Gate Decision | Key Reasons / Blockers |
|---|---|---|
| `moneydata_mendeley` | `approved_for_task` (single-account UK/GBP benchmark only) | Downloaded & inspected (`507,389` bytes, SHA-256 `716eaf9ad4a3cf60dc9c9c8a20ed9a917c545a1b5f139f40ed91d2104faa3ff7`, `CC BY 4.0`). **8,314 rows**, `2015-07-27` to `2022-07-25` (`1,008` unique dates), **1 UK/GBP retail account**. Limitations: single-user (no multi-user GRP/India claims), `1,771` blank categories, Excel float noise in `Balance`. |
| `bfa_india_diaries` | `blocked_unverified` | FinMark portal redirects; raw data, schema, and license unverified |
| `atlanta_fed_sdcpc` | `blocked_unverified` | Short multi-day diary window; raw files and terms not yet inspected |
| `mospi_hces_esankhyiki` | `context_only` | `DDI-IND-MOSPI-NSS-HCES23-24` (`261,953` Indian households); household consumption survey / aggregate MPCE tables, registration-gated; not a daily personal ledger |
| `phonepe_pulse_india` | `context_only` | Downloaded & inspected (`india_2024_q4.json`, `703` bytes, SHA-256 `ab9ffae8fd6a0dcb585b43737b3500e96214889725dfdce0e3a4d6e1329827e7`, `CDLA-Permissive-2.0`). Official India UPI quarterly aggregates (`Merchant payments`, `P2P`, `Recharge & bill payments`, `Financial Services`), zero PII; justifies `IN` category taxonomy & INR scale |
| `india_upi_ecosystem_hf` | `context_only` | Downloaded & inspected (`npci_monthly_volumes.parquet`, `9,968` bytes, SHA-256 `436660921a2db91cb51555d74554cf9152ab29846726ad6383913302b64d5f1f`, `CDLA-Permissive-2.0`). Monthly NPCI/PhonePe/RBI aggregates (2018–2025), zero PII; not individual daily ledgers |
| `indian_upi_student_survey` | `blocked_unverified` (`context_only` metadata) | Mendeley `10.17632/drbwd3d4fz.1` (`CC BY 4.0`, `n=3,000` Indian students on UPI & mental accounting); raw CSV download gated by Cloudflare challenge (not bypassed) |
| `zenodo_digital_payments_17092322` | `rejected` (`PII_OR_ETHICS_NOT_CLEARED`) | Zenodo `10.5281/zenodo.17092322` (`CC BY 4.0`, `15,060` rows, SHA-256 `35e3d50ed11a410bd509e722dec4e652ff5a3e15dab02468b8cf27dcad4c2c01`). **Rejected by audit gate** after raw inspection found unmasked PII (`phone_number`, personal emails, full names) and Indonesian `IDR` currency; local copy deleted |

## 2. Phase 2 Pipeline Verification Scope

- Rule-based English/Hindi/Hinglish categorizer (`RuleCategorizer`) with user overrides, `other_unknown` abstention, and CSV formula-injection neutralization (`sanitize_csv_cell`) is implemented and unit-tested.
- Leakage-free daily series builder (`build_daily_series` enforcing `recorded_at <= cutoff` and distinguishing missing days from known zero-spend days), rolling-origin splitter, and `F0` (`NaiveLastObserved`, `SeasonalNaiveWeekday`) / `F1` (`EwmaBaseline`) forecasters with quantile-crossing repair are implemented and verified on synthetic fixtures.
- **Important:** Synthetic fixture checks verify code correctness only and are **not** real-world predictive accuracy evidence.
