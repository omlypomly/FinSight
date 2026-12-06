import type { CategoryTotal } from "../lib/api";
import { formatCount, formatCurrency, titleCase } from "../lib/format";

// Plain CSS bars for now; interactive Plotly charts arrive with the analytics milestone.
export function CategoryBreakdown({ rows }: { rows: CategoryTotal[] }) {
  const max = Math.max(...rows.map((r) => Number(r.total)), 1);
  return (
    <div className="card">
      <div className="card-head">
        <h2>Spending by category</h2>
        <span className="muted">Debits only</span>
      </div>
      <ul className="bars">
        {rows.map((r) => (
          <li key={r.category} className="bar-row">
            <span className="bar-label">{titleCase(r.category)}</span>
            <span className="bar-track">
              <span className="bar-fill" style={{ width: `${(Number(r.total) / max) * 100}%` }} />
            </span>
            <span className="bar-value">{formatCurrency(r.total, true)}</span>
            <span className="bar-count muted">{formatCount(r.count)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
