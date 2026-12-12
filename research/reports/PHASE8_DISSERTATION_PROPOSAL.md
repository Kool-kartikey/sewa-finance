# Adaptive Personal Financial Intelligence Under Deterministic Safety Constraints: A Proposed M.Sc. Informatics Dissertation & Indian Student Diary Study

**Status:** **DRAFT FOR SUPERVISOR & ETHICS REVIEW** *(Not approved, not completed, and not published; no human participants have been recruited.)*  
**Candidate:** Kartikey Tiwari  
**Programme & Institution:** M.Sc. Informatics, Institute of Informatics and Communication (IIC), University of Delhi  
**Project Context:** S.E.W.A. Finance (`sewa-finance`)  
**Date:** 2026-12-12  

---

## Part I — Formal Dissertation Research Proposal Draft

### 1. Research Background
Personal financial management applications commonly display retrospective spending summaries or unconstrained expenditure forecasts, which can inadvertently normalize overspending or leave low- and irregular-income users exposed to end-of-month liquidity shortfalls. In India, rapid adoption of Unified Payments Interface (UPI) digital transactions has increased transaction frequency among young adults and students, yet open longitudinal transaction datasets and safety-constrained adaptive budgeting systems remain scarce. S.E.W.A. Finance separates a **deterministic financial safety core** (exact integer minor-unit arithmetic, essential-expense protection, 20% savings protection when feasible, and explicit infeasibility diagnostics) from **causal machine-learning forecasting** and **rolling-horizon constrained optimization**.

### 2. Problem Statement
Existing consumer budgeting tools either (a) enforce rigid static daily caps (`P0_equal`) that ignore predictable weekday/weekend or cycle-position spending variation, or (b) rely on unconstrained forecasts that can recommend unaffordable spending or violate essential/savings reserves. Furthermore, regional generalization claims are frequently made without separating household-level from individual-level targets or verifying multi-user out-of-sample uncertainty calibration.

