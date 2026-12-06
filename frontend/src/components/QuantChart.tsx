import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../lib/api";
import { formatCount, formatCurrency } from "../lib/format";
import { breakouts, logBollinger, sma, topDays, weeklyCandles, type DayPoint } from "../lib/quant";

type Mode = "bands" | "candles";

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
    api.daily().then(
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
        <h2 id="quant-title">Spend tape · daily</h2>
        <div className="segmented" role="group" aria-label="Chart style">
          {(["bands", "candles"] as const).map((m) => (
            <button
              key={m}
              type="button"
              className={m === mode ? "seg seg--on" : "seg"}
              onClick={() => setMode(m)}
              aria-pressed={m === mode}
            >
              {m === "bands" ? "Line + bands" : "Weekly candles"}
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
            <div className="stat-label">Alert days</div>
            <div className="tape-stat down">{formatCount(stats.alertDays)}</div>
          </div>
        </div>
      )}
      <div ref={el} className="quant-plot" role="img"
        aria-label="Daily spend with a 20-day moving average and volatility bands, daily purchase volume, and the model's mean anomaly score" />
      {!points && <p className="muted small">Loading chart…</p>}
      <p className="muted small quant-note">
        Top (log scale): daily spend with 7- and 20-day moving averages and ±2σ bands on log spend (purple);
        diamonds close above the band, red triangles mark the busiest 10% of alert days. Middle: purchases per day
        (violet when down on the day before). Bottom: model alerts per day (red) and mean anomaly score (purple).
        Built from the stored synthetic data; the monthly spikes are rent and other bills.
      </p>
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
    alertDays: points.filter((p) => p.flagged > 0).length,
  };
}

function figure(points: DayPoint[], mode: Mode) {
  const x = points.map((p) => p.date);
  const spend = points.map((p) => p.spend);
  const { mid, upper, lower } = logBollinger(spend, 20, 2);
  const ma7 = sma(spend, 7);
  const out = breakouts(spend, upper);
  const hot = topDays(points.map((p) => p.flagged), 0.1); // the busiest 10% of alert days

  const price: Record<string, unknown>[] =
    mode === "bands"
      ? [
          { x, y: lower, type: "scatter", mode: "lines", line: { width: 0.6, color: "rgba(176,38,255,0.55)" },
            hoverinfo: "skip", showlegend: false },
          { x, y: upper, type: "scatter", mode: "lines", line: { width: 0.6, color: "rgba(176,38,255,0.55)" },
            fill: "tonexty", fillcolor: "rgba(176,38,255,0.14)", name: "±2σ band", hoverinfo: "skip" },
          { x, y: mid, type: "scatter", mode: "lines", name: "MA 20", line: { color: C.purple, width: 1.6, dash: "dot" } },
          { x, y: ma7, type: "scatter", mode: "lines", name: "MA 7", line: { color: C.blue, width: 1.6 } },
          { x, y: spend, type: "scatter", mode: "lines", name: "Spend",
            line: { color: C.white, width: 1.4, shape: "spline", smoothing: 0.5 } },
        ]
      : [
          ((c) => ({
            type: "candlestick", name: "Weekly", x: c.map((k) => k.start), open: c.map((k) => k.open),
            high: c.map((k) => k.high), low: c.map((k) => k.low), close: c.map((k) => k.close),
            increasing: { line: { color: C.blue, width: 1.2 }, fillcolor: C.blue },
            decreasing: { line: { color: C.red, width: 1.2 }, fillcolor: C.red },
          }))(weeklyCandles(points)),
          { x, y: mid, type: "scatter", mode: "lines", name: "MA 20", line: { color: C.purple, width: 1.6, dash: "dot" } },
        ];

  const data = [
    ...price,
    { x: out.map((i) => x[i]), y: out.map((i) => spend[i]), type: "scatter", mode: "markers", name: "Breakout",
      marker: { symbol: "diamond", size: 8, color: C.purple, line: { color: C.white, width: 1 } } },
    { x: hot.map((i) => x[i]), y: hot.map((i) => spend[i] * 1.25), type: "scatter", mode: "markers",
      name: "Alert spike", text: hot.map((i) => `${points[i].flagged} alerts`), hovertemplate: "%{text}<extra></extra>",
      marker: { symbol: "triangle-down", color: C.red, size: 9, line: { color: "#000", width: 0.5 } } },
    { x, y: points.map((p) => p.count), type: "bar", name: "Purchases", yaxis: "y2",
      marker: { color: points.map((p, i) => (i > 0 && p.count < points[i - 1].count ? C.violet : C.blue)), opacity: 0.9 } },
    { x, y: points.map((p) => p.flagged), type: "bar", name: "Alerts / day", yaxis: "y3",
      marker: { color: C.red, opacity: 0.9 } },
    { x, y: points.map((p) => p.mean_score), type: "scatter", mode: "lines", name: "Mean score", yaxis: "y4",
      line: { color: C.purple, width: 1.6, shape: "spline" } },
  ];

  const axis = { gridcolor: C.grid, zerolinecolor: C.grid, linecolor: C.grid, tickfont: { color: C.muted, size: 10 } };
  const layout = {
    paper_bgcolor: "#000",
    plot_bgcolor: "#000",
    font: { family: "Inter Variable, Inter, IBM Plex Sans, Roboto, system-ui, sans-serif", color: C.white, size: 11 },
    margin: { l: 56, r: 48, t: 8, b: 28 },
    height: 480,
    hovermode: "x unified",
    hoverlabel: { bgcolor: "#0a0612", bordercolor: C.purple, font: { color: C.white } },
    showlegend: true,
    legend: { orientation: "h", x: 0, y: 1.07, font: { color: C.muted, size: 10 }, bgcolor: "rgba(0,0,0,0)" },
    xaxis: { ...axis, showspikes: true, spikemode: "across", spikecolor: C.purple, spikethickness: 1, spikedash: "dot",
      rangeslider: { visible: false }, type: "date" },
    yaxis: { ...axis, domain: [0.44, 1], type: "log", dtick: "D2", tickprefix: "$", tickformat: "~s" },
    yaxis2: { ...axis, domain: [0.23, 0.39], tickformat: "~s" },
    yaxis3: { ...axis, domain: [0, 0.18], tickformat: "d" },
    yaxis4: { ...axis, overlaying: "y3", side: "right", showgrid: false, tickformat: ".2f" },
    bargap: 0.2,
    transition: { duration: 500, easing: "cubic-in-out" },
  };
  return { data, layout };
}
