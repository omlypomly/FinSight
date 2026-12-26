import { useMemo, useState } from "react";
import type { ModelInfo, OperatingCurve } from "../lib/api";
import { formatCount, formatCurrency } from "../lib/format";
import { nearestIndex, pickCapacity, pickCost, pointAt, type Point } from "../lib/threshold";
import { PlotlyChart, baseLayout } from "./PlotlyChart";
import { useChartColors } from "../lib/theme";

type Mode = "capacity" | "cost";
const pct = (v: number) => `${(v * 100).toFixed(1)}%`;
const POLICY_LABEL = { f1: "best F1", capacity: "analyst capacity", cost: "lowest cost" } as const;

/**
 * What-if tool for the alert threshold. The cut-off is chosen on the validation
 * month and measured on the test months, exactly like the trained model's.
 */
export function ThresholdTool({ model }: { model: ModelInfo }) {
  const curves = model.metrics.operating_curve;
  const policy = model.metrics.threshold_policy;
  const [mode, setMode] = useState<Mode>("capacity");
  const [perDay, setPerDay] = useState(policy?.alerts_per_day ?? 10);
  const [reviewCost, setReviewCost] = useState(policy?.review_cost ?? 15);

  if (!curves || !policy) {
    return (
      <section className="card muted">
        This model was trained before threshold policies existed. Retrain with <code>python -m app.ml.cli</code>.
      </section>
    );
  }
  return (
    <ThresholdBody
      val={curves.validation}
      test={curves.test}
      live={model.threshold}
      livePolicy={policy.policy}
      mode={mode}
      setMode={setMode}
      perDay={perDay}
      setPerDay={setPerDay}
      reviewCost={reviewCost}
      setReviewCost={setReviewCost}
    />
  );
}

interface BodyProps {
  val: OperatingCurve;
  test: OperatingCurve;
  live: number;
  livePolicy: keyof typeof POLICY_LABEL;
  mode: Mode;
  setMode: (m: Mode) => void;
  perDay: number;
  setPerDay: (n: number) => void;
  reviewCost: number;
  setReviewCost: (n: number) => void;
}

