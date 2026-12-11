import { useEffect, useState } from "react";
import { usePreferences } from "../preferences";
import { playTypewriterTick } from "../sound";

interface TypewriterTextProps {
  text: string;
  speedMs?: number;
  startDelayMs?: number;
  showCursor?: boolean;
}

/**
 * Accessible letter-by-letter typewriter reveal with optional Web Audio key-click.
 * Screen readers read the full phrase via aria-label; reduced-motion skips animation.
 */
export function TypewriterText({
  text,
  speedMs = 36,
  startDelayMs = 650,
  showCursor = true,
}: TypewriterTextProps) {
  const { soundEnabled } = usePreferences();
  const [count, setCount] = useState(() => {
    if (typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return text.length;
    }
    return 0;
  });

  useEffect(() => {
    if (typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setCount(text.length);
      return;
    }

    setCount(0);
    let intervalId: number | undefined;
    const delayId = window.setTimeout(() => {
      intervalId = window.setInterval(() => {
        setCount((prev) => {
          const next = prev + 1;
          if (next <= text.length) {
            const ch = text[next - 1];
            if (soundEnabled && ch && ch !== " ") {
              playTypewriterTick();
            }
          }
          if (next >= text.length && intervalId !== undefined) {
            window.clearInterval(intervalId);
          }
          return Math.min(text.length, next);
        });
      }, speedMs);
    }, startDelayMs);

    return () => {
      window.clearTimeout(delayId);
      if (intervalId !== undefined) {
        window.clearInterval(intervalId);
      }
    };
  }, [text, speedMs, startDelayMs, soundEnabled]);

  const done = count >= text.length;

  return (
    <span aria-label={text}>
      <span aria-hidden="true">
        {text.slice(0, count)}
        {showCursor && !done && <span className="typewriter-cursor">|</span>}
      </span>
    </span>
  );
}
