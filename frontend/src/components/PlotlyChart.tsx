import { useEffect, useRef } from "react";
import type { ChartColors } from "../lib/theme";

interface Props {
  data: Record<string, unknown>[];
  layout: Record<string, unknown>;
  className?: string;
  label: string;
}

/** A Plotly figure, loaded on demand in its own chunk (Plotly is large). */
export function PlotlyChart({ data, layout, className, label }: Props) {
  const el = useRef<HTMLDivElement>(null);
  const plotly = useRef<{ purge(el: HTMLElement): void } | null>(null);

  useEffect(() => {
    const node = el.current;
    if (!node) return;
    let cancelled = false;
    import("plotly.js-dist-min").then(({ default: Plotly }) => {
      if (cancelled) return;
      plotly.current = Plotly;
      Plotly.react(node, data, layout, { displayModeBar: false, responsive: true });
    });
    return () => {
      cancelled = true;
    };
  }, [data, layout]);

  useEffect(() => {
    const node = el.current;
    return () => {
      if (node && plotly.current) plotly.current.purge(node);
    };
  }, []);

  return <div ref={el} className={className ?? "chart"} role="img" aria-label={label} />;
}

/** Shared chart styling, matching the quant chart. */
export function baseLayout(c: ChartColors, extra: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    font: { family: "FF Meta, Meta Pro, Fira Sans, system-ui, sans-serif", size: 12, color: c.text2 },
    paper_bgcolor: "rgba(0,0,0,0)",
    plot_bgcolor: "rgba(0,0,0,0)",
    margin: { l: 48, r: 16, t: 8, b: 36 },
    hovermode: "x unified",
    hoverlabel: { bgcolor: c.surface, bordercolor: c.border, font: { color: c.text } },
    showlegend: true,
    legend: { orientation: "h", y: 1.12, x: 0, font: { size: 11 } },
    xaxis: { gridcolor: c.grid, zeroline: false, linecolor: c.grid },
    yaxis: { gridcolor: c.grid, zeroline: false },
    ...extra,
  };
}
