import { useEffect, useState } from "react";
import { ApiError, api, type ModelInfo } from "../lib/api";
import { formatCount } from "../lib/format";

type State =
  | { kind: "loading" }
  | { kind: "none" }
  | { kind: "error"; message: string }
  | { kind: "ready"; model: ModelInfo };

const COMPARE = [
  { key: "isolation_forest", label: "Isolation Forest" },
  { key: "context_free_forest", label: "Forest without customer history" },
  { key: "rules_baseline", label: "Rule-based baseline" },
] as const;

const pct = (x: number) => `${(x * 100).toFixed(1)}%`;
const monthDay = (iso: string) =>
  new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString("en-CA", { month: "short", day: "numeric" });

/** Summary of the active anomaly model and its held-out evaluation. */
export function ModelCard() {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    api.model().then(
      (model) => !cancelled && setState({ kind: "ready", model }),
      (err: Error) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 404) setState({ kind: "none" });
        else setState({ kind: "error", message: err.message });
      },
    );
    return () => {
      cancelled = true;
    };
  }, []);

  if (state.kind === "loading") return null;
  if (state.kind === "none") {
    return (
      <div className="card muted model-card">
        No anomaly model trained yet. Run <code>python -m app.ml.cli</code> in <code>backend/</code>.
      </div>
    );
  }
  if (state.kind === "error") {
    return (
      <div className="card error model-card" role="alert">
        <strong>Could not load the anomaly model.</strong> {state.message}
      </div>
    );
  }

  const { model } = state;
  const test = model.metrics.test;
  const forest = test.isolation_forest;
  const maxAp = Math.max(...COMPARE.map((c) => test[c.key].pr_auc ?? 0), 0.01);
  return (
    <section className="card model-card" aria-labelledby="model-title">
      <div className="card-head">
        <h2 id="model-title">Anomaly model</h2>
        <a className="btn btn--ghost" href="#/alerts">
          Review {formatCount(model.flagged_count)} flagged
        </a>
      </div>
      <div className="model-grid">
        <div>
          <div className="stat-label">Test PR-AUC</div>
          <div className="stat-value">{forest.pr_auc?.toFixed(3) ?? "—"}</div>
        </div>
        <div>
          <div className="stat-label">Precision</div>
          <div className="stat-value">{pct(forest.precision)}</div>
          <div className="stat-hint">of alerts were real anomalies</div>
        </div>
        <div>
          <div className="stat-label">Recall</div>
          <div className="stat-value">{pct(forest.recall)}</div>
          <div className="stat-hint">of anomalies raised an alert</div>
        </div>
        <div>
          <div className="stat-label">Test alerts</div>
          <div className="stat-value">{formatCount(forest.flagged)}</div>
          <div className="stat-hint">{formatCount(forest.false_positives)} false alarms</div>
        </div>
      </div>
      <div className="model-compare" role="list" aria-label="PR-AUC compared with baselines">
        {COMPARE.map((c) => {
          const ap = test[c.key].pr_auc ?? 0;
          return (
            <div
              key={c.key}
              role="listitem"
              className={c.key === "isolation_forest" ? "compare-row compare-row--primary" : "compare-row"}
            >
              <span>{c.label}</span>
              <span className="compare-bar">
                <span style={{ width: `${(ap / maxAp) * 100}%` }} />
              </span>
              <span className="compare-value">{ap.toFixed(3)}</span>
            </div>
          );
        })}
      </div>
      <p className="muted small" style={{ marginBottom: 0 }}>
        PR-AUC on held-out data from {monthDay(model.split.test_start)} onward ({formatCount(forest.n)} purchases,{" "}
        {formatCount(forest.positives)} injected anomalies). A random ranking scores{" "}
        {(forest.positives / Math.max(forest.n, 1)).toFixed(3)}. These are synthetic patterns, so real-world
        performance would be lower.
      </p>
      {model.metrics.explanations && <ExplanationCheck exp={model.metrics.explanations} />}
    </section>
  );
}

/** How often the top reason behind a flagged test anomaly fits the injected pattern. */
function ExplanationCheck({ exp }: { exp: NonNullable<ModelInfo["metrics"]["explanations"]> }) {
  const rows = Object.entries(exp.test_agreement);
  if (rows.length === 0) return null;
  const n = rows.reduce((s, [, a]) => s + a.explained, 0);
  const hits = rows.reduce((s, [, a]) => s + a.top1 * a.explained, 0);
  return (
    <p className="muted small" style={{ marginBottom: 0 }}>
      <span className="term-label">XAI</span> For {formatCount(n)} flagged test anomalies, the model's top reason fits
      the injected pattern {pct(hits / Math.max(n, 1))} of the time. Open any alert to see its reasons.
    </p>
  );
}
