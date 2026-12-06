// The "live" tape on the overview is a replay: it plays the stored synthetic
// transactions back in time order, a few per second, and says so on screen.
// Nothing here pretends to be real-time market or bank data.

import type { Transaction } from "./api";

export interface ReplayState {
  cursor: number; // index of the next transaction to play
  loops: number; // how many times the replay has wrapped around
  tape: Transaction[]; // newest first, at most ``window`` rows
  spend: number; // debits played so far in this loop
  played: number;
  alerts: number;
}

export const EMPTY_REPLAY: ReplayState = { cursor: 0, loops: 0, tape: [], spend: 0, played: 0, alerts: 0 };

/** Play the next transaction. ``items`` must be in chronological order. */
export function advance(state: ReplayState, items: Transaction[], window = 12): ReplayState {
  if (items.length === 0) return state;
  const wrapped = state.cursor >= items.length;
  const base = wrapped ? { ...EMPTY_REPLAY, loops: state.loops + 1 } : state;
  const cursor = wrapped ? 0 : state.cursor;
  const t = items[cursor];
  const debit = t.direction === "debit";
  return {
    cursor: cursor + 1,
    loops: base.loops,
    tape: [t, ...base.tape].slice(0, window),
    spend: base.spend + (debit ? Number(t.amount) : 0),
    played: base.played + 1,
    alerts: base.alerts + (t.flagged ? 1 : 0),
  };
}

/** SVG path through the points, smoothed with Catmull-Rom curves (a fluid line). */
export function smoothPath(points: [number, number][]): string {
  if (points.length === 0) return "";
  if (points.length === 1) return `M${points[0][0]},${points[0][1]}`;
  let d = `M${points[0][0]},${points[0][1]}`;
  for (let i = 0; i < points.length - 1; i++) {
    const p0 = points[Math.max(i - 1, 0)];
    const p1 = points[i];
    const p2 = points[i + 1];
    const p3 = points[Math.min(i + 2, points.length - 1)];
    const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
    const c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
    d += ` C${c1[0].toFixed(1)},${c1[1].toFixed(1)} ${c2[0].toFixed(1)},${c2[1].toFixed(1)} ${p2[0]},${p2[1]}`;
  }
  return d;
}

/** ``iso`` (a naive local timestamp) moved by ``hours``, in the same naive format. */
export function shiftHours(iso: string, hours: number): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})/.exec(iso);
  if (!m) return iso;
  const [, y, mo, d, h, mi, se] = m.map(Number);
  // Date.UTC treats the naive time as UTC, so no local zone shifts it.
  const t = new Date(Date.UTC(y, mo - 1, d, h + hours, mi, se));
  return t.toISOString().slice(0, 19);
}
