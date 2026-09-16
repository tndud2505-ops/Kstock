export type AutoTradeMode = "real" | "readonly";

export type AutoTradeScoreWeights = {
  lead_lag: number;
  chart_type: number;
  trend_structure: number;
  quality: number;
};

export type AutoTradeAnomalyRiskWeights = {
  max_penalty: number;
};

export type AutoTradeDailyBuyBudget = {
  policy_version?: string;
  regime_name?: "risk_off" | "defensive" | "neutral" | "good" | string;
  target_krw?: number | null;
  cap_krw?: number | null;
  filled_krw?: number | null;
  reserved_krw?: number | null;
  committed_krw?: number | null;
  remaining_krw?: number | null;
  shared_scopes?: string[];
  target_is_mandatory?: boolean;
  reason?: string | null;
};

export type AutoTradeStrategyCapitalPolicy = {
  policy_version?: string;
  enabled?: boolean;
  ready?: boolean;
  mode?: string;
  strategy_planning_capital_krw?: number | null;
  strategy_holdings_cost_krw?: number | null;
  working_buy_reservations_krw?: number | null;
  strategy_deployed_capital_krw?: number | null;
  strategy_remaining_capital_krw?: number | null;
  stop_new_buys_at_or_below_krw?: number | null;
  broker_orderable_cash_krw?: number | null;
  executable_cash_krw?: number | null;
  holding_count?: number;
  working_buy_count?: number;
  new_buys_allowed?: boolean;
  block_reason?: string | null;
  errors?: string[];
};

export type AutoTradeExecutionLimits = {
  source?: string;
  capital_deployment_profile?: string;
  minimum_order_notional_krw?: number | null;
  max_buy_qty?: number | null;
  max_buy_notional?: number | null;
  max_new_buys_per_cycle?: number | null;
  execution_mode?: string | null;
};

export type AutoTradeOperationalOrderSummary = {
  record_total?: number;
  broker_order_total?: number;
  filled?: number;
  pending?: number;
  rejected_or_failed?: number;
  blocked_attempts?: number;
};

export type AutoTradeRegimeDeploymentParameters = {
  regime?: "risk_off" | "defensive" | "neutral" | "good" | string;
  recommendation_min_score?: number | null;
  exposure_floor_ratio?: number | null;
  target_exposure_ratio?: number | null;
  exposure_ceiling_ratio?: number | null;
  shortterm_exposure_ceiling_ratio?: number | null;
  longterm_exposure_ceiling_ratio?: number | null;
  daily_soft_buy_ratio?: number | null;
  daily_hard_buy_ratio?: number | null;
  daily_new_buy_soft_ratio?: number | null;
  daily_new_buy_hard_ratio?: number | null;
  rolling_5d_buy_cap_ratio?: number | null;
  rolling_20d_buy_cap_ratio?: number | null;
  rolling_5_session_buy_cap_ratio?: number | null;
  rolling_20_session_buy_cap_ratio?: number | null;
  minimum_order_notional_ratio?: number | null;
  target_position_count?: number | null;
  shortterm_target_position_count?: number | null;
  longterm_target_position_count?: number | null;
  shortterm_position_notional_krw?: number | null;
  longterm_position_notional_krw?: number | null;
  target_gap_krw?: number | null;
  ramp_sessions?: number | null;
  max_new_buys_per_cycle?: number | null;
  promotion_confirmation_sessions?: number | null;
  demotion_confirmation_sessions?: number | null;
  allow_new_buys?: boolean;
  exposure_floor_krw?: number | null;
  target_exposure_krw?: number | null;
  exposure_ceiling_krw?: number | null;
  shortterm_exposure_ceiling_krw?: number | null;
  longterm_exposure_ceiling_krw?: number | null;
  daily_new_buy_soft_krw?: number | null;
  daily_new_buy_hard_krw?: number | null;
  rolling_5_session_buy_cap_krw?: number | null;
  rolling_20_session_buy_cap_krw?: number | null;
  minimum_order_notional_krw?: number | null;
  estimated_sessions_from_cash_to_target?: number | null;
};

