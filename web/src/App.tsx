import { useCallback, useEffect, useMemo, useState } from "react";
import { onAuthStateChanged, signOut, type User } from "firebase/auth";
import { Activity, LogOut, RefreshCw, Shield, SlidersHorizontal } from "lucide-react";
import { ApiError, DEFAULT_API_BASE, SewaApiClient } from "./api";
import { AuthPanel } from "./components/AuthPanel";
import { BudgetForm } from "./components/BudgetForm";
import { CapHero } from "./components/CapHero";
import { LedgerPanel } from "./components/LedgerPanel";
import { PrivacyDialog } from "./components/PrivacyDialog";
import { getFirebaseAuth } from "./firebase";
import type {
  BudgetPutPayload,
  BudgetResponse,
  ForecastResponse,
  ObligationCreatePayload,
  ObligationItem,
  RecommendationResponse,
  TransactionCreatePayload,
  TransactionItem,
} from "./types";

export function App() {
  const [apiBase, setApiBase] = useState(DEFAULT_API_BASE);
  const [fbUser, setFbUser] = useState<User | null>(null);
  const [devUid, setDevUid] = useState<string | null>(null);
  const [healthState, setHealthState] = useState<"waking" | "ok" | "err">("waking");
  const [healthNote, setHealthNote] = useState("Waking server…");

  const [budget, setBudget] = useState<BudgetResponse | null>(null);
  const [recommendation, setRecommendation] = useState<RecommendationResponse | null>(null);
  const [forecast, setForecast] = useState<ForecastResponse | null>(null);
  const [transactions, setTransactions] = useState<TransactionItem[]>([]);
  const [obligations, setObligations] = useState<ObligationItem[]>([]);
  const [loadingData, setLoadingData] = useState(false);
  const [globalError, setGlobalError] = useState<string | null>(null);
  const [privacyOpen, setPrivacyOpen] = useState(false);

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

  // Cold-start aware health ping
  useEffect(() => {
    let active = true;
    setHealthState("waking");
    setHealthNote("Waking server…");
    client
      .health()
      .then((res) => {
        if (!active) return;
        setHealthState("ok");
        setHealthNote(`API ${res.version} live`);
      })
      .catch(() => {
        if (!active) return;
        setHealthState("err");
        setHealthNote("API unreachable");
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
      const b = await client.getBudget().catch((err) => {
        if (err instanceof ApiError && err.status === 404) return null;
        throw err;
      });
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

  async function handleReverseTransaction(txId: string) {
    await client.reverseTransaction(txId);
    await refreshAll();
  }

  async function handleAddObligation(payload: ObligationCreatePayload) {
    await client.createObligation(payload);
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
    setBudget(null);
    setRecommendation(null);
    setForecast(null);
    setTransactions([]);
    setObligations([]);
  }

  const currency = budget?.currency ?? "INR";

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-badge" aria-hidden="true">
            <Shield size={20} />
          </div>
          <div>
            <h1>S.E.W.A. Finance</h1>
            <p>Deterministic daily safety caps · 20% savings protection</p>
          </div>
        </div>

        <div className="topbar-actions">
          <span className={`pill ${healthState}`} title={apiBase}>
            <Activity size={14} aria-hidden="true" />
            {healthNote}
          </span>

          {isSignedIn && (
            <>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={refreshAll}
                disabled={loadingData}
              >
                <RefreshCw size={15} aria-hidden="true" />
                Refresh
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => setPrivacyOpen(true)}
              >
                <SlidersHorizontal size={15} aria-hidden="true" />
                Privacy &amp; Export
              </button>
              <button type="button" className="btn btn-secondary" onClick={handleSignOut}>
                <LogOut size={15} aria-hidden="true" />
                Sign out
              </button>
            </>
          )}
        </div>
      </header>

      {globalError && (
        <div className="alert danger" role="alert" style={{ marginBottom: "1rem" }}>
          {globalError}
        </div>
      )}

      {!isSignedIn ? (
        <AuthPanel
          apiBase={apiBase}
          onApiBaseChange={setApiBase}
          onDevSignIn={(uid) => setDevUid(uid)}
        />
      ) : (
        <main className="grid-main">
          <CapHero
            recommendation={recommendation}
            forecast={forecast}
            currency={currency}
            loading={loadingData}
          />
          <BudgetForm budget={budget} onSave={handleSaveBudget} />
          <LedgerPanel
            currency={currency}
            hasBudget={Boolean(budget)}
            transactions={transactions}
            obligations={obligations}
            onAddTransaction={handleAddTransaction}
            onReverseTransaction={handleReverseTransaction}
            onAddObligation={handleAddObligation}
          />
        </main>
      )}

      <PrivacyDialog
        open={privacyOpen}
        onClose={() => setPrivacyOpen(false)}
        onExport={handleExport}
        onConsentChange={(granted) => client.setConsent(granted).then(() => undefined)}
        onDeleteAccount={async () => {
          await client.deleteAccount();
          await handleSignOut();
        }}
      />
    </div>
  );
}
