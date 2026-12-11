import { useEffect, useRef, useState } from "react";
import { Download, ShieldAlert, Trash2 } from "lucide-react";

interface PrivacyDialogProps {
  open: boolean;
  onClose: () => void;
  onExport: (format: "csv" | "json") => Promise<void>;
  onConsentChange: (granted: boolean) => Promise<void>;
  onDeleteAccount: () => Promise<void>;
  onOpenCompliance?: () => void;
}

export function PrivacyDialog({
  open,
  onClose,
  onExport,
  onConsentChange,
  onDeleteAccount,
  onOpenCompliance,
}: PrivacyDialogProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const [consent, setConsent] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  useEffect(() => {
    const el = dialogRef.current;
    if (!el) return;
    if (open && !el.open) {
      el.showModal();
    } else if (!open && el.open) {
      el.close();
    }
  }, [open]);

  function handleDialogClose() {
    if (dialogRef.current) {
      dialogRef.current.returnValue = "";
    }
    setConfirmDelete(false);
    setStatusMsg(null);
    onClose();
  }

  async function handleExport(fmt: "csv" | "json") {
    setBusy(true);
    setStatusMsg(null);
    try {
      await onExport(fmt);
      setStatusMsg(`Exported ledger as ${fmt.toUpperCase()}.`);
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Export failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleConsentToggle(next: boolean) {
    setConsent(next);
    setBusy(true);
    try {
      await onConsentChange(next);
      setStatusMsg(`Research sharing consent ${next ? "granted" : "revoked"}.`);
    } catch (err) {
      setConsent(!next);
      setStatusMsg(err instanceof Error ? err.message : "Failed to update consent.");
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete() {
    setBusy(true);
    try {
      await onDeleteAccount();
      handleDialogClose();
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Account deletion failed.");
      setBusy(false);
    }
  }

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="privacy-dialog-title"
      closedby="any"
      onClose={handleDialogClose}
    >
      <div className="card-header" style={{ marginBottom: "0.75rem" }}>
        <h2 id="privacy-dialog-title" className="card-title">
          <ShieldAlert size={18} aria-hidden="true" />
          Privacy, Export &amp; Account
        </h2>
      </div>

      <p className="hint" style={{ marginTop: 0, marginBottom: "0.85rem" }}>
        Under India&apos;s <strong>DPDP Act, 2023</strong> and <strong>GDPR</strong>, you control
        research consent, may export your full ledger anytime, and can permanently erase your account.
        {onOpenCompliance && (
          <>
            {" "}
            <button
              type="button"
              className="inline-link-btn"
              onClick={() => {
                handleDialogClose();
                onOpenCompliance();
              }}
            >
              View compliance details
            </button>
          </>
        )}
      </p>

      <div className="checkbox-row">
        <input
          id="research-consent"
          type="checkbox"
          checked={consent}
          disabled={busy}
          onChange={(e) => handleConsentToggle(e.target.checked)}
        />
        <label htmlFor="research-consent">
          Allow anonymized data sharing for financial research
        </label>
      </div>

      <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap", marginBottom: "1rem" }}>
        <button
          type="button"
          className="btn btn-secondary"
          disabled={busy}
          onClick={() => handleExport("csv")}
        >
          <Download size={15} aria-hidden="true" /> Export CSV
        </button>
        <button
          type="button"
          className="btn btn-secondary"
          disabled={busy}
          onClick={() => handleExport("json")}
        >
          <Download size={15} aria-hidden="true" /> Export JSON
        </button>
      </div>

      {!confirmDelete ? (
        <button
          type="button"
          className="btn btn-danger"
          disabled={busy}
          onClick={() => setConfirmDelete(true)}
        >
          <Trash2 size={15} aria-hidden="true" /> Delete My Account &amp; Data
        </button>
      ) : (
        <div className="alert danger" role="alert">
          <div>
            <strong>Permanently delete all your ledger data?</strong>
            <p className="hint" style={{ color: "#fecaca", margin: "0.25rem 0 0.6rem" }}>
              This cannot be undone.
            </p>
            <div style={{ display: "flex", gap: "0.5rem" }}>
              <button
                type="button"
                className="btn btn-secondary"
                autoFocus
                disabled={busy}
                onClick={() => setConfirmDelete(false)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-danger"
                disabled={busy}
                onClick={handleDelete}
              >
                Confirm Delete
              </button>
            </div>
          </div>
        </div>
      )}

      {statusMsg && (
        <p className="hint" role="status" aria-live="polite" style={{ marginTop: "0.75rem" }}>
          {statusMsg}
        </p>
      )}

      <div className="dialog-actions">
        <button type="button" className="btn btn-secondary" onClick={handleDialogClose}>
          Close
        </button>
      </div>
    </dialog>
  );
}
