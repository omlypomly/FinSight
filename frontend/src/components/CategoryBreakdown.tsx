import { useState } from "react";
import type { CategoryTotal } from "../lib/api";
import { formatCount, formatCurrency, titleCase } from "../lib/format";
import { DEFAULT_FILTERS, serializeFilters } from "../lib/filters";
import { buildHash } from "../lib/router";

const TOP = 6;

const categoryLink = (category: string) =>
  buildHash("/transactions", serializeFilters({ ...DEFAULT_FILTERS, categories: [category], direction: "debit" }));

/** Debit totals per category, largest first; the long tail is one click away. */
export function CategoryBreakdown({ rows }: { rows: CategoryTotal[] }) {
  const [all, setAll] = useState(false);
  const max = Math.max(...rows.map((r) => Number(r.total)), 1);
  const shown = all ? rows : rows.slice(0, TOP);
  return (
    <section className="section-flat">
      <div className="card-head">
        <h2>Spending by category</h2>
        {rows.length > TOP && (
          <button type="button" className="link-btn" onClick={() => setAll((a) => !a)} aria-expanded={all}>
            {all ? "Show top 6" : `Show all ${rows.length}`}
          </button>
        )}
      </div>
      <ul className="bars">
        {shown.map((r) => (
          <li key={r.category}>
            <a className="bar-row" href={categoryLink(r.category)} title={`See ${titleCase(r.category)} transactions`}>
              <span className="bar-label">{titleCase(r.category)}</span>
              <span className="bar-track">
                <span className="bar-fill" style={{ width: `${(Number(r.total) / max) * 100}%` }} />
              </span>
              <span className="bar-value">{formatCurrency(r.total, true)}</span>
              <span className="bar-count muted">{formatCount(r.count)} txns</span>
            </a>
          </li>
        ))}
      </ul>
    </section>
  );
}
