// Pure helpers for the reporting centre, kept out of the page so they are unit-tested.

import type { Report } from "./api";

export const pctOrDash = (v: number | null | undefined, digits = 1) =>
  v == null ? "–" : `${(v * 100).toFixed(digits)}%`;

/** Weekly bars (confirmed, false alarm, open) plus confirmed precision on a second axis. */
export function weeklyFigure(
  weeks: Report["weeks"],
  colors: { fraud: string; legit: string; open: string; line: string },
): Record<string, unknown>[] {
  const x = weeks.map((w) => w.week_start);
  const bar = (name: string, y: number[], color: string) => ({
    type: "bar", name, x, y, marker: { color }, hovertemplate: `%{y} ${name.toLowerCase()}<extra></extra>`,
  });
  return [
    bar("Confirmed fraud", weeks.map((w) => w.confirmed_fraud), colors.fraud),
    bar("False alarms", weeks.map((w) => w.false_alarms), colors.legit),
    bar("Open", weeks.map((w) => w.open), colors.open),
    {
      type: "scatter", mode: "lines+markers", name: "Confirmed precision", x, yaxis: "y2",
      y: weeks.map((w) => w.precision), line: { color: colors.line, width: 1.5 }, marker: { size: 4 },
      connectgaps: false, hovertemplate: "%{y:.0%} precision<extra></extra>",
    },
  ];
}

/** Share of reviewed alerts in a breakdown row that were confirmed, for a bar width (0 to 100). */
export function precisionWidth(confirmed: number, reviewed: number): number {
  return reviewed > 0 ? Math.round((confirmed / reviewed) * 100) : 0;
}

/** Weeks newest first, for the briefing picker. */
export function briefingWeeks(weeks: Report["weeks"]): string[] {
  return weeks.map((w) => w.week_start).sort().reverse();
}
