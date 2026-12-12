export type NumberFormatMode = "auto" | "en-IN" | "en-US";

const LOCALE_BY_CURRENCY: Record<string, string> = {
  INR: "en-IN",
  GBP: "en-GB",
  USD: "en-US",
  EUR: "de-DE",
  JPY: "ja-JP",
};

const MINOR_DECIMALS_BY_CURRENCY: Record<string, number> = {
  JPY: 0,
  KRW: 0,
  VND: 0,
  BHD: 3,
  KWD: 3,
  OMR: 3,
  JOD: 3,
};

export function minorUnitDecimals(currency: string = "INR"): number {
  return MINOR_DECIMALS_BY_CURRENCY[currency.trim().toUpperCase()] ?? 2;
}

export function minorUnitFactor(currency: string = "INR"): number {
  return 10 ** minorUnitDecimals(currency);
}

export function minorToMajorInput(minor: number, currency: string = "INR"): string {
  const decimals = minorUnitDecimals(currency);
  const factor = 10 ** decimals;
  return (minor / factor).toFixed(decimals);
}

export function formatMinor(
  minor: number,
  currency: string = "INR",
  localeOverride: NumberFormatMode = "auto"
): string {
  const code = currency.toUpperCase();
  const locale = localeOverride === "auto" ? (LOCALE_BY_CURRENCY[code] ?? "en-IN") : localeOverride;
  const decimals = minorUnitDecimals(code);
  const major = minor / 10 ** decimals;
  try {
    return new Intl.NumberFormat(locale, {
      style: "currency",
      currency: code,
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    }).format(major);
  } catch {
    return `${code} ${major.toFixed(decimals)}`;
  }
}

/**
 * Exact string-based major-to-minor parser (avoids IEEE-754 float drift).
 * Returns null if input is invalid, negative, or exceeds currency minor-unit precision.
 */
export function parseMajorToMinor(raw: string, currency: string = "INR"): number | null {
  const trimmed = raw.trim().replace(/,/g, "");
  const decimals = minorUnitDecimals(currency);
  const pattern = decimals === 0 ? /^\d+$/ : new RegExp(`^\\d+(\\.\\d{1,${decimals}})?$`);
  if (!pattern.test(trimmed)) {
    return null;
  }
  const [whole, frac = ""] = trimmed.split(".");
  if (decimals === 0) {
    return Number(whole);
  }
  const paddedFrac = (frac + "0".repeat(decimals)).slice(0, decimals);
  return Number(whole) * 10 ** decimals + Number(paddedFrac);
}
