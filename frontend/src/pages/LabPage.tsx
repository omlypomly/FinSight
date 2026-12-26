import { useEffect, useState } from "react";
import { PipelineMap } from "../components/PipelineMap";
import { FeedbackPanel } from "../components/FeedbackPanel";
import { MonitoringPanel } from "../components/MonitoringPanel";
import { ScorePanel } from "../components/ScorePanel";
import { ThresholdTool } from "../components/ThresholdTool";
import { api, type LabInfo, type ModelInfo, type ModelMetrics } from "../lib/api";
import { formatCount } from "../lib/format";
import { FEATURE_SHORT, NODES, PATTERN_LABELS, confusion, pct, type NodeId } from "../lib/lab";

type State =
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | { kind: "ready"; model: ModelInfo | null; lab: LabInfo };

type Tab = "summary" | "diagnostics" | "threshold" | "feedback" | "monitoring" | "score";
const TAB_LABEL: Record<Tab, string> = {
  summary: "Summary",
  diagnostics: "Diagnostics",
  threshold: "Threshold",
  feedback: "Feedback",
  monitoring: "Monitoring",
  score: "Live scoring",
};

type SynthKey = "isolation_forest" | "rules_baseline" | "context_free_forest";
const SYNTH: { key: SynthKey; label: string }[] = [
  { key: "isolation_forest", label: "Isolation Forest" },
  { key: "context_free_forest", label: "Context-free forest" },
  { key: "rules_baseline", label: "Rule baseline" },
];

const p1 = (v: number) => `${(v * 100).toFixed(1)}%`;
const f3 = (v: number | null | undefined) => (v == null ? "n/a" : v.toFixed(3));

/** Model Lab: every AI component, how they connect, and how each one scored. Read-only. */
export function LabPage() {
  const [state, setState] = useState<State>({ kind: "loading" });
  const [selected, setSelected] = useState<NodeId>("forest");
  const [hovered, setHovered] = useState<NodeId | null>(null);
  const [board, setBoard] = useState<"synthetic" | "ieee">("synthetic");
  const [matrixModel, setMatrixModel] = useState<SynthKey>("isolation_forest");
  const [tab, setTab] = useState<Tab>("summary");

  useEffect(() => {
    let cancelled = false;
    Promise.all([api.model().catch(() => null), api.lab()])
      .then(([model, lab]) => !cancelled && setState({ kind: "ready", model, lab }))
      .catch((err: Error) => !cancelled && setState({ kind: "error", message: err.message }));
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Model lab</h1>
          <p className="muted">
            Every model in FinSight, how they connect, and how each scored on data it never saw. All numbers are
            stored aggregates.
          </p>
        </div>
        <div className="segmented" role="tablist" aria-label="Lab view">
          {(Object.keys(TAB_LABEL) as Tab[]).map((t) => (
            <button
              key={t}
              type="button"
              role="tab"
              aria-selected={tab === t}
              className={tab === t ? "seg seg--on" : "seg"}
              onClick={() => setTab(t)}
            >
              {TAB_LABEL[t]}
            </button>
          ))}
        </div>
      </header>

      {state.kind === "loading" && <div className="card muted">Loading the lab…</div>}
      {state.kind === "error" && <div className="card error">Could not load the lab: {state.message}</div>}
      {state.kind === "ready" && (
        <div className="lab">
          {tab === "feedback" ? (
            <FeedbackPanel fb={state.model?.metrics.feedback} />
          ) : tab === "monitoring" ? (
            <MonitoringPanel />
          ) : tab === "score" ? (
            <ScorePanel />
          ) : tab === "threshold" ? (
            state.model ? <ThresholdTool model={state.model} /> : <div className="card muted">No model trained yet.</div>
          ) : tab === "summary" ? (
            <>
              <section className="card card--lead lab-map-card" aria-labelledby="map-title">
                <div className="card-head">
                  <h2 id="map-title">Pipeline</h2>
                  <span className="muted small">Click a step for its numbers</span>
                </div>
                <div className="lab-map-grid">
                  <PipelineMap selected={selected} hovered={hovered} onSelect={setSelected} onHover={setHovered} />
                  <NodeDetail id={selected} model={state.model} lab={state.lab} />
                </div>
              </section>

              <div className="lab-row">
                <Leaderboard board={board} setBoard={setBoard} model={state.model} lab={state.lab} />
                {state.model && <Matrix model={state.model} which={matrixModel} setWhich={setMatrixModel} />}
              </div>
            </>
          ) : (
            <>
              <div className="lab-row">
                <FeatureImpactCard lab={state.lab} />
                {state.model && <PatternGrid model={state.model} />}
              </div>

              <div className="lab-row">
                <Ablations lab={state.lab} />
                {state.model && <Tuning model={state.model} />}
              </div>
            </>
          )}
        </div>
      )}
    </>
  );
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div className="lab-stat">
      <div className="stat-label">{label}</div>
      <div className={`lab-stat-value ${tone ?? ""}`}>{value}</div>
    </div>
  );
}

