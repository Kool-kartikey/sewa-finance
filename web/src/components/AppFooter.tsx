import { ExternalLink } from "lucide-react";
import { BrandLogo } from "./BrandLogo";

interface AppFooterProps {
  onOpenCompliance: () => void;
  onOpenCustomize: () => void;
  onStartTour: () => void;
  onOpenPrivacy?: () => void;
  isSignedIn: boolean;
}

export function AppFooter({
  onOpenCompliance,
  onOpenCustomize,
  onStartTour,
  onOpenPrivacy,
  isSignedIn,
}: AppFooterProps) {
  return (
    <footer className="site-footer">
      <div className="footer-inner">
        <div className="footer-grid">
          <div className="footer-brand-col">
            <div className="footer-logo-row">
              <BrandLogo size={28} />
              <strong>S.E.W.A. Finance</strong>
              <span className="region-pill">India (INR)</span>
            </div>
            <p className="footer-summary">
              Built for Indian households and students to plan daily spending, protect monthly
              savings, and track upcoming bills with exact rupee and decimal precision.
            </p>
            <p className="footer-initiative">
              A{" "}
              <a
                href="https://kartikey-tiwari-iic.web.app/sewa"
                target="_blank"
                rel="noopener noreferrer"
                className="footer-sewa-link"
              >
                Project S.E.W.A.
                <ExternalLink size={12} aria-hidden="true" />
              </a>{" "}
              Initiative
            </p>
          </div>

          <div className="footer-col">
            <h3>Product</h3>
            <ul>
              <li>
                <button type="button" className="footer-text-btn" onClick={onStartTour}>
                  Interactive Walkthrough
                </button>
              </li>
              <li>
                <button type="button" className="footer-text-btn" onClick={onOpenCustomize}>
                  Theme &amp; Display Settings
                </button>
              </li>
              {isSignedIn && onOpenPrivacy && (
                <li>
                  <button type="button" className="footer-text-btn" onClick={onOpenPrivacy}>
                    Privacy, Export &amp; Account
                  </button>
                </li>
              )}
            </ul>
          </div>

          <div className="footer-col">
            <h3>Standards &amp; Trust</h3>
            <ul>
              <li>
                <button type="button" className="footer-text-btn" onClick={onOpenCompliance}>
                  DPDP Act 2023 &amp; Privacy Rights
                </button>
              </li>
              <li>
                <button type="button" className="footer-text-btn" onClick={onOpenCompliance}>
                  RBI Transparency Notice
                </button>
              </li>
              <li>
                <button type="button" className="footer-text-btn" onClick={onOpenCompliance}>
                  Accessibility (GIGW &amp; WCAG AA)
                </button>
              </li>
            </ul>
          </div>
        </div>

        <div className="footer-legal-bar">
          <span>
            Personal budgeting tool only. Not a bank, NBFC, or SEBI-registered investment advisor.
          </span>
          <span>No ad trackers. Exact integer rupee arithmetic. Built for India.</span>
        </div>
      </div>
    </footer>
  );
}
