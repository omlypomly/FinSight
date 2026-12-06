import { describe, expect, it } from "vitest";
import { bollinger, breakouts, logBollinger, sma, topDays, weeklyCandles, type DayPoint } from "./quant";

describe("indicators", () => {
  it("moving average waits for a full window", () => {
    expect(sma([1, 2, 3, 4], 2)).toEqual([null, 1.5, 2.5, 3.5]);
  });

  it("bands are the mean plus and minus k standard deviations", () => {
    const { mid, upper, lower } = bollinger([2, 4, 4, 4, 5, 5, 7, 9], 8, 2);
    expect(mid[7]).toBe(5);
    expect(upper[7]).toBe(9); // population sd of this classic example is 2
    expect(lower[7]).toBe(1);
    expect(upper[6]).toBeNull();
  });

  it("finds closes above the upper band", () => {
    expect(breakouts([1, 5, 2], [null, 4, 3])).toEqual([1]);
  });

  it("builds weekly candles, including a short last week", () => {
    const pts: DayPoint[] = [3, 1, 4, 1, 5, 9, 2, 6, 5].map((spend, i) => ({
      date: `2026-01-${String(i + 1).padStart(2, "0")}`,
      spend,
      count: 1,
      flagged: 0,
      mean_score: null,
    }));
    expect(weeklyCandles(pts)).toEqual([
      { start: "2026-01-01", open: 3, high: 9, low: 1, close: 2 },
      { start: "2026-01-08", open: 6, high: 6, low: 5, close: 5 },
    ]);
  });
});

describe("log bands and top days", () => {
  it("log bands are geometric: the mid of 10 and 1000 is 100, and bands stay positive", () => {
    const b = logBollinger([10, 1000], 2, 1);
    expect(b.mid[1]).toBeCloseTo(100);
    expect(b.upper[1]).toBeCloseTo(1000);
    expect(b.lower[1]).toBeCloseTo(10);
  });

  it("picks the busiest days and ignores zeros", () => {
    expect(topDays([1, 9, 3, 9, 0], 0.2)).toEqual([1, 3]);
    expect(topDays([0, 0], 0.5)).toEqual([]);
    expect(topDays([])).toEqual([]);
  });
});