function NodeDetail({ id, model, lab }: { id: NodeId; model: ModelInfo | null; lab: LabInfo }) {
  const node = NODES.find((n) => n.id === id)!;
  const t = model?.metrics.test;
  const sup = lab.ieee.leaderboard[0];
  const sizes = model?.metrics.split_sizes;
  const exp = model?.metrics.explanations;
  const agree = exp ? Object.values(exp.test_agreement) : [];
  const top1 = agree.length ? agree.reduce((s, a) => s + a.top1 * a.explained, 0) / agree.reduce((s, a) => s + a.explained, 0) : null;

  const d: Record<NodeId, { what: string; stats: [string, string, string?][]; limit: string }> = {
    synthetic: {
      what: "Generated purchases for 500 customers over six months with five kinds of fraud injected: card testing, account takeover, impossible travel, amount spikes and unusual hours. The injected rows are the only labels.",
      stats: sizes
        ? [["Purchases scored", formatCount(model!.scored_count)], ["Injected anomalies", formatCount(Object.values(sizes).reduce((s, v) => s + v.positives, 0))], ["Test period", `${formatCount(sizes.test.n)} rows`]]
        : [],
      limit: "The fraud follows rules we wrote, so models find it more easily than real fraud.",
    },
    ieee: {
      what: "Kaggle's IEEE-CIS fraud data: real e-commerce transactions with real fraud labels. Used to check the methods on data we did not design. It stays on the developer's machine; only aggregate results are shipped.",
      stats: [["Transactions", formatCount(lab.ieee.data.transactions)], ["Fraud", p1(lab.ieee.data.fraud / lab.ieee.data.transactions)], ["Random PR-AUC", f3(lab.ieee.random_pr_auc)]],
      limit: "Card details are anonymised, so a customer has to be approximated from card and address columns.",
    },
    features: {
      what: "Turns each purchase into numbers about the customer's own habits: how big it is for them, how unusual the hour, category, merchant and country are, and how fast purchases are coming in. Only earlier purchases are used, so nothing leaks from the future.",
      stats: [["Features", String(model?.features.length ?? 15)], ["Uses labels", "No"], ["Look-ahead", "None"]],
      limit: "A customer with no history looks unusual by default.",
    },
    rules: {
      what: "Four hand-written rules of the kind an analyst writes in an afternoon: 5× the customer's usual amount for the category, 3 or more purchases in an hour, a first purchase in a new country, a first purchase over $500 at a new merchant. It is the bar the model has to beat.",
      stats: t ? [["Test PR-AUC", f3(t.rules_baseline.pr_auc)], ["Precision", p1(t.rules_baseline.precision)], ["Recall", p1(t.rules_baseline.recall)]] : [],
      limit: "Fixed thresholds: it can't rank, so it raises many false alarms.",
    },
    forest: {
      what: "The live model. An Isolation Forest builds random trees and measures how quickly a purchase gets separated from the rest; unusual purchases separate fast. It never sees a label while learning.",
      stats: t ? [["Test PR-AUC", f3(t.isolation_forest.pr_auc), "up"], ["Precision", p1(t.isolation_forest.precision)], ["Recall", p1(t.isolation_forest.recall)]] : [],
      limit: "Unusual is not the same as fraud: a big but genuine purchase still scores high.",
    },
    context_free: {
      what: "The same forest given only facts about the purchase itself (amount, online, foreign, round amount), with no customer history. It shows how much the history features matter.",
      stats: t ? [["Test PR-AUC", f3(t.context_free_forest.pr_auc)], ["Precision", p1(t.context_free_forest.precision)], ["Recall", p1(t.context_free_forest.recall)]] : [],
      limit: "An ablation for comparison, not used for alerts.",
    },
    supervised: {
      what: `A ${lab.ieee.supervised.model} trained on IEEE-CIS labels with ${lab.ieee.supervised.features} features, including the Isolation Forest's score. Learning from labelled fraud is how real systems are built when labels exist.`,
      stats: [["Test PR-AUC", f3(sup.pr_auc), "up"], ["Precision", p1(sup.precision)], ["Recall", p1(sup.recall)]],
      limit: "Part of its score comes from recognising accounts already seen with fraud.",
    },
    shapley: {
      what: "Explains each alert by splitting its score into one contribution per feature (Shapley values), so the alert queue can say why. The contributions add up exactly to the score.",
      stats: exp ? [["Alerts explained", formatCount(lab.explained_alerts)], ["Top reason fits pattern", top1 == null ? "n/a" : p1(top1), "up"], ["Rows explained", formatCount(exp.explained_rows)]] : [],
      limit: "It explains the model, not the world: a reason is why the model scored it high.",
    },
    threshold: {
      what: "Scores become alerts above a cut-off picked on the validation month, before the test month is looked at.",
      stats: model ? [["Threshold", model.threshold.toFixed(3)], ["Alerts", formatCount(model.flagged_count)], ["Alert rate", p1(model.flagged_count / model.scored_count)]] : [],
      limit: "A single cut-off trades recall for false alarms; the right trade depends on review capacity.",
    },
    alerts: {
      what: "Flagged purchases, most suspicious first, each with its top three reasons. This is what an analyst would work through.",
      stats: model ? [["In queue", formatCount(model.flagged_count)], ["Test precision", t ? p1(t.isolation_forest.precision) : "n/a"], ["Reasons each", "3"]] : [],
      limit: "There is no feedback loop yet: marking an alert as a false alarm doesn't retrain anything.",
    },
    evaluation: {
      what: "Everything is scored once on the last two months of each dataset, after all settings were chosen on earlier months. PR-AUC is the main score because fraud is rare.",
      stats: t ? [["Synthetic test rows", formatCount(t.isolation_forest.n)], ["IEEE-CIS test rows", formatCount(lab.ieee.splits[3].transactions)], ["Seeds checked", String(model?.metrics.seed_stability?.runs ?? "n/a")]] : [],
      limit: "Synthetic scores overstate real-world performance; the IEEE-CIS numbers are the honest check.",
    },
  };
  const info = d[id];
  return (
    <aside className={`lab-detail lab-detail--${node.kind}`} aria-live="polite" key={id}>
      <p className="lab-kicker">{node.kind === "model" ? "Model" : node.kind === "data" ? "Data" : node.kind === "output" ? "Output" : "Step"}</p>
      <h3>{node.label}</h3>
      <p className="lab-what">{info.what}</p>
      <div className="lab-detail-side">
      {info.stats.length > 0 && (
        <div className="lab-stats">
          {info.stats.map(([l, v, tone]) => (
            <Stat key={l} label={l} value={v} tone={tone} />
          ))}
        </div>
      )}
      <p className="lab-limit">
        <span>Limit</span> {info.limit}
      </p>
      </div>
    </aside>
  );
}

