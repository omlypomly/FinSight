import { useEffect, useState } from "react";
import { CategoryBreakdown } from "../components/CategoryBreakdown";
import { LiveTape } from "../components/LiveTape";
import { ModelCard } from "../components/ModelCard";
import { QuantChart } from "../components/QuantChart";
import { StatCard } from "../components/StatCard";
import { api, type DatasetSummary, type Health } from "../lib/api";
import { formatCount, formatCurrency, formatDateRange } from "../lib/format";

type State =
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | { kind: "ready"; health: Health; summary: DatasetSummary };

export function OverviewPage() {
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
    <>
      <header className="page-head">
        <div>
          <h1>Overview</h1>
          <p className="muted">
            {state.kind === "ready" && state.summary.transaction_count > 0
              ? `${formatDateRange(state.summary.first_timestamp, state.summary.last_timestamp)} · synthetic data`
              : "Portfolio activity and model health"}
          </p>
        </div>
        {state.kind === "ready" && state.health.database !== "ok" && (
          <span className={`status status--${state.health.database}`}>Database {state.health.database}</span>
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
          The database is empty. Run <code>python -m app.synthetic.cli --load-db</code> in <code>backend/</code>.
        </div>
      )}

      {state.kind === "ready" && state.summary.transaction_count > 0 && (
        <>
          <section className="stats">
            <StatCard
              label="Transactions"
              value={formatCount(state.summary.transaction_count)}
              numeric={state.summary.transaction_count}
              format={(n) => formatCount(Math.round(n))}
            />
            <StatCard
              label="Customers"
              value={formatCount(state.summary.customer_count)}
              numeric={state.summary.customer_count}
              format={(n) => formatCount(Math.round(n))}
            />
            <StatCard
              label="Total spend"
              value={formatCurrency(state.summary.total_debits, true)}
              numeric={Number(state.summary.total_debits)}
              format={(n) => formatCurrency(n, true)}
            />
            <StatCard
              label="Total income"
              value={formatCurrency(state.summary.total_credits, true)}
              numeric={Number(state.summary.total_credits)}
              format={(n) => formatCurrency(n, true)}
              hint="Payroll and pension deposits"
            />
          </section>
          <QuantChart />
          <LiveTape />
          <div className="grid-2">
            <ModelCard />
            <CategoryBreakdown rows={state.summary.by_category} />
          </div>
        </>
      )}
    </>
  );
}
