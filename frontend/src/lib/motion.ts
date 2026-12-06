// Small motion helpers. Every animation here is decoration on top of real
// values: it never changes what number is shown once it settles.

import { useEffect, useRef, useState } from "react";

export const easeOutCubic = (t: number) => 1 - Math.pow(1 - Math.min(Math.max(t, 0), 1), 3);

/** Value at progress ``t`` (0 to 1) of an eased move from ``from`` to ``to``. */
export function tween(from: number, to: number, t: number): number {
  return from + (to - from) * easeOutCubic(t);
}

export function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

/**
 * Animate a number towards ``target`` whenever it changes (a "ticker" roll).
 * With reduced motion, or in tests without requestAnimationFrame, it jumps.
 */
export function useCountUp(target: number, durationMs = 900): number {
  const [shown, setShown] = useState(() => (prefersReducedMotion() ? target : 0));
  const from = useRef(shown);

  useEffect(() => {
    if (prefersReducedMotion() || typeof requestAnimationFrame === "undefined") {
      setShown(target);
      return;
    }
    const start = performance.now();
    const origin = from.current;
    let frame = 0;
    const step = (now: number) => {
      const t = (now - start) / durationMs;
      const v = t >= 1 ? target : tween(origin, target, t);
      from.current = v;
      setShown(v);
      if (t < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [target, durationMs]);

  return shown;
}
