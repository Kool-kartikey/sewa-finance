import { useState, type FormEvent } from "react";
import { signInWithEmailAndPassword, createUserWithEmailAndPassword } from "firebase/auth";
import { Check, KeyRound, LogIn } from "lucide-react";
import { getFirebaseAuth, isFirebaseConfigured } from "../firebase";
import { TypewriterText } from "./TypewriterText";

interface AuthPanelProps {
  apiBase: string;
  onApiBaseChange: (url: string) => void;
  onDevSignIn: (uid: string) => void;
}

export function AuthPanel({ apiBase, onApiBaseChange, onDevSignIn }: AuthPanelProps) {
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [devUid, setDevUid] = useState("demo-user");
  const [touched, setTouched] = useState<{ email?: boolean; password?: boolean }>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const emailInvalid = Boolean(touched.email && (!email.trim() || !email.includes("@")));
  const passwordInvalid = Boolean(touched.password && password.length < 6);

  async function handleFirebaseSubmit(e: FormEvent) {
    e.preventDefault();
    setTouched({ email: true, password: true });
    if (!email.trim() || !email.includes("@") || password.length < 6) {
      setError("Enter a valid email and a password of at least 6 characters.");
      return;
    }
    const auth = getFirebaseAuth();
    if (!auth) {
      setError("Firebase Web config is not set in .env. Use Dev Token mode for local testing.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      if (mode === "signin") {
        await signInWithEmailAndPassword(auth, email.trim(), password);
      } else {
        await createUserWithEmailAndPassword(auth, email.trim(), password);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setBusy(false);
    }
  }

  function handleDevSubmit(e: FormEvent) {
    e.preventDefault();
    const cleaned = devUid.trim();
    if (!cleaned) {
      setError("Enter a user ID for dev:<uid>.");
      return;
    }
    setError(null);
    onDevSignIn(cleaned);
  }

  return (
    <div className="auth-layout">
      <div className="auth-intro">
        <span className="region-badge-lg">India Edition (INR)</span>
        <h2 className="auth-headline">
          <TypewriterText
            text="Know what you can safely spend tomorrow."
            speedMs={34}
            startDelayMs={650}
          />
        </h2>
        <p className="auth-subcopy">
          Plan your monthly budget in exact rupees and decimals, set aside savings first, and keep upcoming bills
          covered without guesswork.
        </p>
        <ul className="auth-points">
          <li>
            <Check size={16} aria-hidden="true" />
            <span>20% monthly savings protected by default (adjustable 0% to 80%)</span>
          </li>
          <li>
            <Check size={16} aria-hidden="true" />
            <span>Essential food, medical, and utility bills reserved before daily limits</span>
          </li>
          <li>
            <Check size={16} aria-hidden="true" />
            <span>Private by design: zero ad trackers, instant CSV or JSON export</span>
          </li>
        </ul>
      </div>

      <section className="card auth-card" aria-labelledby="auth-title">
      <div className="card-header">
        <h2 id="auth-title" className="card-title">
          <LogIn size={18} aria-hidden="true" />
          {mode === "signin" ? "Sign in to S.E.W.A. Finance" : "Create your S.E.W.A. Finance account"}
        </h2>
      </div>

      {isFirebaseConfigured ? (
        <form onSubmit={handleFirebaseSubmit} noValidate>
          <div className="field">
            <label htmlFor="auth-email">Email</label>
            <input
              id="auth-email"
              name="email"
              type="email"
              required
              autoComplete="email"
              autoCapitalize="none"
              spellCheck={false}
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
                if (error) setError(null);
              }}
              onBlur={() => setTouched((t) => ({ ...t, email: true }))}
              aria-invalid={emailInvalid}
              aria-describedby={emailInvalid ? "auth-error" : undefined}
            />
          </div>

          <div className="field">
            <label htmlFor="auth-password">Password</label>
            <input
              id="auth-password"
              name="password"
              type="password"
              required
              minLength={6}
              autoComplete={mode === "signin" ? "current-password" : "new-password"}
              value={password}
              onChange={(e) => {
                setPassword(e.target.value);
                if (error) setError(null);
              }}
              onBlur={() => setTouched((t) => ({ ...t, password: true }))}
              aria-invalid={passwordInvalid}
              aria-describedby={passwordInvalid ? "auth-error" : "pw-hint"}
            />
            <span id="pw-hint" className="hint">Minimum 6 characters.</span>
          </div>

          {error && (
            <p id="auth-error" className="error-text" role="alert" aria-live="polite">
              {error}
            </p>
          )}

          <div style={{ display: "flex", gap: "0.65rem", flexWrap: "wrap", marginTop: "0.75rem" }}>
            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? "Signing in..." : mode === "signin" ? "Sign in" : "Create account"}
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => {
                setMode((m) => (m === "signin" ? "signup" : "signin"));
                setError(null);
              }}
            >
              {mode === "signin" ? "Need an account? Sign up" : "Have an account? Sign in"}
            </button>
          </div>
        </form>
      ) : (
        <form onSubmit={handleDevSubmit}>
          <div className="alert info" style={{ marginTop: 0, marginBottom: "1rem" }}>
            <KeyRound size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
            <div>
              Firebase Web keys are not set in <code>web/.env</code>. Use <strong>Dev Token Mode</strong> against a local API (<code>SEWA_AUTH_MODE=dev</code>), or add your Firebase Web config to <code>web/.env</code> for production Render auth.
            </div>
          </div>

          <div className="field">
            <label htmlFor="dev-uid">Local Dev User ID</label>
            <input
              id="dev-uid"
              name="devUid"
              type="text"
              required
              autoCapitalize="none"
              spellCheck={false}
              value={devUid}
              onChange={(e) => setDevUid(e.target.value)}
            />
            <span className="hint">Sends header <code>Authorization: Bearer dev:&lt;uid&gt;</code>.</span>
          </div>

          {error && (
            <p className="error-text" role="alert" aria-live="polite">
              {error}
            </p>
          )}

          <button type="submit" className="btn btn-primary">
            Continue in Dev Mode
          </button>
        </form>
      )}

      <details style={{ marginTop: "1rem", fontSize: "0.8rem", color: "var(--text-muted)" }}>
        <summary style={{ cursor: "pointer" }}>Advanced connection settings</summary>
        <div className="field" style={{ marginTop: "0.65rem", marginBottom: 0 }}>
          <label htmlFor="api-base-url">Backend API URL</label>
          <input
            id="api-base-url"
            name="apiBase"
            type="url"
            value={apiBase}
            onChange={(e) => onApiBaseChange(e.target.value)}
            autoCapitalize="none"
            spellCheck={false}
          />
        </div>
      </details>
    </section>
    </div>
  );
}
