import { useCallback, useEffect, useMemo, useState } from "react";
import { FilterBar } from "../components/FilterBar";
import { Pagination } from "../components/Pagination";
import { TransactionDrawer } from "../components/TransactionDrawer";
import { TransactionTable } from "../components/TransactionTable";
import { api, type Transaction, type TransactionFacets, type TransactionPage } from "../lib/api";
import {
  DEFAULT_FILTERS,
  activeFilterCount,
  pageCount,
  parseFilters,
  serializeFilters,
  toApiFilterParams,
  toApiParams,
  validateFilters,
  type ExplorerFilters,
  type SortField,
} from "../lib/filters";
import { formatCount, formatMoney, titleCase } from "../lib/format";

interface Props {
  params: URLSearchParams;
  onParamsChange: (params: URLSearchParams, replace?: boolean) => void;
}

type Load =
  | { kind: "loading"; previous: TransactionPage | null }
  | { kind: "ready"; page: TransactionPage; query: string }
  | { kind: "error"; message: string; previous: TransactionPage | null };

// Typing-driven filters (search, amounts, account) replace the history entry
// so the back button isn't filled with one entry per keystroke.
const TYPED_KEYS: (keyof ExplorerFilters)[] = ["q", "minAmount", "maxAmount", "customerId"];

export function TransactionsPage({ params, onParamsChange }: Props) {
  const query = params.toString();
  const filters = useMemo(() => parseFilters(new URLSearchParams(query)), [query]);
  const invalid = validateFilters(filters);
  const apiQuery = invalid ? null : toApiParams(filters).toString();

  const [facets, setFacets] = useState<TransactionFacets | null>(null);
  const [load, setLoad] = useState<Load>({ kind: "loading", previous: null });
  const [selected, setSelected] = useState<Transaction | null>(null);

  useEffect(() => {
    api.facets().then(setFacets, () => setFacets(null)); // filters still work without facet lists
  }, []);

  useEffect(() => {
    if (apiQuery === null) return;
    // Abort the previous request when filters change, so a slow, stale
    // response can never overwrite a newer one.
    const ctrl = new AbortController();
    setLoad((prev) => ({ kind: "loading", previous: prev.kind === "ready" ? prev.page : prev.previous }));
    api.transactions(new URLSearchParams(apiQuery), ctrl.signal).then(
      (page) => setLoad({ kind: "ready", page, query: apiQuery }),
      (err: Error) => {
        if (ctrl.signal.aborted) return;
        setLoad((prev) => ({
          kind: "error",
          message: err.message,
          previous: prev.kind === "ready" ? prev.page : prev.previous,
        }));
      },
    );
    return () => ctrl.abort();
  }, [apiQuery]);

  const update = useCallback(
    (patch: Partial<ExplorerFilters>) => {
      const keys = Object.keys(patch) as (keyof ExplorerFilters)[];
      const paging = keys.every((k) => k === "page" || k === "size" || k === "sort" || k === "order");
      const next: ExplorerFilters = { ...filters, ...patch };
      if (!keys.includes("page")) next.page = 1; // any other change starts from the first page
      if (patch.merchantId === "") next.merchantName = "";
      const replace = !paging && keys.every((k) => TYPED_KEYS.includes(k));
      onParamsChange(serializeFilters(next), replace);
    },
    [filters, onParamsChange],
  );

  const page = load.kind === "ready" ? load.page : load.previous;
  const total = page?.total ?? 0;

  // If the URL asks for a page past the end (e.g. after a filter narrowed the
  // results), jump to the last real page.
  // Only trust a response that belongs to the current filters.
  const current = load.kind === "ready" && load.query === apiQuery;
  useEffect(() => {
    if (current && filters.page > pageCount(total, filters.size)) {
      update({ page: pageCount(total, filters.size) });
    }
  }, [current, total, filters.page, filters.size, update]);

  const onSort = (field: SortField) =>
    update(
      field === filters.sort
        ? { order: filters.order === "asc" ? "desc" : "asc" }
        : { sort: field, order: ["timestamp", "amount", "anomaly_score"].includes(field) ? "desc" : "asc" },
    );

  const closeDrawer = useCallback(() => setSelected(null), []);
  const chips = activeChips(filters);
  const filterCount = activeFilterCount(filters);

  return (
    <>
      <header className="page-head">
        <div>
          <p className="eyebrow">Transactions</p>
          <h1>Transaction explorer</h1>
        </div>
        <a
          className={apiQuery && total > 0 ? "btn btn--ghost" : "btn btn--ghost btn--disabled"}
          href={apiQuery && total > 0 ? api.exportUrl(toApiFilterParams(filters)) : undefined}
          aria-disabled={!apiQuery || total === 0}
          download
        >
          Export CSV
        </a>
      </header>
      <p className="muted range">
        Search, filter and sort every synthetic transaction. Risk is the anomaly model's score; click a row for details.
      </p>

      <FilterBar filters={filters} facets={facets} onChange={update} />

      {chips.length > 0 && (
        <div className="active-filters" aria-label="Active filters">
          {chips.map((c) => (
            <button key={c.label} type="button" className="active-chip" onClick={() => update(c.clear)}>
              {c.label}
              <span aria-hidden>×</span>
              <span className="sr-only">Remove filter</span>
            </button>
          ))}
          {filterCount > 1 && (
            <button
              type="button"
              className="link-btn"
              onClick={() => onParamsChange(serializeFilters({ ...DEFAULT_FILTERS, size: filters.size }))}
            >
              Clear all
            </button>
          )}
        </div>
      )}

      {invalid && (
        <div className="card notice" role="alert">
          {invalid}
        </div>
      )}
      {load.kind === "error" && !invalid && (
        <div className="card error" role="alert">
          <strong>Could not load transactions.</strong> {load.message}
        </div>
      )}

      <section className="card results">
        <div className="results-head">
          <p className="results-summary" aria-live="polite">
            {page ? (
              <>
                <strong>{formatCount(total)}</strong> {total === 1 ? "transaction" : "transactions"}
                <span className="sep" aria-hidden>
                  ·
                </span>
                <span className="muted">Spent</span> {formatMoney(page.debit_total)}
                <span className="sep" aria-hidden>
                  ·
                </span>
                <span className="muted">Received</span>{" "}
                <span className="amount--credit">{formatMoney(page.credit_total)}</span>
              </>
            ) : (
              <span className="muted">Loading transactions…</span>
            )}
          </p>
          {load.kind === "loading" && page && <span className="spinner" aria-label="Updating" />}
        </div>

        {page && page.items.length > 0 && (
          <TransactionTable
            rows={page.items}
            sort={filters.sort}
            order={filters.order}
            loading={load.kind === "loading"}
            selectedId={selected?.transaction_id ?? null}
            onSort={onSort}
            onSelect={setSelected}
          />
        )}

        {page && page.items.length === 0 && load.kind !== "loading" && (
          <div className="empty">
            <p>No transactions match these filters.</p>
            {filterCount > 0 && (
              <button
                type="button"
                className="btn"
                onClick={() => onParamsChange(serializeFilters({ ...DEFAULT_FILTERS, size: filters.size }))}
              >
                Clear filters
              </button>
            )}
          </div>
        )}

        {page && total > 0 && (
          <Pagination
            page={filters.page}
            size={filters.size}
            total={total}
            onPage={(p) => update({ page: p })}
            onSize={(size) => update({ size })}
          />
        )}
      </section>

      {selected && (
        <TransactionDrawer
          txn={selected}
          onClose={closeDrawer}
          onShowAccount={(customerId) => {
            setSelected(null);
            onParamsChange(serializeFilters({ ...DEFAULT_FILTERS, size: filters.size, customerId }));
          }}
          onShowMerchant={(merchantId, merchantName) => {
            setSelected(null);
            onParamsChange(serializeFilters({ ...DEFAULT_FILTERS, size: filters.size, merchantId, merchantName }));
          }}
        />
      )}
    </>
  );
}

