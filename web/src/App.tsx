import { useCallback, useEffect, useMemo, useState } from "react";
import { onAuthStateChanged, signOut, type User } from "firebase/auth";
import {
  Compass,
  LogOut,
  Moon,
  RefreshCw,
  Sliders,
  SlidersHorizontal,
  Sun,
  Volume2,
  VolumeX,
} from "lucide-react";
import { ApiError, DEFAULT_API_BASE, SewaApiClient } from "./api";
import { AppFooter } from "./components/AppFooter";
import { AuthPanel } from "./components/AuthPanel";
import { BrandLogo } from "./components/BrandLogo";
import { BudgetForm } from "./components/BudgetForm";
import { CapHero } from "./components/CapHero";
import { ComplianceDialog } from "./components/ComplianceDialog";
import { CustomizeDialog } from "./components/CustomizeDialog";
import { GuideTour, WelcomeBanner } from "./components/GuideTour";
import { LedgerPanel } from "./components/LedgerPanel";
import { PrivacyDialog } from "./components/PrivacyDialog";
import { SewaShowcaseBadge } from "./components/SewaShowcaseBadge";
import { TypewriterText } from "./components/TypewriterText";
import { getFirebaseAuth } from "./firebase";
import { PreferencesProvider, usePreferences } from "./preferences";
import { unlockTypewriterAudio } from "./sound";
import type {
  BudgetPutPayload,
  BudgetResponse,
  ForecastResponse,
  ObligationCreatePayload,
  ObligationItem,
  RecommendationResponse,
  TransactionCreatePayload,
  TransactionItem,
  UserProfilePutPayload,
  UserProfileResponse,
} from "./types";

