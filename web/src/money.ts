export type NumberFormatMode = "auto" | "en-IN" | "en-US";

const LOCALE_BY_CURRENCY: Record<string, string> = {
  INR: "en-IN",
  GBP: "en-GB",
  USD: "en-US",
  EUR: "de-DE",
};

export function formatMinor(
  minor: number,
  currency: string = "INR",
  localeOverride: NumberFormatMode = "auto"
): string {
  const code = currency.toUpperCase();
  const locale = localeOverride === "auto" ? (LOCALE_BY_CURRENCY[code] ?? "en-IN") : localeOverride;
  const major = minor / 100;
  try {
    return new Intl.NumberFormat(locale, {
      style: "currency",
      currency: code,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(major);
  } catch {
    return `${code} ${major.toFixed(2)}`;
  }
}

/**
 * Exact string-based major-to-minor parser (avoids IEEE-754 float drift).
 * Returns null if input is invalid or negative.
 */
export function parseMajorToMinor(raw: string): number | null {
  const trimmed = raw.trim().replace(/,/g, "");
  if (!/^\d+(\.\d{1,2})?$/.test(trimmed)) {
    return null;
  }
  const [whole, frac = ""] = trimmed.split(".");
  const paddedFrac = (frac + "00").slice(0, 2);
  return Number(whole) * 100 + Number(paddedFrac);
}
