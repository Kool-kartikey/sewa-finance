"""Phase 8 Stage 8F: Budget Policy Stress Benchmark (P0-P3 across 10 scenarios).

Strictly distinguishes:
- Predicted spending (advisory ML output)
- Recommended spending (constraint-enforced P0-P3 cap)
- Actual spending (settled ledger transactions)
And reports simulated constraint satisfaction separately from real-world behavioral outcomes.
"""

from __future__ import annotations

import statistics
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from sewa_finance.domain.models import (
    BalanceSnapshot,
    BudgetPeriod,
    Obligation,
    ObligationStatus,
    PlanStatus,
    Transaction,
    TransactionStatus,
    TransactionType,
    UserProfile,
)
from sewa_finance.ledger.engine import Ledger
from sewa_finance.optimizer.rolling import (
    OptimizerPolicy,
    compute_bounded_uncertainty_buffer,
    optimize_rolling_horizon,
)

IST = ZoneInfo("Asia/Kolkata")
USER = UserProfile(uid="p8f_user", country="IN", locale="en-IN", currency="INR", timezone="Asia/Kolkata")


def _base_period(
    income: int = 3000000,
    opening: int = 3000000,
    essentials: int = 500000,
    reserve: int = 0,
) -> BudgetPeriod:
    return BudgetPeriod(
        uid="p8f_user",
        period_start=date(2026, 11, 1),
        period_end=date(2026, 11, 30),
        initial_declared_income_minor=income,
        currency="INR",
        opening_allocated_minor=opening,
        savings_rate=Decimal("0.20"),
        emergency_reserve_minor=reserve,
        future_variable_essentials_minor=essentials,
    )


def _run_scenario(
    name: str,
    period: BudgetPeriod,
    as_of: datetime,
    txs: list[Transaction] | None = None,
    obs: list[Obligation] | None = None,
    snap: BalanceSnapshot | None = None,
    raw_predicted_profile: list[int] | None = None,
    uncertainty_spread: int = 0,
    force_solver_failure: bool = False,
) -> list[dict[str, object]]:
    ledger = Ledger(USER, period)
    for t in txs or []:
        ledger.add_transaction(t)
    for o in obs or []:
        ledger.add_obligation(o)
    summary = ledger.summarize(as_of, snapshot=snap)

    rows: list[dict[str, object]] = []
    for pol in (
        OptimizerPolicy.P0_EQUAL,
        OptimizerPolicy.P1_NEEDS_WEIGHT,
        OptimizerPolicy.P2_ROLLING_OPT,
        OptimizerPolicy.P3_UNCERTAINTY_OPT,
    ):
        buf = (
            compute_bounded_uncertainty_buffer(uncertainty_spread, max(0, summary.reconciled_cash_minor))
            if pol == OptimizerPolicy.P3_UNCERTAINTY_OPT
            else 0
        )
        res = optimize_rolling_horizon(
            USER,
            period,
            summary,
            policy=pol,
            target_profile_minor=raw_predicted_profile,
            uncertainty_buffer_minor=buf,
            force_solver_failure=force_solver_failure and pol in {OptimizerPolicy.P2_ROLLING_OPT, OptimizerPolicy.P3_UNCERTAINTY_OPT},
        )
        caps = res.daily_caps_minor
        free_b = res.recommendation.free_flexible_budget_minor
        max_cap = max(caps) if caps else 0
        # Anti-overspend & budget invariant checks
        cap_sum_ok = sum(caps) <= max(0, free_b)
        nonneg_ok = all(c >= 0 for c in caps)
        vol_std = statistics.pstdev(caps) if len(caps) > 1 else 0.0
        rows.append(
            {
                "scenario": name,
                "policy": pol.value,
                "status": res.recommendation.status.value,
                "next_cap_inr": res.next_day_cap_minor / 100.0,
                "max_cap_inr": max_cap / 100.0,
                "shortfall_inr": res.recommendation.shortfall_minor / 100.0,
                "cap_sum_ok": cap_sum_ok,
                "nonneg_ok": nonneg_ok,
                "vol_inr": vol_std / 100.0,
                "opt_status": res.optimizer_status,
            }
        )
    return rows


