import { usePreferences } from "../preferences";

interface SewaShowcaseBadgeProps {
  className?: string;
}

/**
 * Mode-aware Project S.E.W.A. showcase badge (switches between sewa-light.svg
 * and sewa-dark.svg based on the active light/dark color scheme).
 */
export function SewaShowcaseBadge({ className = "" }: SewaShowcaseBadgeProps) {
  const { resolvedScheme } = usePreferences();
  const src = resolvedScheme === "dark" ? "/logos/sewa-dark.svg" : "/logos/sewa-light.svg";

  return (
    <a
      href="https://kartikey-tiwari-iic.web.app/sewa"
      target="_blank"
      rel="noopener noreferrer"
      className={`sewa-showcase-badge ${className}`.trim()}
      aria-label="Also featured on Project S.E.W.A."
      title="Visit Project S.E.W.A. section"
    >
      <img
        src={src}
        alt="Also featured on Project S.E.W.A."
        width={230}
        height={60}
        decoding="async"
      />
    </a>
  );
}
