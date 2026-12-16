import { useEffect, useState } from "react";
import { api, type ModelInfo } from "../lib/api";
import { formatCount } from "../lib/format";

const NAV = [
  { id: "overview", label: "Overview", href: "#/", key: "F1" },
  { id: "transactions", label: "Transactions", href: "#/transactions", key: "F2" },
  { id: "alerts", label: "Alerts", href: "#/alerts", key: "F3" },
  { id: "lab", label: "Model lab", href: "#/lab", key: "F4" },
];

export function Sidebar({ active }: { active: string }) {
  return (
    <aside className="sidebar">
      <div className="brand">
        FinSight
        <span className="brand-tag">Fraud analytics</span>
      </div>
      <nav>
        <ul>
          {NAV.map((item) => (
            <li key={item.id}>
              <a
                href={item.href}
                className={item.id === active ? "nav-item nav-item--active" : "nav-item"}
                aria-current={item.id === active ? "page" : undefined}
                title={`${item.label} (${item.key})`}
              >
                {item.label}
              </a>
            </li>
          ))}
        </ul>
      </nav>
      <ModelStatus />
    </aside>
  );
}

/** The live model's headline numbers, pinned to the bottom of the sidebar. */
function ModelStatus() {
  const [model, setModel] = useState<ModelInfo | null | "none">(null);

  useEffect(() => {
    api.model().then(setModel, () => setModel("none"));
  }, []);

  if (model === null) return null;
  if (model === "none") {
    return (
      <div className="model-status">
        <span className="model-status-head">
          <span className="dot dot--off" aria-hidden /> No model trained
        </span>
      </div>
    );
  }
  return (
    <div className="model-status" role="status" aria-label="Model status">
      <span className="model-status-head">
        <span className="dot" aria-hidden /> Model live
      </span>
      <dl>
        <div>
          <dt>Test PR-AUC</dt>
          <dd>{model.metrics.test.isolation_forest.pr_auc?.toFixed(3) ?? "—"}</dd>
        </div>
        <div>
          <dt>Open alerts</dt>
          <dd>
            <a href="#/alerts">{formatCount(model.flagged_count)}</a>
          </dd>
        </div>
      </dl>
      <p className="model-status-foot">Synthetic data · CAD</p>
    </div>
  );
}
