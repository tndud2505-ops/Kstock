export type AutoTradeMode = "real" | "readonly";

export type AutoTradeScoreWeights = {
  rs: number;
  pattern: number;
  quality: number;
};

export type AutoTradeWeightOptimizationResult = {
  ok?: boolean;
  started_at?: string | null;
  completed_at?: string | null;
  selected_weights?: AutoTradeScoreWeights | null;
  selected_metrics?: {
    cumulative_return_pct?: number | null;
    max_drawdown_pct?: number | null;
    win_rate_pct?: number | null;
    average_trade_return_pct?: number | null;
    trade_count?: number | null;
  } | null;
  objective?: string | null;
  evaluated_count?: number | null;
  failed_count?: number | null;
  tie_count?: number | null;
  candidate_score_source?: string | null;
  reason?: string | null;
  error?: string | null;
};

export type AutoTradeControlAvailability = {
  available?: boolean;
  enabled?: boolean;
  reason?: string | null;
};

export type AutoTradePriceError = {
  code?: string;
  error?: string;
};

export type AutoTradeSkippedBuy = {
  code?: string;
  reason?: string;
};

export type AutoTradeAction = {
  code?: string;
  name?: string;
  action?: string;
  reason?: string;
  price?: number | null;
  qty?: number | null;
  cash_delta?: number | null;
  mode?: string;
};

export type AutoTradeCycleSummary = {
  ran: boolean;
  reason?: string;
  cycle_at?: string | null;
  mode?: string;
  candidate_count?: number;
  actionable_count?: number;
  buy_window_open?: boolean;
  buy_gate_reason?: string | null;
  pause_reason?: string | null;
  snapshot_age_minutes?: number | null;
  snapshot_refresh_due?: boolean;
  tracked_codes?: number;
  context_feed_status?: "LIVE" | "LIMITED" | "STALE" | "OFF" | string;
  context_feed_reason?: string | null;
  context_brake_enabled?: boolean;
  context_watch_count?: number;
  context_live_count?: number;
  price_source_counts?: Record<string, number>;
  price_errors?: AutoTradePriceError[];
  buy_actions?: AutoTradeAction[];
  sell_actions?: AutoTradeAction[];
  skipped_buys?: AutoTradeSkippedBuy[];
  pending_orders?: number;
  positions_open?: number;
  paper_cash_balance?: number | null;
  live_sync_status?: string | null;
  live_sync_error?: string | null;
};

export type AutoTradeLiveWatchSet = {
  generated_at?: string | null;
  codes?: string[];
  count?: number;
  limit?: number;
  mode?: "LIVE" | "LIMITED" | "STALE" | "OFF" | string;
  feed_status?: "LIVE" | "LIMITED" | "STALE" | "OFF" | string;
  feed_reason?: string | null;
  live_count?: number;
  covered_count?: number;
  categories?: Record<string, string>;
  source?: string;
};

export type AutoTradeReadiness = {
  requested_mode: "real";
  live_ready: boolean;
  live_blockers: string[];
  can_start: boolean;
  account?: Record<string, unknown>;
};

export type AutoTradeScanPublishMode = "append" | "replace" | string;

export type AutoTradePublicWebRefresh = {
  status?: "ok" | "failed" | "skipped" | "disabled" | "deferred" | string;
  reason?: string | null;
  error?: string | null;
  script_path?: string | null;
  api_base?: string | null;
  log_path?: string | null;
};

export type AutoTradeScanRefreshProgress = {
  done?: number | null;
  total?: number | null;
  pass?: number | null;
  cached?: number | null;
  missing?: number | null;
  coverage_scope?: "skip" | "partial" | "full" | null;
  coverage_scope_reason?: string | null;
  target_universe_size?: number | null;
  full_universe_size?: number | null;
  fresh_cache_count?: number | null;
  stale_cache_count_estimate?: number | null;
  publish_mode?: AutoTradeScanPublishMode | null;
  updated_at?: string | null;
};

