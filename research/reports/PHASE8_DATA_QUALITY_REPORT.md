# S.E.W.A. Finance — Phase 8 Stage 8C: Canonical Data-Quality Report

**Generated from actual local raw archives via `FinancialDataAdapter` implementations.**

## Summary Matrix

| Source ID | Granularity | Region / Currency | Entities | Raw Rows | Parsed Rows | Skipped | Unknown Type | Correction Events | Date Span | Median Span (days) | Partial Days | Missing Days |
|---|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|
| `moneydata_mendeley` | `individual` | `GB` / `GBP` | 1 | 8314 | 3751 | 4563 | 0 | 0 | `2015-07-27` to `2022-07-25` | 2556 | 1008 | 1548 |
| `kenya_financial_diaries` | `household` | `KE` / `KES` | 298 | 483949 | 479075 | 4874 | 10569 | 10396 | `2012-08-01` to `2013-12-31` | 390 | 85174 | 31882 |

## moneydata_mendeley

- **Entity Granularity:** `individual` (`1` entities)
- **Region / Currency:** `GB` / `GBP`
- **Daily Observation States:** Complete `0`, Partial `1008`, Confirmed Zero `0`, Missing `1548`, Unknown `0`
- **Transaction Types:** `{'savings_transfer': 711, 'expense': 2797, 'income': 226, 'transfer': 17}`
- **Global Categories:** `{'other_unknown': 1724, 'food_groceries': 584, 'shopping_leisure': 1086, 'transport': 153, 'housing_utilities': 188, 'health_insurance': 14, 'debt_obligations': 2}`
- **Methodological Notes:**
  - Single anonymized UK/GBP retail account (cannot support multi-user or India claims).
  - Active transaction days are marked PARTIAL; absent days are marked MISSING (absent != confirmed zero).
  - ~1,771 rows lack raw category labels and map to other_unknown.

## kenya_financial_diaries

- **Entity Granularity:** `household` (`298` entities)
- **Region / Currency:** `KE` / `KES`
- **Daily Observation States:** Complete `0`, Partial `85174`, Confirmed Zero `0`, Missing `31882`, Unknown `0`
- **Transaction Types:** `{'transfer': 36104, 'savings_transfer': 13394, 'expense': 322886, 'unknown': 10569, 'income': 75609, 'debt_proceed': 20513}`
- **Global Categories:** `{'other_unknown': 68523, 'housing_utilities': 71334, 'education_work': 100362, 'food_groceries': 163401, 'debt_obligations': 20116, 'family_support_gifts': 29401, 'transport': 23549, 'health_insurance': 2389}`
- **Methodological Notes:**
  - Household-level diary observations (298 households, KES), not individual urban bank ledgers.
  - Active transaction days are marked PARTIAL; unobserved days inside observation windows are marked MISSING rather than CONFIRMED_ZERO.
  - user_confirmed_essential is None because dataset lacks user-confirmed essential flags.
  - 06=Cleaning interview rows carry corrected_at timestamps for post-hoc enumerator corrections.