export type AutoTradeRegimeDeploymentPreview = {
  policy_id?: string;
  shadow_only?: boolean;
  live_applied?: boolean;
  active_regime?: "risk_off" | "defensive" | "neutral" | "good" | string;
  parameters?: AutoTradeRegimeDeploymentParameters | null;
  reason?: string | null;
};

export type AutoTradePremarketParameterSelection = {
  profile_id?: string | null;
  market_strength?: number | null;
  market_strength_stability?: Record<string, unknown> | null;
  ramp_sessions?: number | null;
  candidate_score_weights?: AutoTradeScoreWeights | null;
  anomaly_max_penalty?: number | null;
  allocation?: AutoTradeRegimeDeploymentParameters | null;
};

export type AutoTradePremarketAtomicApplication = {
  status?: "shadow_applied" | "fallback_applied" | "applied" | string;
  all_required_parameters_present?: boolean;
  all_runtime_parameters_present?: boolean;
  readiness?: Record<string, boolean>;
  required_readiness?: string[];
  partial_apply_allowed?: boolean;
  partial_lane_profile_allowed?: boolean;
};

export type AutoTradePremarketParameterApplication = {
  status?: "validated_runtime_profile_applied" | "checked_in_fallback_applied" | string;
  automatic?: boolean;
  parameter_profile_applied?: boolean;
  broker_order_authority_changed?: boolean;
  orders_authorized?: boolean;
};

export type AutoTradePremarketParameterPolicy = {
  orders_ready?: boolean;
  evaluation?: {
    holdings_goal?: {
      planning_capital_krw?: number;
      horizon_sessions?: number;
      target_min_ratio?: number;
      target_max_ratio?: number;
    };
  };
  schema_version?: number;
  policy_id?: string | null;
  profile_id?: string | null;
  policy_key?: string | null;
  config_path?: string | null;
  config_fingerprint?: string | null;
  session_date?: string | null;
  generated_at?: string | null;
  mode?: "shadow" | string;
  shadow_only?: boolean;
  live_applied?: boolean;
  promotion_eligible?: boolean;
  account_equity_krw?: number | null;
  reference_equity_krw?: number | null;
  selected_regime?: "risk_off" | "defensive" | "neutral" | "good" | string;
  market_strength?: number | null;
  candidate_score_source?: string | null;
  candidate_score_weights?: AutoTradeScoreWeights | null;
  anomaly_risk_weights?: AutoTradeAnomalyRiskWeights | null;
  requested?: AutoTradePremarketParameterSelection | null;
  effective?: AutoTradePremarketParameterSelection | null;
  fallback?: AutoTradePremarketParameterSelection | null;
  fallback_used?: boolean;
  fallback_reasons?: string[];
  automatic_validation?: {
    status?: string | null;
    live_apply_allowed?: boolean;
    blockers?: string[];
  } | null;
  parameter_application?: AutoTradePremarketParameterApplication | null;
  atomic_application?: AutoTradePremarketAtomicApplication | null;
  recommendation?: Record<string, unknown> | null;
  market_regime_classification?: Record<string, unknown> | null;
  regimes?: Record<string, AutoTradeRegimeDeploymentParameters>;
  active_allocation_parameters?: AutoTradeRegimeDeploymentParameters | null;
  active_regime_parameters?: AutoTradeRegimeDeploymentParameters | null;
  longterm?: Record<string, unknown> | null;
  risk_and_execution?: Record<string, unknown> | null;
  sell_policy?: Record<string, unknown> | null;
  component_application?: Record<string, string> | null;
  calibration_status?: Record<string, string> | null;
  limitations?: string[];
};

