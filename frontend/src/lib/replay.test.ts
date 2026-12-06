import { describe, expect, it } from "vitest";
import type { Transaction } from "./api";
import { EMPTY_REPLAY, advance, shiftHours, smoothPath } from "./replay";
import { tween } from "./motion";

const tx = (id: string, amount: string, flagged: boolean | null = false, direction: "debit" | "credit" = "debit") =>
  ({ transaction_id: id, amount, flagged, direction }) as Transaction;

describe("advance", () => {
  const items = [tx("a", "10.00"), tx("b", "5.50", true), tx("c", "100.00", null, "credit")];

  it("plays transactions in order, newest on top, and keeps running totals", () => {
    let s = EMPTY_REPLAY;
    for (let i = 0; i < 3; i++) s = advance(s, items, 2);
    expect(s.tape.map((t) => t.transaction_id)).toEqual(["c", "b"]);
    expect(s).toMatchObject({ cursor: 3, played: 3, alerts: 1, spend: 15.5, loops: 0 });
  });

  it("wraps around and resets the totals at the end", () => {
    let s = EMPTY_REPLAY;
    for (let i = 0; i < 4; i++) s = advance(s, items);
    expect(s).toMatchObject({ cursor: 1, loops: 1, played: 1, spend: 10 });
    expect(s.tape.map((t) => t.transaction_id)).toEqual(["a"]);
  });

  it("does nothing without data", () => {
    expect(advance(EMPTY_REPLAY, [])).toBe(EMPTY_REPLAY);
  });
});

describe("smoothPath and tween", () => {
  it("draws a curve through every point", () => {
    expect(smoothPath([])).toBe("");
    expect(smoothPath([[0, 5]])).toBe("M0,5");
    const d = smoothPath([[0, 0], [10, 10], [20, 0]]);
    expect(d.startsWith("M0,0 C")).toBe(true);
    expect(d.endsWith(" 20,0")).toBe(true);
    expect(d.split("C")).toHaveLength(3);
  });

  it("eases between two values and lands exactly", () => {
    expect(tween(0, 100, 0)).toBe(0);
    expect(tween(0, 100, 1)).toBe(100);
    expect(tween(0, 100, 0.5)).toBeGreaterThan(50); // ease-out: fast start
    expect(tween(0, 100, 2)).toBe(100);
  });
});

describe("shiftHours", () => {
  it("moves by whole hours without any time-zone shift, across midnight", () => {
    expect(shiftHours("2026-06-29T20:29:37", 6)).toBe("2026-06-30T02:29:37");
    expect(shiftHours("2026-06-30T01:00:00", -2)).toBe("2026-06-29T23:00:00");
    expect(shiftHours("bad", 1)).toBe("bad");
  });
});