export type AutoTradeScanRefreshDetail = {
  ok?: boolean;
  refreshed?: boolean;
  reason?: string | null;
  error?: string | null;
  scan_blocker?: string | null;
  snapshot_scanned_at?: string | null;
  snapshot_age_minutes?: number | null;
  duration_sec?: number | null;
  last_status?: string | null;
  last_attempt_age_minutes?: number | null;
  coverage_scope?: "skip" | "partial" | "full" | null;
  coverage_scope_reason?: string | null;
  target_universe_size?: number | null;
  full_universe_size?: number | null;
  fresh_cache_count?: number | null;
  stale_cache_count_estimate?: number | null;
  publish_mode?: AutoTradeScanPublishMode | null;
  scan_interval_ms?: number | null;
  public_web_refresh?: AutoTradePublicWebRefresh | null;
  scan_result?: Record<string, unknown> | null;
};

export type AutoTradeProtectiveOrderStatus = {
  broker_native_stop_target_supported?: boolean;
  management?: string | null;
  reason?: string | null;
  open_positions?: number;
  positions_missing_risk_levels?: number;
  auto_managed_positions_missing_risk_levels?: number;
  manual_watch_positions_missing_risk_levels?: number;
  auto_managed_missing_risk_positions?: string[];
  manual_watch_missing_risk_positions?: string[];
  working_live_orders_count?: number;
  cancel_required_before_shutdown?: boolean;
};

export type AutoTradeOperatorRuntimeWarning = {
  active?: boolean;
  codes?: string[];
  messages?: string[];
  messages_by_code?: Record<string, string>;
};

export type AutoTradeCapitalDeployment = {
  profile?: "current_safe" | "seed_15m_fast" | string;
  minimum_order_notional_krw?: number | null;
  rollback_profile?: "current_safe" | string;
};