function Leaderboard({ board, setBoard, model, lab }: {
  board: "synthetic" | "ieee"; setBoard: (b: "synthetic" | "ieee") => void; model: ModelInfo | null; lab: LabInfo;
}) {
  const rows =
    board === "ieee" || !model
      ? lab.ieee.leaderboard.map((r) => ({ label: r.model, pr: r.pr_auc, sub: `P ${p1(r.precision)} · R ${p1(r.recall)}` }))
      : SYNTH.map(({ key, label }) => {
          const m = model.metrics.test[key];
          return { label, pr: m.pr_auc ?? 0, sub: `P ${p1(m.precision)} · R ${p1(m.recall)}` };
        });
  const random = board === "ieee" || !model ? lab.ieee.random_pr_auc : model.metrics.test.isolation_forest.positives / model.metrics.test.isolation_forest.n;
  return (
    <section className="card lab-card" aria-labelledby="board-title">
      <div className="card-head">
        <h2 id="board-title">Leaderboard · test PR-AUC</h2>
        <div className="segmented" role="group" aria-label="Dataset">
          {(["synthetic", "ieee"] as const).map((b) => (
            <button key={b} type="button" className={b === board ? "seg seg--on" : "seg"} aria-pressed={b === board} onClick={() => setBoard(b)}>
              {b === "synthetic" ? "Synthetic" : "IEEE-CIS"}
            </button>
          ))}
        </div>
      </div>
      <ul className="lab-bars" key={board}>
        {rows.map((r, i) => (
          <li key={r.label} className={i === 0 ? "lab-bar lab-bar--lead" : "lab-bar"}>
            <div className="lab-bar-top">
              <span>{r.label}</span>
              <strong>{r.pr.toFixed(3)}</strong>
            </div>
            <div className="lab-track">
              <div className="lab-fill" style={{ width: `${pct(r.pr, 1)}%` }} />
              <div className="lab-chance" style={{ left: `${pct(random, 1)}%` }} title="random ranking" />
            </div>
            <div className="lab-bar-sub muted small">{r.sub}</div>
          </li>
        ))}
      </ul>
      <p className="muted small">
        PR-AUC: 1.0 ranks every fraud above every normal purchase. The thin line is a random ranking ({random.toFixed(3)}).
        {board === "ieee" && " The supervised model is trained on IEEE-CIS labels; the others never see a label."}
      </p>
    </section>
  );
}

