// Re-choosing the alert threshold in the browser from the stored operating curves.
// The curves hold counts per cut-off, so no transaction or label leaves the server.

import type { OperatingCurve } from "./api";

export interface Point {
  index: number;
  threshold: number;
  alerts: number;
  alertsPerDay: number;
  precision: number;
  recall: number;
  caught: number;
  missed: number;
  cost: number;
}

export function pointAt(curve: OperatingCurve, index: number, reviewCost: number): Point {
  const alerts = curve.alerts[index];
  const tp = curve.true_positives[index];
  const caught = curve.caught_amount[index];
  const missed = Math.max(0, curve.fraud_amount - caught);
  return {
    index,
    threshold: curve.thresholds[index],
    alerts,
    alertsPerDay: curve.days ? alerts / curve.days : 0,
    precision: alerts ? tp / alerts : 0,
    recall: curve.positives ? tp / curve.positives : 0,
    caught,
    missed,
    cost: reviewCost * alerts + missed,
  };
}

/** Capacity policy: the lowest cut-off (most recall) whose alerts per day fit the budget. */
export function pickCapacity(curve: OperatingCurve, perDay: number): number {
  let best = 0;
  curve.alerts.forEach((a, i) => {
    if (a / curve.days <= perDay + 1e-9) best = i;
  });
  return best;
}

/** Cost policy: the cut-off with the lowest review cost plus missed fraud dollars. */
export function pickCost(curve: OperatingCurve, reviewCost: number): number {
  let best = 0;
  let bestCost = Infinity;
  curve.alerts.forEach((_, i) => {
    const c = pointAt(curve, i, reviewCost).cost;
    if (c < bestCost - 1e-9) {
      best = i;
      bestCost = c;
    }
  });
  return best;
}

/** The grid index whose cut-off is closest to a given threshold (e.g. the live model's). */
export function nearestIndex(curve: OperatingCurve, threshold: number): number {
  let best = 0;
  curve.thresholds.forEach((t, i) => {
    if (Math.abs(t - threshold) < Math.abs(curve.thresholds[best] - threshold)) best = i;
  });
  return best;
}
