// Explorer filter state, and how it maps to the page URL and the API.
//
// The filters live in the URL hash (e.g. #/transactions?category=dining&page=2)
// so a filtered view can be bookmarked or shared, and the browser's back
// button undoes a filter change. Everything here is pure, so it is unit tested.

export type SortField = "timestamp" | "amount" | "merchant_name" | "category" | "customer_id" | "anomaly_score";
export type SortOrder = "asc" | "desc";

export const SORT_FIELDS: SortField[] = [
  "timestamp",
  "amount",
  "merchant_name",
  "category",
  "customer_id",
  "anomaly_score",
];
export const PAGE_SIZES = [25, 50, 100, 200] as const;

export interface ExplorerFilters {
  q: string;
  categories: string[];
  customerId: string;
  merchantId: string;
  merchantName: string; // display label for the merchant chip; not sent to the API
  direction: "" | "debit" | "credit";
  channel: string;
  country: string;
  from: string; // YYYY-MM-DD, inclusive
  to: string; // YYYY-MM-DD, inclusive
  minAmount: string;
  maxAmount: string;
  flaggedOnly: boolean; // only transactions the anomaly model flagged
  sort: SortField;
  order: SortOrder;
  page: number; // 1-based
  size: number;
}

export const DEFAULT_FILTERS: ExplorerFilters = {
  q: "",
  categories: [],
  customerId: "",
  merchantId: "",
  merchantName: "",
  direction: "",
  channel: "",
  country: "",
  from: "",
  to: "",
  minAmount: "",
  maxAmount: "",
  flaggedOnly: false,
  sort: "timestamp",
  order: "desc",
  page: 1,
  size: 50,
};

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const AMOUNT_RE = /^\d+(\.\d{0,2})?$/;

function isValidDate(s: string): boolean {
  return DATE_RE.test(s) && !Number.isNaN(Date.parse(`${s}T00:00:00Z`));
}

