# S.E.W.A. Finance — Research & Dissertation Protocol

**Status:** Active Research & Engineering Protocol (Phases 0–7 Implemented; Human Study Pending IIC Supervisor & Ethics Approval)  
**Scope:** Reproducible offline benchmarks completed on `moneydata_mendeley` (`CC BY 4.0`) and synthetic policy scenarios; prospective human study requires formal ethics approval before data collection.

## 1. Research Questions

- **Primary Question:** Does region-aware and personal adaptation improve out-of-sample flexible spending prediction versus global and simple baselines, and does a constrained recommendation policy improve financial outcomes versus equal allocation without sacrificing essential needs?
- **RQ1:** Predictive effect of regional features (pooled vs. region-feature vs. region-specific models).
- **RQ2:** Cold-start and personalization effect (population shrinkage / residual calibration).
- **RQ3:** Policy feasibility and shortfalls under changing income and expenditure.
- **RQ4:** Uncertainty calibration (empirical interval coverage and pinball loss).
- **RQ5 (Secondary):** CPU, RAM, and inference latency trade-offs.

## 2. Leakage-Free Evaluation & Baselines

- **Temporal Cutoff:** Features at cutoff `t` (end of user's local day) may use only events with `effective_at <= t` and `recorded_at <= t`. No future income, finalized monthly totals, or future adherence may leak.
- **Forecast Comparison:** `F0` naive/seasonal naive, `F1` EWMA/calendar, `F2` pooled boosting without region, `F3` pooled + region, `F4` separate region models, `F5` `F3`/`F4` + personal calibration.
- **Metrics:** MAE (native currency), normalized MAE / MASE, RMSE, bias, quantile pinball loss, empirical interval coverage/width (avoid MAPE near zero). Classification: macro F1, per-category precision/recall, abstention rate. Efficiency: p50/p95 latency, training time, peak RAM.
- **Policy Comparison (Separate from Forecast Ablation):** `P0` equal daily cap, `P1` needs-weight allocation, `P2` rolling optimizer, `P3` uncertainty-aware optimizer. Replay/simulation evaluates constraint feasibility only—never claim behavioural change from historical replay alone.

## 3. Dataset Audit Gate & Ethics

- Every candidate source must pass a data card audit (license, permitted use, PII, observation completeness, missing vs. zero ambiguity, user count, date span) before training.
- Any prospective human pilot requires formal ethics, consent, and supervisor approval; participation must never be contingent on union or student relationships.

## 4. Phase Gates (0–6)

| Phase | Scope | Gate Criteria |
|---|---|---|
| 0 | Spec, workspace audit, source manifest, accounting contract, decision log | Assumptions recorded; zero cloud spend; candidate sources classified |
| 1 | Pure-Python domain, ledger, and deterministic budget engine | Exact arithmetic, synthetic fixtures, 100% safety/property tests pass |
| 2 | Dataset audit, EDA, taxonomy/categorization, baseline forecasting | Reproducible audit cards, leakage-free splits, baseline report |
| 3 | Boosting, GRP comparisons, uncertainty, personal adaptation | Held-out evaluation vs. baselines; no unsupported regional claims |
| 4 | Rolling-horizon optimizer and FastAPI/UX integration | Constraint checks, deterministic fallback, user isolation tests |
| 5 | Cloud staging and controlled pilot (if approved) | Cost/security review, measured p95 latency, consent & deletion tested |
| 6 | Dissertation experiments, report, portfolio evidence | Supervisor approval, reproducible results, verified metrics only |
| 7 | Integration, hardening & reproducibility | Fail-closed prod security, ML→optimizer bridge, model cache, adversarial accounting, CI, study protocol |

## 5. Chronological & Unseen-User Validation Protocols

1. **Single-Account Chronological Validation (Active):**
   - Strictly causal temporal splits (`70%` train / `15%` validation / `15%` untouched holdout) using `rolling_origin_cutoffs` (`min_history >= 28` days), where features at day `t` only observe `effective_at <= t` and `recorded_at <= t`.
   - Always report MAE, RMSE, Bias (`predicted - actual`), 80% empirical coverage (`Cov80`), mean 80% interval width (`Width`), and quantile pinball loss (`PB10`, `PB50`, `PB90`).
2. **Multi-User Unseen-User + Chronological Validation (Required Before Claiming `IN` / `US` Generalization):**
   - When an audited multi-user longitudinal dataset becomes available, evaluate using **Group-Temporal Splits**: hold out `>= 20%` of **unseen users** (`GroupKFold` by `uid`) *and* enforce chronological cutoffs within seen-user adaptation folds (`F5` / CQR).
   - Never pool nominal currencies (`INR`, `USD`, `GBP`); normalize by user scale only for cross-user pooling and evaluate in native minor units.

## 6. Proposed Consent-Based User-Study Protocol (For IIC Supervisor & Ethics Review)

1. **Objective & Separation from Simulation:**
   - Offline replay verifies **constraint satisfaction** (`0` violations) and **forecast accuracy**, NOT behavioural savings improvement. A prospective pilot is required to test whether `P2`/`P3` recommendations help consenting participants stay within discretionary limits better than `P0` equal caps.
2. **Eligibility, Non-Coercion & Informed Consent:**
   - Voluntary adult participants (`>= 18` years); participation must never affect academic grading, union membership, or access to basic budgeting tools.
   - Explicit opt-in via `POST /v1/consent` (`consent_version`, `research_sharing_granted`), revocable at any time without penalty.
3. **Privacy, Data Minimization & Deletion:**
   - Replace `uid` with a salted pseudonymous research ID; strip free-text merchant descriptions, emails, and raw balances from research exports and AI prompts.
   - Honour `DELETE /v1/account` for complete purge of user records, audit logs, and cached ML artifacts (`ForecastModelStore.invalidate`).
4. **Study Design & Primary Endpoints:**
   - 4–8 week randomized or stepped-wedge comparison (`P0_equal` control vs `P3_uncertainty_opt` treatment) with pre-registered primary outcomes: (a) period-end savings-target attainment (`>= 20%` where feasible), (b) essential-expense protection rate, and (c) participant-reported usability and stress.