export type AutoTradeState = {
  generated_at?: string;
  engine_state: string;
  is_engine_active?: boolean;
  mode: string;
  capital_deployment_profile?: "current_safe" | "seed_15m_fast" | string;
  minimum_order_notional_krw?: number | null;
  capital_deployment?: AutoTradeCapitalDeployment | null;
  operator_runtime_warning?: AutoTradeOperatorRuntimeWarning | null;
  last_updated_at?: string | null;
  cycle_count?: number;
  last_cycle_at?: string | null;
  last_cycle_status?: string | null;
  last_cycle_error?: string | null;
  last_cycle_summary?: AutoTradeCycleSummary | null;
  last_actions?: AutoTradeAction[];
  last_price_sources?: Record<string, number>;
  last_price_errors?: AutoTradePriceError[];
  live_watch_set?: AutoTradeLiveWatchSet | null;
  context_feed_status?: "LIVE" | "LIMITED" | "STALE" | "OFF" | string;
  context_feed_reason?: string | null;
  context_watch_count?: number;
  context_live_count?: number;
  pending_orders_count?: number;
  working_live_orders_count?: number;
  under_minimum_partial_fill_count?: number;
  under_minimum_partial_fill_positions?: string[];
  stop_warning?: string | null;
  protective_order_status?: AutoTradeProtectiveOrderStatus | null;
  paper_cash_balance?: number | null;
  last_account_sync_at?: string | null;
  last_account_sync_error?: string | null;
  last_live_sync_at?: string | null;
  last_live_sync_status?: string | null;
  last_live_sync_error?: string | null;
  last_live_chejan_sync_at?: string | null;
  last_live_orders_sync_at?: string | null;
  last_live_order_history_sync_at?: string | null;
  last_live_positions_sync_at?: string | null;
  live_positions_count?: number;
  live_open_orders_count?: number;
  live_order_history_count?: number;
  live_chejan_events_count?: number;
  positions_open?: number;
  orders_today_realized_pnl?: number;
  buy_window_open?: boolean;
  buy_gate_reason?: string | null;
  market_phase?: string | null;
  pause_reason?: string | null;
  context_brake_enabled?: boolean;
  context_brake_updated_at?: string | null;
  context_brake_updated_by?: string | null;
  new_buys_paused?: boolean;
  sell_only?: boolean;
  new_buys_paused_reason?: string | null;
  new_buys_paused_updated_at?: string | null;
  new_buys_paused_updated_by?: string | null;
  snapshot_built_at?: string | null;
  snapshot_scanned_at?: string | null;
  candidate_score_weights?: AutoTradeScoreWeights | null;
  candidate_score_weights_applied_at?: string | null;
  candidate_score_source?: string | null;
  last_candidate_weight_optimization_at?: string | null;
  last_candidate_weight_optimization_status?: string | null;
  last_candidate_weight_optimization_error?: string | null;
  last_candidate_weight_optimization_result?: AutoTradeWeightOptimizationResult | null;
  candidate_snapshot_scanned_at?: string | null;
  candidate_snapshot_count?: number | null;
  snapshot_age_minutes?: number | null;
  snapshot_refresh_due?: boolean;
  real_scan_fresh?: boolean;
  real_scan_reason?: string | null;
  real_scan_max_age_minutes?: number;
  start_reference_snapshot_ready?: boolean;
  start_reference_snapshot_reason?: string | null;
  scan_refresh_in_progress?: boolean;
  last_start_scan_refresh_attempt_at?: string | null;
  last_start_scan_refresh_status?: string | null;
  last_start_scan_refresh_error?: string | null;
  last_start_scan_refresh_command?: string | null;
  last_start_scan_refresh_result?: AutoTradeScanRefreshDetail | null;
  last_start_scan_refresh_progress?: AutoTradeScanRefreshProgress | null;
  start_scan_refresh_cooldown_until?: string | null;
  candidate_count?: number;
  max_new_buys_per_cycle?: number;
  readiness?: AutoTradeReadiness | null;
  control_available?: boolean;
  control_reason?: string | null;
  unavailable_reason?: string | null;
  start_available?: boolean;
  start_reason?: string | null;
  stop_available?: boolean;
  stop_reason?: string | null;
  mode_switch_available?: boolean;
  mode_switch_reason?: string | null;
  paper_mode_available?: boolean;
  paper_mode_reason?: string | null;
  real_mode_available?: boolean;
  real_mode_reason?: string | null;
  live_trading_available?: boolean;
  live_trading_reason?: string | null;
  available_modes?: string[];
  mode_options?: string[];
  controls?: {
    start?: AutoTradeControlAvailability;
    stop?: AutoTradeControlAvailability;
    new_buys_pause?: AutoTradeControlAvailability;
    modes?: Partial<Record<"real", AutoTradeControlAvailability>>;
  };
};