function Matrix({ model, which, setWhich }: { model: ModelInfo; which: SynthKey; setWhich: (k: SynthKey) => void }) {
  const m: ModelMetrics = model.metrics.test[which];
  const c = confusion(m);
  const cells = [
    { k: "tp", label: "Caught", v: c.tp, tone: "good" },
    { k: "fp", label: "False alarms", v: c.fp, tone: "warn" },
    { k: "fn", label: "Missed", v: c.fn, tone: "bad" },
    { k: "tn", label: "Correctly ignored", v: c.tn, tone: "calm" },
  ];
  return (
    <section className="card lab-card" aria-labelledby="matrix-title">
      <div className="card-head">
        <h2 id="matrix-title">At the alert threshold</h2>
        <select className="lab-select" value={which} onChange={(e) => setWhich(e.target.value as SynthKey)} aria-label="Model">
          {SYNTH.map((s) => (
            <option key={s.key} value={s.key}>{s.label}</option>
          ))}
        </select>
      </div>
      <div className="lab-matrix">
        <span className="lab-axis lab-axis--top">Alerted</span>
        <span className="lab-axis lab-axis--top2">Not alerted</span>
        <span className="lab-axis lab-axis--side">Fraud</span>
        <span className="lab-axis lab-axis--side2">Normal</span>
        {cells.map((cell) => (
          <div key={cell.k} className={`lab-cell lab-cell--${cell.tone}`}>
            <strong>{formatCount(cell.v)}</strong>
            <span>{cell.label}</span>
          </div>
        ))}
      </div>
      <div className="lab-stats lab-stats--row">
        <Stat label="Precision" value={p1(m.precision)} />
        <Stat label="Recall" value={p1(m.recall)} />
        <Stat label="F1" value={m.f1.toFixed(3)} />
      </div>
    </section>
  );
}

