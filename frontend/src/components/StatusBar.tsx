import { useEffect, useState } from "react";
import { api, type ModelInfo } from "../lib/api";
import { formatCount } from "../lib/format";

// Market-hours clocks along the top, as on a trading desk. They are real
// clocks (the viewer's time converted to each zone), not decoration data.
const CLOCKS = [
  { city: "TOR", zone: "America/Toronto" },
  { city: "NYC", zone: "America/New_York" },
  { city: "LDN", zone: "Europe/London" },
  { city: "TKY", zone: "Asia/Tokyo" },
];

export function clockTime(now: Date, zone: string): string {
  return now.toLocaleTimeString("en-GB", { timeZone: zone, hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

/** Top strip: live model status on the left, world clocks on the right. */
export function StatusBar() {
  const [now, setNow] = useState(() => new Date());
  const [model, setModel] = useState<ModelInfo | null | "none">(null);

  useEffect(() => {
    const t = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(t);
  }, []);

  useEffect(() => {
    api.model().then(setModel, () => setModel("none"));
  }, []);

  return (
    <div className="statusbar" role="status" aria-label="System status">
      <div className="statusbar-model">
        {model === null && <span className="muted">MODEL …</span>}
        {model === "none" && <span className="tick tick--down">NO MODEL</span>}
        {model && model !== "none" && (
          <>
            <span className="tick tick--up">
              <span className="pulse" aria-hidden /> LIVE
            </span>
            <span>
              <span className="term-label">RUN</span> {model.run_id}
            </span>
            <span>
              <span className="term-label">THR</span> {model.threshold.toFixed(3)}
            </span>
            <span>
              <span className="term-label">PR-AUC</span> {model.metrics.test.isolation_forest.pr_auc?.toFixed(3) ?? "—"}
            </span>
            <a className="tick tick--alert" href="#/alerts">
              {formatCount(model.flagged_count)} ALERTS
            </a>
          </>
        )}
      </div>
      <div className="statusbar-clocks">
        {CLOCKS.map((c) => (
          <span key={c.city} className="clock">
            <span className="term-label">{c.city}</span> {clockTime(now, c.zone)}
          </span>
        ))}
      </div>
    </div>
  );
}
