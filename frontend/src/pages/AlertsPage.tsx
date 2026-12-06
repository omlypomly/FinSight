import { useCallback, useEffect, useState } from "react";
import { TransactionDrawer } from "../components/TransactionDrawer";
import { reasonText, signed } from "../lib/anomaly";
import { api, type Alert, type AlertPage, type Transaction } from "../lib/api";
import { DEFAULT_FILTERS, serializeFilters } from "../lib/filters";
import { formatCount, formatMoney, splitTimestamp, titleCase } from "../lib/format";

const PAGE_SIZE = 25;

type Load =
  | { kind: "loading"; previous: AlertPage | null }
  | { kind: "ready"; page: AlertPage }
  | { kind: "error"; message: string };

interface Props {
  params: URLSearchParams;
  onParamsChange: (params: URLSearchParams, replace?: boolean) => void;
  onOpenExplorer: (params: URLSearchParams) => void;
}

/** The alert queue: every flagged purchase, most suspicious first, with its top reasons. */
export function AlertsPage({ params, onParamsChange, onOpenExplorer }: Props) {
  const page = Math.max(1, Number(params.get("page")) || 1);
  const [load, setLoad] = useState<Load>({ kind: "loading", previous: null });
  const [selected, setSelected] = useState<Transaction | null>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    setLoad((prev) => ({ kind: "loading", previous: prev.kind === "ready" ? prev.page : null }));
    const q = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String((page - 1) * PAGE_SIZE) });
    api.alerts(q, ctrl.signal).then(
      (p) => setLoad({ kind: "ready", page: p }),
      (err: Error) => !ctrl.signal.aborted && setLoad({ kind: "error", message: err.message }),
    );
    return () => ctrl.abort();
  }, [page]);

  const data = load.kind === "ready" ? load.page : load.kind === "loading" ? load.previous : null;
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;
  const goto = (p: number) => onParamsChange(new URLSearchParams({ page: String(p) }));
  const close = useCallback(() => setSelected(null), []);

  return (
    <>
      <header className="page-head">
        <div>
          <p className="eyebrow">Alerts</p>
          <h1>Alert queue</h1>
        </div>
        {data && (
          <span className="status status--alert">
            <span className="pulse" aria-hidden /> {formatCount(data.total)} open alerts
          </span>
        )}
      </header>
      <p className="muted range">
        Every purchase the model flagged, highest score first. The tags are the model's three strongest reasons, sized
        by how much each pushed the score up.
      </p>

      {load.kind === "error" && (
        <div className="card error" role="alert">
          <strong>Could not load alerts.</strong> {load.message}
        </div>
      )}
      {load.kind === "loading" && !data && <div className="card muted">Loading alerts…</div>}
      {data && data.total === 0 && (
        <div className="card muted">
          No alerts. Train a model with <code>python -m app.ml.cli</code> in <code>backend/</code>.
        </div>
      )}

      {data && data.items.length > 0 && (
        <section className="card results">
          <div className="results-head">
            <p className="results-summary">
              <span className="term-label">Queue</span> sorted by score
              {data.baseline_score !== null && (
                <>
                  <span className="sep" aria-hidden>
                    ·
                  </span>
                  <span className="muted">typical purchase scores</span> {data.baseline_score.toFixed(3)}
                </>
              )}
            </p>
            {load.kind === "loading" && <span className="spinner" aria-label="Updating" />}
          </div>
          <div className={load.kind === "loading" ? "table-wrap table-wrap--loading" : "table-wrap"}>
            <table className="txn-table alerts-table">
              <thead>
                <tr>
                  <th>Score</th>
                  <th>Time</th>
                  <th>Merchant</th>
                  <th className="col-amount">Amount</th>
                  <th>Top reasons</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((a) => (
                  <AlertRow
                    key={a.transaction_id}
                    alert={a}
                    selected={selected?.transaction_id === a.transaction_id}
                    onSelect={setSelected}
                  />
                ))}
              </tbody>
            </table>
          </div>
          <nav className="pager" aria-label="Pagination">
            <span className="muted">
              {formatCount((page - 1) * PAGE_SIZE + 1)}–{formatCount(Math.min(page * PAGE_SIZE, data.total))} of{" "}
              {formatCount(data.total)}
            </span>
            <div className="pager-buttons">
              <button type="button" onClick={() => goto(page - 1)} disabled={page <= 1} aria-label="Previous page">
                ‹
              </button>
              <span className="pager-page">
                Page {formatCount(page)} of {formatCount(pages)}
              </span>
              <button type="button" onClick={() => goto(page + 1)} disabled={page >= pages} aria-label="Next page">
                ›
              </button>
            </div>
          </nav>
        </section>
      )}

      {selected && (
        <TransactionDrawer
          txn={selected}
          onClose={close}
          onShowAccount={(customerId) => onOpenExplorer(serializeFilters({ ...DEFAULT_FILTERS, customerId }))}
          onShowMerchant={(merchantId, merchantName) =>
            onOpenExplorer(serializeFilters({ ...DEFAULT_FILTERS, merchantId, merchantName }))
          }
        />
      )}
    </>
  );
}

function AlertRow({ alert, selected, onSelect }: { alert: Alert; selected: boolean; onSelect: (a: Alert) => void }) {
  const { date, time } = splitTimestamp(alert.timestamp);
  const top = alert.reasons[0]?.contribution ?? 1;
  return (
    <tr
      className={selected ? "row row--flagged row--selected" : "row row--flagged"}
      tabIndex={0}
      onClick={() => onSelect(alert)}
      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onSelect(alert))}
    >
      <td className="col-score">
        <span className="score-pill">{alert.anomaly_score?.toFixed(3)}</span>
      </td>
      <td className="col-date">
        <span>{date}</span>
        <span className="cell-sub">{time}</span>
      </td>
      <td>
        <span className="col-merchant">{alert.merchant_name}</span>
        <span className="cell-sub">
          {titleCase(alert.category)} · <span className="mono">{alert.customer_id}</span>
        </span>
      </td>
      <td className="col-amount">{formatMoney(alert.amount)}</td>
      <td>
        <span className="reasons">
          {alert.reasons.length === 0 && <span className="muted small">No explanation stored</span>}
          {alert.reasons.map((r) => {
            const t = reasonText(r.name, r.value);
            return (
              <span
                key={r.name}
                className="reason"
                title={`${r.description}. Pushed the score up by ${signed(r.contribution)}.`}
                style={{ ["--w" as string]: `${Math.max(18, (r.contribution / top) * 100)}%` }}
              >
                <span className="reason-label">{t.label}</span>
                <span className="reason-value">{t.value}</span>
              </span>
            );
          })}
        </span>
      </td>
    </tr>
  );
}