export type AutoTradeCandidate = {
  code: string;
  name: string;
  group_key?: string;
  current_group_count?: number | null;
  pending_buy_group_count?: number | null;
  signal_state?: string;
  pattern_name?: string;
  total_score?: number;
  rs_score?: number;
  quality_score?: number;
  pattern_score?: number | null;
  bullish_score?: number | null;
  bearish_score?: number | null;
  breakdown_score?: number | null;
  trade_setup?: string;
  execution_status?: string;
  runtime_execution_status?: string;
  entry_min?: number | null;
  entry_max?: number | null;
  stop_loss?: number | null;
  target_1?: number | null;
  target_2?: number | null;
  risk_reward_1?: number | null;
  risk_reward_2?: number | null;
  suggested_position_pct?: number | null;
  atr?: number | null;
  gap20?: number | null;
  gap60?: number | null;
  vol_ratio?: number | null;
  box_upper?: number | null;
  box_lower?: number | null;
  pullback20?: number | null;
  rebound20?: number | null;
  group_leader_weakness_score?: number | null;
  group_breadth_weakness_score?: number | null;
  market_risk_off_score?: number | null;
  context_weakening_score?: number | null;
  effective_context_weakening_score?: number | null;
  context_brake_enabled?: boolean;
  preclose_entry_score?: number | null;
  preclose_entry_ready?: boolean;
  warning_text?: string;
  block_reason?: string | null;
  snapshot_price?: number | null;
  current_price?: number | null;
  latest_price?: number | null;
  latest_price_time?: string | null;
  distance_to_entry_pct?: number | null;
  last_checked_at?: string | null;
  reason?: string;
  watch_level?: string | null;
  watch_reason?: string | null;
  watch_interval_sec?: number | null;
  candidate_tier?: string | null;
  actionable?: boolean;
  preflight_ready?: boolean;
  preflight_blockers?: string[];
  price_source?: string | null;
  context_watch_category?: string | null;
  context_feed_status?: "LIVE" | "LIMITED" | "STALE" | "OFF" | string;
  context_feed_reason?: string | null;
  group_live_signal?: string | null;
  group_live_reason?: string | null;
  group_live_adjustment?: number | null;
  group_live_block?: boolean;
  group_live_block_reason?: string | null;
  group_live_candidate_return_pct?: number | null;
  group_live_leader_return_pct?: number | null;
  group_live_market_return_pct?: number | null;
  group_live_alignment_ratio?: number | null;
  group_live_strength_score?: number | null;
  capital_deployment_profile?: string;
  minimum_order_notional_krw?: number | null;
};

export type AutoTradeCandidateBlockerSummary = {
  total_blocked?: number;
  blocked_codes?: string[];
  preflight_blockers?: Record<string, number>;
  block_reasons?: Record<string, number>;
  top_reasons?: Array<{
    reason: string;
    count: number;
    source?: string;
  }>;
};

export type PositionRow = {
  code: string;
  name: string;
  group_key?: string;
  non_universe_position?: boolean;
  qty: number;
  sellable_qty?: number;
  avg_price: number;
  stop_loss?: number | null;
  target_1?: number | null;
  target_2?: number | null;
  partial_taken?: boolean;
  status: string;
  last_action?: string;
  updated_at?: string;
  synced_at?: string;
  current_price?: number | null;
  // Live snapshots can send hundredths of a percent; normalize before display.
  unrealized_pct?: number | null;
  unrealized_pnl?: number | null;
};

export type OrderRow = {
  action: string;
  code: string;
  name?: string;
  group_key?: string;
  non_universe_order?: boolean;
  price: number;
  qty: number;
  reason?: string;
  realized_pnl?: number;
  status?: string;
  broker_mode?: string;
  order_id?: string;
  order_no?: string;
  original_order_no?: string;
  submitted_price?: number | null;
  fill_price?: number | null;
  last_fill_qty?: number | null;
  filled_qty?: number | null;
  remaining_qty?: number | null;
  fill_pending?: boolean;
  updated_at?: string;
  order_time?: string;
  ts: string;
};

export type AutoTradeSummary = {
  state: AutoTradeState;
  candidates: AutoTradeCandidate[];
  candidate_pool?: AutoTradeCandidate[];
  candidate_blocker_summary?: AutoTradeCandidateBlockerSummary;
  watch_targets?: AutoTradeCandidate[];
  watch_counts?: Record<string, number>;
  positions: PositionRow[];
  orders: OrderRow[];
  live_pending_orders?: OrderRow[];
};

export type AutoTradeControlResult = {
  ok?: boolean;
  message?: string;
  state?: AutoTradeState;
};

export type AutoTradeScanRefreshResult = {
  ok?: boolean;
  message?: string;
  scan_refresh?: AutoTradeScanRefreshDetail;
  candidate_score_weights?: AutoTradeScoreWeights;
  candidate_score_weights_applied_at?: string | null;
  candidate_score_source?: string | null;
  candidate_snapshot_scanned_at?: string | null;
  candidate_snapshot_count?: number | null;
  state?: AutoTradeState;
};
