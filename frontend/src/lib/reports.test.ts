import { describe, expect, it } from "vitest";
import { briefingWeeks, pctOrDash, precisionWidth, weeklyFigure } from "./reports";

const week = (week_start: string, confirmed_fraud: number, false_alarms: number, open: number) => ({
  week_start, alerts: confirmed_fraud + false_alarms + open, reviewed: confirmed_fraud + false_alarms, open,
  confirmed_fraud, false_alarms, precision: confirmed_fraud + false_alarms ? confirmed_fraud / (confirmed_fraud + false_alarms) : null,
  confirmed_amount: 0, median_hours_to_review: null,
});

describe("reports helpers", () => {
  it("formats percentages with a dash for missing values", () => {
    expect(pctOrDash(0.8333)).toBe("83.3%");
    expect(pctOrDash(null)).toBe("–");
  });

  it("builds stacked weekly bars and a precision line on the second axis", () => {
    const fig = weeklyFigure([week("2026-03-02", 3, 1, 0), week("2026-03-09", 0, 0, 2)],
      { fraud: "a", legit: "b", open: "c", line: "d" });
    expect(fig.map((t) => t.name)).toEqual(["Confirmed fraud", "False alarms", "Open", "Confirmed precision"]);
    expect(fig[0].y).toEqual([3, 0]);
    expect(fig[3].y).toEqual([0.75, null]);
    expect(fig[3].yaxis).toBe("y2");
  });

  it("computes bar widths and orders weeks newest first", () => {
    expect(precisionWidth(3, 4)).toBe(75);
    expect(precisionWidth(0, 0)).toBe(0);
    expect(briefingWeeks([week("2026-03-02", 0, 0, 1), week("2026-03-09", 0, 0, 1)])).toEqual(["2026-03-09", "2026-03-02"]);
  });
});
