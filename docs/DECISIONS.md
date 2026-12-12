# S.E.W.A. Finance — Decision Log & Provisional Accounting Contract

**Status:** Phase 0 Draft (Pending Founder/Supervisor Confirmation)  
**Last Updated:** 2026-12-11

## 1. Provisional Accounting Contract (Phase 0 Default)

Until explicitly overridden by the founder, the deterministic engine will enforce the following reversible defaults derived from [`docs/MASTER_SPECIFICATION.md`](MASTER_SPECIFICATION.md) Section 2:

1. **Exact Units & Rounding:**
   - All monetary amounts stored and computed in integer minor units (e.g., `INR` paise = `1/100` rupee; `USD` cents = `1/100` dollar) or exact `Decimal`.
   - Protected savings target: `S = ceil(savings_rate * I0)` where default `savings_rate = 0.20`.
   - Daily discretionary cap: `cap = max(0, floor(D / N))` when `N > 0` and feasible.
2. **Opening Spendable Cash (`O`) & Reconciled Cash (`C`):**
   - `O` defaults to `0`. It is neither earned income nor current-month savings.
   - `C` is total available allocated cash now (from reconciled balances, including funds earmarked for this month's savings `P`, excluding prior-month protected funds).
   - Realized period balance: `B = O + A + R - E` (adjusted for verified non-expense outflows/liabilities).
   - Conservative resources: `L = min(B, C)`. If `B != C`, flag reconciliation mismatch and use `min(B, C)`.
3. **Protected Reserves (`P`) & No Double-Counting:**
   - `P` is the subset of `C` already earmarked for this month's savings.
   - Transfers between owned accounts or to a savings bucket do not change `C` and are neither income nor spending.
   - Unfunded savings portion: `max(0, S - P)`.
   - Baseline free flexible budget (when `P` is included in `L`): `D = L - S - F - H - Q`. (If a representation excludes `P` from `L`, subtract only `max(0, S - P)`.)
4. **Essential vs. Discretionary & Priority Order:**
   - `F`: remaining confirmed obligations; `H`: future variable essential needs; `Q`: user-configurable emergency reserve (default `0`, nonnegative). `F` and `H` must be disjoint.
   - Priority order: (1) prevent negative cash/overdraft, (2) protect `F` and `H`, (3) protect `S` when feasible, (4) allocate discretionary `D`.
   - If `H` is undeclared/missing, mark the plan `incomplete` rather than `safe`.
   - On the final day (`N = 0`), close the period; tomorrow belongs to the next period.
5. **Income Delay & Infeasibility:**
   - Never substitute predicted or expected future income for settled cash `A`/`C`. Conditional plans with scheduled future income must be labeled separately.
   - If `D < 0`, `cap = 0`, status is `infeasible`, and the engine reports the exact shortfall `|D|` and its driving components (`S`, `F`, `H`, `Q`, or expense shock). Any reduction of `S` requires explicit user action.

## 2. Worked INR Example (from Spec Section 2)

Scenario: 30-day month, end of day 10 (`N = 20` remaining days), no future income, `O = 0`, `R = 0`, `Q = 0`:
- `I0 = 15,000.00 INR` (`1,500,000` paise), `A = 15,000.00 INR`
- `E = 3,500.00 INR` (`350,000` paise)
- `S = ceil(0.20 * 15,000) = 3,000.00 INR` (`300,000` paise)
- `F = 3,000.00 INR` (`300,000` paise)
- `H = 2,000.00 INR` (`200,000` paise)
- `B = O + A + R - E = 0 + 15,000 + 0 - 3,500 = 11,500.00 INR`; `C = 11,500.00 INR` -> `L = min(B, C) = 11,500.00 INR`
- **Baseline:** `D = 11,500 - 3,000 - 3,000 - 2,000 - 0 = 3,500.00 INR` -> `cap = floor(3,500 / 20) = 175.00 INR/day` (`17,500` paise/day).
- **If `H = 0`:** `D = 5,500.00 INR` -> `cap = floor(5,500 / 20) = 275.00 INR/day`.
- **Expense shock of `4,000.00 INR`:** `E` increases by `4,000`, so `B = C = L = 7,500.00 INR`, `D = 7,500 - 3,000 - 3,000 - 2,000 = -500.00 INR`. Engine sets `cap = 0` and reports `shortfall = 500.00 INR` (infeasible savings/plan).

## 3. Decisions Requiring Founder / Supervisor Confirmation

| ID | Topic | Proposed Default | Needs Confirmation |
|---|---|---|---|
| DEC-01 | Product branding & repo name | `S.E.W.A. Finance` / `sewa-finance` | **Confirmed (2026-12-11)** |
| DEC-02 | Extra earned income (`A > I0`) | Target `S` stays `ceil(0.20 * I0)`; extra income increases `L` adaptively | **Confirmed (2026-12-11)** — engine must handle variable/extra income robustly |
| DEC-03 | Opening balance (`O`) in `S` | `O` is spendable cash, never counted as current-month savings | **Confirmed (2026-12-11)** |
| DEC-04 | Undeclared `H` (future essentials) | Mark plan `incomplete` / prompt user; never label `safe` | **Confirmed (2026-12-11)** |
| DEC-05 | Credit card / BNPL in MVP | Cash/debit direct; credit liabilities entered as `obligations` | **Confirmed (2026-12-11)** |
| DEC-06 | Dataset & regional scope | India-first; US/other only after validated data audit | **Confirmed (2026-12-11)** |
| DEC-07 | Dedicated Git repo isolation | Workspace `SEWA FINANCE` currently inherits parent `C:\Users\atiwa\.git` | **Confirmed (2026-12-11)** — `git init` run in workspace |

## 4. Phase 1 Test Matrix (Deterministic Core & Section 12 Adversarial Cases)

All tests will use synthetic fixtures in `tests/fixtures/` and run via `pytest` without external network/ML dependencies:

| Test ID | Scenario / Adversarial Case | Expected Engine Behavior |
|---|---|---|
| T-01 | Worked INR example (baseline, `H=0`, `4,000` shock) | Exact `175`, `275`, and `0` (`shortfall=500`) INR/day |
| T-02 | No history / cold start | Deterministic cap from declared `I0, O, F, H, Q`; no fake ML score |
| T-03 | 28 / 29 (leap) / 30 / 31-day months & timezone rollover | Exact local calendar day count `N`; period closes at `N=0` |
| T-04 | Zero or negative income (`I0 <= 0`, `A < 0`) | Explicit validation error or explicit infeasible state; never negative cap |
| T-05 | Income delay (expected income not yet settled) | Conservative plan uses `min(B, C)` only; conditional plan labeled separately |
| T-06 | Essential-expense priority & infeasible savings | `F` and `H` protected before `S`; shortfall and cause reported explicitly |
| T-07 | Partially funded & already protected reserve (`P`) | `P` not double-counted; unfunded savings tracked as `max(0, S - P)` |
| T-08 | Opening funds (`O`) not counted as new savings | `O` increases `B` but current-month earned savings excludes `O` |
| T-09 | Refund reversal (`R`) & transfer deduplication | Linked refund reverses spend; owned-account transfer leaves `C` and `A` unchanged |
| T-10 | Balance reconciliation mismatch (`B != C`) | Flags mismatch; uses conservative `min(B, C)` |
| T-11 | Late entries, backdated edits & idempotency | Recomputes deterministically; duplicate `idempotency_key` does not double-apply |
| T-12 | Currency mismatch & unsupported region | Explicit error on currency mismatch; unsupported region labeled baseline-only |
| T-13 | Rounding & property invariants | `cap >= 0`, `sum(allocations) <= L`, no double-counting, monotonicity wrt expense |

## 5. Phase 7 Security & Hardening Decisions (2026-12-12)

| ID | Topic | Decision | Status |
|---|---|---|---|
| SEC-01 | Production container defaults | `Dockerfile` defaults to `SEWA_ENV=production`, `SEWA_AUTH_MODE=firebase`, `SEWA_STORAGE_MODE=firestore`; startup fails closed if auth/storage env or Firebase credentials are missing. | **Implemented (Priority 0)** |
| SEC-02 | Revoked token & rate limits | `FirebaseTokenVerifier` passes `check_revoked=True`; FastAPI adapter enforces `SlidingWindowRateLimiter` (`SEWA_RATE_LIMIT_PER_MIN`, default `120`) and rejects malformed/non-object JSON with `400`. | **Implemented (Priority 0)** |
| SEC-03 | Atomic idempotency & deletion | `SewaApiService` serializes per-`uid` requests via `RLock`; `create_transaction_atomic` enforces idempotent deduplication (`200`) and payload-mismatch conflict rejection (`409`); `DELETE /v1/account` purges all subcollections including `audit_logs` and `idempotency` without leaving post-delete orphan records. | **Implemented (Priority 0)** |
| OPT-01 | Causal forecast-to-optimizer bridge | `forecast_horizon_profile` rolls out `flexible_spend_minor` only (never essentials/obligations), requires `>= 3` positive discretionary days (`INSUFFICIENT_DISCRETIONARY_HISTORY` fallback otherwise), and passes `build_safe_target_profile` (`<= 1.75 × equal_cap`, total `<= free_budget`) plus bounded `P3` uncertainty buffer (`<= 25%` of `free_budget`) into `optimize_rolling_horizon`. | **Implemented (Priority 1)** |
| ML-01 | Versioned artifact cache & cross-period history | `ForecastModelStore` (`lifecycle.py`) separates training from inference via SHA-256 data-fingerprinted artifacts (memory + optional `joblib` disk cache + background retrain), purged on `DELETE /v1/account`. `_build_ledger_series` retains cross-period transactions while `Ledger.summarize` stays period-scoped; `POST /v1/days/confirm-zero` separates confirmed zero-spend days from missing days. | **Implemented (Priority 2)** |
| ACC-01 | Linked refunds, 20% savings policy & reconciliation | `Ledger.summarize` requires a valid settled `EXPENSE` `linked_ref_id` for `REFUND`s and caps cumulative eligible refunds at the original expense amount. `BudgetPeriod` enforces `savings_rate >= 0.20` unless `savings_rate_override_confirmed=True`. Added `_require_strict_int`, `PATCH /v1/obligations/{id}`, and `POST /v1/reconcile`. | **Implemented (Priority 3)** |
| REG-01 | Region configs & Hindi/Hinglish categorization | `resolve_region_config` (`domain/regions.py`) loads `configs/regions/*.yaml` (`IN`, `US`, `default`) and labels unknown regions `unsupported_ml`. `RuleCategorizer` preserves Devanagari (`\u0900-\u097F`) + ASCII for English/Hindi/Hinglish, abstains on ambiguity, and persists user overrides in `SewaRepository`. | **Implemented (Priority 4)** |

## 6. Phase 8 Stage 8A Decisions — Financial Integrity, Currency Migration & Security (2026-12-12)

| ID | Topic | Decision | Status |
|---|---|---|---|
| CSV-01 | Safe CSV classification & preview | Generic credits (`Cr`/positive deposits without unambiguous earned-income markers) are classified as `unknown` (`requires_confirmation=True`), never silently committed as `income`. RFC 4180 multiline parsing, regional date validation (`DMY`/`MDY`/`ISO`), currency/minor-unit validation, preview-before-commit (`/v1/transactions/import/preview` & `/commit`), and per-day-tuple deduplication (`seq`) preserve same-day identical transactions while deduplicating overlapping/reordered statements. Pattern-based PII redaction is explicitly labeled as identifier minimization, not complete anonymization. | **Implemented & Verified** |
| MIG-01 | Currency-specific ledgers & migration | `PUT /v1/profile` rejects unconfirmed currency switches (`409 currency_migration_required`) when budgets or transactions exist in another currency. Confirmed migration (`confirm_currency_migration=true`) preserves historical budgets, transactions, obligations, and snapshots in their original currency without silent conversion/reinterpretation, switches the active currency ledger, and scopes `ForecastModelStore` artifacts by `(uid, currency, target_field)`. | **Implemented & Verified** |
| DEL-01 | Deletion race & session invalidation | `ForecastModelStore.invalidate` increments per-`uid` `deletion_epoch`, cancels pending futures, sets cancel events for running fits, deletes all hashed and legacy `.joblib` disk files, and writes a non-PII `.tombstones/{uid_hash}.json` marker so in-flight background jobs and peer instances cannot recreate deleted artifacts. `DELETE /v1/account` records deletion epoch, calls `revoke_user`, and non-onboarding endpoints (`GET /v1/profile`, `POST /v1/consent`, `POST /v1/days/confirm-zero`, `POST /v1/categorize/overrides`) no longer auto-create or resurrect deleted user records. | **Implemented & Verified** |
| SEC-04 | Firestore write lock & async isolation | `firestore.rules` locks all user collections (`users`, `budget_periods`, `transactions`, `obligations`, `consents`) to `allow write: if false;` so clients cannot bypass FastAPI/Ledger validation. `fastapi_app.py` offloads blocking `svc.handle` calls to a bounded `ThreadPoolExecutor` (`SEWA_MAX_WORKERS=8`, `SEWA_MAX_CONCURRENT_REQUESTS=32`), caps request body size at `1 MiB` (`413`), and bounds `SlidingWindowRateLimiter` key memory via LRU eviction. | **Implemented & Verified** |