/** The day after an ISO date, e.g. 2026-01-31 -> 2026-02-01. */
export function nextDay(isoDate: string): string {
  const d = new Date(`${isoDate}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}

/** Read filters from URL query parameters, dropping anything malformed. */
export function parseFilters(params: URLSearchParams): ExplorerFilters {
  const f: ExplorerFilters = { ...DEFAULT_FILTERS, categories: [] };
  const str = (key: string, max = 64) => (params.get(key) ?? "").slice(0, max);

  f.q = str("q");
  f.categories = [...new Set(params.getAll("category").filter((c) => /^[a-z_]{1,32}$/.test(c)))];
  f.customerId = str("customer_id", 12);
  f.merchantId = str("merchant_id", 12);
  f.merchantName = str("merchant_name", 128);
  const direction = params.get("direction");
  if (direction === "debit" || direction === "credit") f.direction = direction;
  f.channel = str("channel", 16);
  f.country = str("country", 2).toUpperCase();
  for (const key of ["from", "to"] as const) {
    const v = params.get(key) ?? "";
    if (isValidDate(v)) f[key] = v;
  }
  for (const [key, param] of [
    ["minAmount", "min"],
    ["maxAmount", "max"],
  ] as const) {
    // Keep anything number-like so validateFilters can explain a typo such
    // as "12.5.0" instead of the filter silently disappearing.
    const v = params.get(param) ?? "";
    if (/^[0-9.]{1,12}$/.test(v)) f[key] = v;
  }
  f.flaggedOnly = params.get("flagged") === "1";
  const sort = params.get("sort") as SortField | null;
  if (sort && SORT_FIELDS.includes(sort)) f.sort = sort;
  const order = params.get("order");
  if (order === "asc" || order === "desc") f.order = order;
  const page = Number(params.get("page"));
  if (Number.isInteger(page) && page >= 1) f.page = page;
  const size = Number(params.get("size"));
  if ((PAGE_SIZES as readonly number[]).includes(size)) f.size = size;
  return f;
}

/** Write filters to URL query parameters, leaving out defaults to keep URLs short. */
export function serializeFilters(f: ExplorerFilters): URLSearchParams {
  const p = new URLSearchParams();
  if (f.q.trim()) p.set("q", f.q.trim());
  for (const c of f.categories) p.append("category", c);
  if (f.customerId) p.set("customer_id", f.customerId);
  if (f.merchantId) p.set("merchant_id", f.merchantId);
  if (f.merchantId && f.merchantName) p.set("merchant_name", f.merchantName);
  if (f.direction) p.set("direction", f.direction);
  if (f.channel) p.set("channel", f.channel);
  if (f.country) p.set("country", f.country);
  if (f.from) p.set("from", f.from);
  if (f.to) p.set("to", f.to);
  if (f.minAmount) p.set("min", f.minAmount);
  if (f.maxAmount) p.set("max", f.maxAmount);
  if (f.flaggedOnly) p.set("flagged", "1");
  if (f.sort !== DEFAULT_FILTERS.sort) p.set("sort", f.sort);
  if (f.order !== DEFAULT_FILTERS.order) p.set("order", f.order);
  if (f.page !== 1) p.set("page", String(f.page));
  if (f.size !== DEFAULT_FILTERS.size) p.set("size", String(f.size));
  return p;
}

/** A message describing why the filters can't be sent, or null if they are fine.
 * Checked in the browser so the user gets instant feedback instead of a 422. */
export function validateFilters(f: ExplorerFilters): string | null {
  if (f.from && f.to && f.to < f.from) return "The end date is before the start date.";
  if (f.minAmount && !AMOUNT_RE.test(f.minAmount)) return "Minimum amount must be a positive number.";
  if (f.maxAmount && !AMOUNT_RE.test(f.maxAmount)) return "Maximum amount must be a positive number.";
  if (f.minAmount && f.maxAmount && Number(f.maxAmount) < Number(f.minAmount))
    return "The maximum amount is below the minimum.";
  return null;
}

/** Filters without sorting or paging: shared by the list and the CSV export. */
export function toApiFilterParams(f: ExplorerFilters): URLSearchParams {
  const p = new URLSearchParams();
  if (f.q.trim()) p.set("q", f.q.trim());
  for (const c of f.categories) p.append("category", c);
  if (f.customerId) p.set("customer_id", f.customerId);
  if (f.merchantId) p.set("merchant_id", f.merchantId);
  if (f.direction) p.set("direction", f.direction);
  if (f.channel) p.set("channel", f.channel);
  if (f.country) p.set("country", f.country);
  // The UI's "to" date is inclusive; the API's `end` is exclusive.
  if (f.from) p.set("start", f.from);
  if (f.to) p.set("end", nextDay(f.to));
  if (f.minAmount) p.set("min_amount", f.minAmount);
  if (f.maxAmount) p.set("max_amount", f.maxAmount);
  if (f.flaggedOnly) p.set("flagged", "true");
  p.set("sort", f.sort);
  p.set("order", f.order);
  return p;
}

/** Full API query for one page of results. */
export function toApiParams(f: ExplorerFilters): URLSearchParams {
  const p = toApiFilterParams(f);
  p.set("limit", String(f.size));
  p.set("offset", String((f.page - 1) * f.size));
  return p;
}

/** Number of filters (not sort/paging) that narrow the results. */
export function activeFilterCount(f: ExplorerFilters): number {
  return (
    (f.q.trim() ? 1 : 0) +
    (f.flaggedOnly ? 1 : 0) +
    f.categories.length +
    [f.customerId, f.merchantId, f.direction, f.channel, f.country, f.from, f.to, f.minAmount, f.maxAmount].filter(
      Boolean,
    ).length
  );
}

/** Pages needed for `total` rows, at least 1 so "page 1 of 1" shows for no results. */
export function pageCount(total: number, size: number): number {
  return Math.max(1, Math.ceil(total / size));
}
