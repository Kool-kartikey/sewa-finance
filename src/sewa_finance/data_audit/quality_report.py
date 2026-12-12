"""Generate data-quality reports for all locally audited datasets."""

from __future__ import annotations

from pathlib import Path

from sewa_finance.data_audit.canonical import DataQualityReport
from sewa_finance.data_audit.kenya_adapter import KenyaDiariesAdapter
from sewa_finance.data_audit.moneydata_adapter import MoneyDataAdapter


def format_quality_report_markdown(reports: list[DataQualityReport]) -> str:
    lines = [
        "# S.E.W.A. Finance — Phase 8 Stage 8C: Canonical Data-Quality Report",
        "",
        "**Generated from actual local raw archives via `FinancialDataAdapter` implementations.**",
        "",
        "## Summary Matrix",
        "",
        "| Source ID | Granularity | Region / Currency | Entities | Raw Rows | Parsed Rows | Skipped | Unknown Type | Correction Events | Date Span | Median Span (days) | Partial Days | Missing Days |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|",
    ]
    for r in reports:
        lines.append(
            f"| `{r.source_id}` | `{r.entity_granularity}` | `{r.region_code}` / `{r.currency}` | "
            f"{r.distinct_entities} | {r.total_raw_rows} | {r.parsed_rows} | {r.skipped_or_malformed_rows} | "
            f"{r.unknown_type_rows} | {r.correction_event_rows} | `{r.date_min}` to `{r.date_max}` | "
            f"{r.median_span_days:.0f} | {r.partial_days} | {r.missing_days} |"
        )

    for r in reports:
        lines.extend([
            "",
            f"## {r.source_id}",
            "",
            f"- **Entity Granularity:** `{r.entity_granularity}` (`{r.distinct_entities}` entities)",
            f"- **Region / Currency:** `{r.region_code}` / `{r.currency}`",
            f"- **Daily Observation States:** Complete `{r.complete_days}`, Partial `{r.partial_days}`, Confirmed Zero `{r.confirmed_zero_days}`, Missing `{r.missing_days}`, Unknown `{r.unknown_days}`",
            f"- **Transaction Types:** `{r.tx_type_counts}`",
            f"- **Global Categories:** `{r.category_counts}`",
            "- **Methodological Notes:**",
        ])
        for n in r.notes:
            lines.append(f"  - {n}")
    return "\n".join(lines) + "\n"


def main() -> None:
    root = Path(__file__).resolve().parents[3]
    reports: list[DataQualityReport] = []

    md_path = root / "data" / "raw" / "moneydata_mendeley" / "laramee26openBankTransactionData.xlsx"
    if md_path.exists():
        reports.append(MoneyDataAdapter(md_path).load().quality_report)

    ke_path = root / "data" / "raw" / "kenya_financial_diaries" / "diaries_transactions_all.tab"
    if ke_path.exists():
        reports.append(KenyaDiariesAdapter(ke_path, include_transactions=False).load().quality_report)

    out_path = root / "research" / "reports" / "PHASE8_DATA_QUALITY_REPORT.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(format_quality_report_markdown(reports), encoding="utf-8")
    print(f"Wrote {out_path} ({len(reports)} datasets)")


if __name__ == "__main__":
    main()
