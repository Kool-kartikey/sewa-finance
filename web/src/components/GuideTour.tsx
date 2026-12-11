import { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, CheckCircle2, Compass, Sparkles, X } from "lucide-react";

interface TourStep {
  title: string;
  sectionId?: string;
  body: string;
  tip: string;
}

const TOUR_STEPS: TourStep[] = [
  {
    title: "1. Set your monthly budget and savings goal",
    sectionId: "budget-heading",
    body: "Enter your monthly income, start and end dates, and how much you want to save. By default, 20% of your income is set aside first, and you can adjust it between 0% and 80% anytime.",
    tip: "Tip: Never log transfers between your own bank accounts as income.",
  },
  {
    title: "2. Check tomorrow's safe spending limit",
    sectionId: "cap-heading",
    body: "Your daily limit is calculated after keeping your savings target, essential needs, and upcoming bills safe. The final number is always rounded down for extra safety.",
    tip: "Note: Spending forecasts are only a guide and never increase your daily limit.",
  },
  {
    title: "3. Record daily expenses and upcoming bills",
    sectionId: "tx-heading",
    body: "Log expenses (mark food, medical, or utilities as essential), earned income, or account transfers. Add rent, electricity, or EMIs under Mandatory Obligations so money is reserved before the due date.",
    tip: "Tip: If you make an entry mistake, click Reverse instead of deleting records.",
  },
  {
    title: "4. Customize display and manage your data",
    body: "Switch between Light and Dark mode, choose Indian (1,00,000.00) or International number grouping, and export your full ledger as CSV or JSON anytime.",
    tip: "Aligned with India's DPDP Act 2023 and WCAG 2.2 AA accessibility standards.",
  },
];

interface GuideTourProps {
  open: boolean;
  onClose: (completed: boolean) => void;
}

export function GuideTour({ open, onClose }: GuideTourProps) {
  const [stepIndex, setStepIndex] = useState(0);
  const step = TOUR_STEPS[stepIndex];
  const isLast = stepIndex === TOUR_STEPS.length - 1;

  useEffect(() => {
    if (open) {
      setStepIndex(0);
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    if (step.sectionId) {
      const target = document.getElementById(step.sectionId);
      const card = target?.closest("section");
      if (card) {
        card.classList.add("tour-highlight");
        card.scrollIntoView({ behavior: "smooth", block: "nearest" });
        return () => card.classList.remove("tour-highlight");
      }
    }
  }, [open, step.sectionId]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <aside
      className="tour-bar"
      role="dialog"
      aria-modal="false"
      aria-labelledby="tour-step-title"
    >
      <div className="tour-bar-head">
        <div className="tour-badge">
          <Compass size={15} aria-hidden="true" />
          <span>
            Quick Guide (Step {stepIndex + 1} of {TOUR_STEPS.length})
          </span>
        </div>
        <button
          type="button"
          className="tour-close"
          onClick={() => onClose(false)}
          aria-label="Close guide"
        >
          <X size={16} aria-hidden="true" />
        </button>
      </div>

      <h2 id="tour-step-title" className="tour-title">
        {step.title}
      </h2>
      <p className="tour-body">{step.body}</p>
      <p className="tour-tip">{step.tip}</p>

      <div className="tour-footer">
        <div className="tour-dots" aria-hidden="true">
          {TOUR_STEPS.map((s, idx) => (
            <span key={s.title} className={`tour-dot ${idx === stepIndex ? "active" : ""}`} />
          ))}
        </div>
        <div className="tour-actions">
          {stepIndex > 0 && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setStepIndex((i) => Math.max(0, i - 1))}
            >
              <ArrowLeft size={14} aria-hidden="true" />
              Back
            </button>
          )}
          {!isLast ? (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => setStepIndex((i) => Math.min(TOUR_STEPS.length - 1, i + 1))}
            >
              Next
              <ArrowRight size={14} aria-hidden="true" />
            </button>
          ) : (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => onClose(true)}
            >
              <CheckCircle2 size={14} aria-hidden="true" />
              Done
            </button>
          )}
        </div>
      </div>
    </aside>
  );
}

interface WelcomeBannerProps {
  visible: boolean;
  onStartTour: () => void;
  onDismiss: () => void;
}

export function WelcomeBanner({ visible, onStartTour, onDismiss }: WelcomeBannerProps) {
  if (!visible) return null;

  return (
    <div className="welcome-banner" role="region" aria-label="Quick start guide">
      <div className="welcome-banner-copy">
        <Sparkles size={17} aria-hidden="true" className="welcome-icon" />
        <div>
          <strong>New here?</strong>{" "}
          <span>
            Take a 60-second walkthrough to learn how daily spending limits, savings protection, and bill reserves work.
          </span>
        </div>
      </div>
      <div className="welcome-banner-actions">
        <button type="button" className="btn btn-primary btn-sm" onClick={onStartTour}>
          <Compass size={14} aria-hidden="true" />
          Start Guide
        </button>
        <button type="button" className="btn btn-secondary btn-sm" onClick={onDismiss}>
          Dismiss
        </button>
      </div>
    </div>
  );
}
