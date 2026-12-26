import { ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight } from "lucide-react";
import { PAGE_SIZES, pageCount } from "../lib/filters";
import { formatCount } from "../lib/format";

interface Props {
  page: number;
  size: number;
  total: number;
  onPage: (page: number) => void;
  onSize: (size: number) => void;
}

export function Pagination({ page, size, total, onPage, onSize }: Props) {
  const pages = pageCount(total, size);
  const first = total === 0 ? 0 : (page - 1) * size + 1;
  const last = Math.min(page * size, total);

  return (
    <nav className="pager" aria-label="Pagination">
      <span className="muted">
        {formatCount(first)}–{formatCount(last)} of {formatCount(total)}
      </span>
      <label className="pager-size">
        <span className="muted">Rows</span>
        <select value={size} onChange={(e) => onSize(Number(e.target.value))}>
          {PAGE_SIZES.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </label>
      <div className="pager-buttons">
        <button type="button" onClick={() => onPage(1)} disabled={page <= 1} aria-label="First page">
          <ChevronsLeft className="icon" aria-hidden />
        </button>
        <button type="button" onClick={() => onPage(page - 1)} disabled={page <= 1} aria-label="Previous page">
          <ChevronLeft className="icon" aria-hidden />
        </button>
        <span className="pager-page">
          Page {formatCount(Math.min(page, pages))} of {formatCount(pages)}
        </span>
        <button type="button" onClick={() => onPage(page + 1)} disabled={page >= pages} aria-label="Next page">
          <ChevronRight className="icon" aria-hidden />
        </button>
        <button type="button" onClick={() => onPage(pages)} disabled={page >= pages} aria-label="Last page">
          <ChevronsRight className="icon" aria-hidden />
        </button>
      </div>
    </nav>
  );
}
