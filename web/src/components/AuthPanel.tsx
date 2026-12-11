import { useState, type FormEvent } from "react";
import { signInWithEmailAndPassword, createUserWithEmailAndPassword } from "firebase/auth";
import { KeyRound, LogIn } from "lucide-react";
import { getFirebaseAuth, isFirebaseConfigured } from "../firebase";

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
    <section className="card" style={{ maxWidth: 520, margin: "2rem auto" }} aria-labelledby="auth-title">
      <div className="card-header">
        <h2 id="auth-title" className="card-title">
          <LogIn size={18} aria-hidden="true" />
          Sign in to S.E.W.A. Finance
        </h2>
      </div>

      <div className="field">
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
        <span className="hint">Defaults to your live Render deployment.</span>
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
    </section>
  );
}
