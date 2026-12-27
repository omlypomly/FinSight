import { useEffect, useMemo, useState } from "react";
import { Download } from "lucide-react";
import { PlotlyChart, baseLayout } from "../components/PlotlyChart";
import { api, type Report, type ReportBreakdown } from "../lib/api";
import { formatCount, formatCurrency, titleCase } from "../lib/format";
import { FEATURE_SHORT } from "../lib/lab";
import { briefingWeeks, pctOrDash, precisionWidth, weeklyFigure } from "../lib/reports";
import { useChartColors } from "../lib/theme";

type State = { kind: "loading" } | { kind: "error"; message: string } | { kind: "ready"; report: Report };

/** The reporting centre: what the alert queue and the analysts' verdicts add up to. */
export function ReportsPage() {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    api.report().then(
      (report) => !cancelled && setState({ kind: "ready", report }),
      (err: Error) => !cancelled && setState({ kind: "error", message: err.message }),
    );
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Reports</h1>
          <p className="muted">
            What the alert queue and the analysts' verdicts add up to. Only what a fraud team could measure is used
            here: alerts, verdicts and random audits, never the hidden labels.
          </p>
        </div>
        {state.kind === "ready" && <BriefingPicker report={state.report} />}
      </header>

      {state.kind === "loading" && <div className="card muted">Loading reports…</div>}
      {state.kind === "error" && (
        <div className="card error" role="alert">
          <strong>Could not load reports.</strong> {state.message}
        </div>
      )}
      {state.kind === "ready" && state.report.totals.alerts === 0 && (
        <div className="card muted">
          No alerts yet. Train a model with <code>python -m app.ml.cli</code> in <code>backend/</code>.
        </div>
      )}
      {state.kind === "ready" && state.report.totals.alerts > 0 && <ReportBody report={state.report} />}
    </>
  );
}

function BriefingPicker({ report }: { report: Report }) {
  const weeks = useMemo(() => briefingWeeks(report.weeks), [report.weeks]);
  const [week, setWeek] = useState(weeks[0] ?? "");
  if (!weeks.length) return null;
  return (
    <div className="briefing">
      <label className="field-label" htmlFor="briefing-week">
        Weekly briefing
      </label>
      <select id="briefing-week" className="lab-select" value={week} onChange={(e) => setWeek(e.target.value)}>
        {weeks.map((w) => (
          <option key={w} value={w}>
            Week of {w}
          </option>
        ))}
      </select>
      <a className="btn btn--primary" href={api.briefingUrl(week)} download>
        <Download className="icon" aria-hidden /> Download .md
      </a>
    </div>
  );
}