### 3. Literature Review Plan
A systematic literature review (to be completed with supervisor guidance; novelty is not assumed prior to completion) will examine four intersecting threads using verified primary sources:
1. **Time-Series Forecasting & Conformal Uncertainty:** Causal lagged feature engineering and rolling-origin evaluation (Hyndman & Athanasopoulos, *Forecasting: Principles and Practice*, 3rd ed., https://otexts.com/fpp3/; scikit-learn lagged-feature pipelines, https://scikit-learn.org/stable/auto_examples/applications/plot_time_series_lagged_features.html), plus split-conformal quantile calibration for skewed daily expenditure series.
2. **Financial Diaries & Household Cash-Flow Volatility:** High-frequency diary methodology and cash-flow irregularites (Kenya Financial Diaries, FSD Kenya / DDD / BFA, https://doi.org/10.7910/DVN/JF8YST; South Africa Financial Diaries, SALDRU / DataFirst, `ZAF_2003_FDP_v01_M`; CGAP Smallholder Diaries, World Bank Microdata Library; IIM Bangalore Ramanagaram Financial Diaries working papers; BFA Global / FinMark Trust India Financial Diaries summaries).
3. **Indian Digital Payments & Consumption Context:** Macro/survey context from MoSPI Household Consumption Expenditure Survey (`HCES 2023-24`, `DDI-IND-MOSPI-NSS-HCES23-24`), PhonePe Pulse (`CDLA-Permissive-2.0`), and UPI student mental-accounting survey metadata (`https://doi.org/10.17632/drbwd3d4fz.1`, `CC BY 4.0`).
4. **Constrained Rolling-Horizon Budgeting:** Deterministic vs. convex quadratic programming (`SciPy` SLSQP) with lexicographic feasibility-first priorities.

### 4. Research Gap
Our Stage 8B dataset discovery audit ([PHASE8_DATASET_DISCOVERY.md](PHASE8_DATASET_DISCOVERY.md)) established that **no publicly downloadable, license-cleared, PII-free Indian individual daily personal financial ledger dataset** currently exists. Existing public benchmarks are either single-account (`moneydata_mendeley`, UK/GBP, `1` account), household-level non-Indian diaries (`kenya_financial_diaries`, `298` households, `KES`, research-only), or macro/cross-sectional aggregates. Consequently, there is a dual methodological gap: (1) evaluating uncertainty-calibrated adaptive caps under strict deterministic safety constraints, and (2) collecting ethically approved Indian longitudinal individual diary data to test whether adaptive caps improve real-world financial outcomes over static daily caps.

### 5. Research Objectives
1. **RO1 (Deterministic Safety & Integrity):** Maintain an exact minor-unit accounting engine with zero double-counting, explicit infeasibility diagnostics, safe CSV ingestion, and currency-isolated ledgers.
2. **RO2 (Causal Multi-Horizon Forecasting):** Evaluate `F0`–`F7` model families using strictly causal (`event_occurred_at`, `source_observed_at`, `ingested_at`, `corrected_at`) reconstruction and conformal uncertainty calibration (`F6_CQR`).
3. **RO3 (Constrained Rolling-Horizon Optimization):** Compare `P0`–`P3` policies under final-output anti-overspend bounds across liquidity, shock, and delayed-income stress scenarios.
4. **RO4 (Prospective Indian Student Study — Pending Approval):** Test whether adaptive spending caps (`P2`/`P3`) improve actual savings attainment and budget adherence compared with static daily caps (`P0`) among consenting Indian university students.

### 6. Hypotheses
- **H1 (Predictive Accuracy & Calibration):** Robust statistical (`F1_robust_median`) and quantile gradient boosting (`F2_hist_gbr`) models outperform naive (`F0`) baselines in MAE/MASE on causal single-account histories, and split-conformal CQR (`F6`) improves empirical 80% interval coverage over uncalibrated quantile models.
- **H2 (Regional & Granularity Caution):** Multi-user regional models (`F3`) do not automatically dominate robust personal baselines on heavy-tailed household diaries without explicit outlier/granularity handling, and provisional single-account thresholds (`10`/`60` rows) do not universally generalize.
- **H3 (Constraint Satisfaction vs. Behavioral Effect):** `P2`/`P3` optimizers maintain `0` accounting constraint violations across stress scenarios while adapting daily caps to predicted patterns, and *(pending prospective study)* consenting students assigned to `P3` adaptive caps will achieve higher or equal period-end savings-target attainment without sacrificing essential spending compared with `P0` static caps.

### 7. Mathematical Formulation
1. **Deterministic Safety Core (Minor Units):**
   - Protected savings target: $S = \lceil r_s \cdot I_0 \rceil$ (default $r_s = 0.20$).
   - Realized period balance: $B = O + A + R - E$; conservative resources: $L = \min(B, C)$.
   - Free flexible budget: $D = L - S - F - H - Q$ (with $P \subseteq C$ never double-counted).
   - Static equal cap (`P0`): $c_0 = \max(0, \lfloor D / N \rfloor)$ when $D \ge 0$ and $N > 0$, else $c_0 = 0$ with explicit shortfall $|D|$.
2. **Rolling-Horizon Optimizer (`P2`/`P3`):**
   - For remaining days $d \in \{1, \dots, N\}$, given bounded budget $D_{\text{eff}} = \max(0, D - B_{\text{unc}})$ (where $B_{\text{unc}} \le 0.25 D$ for `P3`) and anti-overspend ceiling $c_{\max} = \max(c_0, \text{round}(1.75 \cdot c_0))$:
     $$\min_{c_1, \dots, c_N} \sum_{d=1}^{N} (c_d - \tilde{t}_d)^2 + \lambda \sum_{d=2}^{N} (c_d - c_{d-1})^2 \quad \text{s.t. } 0 \le c_d \le c_{\max},\ \sum_{d=1}^{N} c_d \le D_{\text{eff}}.$$
   - Post-solve integer projection floors $c_d$ to minor units while strictly enforcing $0 \le c_d \le c_{\max}$ and $\sum c_d \le D_{\text{eff}}$, falling back to `P0` on solver failure.

### 8. Dataset Methodology
- **Offline Multi-User Benchmark (`kenya_financial_diaries`):** `298` households, `479,075` parsed rows (`KES`), research-only non-commercial terms (`doi:10.7910/DVN/JF8YST`), strictly offline in gitignored `data/raw/`.
- **Single-Account Retail Benchmark (`moneydata_mendeley`):** `1` UK/GBP account, `3,751` parsed rows (`CC BY 4.0`, `doi:10.17632/dnxtg6n4rv.1`).
- **Granularity Isolation:** `individual` and `household` targets are never pooled without explicit methodological justification. Active days without verified completeness are labeled `PARTIAL`; absent days are `MISSING` unless explicitly confirmed zero (`CONFIRMED_ZERO`).
- **Prospective Indian Data:** Pending IIC ethics and supervisor approval (Part II below).

### 9. Experimental Design
- **Temporal Splits:** Chronological `70% / 15% / 15%` (train / validation / untouched holdout) via `rolling_origin_cutoffs`.
- **Unseen-User Splits:** `70% / 15% / 15%` household-grouped splits on `kenya_financial_diaries` (`207 / 45 / 45` households) plus cold-start probes (`k = 10, 30, 60, 120` days).
- **Sensitivity & Ablation:** `0% / 20% / 40%` random observation dropout, scale-independent feature ablations, recursive horizons (`h = 1, 3, 7`), and 10 policy stress scenarios.

### 10. Evaluation Criteria
- **Forecasting:** MAE, MedianAE, RMSE, MASE, Forecast Bias, Pinball Loss (`q10`, `q50`, `q90`), Empirical 80% Coverage (`Cov80`), Mean 80% Width (`Width80`), and 95% percentile bootstrap CIs.
- **Efficiency:** Cold vs. warm p50/p95 inference latency, 8-thread concurrency burst, and `tracemalloc` peak memory.
- **Policy Simulation:** Constraint-violation count (`0` required), shortfall diagnostics, cap volatility, and fallback resilience.

### 11. Ethical Considerations
- **No Unapproved Human Data Collection:** Zero participant recruitment occurs prior to formal IIC / University of Delhi ethics and supervisor approval.
- **Non-Coercion & Privacy:** Voluntary adult (`>= 18`) participation; never tied to course grades, attendance, or union status. Explicit opt-in consent (`POST /v1/consent`), salted pseudonymous research IDs, local pattern-based PII minimization before upload (explicitly disclosed as non-complete anonymization), and full `DELETE /v1/account` erasure (including ML artifacts and audit logs).

### 12. Limitations
1. Current offline benchmarks lack Indian `INR`/UPI daily individual ledgers (`IN` remains `baseline_only` / `unsupported_ml`).
2. Kenya (`household`, `KES`) and MoneyData (`individual`, `GBP`) cannot be combined for unseen-region leave-one-region-out validation without confounding granularity and collection methodology.
3. Offline simulation proves accounting constraint satisfaction (`0` violations), **not** real-world human savings behavior change.

### 13. Proposed Contributions
1. A verified, open-source deterministic-plus-adaptive financial planning architecture with exact minor-unit safety invariants and currency-isolated ledgers.
2. A canonical multi-timestamp (`event_occurred_at`, `source_observed_at`, `ingested_at`, `corrected_at`) financial data adapter preventing historical CSV look-ahead or exclusion bugs.
3. Empirical multi-user evidence on `F0`–`F7` forecasting, CQR uncertainty calibration, and negative findings on naive residual personalization and provisional single-account thresholds.
4. A supervisor-ready Indian student longitudinal diary study protocol.

### 14. Reproducibility Strategy
Fixed random seed (`42`), versioned Git commits, pinned Python/Node dependencies, deterministic synthetic unit/security test suite (`81/81` passing), SHA-256 dataset manifest ([sources.csv](../../data/manifests/sources.csv)), and automated GitHub Actions CI ([ci.yml](../../.github/workflows/ci.yml)).

---

## Part II — Proposed Indian Student Financial Diary Study (For Supervisor & Ethics Approval)

**Status:** Proposed Study Protocol — **Pending IIC Supervisor & Institutional Ethics Approval**  
**Primary Research Question:** *Among consenting Indian university students using S.E.W.A. Finance, do adaptive constrained daily spending caps (`P3_uncertainty_opt`) improve period-end savings-target attainment and perceived budget feasibility compared with static equal daily caps (`P0_equal`), without reducing essential spending?*

### 1. Study Design & Randomization
- **Design:** `8`-week (two consecutive monthly budget periods) two-arm randomized controlled pilot (`1:1` user-level randomization):
  - **Control Arm (`P0_equal`):** Deterministic static daily discretionary cap (`floor(D / N)`) with full essential/obligation protection.
  - **Treatment Arm (`P3_uncertainty_opt`):** Adaptive rolling-horizon daily cap with bounded uncertainty buffer and `1.75 × equal_cap` anti-overspend ceiling.
- **Target Sample:** `N = 40–60` consenting adult university students (`>= 18` years) in India managing personal `INR` / UPI / cash budgets (final power calculation to be confirmed with supervisor).

### 2. Inclusion, Exclusion & Non-Coercion
- **Inclusion:** Age `>= 18`, active personal `INR` spending (UPI/cash/debit), willing to log daily transactions or import redacted CSV statements and confirm zero-spend days.
- **Non-Coercion:** Participation is strictly voluntary, ungraded, and independent of academic evaluation or student/union affiliation. Participants may withdraw and trigger `DELETE /v1/account` at any time without penalty.

### 3. Pre-Registered Outcomes
- **Primary Endpoint:** Period-end **eligible savings attainment** ($\min(S, \max(0, B - E_{\text{post}}))$ as a share of $S = \lceil 0.20 \cdot I_0 \rceil$, where feasible).
- **Safety Endpoints:** (a) Essential-expense coverage rate (`food_groceries`, `health_insurance`, `housing_utilities`), (b) frequency/magnitude of budget shortfalls, and (c) self-reported financial stress / usability (brief end-of-period questionnaire).
- **Data-Quality & Missingness Handling:** Track `COMPLETE` / `CONFIRMED_ZERO` vs. `PARTIAL` / `MISSING` days explicitly; report attrition and missingness sensitivity alongside intent-to-treat and per-protocol analyses.