function FeatureImpactCard({ lab }: { lab: LabInfo }) {
  const max = lab.feature_impact[0]?.mean_abs ?? 1;
  return (
    <section className="card lab-card" aria-labelledby="impact-title">
      <div className="card-head">
        <h2 id="impact-title">What drives alerts</h2>
        <span className="muted small">{formatCount(lab.explained_alerts)} alerts</span>
      </div>
      {lab.feature_impact.length === 0 ? (
        <p className="muted">No explained alerts yet: train the model first.</p>
      ) : (
        <ul className="lab-impact">
          {lab.feature_impact.map((f) => (
            <li key={f.name} title={f.description}>
              <span className="lab-impact-name">{FEATURE_SHORT[f.name] ?? f.name}</span>
              <div className="lab-track lab-track--thin">
                <div className="lab-fill" style={{ width: `${pct(f.mean_abs, max)}%` }} />
              </div>
              <span className="lab-impact-share">{f.top_reason_share > 0 ? p1(f.top_reason_share) : "–"}</span>
            </li>
          ))}
        </ul>
      )}
      <p className="muted small">
        Bar: average Shapley contribution to an alert's score. Right: how often it is the alert's top reason.
      </p>
    </section>
  );
}

function PatternGrid({ model }: { model: ModelInfo }) {
  const t = model.metrics.test;
  const patterns = Object.keys(t.isolation_forest.recall_by_type ?? {});
  const agree = model.metrics.explanations?.test_agreement ?? {};
  return (
    <section className="card lab-card" aria-labelledby="pattern-title">
      <div className="card-head">
        <h2 id="pattern-title">Recall by fraud pattern</h2>
        <span className="muted small">synthetic test month</span>
      </div>
      <div className="lab-heat" style={{ gridTemplateColumns: `minmax(120px, 1.3fr) repeat(${SYNTH.length + 1}, 1fr)` }}>
        <span />
        {SYNTH.map((s) => (
          <span key={s.key} className="lab-heat-head">{s.label}</span>
        ))}
        <span className="lab-heat-head">Reason fits</span>
        {patterns.map((p) => (
          <Row key={p} label={`${PATTERN_LABELS[p] ?? p} (${t.isolation_forest.recall_by_type![p].count})`}>
            {SYNTH.map((s) => {
              const r = t[s.key].recall_by_type?.[p]?.recall ?? 0;
              return (
                <span key={s.key} className="lab-heat-cell" style={{ ["--v" as string]: r }} title={`${s.label}: ${p1(r)} of ${PATTERN_LABELS[p]} caught`}>
                  {Math.round(r * 100)}%
                </span>
              );
            })}
            <span className="lab-heat-cell lab-heat-cell--why" style={{ ["--v" as string]: agree[p]?.top1 ?? 0 }}
              title="Share of caught cases whose top Shapley reason is the feature the pattern was built on">
              {agree[p] ? `${Math.round(agree[p].top1 * 100)}%` : "–"}
            </span>
          </Row>
        ))}
      </div>
      <p className="muted small">
        Each model is good at different fraud: history features catch card testing, while the context-free forest wins
        on account takeover. "Reason fits": the top explanation names the feature the pattern was built on.
      </p>
    </section>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <>
      <span className="lab-heat-label">{label}</span>
      {children}
    </>
  );
}

