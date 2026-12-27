import { useEffect, useMemo, useState } from "react";
import { ApiError, api, type MonitoringReport, type StressOutcome } from "../lib/api";
import { formatCount } from "../lib/format";
import { FEATURE_SHORT } from "../lib/lab";
import { PlotlyChart, baseLayout } from "./PlotlyChart";
import { useChartColors } from "../lib/theme";

const pct = (v: number, d = 1) => `${(v * 100).toFixed(d)}%`;
const f3 = (v: number | null) => (v == null ? "n/a" : v.toFixed(3));

type State = { kind: "loading" } | { kind: "missing" } | { kind: "error"; message: string } | { kind: "ready"; r: MonitoringReport };

/** Drift (PSI) by month, the rolling backtest and the stress tests. */
export function MonitoringPanel() {
  const [state, setState] = useState<State>({ kind: "loading" });
  useEffect(() => {
    let cancelled = false;
    api.monitoring().then(
      (r) => !cancelled && setState({ kind: "ready", r }),
      (err: Error) => !cancelled &&
        setState(err instanceof ApiError && err.status === 404 ? { kind: "missing" } : { kind: "error", message: err.message }),
    );
    return () => {
      cancelled = true;
    };
  }, []);
  if (state.kind === "loading") return <div className="card muted">Loading monitoring…</div>;
  if (state.kind === "error") return <div className="card error">Could not load monitoring: {state.message}</div>;
  if (state.kind === "missing") {
    return (
      <section className="card muted">
        No monitoring report for this model yet. Run <code>python -m app.ml.monitor</code> in <code>backend/</code>.
      </section>
    );
  }
  return <MonitoringBody r={state.r} />;
}

function Pill({ s }: { s: string }) {
  return <span className={`psi-pill psi-pill--${s.replace("/", "")}`}>{s}</span>;
}

function MonitoringBody({ r }: { r: MonitoringReport }) {
  const c = useChartColors();
  const fig = useMemo(() => {
    const x = r.drift.map((m) => m.month);
    const band = (y0: number, y1: number, color: string) => ({
      type: "rect", xref: "paper", x0: 0, x1: 1, y0, y1, fillcolor: color, line: { width: 0 }, layer: "below",
    });
    return {
      data: [
        { type: "scatter", mode: "lines+markers", name: "Score PSI", x, y: r.drift.map((m) => m.score_psi),
          line: { color: c.accent, width: 2 } },
        { type: "scatter", mode: "lines+markers", name: "Most-shifted feature PSI", x,
          y: r.drift.map((m) => m.top_features[0]?.psi ?? null), line: { color: c.risk, width: 2 },
          text: r.drift.map((m) => FEATURE_SHORT[m.top_features[0]?.name ?? ""] ?? ""),
          hovertemplate: "%{y:.3f} (%{text})<extra></extra>" },
      ] as Record<string, unknown>[],
      layout: baseLayout(c, {
        height: 260,
        yaxis: { range: [0, Math.max(0.35, ...r.drift.map((m) => Math.max(m.score_psi, m.top_features[0]?.psi ?? 0))) * 1.05],
          gridcolor: c.grid, zeroline: false, title: { text: "PSI vs training", font: { size: 11 } } },
        // The two bands overlap above the action line, which makes that zone darker.
        shapes: [band(r.thresholds.watch, 100, c.riskBand),
          band(r.thresholds.action, 100, c.riskBand)],
      }),
    };
  }, [r, c]);

  return (
    <div className="lab">
      <section className="card card--lead" aria-labelledby="mon-title">
        <div className="card-head">
          <h2 id="mon-title">Drift by month</h2>
          <span className="muted small">
            Population Stability Index against the {r.reference}. Shaded: watch (≥ {r.thresholds.watch}) and shift
            (≥ {r.thresholds.action}). No labels needed.
          </span>
        </div>
        <PlotlyChart data={fig.data} layout={fig.layout} label="PSI by month" />
        <table className="txn-table report-table">
          <thead>
            <tr>
              <th>Month</th>
              <th className="col-amount">Purchases</th>
              <th className="col-amount">Alert rate</th>
              <th className="col-amount">Score PSI</th>
              <th>Score</th>
              <th>Most-shifted features</th>
              <th>Features</th>
            </tr>
          </thead>
          <tbody>
            {r.drift.map((m) => (
              <tr key={m.month}>
                <td>{m.month}</td>
                <td className="col-amount">{formatCount(m.n)}</td>
                <td className="col-amount">{pct(m.alert_rate, 2)}</td>
                <td className="col-amount">{m.score_psi.toFixed(3)}</td>
                <td><Pill s={m.status} /></td>
                <td className="small">
                  {m.top_features.map((f) => `${FEATURE_SHORT[f.name] ?? f.name} ${f.psi.toFixed(2)}`).join(" · ")}
                </td>
                <td><Pill s={m.feature_status} /></td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="muted small card-note">
          The score itself is stable after the January warm-up, but "new merchant" drifts every month: as customers
          build up history, fewer purchases are at a merchant they've never used. The features drift on their own,
          which is a reason to retrain on a schedule even when the score looks fine.
        </p>
      </section>

      <div className="lab-row">
        <section className="card" aria-labelledby="bt-title">
          <div className="card-head">
            <h2 id="bt-title">Rolling backtest</h2>
            <span className="muted small">Refit monthly vs the frozen live model</span>
          </div>
          <table className="txn-table report-table">
            <thead>
              <tr>
                <th>Month</th>
                <th className="col-amount">Anomalies</th>
                <th className="col-amount">Retrained</th>
                <th className="col-amount">Frozen</th>
              </tr>
            </thead>
            <tbody>
              {r.backtest.map((b) => (
                <tr key={b.month}>
                  <td>
                    {b.month}
                    <span className="cell-sub">trained through {b.trained_through}</span>
                  </td>
                  <td className="col-amount">{b.anomalies}</td>
                  <td className="col-amount">{f3(b.retrained.pr_auc)}</td>
                  <td className="col-amount">{f3(b.frozen.pr_auc)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="muted small card-note">
            PR-AUC per month. Each retrained model is fitted on everything before the previous month, which sets its
            threshold. The data is stationary by design, so retraining neither helps nor hurts much here; months
            before May overlap the frozen model's own training and tuning.
          </p>
        </section>
        <section className="card" aria-labelledby="st-title">
          <div className="card-head">
            <h2 id="st-title">Stress tests</h2>
            <span className="muted small">Test months, frozen model</span>
          </div>
          {r.stress.map((s) => (
            <div key={s.name} className="stress">
              <h3 className="stress-name">{s.name}</h3>
              <StressRow label="As generated" o={s.normal} />
              <StressRow label="Changed" o={s.shocked} />
            </div>
          ))}
          <p className="muted small card-note">
            Inflation barely registers, because every amount feature is relative to the customer's own history. A
            units bug is caught at once: the score PSI explodes and the alert rate jumps, long before anyone could
            count the extra false alarms.
          </p>
        </section>
      </div>
    </div>
  );
}

function StressRow({ label, o }: { label: string; o: StressOutcome }) {
  return (
    <div className="stress-row">
      <span>{label}</span>
      <span>score PSI <strong>{o.score_psi.toFixed(2)}</strong></span>
      <span>alerts <strong>{pct(o.alert_rate)}</strong></span>
      <span>precision <strong>{pct(o.precision)}</strong></span>
      <span>PR-AUC <strong>{f3(o.pr_auc)}</strong></span>
    </div>
  );
}
