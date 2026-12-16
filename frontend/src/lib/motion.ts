// Small motion helpers. Every animation here is decoration on top of real
// values: it never changes what number is shown once it settles.


export const easeOutCubic = (t: number) => 1 - Math.pow(1 - Math.min(Math.max(t, 0), 1), 3);

/** Value at progress ``t`` (0 to 1) of an eased move from ``from`` to ``to``. */
export function tween(from: number, to: number, t: number): number {
  return from + (to - from) * easeOutCubic(t);
}

export function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}
