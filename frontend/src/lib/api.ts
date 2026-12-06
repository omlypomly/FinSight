// Typed client for the FinSight API. Types mirror backend/app/schemas.py.

export interface Health {
  status: string;
  database: "ok" | "unavailable";
}

export interface CategoryTotal {
  category: string;
  count: number;
  total: string; // decimals arrive as strings to avoid float rounding
}

export interface DatasetSummary {
  transaction_count: number;
  customer_count: number;
  merchant_count: number;
  first_timestamp: string | null;
  last_timestamp: string | null;
  total_debits: string;
  total_credits: string;
  by_category: CategoryTotal[];
}

export interface Transaction {
  transaction_id: string;
  customer_id: string;
  timestamp: string; // naive local time, ISO 8601
  amount: string;
  direction: "debit" | "credit";
  currency: string;
  merchant_id: string;
  merchant_name: string;
  category: string;
  channel: string;
  city: string;
  country: string;
  // Model output, not ground truth. null for credits or before a model is trained.
  anomaly_score: number | null;
  flagged: boolean | null;
}

export interface FeatureValue {
  name: string;
  value: number;
  description: string;
}

/** One feature's share of the score (a Shapley value). Positive pushes towards an alert. */
export interface Contribution {
  name: string;
  description: string;
  value: number;
  typical: number;
  contribution: number;
}

export interface Reason {
  name: string;
  description: string;
  value: number;
  contribution: number;
}

export interface Alert extends Transaction {
  percentile: number;
  split: "warmup" | "train" | "validation" | "test";
  reasons: Reason[];
}

export interface AlertPage {
  total: number;
  limit: number;
  offset: number;
  baseline_score: number | null;
  items: Alert[];
}

export interface AnomalyDetail {
  transaction_id: string;
  scored: boolean;
  reason: string | null;
  run_id: string | null;
  score: number | null;
  percentile: number | null;
  flagged: boolean | null;
  threshold: number | null;
  split: "warmup" | "train" | "validation" | "test" | null;
  features: FeatureValue[];
  baseline_score: number | null;
  /** Largest push first. null when the row is below the explained share of scores. */
  contributions: Contribution[] | null;
}

export interface ModelMetrics {
  n: number;
  positives: number;
  pr_auc: number | null;
  roc_auc: number | null;
  flagged: number;
  false_positives: number;
  precision: number;
  recall: number;
  f1: number;
}

export interface ModelInfo {
  run_id: string;
  created_at: string;
  model_type: string;
  threshold: number;
  params: Record<string, unknown>;
  split: { train_start: string; validation_start: string; test_start: string };
  features: { name: string; description: string }[];
  scored_count: number;
  flagged_count: number;
  metrics: {
    test: Record<"isolation_forest" | "rules_baseline" | "context_free_forest", ModelMetrics>;
    validation: Record<"isolation_forest" | "rules_baseline" | "context_free_forest", ModelMetrics>;
    explanations?: {
      baseline_score: number;
      explained_rows: number;
      test_agreement: Record<string, { explained: number; top1: number; top3: number }>;
    };
  };
}

export interface DailyPoint {
  date: string;
  spend: string;
  count: number;
  flagged: number;
  mean_score: number | null;
}

export interface TransactionPage {
  total: number;
  limit: number;
  offset: number;
  sort: string;
  order: "asc" | "desc";
  debit_total: string;
  credit_total: string;
  items: Transaction[];
}

export interface TransactionFacets {
  categories: string[];
  channels: string[];
  countries: string[];
  timestamp: { first: string | null; last: string | null };
  max_amount: string;
}

export class ApiError extends Error {
  constructor(
    message: string,
    public status?: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export async function getJson<T>(
  path: string,
  fetchImpl: typeof fetch = fetch,
  signal?: AbortSignal,
): Promise<T> {
  let res: Response;
  try {
    res = await fetchImpl(path, { headers: { Accept: "application/json" }, signal });
  } catch (err) {
    // A cancelled request is not an error the user needs to see; let callers detect it.
    if (signal?.aborted) throw err;
    throw new ApiError("Cannot reach the FinSight API. Is the backend running?");
  }
  if (!res.ok) {
    throw new ApiError(`Request to ${path} failed (${res.status})`, res.status);
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => getJson<Health>("/api/health"),
  summary: () => getJson<DatasetSummary>("/api/summary"),
  facets: () => getJson<TransactionFacets>("/api/transactions/facets"),
  transactions: (params: URLSearchParams, signal?: AbortSignal) =>
    getJson<TransactionPage>(`/api/transactions?${params}`, fetch, signal),
  transaction: (id: string, signal?: AbortSignal) =>
    getJson<Transaction>(`/api/transactions/${encodeURIComponent(id)}`, fetch, signal),
  anomaly: (id: string, signal?: AbortSignal) =>
    getJson<AnomalyDetail>(`/api/transactions/${encodeURIComponent(id)}/anomaly`, fetch, signal),
  model: () => getJson<ModelInfo>("/api/model"),
  daily: (exclude: string[] = []) =>
    getJson<DailyPoint[]>(`/api/daily${exclude.length ? "?" + exclude.map((c) => `exclude=${encodeURIComponent(c)}`).join("&") : ""}`),
  alerts: (params: URLSearchParams, signal?: AbortSignal) =>
    getJson<AlertPage>(`/api/alerts?${params}`, fetch, signal),
  exportUrl: (params: URLSearchParams) => `/api/transactions/export.csv?${params}`,
};
