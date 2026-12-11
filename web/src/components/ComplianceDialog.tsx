import { useEffect, useRef } from "react";
import { Scale } from "lucide-react";

interface ComplianceDialogProps {
  open: boolean;
  onClose: () => void;
}

export function ComplianceDialog({ open, onClose }: ComplianceDialogProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);

  useEffect(() => {
    const el = dialogRef.current;
    if (!el) return;
    if (open && !el.open) {
      el.showModal();
    } else if (!open && el.open) {
      el.close();
    }
  }, [open]);

  function handleClose() {
    if (dialogRef.current) {
      dialogRef.current.returnValue = "";
    }
    onClose();
  }

  return (
    <dialog
      ref={dialogRef}
      className="dialog-wide"
      aria-labelledby="compliance-dialog-title"
      {...({ closedby: "any" } as Record<string, string>)}
      onClose={handleClose}
    >
      <div className="card-header" style={{ marginBottom: "0.75rem" }}>
        <h2 id="compliance-dialog-title" className="card-title">
          <Scale size={18} aria-hidden="true" />
          Indian &amp; Global Standards
        </h2>
      </div>

      <div className="compliance-grid">
        <section className="compliance-box">
          <h3>Indian Guidelines (Primary Region)</h3>
          <ul>
            <li>
              <strong>DPDP Act, 2023:</strong> Explicit opt-in consent for optional research
              sharing (unchecked by default), purpose-limited ledger storage, instant CSV/JSON
              export, and permanent account deletion under Privacy &amp; Export.
            </li>
            <li>
              <strong>RBI FinTech Transparency:</strong> S.E.W.A. Finance is a personal budgeting
              calculator. It is not a bank, NBFC, payment app, or investment advisor. Forecasts
              never change your daily spending limit.
            </li>
            <li>
              <strong>GIGW &amp; RPwD Act, 2016 (IS 17802):</strong> Skip-to-content link, keyboard
              navigation, clear headings, and AA-grade contrast in both Light and Dark modes.
            </li>
            <li>
              <strong>Indian Currency &amp; Grouping:</strong> Built for INR (₹) with{" "}
              <code>en-IN</code> lakh/crore formatting and exact rupee-decimal calculations.
            </li>
          </ul>
        </section>

        <section className="compliance-box">
          <h3>Global Standards</h3>
          <ul>
            <li>
              <strong>WCAG 2.2 Level AA:</strong> Visible keyboard focus rings, reduced-motion
              support, clean mobile reflow down to 320px, and aligned tabular numerals.
            </li>
            <li>
              <strong>GDPR &amp; CCPA:</strong> No third-party ad trackers, strict per-user data
              isolation, full data portability, and right to erasure.
            </li>
            <li>
              <strong>ISO 4217 &amp; Exact Arithmetic:</strong> All calculations run in exact
              integer currency units with downward rounding on daily limits and zero
              double-counting of internal transfers.
            </li>
          </ul>
        </section>
      </div>

      <p className="hint" style={{ marginTop: "0.85rem" }}>
        You can export or delete your ledger anytime from <strong>Privacy &amp; Export</strong>.
        Currently configured for the India region, with additional regional editions planned.
      </p>

      <div className="dialog-actions">
        <button type="button" className="btn btn-primary" onClick={handleClose}>
          Close
        </button>
      </div>
    </dialog>
  );
}
