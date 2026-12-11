"""Structured data card validation and hard-gate audit per Spec Section 6."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from sewa_finance.domain.exceptions import ValidationError


class GateDecision(str, Enum):
    """Outcome of the dataset audit gate."""

    APPROVED_FOR_TASK = "approved_for_task"
    CONTEXT_ONLY = "context_only"
    BLOCKED_UNVERIFIED = "blocked_unverified"
    REJECTED = "rejected"


@dataclass(frozen=True)
class AuditScores:
    """Proposed dataset selection weights (total max = 100)."""

    real_behavior: int  # max 20
    chronology: int  # max 20
    user_identifiers: int  # max 15
    income_expense_coverage: int  # max 15
    geography: int  # max 10
    categories_descriptions: int  # max 10
    documented_rights: int  # max 10

    def __post_init__(self) -> None:
        bounds = [
            ("real_behavior", self.real_behavior, 20),
            ("chronology", self.chronology, 20),
            ("user_identifiers", self.user_identifiers, 15),
            ("income_expense_coverage", self.income_expense_coverage, 15),
            ("geography", self.geography, 10),
            ("categories_descriptions", self.categories_descriptions, 10),
            ("documented_rights", self.documented_rights, 10),
        ]
        for name, val, max_val in bounds:
            if val < 0 or val > max_val:
                raise ValidationError(f"{name} score {val} out of bounds [0, {max_val}].")

    @property
    def total(self) -> int:
        return (
            self.real_behavior
            + self.chronology
            + self.user_identifiers
            + self.income_expense_coverage
            + self.geography
            + self.categories_descriptions
            + self.documented_rights
        )


@dataclass(frozen=True)
class DataCard:
    """Auditable metadata record for a candidate dataset."""

    source_id: str
    citation: str
    url: str
    retrieved_at: str
    license_verified: bool
    privacy_pii_cleared: bool
    raw_inspected: bool
    task_suitable: bool
    country_evidence: str
    currency: str
    user_count: str
    date_span: str
    scores: AuditScores
    limitations: str


def evaluate_data_card(card: DataCard) -> tuple[GateDecision, tuple[str, ...]]:
    """Apply hard gates (license, privacy, raw inspection, task suitability) and return decision."""
    reasons: list[str] = []
    if not card.license_verified:
        reasons.append("UNVERIFIED_LICENSE")
    if not card.privacy_pii_cleared:
        reasons.append("PII_OR_ETHICS_NOT_CLEARED")
    if not card.raw_inspected:
        reasons.append("RAW_ARCHIVE_NOT_INSPECTED")
    if not card.task_suitable:
        reasons.append("TASK_SUITABILITY_NOT_MET")

    if not card.license_verified or not card.privacy_pii_cleared or not card.raw_inspected:
        return GateDecision.BLOCKED_UNVERIFIED, tuple(reasons)
    if not card.task_suitable:
        return GateDecision.CONTEXT_ONLY, tuple(reasons)
    if card.scores.total < 50:
        reasons.append("INSUFFICIENT_AUDIT_SCORE")
        return GateDecision.REJECTED, tuple(reasons)
    return GateDecision.APPROVED_FOR_TASK, ("ALL_HARD_GATES_PASSED",)
