import { describe, expect, it } from "vitest";
import type { OperatingCurve } from "./api";
import { nearestIndex, pickCapacity, pickCost, pointAt } from "./threshold";

// 10 days; cut-offs from strict to loose.
const curve: OperatingCurve = {
  n: 1000,
  days: 10,
  positives: 10,
  fraud_amount: 1000,
  thresholds: [0.9, 0.8, 0.7, 0.6],
  alerts: [5, 20, 60, 200],
  true_positives: [4, 7, 9, 10],
  caught_amount: [100, 700, 950, 1000],
};

describe("threshold helpers", () => {
  it("computes a point's precision, recall and cost", () => {
    const p = pointAt(curve, 1, 10);
    expect(p.alertsPerDay).toBe(2);
    expect(p.precision).toBeCloseTo(0.35);
    expect(p.recall).toBeCloseTo(0.7);
    expect(p.missed).toBe(300);
    expect(p.cost).toBe(10 * 20 + 300);
  });

  it("picks the loosest cut-off within capacity", () => {
    expect(pickCapacity(curve, 2)).toBe(1);
    expect(pickCapacity(curve, 6)).toBe(2);
    expect(pickCapacity(curve, 0.1)).toBe(0);
  });

  it("picks the cheapest cut-off", () => {
    // cost: 50+900=950, 200+300=500, 600+50=650, 2000+0=2000
    expect(pickCost(curve, 10)).toBe(1);
    // free reviews: alert everything
    expect(pickCost(curve, 0)).toBe(3);
  });

  it("finds the nearest grid point to a threshold", () => {
    expect(nearestIndex(curve, 0.79)).toBe(1);
    expect(nearestIndex(curve, 0.1)).toBe(3);
  });
});
