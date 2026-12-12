"""Regional configuration loader and universal-to-regional subcategory mapping."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sewa_finance.domain.exceptions import ValidationError
from sewa_finance.domain.models import RegionSupportStatus
from sewa_finance.domain.money import normalize_currency

_CONFIGS_DIR = Path(__file__).resolve().parents[3] / "configs" / "regions"


@dataclass(frozen=True)
class RegionConfig:
    """Validated regional defaults and ML support status loaded from configs/regions/."""

    region_code: str
    country_name: str
    currency: str
    minor_units: int
    default_timezone: str
    locales: tuple[str, ...]
    languages: tuple[str, ...]
    ml_status: str
    support_status: RegionSupportStatus
    date_format: str = "ISO"


REGIONAL_SUBCATEGORIES: dict[str, dict[str, tuple[str, ...]]] = {
    "IN": {
        "food_groceries": ("kirana", "sabzi_mandi", "ration", "canteen_mess", "tiffin", "supermarket"),
        "transport": ("metro_card", "auto_rickshaw", "bus_pass", "fuel", "cab_upi"),
        "housing_utilities": ("house_rent", "electricity_bijli", "water_bill", "lpg_cylinder", "mobile_broadband"),
        "education_work": ("tuition_fees", "books_stationery", "exam_fees", "printout"),
        "health_insurance": ("pharmacy_dawai", "clinic_doctor", "pathology", "health_insurance"),
        "shopping_leisure": ("clothing", "cinema", "dining_out", "online_marketplace"),
        "debt_obligations": ("emi", "loan_repayment", "credit_card_bill"),
        "family_support_gifts": ("family_remittance", "festival_shagun", "gifts"),
        "taxes_fees": ("income_tax_tds", "gst", "bank_charges", "challan"),
        "other_unknown": (),
    },
    "US": {
        "food_groceries": ("supermarket", "farmers_market", "pantry"),
        "transport": ("transit_pass", "gas_station", "rideshare", "parking"),
        "housing_utilities": ("rent_mortgage", "electric_gas", "water_trash", "internet_mobile"),
        "education_work": ("tuition", "books_supplies", "software_tools"),
        "health_insurance": ("pharmacy", "copay_clinic", "health_insurance"),
        "shopping_leisure": ("apparel", "entertainment", "dining_out"),
        "debt_obligations": ("student_loan", "auto_loan", "credit_card_bill"),
        "family_support_gifts": ("family_transfer", "gifts_charity"),
        "taxes_fees": ("irs_state_tax", "bank_fee", "registration_fee"),
        "other_unknown": (),
    },
    "default": {
        "food_groceries": ("groceries", "staples"),
        "transport": ("public_transit", "fuel"),
        "housing_utilities": ("rent", "utilities", "internet"),
        "education_work": ("education", "supplies"),
        "health_insurance": ("medical", "insurance"),
        "shopping_leisure": ("retail", "dining_out"),
        "debt_obligations": ("loan_repayment", "credit_bill"),
        "family_support_gifts": ("family_support", "gifts"),
        "taxes_fees": ("taxes", "fees"),
        "other_unknown": (),
    },
}


def _parse_simple_region_yaml(path: Path) -> dict[str, object]:
    """Parse simple key/list YAML region files without requiring PyYAML."""
    data: dict[str, object] = {}
    current_list_key: str | None = None
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("- ") and current_list_key is not None:
            items = data.setdefault(current_list_key, [])
            assert isinstance(items, list)
            items.append(line[2:].strip().strip('"').strip("'"))
            continue
        current_list_key = None
        if ":" in line:
            k, v = line.split(":", 1)
            key = k.strip()
            val = v.strip().strip('"').strip("'")
            if val == "":
                data[key] = []
                current_list_key = key
            elif val.isdigit():
                data[key] = int(val)
            else:
                data[key] = val
    return data


def _load_region_file(region_code: str) -> RegionConfig | None:
    code = region_code.strip().upper() if region_code.strip().lower() != "default" else "default"
    path = _CONFIGS_DIR / f"{code}.yaml"
    if not path.exists():
        return None
    raw = _parse_simple_region_yaml(path)
    ml_status = str(raw.get("ml_status", "baseline_only_unsupported_region"))
    if ml_status == "validated":
        support = RegionSupportStatus.VALIDATED
    elif "unsupported_region" in ml_status:
        support = RegionSupportStatus.UNSUPPORTED_ML
    else:
        support = RegionSupportStatus.BASELINE_ONLY

    raw_curr = str(raw.get("currency", "unspecified"))
    curr = normalize_currency(raw_curr) if len(raw_curr) == 3 and raw_curr.isalpha() else "USD"
    return RegionConfig(
        region_code=str(raw.get("region_code", code)),
        country_name=str(raw.get("country_name", "unspecified")),
        currency=curr,
        minor_units=int(raw.get("minor_units", 100)),  # type: ignore[arg-type]
        default_timezone=str(raw.get("default_timezone", "UTC")),
        locales=tuple(raw.get("locales", ["en"])),  # type: ignore[arg-type]
        languages=tuple(raw.get("languages", ["en"])),  # type: ignore[arg-type]
        ml_status=ml_status,
        support_status=support,
        date_format=str(raw.get("date_format", "ISO")),
    )


def list_supported_regions() -> list[str]:
    """Return configured region codes from configs/regions/ (excluding default)."""
    if not _CONFIGS_DIR.exists():
        return []
    return sorted(p.stem for p in _CONFIGS_DIR.glob("*.yaml") if p.stem != "default")


def resolve_region_config(
    country_code: str,
    currency: str | None = None,
    timezone: str | None = None,
    locale: str | None = None,
) -> tuple[RegionConfig, str, str, str]:
    """Validate and resolve region, currency, timezone, and locale.

    Unknown/unconfigured regions fall back to ``default.yaml`` with
    ``RegionSupportStatus.UNSUPPORTED_ML`` rather than silently assuming India/INR.
    """
    code = country_code.strip().upper()
    if not code or len(code) < 2 or len(code) > 3 or not code.isalpha():
        raise ValidationError(f"Invalid ISO country/region code: {country_code!r}")

    cfg = _load_region_file(code)
    if cfg is None:
        fallback = _load_region_file("default")
        assert fallback is not None
        cfg = RegionConfig(
            region_code=code,
            country_name=code,
            currency=normalize_currency(currency or "USD"),
            minor_units=fallback.minor_units,
            default_timezone=timezone or fallback.default_timezone,
            locales=(locale,) if locale else fallback.locales,
            languages=fallback.languages,
            ml_status="unsupported_region_baseline_only",
            support_status=RegionSupportStatus.UNSUPPORTED_ML,
            date_format="DMY" if code == "GB" else fallback.date_format,
        )

    resolved_currency = normalize_currency(currency) if currency else cfg.currency
    resolved_tz = timezone.strip() if timezone else cfg.default_timezone
    try:
        ZoneInfo(resolved_tz)
    except ZoneInfoNotFoundError as exc:
        raise ValidationError(f"Invalid IANA timezone: {resolved_tz!r}") from exc

    resolved_locale = locale.strip() if locale and locale.strip() else cfg.locales[0]
    return cfg, resolved_currency, resolved_tz, resolved_locale


def get_regional_subcategories(country_code: str, category_id: str) -> tuple[str, ...]:
    """Return regional subcategory examples for a canonical universal category_id."""
    code = country_code.strip().upper()
    table = REGIONAL_SUBCATEGORIES.get(code, REGIONAL_SUBCATEGORIES["default"])
    return table.get(category_id, ())