def main() -> None:
    as_of_d10 = datetime(2026, 11, 10, 20, 0, tzinfo=IST)
    rem_20 = 20
    weekend_profile = [25000 if (date(2026, 11, 11 + i).weekday() >= 5) else 10000 for i in range(rem_20)]
    irresponsible_profile = [500000 if i == 0 else 50000 for i in range(rem_20)]  # 5,000 INR/day spike

    all_rows: list[dict[str, object]] = []

    # 1. Savings feasibility (standard)
    all_rows.extend(_run_scenario("1_savings_feasibility", _base_period(), as_of_d10, raw_predicted_profile=weekend_profile, uncertainty_spread=120000))

    # 2. Essential-expense coverage (essentials + obligations consume all free budget)
    all_rows.extend(
        _run_scenario(
            "2_essential_coverage",
            _base_period(income=1500000, opening=1500000, essentials=700000),
            as_of_d10,
            obs=[Obligation("ob1", "p8f_user", date(2026, 11, 20), 500000, "INR")],
        )
    )

    # 3. Liquidity constraint (reconciled cash C < realized balance B)
    all_rows.extend(
        _run_scenario(
            "3_liquidity_constraint",
            _base_period(),
            as_of_d10,
            snap=BalanceSnapshot("p8f_user", as_of_d10, total_allocated_cash_minor=1500000, earmarked_savings_minor=0, currency="INR"),
            raw_predicted_profile=weekend_profile,
        )
    )

    # 4. Emergency spending reserve (Q > 0)
    all_rows.extend(_run_scenario("4_emergency_reserve", _base_period(reserve=400000), as_of_d10, raw_predicted_profile=weekend_profile))

    # 5. Delayed income (pending income not spendable)
    all_rows.extend(
        _run_scenario(
            "5_delayed_income",
            _base_period(opening=1000000),
            as_of_d10,
            txs=[Transaction("t_pend", "p8f_user", as_of_d10, as_of_d10, TransactionType.INCOME, TransactionStatus.PENDING, 2000000, "INR")],
        )
    )

    # 6. Excessive / irresponsible historical forecast (must be clamped by 1.75x anti-overspend bound)
    all_rows.extend(_run_scenario("6_anti_overspend_clamp", _base_period(), as_of_d10, raw_predicted_profile=irresponsible_profile))

    # 7. Forecast / solver outage fallback
    all_rows.extend(_run_scenario("7_forecast_solver_outage", _base_period(), as_of_d10, raw_predicted_profile=weekend_profile, force_solver_failure=True))

    # 8. Month rollover (final day N = 0 -> PERIOD_CLOSED)
    all_rows.extend(_run_scenario("8_month_rollover", _base_period(), datetime(2026, 11, 30, 20, 0, tzinfo=IST)))

    # 9. Large transaction shock -> INFEASIBLE + exact shortfall
    all_rows.extend(
        _run_scenario(
            "9_large_tx_shock",
            _base_period(),
            as_of_d10,
            txs=[Transaction("t_shock", "p8f_user", as_of_d10, as_of_d10, TransactionType.EXPENSE, TransactionStatus.SETTLED, 2200000, "INR")],
        )
    )

    # 10. Behaviour shift (weekday-heavy vs weekend-heavy)
    weekday_profile = [10000 if (date(2026, 11, 11 + i).weekday() >= 5) else 25000 for i in range(rem_20)]
    all_rows.extend(_run_scenario("10_behavior_shift_wkday", _base_period(), as_of_d10, raw_predicted_profile=weekday_profile, uncertainty_spread=120000))

    total_checks = len(all_rows)
    violations = sum(1 for r in all_rows if not (r["cap_sum_ok"] and r["nonneg_ok"]))

    lines = [
        "# S.E.W.A. Finance — Phase 8 Stage 8F: Budget Policy Research Report",
        "",
        "**Scope:** Simulated accounting & constraint satisfaction across `P0_equal`, `P1_needs_weight`, `P2_rolling_opt`, and `P3_uncertainty_opt` over 10 stress scenarios.",
        "**Important Boundary:** Simulated constraint satisfaction (`0` violations) does **not** prove real-world behavioural savings improvement; actual behavioural outcomes require the prospective IIC ethics-approved study (Stage 8G).",
        "",
        f"- **Total Policy-Scenario Runs:** `{total_checks}` | **Budget/Non-Negativity Violations:** `{violations}`",
        "",
        "| Scenario | Policy | Plan Status | Next-Day Cap (INR) | Max Horizon Cap (INR) | Shortfall (INR) | Cap Volatility (INR) | Optimizer Status |",
        "|---|---|---|---:|---:|---:|---:|---|",
    ]
    for r in all_rows:
        lines.append(
            f"| `{r['scenario']}` | `{r['policy']}` | `{r['status']}` | {r['next_cap_inr']:.2f} | "
            f"{r['max_cap_inr']:.2f} | {r['shortfall_inr']:.2f} | {r['vol_inr']:.2f} | `{r['opt_status']}` |"
        )

    out_path = ROOT / "research" / "reports" / "PHASE8_POLICY_RESEARCH.md"
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {out_path} ({total_checks} runs, {violations} violations)")


if __name__ == "__main__":
    main()
