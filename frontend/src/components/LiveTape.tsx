import { useEffect, useMemo, useRef, useState } from "react";
import { api, type Transaction } from "../lib/api";
import { formatCount, formatMoney, splitTimestamp } from "../lib/format";
import { prefersReducedMotion, useCountUp } from "../lib/motion";
import { EMPTY_REPLAY, advance, shiftHours, smoothPath, type ReplayState } from "../lib/replay";

const SPEEDS = [1, 2, 4] as const;
const BASE_MS = 900; // one transaction per 0.9 s at 1x
const HISTORY = 48; // bars in the chart

/** A replay of the stored synthetic transactions, played like a trading tape. */
export function LiveTape() {
  const [items, setItems] = useState<Transaction[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [state, setState] = useState<ReplayState>(EMPTY_REPLAY);
  const [history, setHistory] = useState<Transaction[]>([]);
  const [paused, setPaused] = useState(prefersReducedMotion);
  const [speed, setSpeed] = useState<(typeof SPEEDS)[number]>(1);
  const itemsRef = useRef<Transaction[]>([]);
  const stateRef = useRef<ReplayState>(EMPTY_REPLAY);

  useEffect(() => {
    // Replay 500 purchases (the API's page limit) starting two hours before
    // the most recent alert, in time order, so the window shows how an alert
    // looks in the flow of ordinary spending.
    const latestAlert = new URLSearchParams({ flagged: "true", sort: "timestamp", order: "desc", limit: "1" });
    api
      .transactions(latestAlert)
      .then((alerts) => {
        const last = alerts.items[0];
        const q = new URLSearchParams({ sort: "timestamp", limit: "500", direction: "debit" });
        if (last) {
          q.set("order", "asc");
          q.set("start", shiftHours(last.timestamp, -2));
        } else {
          q.set("order", "desc"); // no model yet: the latest 500 purchases
        }
        return api.transactions(q);
      })
      .then(
        (page) => {
          const chrono = chronological(page.items);
          itemsRef.current = chrono;
          setItems(chrono);
          // Pre-fill a full chart so the panel never starts empty.
          let s = EMPTY_REPLAY;
          for (let i = 0; i < HISTORY; i++) s = advance(s, chrono);
          stateRef.current = s;
          setState(s);
          setHistory(chrono.slice(0, HISTORY));
        },
        (err: Error) => setError(err.message),
      );
  }, []);

  useEffect(() => {
    if (paused || !items) return;
    const t = window.setInterval(() => {
      const next = advance(stateRef.current, itemsRef.current);
      stateRef.current = next;
      setState(next);
      setHistory((h) => [...h, next.tape[0]].slice(-HISTORY));
    }, BASE_MS / speed);
    return () => window.clearInterval(t);
  }, [paused, items, speed]);

  const spend = useCountUp(state.spend, 600);
  const chart = useMemo(() => buildChart(history), [history]);

  if (error) return null; // the rest of the overview still works without the tape
  if (!items) return <div className="card muted tape-card">Loading replay…</div>;

  const now = state.tape[0];
  return (
    <section className="card tape-card" aria-labelledby="tape-title">
      <div className="card-head">
        <h2 id="tape-title">
          <span className={paused ? "rec rec--paused" : "rec"} aria-hidden /> Transaction tape
        </h2>
        <div className="tape-controls">
          <span className="tape-badge" title="Stored synthetic transactions played back in time order">
            REPLAY · SYNTHETIC
          </span>
          <div className="segmented" role="group" aria-label="Replay speed">
            {SPEEDS.map((s) => (
              <button
                key={s}
                type="button"
                className={s === speed ? "seg seg--on" : "seg"}
                onClick={() => setSpeed(s)}
                aria-pressed={s === speed}
              >
                {s}×
              </button>
            ))}
          </div>
          <button type="button" className="btn" onClick={() => setPaused((p) => !p)} aria-pressed={paused}>
            {paused ? "▶ Play" : "❚❚ Pause"}
          </button>
        </div>
      </div>

      <div className="tape-grid">
        <div className="tape-chart">
          <div className="tape-stats">
            <div>
              <div className="stat-label">Replay clock</div>
              <div className="tape-stat">{now ? clock(now.timestamp) : "—"}</div>
            </div>
            <div>
              <div className="stat-label">Spend played</div>
              <div className="tape-stat">{formatMoney(spend)}</div>
            </div>
            <div>
              <div className="stat-label">Purchases</div>
              <div className="tape-stat">{formatCount(state.played)}</div>
            </div>
            <div>
              <div className="stat-label">Flagged</div>
              <div className="tape-stat tape-stat--red">{formatCount(state.alerts)}</div>
            </div>
          </div>
          <svg viewBox="0 0 480 150" preserveAspectRatio="none" className="tape-svg" role="img"
            aria-label="Amounts of the most recent replayed purchases; red bars were flagged by the model">
            {[30, 60, 90, 120].map((y) => (
              <line key={y} x1="0" x2="480" y1={y} y2={y} className="tape-gridline" />
            ))}
            {chart.bars.map((b) => (
              <rect key={b.id} x={b.x} y={b.y} width={b.w} height={b.h} className={b.flagged ? "bar bar--red" : "bar"} />
            ))}
            <path d={chart.line} className="tape-line" />
          </svg>
          <p className="muted small tape-note">
            Bars: each purchase's amount (log scale), red when the model flagged it. Line: rolling average. This
            replays 500 stored synthetic purchases from two hours before the latest alert, in time order, then
            loops. It is not a live feed.
          </p>
        </div>

        <ol className="tape" aria-live="off">
          {state.tape.map((t) => {
            const { time } = splitTimestamp(t.timestamp);
            return (
              <li key={`${t.transaction_id}-${state.loops}`} className={t.flagged ? "tape-row tape-row--red" : "tape-row"}>
                <span className="tape-time">{time}</span>
                <span className="tape-merchant">{t.merchant_name}</span>
                <span className="tape-amount">{formatMoney(t.amount)}</span>
                <span className="tape-flag">{t.flagged ? "ALERT" : t.anomaly_score?.toFixed(2) ?? ""}</span>
              </li>
            );
          })}
        </ol>
      </div>
    </section>
  );
}

function buildChart(history: Transaction[]) {
  const W = 480;
  const H = 150;
  const slot = W / HISTORY;
  const logs = history.map((t) => Math.log1p(Number(t.amount)));
  const max = Math.max(...logs, Math.log1p(1000));
  const offset = HISTORY - history.length; // fill from the right, like a chart scrolling left
  const bars = history.map((t, i) => {
    const h = Math.max(2, (logs[i] / max) * (H - 12));
    return { id: `${t.transaction_id}-${i}`, x: (offset + i) * slot + 1, y: H - h, w: slot - 2, h, flagged: !!t.flagged };
  });
  const avg: [number, number][] = logs.map((_, i) => {
    const win = logs.slice(Math.max(0, i - 5), i + 1);
    const m = win.reduce((s, v) => s + v, 0) / win.length;
    return [Number(((offset + i) * slot + slot / 2).toFixed(1)), Number((H - (m / max) * (H - 12)).toFixed(1))];
  });
  return { bars, line: smoothPath(avg) };
}

/** "Jun 30 09:36" for the replay clock. */
function clock(iso: string): string {
  const { date, time } = splitTimestamp(iso);
  return `${date.replace(/, \d{4}$/, "")} ${time}`;
}

/** Oldest first, whichever order the page came in. */
function chronological(items: Transaction[]): Transaction[] {
  return [...items].sort((a, b) => a.timestamp.localeCompare(b.timestamp) || a.transaction_id.localeCompare(b.transaction_id));
}
