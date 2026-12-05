interface Props {
  label: string;
  value: string;
  hint?: string;
}

export function StatCard({ label, value, hint }: Props) {
  return (
    <div className="card stat">
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      {hint && <div className="stat-hint">{hint}</div>}
    </div>
  );
}
