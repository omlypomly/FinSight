// Turning the model's raw feature values back into plain language.
//
// The backend stores features on the scale the model uses (logs, smoothed
// rarities). These helpers undo those transforms so the detail drawer can say
// "12× their usual" instead of "2.48". Pure functions, so they are unit tested.

import type { FeatureValue } from "./api";

export interface DisplayFeature {
  name: string;
  label: string;
  value: string;
  description: string;
  /** True when the value is far from this customer's normal behaviour. */
  unusual: boolean;
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

function ratio(logRatio: number): string {
  const x = Math.exp(logRatio);
  if (x >= 10) return `${Math.round(x)}× usual`;
  if (x >= 1.05 || x <= 0.95) return `${x.toFixed(1)}× usual`;
  return "about usual";
}

function share(rarity: number): string {
  // rarity = -log(smoothed share), so share = e^-rarity.
  const pct = Math.exp(-rarity) * 100;
  return pct < 1 ? "under 1% of past purchases" : `~${Math.round(pct)}% of past purchases`;
}

function duration(minutes: number): string {
  if (minutes < 60) return `${Math.round(minutes)} min`;
  if (minutes < 60 * 48) return `${(minutes / 60).toFixed(1)} h`;
  return `${Math.round(minutes / 1440)} days`;
}

const yesNo = (v: number) => (v >= 0.5 ? "Yes" : "No");

type Formatter = { label: string; format: (v: number) => string; unusual: (v: number) => boolean };

const FORMATTERS: Record<string, Formatter> = {
  log_amount: { label: "Amount", format: (v) => `$${Math.expm1(v).toFixed(2)}`, unusual: () => false },
  amount_vs_category: { label: "vs. usual in category", format: ratio, unusual: (v) => Math.exp(v) >= 5 },
  amount_vs_customer: { label: "vs. usual overall", format: ratio, unusual: (v) => Math.exp(v) >= 5 },
  hour_rarity: { label: "Time of day", format: share, unusual: (v) => Math.exp(-v) < 0.05 },
  category_rarity: { label: "Category", format: share, unusual: (v) => Math.exp(-v) < 0.05 },
  merchant_is_new: { label: "New merchant", format: yesNo, unusual: (v) => v >= 0.5 },
  country_is_new: { label: "New country", format: yesNo, unusual: (v) => v >= 0.5 },
  is_foreign: { label: "Abroad", format: yesNo, unusual: () => false },
  is_online: { label: "Online", format: yesNo, unusual: () => false },
  is_round_amount: { label: "Round amount", format: yesNo, unusual: (v) => v >= 0.5 },
  txns_last_1h: { label: "Purchases, last hour", format: (v) => plural(Math.round(v), "purchase"), unusual: (v) => v >= 3 },
  txns_last_24h: { label: "Purchases, last 24 h", format: (v) => plural(Math.round(v), "purchase"), unusual: (v) => v >= 8 },
  same_merchant_last_1h: {
    label: "Same merchant, last hour",
    format: (v) => plural(Math.round(v), "purchase"),
    unusual: (v) => v >= 2,
  },
  log_minutes_since_prev: {
    label: "Since previous purchase",
    format: (v) => duration(Math.expm1(v)),
    unusual: (v) => Math.expm1(v) < 10,
  },
  country_switch_speed: {
    // speed = 1 / (1 + hours), so hours = 1/speed - 1.
    label: "Other country, in store",
    format: (v) => (v > 0 ? `${(1 / v - 1).toFixed(1)} h earlier` : "No"),
    unusual: (v) => v > 0 && 1 / v - 1 < 6,
  },
};

export function describeFeatures(features: FeatureValue[]): DisplayFeature[] {
  return features.map((f) => {
    const fmt = FORMATTERS[f.name];
    if (!fmt) return { name: f.name, label: f.name, value: f.value.toFixed(3), description: f.description, unusual: false };
    return { name: f.name, label: fmt.label, value: fmt.format(f.value), description: f.description, unusual: fmt.unusual(f.value) };
  });
}

/** "Top 0.4%" style wording for a percentile of training scores. */
export function rarityLabel(percentile: number): string {
  const top = 100 - percentile;
  if (top <= 0.05) return "Higher than every training purchase";
  if (top < 1) return `Top ${top.toFixed(1)}% of training purchases`;
  return `Higher than ${Math.floor(percentile)}% of training purchases`;
}

/** Width (0 to 100) for a score bar. Scores sit in roughly 0.35 to 0.8. */
export function scoreBarWidth(score: number): number {
  return Math.max(0, Math.min(100, ((score - 0.35) / 0.45) * 100));
}

/** "Purchases, last hour: 6 purchases" style wording for one feature value. */
export function reasonText(name: string, value: number): { label: string; value: string } {
  const fmt = FORMATTERS[name];
  if (!fmt) return { label: name, value: value.toFixed(3) };
  return { label: fmt.label, value: fmt.format(value) };
}

export interface ContributionBar {
  name: string;
  label: string;
  value: string;
  typical: string;
  contribution: number;
  /** Bar length, 0 to 100, relative to the largest absolute contribution. */
  width: number;
  direction: "up" | "down";
}

/**
 * Bars for the "why this score" chart. Keeps the ``limit`` largest pushes
 * (up or down) and folds the rest into one "other features" entry, so the
 * bars still add up to the score gap.
 */
export function contributionBars(
  contributions: { name: string; value: number; typical: number; contribution: number }[],
  limit = 5,
): { bars: ContributionBar[]; rest: number } {
  const sorted = [...contributions].sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution));
  const shown = sorted.slice(0, limit);
  const rest = sorted.slice(limit).reduce((s, c) => s + c.contribution, 0);
  const max = Math.max(...shown.map((c) => Math.abs(c.contribution)), Math.abs(rest), 1e-9);
  const bars = shown.map((c) => {
    const now = reasonText(c.name, c.value);
    return {
      name: c.name,
      label: now.label,
      value: now.value,
      typical: reasonText(c.name, c.typical).value,
      contribution: c.contribution,
      width: (Math.abs(c.contribution) / max) * 100,
      direction: c.contribution >= 0 ? ("up" as const) : ("down" as const),
    };
  });
  return { bars, rest };
}

/** Signed score change with three decimals: "+0.142" / "−0.010". */
export function signed(x: number): string {
  const v = Math.abs(x).toFixed(3);
  return x < 0 ? `\u2212${v}` : `+${v}`;
}
