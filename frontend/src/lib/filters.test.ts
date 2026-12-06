import { describe, expect, it } from "vitest";
import {
  DEFAULT_FILTERS,
  activeFilterCount,
  nextDay,
  pageCount,
  parseFilters,
  serializeFilters,
  toApiFilterParams,
  toApiParams,
  validateFilters,
  type ExplorerFilters,
} from "./filters";

const f = (patch: Partial<ExplorerFilters> = {}): ExplorerFilters => ({ ...DEFAULT_FILTERS, ...patch });

describe("URL round trip", () => {
  it("keeps every filter through serialize -> parse", () => {
    const filters = f({
      q: "coffee",
      categories: ["dining", "coffee"],
      customerId: "C00042",
      merchantId: "M00189",
      merchantName: "Daily Grind Coffee",
      direction: "debit",
      channel: "online",
      country: "US",
      from: "2026-02-01",
      to: "2026-02-28",
      minAmount: "10",
      maxAmount: "250.5",
      flaggedOnly: true,
      sort: "amount",
      order: "asc",
      page: 3,
      size: 100,
    });
    expect(parseFilters(serializeFilters(filters))).toEqual(filters);
  });

  it("leaves defaults out of the URL", () => {
    expect(serializeFilters(DEFAULT_FILTERS).toString()).toBe("");
  });

  it("drops malformed values instead of trusting the URL", () => {
    const parsed = parseFilters(
      new URLSearchParams(
        "sort=password&order=up&page=-2&size=7&from=2026-13-45&min=abc&direction=sideways&category=Bad%20Cat",
      ),
    );
    expect(parsed).toEqual(DEFAULT_FILTERS);
  });

  it("keeps number-like amount typos so they can be reported", () => {
    const parsed = parseFilters(new URLSearchParams("min=12.5.0"));
    expect(parsed.minAmount).toBe("12.5.0");
    expect(validateFilters(parsed)).toMatch(/Minimum/);
  });

  it("de-duplicates categories", () => {
    expect(parseFilters(new URLSearchParams("category=dining&category=dining")).categories).toEqual(["dining"]);
  });
});

describe("API parameters", () => {
  it("turns the inclusive 'to' date into an exclusive end", () => {
    const p = toApiFilterParams(f({ from: "2026-01-01", to: "2026-01-31" }));
    expect(p.get("start")).toBe("2026-01-01");
    expect(p.get("end")).toBe("2026-02-01");
  });

  it("computes the offset from page and size", () => {
    const p = toApiParams(f({ page: 3, size: 25 }));
    expect(p.get("limit")).toBe("25");
    expect(p.get("offset")).toBe("50");
  });

  it("repeats category and never sends the merchant display name", () => {
    const p = toApiFilterParams(f({ categories: ["a_b", "c"], merchantId: "M1", merchantName: "Shop" }));
    expect(p.getAll("category")).toEqual(["a_b", "c"]);
    expect(p.get("merchant_id")).toBe("M1");
    expect(p.has("merchant_name")).toBe(false);
  });

  it("sends the flagged filter and score sort to the API", () => {
    const p = toApiFilterParams(f({ flaggedOnly: true, sort: "anomaly_score" }));
    expect(p.get("flagged")).toBe("true");
    expect(p.get("sort")).toBe("anomaly_score");
    expect(toApiFilterParams(f()).has("flagged")).toBe(false);
  });
});

describe("validation", () => {
  it("accepts the defaults", () => {
    expect(validateFilters(DEFAULT_FILTERS)).toBeNull();
  });

  it("rejects reversed ranges and bad amounts", () => {
    expect(validateFilters(f({ from: "2026-03-01", to: "2026-02-01" }))).toMatch(/end date/);
    expect(validateFilters(f({ minAmount: "50", maxAmount: "10" }))).toMatch(/maximum/);
    expect(validateFilters(f({ minAmount: "-5" }))).toMatch(/Minimum/);
    expect(validateFilters(f({ maxAmount: "1e9" }))).toMatch(/Maximum/);
  });

  it("allows a single-day range", () => {
    expect(validateFilters(f({ from: "2026-03-01", to: "2026-03-01" }))).toBeNull();
  });
});

describe("helpers", () => {
  it("handles month and leap-year boundaries", () => {
    expect(nextDay("2026-12-31")).toBe("2027-01-01");
    expect(nextDay("2028-02-28")).toBe("2028-02-29");
  });

  it("counts active filters", () => {
    expect(activeFilterCount(DEFAULT_FILTERS)).toBe(0);
    expect(activeFilterCount(f({ q: " x ", categories: ["a", "b"], sort: "amount", page: 4 }))).toBe(3);
    expect(activeFilterCount(f({ flaggedOnly: true }))).toBe(1);
  });

  it("always reports at least one page", () => {
    expect(pageCount(0, 50)).toBe(1);
    expect(pageCount(101, 50)).toBe(3);
  });
});
