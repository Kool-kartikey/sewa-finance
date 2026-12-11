# S.E.W.A. FINANCE
## Master technical and research specification

Version 0.1 | 11 December 2026 | Draft for founder and supervisor review

**Owner:** Kartikey Tiwari  
**Context:** Project S.E.W.A.; M.Sc. Informatics, Institute of Informatics and Communication (IIC), University of Delhi.  
**Status:** Proposed research and engineering architecture; no trained model, approved dissertation, public deployment or measured accuracy is claimed.

## 1. Mission and scope

Build an adaptive personal finance planning engine that accepts daily income and spending, categorizes transactions, forecasts future needs and recommends a next-day spending cap that protects at least 20% of the user's initial declared monthly income when feasible. Start with India and an English/Hindi/Hinglish taxonomy; support other countries through configuration and explicitly validated regional models. The product must run independently of the founder's laptop and of Antigravity/Gemini at runtime.

Three deliverables: (1) a deployable SEWA product; (2) a demonstrable ML engineering portfolio with reproducible evidence; (3) a potential Semester III/IV dissertation subject to IIC supervisor and programme approval. Do not claim scientific novelty until the literature review is complete.

MVP: manual transaction entry and CSV import; daily ledger; monthly income target, opening available balance, savings goal and obligations; transparent daily flexible cap; essential-expense and shortfall warnings; editable categories; synthetic/demo mode; user export and deletion. Add learned forecasts only after validated baselines. Exclude bank credentials, automatic money movement, lending, investment recommendations, payment processing and bank scraping. The cap is a recommendation, not a restriction or guarantee.

## 2. Financial contract (authoritative)

Use local calendar days and explicit budget periods; preserve the timezone, currency and country selected by the user. Use integer minor currency units or exact Decimal arithmetic. Define a monthly initial declared income I0, actual earned income to date A, paid consumption/cash obligations E, explicit eligible refunds R, remaining obligations F, protected savings target S = ceil(0.20 * I0) (or a higher user-selected percentage). Round caps down to minor units. Transfers between owned accounts are neither income nor spending; savings transfers are a separate ledger event. Debt proceeds and opening balances are not earned income. Track credit purchases and repayments separately so they cannot count twice; for MVP, cash/debit transactions are supported directly, and credit liabilities must be entered as obligations. Treat refunds as linked reversals, not earned income. Track pending versus settled events, reversals and edits; reconcile against balance snapshots. Never silently substitute predicted income for received cash.

Define O as explicitly allocated opening **spendable** cash (default zero; not counted as earned income or current-month savings). Let C be the total available allocated cash now, including funds already earmarked for this month's savings, calculated from reconciled balances and excluding prior-month protected funds. Let B = O + A + R - E be the realized period resource balance, adjusted for verified non-expense cash outflows/liabilities as appropriate. Validate reconciliation with C; if mismatched, request correction and use conservative available funds rather than trusting the higher figure. Track a separately earmarked, actually available savings amount P, which is a subset of C; never add it twice. A transfer to a savings bucket changes allocation but not total C. Show current-month savings funded from eligible earned income separately from opening cash; do not imply that moving money between accounts constitutes new savings. Track S-P as the unfunded portion (floor zero). If the goal is infeasible, label it explicitly.

For the simple realized-income baseline, use conservative resources L = min(B,C). Reserve remaining confirmed obligations F, future variable essential needs H and emergency reserve Q (user configurable, nonnegative; default zero, clearly disclosed). Obligations and essentials must be disjoint to avoid double counting. Baseline free flexible budget D = L - S - F - H - Q, assuming P is included in L. If the data representation excludes P from available cash instead, subtract only max(0,S-P); never subtract S twice. For N remaining days after the current day, recommend max(0,floor(D/N)) when feasible and N>0. Also publish separately tomorrow's planned essential and fixed outflows and total recommended outflow; the displayed flexible cap is discretionary only. Where the user has not declared future variable essentials, ask for an estimate or mark the plan incomplete; do not call it safe on missing data. At the final day, close the period; tomorrow belongs to the new period and requires its own plan.

