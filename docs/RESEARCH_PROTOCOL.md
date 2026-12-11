# S.E.W.A. Finance — Research & Dissertation Protocol

**Status:** Draft for IIC Supervisor & Programme Review  
**Scope:** Proposed methodology only; no experiments run, no literature review completed, no novelty claimed.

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
