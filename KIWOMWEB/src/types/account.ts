export type AccountAuthStatus =
  | "disconnected"
  | "needs_password"
  | "connected"
  | "simulation"
  | "ready"
  | "error";

export type AccountPipelineStep = {
  status: "unknown" | "ok" | "blocked" | "required" | "empty" | "partial" | "error" | string;
  detail?: string | null;
  missing_fields?: string[];
  count?: number | null;
};

export type AccountOverview = {
  generated_at: string;
  backend: string;
  source?: string;
  connected: boolean;
  server_gubun?: string;
  server_mode: "real" | "simulation" | "unknown";
  credential_source?: "runtime" | "env" | "none";
  runtime_credentials_active?: boolean;
  runtime_credentials_updated_at?: string | null;
  account_hint?: string;
  resolved_account_no?: string | null;
  accounts_total?: number;
  account_options?: Array<{
    value: string;
    label: string;
    masked?: string;
    selected?: boolean;
  }>;
  password_configured: boolean;
  auth_status: AccountAuthStatus;
  financial_snapshot_ready?: boolean;
  last_error?: string | null;
  next_step?: string | null;
  refresh_in_progress?: boolean;
  account_window_required?: boolean;
  account_window_opened?: boolean;
  account_window_automation_attempted?: boolean;
  account_window_automation_success?: boolean;
  sync_errors?: Record<string, string>;
  account_pipeline?: {
    api_connection?: AccountPipelineStep;
    account_detection?: AccountPipelineStep;
    password_auto?: AccountPipelineStep;
    cash_query?: AccountPipelineStep;
    holdings_query?: AccountPipelineStep;
    open_orders_query?: AccountPipelineStep;
  };
  account_no?: string | null;
  deposit?: number | null;
  orderable_cash?: number | null;
  withdrawable_cash?: number | null;
  d2_estimated_cash?: number | null;
  total_eval_amount?: number | null;
  total_buy_amount?: number | null;
  total_pnl_amount?: number | null;
  total_return_pct?: number | null;
  holdings_count?: number | null;
  open_orders_count?: number | null;
};

export type AccountConfigPayload = {
  account_hint: string;
  password: string;
};
