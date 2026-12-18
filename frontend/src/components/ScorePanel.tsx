import { useEffect, useState, type FormEvent } from "react";
import { api, type Merchant, type ScoreRequest, type ScoreResult } from "../lib/api";
import { reasonText } from "../lib/anomaly";
import { titleCase } from "../lib/format";
import { Explanation } from "./AnomalyPanel";

const EMPTY: ScoreRequest = { customer_id: "", merchant_id: "", amount: "", timestamp: "", channel: "online", country: "CA" };

/** Score a new payment live: the same features and model as training, nothing stored. */
export function ScorePanel() {
  const [form, setForm] = useState<ScoreRequest>(EMPTY);
  const [merchantName, setMerchantName] = useState("");
  const [picked, setPicked] = useState(""); // the name of the chosen merchant; no search while it's shown
  const [matches, setMatches] = useState<Merchant[]>([]);
  const [result, setResult] = useState<ScoreResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Start from a real recent purchase so the form is valid from the first click.
  useEffect(() => {
    api.transactions(new URLSearchParams({ direction: "debit", channel: "online", limit: "1" })).then((p) => {
      const t = p.items[0];
      if (!t) return;
      setForm({ customer_id: t.customer_id, merchant_id: t.merchant_id, amount: t.amount,
        timestamp: t.timestamp.slice(0, 16), channel: "online", country: t.country });
      setMerchantName(t.merchant_name);
      setPicked(t.merchant_name);
    }, () => undefined);
  }, []);

  useEffect(() => {
    if (merchantName.length < 2 || merchantName === picked) return setMatches([]);
    const id = setTimeout(() => api.merchants(merchantName, 8).then(setMatches, () => setMatches([])), 250);
    return () => clearTimeout(id);
  }, [merchantName, picked]);

  const set = (patch: Partial<ScoreRequest>) => setForm((f) => ({ ...f, ...patch }));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setResult(await api.score({ ...form, timestamp: form.timestamp.length === 16 ? `${form.timestamp}:00` : form.timestamp }));
    } catch (err) {
      setError((err as Error).message);
      setResult(null);
    } finally {
      setBusy(false);
    }
  };

  // Quick what-ifs on top of whatever is in the form.
  const scenarios: { label: string; patch: Partial<ScoreRequest> }[] = [
    { label: "Same purchase, 40× the amount", patch: { amount: (Number(form.amount || 0) * 40).toFixed(2) } },
    { label: "At 3 AM", patch: { timestamp: `${form.timestamp.slice(0, 10)}T03:10` } },
    { label: "In store abroad", patch: { channel: "in_store", country: "FR" } },
  ];

  return (
    <div className="lab-row score-layout">
      <section className="card" aria-labelledby="score-title">
        <div className="card-head">
          <h2 id="score-title">Score a payment</h2>
          <span className="muted small">Nothing is stored</span>
        </div>
        <form className="score-form" onSubmit={submit}>
          <label className="field">
            <span className="field-label">Customer</span>
            <input value={form.customer_id} onChange={(e) => set({ customer_id: e.target.value.trim() })} required
              placeholder="C00042" className="mono" />
          </label>
          <label className="field score-merchant">
            <span className="field-label">Merchant</span>
            <input value={merchantName} onChange={(e) => setMerchantName(e.target.value)} placeholder="Search merchants" />
            <span className="cell-sub mono">{form.merchant_id}</span>
            {matches.length > 0 && (
              <ul className="score-matches" role="listbox">
                {matches.map((m) => (
                  <li key={m.merchant_id}>
                    <button type="button" onClick={() => {
                      set({ merchant_id: m.merchant_id, country: m.country, channel: m.online_only ? "online" : form.channel });
                      setMerchantName(m.name);
                      setPicked(m.name);
                      setMatches([]);
                    }}>
                      {m.name} <span className="muted small">{titleCase(m.category)} · {m.country}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </label>
          <label className="field">
            <span className="field-label">Amount (CAD)</span>
            <input type="number" min="0.01" step="0.01" value={form.amount} onChange={(e) => set({ amount: e.target.value })} required />
          </label>
          <label className="field">
            <span className="field-label">When</span>
            <input type="datetime-local" value={form.timestamp} onChange={(e) => set({ timestamp: e.target.value })} required />
          </label>
          <label className="field">
            <span className="field-label">Channel</span>
            <select value={form.channel} onChange={(e) => set({ channel: e.target.value as ScoreRequest["channel"] })}>
              <option value="online">Online</option>
              <option value="in_store">In store</option>
            </select>
          </label>
          <label className="field">
            <span className="field-label">Country</span>
            <input value={form.country} maxLength={2} onChange={(e) => set({ country: e.target.value.toUpperCase() })} required />
          </label>
          <div className="score-actions">
            <button type="submit" className="btn btn--primary" disabled={busy}>{busy ? "Scoring…" : "Score payment"}</button>
          </div>
        </form>
        <div className="score-scenarios">
          <span className="field-label">Try</span>
          {scenarios.map((s) => (
            <button key={s.label} type="button" className="btn btn--small" onClick={() => set(s.patch)}>{s.label}</button>
          ))}
        </div>
        <p className="muted small card-note">
          Only the customer's purchases before this moment count as history. The features are built by the same code
          as training, and a test checks live scores match the stored batch scores exactly.
        </p>
      </section>

      <section className="card" aria-live="polite" aria-labelledby="score-result">
        <div className="card-head">
          <h2 id="score-result">Result</h2>
          {result && <span className="muted small">{result.latency_ms.total.toFixed(0)} ms on the server</span>}
        </div>
        {error && <p className="error-text" role="alert">{error}</p>}
        {!result && !error && <p className="muted">Fill in the form and score it.</p>}
        {result && (
          <>
            <div className={result.flagged ? "score-verdict score-verdict--flagged" : "score-verdict"}>
              <span className="score-big">{result.score.toFixed(3)}</span>
              <span>
                {result.flagged ? "Would raise an alert" : "Below the alert threshold"} (threshold{" "}
                {result.threshold.toFixed(3)}; higher than {result.percentile.toFixed(1)}% of training purchases)
              </span>
            </div>
            {result.reasons.length > 0 && (
              <p className="small">
                Top reasons:{" "}
                {result.reasons.map((r) => {
                  const t = reasonText(r.name, r.value);
                  return `${t.label} ${t.value}`;
                }).join(" · ")}
              </p>
            )}
            <Explanation detail={result} />
            <p className="muted small">
              Features {result.latency_ms.features.toFixed(0)} ms · score {result.latency_ms.score.toFixed(0)} ms ·
              explanation {result.latency_ms.explain.toFixed(0)} ms
            </p>
          </>
        )}
      </section>
    </div>
  );
}
