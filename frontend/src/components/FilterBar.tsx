import { useEffect, useRef, useState } from "react";
import type { TransactionFacets } from "../lib/api";
import type { ExplorerFilters } from "../lib/filters";
import { titleCase } from "../lib/format";
import { DebouncedInput } from "./DebouncedInput";

interface Props {
  filters: ExplorerFilters;
  facets: TransactionFacets | null;
  onChange: (patch: Partial<ExplorerFilters>) => void;
}

const DIRECTIONS: { value: ExplorerFilters["direction"]; label: string }[] = [
  { value: "", label: "All" },
  { value: "debit", label: "Debits" },
  { value: "credit", label: "Credits" },
];

const amountOnly = (v: string) => v.replace(/[^0-9.]/g, "");

/** How many of the filters behind "More filters" are set. */
export function advancedCount(f: ExplorerFilters): number {
  return (
    f.categories.length +
    [f.direction, f.channel, f.country, f.minAmount, f.maxAmount, f.customerId].filter(Boolean).length
  );
}

export function FilterBar({ filters, facets, onChange }: Props) {
  const searchRef = useRef<HTMLInputElement>(null);
  const advanced = advancedCount(filters);
  const [open, setOpen] = useState(advanced > 0);
  const minDate = facets?.timestamp.first?.slice(0, 10);
  const maxDate = facets?.timestamp.last?.slice(0, 10);

  // "/" jumps to search, as in many data tools.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (e.key === "/" && !["INPUT", "SELECT", "TEXTAREA"].includes(target.tagName)) {
        e.preventDefault();
        searchRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const toggleCategory = (c: string) =>
    onChange({
      categories: filters.categories.includes(c)
        ? filters.categories.filter((x) => x !== c)
        : [...filters.categories, c],
    });

  return (
    <section className="card filters" aria-label="Filters">
      <div className="filters-row">
        <label className="field field--search">
          <span className="sr-only">Search</span>
          <svg className="field-icon" viewBox="0 0 20 20" aria-hidden>
            <circle cx="8.5" cy="8.5" r="5.5" fill="none" stroke="currentColor" strokeWidth="1.6" />
            <path d="M13 13l4 4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
          </svg>
          <DebouncedInput
            inputRef={searchRef}
            type="search"
            placeholder="Search merchant, city, account or ID"
            value={filters.q}
            maxLength={64}
            onCommit={(q) => onChange({ q })}
          />
          <kbd aria-hidden>/</kbd>
        </label>

        <div className="field-group" role="group" aria-label="Date range">
          <label className="field">
            <span className="sr-only">From</span>
            <input
              type="date"
              aria-label="From date"
              value={filters.from}
              min={minDate}
              max={filters.to || maxDate}
              onChange={(e) => onChange({ from: e.target.value })}
            />
          </label>
          <span className="field-to muted" aria-hidden>
            to
          </span>
          <label className="field">
            <span className="sr-only">To</span>
            <input
              type="date"
              aria-label="To date"
              value={filters.to}
              min={filters.from || minDate}
              max={maxDate}
              onChange={(e) => onChange({ to: e.target.value })}
            />
          </label>
        </div>

        <div className="segmented" role="group" aria-label="Anomaly model">
          {[false, true].map((on) => (
            <button
              key={String(on)}
              type="button"
              aria-pressed={filters.flaggedOnly === on}
              className={filters.flaggedOnly === on ? "seg seg--on" : "seg"}
              onClick={() =>
                onChange(on ? { flaggedOnly: true, sort: "anomaly_score", order: "desc" } : { flaggedOnly: false })
              }
            >
              {on ? "Flagged" : "All"}
            </button>
          ))}
        </div>

        <button
          type="button"
          className={open ? "btn btn--toggle btn--on" : "btn btn--toggle"}
          aria-expanded={open}
          aria-controls="more-filters"
          onClick={() => setOpen((o) => !o)}
        >
          More filters{advanced > 0 && <span className="count">{advanced}</span>}
        </button>
      </div>

      {open && (
        <div className="filters-more" id="more-filters">
          <div className="chips" role="group" aria-label="Categories">
            {(facets?.categories ?? []).map((c) => {
              const on = filters.categories.includes(c);
              return (
                <button
                  key={c}
                  type="button"
                  className={on ? "chip chip--on" : "chip"}
                  aria-pressed={on}
                  onClick={() => toggleCategory(c)}
                >
                  {titleCase(c)}
                </button>
              );
            })}
          </div>

          <div className="filters-row filters-row--secondary">
            <div className="field">
              <span className="field-label" id="direction-label">
                Direction
              </span>
              <div className="segmented" role="group" aria-labelledby="direction-label">
                {DIRECTIONS.map((d) => (
                  <button
                    key={d.label}
                    type="button"
                    aria-pressed={filters.direction === d.value}
                    className={filters.direction === d.value ? "seg seg--on" : "seg"}
                    onClick={() => onChange({ direction: d.value })}
                  >
                    {d.label}
                  </button>
                ))}
              </div>
            </div>

            <label className="field">
              <span className="field-label">Channel</span>
              <select value={filters.channel} onChange={(e) => onChange({ channel: e.target.value })}>
                <option value="">Any</option>
                {(facets?.channels ?? []).map((c) => (
                  <option key={c} value={c}>
                    {titleCase(c)}
                  </option>
                ))}
              </select>
            </label>

            <label className="field">
              <span className="field-label">Country</span>
              <select value={filters.country} onChange={(e) => onChange({ country: e.target.value })}>
                <option value="">Any</option>
                {(facets?.countries ?? []).map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </label>

            <div className="field-group" role="group" aria-label="Amount range">
              <label className="field field--amount">
                <span className="field-label">Min $</span>
                <DebouncedInput
                  inputMode="decimal"
                  maxLength={12}
                  sanitize={amountOnly}
                  placeholder="0"
                  value={filters.minAmount}
                  onCommit={(minAmount) => onChange({ minAmount: minAmount.trim() })}
                />
              </label>
              <label className="field field--amount">
                <span className="field-label">Max $</span>
                <DebouncedInput
                  inputMode="decimal"
                  maxLength={12}
                  sanitize={amountOnly}
                  placeholder="No limit"
                  value={filters.maxAmount}
                  onCommit={(maxAmount) => onChange({ maxAmount: maxAmount.trim() })}
                />
              </label>
            </div>

            <label className="field field--account">
              <span className="field-label">Account</span>
              <DebouncedInput
                placeholder="e.g. C00042"
                maxLength={12}
                value={filters.customerId}
                onCommit={(customerId) => onChange({ customerId: customerId.trim().toUpperCase() })}
              />
            </label>
          </div>
        </div>
      )}
    </section>
  );
}
