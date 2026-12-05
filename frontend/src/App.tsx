import { useEffect, useState } from "react";
import { CategoryBreakdown } from "./components/CategoryBreakdown";
import { Sidebar } from "./components/Sidebar";
import { StatCard } from "./components/StatCard";
import { api, type DatasetSummary, type Health } from "./lib/api";
import { formatCount, formatCurrency, formatDateRange } from "./lib/format";

type State =
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | { kind: "ready"; health: Health; summary: DatasetSummary };

export default function App() {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    Promise.all([api.health(), api.summary()])
      .then(([health, summary]) => !cancelled && setState({ kind: "ready", health, summary }))
      .catch((err: Error) => !cancelled && setState({ kind: "error", message: err.message }));
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="layout">
      <Sidebar />
      <main className="content">
        <header className="page-head">
          <div>
            <p className="eyebrow">Overview</p>
            <h1>Portfolio activity</h1>
          </div>
          {state.kind === "ready" && (
            <span className={`status status--${state.health.database}`}>
              Database {state.health.database}
            </span>
          )}
        </header>

        {state.kind === "loading" && <div className="card muted">Loading dataset summary…</div>}

        {state.kind === "error" && (
          <div className="card error" role="alert">
            <strong>Could not load data.</strong> {state.message}
          </div>
        )}

        {state.kind === "ready" && state.summary.transaction_count === 0 && (
          <div className="card muted">
            The database is empty. Run <code>python -m app.synthetic.cli --load-db</code> in{" "}
            <code>backend/</code>.
          </div>
        )}

        {state.kind === "ready" && state.summary.transaction_count > 0 && (
          <>
            <p className="muted range">
              {formatDateRange(state.summary.first_timestamp, state.summary.last_timestamp)} · synthetic data
            </p>
            <section className="stats">
              <StatCard label="Transactions" value={formatCount(state.summary.transaction_count)} />
              <StatCard label="Customers" value={formatCount(state.summary.customer_count)} />
              <StatCard label="Total spend" value={formatCurrency(state.summary.total_debits, true)} />
              <StatCard
                label="Total income"
                value={formatCurrency(state.summary.total_credits, true)}
                hint="Payroll and pension deposits"
              />
            </section>
            <CategoryBreakdown rows={state.summary.by_category} />
          </>
        )}
      </main>
    </div>
  );
}