function ReportBody({ report }: { report: Report }) {
  const t = report.totals;
  const c = useChartColors();
  const figure = useMemo(
    () => ({
      data: weeklyFigure(report.weeks, { fraud: c.accent, legit: c.risk, open: c.neutral, line: c.text }),
      layout: baseLayout(c, {
        barmode: "stack",
        height: 280,
        yaxis: { gridcolor: c.grid, zeroline: false, title: { text: "Alerts", font: { size: 11 } } },
        yaxis2: { overlaying: "y", side: "right", range: [0, 1.02], tickformat: ".0%", dtick: 0.25, showgrid: false },
        legend: { orientation: "h", y: 1.12, x: 0, font: { size: 11 }, traceorder: "normal" },
        margin: { l: 48, r: 48, t: 8, b: 36 },
      }),
    }),
    [report.weeks, c],
  );
  const m = report.missed_fraud;
  return (
    <div className="reports">
      <section className="stats stats--flat" aria-label="Queue totals">
        <div className="stat">
          <div className="stat-label">Alerts reviewed</div>
          <div className="stat-value">
            {formatCount(t.reviewed)} <span className="stat-of">of {formatCount(t.alerts)}</span>
          </div>
          <div className="stat-hint">Median {t.median_hours_to_review ?? "–"} h to a verdict</div>
        </div>
        <div className="stat">
          <div className="stat-label">Confirmed precision</div>
          <div className="stat-value">{pctOrDash(t.precision)}</div>
          <div className="stat-hint">
            {formatCount(t.confirmed_fraud)} fraud, {formatCount(t.false_alarms)} false alarms
          </div>
        </div>
        <div className="stat">
          <div className="stat-label">Confirmed fraud</div>
          <div className="stat-value">{formatCurrency(t.confirmed_amount, true)}</div>
          <div className="stat-hint">Amount of alerts confirmed as fraud</div>
        </div>
        <div className="stat">
          <div className="stat-label">Open alerts</div>
          <div className="stat-value">
            <a href="#/alerts">{formatCount(report.backlog.open)}</a>
          </div>
          <div className="stat-hint">
            {report.backlog.oldest_open ? `Oldest from ${report.backlog.oldest_open.slice(0, 10)}` : "Queue clear"}
          </div>
        </div>
      </section>

      <section className="card card--lead" aria-labelledby="weekly-title">
        <div className="card-head">
          <h2 id="weekly-title">Alerts and verdicts by week</h2>
          <span className="muted small">Bars: alerts raised that week. Line: share of reviewed alerts that were fraud.</span>
        </div>
        <PlotlyChart data={figure.data} layout={figure.layout} label="Weekly alerts and confirmed precision" />
      </section>

      <section className="section-flat" aria-labelledby="missed-title">
        <div className="card-head">
          <h2 id="missed-title">How much fraud gets through?</h2>
          <span className="muted small">Estimated from random audits of purchases the model did not flag</span>
        </div>
        {m ? (
          <div className="missed">
            <div className="missed-figure">
              <div className="stat-label">Estimated missed fraud</div>
              <div className="stat-value">≈ {formatCount(m.estimate)}</div>
              <div className="stat-hint">
                95% interval {formatCount(m.estimate_low)} to {formatCount(m.estimate_high)}
              </div>
            </div>
            <div className="missed-figure">
              <div className="stat-label">Implied recall</div>
              <div className="stat-value">{pctOrDash(m.implied_recall)}</div>
              <div className="stat-hint">Confirmed ÷ (confirmed + estimated missed)</div>
            </div>
            <p className="missed-text">
              Recall can't be read off the alert queue, because nobody looks at what the model let through. So the
              team also reviews a few random unflagged purchases every day. They found fraud in{" "}
              <strong>
                {formatCount(m.fraud_found)} of {formatCount(m.audited)}
              </strong>{" "}
              ({pctOrDash(m.rate, 2)}). Scaled to all {formatCount(m.unflagged)} unflagged purchases, that is the
              estimate on the left. Audits are few and fraud is rare, so the interval is wide, and any analyst error
              on audits pushes the estimate up: see the README for how this compares with the hidden truth.
            </p>
          </div>
        ) : (
          <p className="muted">No random audits yet, so missed fraud can't be estimated.</p>
        )}
      </section>

      <div className="grid-2">
        <Breakdown
          title="By the model's top reason"
          note="Which reasons lead to real fraud, and which to false alarms"
          rows={report.by_reason}
          label={(r) => FEATURE_SHORT[r.top_reason ?? ""] ?? r.description ?? "No explanation stored"}
        />
        <Breakdown
          title="By category"
          note="Reviewed alerts per spending category"
          rows={report.by_category}
          label={(r) => titleCase(r.category ?? "")}
        />
      </div>

      {report.top_merchants.length > 0 && (
        <section className="card" aria-labelledby="merchants-title">
          <div className="card-head">
            <h2 id="merchants-title">Merchants with the most confirmed fraud</h2>
          </div>
          <table className="txn-table report-table">
            <thead>
              <tr>
                <th>Merchant</th>
                <th className="col-amount">Confirmed</th>
                <th className="col-amount">Amount</th>
              </tr>
            </thead>
            <tbody>
              {report.top_merchants.map((mr) => (
                <tr key={mr.merchant_name}>
                  <td>{mr.merchant_name}</td>
                  <td className="col-amount">{formatCount(mr.confirmed_fraud)}</td>
                  <td className="col-amount">{formatCurrency(mr.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}

function Breakdown({ title, note, rows, label }: {
  title: string;
  note: string;
  rows: ReportBreakdown[];
  label: (r: ReportBreakdown) => string;
}) {
  return (
    <section className="card">
      <div className="card-head">
        <h2>{title}</h2>
        <span className="muted small">{note}</span>
      </div>
      {rows.length === 0 ? (
        <p className="muted">No verdicts yet.</p>
      ) : (
        <table className="txn-table report-table">
          <thead>
            <tr>
              <th></th>
              <th className="col-amount">Reviewed</th>
              <th className="col-amount">Fraud</th>
              <th>Precision</th>
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, 8).map((r) => (
              <tr key={label(r)}>
                <td>{label(r)}</td>
                <td className="col-amount">{formatCount(r.reviewed)}</td>
                <td className="col-amount">{formatCount(r.confirmed_fraud)}</td>
                <td>
                  <span className="precision-bar" aria-label={pctOrDash(r.precision)}>
                    <span style={{ width: `${precisionWidth(r.confirmed_fraud, r.reviewed)}%` }} />
                  </span>
                  <span className="precision-value">{pctOrDash(r.precision, 0)}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
