import { useMemo } from "react";
import type { FeedbackSummary } from "../lib/api";
import { formatCount } from "../lib/format";
import { PATTERN_LABELS } from "../lib/lab";
import { PlotlyChart, baseLayout } from "./PlotlyChart";
import { useChartColors } from "../lib/theme";

const NAMES: Record<string, string> = {
  isolation_forest: "Isolation Forest (no labels)",
  alerts_only: "Supervised: alert verdicts only",
  alerts_and_audits: "Supervised: alerts + random audits",
  alerts_and_audits_no_forest: "Same, without the forest score",
  blend: "Blend: supervised + forest ranks",
};
const pct = (v: number) => `${(v * 100).toFixed(1)}%`;

/** What a supervised model learns from analyst verdicts, against the label-free forest. */
export function FeedbackPanel({ fb }: { fb: FeedbackSummary | undefined }) {
  const c = useChartColors();
  const curve = useMemo(() => {
    if (!fb) return null;
    const x = fb.learning_curve.map((r) => r.cutoff);
    return {
      data: [
        { type: "scatter", mode: "lines+markers", name: "Alert verdicts only", x,
          y: fb.learning_curve.map((r) => r.alerts_only.pr_auc), line: { color: c.risk, width: 2 } },
        { type: "scatter", mode: "lines+markers", name: "Alerts + random audits", x,
          y: fb.learning_curve.map((r) => r.alerts_and_audits.pr_auc), line: { color: c.accent, width: 2 } },
        { type: "scatter", mode: "lines", name: "Isolation Forest", x, y: x.map(() => fb.forest_test_pr_auc),
          line: { color: c.neutral, width: 1.5, dash: "dot" } },
      ] as Record<string, unknown>[],
      layout: baseLayout(c, {
        height: 260,
        yaxis: { range: [0, 1], tickformat: ".1f", gridcolor: c.grid, zeroline: false,
          title: { text: "Test PR-AUC", font: { size: 11 } } },
        xaxis: { title: { text: "Verdicts known up to", font: { size: 11 } }, gridcolor: c.grid },
      }),
    };
  }, [fb, c]);

  if (!fb) {
    return (
      <section className="card muted">
        No feedback results yet. Review some alerts (or run <code>python -m app.ml.review_sim</code>), then run{" "}
        <code>python -m app.ml.feedback</code> in <code>backend/</code>.
      </section>
    );
  }
  const rows = Object.entries(fb.test);
  const best = Math.max(...rows.map(([, r]) => r.pr_auc));
  const types = Object.keys(fb.test.isolation_forest.recall_by_type);
  const tv = fb.training_verdicts;
  return (
    <div className="lab">
      <div className="lab-row">
        <section className="card" aria-labelledby="fb-title">
          <div className="card-head">
            <h2 id="fb-title">Learning from analyst verdicts</h2>
            <span className="muted small">Test months, scored once against the hidden truth</span>
          </div>
          <div className="model-compare" role="list">
            {rows.map(([key, r]) => (
              <div key={key} role="listitem"
                className={key === "isolation_forest" ? "compare-row compare-row--primary" : "compare-row"}>
                <span>
                  {NAMES[key] ?? key}
                  {fb.seed_robustness?.pr_auc[key] && key !== "isolation_forest" && (
                    <span className="cell-sub">
                      {fb.seed_robustness.pr_auc[key].min.toFixed(2)} to {fb.seed_robustness.pr_auc[key].max.toFixed(2)} over{" "}
                      {fb.seed_robustness.seeds} simulated teams
                    </span>
                  )}
                </span>
                <span className="compare-bar">
                  <span style={{ width: `${(r.pr_auc / best) * 100}%` }} />
                </span>
                <span className="compare-value">{r.pr_auc.toFixed(3)}</span>
              </div>
            ))}
          </div>
          <p className="muted small card-note">
            Trained on {formatCount(tv.alerts_only?.verdicts ?? 0)} alert verdicts and{" "}
            {formatCount(tv.alerts_and_audits?.audits ?? 0)} random audits given before the test period, mistakes
            included. Every ranking gets the forest's budget of {formatCount(fb.alert_budget)} test alerts. Settings
            fixed in advance, not tuned.
          </p>
        </section>
        <section className="card" aria-labelledby="fb-curve">
          <div className="card-head">
            <h2 id="fb-curve">The feedback pays off only with audits</h2>
          </div>
          {curve && <PlotlyChart data={curve.data} layout={curve.layout} label="Learning curve" />}
          <p className="muted small card-note">
            Trained on alert verdicts alone, the model only sees purchases the forest already found suspicious and
            never learns what normal looks like (selection bias), so more verdicts can make it worse. A few random
            audits of unflagged purchases a day fix that.
          </p>
        </section>
      </div>
      <section className="card" aria-labelledby="fb-types">
        <div className="card-head">
          <h2 id="fb-types">Recall by fraud pattern, same alert budget</h2>
        </div>
        <table className="txn-table report-table">
          <thead>
            <tr>
              <th></th>
              <th className="col-amount">Precision</th>
              {types.map((t) => (
                <th key={t} className="col-amount">{PATTERN_LABELS[t] ?? t}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(([key, r]) => (
              <tr key={key}>
                <td>{NAMES[key] ?? key}</td>
                <td className="col-amount">{pct(r.precision)}</td>
                {types.map((t) => (
                  <td key={t} className="col-amount">{pct(r.recall_by_type[t]?.recall ?? 0)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        <p className="muted small card-note">
          Caveat: the test months contain the same five patterns the analysts labelled before, which flatters the
          supervised models. A brand-new fraud pattern would have no verdicts yet; that is what the forest is for, and
          why the blend keeps it.
        </p>
      </section>
    </div>
  );
}
