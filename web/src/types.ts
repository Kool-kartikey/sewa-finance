export type TxType =
  | "expense"
  | "income"
  | "transfer"
  | "savings_transfer"
  | "refund"
  | "debt_proceed";

export type CsvProposedTxType = TxType | "unknown";

export type TxStatus = "pending" | "settled" | "reversed";

export interface HealthResponse {
  status: string;
  version: string;
}

export interface BudgetResponse {
  uid: string;
  period_start: string;
  period_end: string;
  initial_declared_income_minor: number;
  currency: string;
  opening_allocated_minor?: number;
  savings_rate?: string;
  emergency_reserve_minor?: number;
  future_variable_essentials_minor?: number | null;
  state_version: number;
}

export interface BudgetPutPayload {
  period_start: string;
  period_end: string;
  initial_declared_income_minor: number;
  currency: string;
  opening_allocated_minor: number;
  savings_rate: string;
  savings_rate_override_confirmed?: boolean;
  emergency_reserve_minor: number;
  future_variable_essentials_minor: number;
  state_version: number;
}

export interface RecommendationResponse {
  uid: string;
  as_of_date: string;
  currency: string;
  status: "feasible" | "infeasible" | string;
  cap_minor: number;
  deterministic_cap_minor: number;
  tomorrow_planned_essential_minor: number;
  tomorrow_planned_obligations_minor: number;
  savings_target_minor: number;
  earned_savings_minor: number;
  shortfall_minor: number;
  optimizer_status: string;
  used_fallback: boolean;
  policy?: string;
  forecast_used?: boolean;
  forecast_model?: string;
  forecast_model_version?: string | null;
  forecast_cache_hit?: boolean;
  forecast_fallback_reason?: string | null;
  region_code?: string;
  region_support?: string;
  uncertainty_buffer_minor?: number;
  rules_version: string;
  input_state_version: number;
  explanation_codes: string[];
  explanation: string;
}

export interface ForecastResponse {
  status: string;
  region_code?: string;
  region_support: string;
  model_name?: string;
  predicted_flexible_minor: number;
  q10_minor?: number;
  q50_minor?: number;
  q90_minor?: number;
  note: string;
}

export interface UserProfileResponse {
  uid: string;
  country: string;
  locale: string;
  currency: string;
  timezone: string;
  date_format?: "DMY" | "MDY" | "ISO" | string;
  region_support_status: string;
  ml_validated: boolean;
}

export interface UserProfilePutPayload {
  country: string;
  currency?: string;
  timezone?: string;
  locale?: string;
  confirm_currency_migration?: boolean;
}

export interface CategorySuggestResponse {
  category_id: string;
  confidence: string;
  abstained: boolean;
  matched_rule: string | null;
  regional_subcategories: string[];
  country: string;
}

export interface ReconcileResponse {
  uid: string;
  reconciled_cash_minor: number;
  realized_balance_minor: number;
  reconciliation_mismatch: boolean;
}

export interface TransactionItem {
  transaction_id: string;
  tx_type: TxType;
  status: TxStatus;
  amount_minor: number;
  currency: string;
  category_id: string;
  essential_flag: boolean;
  effective_at: string;
}

export interface TransactionCreatePayload {
  transaction_id: string;
  effective_at: string;
  tx_type: TxType;
  status: TxStatus;
  amount_minor: number;
  currency: string;
  category_id: string;
  essential_flag: boolean;
  linked_ref_id?: string | null;
  idempotency_key?: string;
  description: string;
}

export interface CsvPreviewRow {
  row_number: number;
  transaction_id: string;
  idempotency_key: string;
  effective_at: string;
  iso_date: string;
  direction: "credit" | "debit";
  proposed_type: CsvProposedTxType;
  requires_confirmation: boolean;
  confirmation_reason: string | null;
  amount_minor: number;
  currency: string;
  category_id: string;
  essential_flag: boolean;
  description: string;
  linked_ref_id?: string | null;
}

export interface CsvRejectedRow {
  row_number: number;
  reason_code: string;
  reason: string;
  redacted_snippet: string;
}

export interface CsvPreviewResult {
  total_rows: number;
  ready_rows: CsvPreviewRow[];
  unresolved_rows: CsvPreviewRow[];
  rejected_rows: CsvRejectedRow[];
}

export interface ObligationItem {
  obligation_id: string;
  due_date: string;
  amount_minor: number;
  currency: string;
  status: "pending" | "paid" | "cancelled" | string;
}

export interface ObligationCreatePayload {
  obligation_id: string;
  due_date: string;
  amount_minor: number;
  currency: string;
  status: "pending";
  description: string;
}
