/** Pure helpers for the Model Lab page: the pipeline graph and metric arithmetic. */

export const PATTERN_LABELS: Record<string, string> = {
  account_takeover: "Account takeover",
  amount_spike: "Amount spike",
  card_testing: "Card testing",
  impossible_travel: "Impossible travel",
  unusual_hour: "Unusual hour",
};

/** Short names for the behavioural features, for tight chart labels. */
export const FEATURE_SHORT: Record<string, string> = {
  log_amount: "Amount",
  amount_vs_category: "Amount vs usual in category",
  amount_vs_customer: "Amount vs usual overall",
  hour_rarity: "Rare hour for customer",
  category_rarity: "Rare category for customer",
  merchant_is_new: "New merchant",
  country_is_new: "New country",
  is_foreign: "Foreign purchase",
  is_online: "Online purchase",
  is_round_amount: "Round amount",
  txns_last_1h: "Purchases in last hour",
  txns_last_24h: "Purchases in last 24 h",
  same_merchant_last_1h: "Same merchant, last hour",
  log_minutes_since_prev: "Time since last purchase",
  country_switch_speed: "Fast country switch",
};

export type NodeId =
  | "synthetic" | "ieee" | "features" | "rules" | "forest" | "context_free"
  | "supervised" | "shapley" | "threshold" | "alerts" | "evaluation";

export interface LabNode {
  id: NodeId;
  label: string;
  sub: string;
  col: number;
  row: number;
  kind: "data" | "transform" | "model" | "output";
}

export const NODES: LabNode[] = [
  { id: "synthetic", label: "Synthetic data", sub: "500 customers, 6 months", col: 0, row: 0.9, kind: "data" },
  { id: "ieee", label: "IEEE-CIS", sub: "590k, local only", col: 0, row: 2.5, kind: "data" },
  { id: "features", label: "Behavioural features", sub: "15, past rows only", col: 1, row: 1.3, kind: "transform" },
  { id: "rules", label: "Rule baseline", sub: "hand-written", col: 2, row: 0, kind: "model" },
  { id: "forest", label: "Isolation Forest", sub: "live model", col: 2, row: 1, kind: "model" },
  { id: "context_free", label: "Context-free forest", sub: "ablation", col: 2, row: 2.2, kind: "model" },
  { id: "supervised", label: "Gradient boosting", sub: "supervised, IEEE-CIS", col: 3, row: 2.7, kind: "model" },
  { id: "shapley", label: "Shapley explainer", sub: "why it flagged", col: 3, row: 0.4, kind: "transform" },
  { id: "threshold", label: "Alert threshold", sub: "set on validation", col: 3, row: 1.5, kind: "transform" },
  { id: "alerts", label: "Alert queue", sub: "with reasons", col: 4, row: 0.9, kind: "output" },
  { id: "evaluation", label: "Evaluation", sub: "held-out test", col: 4, row: 2.4, kind: "output" },
];

export const EDGES: [NodeId, NodeId][] = [
  ["synthetic", "features"],
  ["ieee", "features"],
  ["ieee", "supervised"],
  ["features", "rules"],
  ["features", "forest"],
  ["features", "context_free"],
  ["features", "supervised"],
  ["forest", "supervised"],
  ["forest", "shapley"],
  ["forest", "threshold"],
  ["shapley", "alerts"],
  ["threshold", "alerts"],
  ["rules", "evaluation"],
  ["forest", "evaluation"],
  ["context_free", "evaluation"],
  ["supervised", "evaluation"],
];

/** Every node on a path through ``id``: its ancestors, its descendants and itself. */
export function lineage(id: NodeId): Set<NodeId> {
  return new Set<NodeId>([id, ...ancestors(id), ...descendants(id)]);
}

/** An edge is lit when it lies on a path that runs through the selected node. */
export function edgeLit(edge: [NodeId, NodeId], selected: NodeId | null): boolean {
  if (!selected) return false;
  const up = ancestors(selected);
  const down = descendants(selected);
  const [a, b] = edge;
  return (up.has(a) && (up.has(b) || b === selected)) || ((a === selected || down.has(a)) && down.has(b));
}

function reach(id: NodeId, dir: 0 | 1): Set<NodeId> {
  const out = new Set<NodeId>();
  const stack = [id];
  while (stack.length) {
    const n = stack.pop()!;
    for (const e of EDGES) {
      if (e[dir] === n && !out.has(e[1 - dir])) {
        out.add(e[1 - dir]);
        stack.push(e[1 - dir]);
      }
    }
  }
  return out;
}
export const ancestors = (id: NodeId) => reach(id, 1);
export const descendants = (id: NodeId) => reach(id, 0);

/** The four cells of a confusion matrix at the alert threshold. */
export function confusion(m: { n: number; positives: number; flagged: number; false_positives: number }) {
  const tp = m.flagged - m.false_positives;
  const fn = m.positives - tp;
  return { tp, fp: m.false_positives, fn, tn: m.n - tp - m.false_positives - fn };
}

/** Width of a bar as a percentage of ``max``, clamped to [0, 100]. */
export function pct(value: number, max: number): number {
  if (!(max > 0)) return 0;
  return Math.max(0, Math.min(100, (value / max) * 100));
}
