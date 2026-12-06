import { useCountUp } from "../lib/motion";

interface Props {
  label: string;
  value: string;
  hint?: string;
  /** When given, the value rolls up to this number like a ticker, formatted by ``format``. */
  numeric?: number;
  format?: (n: number) => string;
  tone?: "blue" | "red";
}

export function StatCard({ label, value, hint, numeric, format, tone = "blue" }: Props) {
  const rolled = useCountUp(numeric ?? 0);
  const shown = numeric !== undefined && format ? format(rolled) : value;
  return (
    <div className={`card stat stat--${tone}`}>
      <div className="stat-label">{label}</div>
      <div className="stat-value">{shown}</div>
      {hint && <div className="stat-hint">{hint}</div>}
    </div>
  );
}
