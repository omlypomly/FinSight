import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../lib/api";
import { formatCount, formatCurrency } from "../lib/format";
import { breakouts, logBollinger, weeklyCandles, type DayPoint } from "../lib/quant";

type Mode = "bands" | "candles";

// Rent lands on the 1st and is 20x a normal day; it would flatten the rest.
const EXCLUDED = ["housing"];

// Saturated desk colours, read from the CSS variables' values.
const C = {
  white: "#ffffff",
  blue: "#1f5cff",
  red: "#ff1744",
  purple: "#b026ff",
  violet: "#7c3aed",
  grid: "#16121f",
  muted: "#9a98a8",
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
        <h2 id="quant-title">Day-to-day spend · daily</h2>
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
            <div className="stat-label">vs 20-day avg</div>
            <div className={stats.change >= 0 ? "tape-stat up" : "tape-stat down"}>
              {stats.change >= 0 ? "▲" : "▼"} {Math.abs(stats.change * 100).toFixed(1)}%
            </div>
          </div>
          <div>
            <div className="stat-label">Daily volatility</div>
            <div className="tape-stat">{(stats.vol * 100).toFixed(1)}%</div>
          </div>
          <div>
            <div className="stat-label">Breakout days</div>
            <div className="tape-stat purple">{formatCount(stats.breakouts)}</div>
          </div>
          <div>
            <div className="stat-label">Model alerts</div>
            <div className="tape-stat down">{formatCount(stats.alerts)}</div>
          </div>
        </div>
      )}
      <div ref={el} className="quant-plot" role="img"
        aria-label="Daily spend excluding housing, with a 20-day moving average, volatility band and model alerts per day" />
      {!points && <p className="muted small">Loading chart…</p>}
      <div className="quant-key small">
        <span><i className="k-line" /> Spend</span>
        <span><i className="k-dash" /> 20-day average</span>
        <span><i className="k-band" /> ±2σ band</span>
        <span><i className="k-dot" /> Breakout</span>
        <span><i className="k-bar" /> Model alerts</span>
        <span className="muted">Housing left out: rent days are 20× a normal day. Synthetic data.</span>
      </div>
    </section>
  );
}

function summarise(points: DayPoint[]) {
  const spend = points.map((p) => p.spend);
  const { mid, upper } = logBollinger(spend, 20, 2);
  const last = spend[spend.length - 1] ?? 0;
  const avg = mid[mid.length - 1] ?? last;
  const returns = spend.slice(1).map((v, i) => Math.log(v / Math.max(spend[i], 1)));
  const mean = returns.reduce((s, r) => s + r, 0) / Math.max(returns.length, 1);
  const vol = Math.sqrt(returns.reduce((s, r) => s + (r - mean) ** 2, 0) / Math.max(returns.length, 1));
  return {
    last,
    change: avg ? (last - avg) / avg : 0,
    vol,
    breakouts: breakouts(spend, upper).length,
    alerts: points.reduce((n, p) => n + p.flagged, 0),
  };
}

function figure(points: DayPoint[], mode: Mode) {
  const x = points.map((p) => p.date);
  const spend = points.map((p) => p.spend);
  const { mid, upper, lower } = logBollinger(spend, 20, 2);
  const out = breakouts(spend, upper);
  const floor = Math.min(...spend, ...lower.filter((v): v is number => v !== null)) * 0.9;
  const ceil = Math.max(...spend, ...upper.filter((v): v is number => v !== null)) * 1.05;

  const band = [
    { x, y: lower, type: "scatter", mode: "lines", line: { width: 0, shape: "spline" }, hoverinfo: "skip" },
    { x, y: upper, type: "scatter", mode: "lines", line: { width: 0, shape: "spline" }, hoverinfo: "skip",
      fill: "tonexty", fillcolor: "rgba(176,38,255,0.09)" },
  ];
  const avg = { x, y: mid, type: "scatter", mode: "lines", name: "20-day avg",
    line: { color: "rgba(199,125,255,0.9)", width: 1.2, dash: "dot", shape: "spline" },
    hovertemplate: "%{y:$,.0f}" };

  const price: Record<string, unknown>[] =
    mode === "bands"
      ? [
          ...band,
          // An invisible floor so the spend line can carry a soft gradient down to the axis.
          { x, y: x.map(() => floor), type: "scatter", mode: "lines", line: { width: 0 }, hoverinfo: "skip" },
          { x, y: spend, type: "scatter", mode: "lines", name: "Spend", fill: "tonexty",
            fillgradient: { type: "vertical", colorscale: [[0, "rgba(124,58,237,0)"], [1, "rgba(176,38,255,0.32)"]] },
            line: { color: C.white, width: 1.6, shape: "spline", smoothing: 0.6 },
            hovertemplate: "%{y:$,.0f}" },
          avg,
          { x: out.map((i) => x[i]), y: out.map((i) => spend[i]), type: "scatter", mode: "markers", name: "Breakout",
            marker: { size: 7, color: C.purple, line: { color: C.white, width: 1.5 } }, hovertemplate: "breakout" },
        ]
      : [
          ...band,
          ((c) => ({
            type: "candlestick", name: "Week", x: c.map((k) => k.start), open: c.map((k) => k.open),
            high: c.map((k) => k.high), low: c.map((k) => k.low), close: c.map((k) => k.close),
            increasing: { line: { color: C.blue, width: 1 }, fillcolor: C.blue },
            decreasing: { line: { color: C.red, width: 1 }, fillcolor: C.red },
            whiskerwidth: 0,
          }))(weeklyCandles(points)),
          avg,
        ];

  const data = [
    ...price,
    { x, y: points.map((p) => p.flagged), type: "bar", name: "Alerts", yaxis: "y2",
      marker: { color: "rgba(255,23,68,0.75)" }, hovertemplate: "%{y} alerts" },
  ];

  const axis = { gridcolor: "rgba(255,255,255,0.05)", zeroline: false, showline: false,
    tickfont: { color: C.muted, size: 10 } };
  const layout = {
    paper_bgcolor: "rgba(0,0,0,0)",
    plot_bgcolor: "rgba(0,0,0,0)",
    font: { family: "Inter Variable, Inter, IBM Plex Sans, Roboto, system-ui, sans-serif", color: C.white, size: 11 },
    margin: { l: 52, r: 12, t: 8, b: 28 },
    height: 400,
    showlegend: false,
    hovermode: "x unified",
    hoverlabel: { bgcolor: "#0a0612", bordercolor: "rgba(176,38,255,0.6)", font: { color: C.white } },
    xaxis: { ...axis, showgrid: false, type: "date", rangeslider: { visible: false },
      showspikes: true, spikemode: "across", spikecolor: "rgba(176,38,255,0.6)", spikethickness: 1, spikedash: "solid" },
    yaxis: { ...axis, domain: [0.26, 1], range: [floor, ceil], nticks: 5, tickprefix: "$", tickformat: "~s" },
    yaxis2: { ...axis, domain: [0, 0.18], nticks: 3, tickformat: "d" },
    bargap: 0.35,
  };
  return { data, layout };
}
