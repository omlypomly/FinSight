import { useEffect, useRef } from "react";
import type { Transaction } from "../lib/api";
import { formatMoney, splitTimestamp, titleCase } from "../lib/format";

interface Props {
  txn: Transaction;
  onClose: () => void;
  onShowAccount: (customerId: string) => void;
  onShowMerchant: (merchantId: string, merchantName: string) => void;
}

export function TransactionDrawer({ txn, onClose, onShowAccount, onShowMerchant }: Props) {
  const closeRef = useRef<HTMLButtonElement>(null);
  const { date, time } = splitTimestamp(txn.timestamp);
  const credit = txn.direction === "credit";

  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [txn.transaction_id, onClose]);

  const details: [string, React.ReactNode][] = [
    ["Date", `${date} · ${time}`],
    ["Category", titleCase(txn.category)],
    ["Channel", titleCase(txn.channel)],
    ["Location", `${txn.city}, ${txn.country}`],
    ["Account", <span className="mono">{txn.customer_id}</span>],
    ["Merchant ID", <span className="mono">{txn.merchant_id}</span>],
    ["Transaction ID", <span className="mono">{txn.transaction_id}</span>],
    ["Currency", txn.currency],
  ];

  return (
    <>
      <div className="drawer-scrim" onClick={onClose} aria-hidden />
      <aside className="drawer" role="dialog" aria-modal="true" aria-labelledby="drawer-title">
        <header className="drawer-head">
          <div>
            <p className="eyebrow">{credit ? "Credit" : "Debit"}</p>
            <h2 id="drawer-title">{txn.merchant_name}</h2>
          </div>
          <button ref={closeRef} type="button" className="icon-btn" onClick={onClose} aria-label="Close details">
            ×
          </button>
        </header>

        <p className={credit ? "drawer-amount amount--credit" : "drawer-amount"}>
          {credit ? "+" : ""}
          {formatMoney(txn.amount)}
        </p>

        <dl className="details">
          {details.map(([k, v]) => (
            <div key={k} className="details-row">
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>

        <div className="drawer-actions">
          <button type="button" className="btn" onClick={() => onShowAccount(txn.customer_id)}>
            All activity for {txn.customer_id}
          </button>
          <button type="button" className="btn" onClick={() => onShowMerchant(txn.merchant_id, txn.merchant_name)}>
            All activity at this merchant
          </button>
        </div>

        <section className="pending-feature">
          <h3>Anomaly assessment</h3>
          <p className="muted">
            Not scored yet. The detection model is built in Milestone 4. This panel will then show the anomaly score and
            the reasons a transaction was flagged.
          </p>
        </section>
      </aside>
    </>
  );
}
