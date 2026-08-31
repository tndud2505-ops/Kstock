export type SignalState = "BULLISH_CANDIDATE" | "BEARISH_WATCH" | "BREAKDOWN" | "NEUTRAL";

export type TradePlan = {
  trade_side: string;
  trade_setup: string;
  entry_min: number | null;
  entry_max: number | null;
  stop_loss: number | null;
  target_1: number | null;
  target_2: number | null;
  risk_reward_1: number | null;
  risk_reward_2: number | null;
  suggested_position_pct: number | null;
  execution_status: string;
  execution_reason: string;
  warning_text: string;
};

export type SignalRow = {
  rank?: number;
  code: string;
  name: string;
  group_key?: string;
  group?: string;
  signal_state: SignalState;
  ma_status?: string;
  pattern_name?: string;
  pattern?: string;
  pattern_score?: number;
  bullish_score?: number;
  bearish_score?: number;
  breakdown_score?: number;
  rs_score?: number;
  rs_gap?: number;
  rs_value?: number;
  leader_code?: string | null;
  leader_name?: string | null;
  leader_rs_value?: number | null;
  is_laggard_candidate?: boolean;
  quality_score?: number;
  total_score?: number;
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
  similarity?: number;
  gap20?: number;
  gap60?: number;
  atr?: number;
  pullback20?: number;
  rebound20?: number;
  vol_ratio?: number;
  reason?: string;
  signal_reasons?: string[];
  risk_reasons?: string[];
  action_hint?: string;
  scanned_at?: string | null;
  warnings?: string;
  ma5?: number;
  ma20?: number;
  ma60?: number;
  ma120?: number;
  gap5?: number;
  slope5?: number;
  slope20?: number;
  slope60?: number;
  box_upper?: number;
  box_lower?: number;
  box_width_pct?: number;
  breakout_proximity_pct?: number;
  days_since_bullish_alignment?: number | null;
  days_since_ma5_cross_ma20?: number | null;
  days_since_ma20_cross_ma60?: number | null;
  days_since_ma5_cross_down_ma20?: number | null;
  days_since_ma20_cross_down_ma60?: number | null;
  days_since_price_cross_above_ma5?: number | null;
  days_since_price_cross_above_ma20?: number | null;
  days_since_price_cross_below_ma5?: number | null;
  days_since_price_cross_below_ma20?: number | null;
  recent_large_drop_pct_20d?: number | null;
  recent_large_drop_pct_60d?: number | null;
  trade_plan?: TradePlan;
};

export type SnapshotMeta = {
  scanned_at: string | null;
  total_scanned: number;
  signal_counts: Partial<Record<SignalState, number>>;
  universe_total?: number;
  universe_updated_at?: string | null;
  snapshot_updated_at?: string | null;
  snapshot_is_stale?: boolean;
  snapshot_stale_delta_minutes?: number | null;
  snapshot_stale_guard_active?: boolean;
  membership_fingerprint?: string | null;
  universe_fingerprint?: string | null;
  weights?: {
    rs: number;
    pattern: number;
    quality: number;
  };
  schema_version?: number;
};

export type FilterPreset = {
  patterns: string[];
  ma_states?: string[];
  min_pattern_score: number;
  min_rs_score: number;
  min_similarity: number;
  group_keys?: string[];
  gap20_min: number | null;
  gap20_max: number | null;
  atr_max: number | null;
  gap60_min?: number | null;
  gap60_max?: number | null;
  pullback20_min?: number | null;
  pullback20_max?: number | null;
  rebound20_min?: number | null;
  rebound20_max?: number | null;
  vol_ratio_min?: number | null;
  vol_ratio_max?: number | null;
  recent_ma_event?: string | null;
  recent_drop_recovery_event?: string | null;
  comparison_rules?: ComparisonRuleState[];
};

export type FilterOption = {
  value: string;
  label: string;
};

export type NumericOption = {
  value: number | null;
  label: string;
};

export type ComparisonRuleState = {
  enabled?: boolean;
  left: string;
  operator: string;
  right_mode: "field" | "value";
  right: string;
  value: number | null;
  within_days: number | null;
};

export type FilterMeta = {
  group_keys: string[];
  pattern_names: string[];
  signal_states: SignalState[];
  sort_options: Array<{ value: string; label: string }>;
  ma_state_options: FilterOption[];
  recent_ma_event_options: FilterOption[];
  recent_drop_event_options: FilterOption[];
  rule_field_options: FilterOption[];
  rule_operator_options: FilterOption[];
  within_day_options: NumericOption[];
  weight_presets: Record<string, { rs: number; pattern: number; quality: number }>;
  filter_presets: Record<string, FilterPreset>;
};

export type WatchlistItem = {
  code: string;
  name: string;
  added_at: string;
};

export type WatchlistPayload = {
  user_id: string;
  total: number;
  items: WatchlistItem[];
};

export type WatchlistSignalItem = SignalRow & {
  added_at: string;
  in_snapshot?: boolean;
  note?: string;
  last_risk_summary?: string;
  last_event_summary?: string;
  event_direction?: string | null;
  event_severity?: number | null;
  event_signal_level?: string | null;
  event_updated_at?: string | null;
  top_risks?: string[];
  top_catalysts?: string[];
};

export type WatchlistSignalsPayload = {
  user_id: string;
  scanned_at?: string | null;
  total: number;
  items: WatchlistSignalItem[];
};

export type StockEventItem = {
  source?: string | null;
  scope?: string | null;
  title?: string | null;
  summary?: string | null;
  event_type?: string | null;
  direction?: string | null;
  severity?: number | null;
  signal_level?: string | null;
  tag?: string | null;
  published_at?: string | null;
};

export type WatchlistIssuePayload = {
  code: string;
  name: string;
  last_updated_at?: string | null;
  last_event_summary?: string;
  event_direction?: string | null;
  event_severity?: number | null;
  event_signal_level?: string | null;
  direct_events?: StockEventItem[];
  sector_events?: StockEventItem[];
  macro_events?: StockEventItem[];
  top_risks?: string[];
  top_catalysts?: string[];
  total_events?: number | null;
};

export type WatchlistIssueItem = {
  code: string;
  name: string;
  added_at: string;
  issue: WatchlistIssuePayload;
};

export type WatchlistIssuesPayload = {
  user_id: string;
  total: number;
  items: WatchlistIssueItem[];
};

export type DashboardPayload = {
  generated_at: string;
  user_id: string;
  snapshot: SnapshotMeta;
  watchlist: {
    total: number;
    items: WatchlistItem[];
  };
  recommendations: {
    bullish: SignalRow[];
    bearish: SignalRow[];
    breakdown: SignalRow[];
  };
  meta: {
    weight_presets: Record<string, { rs: number; pattern: number; quality: number }>;
    filter_presets: string[];
  };
};
