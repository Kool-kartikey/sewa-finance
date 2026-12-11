import { useEffect, useId, useRef, useState } from "react";
import { HelpCircle } from "lucide-react";

interface InfoTipProps {
  label: string;
  text: string;
}

/**
 * Accessible toggletip using the native Popover API.
 * Uses popover="auto" for reliable light-dismiss and Escape closing across browsers.
 */
export function InfoTip({ label, text }: InfoTipProps) {
  const id = useId();
  const popoverId = `tip-${id.replace(/:/g, "")}`;
  const popoverRef = useRef<HTMLDivElement | null>(null);
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    const el = popoverRef.current;
    if (!el) return;
    const onToggle = (e: Event) => {
      const te = e as ToggleEvent;
      setExpanded(te.newState === "open");
    };
    el.addEventListener("toggle", onToggle);
    return () => el.removeEventListener("toggle", onToggle);
  }, []);

  return (
    <span className="infotip-wrap">
      <button
        type="button"
        className="infotip-btn"
        aria-label={label}
        aria-expanded={expanded}
        {...({ popovertarget: popoverId, popovertargetaction: "toggle" } as Record<string, string>)}
      >
        <HelpCircle size={14} aria-hidden="true" />
      </button>
      <div
        ref={popoverRef}
        id={popoverId}
        role="tooltip"
        className="infotip-popover"
        {...({ popover: "auto" } as Record<string, string>)}
      >
        {text}
      </div>
    </span>
  );
}