function AppShell() {
  const {
    resolvedScheme,
    toggleScheme,
    tourDismissed,
    setTourDismissed,
    soundEnabled,
    setSoundEnabled,
  } = usePreferences();

  const [apiBase, setApiBase] = useState(DEFAULT_API_BASE);
  const [fbUser, setFbUser] = useState<User | null>(null);
  const [devUid, setDevUid] = useState<string | null>(null);
  const [healthState, setHealthState] = useState<"waking" | "ok" | "err">("waking");
  const [healthNote, setHealthNote] = useState("Connecting");

  const [budget, setBudget] = useState<BudgetResponse | null>(null);
  const [profile, setProfile] = useState<UserProfileResponse | null>(null);
  const [recommendation, setRecommendation] = useState<RecommendationResponse | null>(null);
  const [forecast, setForecast] = useState<ForecastResponse | null>(null);
  const [transactions, setTransactions] = useState<TransactionItem[]>([]);
  const [obligations, setObligations] = useState<ObligationItem[]>([]);
  const [loadingData, setLoadingData] = useState(false);
  const [globalError, setGlobalError] = useState<string | null>(null);

  const [privacyOpen, setPrivacyOpen] = useState(false);
  const [customizeOpen, setCustomizeOpen] = useState(false);
  const [complianceOpen, setComplianceOpen] = useState(false);
  const [tourOpen, setTourOpen] = useState(false);
  const [introPhase, setIntroPhase] = useState<"center" | "docking" | "done">(() =>
    typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches
      ? "done"
      : "center"
  );

  useEffect(() => {
    if (introPhase === "done") return;
    const dockTimer = window.setTimeout(() => setIntroPhase("docking"), 620);
    const doneTimer = window.setTimeout(() => setIntroPhase("done"), 1180);
    return () => {
      window.clearTimeout(dockTimer);
      window.clearTimeout(doneTimer);
    };
  }, [introPhase]);

  useEffect(() => {
    const unlock = () => unlockTypewriterAudio();
    window.addEventListener("pointerdown", unlock, { once: true, passive: true });
    window.addEventListener("keydown", unlock, { once: true, passive: true });
    return () => {
      window.removeEventListener("pointerdown", unlock);
      window.removeEventListener("keydown", unlock);
    };
  }, []);

  useEffect(() => {
    const auth = getFirebaseAuth();
    if (!auth) return;
    return onAuthStateChanged(auth, (u) => setFbUser(u));
  }, []);

  const isSignedIn = Boolean(fbUser || devUid);

  const client = useMemo(
    () =>
      new SewaApiClient(apiBase, async () => {
        if (fbUser) return fbUser.getIdToken();
        if (devUid) return `dev:${devUid}`;
        return null;
      }),
    [apiBase, fbUser, devUid]
  );

  useEffect(() => {
    let active = true;
    setHealthState("waking");
    setHealthNote("Connecting");
    client
      .health()
      .then((res) => {
        if (!active) return;
        setHealthState("ok");
        setHealthNote(`API ${res.version}`);
      })
      .catch(() => {
        if (!active) return;
        setHealthState("err");
        setHealthNote("Offline");
      });
    return () => {
      active = false;
    };
  }, [client]);

  const refreshAll = useCallback(async () => {
    if (!isSignedIn) return;
    setLoadingData(true);
    setGlobalError(null);
    try {
      const [prof, b] = await Promise.all([
        client.getProfile().catch(() => null),
        client.getBudget().catch((err) => {
          if (err instanceof ApiError && err.status === 404) return null;
          throw err;
        }),
      ]);
      setProfile(prof);
      setBudget(b);
      if (b) {
        const [rec, fc, txRes, obRes] = await Promise.all([
          client.getRecommendation(),
          client.getForecasts(),
          client.listTransactions(),
          client.listObligations(),
        ]);
        setRecommendation(rec);
        setForecast(fc);
        setTransactions(txRes.transactions);
        setObligations(obRes.obligations);
      } else {
        setRecommendation(null);
        setForecast(null);
        setTransactions([]);
        setObligations([]);
      }
    } catch (err) {
      setGlobalError(err instanceof Error ? err.message : "Failed to load dashboard.");
    } finally {
      setLoadingData(false);
    }
  }, [client, isSignedIn]);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  async function handleSaveBudget(payload: BudgetPutPayload) {
    await client.putBudget(payload);
    await refreshAll();
  }

  async function handleAddTransaction(payload: TransactionCreatePayload) {
    await client.createTransaction(payload);
    await refreshAll();
  }

  async function handleImportTransactions(payloads: TransactionCreatePayload[]) {
    let created = 0;
    let deduplicated = 0;
    for (const p of payloads) {
      const res = await client.createTransaction(p);
      if (res.deduplicated) deduplicated++;
      else created++;
    }
    await refreshAll();
    return { created, deduplicated };
  }

  async function handleReverseTransaction(txId: string) {
    await client.reverseTransaction(txId);
    await refreshAll();
  }

  async function handleCorrectTransactionCategory(txId: string, categoryId: string) {
    await client.patchTransactionCategory(txId, categoryId, true);
    await refreshAll();
  }

  async function handleConfirmZeroDay(dateIso: string) {
    await client.confirmZeroDay(dateIso);
    await refreshAll();
  }

  async function handleAddObligation(payload: ObligationCreatePayload) {
    await client.createObligation(payload);
    await refreshAll();
  }

  async function handleUpdateObligationStatus(obId: string, status: "paid" | "cancelled") {
    await client.updateObligationStatus(obId, status);
    await refreshAll();
  }

  async function handleReconcileCash(totalCashMinor: number, earmarkedMinor: number) {
    const res = await client.reconcileCash(totalCashMinor, earmarkedMinor, currency);
    await refreshAll();
    return res;
  }

  async function handleSaveProfile(payload: UserProfilePutPayload) {
    const updated = await client.putProfile(payload);
    setProfile(updated);
    await refreshAll();
  }

  async function handleExport(format: "csv" | "json") {
    const data = await client.exportData(format);
    const blob =
      typeof data === "string"
        ? new Blob([data], { type: "text/csv;charset=utf-8" })
        : new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `sewa-finance-export.${format}`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function handleSignOut() {
    const auth = getFirebaseAuth();
    if (auth && fbUser) {
      await signOut(auth);
    }
    setDevUid(null);
    setProfile(null);
    setBudget(null);
    setRecommendation(null);
    setForecast(null);
    setTransactions([]);
    setObligations([]);
  }

  const currency = budget?.currency ?? profile?.currency ?? "INR";

  return (
    <div className={`app-layout ${introPhase === "done" ? "intro-settled" : "intro-active"}`}>
      {introPhase !== "done" && (
        <div
          className={`intro-splash ${introPhase === "docking" ? "docking" : ""}`}
          aria-hidden="true"
        >
          <div className="intro-logo-wrap">
            <BrandLogo size={76} className="intro-logo-svg" />
          </div>
        </div>
      )}

      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>

      <header className="site-header">
        <div className="header-inner">
          <div className="brand">
            <SewaShowcaseBadge />
            <div className={`header-logo-slot ${introPhase !== "done" ? "pre-dock" : "docked"}`}>
              <BrandLogo size={38} />
            </div>
            <div className="brand-copy intro-reveal">
              <div className="brand-title-row">
                <h1>SEWA Finance</h1>
                <span className="region-pill">
                  {profile ? `${profile.country} (${profile.currency})` : "India (INR)"}
                </span>
              </div>
              <p>
                <TypewriterText
                  text="Safe daily spending and savings protection"
                  speedMs={28}
                  startDelayMs={420}
                  showCursor={false}
                />
              </p>
            </div>
          </div>

          <nav className="header-nav" aria-label="Primary actions">
            <span className={`status-indicator ${healthState}`} title={apiBase}>
              <span className="status-dot" aria-hidden="true" />
              {healthNote}
            </span>

            <button
              type="button"
              className="nav-btn"
              onClick={() => setTourOpen(true)}
              title="Open step-by-step guide"
            >
              <Compass size={15} aria-hidden="true" />
              <span>Guide</span>
            </button>

            <button
              type="button"
              className="nav-btn"
              onClick={() => {
                unlockTypewriterAudio();
                setSoundEnabled(!soundEnabled);
              }}
              aria-label={soundEnabled ? "Mute typewriter sound" : "Enable typewriter sound"}
              title={soundEnabled ? "Typewriter sound on" : "Typewriter sound muted"}
            >
              {soundEnabled ? (
                <Volume2 size={15} aria-hidden="true" />
              ) : (
                <VolumeX size={15} aria-hidden="true" />
              )}
            </button>

            <button
              type="button"
              className="nav-btn"
              onClick={toggleScheme}
              aria-label={
                resolvedScheme === "dark" ? "Switch to light mode" : "Switch to dark mode"
              }
              title={resolvedScheme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
            >
              {resolvedScheme === "dark" ? (
                <Sun size={15} aria-hidden="true" />
              ) : (
                <Moon size={15} aria-hidden="true" />
              )}
              <span className="hide-xs">{resolvedScheme === "dark" ? "Light" : "Dark"}</span>
            </button>

            <button
              type="button"
              className="nav-btn"
              onClick={() => setCustomizeOpen(true)}
            >
              <Sliders size={15} aria-hidden="true" />
              <span className="hide-xs">Settings</span>
            </button>

            {isSignedIn && (
              <>
                <button
                  type="button"
                  className="nav-btn"
                  onClick={refreshAll}
                  disabled={loadingData}
                  title="Refresh data"
                >
                  <RefreshCw size={15} aria-hidden="true" />
                  <span className="hide-xs">Refresh</span>
                </button>
                <button
                  type="button"
                  className="nav-btn"
                  onClick={() => setPrivacyOpen(true)}
                >
                  <SlidersHorizontal size={15} aria-hidden="true" />
                  <span>Privacy &amp; Data</span>
                </button>
                <button type="button" className="nav-btn nav-btn-outline" onClick={handleSignOut}>
                  <LogOut size={15} aria-hidden="true" />
                  <span>Sign out</span>
                </button>
              </>
            )}
          </nav>
        </div>
      </header>

      <div className="page-container">
        <WelcomeBanner
          visible={!tourDismissed && !tourOpen}
          onStartTour={() => setTourOpen(true)}
          onDismiss={() => setTourDismissed(true)}
        />

        {globalError && (
          <div className="alert danger" role="alert" style={{ marginBottom: "1rem" }}>
            {globalError}
          </div>
        )}

        <div id="main-content" tabIndex={-1} className="intro-reveal-delayed">
          {!isSignedIn ? (
            <AuthPanel
              apiBase={apiBase}
              onApiBaseChange={setApiBase}
              onDevSignIn={(uid) => setDevUid(uid)}
            />
          ) : (
            <main className="grid-main">
              <CapHero
                budget={budget}
                recommendation={recommendation}
                forecast={forecast}
                transactions={transactions}
                currency={currency}
                loading={loadingData}
              />
              <BudgetForm budget={budget} defaultCurrency={currency} onSave={handleSaveBudget} />
              <LedgerPanel
                currency={currency}
                dateFormat={profile?.date_format ?? "DMY"}
                hasBudget={Boolean(budget)}
                transactions={transactions}
                obligations={obligations}
                onAddTransaction={handleAddTransaction}
                onImportTransactions={handleImportTransactions}
                onReverseTransaction={handleReverseTransaction}
                onCorrectTransactionCategory={handleCorrectTransactionCategory}
                onSuggestCategory={(desc) => client.suggestCategory(desc)}
                onConfirmZeroDay={handleConfirmZeroDay}
                onAddObligation={handleAddObligation}
                onUpdateObligationStatus={handleUpdateObligationStatus}
                onReconcileCash={handleReconcileCash}
              />
            </main>
          )}
        </div>
      </div>

      <AppFooter
        onOpenCompliance={() => setComplianceOpen(true)}
        onOpenCustomize={() => setCustomizeOpen(true)}
        onStartTour={() => setTourOpen(true)}
        onOpenPrivacy={() => setPrivacyOpen(true)}
        isSignedIn={isSignedIn}
      />

      <GuideTour
        open={tourOpen}
        onClose={(completed) => {
          setTourOpen(false);
          if (completed) setTourDismissed(true);
        }}
      />

      <CustomizeDialog
        open={customizeOpen}
        onClose={() => setCustomizeOpen(false)}
        onStartTour={() => setTourOpen(true)}
        profile={profile}
        hasActiveLedger={Boolean(budget || transactions.length > 0)}
        onSaveProfile={handleSaveProfile}
      />

      <ComplianceDialog open={complianceOpen} onClose={() => setComplianceOpen(false)} />

      <PrivacyDialog
        open={privacyOpen}
        onClose={() => setPrivacyOpen(false)}
        onExport={handleExport}
        onConsentChange={(granted) => client.setConsent(granted).then(() => undefined)}
        onDeleteAccount={async () => {
          await client.deleteAccount();
          await handleSignOut();
        }}
        onOpenCompliance={() => setComplianceOpen(true)}
      />
    </div>
  );
}

export function App() {
  return (
    <PreferencesProvider>
      <AppShell />
    </PreferencesProvider>
  );
}