Example (all illustrative, no future income, 30-day month, end of day 10): I0=A=15000 INR; E=3500; S=3000; F=3000; H=2000; Q=0; O=R=0; C=B=11500. D=3500; N=20; flexible cap=175 INR/day. If H were zero, the cap would be 275 INR/day. Essential spending and obligations are excluded from this cap. An expense shock of 4000 makes D negative by 500, so cap=0 and the engine reports the shortfall rather than a successful savings plan.

Priority order: prevent negative cash/overdraft assumptions; protect essential needs and mandatory obligations; protect the savings target whenever feasible; allocate discretionary spending. Never recommend foregoing essential food, medical care or mandatory commitments to reach 20%. Infeasibility must show the exact estimated shortfall and which assumption caused it. Allow explicit emergency override and record the effect; do not move money automatically. Any savings target reduction requires an explicit user decision, not an automatic silent downgrade.

## 3. Rolling-horizon optimizer

At each as-of date, plan the remaining days and execute only the next recommendation. For each day d, let e[d] be essential needs, f[d] confirmed obligations, c[d] discretionary cap, a[d] confirmed future cash receipt (scenario only until settled), q[d] emergency reserve policy and p[d] protected savings allocation. Enforce cumulative cash feasibility at every date, nonnegative allocations and no borrowing assumption. In a conservative plan, use only realized funds; show a separately labeled conditional plan for confirmed scheduled future income, never treat it as spendable today. Tomorrow's cap must fit actual cash available after all reserves that must be funded before next receipt. Ensure aggregate discretionary allocations never exceed the remaining budget. Never count recurring payments both as forecast variable spend and confirmed obligations.

Start with equal allocation and a deterministic proportional needs-weight policy, reserving essentials first. Upgrade to a convex optimizer (SciPy/CVXPY) that minimizes weighted deviation from reasonable discretionary targets plus cap volatility and penalizes shortfalls. Use a lexicographic or staged approach: first solve necessary-expense feasibility, then savings feasibility, then discretionary allocation. If constraints are infeasible, return explicit shortfall diagnostics, not an invented feasible solution. If solver fails, use conservative deterministic fallback. Save constraints, forecast version and explanations for every recommendation. Recompute on each posted transaction, edit, obligation update and local-day rollover; do not retrain a large model on every event.

## 4. Global–Regional–Personal (GRP) forecasting architecture

- Global: shared features across qualifying users, with dimensionless amounts (e.g., spending divided by a known monthly income or lagged robust scale, with explicit zero/unknown fallback). Do not pool nominal INR/USD/EUR amounts as though equivalent. Transform forecasts back to native currency, avoid speculative exchange rates. Preserve original currency and auditable FX rates only when explicitly supporting multicurrency ledgers.
- Regional: versioned country configuration (country, currency, minor units, IANA timezone, locale, language, local category synonyms, holidays and income schedules). Region is user-selected, not inferred from identity. Support national/state/city metadata only where justified; no stereotyped defaults. Separate localization support from demonstrated regional forecasting skill. India initially; US next only when data supports it; other countries use baseline and labeled unsupported ML status until validated.
- Personal: per-user rolling statistics, recurring payments and residual calibration/shrinkage toward validated population models when appropriate. Select mixing weight via backtesting; do not assume fixed day thresholds imply accuracy. A user without usable history gets deterministic budgeting and declared-needs forecasts, not a fake ML score.
- Shared model, region-feature model, region-specific models and personalized variants are competing hypotheses, not automatic winners. Separate eligible user consent for shared training from consent for normal use. Keep personal inference data isolated.

Forecast flexible actual spending and variable essential needs separately; confirmed obligations are handled by rules. Predict next-day and remaining-period amounts; use direct multi-horizon forecasts where supported. Include nonnegative predictions, zero-spend days and uncertainty (quantile forecasts or residual-calibrated intervals). Handle quantile crossing and validate interval coverage by region. For a daily category with many zeros consider two-part occurrence/amount models only if they beat simple baselines. Avoid multiplying independent daily quantiles to claim a calibrated monthly interval; estimate correlated trajectories or calibrate cumulative forecasts separately.

