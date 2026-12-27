// Light and dark theme. The palette itself lives in styles.css: the theme is one
// attribute on <html>, and everything that needs a colour in JavaScript (Plotly)
// reads the same CSS variables, so there is no second palette to keep in step.

import { useMemo, useSyncExternalStore } from "react";
import { prefersReducedMotion } from "./motion";

export type Theme = "light" | "dark";

/** index.html reads this key before the first paint, so a reload never flashes the wrong theme. */
export const THEME_KEY = "finsight-theme";

/** Light is the designed default; only an explicit saved "dark" changes it. */
export const parseTheme = (saved: string | null | undefined): Theme => (saved === "dark" ? "dark" : "light");
export const otherTheme = (t: Theme): Theme => (t === "dark" ? "light" : "dark");

const listeners = new Set<() => void>();
const current = (): Theme => parseTheme(document.documentElement.dataset.theme);

function apply(theme: Theme) {
  document.documentElement.dataset.theme = theme;
  listeners.forEach((notify) => notify());
}

function subscribe(notify: () => void) {
  // Another tab changed the theme: follow it.
  const onStorage = (e: StorageEvent) => e.key === THEME_KEY && apply(parseTheme(e.newValue));
  listeners.add(notify);
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(notify);
    window.removeEventListener("storage", onStorage);
  };
}

export function setTheme(theme: Theme) {
  try {
    localStorage.setItem(THEME_KEY, theme);
  } catch {
    // Storage can be blocked (private windows); the theme still applies to this visit.
  }
  if (!document.startViewTransition || prefersReducedMotion()) return apply(theme);
  // Cross-fade the page as one image. Waiting a tick lets the charts redraw first.
  document.startViewTransition(async () => {
    apply(theme);
    await new Promise((resolve) => setTimeout(resolve));
  });
}

export const useTheme = (): Theme => useSyncExternalStore(subscribe, current);

const CHART_VARS = {
  text: "--text",
  text2: "--text-2",
  muted: "--muted",
  accent: "--accent",
  accentBand: "--accent-soft",
  risk: "--danger",
  riskBand: "--danger-soft",
  neutral: "--neutral-mark",
  grid: "--track",
  surface: "--surface",
  border: "--border-strong",
} as const;

export type ChartColors = Record<keyof typeof CHART_VARS, string>;

/** The current theme's colours for Plotly, which can't read CSS variables itself. */
export function useChartColors(): ChartColors {
  const theme = useTheme();
  return useMemo(() => {
    const css = getComputedStyle(document.documentElement);
    return Object.fromEntries(
      Object.entries(CHART_VARS).map(([name, v]) => [name, css.getPropertyValue(v).trim()]),
    ) as ChartColors;
    // The variables change with the theme attribute, not with anything React can see.
  }, [theme]);
}
