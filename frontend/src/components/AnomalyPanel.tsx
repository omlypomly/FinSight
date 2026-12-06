import { useEffect, useState } from "react";
import { describeFeatures, rarityLabel, scoreBarWidth } from "../lib/anomaly";
import { api, type AnomalyDetail } from "../lib/api";

type State = { kind: "loading" } | { kind: "error"; message: string } | { kind: "ready"; detail: AnomalyDetail };

const SPLIT_NOTE: Record<string, string> = {
  warmup: "Scored during the warm-up weeks, when customers have little history, so treat it with care.",
  train: "This transaction was in the model's training period.",
  validation: "This transaction was in the validation period used to set the threshold.",
  test: "This transaction was in the held-out test period.",
};

export function AnomalyPanel({ transactionId }: { transactionId: string }) {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    const ctrl = new AbortController();
    setState({ kind: "loading" });
    api.anomaly(transactionId, ctrl.signal).then(
      (detail) => setState({ kind: "ready", detail }),
      (err: Error) => !ctrl.signal.aborted && setState({ kind: "error", message: err.message }),
    );
    return () => ctrl.abort();
  }, [transactionId]);

  if (state.kind === "loading") {
    return (
      <section className="anomaly">
        <h3>Anomaly assessment</h3>
        <p className="muted">Loading score…</p>
      </section>
    );
  }
  if (state.kind === "error") {
    return (
      <section className="anomaly">
        <h3>Anomaly assessment</h3>
        <p className="error-text">{state.message}</p>
      </section>
    );
  }

  const d = state.detail;
  if (!d.scored || d.score === null || d.threshold === null || d.percentile === null) {
    return (
      <section className="anomaly">
        <h3>Anomaly assessment</h3>
        <p className="muted">{d.reason ?? "Not scored."}</p>
      </section>
    );
  }

  // The amount is already shown above (exactly; the stored feature is rounded).
  const features = describeFeatures(d.features.filter((f) => f.name !== "log_amount"));
  return (
    <section className={d.flagged ? "anomaly anomaly--flagged" : "anomaly"} aria-label="Anomaly assessment">
      <div className="anomaly-head">
        <h3>Anomaly assessment</h3>
        <span className={d.flagged ? "badge badge--flagged" : "badge"}>{d.flagged ? "Flagged" : "Not flagged"}</span>
      </div>

      <div className="anomaly-score">
        <span className="anomaly-score-value">{d.score.toFixed(3)}</span>
        <span className="muted">alert threshold {d.threshold.toFixed(3)}</span>
      </div>
      <div className="meter" aria-hidden>
        <span className="meter-fill" style={{ width: `${scoreBarWidth(d.score)}%` }} />
        <span className="meter-threshold" style={{ left: `${scoreBarWidth(d.threshold)}%` }} />
      </div>
      <p className="muted small">
        {rarityLabel(d.percentile)}. {d.split ? SPLIT_NOTE[d.split] : ""}
      </p>

      <h4>What the model saw</h4>
      <dl className="features">
        {features.map((f) => (
          <div key={f.name} className={f.unusual ? "feature feature--unusual" : "feature"} title={f.description}>
            <dt>{f.label}</dt>
            <dd>{f.value}</dd>
          </div>
        ))}
      </dl>
      <p className="muted small">
        Highlighted values are far from this customer's own history. That highlighting is a simple display rule, not
        the model's reasoning: per-feature explanations of each score come in the next milestone.
      </p>
    </section>
  );
}
