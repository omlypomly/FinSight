import { describe, expect, it } from "vitest";
import { EDGES, NODES, confusion, edgeLit, lineage, pct } from "./lab";

describe("pipeline graph", () => {
  it("every edge joins known nodes, left to right", () => {
    const byId = new Map(NODES.map((n) => [n.id, n]));
    for (const [a, b] of EDGES) {
      expect(byId.has(a) && byId.has(b)).toBe(true);
      expect(byId.get(a)!.col).toBeLessThan(byId.get(b)!.col);
    }
  });

  it("the rule baseline's lineage skips the other models", () => {
    const l = lineage("rules");
    expect([...l].sort()).toEqual(["evaluation", "features", "ieee", "rules", "synthetic"]);
  });

  it("lights only edges on paths through the selected node", () => {
    expect(edgeLit(["features", "forest"], "shapley")).toBe(true);
    expect(edgeLit(["forest", "shapley"], "shapley")).toBe(true);
    expect(edgeLit(["shapley", "alerts"], "shapley")).toBe(true);
    expect(edgeLit(["forest", "threshold"], "shapley")).toBe(false);
    expect(edgeLit(["features", "rules"], "shapley")).toBe(false);
    expect(edgeLit(["features", "rules"], null)).toBe(false);
  });
});

describe("metric arithmetic", () => {
  it("rebuilds the confusion matrix from the stored counts", () => {
    expect(confusion({ n: 1000, positives: 40, flagged: 35, false_positives: 5 })).toEqual({ tp: 30, fp: 5, fn: 10, tn: 955 });
  });

  it("clamps bar widths", () => {
    expect(pct(5, 10)).toBe(50);
    expect(pct(20, 10)).toBe(100);
    expect(pct(1, 0)).toBe(0);
  });
});
