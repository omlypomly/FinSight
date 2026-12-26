import { ArrowRight } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { reasonText } from "../lib/anomaly";
import { api, type Alert, type AlertPage } from "../lib/api";
import { DEFAULT_FILTERS, serializeFilters } from "../lib/filters";
import { formatCount, formatMoney } from "../lib/format";
import { buildHash } from "../lib/router";
import { TransactionDrawer } from "./TransactionDrawer";

const SHOWN = 6;

type State = { kind: "loading" } | { kind: "error"; message: string } | { kind: "ready"; page: AlertPage };

/** What an analyst should do next: the highest-scoring alerts that have no verdict yet. */
export function ReviewQueue() {
  const [state, setState] = useState<State>({ kind: "loading" });
  const [selected, setSelected] = useState<Alert | null>(null);
  const close = useCallback(() => setSelected(null), []);

  useEffect(() => {
    const ctrl = new AbortController();
    api.alerts(new URLSearchParams({ status: "open", limit: String(SHOWN) }), ctrl.signal).then(
      (page) => setState({ kind: "ready", page }),
      (err: Error) => !ctrl.signal.aborted && setState({ kind: "error", message: err.message }),
    );
    return () => ctrl.abort();
  }, []);

  const open = state.kind === "ready" ? state.page.counts.open : 0;
  return (
    <section className="card queue" aria-labelledby="queue-title">
      <h2 id="queue-title">Needs review</h2>
      {state.kind === "loading" && <p className="muted small">Loading alerts…</p>}
      {state.kind === "error" && (
        <p className="error-text small" role="alert">
          Could not load alerts: {state.message}
        </p>
      )}
      {state.kind === "ready" && (
        <>
          <p className="queue-count">
            <strong>{formatCount(open)}</strong> open {open === 1 ? "alert" : "alerts"}
          </p>
          {open === 0 ? (
            <p className="muted small">
              {state.page.counts.reviewed > 0 ? "Queue clear: every alert has a verdict." : "The model has raised no alerts."}
            </p>
          ) : (
            <ul className="queue-list">
              {state.page.items.map((a) => (
                <li key={a.transaction_id}>
                  <button type="button" className="queue-row" onClick={() => setSelected(a)}>
                    <span className="queue-merchant">{a.merchant_name}</span>
                    <span className="queue-amount">{formatMoney(a.amount)}</span>
                    <span className="queue-reason">{topReason(a)}</span>
                    <span className="queue-score">{a.anomaly_score?.toFixed(3)}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <a className={open > 0 ? "btn btn--primary" : "btn"} href="#/alerts">
            {open > 0 ? "Review alerts" : "See all alerts"} <ArrowRight className="icon icon--go" aria-hidden />
          </a>
        </>
      )}
      {selected && (
        <TransactionDrawer
          txn={selected}
          onClose={close}
          onShowAccount={(customerId) => openExplorer({ customerId })}
          onShowMerchant={(merchantId, merchantName) => openExplorer({ merchantId, merchantName })}
        />
      )}
    </section>
  );
}

function topReason(a: Alert): string {
  const r = a.reasons[0];
  if (!r) return "No explanation stored";
  const t = reasonText(r.name, r.value);
  return `${t.label}: ${t.value}`;
}

function openExplorer(patch: Partial<typeof DEFAULT_FILTERS>) {
  window.location.hash = buildHash("/transactions", serializeFilters({ ...DEFAULT_FILTERS, ...patch }));
}
