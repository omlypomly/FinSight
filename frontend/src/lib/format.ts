const cad = new Intl.NumberFormat("en-CA", { style: "currency", currency: "CAD", maximumFractionDigits: 0 });
const compactCad = new Intl.NumberFormat("en-CA", {
  style: "currency",
  currency: "CAD",
  notation: "compact",
  maximumFractionDigits: 1,
});
const cadCents = new Intl.NumberFormat("en-CA", { style: "currency", currency: "CAD" });
const int = new Intl.NumberFormat("en-CA");

export function formatCurrency(value: string | number, compact = false): string {
  const n = typeof value === "string" ? Number(value) : value;
  if (!Number.isFinite(n)) return "—";
  return (compact ? compactCad : cad).format(n);
}

export function formatCount(value: number): string {
  return int.format(value);
}

export function formatDateRange(start: string | null, end: string | null): string {
  if (!start || !end) return "No data loaded";
  const fmt = (s: string) =>
    new Date(s).toLocaleDateString("en-CA", { year: "numeric", month: "short", day: "numeric" });
  return `${fmt(start)} – ${fmt(end)}`;
}

export function titleCase(slug: string): string {
  return slug
    .split("_")
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

/** Exact amount with cents, for tables where every dollar matters. */
export function formatMoney(value: string | number): string {
  const n = typeof value === "string" ? Number(value) : value;
  if (!Number.isFinite(n)) return "—";
  return cadCents.format(n);
}

/** Split a naive ISO timestamp into display date and 24h time.
 * The backend stores local wall-clock times without a zone, so the string is
 * read directly instead of through Date, which would apply a time zone. */
export function splitTimestamp(iso: string): { date: string; time: string } {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso);
  if (!m) return { date: iso, time: "" };
  const [, y, mo, d, h, mi] = m;
  const month = MONTHS[Number(mo) - 1] ?? mo;
  return { date: `${month} ${Number(d)}, ${y}`, time: `${h}:${mi}` };
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
