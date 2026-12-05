const cad = new Intl.NumberFormat("en-CA", { style: "currency", currency: "CAD", maximumFractionDigits: 0 });
const compactCad = new Intl.NumberFormat("en-CA", {
  style: "currency",
  currency: "CAD",
  notation: "compact",
  maximumFractionDigits: 1,
});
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