export type AutoTradeWeightOptimizationResult = {
  rs_scoring_version?: string | null;
  ok?: boolean;
  calculation_ok?: boolean;
  status?: "ok" | "running" | "staged" | "held_fixed" | "failed" | string;
  apply_status?: string | null;
  session_ready?: boolean;
  profile_status?: string | null;
  profile_fingerprint?: string | null;
  fallback_used?: boolean;
  fallback_reasons?: string[];
  promotion_eligible?: boolean;
  started_at?: string | null;
  completed_at?: string | null;
  selected_weights?: AutoTradeScoreWeights | null;
  proposed_weights?: AutoTradeScoreWeights | null;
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
  policy_validation_error?: string | null;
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
  cycle_buy_cap?: number;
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
  strategy_capital_policy?: AutoTradeStrategyCapitalPolicy | null;
  execution_limits?: AutoTradeExecutionLimits | null;
  operational_order_summary?: AutoTradeOperationalOrderSummary | null;
  daily_buy_budget?: AutoTradeDailyBuyBudget | null;
  regime_deployment_policy_preview?: AutoTradeRegimeDeploymentPreview | null;
  premarket_parameter_policy?: AutoTradePremarketParameterPolicy | null;
  premarket_parameter_policy_status?: string | null;
  premarket_parameter_policy_error?: string | null;
  runtime_parameter_profile_status?: string | null;
  runtime_parameter_consumers_current?: boolean;
  runtime_rs_scoring_version?: string | null;
  runtime_parameter_profile_source?: string | null;
  runtime_parameter_profile_fingerprint?: string | null;
  runtime_parameter_profile_fallback_used?: boolean;
  runtime_parameter_profile_fallback_reasons?: string[];
  runtime_parameter_profile_applied_at?: string | null;
  operator_runtime_warning?: AutoTradeOperatorRuntimeWarning | null;
  last_updated_at?: string | null;
  cycle_count?: number;
  last_cycle_at?: string | null;
  last_cycle_status?: string | null;
  last_cycle_error?: string | null;
  cycle_stalled?: boolean;
  cycle_stalled_reason?: string | null;
  cycle_stalled_for_seconds?: number | null;
  cycle_stall_threshold_seconds?: number | null;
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
  anomaly_risk_weights?: AutoTradeAnomalyRiskWeights | null;
  anomaly_risk_weights_applied_at?: string | null;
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
  short_sale_risk_score?: number | null;
  loan_risk_score?: number | null;
  anomaly_risk_score?: number | null;
  anomaly_risk_coverage_ratio?: number | null;
  anomaly_risk_confidence?: string | null;
  anomaly_risk_penalty?: number | null;
  anomaly_risk_flags?: string[];
  short_trade_ratio?: number | null;
  short_trade_ratio_5d?: number | null;
  short_trade_ratio_20d?: number | null;
  short_trade_qty?: number | null;
  short_trade_qty_5d?: number | null;
  short_trade_qty_20d?: number | null;
  short_trade_value_krw?: number | null;
  short_trade_value_ratio?: number | null;
  short_trade_value_40d_avg_krw?: number | null;
  short_trade_value_40d_multiple?: number | null;
  short_avg_price_krw?: number | null;
  net_short_balance_ratio?: number | null;
  net_short_balance_change_5d_pct?: number | null;
  net_short_as_of_date?: string | null;
  loan_balance?: number | null;
  loan_change_5d_pct?: number | null;
  short_component_status?: string | null;
  net_short_component_status?: string | null;
  loan_component_status?: string | null;
  anomaly_as_of_date?: string | null;
  anomaly_risk_scoring_version?: string | null;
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
  total_candidates?: number;
  actionable_count?: number;
  preclose_scored_count?: number;
  preclose_ready_count?: number;
  preclose_ready_pullback_count?: number;
  preclose_ready_actionable_count?: number;
  position_count?: number;
  pending_orders_count?: number;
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
  anomaly_risk_weights?: AutoTradeAnomalyRiskWeights;
  anomaly_risk_weights_applied_at?: string | null;
  candidate_snapshot_scanned_at?: string | null;
  candidate_snapshot_count?: number | null;
  state?: AutoTradeState;
};
