"""Rule-based English/Hindi/Hinglish transaction categorizer with abstention."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

UNIVERSAL_CATEGORIES: tuple[str, ...] = (
    "food_groceries",
    "transport",
    "housing_utilities",
    "education_work",
    "health_insurance",
    "shopping_leisure",
    "debt_obligations",
    "family_support_gifts",
    "taxes_fees",
    "other_unknown",
)

DEFAULT_KEYWORD_RULES: dict[str, tuple[str, ...]] = {
    "food_groceries": (
        "kirana",
        "canteen",
        "mess",
        "ration",
        "sabzi",
        "chai",
        "milk",
        "doodh",
        "atta",
        "grocery",
        "groceries",
        "tiffin",
        "khana",
        "roti",
        "किराना",
        "राशन",
        "सब्जी",
        "दूध",
        "चाय",
        "खाना",
        "रोटी",
    ),
    "transport": (
        "metro recharge",
        "metro",
        "auto",
        "rickshaw",
        "bus",
        "train",
        "petrol",
        "diesel",
        "fuel",
        "cab",
        "uber",
        "ola",
        "ticket",
        "pass",
        "मेट्रो",
        "ऑटो",
        "रिक्शा",
        "बस",
        "पेट्रोल",
        "टिकट",
    ),
    "housing_utilities": (
        "rent",
        "kiraya",
        "bijli",
        "electricity",
        "water",
        "paani",
        "gas",
        "cylinder",
        "recharge",
        "broadband",
        "wifi",
        "maintenance",
        "किराया",
        "बिजली",
        "पानी",
        "गैस",
        "रिचार्ज",
    ),
    "education_work": (
        "books",
        "kitaab",
        "tuition",
        "fees",
        "exam",
        "stationery",
        "notebook",
        "printout",
        "photocopy",
        "course",
        "किताब",
        "ट्यूशन",
        "फीस",
    ),
    "health_insurance": (
        "dawai",
        "medicine",
        "pharmacy",
        "chemist",
        "clinic",
        "doctor",
        "hospital",
        "insurance",
        "bima",
        "pathology",
        "दवाई",
        "दवा",
        "अस्पताल",
        "डॉक्टर",
        "बीमा",
    ),
    "shopping_leisure": (
        "clothes",
        "kapde",
        "shoes",
        "movie",
        "cinema",
        "restaurant",
        "dining",
        "amazon",
        "flipkart",
        "shopping",
        "कपड़े",
        "सिनेमा",
        "खरीदारी",
    ),
    "debt_obligations": (
        "emi",
        "loan",
        "karz",
        "repayment",
        "credit bill",
        "interest",
        "kist",
        "कर्ज",
        "किस्त",
        "ईएमआई",
    ),
    "family_support_gifts": (
        "family",
        "ghar bheja",
        "parents",
        "gift",
        "shagun",
        "remittance",
        "mummy",
        "papa",
        "परिवार",
        "शगुन",
        "उपहार",
    ),
    "taxes_fees": (
        "tax",
        "gst",
        "tds",
        "bank fee",
        "penalty",
        "fine",
        "challan",
        "stamp duty",
        "टैक्स",
        "चालान",
        "जुर्माना",
    ),
}


@dataclass(frozen=True)
class CategoryPrediction:
    """Categorization output with confidence and abstention flag."""

    category_id: str
    confidence: Decimal
    abstained: bool
    matched_rule: str | None = None


def _normalize_text(text: str) -> str:
    # Preserve ASCII alphanumeric + Devanagari (\u0900-\u097F) for English/Hindi/Hinglish matching.
    cleaned = re.sub(r"[^a-z0-9\u0900-\u097f\s]", " ", text.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


class RuleCategorizer:
    """Deterministic keyword/override categorizer (taxonomy v0.1.0-draft)."""

    def __init__(
        self,
        keyword_rules: dict[str, tuple[str, ...]] | None = None,
        user_overrides: dict[str, str] | None = None,
    ) -> None:
        self._rules = keyword_rules or DEFAULT_KEYWORD_RULES
        self._overrides: dict[str, str] = {}
        if user_overrides:
            for desc, cat in user_overrides.items():
                self.add_override(desc, cat)

    def add_override(self, description: str, category_id: str) -> None:
        if category_id not in UNIVERSAL_CATEGORIES:
            raise ValueError(f"Unknown category_id: {category_id!r}")
        norm = _normalize_text(description)
        if norm:
            self._overrides[norm] = category_id

    def predict(self, description: str) -> CategoryPrediction:
        """Predict universal category_id; abstain to other_unknown on ambiguity/no match."""
        norm = _normalize_text(description)
        if not norm:
            return CategoryPrediction(
                category_id="other_unknown",
                confidence=Decimal("0.00"),
                abstained=True,
                matched_rule=None,
            )

        if norm in self._overrides:
            return CategoryPrediction(
                category_id=self._overrides[norm],
                confidence=Decimal("1.00"),
                abstained=False,
                matched_rule="user_override",
            )

        phrase_matches: list[tuple[str, str]] = []
        token_matches: list[tuple[str, str]] = []
        tokens = set(norm.split())
        for cat_id, keywords in self._rules.items():
            for kw in keywords:
                if " " in kw:
                    if kw in norm:
                        phrase_matches.append((cat_id, kw))
                        break
                elif kw in tokens:
                    token_matches.append((cat_id, kw))
                    break

        matches = phrase_matches if len(phrase_matches) == 1 else (phrase_matches + token_matches)

        if len(matches) == 1:
            cat_id, kw = matches[0]
            return CategoryPrediction(
                category_id=cat_id,
                confidence=Decimal("0.85"),
                abstained=False,
                matched_rule=f"keyword:{kw}",
            )
        if len(matches) > 1:
            # Ambiguous multi-category match -> abstain rather than force a label.
            return CategoryPrediction(
                category_id="other_unknown",
                confidence=Decimal("0.30"),
                abstained=True,
                matched_rule="ambiguous_multi_match",
            )

        return CategoryPrediction(
            category_id="other_unknown",
            confidence=Decimal("0.00"),
            abstained=True,
            matched_rule=None,
        )
