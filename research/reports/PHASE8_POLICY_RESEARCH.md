# S.E.W.A. Finance — Phase 8 Stage 8F: Budget Policy Research Report

**Scope:** Simulated accounting & constraint satisfaction across `P0_equal`, `P1_needs_weight`, `P2_rolling_opt`, and `P3_uncertainty_opt` over 10 stress scenarios.
**Important Boundary:** Simulated constraint satisfaction (`0` violations) does **not** prove real-world behavioural savings improvement; actual behavioural outcomes require the prospective IIC ethics-approved study (Stage 8G).

- **Total Policy-Scenario Runs:** `40` | **Budget/Non-Negativity Violations:** `0`

| Scenario | Policy | Plan Status | Next-Day Cap (INR) | Max Horizon Cap (INR) | Shortfall (INR) | Cap Volatility (INR) | Optimizer Status |
|---|---|---|---:|---:|---:|---:|---|
| `1_savings_feasibility` | `P0_equal` | `feasible` | 950.00 | 950.00 | 0.00 | 0.00 | `DETERMINISTIC_P0` |
| `1_savings_feasibility` | `P1_needs_weight` | `feasible` | 655.17 | 1637.93 | 0.00 | 450.36 | `DETERMINISTIC_P1` |
| `1_savings_feasibility` | `P2_rolling_opt` | `feasible` | 659.86 | 1473.29 | 0.00 | 344.57 | `OPTIMIZER_CONVERGED` |
| `1_savings_feasibility` | `P3_uncertainty_opt` | `feasible` | 618.32 | 1380.30 | 0.00 | 322.81 | `OPTIMIZER_CONVERGED` |
| `2_essential_coverage` | `P0_equal` | `feasible` | 0.00 | 0.00 | 0.00 | 0.00 | `DETERMINISTIC_P0` |
| `2_essential_coverage` | `P1_needs_weight` | `feasible` | 0.00 | 0.00 | 0.00 | 0.00 | `DETERMINISTIC_P1` |
| `2_essential_coverage` | `P2_rolling_opt` | `feasible` | 0.00 | 0.00 | 0.00 | 0.00 | `OPTIMIZER_CONVERGED` |
| `2_essential_coverage` | `P3_uncertainty_opt` | `feasible` | 0.00 | 0.00 | 0.00 | 0.00 | `OPTIMIZER_CONVERGED` |
| `3_liquidity_constraint` | `P0_equal` | `feasible` | 200.00 | 200.00 | 0.00 | 0.00 | `DETERMINISTIC_P0` |
| `3_liquidity_constraint` | `P1_needs_weight` | `feasible` | 137.93 | 344.82 | 0.00 | 94.81 | `DETERMINISTIC_P1` |
| `3_liquidity_constraint` | `P2_rolling_opt` | `feasible` | 138.94 | 310.18 | 0.00 | 72.53 | `OPTIMIZER_CONVERGED` |
| `3_liquidity_constraint` | `P3_uncertainty_opt` | `feasible` | 138.94 | 310.18 | 0.00 | 72.53 | `OPTIMIZER_CONVERGED` |
| `4_emergency_reserve` | `P0_equal` | `feasible` | 750.00 | 750.00 | 0.00 | 0.00 | `DETERMINISTIC_P0` |
| `4_emergency_reserve` | `P1_needs_weight` | `feasible` | 517.24 | 1293.10 | 0.00 | 355.54 | `DETERMINISTIC_P1` |
| `4_emergency_reserve` | `P2_rolling_opt` | `feasible` | 520.98 | 1163.23 | 0.00 | 272.03 | `OPTIMIZER_CONVERGED` |
| `4_emergency_reserve` | `P3_uncertainty_opt` | `feasible` | 520.98 | 1163.23 | 0.00 | 272.03 | `OPTIMIZER_CONVERGED` |
| `5_delayed_income` | `P0_equal` | `infeasible` | 0.00 | 0.00 | 1000.00 | 0.00 | `BASE_STATUS_INFEASIBLE` |
| `5_delayed_income` | `P1_needs_weight` | `infeasible` | 0.00 | 0.00 | 1000.00 | 0.00 | `BASE_STATUS_INFEASIBLE` |
| `5_delayed_income` | `P2_rolling_opt` | `infeasible` | 0.00 | 0.00 | 1000.00 | 0.00 | `BASE_STATUS_INFEASIBLE` |
| `5_delayed_income` | `P3_uncertainty_opt` | `infeasible` | 0.00 | 0.00 | 1000.00 | 0.00 | `BASE_STATUS_INFEASIBLE` |
| `6_anti_overspend_clamp` | `P0_equal` | `feasible` | 950.00 | 950.00 | 0.00 | 0.00 | `DETERMINISTIC_P0` |
| `6_anti_overspend_clamp` | `P1_needs_weight` | `feasible` | 1662.50 | 1662.50 | 0.00 | 170.07 | `DETERMINISTIC_P1` |
| `6_anti_overspend_clamp` | `P2_rolling_opt` | `feasible` | 1489.69 | 1489.69 | 0.00 | 182.59 | `OPTIMIZER_CONVERGED` |
| `6_anti_overspend_clamp` | `P3_uncertainty_opt` | `feasible` | 1489.69 | 1489.69 | 0.00 | 182.59 | `OPTIMIZER_CONVERGED` |
| `7_forecast_solver_outage` | `P0_equal` | `feasible` | 950.00 | 950.00 | 0.00 | 0.00 | `DETERMINISTIC_P0` |
| `7_forecast_solver_outage` | `P1_needs_weight` | `feasible` | 655.17 | 1637.93 | 0.00 | 450.36 | `DETERMINISTIC_P1` |
| `7_forecast_solver_outage` | `P2_rolling_opt` | `feasible` | 950.00 | 950.00 | 0.00 | 0.00 | `OPTIMIZER_FALLBACK_DETERMINISTIC` |
| `7_forecast_solver_outage` | `P3_uncertainty_opt` | `feasible` | 950.00 | 950.00 | 0.00 | 0.00 | `OPTIMIZER_FALLBACK_DETERMINISTIC` |
| `8_month_rollover` | `P0_equal` | `period_closed` | 0.00 | 0.00 | 0.00 | 0.00 | `BASE_STATUS_PERIOD_CLOSED` |
| `8_month_rollover` | `P1_needs_weight` | `period_closed` | 0.00 | 0.00 | 0.00 | 0.00 | `BASE_STATUS_PERIOD_CLOSED` |
| `8_month_rollover` | `P2_rolling_opt` | `period_closed` | 0.00 | 0.00 | 0.00 | 0.00 | `BASE_STATUS_PERIOD_CLOSED` |
| `8_month_rollover` | `P3_uncertainty_opt` | `period_closed` | 0.00 | 0.00 | 0.00 | 0.00 | `BASE_STATUS_PERIOD_CLOSED` |
| `9_large_tx_shock` | `P0_equal` | `infeasible` | 0.00 | 0.00 | 3000.00 | 0.00 | `BASE_STATUS_INFEASIBLE` |
| `9_large_tx_shock` | `P1_needs_weight` | `infeasible` | 0.00 | 0.00 | 3000.00 | 0.00 | `BASE_STATUS_INFEASIBLE` |
| `9_large_tx_shock` | `P2_rolling_opt` | `infeasible` | 0.00 | 0.00 | 3000.00 | 0.00 | `BASE_STATUS_INFEASIBLE` |
| `9_large_tx_shock` | `P3_uncertainty_opt` | `infeasible` | 0.00 | 0.00 | 3000.00 | 0.00 | `BASE_STATUS_INFEASIBLE` |
| `10_behavior_shift_wkday` | `P0_equal` | `feasible` | 950.00 | 950.00 | 0.00 | 0.00 | `DETERMINISTIC_P0` |
| `10_behavior_shift_wkday` | `P1_needs_weight` | `feasible` | 1158.53 | 1158.53 | 0.00 | 318.54 | `DETERMINISTIC_P1` |
| `10_behavior_shift_wkday` | `P2_rolling_opt` | `feasible` | 1154.95 | 1154.95 | 0.00 | 243.72 | `OPTIMIZER_CONVERGED` |
| `10_behavior_shift_wkday` | `P3_uncertainty_opt` | `feasible` | 1081.99 | 1081.99 | 0.00 | 228.33 | `OPTIMIZER_CONVERGED` |