function Ablations({ lab }: { lab: LabInfo }) {
  const [all, ...rest] = lab.ieee.ablations;
  const maxDrop = Math.max(...rest.map((r) => Math.abs(r.pr_auc - all.pr_auc)), 0.01);
  return (
    <section className="card lab-card" aria-labelledby="abl-title">
      <div className="card-head">
        <h2 id="abl-title">IEEE-CIS · what each feature group adds</h2>
        <span className="muted small">all groups: {all.pr_auc.toFixed(3)}</span>
      </div>
      <ul className="lab-diverge">
        {rest.map((r) => {
          const d = r.pr_auc - all.pr_auc;
          return (
            <li key={r.group}>
              <span className="lab-diverge-label">{r.group.replace(/^Without /, "")}</span>
              <div className="lab-diverge-track">
                <div
                  className={d < 0 ? "lab-diverge-bar lab-diverge-bar--neg" : "lab-diverge-bar lab-diverge-bar--pos"}
                  style={{ width: `${pct(Math.abs(d), maxDrop) / 2}%` }}
                />
              </div>
              <strong className={d < 0 ? "down" : "up"}>{d > 0 ? "+" : ""}{d.toFixed(3)}</strong>
            </li>
          );
        })}
      </ul>
      <p className="muted small">
        PR-AUC change when the group is removed and the model refitted. Bars to the left: the group was helping.
      </p>
      <div className="lab-split">
        {lab.ieee.seen_vs_new.map((r) => (
          <div key={r.rows} className="lab-split-cell">
            <div className="stat-label">{r.rows}</div>
            <div className="lab-stat-value">{r.pr_auc.toFixed(3)}</div>
            <div className="muted small">{formatCount(r.transactions)} rows · fraud {p1(r.fraud_rate)}</div>
          </div>
        ))}
      </div>
    </section>
  );
}

function Tuning({ model }: { model: ModelInfo }) {
  const grid = model.metrics.selection ?? [];
  const seeds = model.metrics.seed_stability;
  const best = Math.max(...grid.map((g) => g.validation_pr_auc));
  const lo = Math.min(...grid.map((g) => g.validation_pr_auc));
  const samples = [...new Set(grid.map((g) => g.max_samples))];
  const feats = [...new Set(grid.map((g) => g.max_features))];
  return (
    <section className="card lab-card" aria-labelledby="tune-title">
      <div className="card-head">
        <h2 id="tune-title">Tuning and stability</h2>
        <span className="muted small">chosen on validation</span>
      </div>
      <div className="lab-tune" style={{ gridTemplateColumns: `auto repeat(${feats.length}, 1fr)` }}>
        <span className="lab-heat-head">samples \ features</span>
        {feats.map((f) => (
          <span key={f} className="lab-heat-head">{f * 100}%</span>
        ))}
        {samples.map((s) => (
          <Row key={s} label={String(s)}>
            {feats.map((f) => {
              const g = grid.find((x) => x.max_samples === s && x.max_features === f);
              const v = g ? (g.validation_pr_auc - lo) / Math.max(best - lo, 1e-9) : 0;
              return (
                <span key={f} className={g?.validation_pr_auc === best ? "lab-heat-cell lab-heat-cell--best" : "lab-heat-cell"}
                  style={{ ["--v" as string]: 0.2 + 0.8 * v }}>
                  {g ? g.validation_pr_auc.toFixed(3) : "–"}
                </span>
              );
            })}
          </Row>
        ))}
      </div>
      {seeds && (
        <div className="lab-seeds">
          <div className="stat-label">Test PR-AUC over {seeds.runs} random seeds</div>
          <div className="lab-range">
            <div className="lab-range-bar" style={{ left: `${pct(seeds.test_pr_auc_min - 0.85, 0.1)}%`, width: `${pct(seeds.test_pr_auc_max - seeds.test_pr_auc_min, 0.1)}%` }} />
            <div className="lab-range-mean" style={{ left: `${pct(seeds.test_pr_auc_mean - 0.85, 0.1)}%` }} />
          </div>
          <div className="lab-range-axis muted small">
            <span>0.85</span>
            <span>
              {seeds.test_pr_auc_mean.toFixed(3)} ± {seeds.test_pr_auc_std.toFixed(3)}
            </span>
            <span>0.95</span>
          </div>
        </div>
      )}
    </section>
  );
}
