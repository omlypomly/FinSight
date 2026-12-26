import { ChevronLeft, ChevronRight } from "lucide-react";
import { type MouseEvent, useCallback, useEffect, useState } from "react";
import { TransactionDrawer } from "../components/TransactionDrawer";
import { reasonText, signed } from "../lib/anomaly";
import { api, type Alert, type AlertPage, type AlertStatus, type Transaction, type Verdict } from "../lib/api";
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
  const status = (["open", "reviewed", "all"] as const).find((s) => s === params.get("status")) ?? "open";
  const [load, setLoad] = useState<Load>({ kind: "loading", previous: null });
  const [selected, setSelected] = useState<Transaction | null>(null);
  const [reload, setReload] = useState(0);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    setLoad((prev) => ({ kind: "loading", previous: prev.kind === "ready" ? prev.page : null }));
    const q = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String((page - 1) * PAGE_SIZE), status });
    api.alerts(q, ctrl.signal).then(
      (p) => setLoad({ kind: "ready", page: p }),
      (err: Error) => !ctrl.signal.aborted && setLoad({ kind: "error", message: err.message }),
    );
    return () => ctrl.abort();
  }, [page, status, reload]);

  const data = load.kind === "ready" ? load.page : load.kind === "loading" ? load.previous : null;
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;
  const goto = (p: number) => onParamsChange(new URLSearchParams({ page: String(p), status }));
  const setStatus = (s: AlertStatus) => onParamsChange(new URLSearchParams({ status: s }));
  const close = useCallback(() => setSelected(null), []);

  // Record or undo a verdict, then reload the page so counts and order stay exact.
  const decide = useCallback(async (id: string, verdict: Verdict | null) => {
    setActionError(null);
    try {
      if (verdict) await api.review(id, verdict);
      else await api.undoReview(id);
      setReload((n) => n + 1);
    } catch (err) {
      setActionError((err as Error).message);
    }
  }, []);

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Alerts</h1>
          <p className="muted">
            Every purchase the model flagged, highest score first, with its three strongest reasons. Mark each one
            as fraud or a false alarm; the verdicts feed the reports and the feedback model.
          </p>
        </div>
        <div className="segmented" role="tablist" aria-label="Alert status">
          {(["open", "reviewed", "all"] as const).map((s) => (
            <button
              key={s}
              type="button"
              role="tab"
              aria-selected={status === s}
              className={status === s ? "seg seg--on" : "seg"}
              onClick={() => setStatus(s)}
            >
              {s === "open" ? "Open" : s === "reviewed" ? "Reviewed" : "All"}
              {data && s !== "all" && <span className="seg-count">{formatCount(data.counts[s])}</span>}
            </button>
          ))}
        </div>
      </header>

      {actionError && (
        <div className="card error" role="alert">
          <strong>Could not save the verdict.</strong> {actionError}
        </div>
      )}

      {load.kind === "error" && (
        <div className="card error" role="alert">
          <strong>Could not load alerts.</strong> {load.message}
        </div>
      )}
      {load.kind === "loading" && !data && <div className="card muted">Loading alerts…</div>}
      {data && data.total === 0 && (
        <div className="card muted">
          {status === "open" && data.counts.reviewed > 0 ? (
            "Queue clear: every alert has a verdict."
          ) : status === "reviewed" ? (
            "No verdicts yet."
          ) : (
            <>
              No alerts. Train a model with <code>python -m app.ml.cli</code> in <code>backend/</code>.
            </>
          )}
        </div>
      )}

      {data && data.items.length > 0 && (
        <section className="card results">
          <div className="results-head">
            <p className="results-summary">
              Sorted by score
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
                  <th className="col-verdict">Verdict</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((a) => (
                  <AlertRow
                    key={a.transaction_id}
                    alert={a}
                    selected={selected?.transaction_id === a.transaction_id}
                    onSelect={setSelected}
                    onDecide={decide}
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
                <ChevronLeft className="icon" aria-hidden />
              </button>
              <span className="pager-page">
                Page {formatCount(page)} of {formatCount(pages)}
              </span>
              <button type="button" onClick={() => goto(page + 1)} disabled={page >= pages} aria-label="Next page">
                <ChevronRight className="icon" aria-hidden />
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

interface RowProps {
  alert: Alert;
  selected: boolean;
  onSelect: (a: Alert) => void;
  onDecide: (id: string, verdict: Verdict | null) => Promise<void>;
}

function AlertRow({ alert, selected, onSelect, onDecide }: RowProps) {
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
      <td className="col-verdict">
        <VerdictCell alert={alert} onDecide={onDecide} />
      </td>
    </tr>
  );
}

/** Two buttons while open; the verdict and an undo once reviewed. Clicks don't open the drawer. */
function VerdictCell({ alert, onDecide }: { alert: Alert; onDecide: RowProps["onDecide"] }) {
  const [busy, setBusy] = useState(false);
  const act = (verdict: Verdict | null) => async (e: MouseEvent) => {
    e.stopPropagation();
    setBusy(true);
    await onDecide(alert.transaction_id, verdict);
    setBusy(false);
  };
  const r = alert.review;
  if (r) {
    return (
      <span className="verdict" onClick={(e) => e.stopPropagation()}>
        <span className={r.verdict === "fraud" ? "verdict-tag verdict-tag--fraud" : "verdict-tag"}>
          {r.verdict === "fraud" ? "Fraud" : "False alarm"}
        </span>
        <span className="cell-sub" title={r.source === "simulated" ? "From the review simulator" : undefined}>
          {r.source === "simulated" ? "simulated" : r.reviewer}
        </span>
        <button type="button" className="link-btn small" onClick={act(null)} disabled={busy}>
          Undo
        </button>
      </span>
    );
  }
  return (
    <span className="verdict-actions">
      <button type="button" className="btn btn--small btn--fraud" onClick={act("fraud")} disabled={busy}
        aria-label={`Confirm ${alert.transaction_id} as fraud`}>
        Fraud
      </button>
      <button type="button" className="btn btn--small" onClick={act("legitimate")} disabled={busy}
        aria-label={`Mark ${alert.transaction_id} as a false alarm`}>
        Not fraud
      </button>
    </span>
  );
}
