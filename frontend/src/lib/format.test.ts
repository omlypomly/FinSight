import { describe, expect, it } from "vitest";
import { formatCount, formatCurrency, formatDateRange, formatMoney, splitTimestamp, titleCase } from "./format";

describe("format helpers", () => {
  it("formats CAD amounts from decimal strings", () => {
    expect(formatCurrency("1234.56")).toContain("1,235");
    expect(formatCurrency("not a number")).toBe("—");
  });

  it("formats counts with separators", () => {
    expect(formatCount(164530)).toBe("164,530");
  });

  it("handles a missing date range", () => {
    expect(formatDateRange(null, null)).toBe("No data loaded");
  });

  it("title-cases category slugs", () => {
    expect(titleCase("money_services")).toBe("Money Services");
  });

  it("formats exact amounts with cents", () => {
    expect(formatMoney("1234.5")).toBe("$1,234.50");
    expect(formatMoney("x")).toBe("—");
  });

  it("splits naive timestamps without shifting time zones", () => {
    expect(splitTimestamp("2026-06-30T23:51:23")).toEqual({ date: "Jun 30, 2026", time: "23:51" });
  });
});
