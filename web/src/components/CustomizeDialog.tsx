import { useEffect, useRef } from "react";
import { Compass, Monitor, Moon, RotateCcw, Sliders, Sun } from "lucide-react";
import { usePreferences, type ColorSchemePref, type DensityMode } from "../preferences";
import type { NumberFormatMode } from "../money";

interface CustomizeDialogProps {
  open: boolean;
  onClose: () => void;
  onStartTour: () => void;
}

export function CustomizeDialog({ open, onClose, onStartTour }: CustomizeDialogProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const {
    scheme,
    systemScheme,
    setScheme,
    numberFormat,
    setNumberFormat,
    density,
    setDensity,
    resetPreferences,
  } = usePreferences();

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

  const schemeOptions: { value: ColorSchemePref; label: string; icon: typeof Sun }[] = [
    { value: "system", label: `System (${systemScheme === "dark" ? "Dark" : "Light"})`, icon: Monitor },
    { value: "light", label: "Light", icon: Sun },
    { value: "dark", label: "Dark", icon: Moon },
  ];

  const numOptions: { value: NumberFormatMode; label: string; example: string }[] = [
    { value: "auto", label: "India Default (en-IN)", example: "1,00,000.00" },
    { value: "en-IN", label: "Indian Lakhs/Crores", example: "1,00,000.00" },
    { value: "en-US", label: "International", example: "100,000.00" },
  ];

  const densityOptions: { value: DensityMode; label: string }[] = [
    { value: "comfortable", label: "Comfortable" },
    { value: "compact", label: "Compact" },
  ];

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="customize-dialog-title"
      {...({ closedby: "any" } as Record<string, string>)}
      onClose={handleClose}
    >
      <div className="card-header" style={{ marginBottom: "0.85rem" }}>
        <h2 id="customize-dialog-title" className="card-title">
          <Sliders size={18} aria-hidden="true" />
          Display Preferences
        </h2>
      </div>

      <div className="pref-section">
        <span className="pref-label">Theme</span>
        <div className="segmented-group" role="group" aria-label="Color theme">
          {schemeOptions.map((opt) => {
            const Icon = opt.icon;
            const active = scheme === opt.value;
            return (
              <button
                key={opt.value}
                type="button"
                className={`btn btn-sm ${active ? "btn-primary" : "btn-secondary"}`}
                aria-pressed={active}
                onClick={() => setScheme(opt.value)}
              >
                <Icon size={14} aria-hidden="true" />
                {opt.label}
              </button>
            );
          })}
        </div>
      </div>

      <div className="pref-section">
        <span className="pref-label">Number Format</span>
        <div className="segmented-group" role="group" aria-label="Number format">
          {numOptions.map((opt) => {
            const active = numberFormat === opt.value;
            return (
              <button
                key={opt.value}
                type="button"
                className={`btn btn-sm ${active ? "btn-primary" : "btn-secondary"}`}
                aria-pressed={active}
                onClick={() => setNumberFormat(opt.value)}
                title={opt.example}
              >
                {opt.label}
              </button>
            );
          })}
        </div>
        <span className="hint">
          Example: {numberFormat === "en-US" ? "₹100,000.00" : "₹1,00,000.00"}
        </span>
      </div>

      <div className="pref-section">
        <span className="pref-label">Spacing</span>
        <div className="segmented-group" role="group" aria-label="Spacing density">
          {densityOptions.map((opt) => {
            const active = density === opt.value;
            return (
              <button
                key={opt.value}
                type="button"
                className={`btn btn-sm ${active ? "btn-primary" : "btn-secondary"}`}
                aria-pressed={active}
                onClick={() => setDensity(opt.value)}
              >
                {opt.label}
              </button>
            );
          })}
        </div>
      </div>

      <div className="pref-section" style={{ display: "flex", gap: "0.55rem", flexWrap: "wrap" }}>
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          onClick={() => {
            handleClose();
            onStartTour();
          }}
        >
          <Compass size={14} aria-hidden="true" />
          Open Quick Guide
        </button>
        <button type="button" className="btn btn-secondary btn-sm" onClick={resetPreferences}>
          <RotateCcw size={14} aria-hidden="true" />
          Reset All
        </button>
      </div>

      <div className="dialog-actions">
        <button type="button" className="btn btn-primary" onClick={handleClose}>
          Done
        </button>
      </div>
    </dialog>
  );
}