## 5. Data architecture and taxonomy

Canonical tables (logical schema, storage adapter independent):

| Entity | Required fields |
|---|---|
| users | uid, country, locale, currency, timezone, preferences, consent version |
| budgets | uid, period_start/end, initial_declared_income_minor, opening_allocated_minor, savings_rate, emergency_reserve_minor, state_version |
| transactions | transaction_id, uid, effective_at, recorded_at, type, status, amount_minor, currency, category_id, optional subcategory/product, redacted description, linked_transfer/refund_id, source, essential_flag (user confirmed), idempotency_key |
| obligations | obligation_id, uid, due_date, amount_minor, currency, status, recurrence, linked_transaction_id |
| daily_features | uid/pseudonymous research ID, date, as_of, feature_version, observed_day_flag, lagged totals and calendar features |
| recommendations | uid, as_of, horizon, cap_minor, essential_minor, obligations_minor, savings_target, feasibility, uncertainty/status, model_version, rules_version, input_state_version, explanation_codes |
| research_consent | separate consent ID/version, scope, granted/withdrawn_at, retention policy |

Universal category IDs: food/groceries, transport, housing/utilities, education/work, health/insurance, shopping/leisure, debt obligations, family support/gifts, taxes/fees, other/unknown. Local subcategories map to universal parents (e.g., metro recharge; canteen; kirana; EMI). Payment method is separate from category. Products/descriptions are optional; classify descriptions with rules then TF-IDF/logistic regression with confidence and user correction; consider multilingual embeddings only after evidence. Essential status is user-controlled, not inferred solely from category. Store unknown rather than force labels. Use taxonomy versioning and preserve originals when mapping research sources.

## 6. Dataset acquisition and audit gate

Candidates (metadata inspected, raw records not downloaded in this specification):

| Source | Evidence / use | Limitation |
|---|---|---|
| MoneyData, Mendeley DOI 10.17632/dnxtg6n4rv.1 | >6500 anonymized transactions, seven years from July 2015, CC BY 4.0; first pipeline benchmark | Verify actual account/user count, country, currency, labels, missing dates; not proof of regional generalization |
| BFA India Financial Diaries / FinMark | Indian household context, Varanasi area | FinMark diary link redirects; raw data and permissions not verified |
| Atlanta Fed Survey and Diary of Consumer Payment Choice | Public transaction/day/person files; US taxonomy/context | Verify diary windows; short diaries cannot substitute for month-long individual history |
| MoSPI HCES/eSankhyiki | Indian consumption context and category mapping | Household survey/aggregate reference, not a daily personal ledger |
| Synthetic fixtures | Deterministic scenario generation and safety tests | Never report as real-world accuracy or effect |
| Future SEWA diaries | Consent-based individual longitudinal evaluation | Requires ethics/supervisor approval, participation and adequate sample |

For each source create a data card: citation, URL, retrieval date, version, checksum, license and permitted uses (research, commercial, redistribution separately), original schema, collection method, country/currency evidence, user/household count, date span per user, observation completeness, missing/zero ambiguity, category coverage, duplicates, refunds/transfers, income/obligations availability, potential PII and selection bias. Keep raw files immutable in access-controlled storage; do not commit raw personal data or credentials. If data is not accessible, record blocker; do not manufacture source rows. Normalize into a documented intermediate schema with mapping tests. Treat absent dates as zero only if complete observation is established; otherwise mark missing. Use a source-specific adapter and audit report before any training. A source may be accepted for one task but rejected for another.

Data selection weights (proposed): real behavior 20, chronology 20, user identifiers 15, income/expense coverage 15, geography 10, categories/descriptions 10, documented rights 10. License/privacy and actual task suitability are hard gates. Never infer geography solely from institution/publisher location. For a regional claim require multiple sufficiently observed users in each region, comparably defined targets, comparable test conditions and source confounding analysis. If only one source per country, disclose region-versus-source confounding. Do not turn short household diaries into synthetic month-long individual histories.

