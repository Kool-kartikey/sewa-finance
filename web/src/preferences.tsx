import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { formatMinor, type NumberFormatMode } from "./money";

export type ColorSchemePref = "system" | "light" | "dark";
export type DensityMode = "comfortable" | "compact";

const SCHEME_KEY = "sewa-color-scheme";
const NUMFMT_KEY = "sewa-number-format";
const DENSITY_KEY = "sewa-density";
const TOUR_KEY = "sewa-tour-dismissed";
const SOUND_KEY = "sewa-sound-enabled";

interface PreferencesContextValue {
  scheme: ColorSchemePref;
  resolvedScheme: "light" | "dark";
  systemScheme: "light" | "dark";
  setScheme: (next: ColorSchemePref) => void;
  toggleScheme: () => void;
  numberFormat: NumberFormatMode;
  setNumberFormat: (next: NumberFormatMode) => void;
  density: DensityMode;
  setDensity: (next: DensityMode) => void;
  tourDismissed: boolean;
  setTourDismissed: (dismissed: boolean) => void;
  soundEnabled: boolean;
  setSoundEnabled: (enabled: boolean) => void;
  formatMoney: (minor: number, currency?: string) => string;
  resetPreferences: () => void;
}

const PreferencesContext = createContext<PreferencesContextValue | null>(null);

function readStoredScheme(): ColorSchemePref {
  try {
    const v = localStorage.getItem(SCHEME_KEY);
    if (v === "light" || v === "dark") return v;
  } catch {
    // ignore
  }
  return "system";
}

function readStoredNumFmt(): NumberFormatMode {
  try {
    const v = localStorage.getItem(NUMFMT_KEY);
    if (v === "en-IN" || v === "en-US" || v === "auto") return v;
  } catch {
    // ignore
  }
  return "auto";
}

function readStoredDensity(): DensityMode {
  try {
    const v = localStorage.getItem(DENSITY_KEY);
    if (v === "compact" || v === "comfortable") return v;
  } catch {
    // ignore
  }
  return "comfortable";
}

function readStoredTourDismissed(): boolean {
  try {
    return localStorage.getItem(TOUR_KEY) === "1";
  } catch {
    return false;
  }
}

function readStoredSoundEnabled(): boolean {
  try {
    return localStorage.getItem(SOUND_KEY) !== "0";
  } catch {
    return true;
  }
}

function applyMetaColorScheme(scheme: ColorSchemePref) {
  const meta = document.querySelector<HTMLMetaElement>('meta[name="color-scheme"]');
  if (meta) {
    meta.content = scheme === "system" ? "light dark" : scheme;
  }
}

export function PreferencesProvider({ children }: { children: ReactNode }) {
  const [scheme, setSchemeState] = useState<ColorSchemePref>(readStoredScheme);
  const [systemScheme, setSystemScheme] = useState<"light" | "dark">(() =>
    typeof window !== "undefined" && window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light"
  );
  const [numberFormat, setNumberFormatState] = useState<NumberFormatMode>(readStoredNumFmt);
  const [density, setDensityState] = useState<DensityMode>(readStoredDensity);
  const [tourDismissed, setTourDismissedState] = useState<boolean>(readStoredTourDismissed);
  const [soundEnabled, setSoundEnabledState] = useState<boolean>(readStoredSoundEnabled);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = (e: MediaQueryListEvent) => setSystemScheme(e.matches ? "dark" : "light");
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  useEffect(() => {
    applyMetaColorScheme(scheme);
  }, [scheme]);

  useEffect(() => {
    document.documentElement.dataset.density = density;
  }, [density]);

  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key === SCHEME_KEY) {
        setSchemeState(e.newValue === "light" || e.newValue === "dark" ? e.newValue : "system");
      } else if (e.key === NUMFMT_KEY && (e.newValue === "auto" || e.newValue === "en-IN" || e.newValue === "en-US")) {
        setNumberFormatState(e.newValue);
      } else if (e.key === DENSITY_KEY && (e.newValue === "comfortable" || e.newValue === "compact")) {
        setDensityState(e.newValue);
      } else if (e.key === TOUR_KEY) {
        setTourDismissedState(e.newValue === "1");
      }
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  const resolvedScheme: "light" | "dark" = scheme === "system" ? systemScheme : scheme;

  const setScheme = useCallback((next: ColorSchemePref) => {
    setSchemeState(next);
    try {
      if (next === "system") {
        localStorage.removeItem(SCHEME_KEY);
      } else {
        localStorage.setItem(SCHEME_KEY, next);
      }
    } catch {
      // ignore
    }
  }, []);

  // Two-state comfort toggle per Modern Web Guidance:
  // If target matches system preference, remove stored value so OS changes apply again.
  const toggleScheme = useCallback(() => {
    const target: "light" | "dark" = resolvedScheme === "dark" ? "light" : "dark";
    if (target === systemScheme) {
      setScheme("system");
    } else {
      setScheme(target);
    }
  }, [resolvedScheme, systemScheme, setScheme]);

  const setNumberFormat = useCallback((next: NumberFormatMode) => {
    setNumberFormatState(next);
    try {
      localStorage.setItem(NUMFMT_KEY, next);
    } catch {
      // ignore
    }
  }, []);

  const setDensity = useCallback((next: DensityMode) => {
    setDensityState(next);
    try {
      localStorage.setItem(DENSITY_KEY, next);
    } catch {
      // ignore
    }
  }, []);

  const setTourDismissed = useCallback((dismissed: boolean) => {
    setTourDismissedState(dismissed);
    try {
      if (dismissed) {
        localStorage.setItem(TOUR_KEY, "1");
      } else {
        localStorage.removeItem(TOUR_KEY);
      }
    } catch {
      // ignore
    }
  }, []);

  const setSoundEnabled = useCallback((enabled: boolean) => {
    setSoundEnabledState(enabled);
    try {
      localStorage.setItem(SOUND_KEY, enabled ? "1" : "0");
    } catch {
      // ignore
    }
  }, []);

  const formatMoney = useCallback(
    (minor: number, currency: string = "INR") => formatMinor(minor, currency, numberFormat),
    [numberFormat]
  );

  const resetPreferences = useCallback(() => {
    setScheme("system");
    setNumberFormat("auto");
    setDensity("comfortable");
    setTourDismissed(false);
    setSoundEnabled(true);
  }, [setScheme, setNumberFormat, setDensity, setTourDismissed, setSoundEnabled]);

  const value = useMemo<PreferencesContextValue>(
    () => ({
      scheme,
      resolvedScheme,
      systemScheme,
      setScheme,
      toggleScheme,
      numberFormat,
      setNumberFormat,
      density,
      setDensity,
      tourDismissed,
      setTourDismissed,
      soundEnabled,
      setSoundEnabled,
      formatMoney,
      resetPreferences,
    }),
    [
      scheme,
      resolvedScheme,
      systemScheme,
      setScheme,
      toggleScheme,
      numberFormat,
      setNumberFormat,
      density,
      setDensity,
      tourDismissed,
      setTourDismissed,
      soundEnabled,
      setSoundEnabled,
      formatMoney,
      resetPreferences,
    ]
  );

  return <PreferencesContext.Provider value={value}>{children}</PreferencesContext.Provider>;
}

export function usePreferences(): PreferencesContextValue {
  const ctx = useContext(PreferencesContext);
  if (!ctx) {
    throw new Error("usePreferences must be used within PreferencesProvider");
  }
  return ctx;
}