function ThresholdBody(p: BodyProps) {
  const { val, test, live, mode, perDay, reviewCost } = p;
  const chosen = mode === "capacity" ? pickCapacity(val, perDay) : pickCost(val, reviewCost);
  const liveIdx = nearestIndex(val, live);
  const rows: { label: string; v: Point; t: Point }[] = [
    { label: `Live model (${POLICY_LABEL[p.livePolicy]})`, v: pointAt(val, liveIdx, reviewCost), t: pointAt(test, liveIdx, reviewCost) },
    { label: "Your choice", v: pointAt(val, chosen, reviewCost), t: pointAt(test, chosen, reviewCost) },
  ];

  const colors = useChartColors();
  const figure = useMemo(() => {
    const pts = val.alerts.map((_, i) => pointAt(val, i, reviewCost)).filter((q) => q.alerts > 0);
    const x = pts.map((q) => q.alertsPerDay);
    const c = pointAt(val, chosen, reviewCost);
    const l = pointAt(val, liveIdx, reviewCost);
    return {
      data: [
        { type: "scatter", mode: "lines", name: "Precision", x, y: pts.map((q) => q.precision), line: { color: colors.accent, width: 2 },
          hovertemplate: "%{y:.1%} precision<extra></extra>" },
        { type: "scatter", mode: "lines", name: "Recall", x, y: pts.map((q) => q.recall), line: { color: colors.risk, width: 2 },
          hovertemplate: "%{y:.1%} recall<extra></extra>" },
        { type: "scatter", mode: "markers", name: "Live model", x: [l.alertsPerDay, l.alertsPerDay], y: [l.precision, l.recall],
          marker: { color: colors.neutral, size: 9, symbol: "diamond" }, hoverinfo: "skip" },
        { type: "scatter", mode: "markers", name: "Your choice", x: [c.alertsPerDay, c.alertsPerDay], y: [c.precision, c.recall],
          marker: { color: colors.text, size: 9 }, hoverinfo: "skip" },
      ] as Record<string, unknown>[],
      layout: baseLayout(colors, {
        height: 300,
        xaxis: { type: "log", title: { text: "Alerts per day (validation month)", font: { size: 11 } }, gridcolor: colors.grid },
        yaxis: { range: [0, 1.02], tickformat: ".0%", gridcolor: colors.grid, zeroline: false },
        shapes: [{ type: "line", x0: c.alertsPerDay, x1: c.alertsPerDay, y0: 0, y1: 1, yref: "paper",
          line: { color: colors.text, width: 1, dash: "dot" } }],
      }),
    };
  }, [val, chosen, liveIdx, reviewCost, colors]);

  const cmd = mode === "capacity"
    ? `python -m app.ml.cli --threshold-policy capacity --alerts-per-day ${perDay}`
    : `python -m app.ml.cli --threshold-policy cost --review-cost ${reviewCost}`;

  return (
    <div className="lab">
      <section className="card card--lead" aria-labelledby="thr-title">
        <div className="card-head">
          <h2 id="thr-title">Choose the alert threshold</h2>
          <div className="segmented" role="tablist" aria-label="Policy">
            {(["capacity", "cost"] as const).map((m) => (
              <button key={m} type="button" role="tab" aria-selected={mode === m}
                className={mode === m ? "seg seg--on" : "seg"} onClick={() => p.setMode(m)}>
                {m === "capacity" ? "By analyst capacity" : "By cost"}
              </button>
            ))}
          </div>
        </div>
        <p className="muted small thr-intro">
          F1 treats a missed fraud and a false alarm as equally bad and ignores how many alerts people can work. A
          bank sets the cut-off from capacity or cost instead. The choice is made on the validation month and
          measured on the two test months the model never saw.
        </p>
        <div className="thr-controls">
          {mode === "capacity" ? (
            <label className="thr-slider">
              <span className="field-label">Analysts can review</span>
              <input type="range" min={1} max={40} step={1} value={perDay}
                onChange={(e) => p.setPerDay(Number(e.target.value))} aria-label="Alerts per day" />
              <strong>{perDay} alerts a day</strong>
            </label>
          ) : null}
          <label className="thr-slider">
            <span className="field-label">Analyst time per alert</span>
            <input type="range" min={1} max={100} step={1} value={reviewCost}
              onChange={(e) => p.setReviewCost(Number(e.target.value))} aria-label="Review cost in dollars" />
            <strong>${reviewCost}</strong>
          </label>
        </div>
        <PlotlyChart data={figure.data} layout={figure.layout} label="Precision and recall by alerts per day" />
      </section>

      <section className="card" aria-labelledby="thr-compare">
        <div className="card-head">
          <h2 id="thr-compare">On the test months (May and June)</h2>
          <span className="muted small">Cost = ${reviewCost} × alerts + fraud dollars not alerted</span>
        </div>
        <table className="txn-table report-table">
          <thead>
            <tr>
              <th></th>
              <th className="col-amount">Threshold</th>
              <th className="col-amount">Alerts/day</th>
              <th className="col-amount">Precision</th>
              <th className="col-amount">Recall</th>
              <th className="col-amount">Fraud $ caught</th>
              <th className="col-amount">Fraud $ missed</th>
              <th className="col-amount">Total cost</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ label, t }) => (
              <tr key={label}>
                <td>{label}</td>
                <td className="col-amount mono">{t.threshold.toFixed(4)}</td>
                <td className="col-amount">{t.alertsPerDay.toFixed(1)}</td>
                <td className="col-amount">{pct(t.precision)}</td>
                <td className="col-amount">{pct(t.recall)}</td>
                <td className="col-amount">{formatCurrency(t.caught)}</td>
                <td className="col-amount">{formatCurrency(t.missed)}</td>
                <td className="col-amount">{formatCurrency(t.cost)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="muted small thr-foot">
          {formatCount(test.positives)} anomalies worth {formatCurrency(test.fraud_amount)} in the test months. To make
          this choice live, retrain with <code>{cmd}</code>. Grid points are approximate (about 160 cut-offs).
        </p>
      </section>
    </div>
  );
}