## 7. ML features and experiment design

At cutoff t (end of user's local day), features may use only events known by t, with both effective and recorded timestamps. Use lags 1, 7, 14, 28; shifted rolling means/medians/std; weekday; day of month; days to month end/payday; known future calendar events; historical category shares; current balance and obligations known at t. Fit transforms and category mappings on training data only where learned. Do not use actual future income, finalized monthly totals, future category values or future recommendation adherence as features. Distinguish late-recorded transactions from information available at prediction time.

Baselines: last observed day, same weekday last week, rolling median/mean, EWMA, simple calendar regression; compare ETS where feasible. ML candidates: sklearn gradient boosting/quantile regression and XGBoost, LightGBM optional. Use a fixed random seed and tuning budget, CPU profiling, early stopping when supported; use a documented dependency lock. No neural network requirement. Forecast artifacts carry schema/taxonomy/version hashes and data rights; load only trusted artifacts. Fit shared model offline; per-user lightweight adaptation online with validated fallback. Never deploy an unvalidated model just because it is more complex.

## 8. Dissertation protocol

Primary question: Does region-aware and personal adaptation improve out-of-sample flexible spending prediction versus global and simple baselines, and does a constrained recommendation policy improve financial outcomes versus equal allocation without sacrificing essential needs?

Research subquestions: (RQ1) predictive effect of regional features; (RQ2) cold-start and personalization effect; (RQ3) policy feasibility/shortfalls under changing income and expenditure; (RQ4) uncertainty calibration; (RQ5, secondary) CPU/RAM/latency trade-offs. Pre-register primary metrics, analysis plan and exclusions before final evaluation. Literature review must compare forecasting, personal budgeting, transfer/panel learning and rolling-horizon optimization; novelty not assumed. Suggested scope if data is scarce: India-first feasibility and predictive evaluation; cross-region comparison as exploratory or future work. Academic approval and permission to reuse pre-existing engineering work must be obtained separately.

Forecast comparison (same cutoffs, targets, features where appropriate): F0 naive/seasonal naive; F1 EWMA/calendar; F2 pooled boosting without region; F3 pooled + region; F4 separate region models; F5 F3/F4 + personal calibration. Test rolling origins with next-day and remaining-month horizon, tuning on validation folds, untouched final temporal holdout; additionally test held-out users and leave-one-region-out (if sufficient regions) separately. Use common chronological boundaries for panel data; prevent user leakage in unseen-user evaluation. Report per-user and per-region metrics, both macro and weighted aggregates, with denominators and cluster bootstrap confidence intervals when sample size permits. Report failures and exclusions. For sparse series avoid MAPE near zero; report MAE (native currency per region), normalized MAE or MASE where defined, RMSE, bias, quantile pinball loss and empirical interval coverage/width. Classification: macro F1 and per-category precision/recall; inspect confusion and abstentions. Efficiency: p50/p95 inference latency, training time, peak RAM, CPU and cost measured under recorded workload/environment.

Policy comparison separate from forecast ablation: P0 equal daily cap; P1 needs-weight allocation; P2 rolling optimizer; P3 uncertainty-aware optimizer. Use fixed scenarios or replay to evaluate accounting/constraint feasibility, not to claim behaviour change. Measure savings target feasibility, actual savings attainment, essential coverage, shortfall magnitude/frequency, cap volatility, adherence and burden separately. A prospective consent-based controlled pilot is needed to estimate behavioural effect; consider random assignment at user level, pre-defined endpoint (actual eligible monthly savings), essential safety outcomes, missingness and attrition, sample-size/power analysis with supervisor. No claim that historical forecasts alone prove users save more. Do not recruit before ethics and consent review; do not make participation contingent on union/student relationships. If pilot not approved, report simulation and observational limitations honestly.

## 9. API, user experience, and explainability

Proposed API (versioned /v1): GET /health (no private data); GET/PUT /budget/current; POST/GET /transactions; PATCH/DELETE /transactions/{id}; GET/POST /obligations; GET /recommendations/tomorrow; GET /forecasts; GET /export; DELETE /account; POST /consent. Verify ownership on every operation; uid derived from verified identity, not trusted client input. POST idempotency and atomic ledger updates; recommendation references exact state version. Use explicit error/status codes for insufficient data, infeasible goal, stale state, unsupported region, model fallback and invalid input. Return cap, currency, local date, planned essential/obligation outflows, savings target/funded estimate, shortfall, assumptions, forecast interval only if validated, model/rule version and plain-language explanation. UI separates actual spending, forecast spending and recommended allowance. Never label predicted spending as safe amount. Allow export, correction, deletion and visible consent controls; no shaming or manipulative nudges.

## 10. Security, privacy and deployment

Private GitHub repository first; existing SEWA applications remain untouched. Pure Python domain module; FastAPI adapter; React/TypeScript PWA; Firebase Auth, Firestore with deny-by-default client rules and per-user access checks, service-side verification and transactions. Inference API verifies Firebase ID tokens; do not treat an authenticated user as authorized for another user's data. Use least-privilege service accounts, Secret Manager, HTTPS, rate limits, scoped CORS, safe CSV import/export (formula injection defense), audit logs without transaction descriptions or balances, backup/restore and deletion workflow (including derived data and documented backups). No raw personal finance records in AI assistant prompts or telemetry. Encrypt in transit and at rest, minimize data, use pseudonymous research IDs and separate keys. Define retention and withdrawal effects, including model retraining policy, before research. Obtain applicable jurisdictional privacy/consumer-finance review before production; budgeting only, no regulated advice claims.

Deployment plan: local/temporary notebook for small public-data benchmarks; Docker reproducible runtime; remote Linux SSH VM only after resource audit and approval of cost. Antigravity SSH is a dev connection, not a hosting service. Cloud Run service (FastAPI) with CPU model artifacts from private versioned storage; Firebase Hosting frontend; Firestore/Auth; later Cloud Run Jobs for approved offline training. Co-locate services after reviewing data location and regional obligations. Start with minimum instances zero, conservative maximum instances/concurrency, request rate limits, quotas and billing alerts; verify current cost controls and pricing in account before creating resources. Alerts alone are not hard spend limits. No cloud signup/billing/deploy without owner approval; never assume Google AI trial gives Cloud credits. Remote access via SSH keys, least privilege, no open unrestricted SSH, stop/delete unused resources with approval. User devices need browser/internet, not Python/GPU/Antigravity. No Gemini API runtime dependency. Separate dev/staging/prod projects; rollback to prior model and deterministic rules if inference fails.

## 11. Repository and reproducibility

Suggested repo `sewa-finance` (new, private until approved):

```
sewa-finance/
  README.md
  AGENTS.md
  docs/{MASTER_SPECIFICATION,DECISIONS,RESEARCH_PROTOCOL}.md
  configs/regions/{IN,US,default}.yaml
  configs/taxonomy.yaml
  src/sewa_finance/{domain,ledger,budget,forecast,optimizer,categorize,api}/
  data/{README.md,manifests/}  # no raw data in git
  research/{notebooks,experiments,reports}/
  tests/{unit,integration,security,fixtures}/
  frontend/
  infra/
  pyproject.toml
  .gitignore
  .env.example
```

Record decision log, dependency versions, seeds, dataset hashes, fold definitions, code commit, model artifacts, evaluation scripts and results. Keep baseline and research code independent of UI. Add CI for unit/security/format checks; no credentials, private data or unlicensed artifacts in commits. Generate model cards and dataset cards. Use synthetic fixtures for automated tests. Add API contract and Docker when needed; do not create unused frameworks for appearance.

## 12. Phases, gates and acceptance tests

| Phase | Work | Gate |
|---|---|---|
| 0 | Spec, workspace audit, source manifest, data schema, decision log | Assumptions recorded; no cloud spend; candidate sources classified |
| 1 | Pure Python ledger and deterministic budget engine | Exact arithmetic, test fixtures, transparent feasibility; all safety tests pass |
| 2 | Dataset audit, EDA, taxonomy/categorization and baseline forecasting | Reproducible audit, leakage-free splits, baseline report |
| 3 | Boosting and GRP comparisons, uncertainty and personal adaptation | Held-out evaluation against baselines; no unsupported regional claims |
| 4 | Optimizer and API/UX integration | Constraint checks, explicit fallback, user isolation tests |
| 5 | Cloud staging and controlled product pilot | Cost/security review, load/latency measured, consent and deletion tested |
| 6 | Dissertation experiments, report, portfolio evidence | Supervisor approval, reproducible results and limitations; only verified resume metrics |

Required tests: no history, 28/29/30/31-day months, timezone rollover, zero/negative income rejected or handled explicitly, income delay, expense shock, zero remaining days, infeasible savings, essential-expense priority, partially funded reserve, already protected reserve not double counted, opening funds not new savings, refund reversal, transfer deduplication, concurrent duplicate requests, missing transaction day vs known zero, currency mismatch, rounding invariants, late entries and backdated edits, unsupported region, model outage, quantile ordering, cumulative cash constraints, user A unable to read/write user B data, CSV injection, account deletion. Property tests: no negative cap; sum of allocations <= feasible resources; protected amounts never counted twice; increased expense cannot raise otherwise identical deterministic baseline; no forecast can override rule limits; all money units exact.

Preliminary engineering targets (not achieved metrics): deterministic core tests 100% pass; zero cross-user access in security tests; evaluate predictive accuracy versus baseline rather than promise any percentage; provisional p95 API target <500 ms for warm single-user recommendation on documented CPU staging, subject to measurement; publish cold-start separately. If ML fails to beat baseline, retain baseline and report the negative finding. Do not tune after seeing final test results.

## 13. Decisions still requiring founder/supervisor approval

Product name/branding; exact savings definition for extra income and opening balance (default 20% of declared initial income, extra earned income available for planning, not changing target); essential versus discretionary treatment (default cap is discretionary and essential needs are shown separately); starting cash, debt, reserve and emergency rules; data rights and regional coverage; dissertation track, research design and consent; cloud budget, region and billing; production launch. No claim of verified global accuracy or actual savings improvement until experiments establish it.

## 14. Reference starting points (checked 11 December 2026)

1. Laramee, R. Bank Transactions Dataset, Mendeley Data V1 (2026). https://doi.org/10.17632/dnxtg6n4rv.1 ; MoneyVis paper: https://doi.org/10.2312/evs.20231052 .
2. BFA Global, India Financial Diaries: https://bfaglobal.com/our-work/india-financial-diaries/ ; FinMark historical portal https://finmark.org.za/data-portal/IND/financial-diaries (redirect observed; raw data not verified).
3. Federal Reserve Bank of Atlanta, Survey and Diary of Consumer Payment Choice: https://www.atlantafed.org/research-and-data/surveys/survey-and-diary-of-consumer-payment-choice .
4. MoSPI eSankhyiki, HCES catalogue: https://esankhyiki.mospi.gov.in/catalogue-main/catalogue?product=HCES .
5. Hyndman and Athanasopoulos, Forecasting: Principles and Practice, 3rd ed.: https://otexts.com/fpp3/ .
6. scikit-learn, Lagged features for time series forecasting: https://scikit-learn.org/stable/auto_examples/applications/plot_time_series_lagged_features.html .
7. Google Antigravity SSH documentation: https://antigravity.google/docs/ssh/ .
8. Google Cloud Run overview and pricing: https://docs.cloud.google.com/run/docs/overview/what-is-cloud-run ; https://cloud.google.com/run/pricing ; https://docs.cloud.google.com/run/docs/configuring/max-instances-limits .

These are starting references, not a completed systematic literature review. No raw datasets were inspected or models trained in preparing this specification. All thresholds and phase gates are proposed engineering choices, not results.
