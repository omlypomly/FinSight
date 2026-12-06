import { describe, expect, it } from "vitest";
import { buildHash, parseHash } from "./router";

describe("hash router", () => {
  it("parses path and query", () => {
    const r = parseHash("#/transactions?q=coffee&page=2");
    expect(r.path).toBe("/transactions");
    expect(r.params.get("q")).toBe("coffee");
  });

  it("defaults to the overview", () => {
    expect(parseHash("").path).toBe("/");
  });

  it("builds hashes without a dangling '?'", () => {
    expect(buildHash("/transactions")).toBe("#/transactions");
    expect(buildHash("/transactions", new URLSearchParams("a=1"))).toBe("#/transactions?a=1");
  });
});
