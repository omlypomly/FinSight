import { useEffect, useState } from "react";
import { contributionBars, describeFeatures, rarityLabel, scoreBarWidth, signed } from "../lib/anomaly";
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

      <Explanation detail={d} />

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
        Amber values are far from this customer's own history (a display rule). The bars above are the model's own
        reasons.
      </p>
    </section>
  );
}

/** Waterfall from a typical transaction's score to this one, one bar per feature. */
export function Explanation({ detail }: { detail: Pick<AnomalyDetail, "contributions" | "baseline_score" | "score"> }) {
  if (!detail.contributions || detail.baseline_score === null || detail.score === null) {
    return (
      <>
        <h4>Why this score</h4>
        <p className="muted small">
          Explanations are computed for the highest-scoring 5% of purchases (every alert and the near-misses). This
          one scored too low to need one.
        </p>
      </>
    );
  }
  const { bars, rest } = contributionBars(detail.contributions);
  return (
    <>
      <h4>Why this score</h4>
      <ol className="why" aria-label="Contributions to the anomaly score">
        <li className="why-row why-row--base">
          <span className="why-label">Typical purchase</span>
          <span className="why-track" />
          <span className="why-value">{detail.baseline_score.toFixed(3)}</span>
        </li>
        {bars.map((b) => (
          <li key={b.name} className={`why-row why-row--${b.direction}`} title={`Typical: ${b.typical}`}>
            <span className="why-label">
              {b.label}
              <span className="why-sub">{b.value}</span>
            </span>
            <span className="why-track">
              <span className="why-bar" style={{ width: `${b.width}%` }} />
            </span>
            <span className="why-value">{signed(b.contribution)}</span>
          </li>
        ))}
        {Math.abs(rest) >= 0.0005 && (
          <li className="why-row why-row--rest">
            <span className="why-label">Other features</span>
            <span className="why-track" />
            <span className="why-value">{signed(rest)}</span>
          </li>
        )}
        <li className="why-row why-row--total">
          <span className="why-label">This purchase</span>
          <span className="why-track" />
          <span className="why-value">{detail.score.toFixed(3)}</span>
        </li>
      </ol>
      <p className="muted small">
        Each bar is how much one feature moved the score away from a typical purchase (Shapley values: every feature
        gets its fair share of joint effects, and the bars add up exactly to the score).
      </p>
    </>
  );
}