interface Chip {
  label: string;
  clear: Partial<ExplorerFilters>;
}

/** Removable pills summarising the active filters. */
function activeChips(f: ExplorerFilters): Chip[] {
  const chips: Chip[] = [];
  if (f.q.trim()) chips.push({ label: `“${f.q.trim()}”`, clear: { q: "" } });
  if (f.flaggedOnly) chips.push({ label: "Flagged by model", clear: { flaggedOnly: false } });
  for (const c of f.categories)
    chips.push({ label: titleCase(c), clear: { categories: f.categories.filter((x) => x !== c) } });
  if (f.customerId) chips.push({ label: `Account ${f.customerId}`, clear: { customerId: "" } });
  if (f.merchantId)
    chips.push({ label: `Merchant: ${f.merchantName || f.merchantId}`, clear: { merchantId: "", merchantName: "" } });
  if (f.direction) chips.push({ label: f.direction === "debit" ? "Debits" : "Credits", clear: { direction: "" } });
  if (f.channel) chips.push({ label: titleCase(f.channel), clear: { channel: "" } });
  if (f.country) chips.push({ label: `Country ${f.country}`, clear: { country: "" } });
  if (f.from) chips.push({ label: `From ${f.from}`, clear: { from: "" } });
  if (f.to) chips.push({ label: `To ${f.to}`, clear: { to: "" } });
  if (f.minAmount) chips.push({ label: `≥ $${f.minAmount}`, clear: { minAmount: "" } });
  if (f.maxAmount) chips.push({ label: `≤ $${f.maxAmount}`, clear: { maxAmount: "" } });
  return chips;
}
