export type GatewayCapabilities = {
  quotes?: boolean;
  daily_bars?: boolean;
  chejan_events?: boolean;
  order_preview?: boolean;
  order_preview_basic?: boolean;
  order_preview_hard_blockers?: boolean;
  order_submit?: boolean;
  account_snapshot?: boolean;
};

export type GatewayStatus = {
  generated_at?: string;
  session_id?: string | null;
  connected?: boolean;
  primary_connected?: boolean;
  gateway_owner?: string | null;
  api_strategy_restart_safe?: boolean;
  gateway_restart_safe?: boolean;
  server_mode?: "real" | "simulation" | "unknown" | string;
  backend?: string | null;
  account_resolved?: boolean;
  resolved_account_no?: string | null;
  password_configured?: boolean;
  financial_snapshot_ready?: boolean;
  last_gateway_error?: string | null;
  last_account_sync_at?: string | null;
  last_live_sync_at?: string | null;
  last_live_orders_sync_at?: string | null;
  live_open_orders_count?: number | null;
  live_positions_count?: number | null;
  capabilities?: GatewayCapabilities | null;
  source?: string | null;
};

export type GatewayLiveOrdersConfigResult = {
  ok?: boolean;
  status?: string | null;
  reason?: string | null;
  generated_at?: string;
  source?: string | null;
  live_orders_enabled?: boolean;
  max_order_qty?: number | null;
  max_order_value?: number | null;
  capabilities?: GatewayCapabilities | null;
};
