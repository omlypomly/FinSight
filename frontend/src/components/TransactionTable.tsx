import type { Transaction } from "../lib/api";
import type { SortField, SortOrder } from "../lib/filters";
import { formatMoney, splitTimestamp, titleCase } from "../lib/format";

interface Props {
  rows: Transaction[];
  sort: SortField;
  order: SortOrder;
  loading: boolean;
  selectedId: string | null;
  onSort: (field: SortField) => void;
  onSelect: (row: Transaction) => void;
}

interface Column {
  label: string;
  sort?: SortField;
  className?: string;
}

const COLUMNS: Column[] = [
  { label: "Date", sort: "timestamp", className: "col-date" },
  { label: "Merchant", sort: "merchant_name" },
  { label: "Category", sort: "category" },
  { label: "Account", sort: "customer_id" },
  { label: "Channel" },
  { label: "Location" },
  { label: "Amount", sort: "amount", className: "col-amount" },
];

export function TransactionTable({ rows, sort, order, loading, selectedId, onSort, onSelect }: Props) {
  return (
    <div className={loading ? "table-wrap table-wrap--loading" : "table-wrap"} aria-busy={loading}>
      <table className="txn-table">
        <thead>
          <tr>
            {COLUMNS.map((col) => {
              const active = col.sort === sort;
              return (
                <th
                  key={col.label}
                  className={col.className}
                  scope="col"
                  aria-sort={active ? (order === "asc" ? "ascending" : "descending") : undefined}
                >
                  {col.sort ? (
                    <button
                      type="button"
                      className={active ? "sort sort--active" : "sort"}
                      onClick={() => onSort(col.sort!)}
                    >
                      {col.label}
                      <span className="sort-arrow" aria-hidden>
                        {active ? (order === "asc" ? "↑" : "↓") : "↕"}
                      </span>
                    </button>
                  ) : (
                    col.label
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const { date, time } = splitTimestamp(r.timestamp);
            const credit = r.direction === "credit";
            return (
              <tr
                key={r.transaction_id}
                tabIndex={0}
                className={r.transaction_id === selectedId ? "row row--selected" : "row"}
                onClick={() => onSelect(r)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onSelect(r);
                  }
                }}
                aria-label={`${r.merchant_name}, ${formatMoney(r.amount)}, ${date}`}
              >
                <td className="col-date">
                  <span>{date}</span>
                  <span className="cell-sub">{time}</span>
                </td>
                <td className="col-merchant">{r.merchant_name}</td>
                <td>
                  <span className="cat">{titleCase(r.category)}</span>
                </td>
                <td className="mono">{r.customer_id}</td>
                <td className="muted">{titleCase(r.channel)}</td>
                <td>
                  {r.city}
                  {r.country !== "CA" && <span className="country">{r.country}</span>}
                </td>
                <td className={credit ? "col-amount amount--credit" : "col-amount"}>
                  {credit ? "+" : ""}
                  {formatMoney(r.amount)}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
