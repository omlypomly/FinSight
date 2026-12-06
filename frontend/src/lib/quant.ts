// Market-style indicators over the daily spend series, computed in the browser.
// Pure functions so they are unit tested; the chart only draws their output.

export interface DayPoint {
  date: string;
  spend: number;
  count: number;
  flagged: number;
  mean_score: number | null;
}

/** Simple moving average; null until the window is full. */
export function sma(values: number[], n: number): (number | null)[] {
  let sum = 0;
  return values.map((v, i) => {
    sum += v;
    if (i >= n) sum -= values[i - n];
    return i >= n - 1 ? sum / n : null;
  });
}

/**
 * Bollinger bands: moving average plus and minus ``k`` rolling standard
 * deviations (population). A day outside the bands is unusual *for the
 * recent past*, the same idea the anomaly model applies per customer.
 */
export function bollinger(values: number[], n = 20, k = 2) {
  const mid = sma(values, n);
  const upper: (number | null)[] = [];
  const lower: (number | null)[] = [];
  values.forEach((_, i) => {
    const m = mid[i];
    if (m === null) {
      upper.push(null);
      lower.push(null);
      return;
    }
    const win = values.slice(i - n + 1, i + 1);
    const sd = Math.sqrt(win.reduce((s, v) => s + (v - m) ** 2, 0) / n);
    upper.push(m + k * sd);
    lower.push(m - k * sd);
  });
  return { mid, upper, lower };
}

export interface Candle {
  start: string; // first day of the week
  open: number;
  high: number;
  low: number;
  close: number;
}

/** Weekly candles of daily spend: first, highest, lowest and last day of each 7-day block. */
export function weeklyCandles(points: DayPoint[]): Candle[] {
  const out: Candle[] = [];
  for (let i = 0; i < points.length; i += 7) {
    const week = points.slice(i, i + 7);
    const s = week.map((p) => p.spend);
    out.push({ start: week[0].date, open: s[0], high: Math.max(...s), low: Math.min(...s), close: s[s.length - 1] });
  }
  return out;
}

/** Days whose spend closes above the upper band ("breakouts"). */
export function breakouts(values: number[], upper: (number | null)[]): number[] {
  return values.flatMap((v, i) => (upper[i] !== null && v > (upper[i] as number) ? [i] : []));
}

/**
 * Bands on log values, mapped back: multiplicative bands, the usual choice
 * for prices and spend, which move in percentages. They stay positive, so
 * they work on a log axis, and one huge rent day widens them less.
 */
export function logBollinger(values: number[], n = 20, k = 2) {
  const b = bollinger(values.map((v) => Math.log(Math.max(v, 1))), n, k);
  const back = (xs: (number | null)[]) => xs.map((x) => (x === null ? null : Math.exp(x)));
  return { mid: back(b.mid), upper: back(b.upper), lower: back(b.lower) };
}

/** Indices of the days in the top ``share`` of a series (ties included). */
export function topDays(values: number[], share = 0.1): number[] {
  if (values.length === 0) return [];
  const sorted = [...values].sort((a, b) => b - a);
  const cut = sorted[Math.max(0, Math.ceil(values.length * share) - 1)];
  return values.flatMap((v, i) => (v >= cut && v > 0 ? [i] : []));
}
