import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../lib/api";
import { formatCount, formatCurrency } from "../lib/format";
import { logBollinger, weeklyCandles, type DayPoint } from "../lib/quant";

type Mode = "bands" | "candles";

// Rent lands on the 1st and is 20x a normal day; it would flatten the rest.
const EXCLUDED = ["housing"];

// Chart colours, kept in step with the CSS variables.
const C = {
  text: "#0b1f35",
  accent: "#005daa",
  risk: "#a35f1f",
  muted: "#5f6f82",
};

/** A quant-style view of daily spend: price panel, volume and model risk, from the real synthetic data. */
export function QuantChart() {
  const el = useRef<HTMLDivElement>(null);
  const [points, setPoints] = useState<DayPoint[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>("bands");
  const plotly = useRef<{ purge(el: HTMLElement): void } | null>(null);

  useEffect(() => {
    api.daily(EXCLUDED).then(
      (rows) => setPoints(rows.map((r) => ({ ...r, spend: Number(r.spend) }))),
      (err: Error) => setError(err.message),
    );
  }, []);

  const stats = useMemo(() => (points ? summarise(points) : null), [points]);

  useEffect(() => {
    if (!points || !el.current) return;
    const node = el.current;
    let cancelled = false;
    // Plotly is large, so it loads on demand in its own chunk.
    import("plotly.js-dist-min").then(({ default: Plotly }) => {
      if (cancelled) return;
      plotly.current = Plotly;
      const { data, layout } = figure(points, mode);
      Plotly.react(node, data, layout, { displayModeBar: false, responsive: true });
    });
    return () => {
      cancelled = true;
    };
  }, [points, mode]);

  // Free Plotly's listeners when the chart leaves the page. Synchronous, so a
  // remount (React's development double-mount included) always redraws after it.
  useEffect(() => {
    const node = el.current;
    return () => {
      if (node && plotly.current) plotly.current.purge(node);
    };
  }, []);

  if (error) return null;

  return (
    <section className="card quant-card" aria-labelledby="quant-title">
      <div className="card-head">
        <h2 id="quant-title">Day-to-day spend</h2>
        <div className="segmented" role="group" aria-label="Chart style">
          {(["bands", "candles"] as const).map((m) => (
            <button
              key={m}
              type="button"
              className={m === mode ? "seg seg--on" : "seg"}
              onClick={() => setMode(m)}
              aria-pressed={m === mode}
            >
              {m === "bands" ? "Line" : "Weekly candles"}
            </button>
          ))}
        </div>
      </div>
      {stats && (
        <div className="quant-stats">
          <div>
            <div className="stat-label">Last day</div>
            <div className="tape-stat">{formatCurrency(stats.last, true)}</div>
          </div>
          <div>
            <div className="stat-label">vs 20-day average</div>
            <div className="tape-stat">
              {stats.change >= 0 ? "+" : "−"}
              {Math.abs(stats.change * 100).toFixed(1)}%
            </div>
          </div>
          <div>
            <div className="stat-label">Model alerts</div>
            <div className="tape-stat down">{formatCount(stats.alerts)}</div>
          </div>
        </div>
      )}
      <div ref={el} className="quant-plot" role="img"
        aria-label="Daily spend excluding housing, with a 20-day moving average, normal range band and model alerts per day" />
      {!points && <p className="muted small">Loading chart…</p>}
      <div className="quant-key small">
        <span><i className="k-line" /> Spend</span>
        <span><i className="k-dash" /> 20-day average</span>
        <span><i className="k-band" /> Normal range</span>
        <span><i className="k-bar" /> Model alerts</span>
        <span className="muted">Housing left out (rent days are 20× a normal day).</span>
      </div>
    </section>
  );
}

function summarise(points: DayPoint[]) {
  const spend = points.map((p) => p.spend);
  const { mid } = logBollinger(spend, 20, 2);
  const last = spend[spend.length - 1] ?? 0;
  const avg = mid[mid.length - 1] ?? last;
  return {
    last,
    change: avg ? (last - avg) / avg : 0,
    alerts: points.reduce((n, p) => n + p.flagged, 0),
  };
}

function figure(points: DayPoint[], mode: Mode) {
  const x = points.map((p) => p.date);
  const spend = points.map((p) => p.spend);
  const { mid, upper, lower } = logBollinger(spend, 20, 2);
  const floor = Math.min(...spend, ...lower.filter((v): v is number => v !== null)) * 0.9;
  const ceil = Math.max(...spend, ...upper.filter((v): v is number => v !== null)) * 1.05;

  const band = [
    { x, y: lower, type: "scatter", mode: "lines", line: { width: 0 }, hoverinfo: "skip" },
    { x, y: upper, type: "scatter", mode: "lines", line: { width: 0 }, hoverinfo: "skip",
      fill: "tonexty", fillcolor: "rgba(0,93,170,0.08)" },
  ];
  const avg = { x, y: mid, type: "scatter", mode: "lines", name: "20-day avg",
    line: { color: C.muted, width: 1.5 },
    hovertemplate: "%{y:$,.0f}" };

  const price: Record<string, unknown>[] =
    mode === "bands"
      ? [
          ...band,
          { x, y: spend, type: "scatter", mode: "lines", name: "Spend",
            line: { color: C.accent, width: 1.25 },
            hovertemplate: "%{y:$,.0f}" },
          avg,
        ]
      : [
          ...band,
          ((c) => ({
            type: "candlestick", name: "Week", x: c.map((k) => k.start), open: c.map((k) => k.open),
            high: c.map((k) => k.high), low: c.map((k) => k.low), close: c.map((k) => k.close),
            increasing: { line: { color: C.accent, width: 1 }, fillcolor: C.accent },
            decreasing: { line: { color: C.muted, width: 1 }, fillcolor: C.muted },
            whiskerwidth: 0,
          }))(weeklyCandles(points)),
          avg,
        ];

  const data = [
    ...price,
    { x, y: points.map((p) => p.flagged), type: "bar", name: "Alerts", yaxis: "y2",
      marker: { color: C.risk }, hovertemplate: "%{y} alerts" },
  ];

  const axis = { gridcolor: "#e6ebf1", zeroline: false, showline: false,
    tickfont: { color: C.muted, size: 10 } };
  const layout = {
    paper_bgcolor: "rgba(0,0,0,0)",
    plot_bgcolor: "rgba(0,0,0,0)",
    font: { family: "FF Meta, Meta Pro, Fira Sans, system-ui, sans-serif", color: C.text, size: 11 },
    margin: { l: 52, r: 12, t: 8, b: 28 },
    height: 360,
    showlegend: false,
    hovermode: "x unified",
    hoverlabel: { bgcolor: "#ffffff", bordercolor: "#c3ccd7", font: { color: C.text } },
    xaxis: { ...axis, showgrid: false, type: "date", rangeslider: { visible: false },
      showspikes: true, spikemode: "across", spikecolor: "#9aa7b6", spikethickness: 1, spikedash: "solid" },
    yaxis: { ...axis, domain: [0.26, 1], range: [floor, ceil], nticks: 5, tickprefix: "$", tickformat: "~s" },
    yaxis2: { ...axis, domain: [0, 0.18], nticks: 3, tickformat: "d" },
    bargap: 0.35,
  };
  return { data, layout };
}
