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

export class ApiError extends Error {
  constructor(
    message: string,
    public status?: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export async function getJson<T>(path: string, fetchImpl: typeof fetch = fetch): Promise<T> {
  let res: Response;
  try {
    res = await fetchImpl(path, { headers: { Accept: "application/json" } });
  } catch {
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
};
