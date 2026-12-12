import type {
  BudgetPutPayload,
  BudgetResponse,
  CategorySuggestResponse,
  ForecastResponse,
  HealthResponse,
  ObligationCreatePayload,
  ObligationItem,
  RecommendationResponse,
  ReconcileResponse,
  TransactionCreatePayload,
  TransactionItem,
  UserProfilePutPayload,
  UserProfileResponse,
} from "./types";

export const DEFAULT_API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, "") ||
  "https://sewa-finance.onrender.com";

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export class SewaApiClient {
  private baseUrl: string;
  private getToken: () => Promise<string | null>;

  constructor(baseUrl: string, getToken: () => Promise<string | null>) {
    this.baseUrl = baseUrl.replace(/\/+$/, "");
    this.getToken = getToken;
  }

  private async request<T>(
    method: string,
    path: string,
    body?: unknown,
    requiresAuth: boolean = true
  ): Promise<T> {
    const headers: Record<string, string> = {};
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    if (requiresAuth) {
      const token = await this.getToken();
      if (!token) {
        throw new ApiError(401, "missing_token", "Sign in to access your ledger.");
      }
      headers["Authorization"] = `Bearer ${token}`;
    }

    const res = await fetch(`${this.baseUrl}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });

    const contentType = res.headers.get("content-type") ?? "";
    if (contentType.includes("text/csv")) {
      const text = await res.text();
      if (!res.ok) {
        throw new ApiError(res.status, "export_error", text || "Export failed");
      }
      return text as unknown as T;
    }

    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const code = String(data.error ?? "request_failed");
      const detail = String(data.detail ?? data.error ?? `HTTP ${res.status}`);
      throw new ApiError(res.status, code, detail);
    }
    return data as T;
  }

  health(): Promise<HealthResponse> {
    return this.request<HealthResponse>("GET", "/v1/health", undefined, false);
  }

  getBudget(): Promise<BudgetResponse> {
    return this.request<BudgetResponse>("GET", "/v1/budget/current");
  }

  putBudget(payload: BudgetPutPayload): Promise<{ uid: string; state_version: number; currency: string }> {
    return this.request("PUT", "/v1/budget/current", payload);
  }

  getRecommendation(): Promise<RecommendationResponse> {
    return this.request<RecommendationResponse>("GET", "/v1/recommendations/tomorrow");
  }

  getForecasts(): Promise<ForecastResponse> {
    return this.request<ForecastResponse>("GET", "/v1/forecasts");
  }

  listTransactions(): Promise<{ transactions: TransactionItem[] }> {
    return this.request("GET", "/v1/transactions");
  }

  createTransaction(
    payload: TransactionCreatePayload
  ): Promise<{
    transaction_id: string;
    deduplicated: boolean;
    category_id?: string;
    categorization_abstained?: boolean;
  }> {
    return this.request("POST", "/v1/transactions", payload);
  }

  patchTransactionCategory(
    txId: string,
    categoryId: string,
    saveOverride: boolean = true
  ): Promise<{ transaction_id: string; updated: boolean }> {
    return this.request("PATCH", `/v1/transactions/${encodeURIComponent(txId)}`, {
      category_id: categoryId,
      save_override: saveOverride,
    });
  }

  suggestCategory(description: string): Promise<CategorySuggestResponse> {
    return this.request("POST", "/v1/categorize/suggest", { description });
  }

  confirmZeroDay(date: string): Promise<{ uid: string; date: string; confirmed_zero_spend: boolean }> {
    return this.request("POST", "/v1/days/confirm-zero", { date });
  }

  reconcileCash(
    totalAllocatedCashMinor: number,
    earmarkedSavingsMinor: number,
    currency: string
  ): Promise<ReconcileResponse> {
    return this.request("POST", "/v1/reconcile", {
      total_allocated_cash_minor: totalAllocatedCashMinor,
      earmarked_savings_minor: earmarkedSavingsMinor,
      currency,
    });
  }

  getProfile(): Promise<UserProfileResponse> {
    return this.request("GET", "/v1/profile");
  }

  putProfile(payload: UserProfilePutPayload): Promise<UserProfileResponse> {
    return this.request("PUT", "/v1/profile", payload);
  }

  reverseTransaction(txId: string): Promise<{ transaction_id: string; status: string }> {
    return this.request("DELETE", `/v1/transactions/${encodeURIComponent(txId)}`);
  }

  listObligations(): Promise<{ obligations: ObligationItem[] }> {
    return this.request("GET", "/v1/obligations");
  }

  createObligation(payload: ObligationCreatePayload): Promise<{ obligation_id: string }> {
    return this.request("POST", "/v1/obligations", payload);
  }

  updateObligationStatus(
    obligationId: string,
    status: "paid" | "cancelled" | "pending"
  ): Promise<{ obligation_id: string; status: string }> {
    return this.request("PATCH", `/v1/obligations/${encodeURIComponent(obligationId)}`, { status });
  }

  exportData(format: "csv" | "json"): Promise<string | Record<string, unknown>> {
    return this.request("GET", `/v1/export?format=${format}`);
  }

  setConsent(granted: boolean): Promise<{ uid: string; research_sharing_granted: boolean }> {
    return this.request("POST", "/v1/consent", {
      consent_version: "1.0",
      research_sharing_granted: granted,
    });
  }

  deleteAccount(): Promise<{ uid: string; deleted: boolean }> {
    return this.request("DELETE", "/v1/account");
  }
}
