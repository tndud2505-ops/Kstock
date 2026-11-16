export type PublicLeadLagEvidence = {
  schema_version?: number;
  as_of_date?: string | null;
  leader_code: string;
  follower_code: string;
  optimal_lag?: number | null;
  correlation_lookback?: number | null;
  stability_lookback?: number | null;
  sample_count?: number | null;
  direction_observation_count?: number | null;
  direction_match_count?: number | null;
  lag_correlation?: number | null;
  reverse_lag_correlation?: number | null;
  same_day_correlation?: number | null;
  direction_asymmetry?: number | null;
  lag_correlations?: Record<string, number | null>;
  reverse_lag_correlations?: Record<string, number | null>;
  correlation_60?: number | null;
  correlation_120?: number | null;
  valid_event_count?: number | null;
  positive_event_count?: number | null;
  positive_car_ratio?: number | null;
  mean_car_3d?: number | null;
  event_car_sessions?: number | null;
  relation_confirmed?: boolean;
  leader_role_score?: number | null;
  follower_role_score?: number | null;
};

export type PublicSignalRow = {
  code: string;
  name: string;
  signal_state: string;
  pattern_name: string;
  primary_chart_state?: string | null;
  chart_conditions?: string[];
  pattern_score: number | null;
  bullish_score: number | null;
  bearish_score: number | null;
  breakdown_score: number | null;
  rs_score: number | null;
  lead_lag_score?: number | null;
  chart_type_score?: number | null;
  trend_structure_score?: number | null;
  score_model_version?: string | null;
  slope20?: number | null;
  slope60?: number | null;
  ma20_slope?: number | null;
  ma60_slope?: number | null;
  rs_scoring_version?: string | null;
  lead_lag_status?: string | null;
  lead_lag_days?: number | null;
  lead_lag_evidence?: PublicLeadLagEvidence | null;
  quality_score: number | null;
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
  total_score: number | null;
  similarity?: number | null;
  rs_gap?: number | null;
  rs_value?: number | null;
  leader_code: string | null;
  leader_name: string | null;
  leader_rs_value: number | null;
  is_laggard_candidate?: boolean | null;
  current_price?: number | null;
  ma5?: number | null;
  ma20?: number | null;
  ma60?: number | null;
  gap5?: number | null;
  gap20?: number | null;
  gap60?: number | null;
  ma120?: number | null;
  foreign_avg_5?: number | null;
  foreign_avg_20?: number | null;
  foreign_avg_40?: number | null;
  foreign_avg_method?: string | null;
  atr?: number | null;
  atr_definition?: string | null;
  slope5?: number | null;
  pullback20?: number | null;
  rebound20?: number | null;
  vol_ratio?: number | null;
  box_upper?: number | null;
  box_lower?: number | null;
  box_status?: "observed" | "not_formed" | "insufficient_data" | "unavailable" | null;
  box_width_pct?: number | null;
  breakout_proximity_pct?: number | null;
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
  ma_status?: string | null;
  group_key?: string | null;
  rs_group_key?: string | null;
  reason?: string | null;
  signal_reasons?: string[];
  action_hint?: string | null;
  scanned_at?: string | null;
};

export type PublicFilterOption = {
  value: string;
  label: string;
};

export type PublicSnapshotMeta = {
  scanned_at?: string | null;
  total_scanned?: number | null;
  signal_counts?: Record<string, number>;
  universe_total?: number | null;
  universe_updated_at?: string | null;
  snapshot_updated_at?: string | null;
  snapshot_is_stale?: boolean | null;
  snapshot_stale_delta_minutes?: number | null;
  snapshot_stale_guard_active?: boolean | null;
  weights?: {
    lead_lag: number;
    chart_type: number;
    trend_structure: number;
    quality: number;
  } | null;
};

export type PublicFilterMeta = {
  group_keys?: string[];
  industry_options?: string[];
  pattern_names?: string[];
  primary_chart_states?: string[];
  chart_condition_options?: string[];
  signal_states?: string[];
  sort_options?: PublicFilterOption[];
  weight_presets?: Record<string, unknown>;
  filter_presets?: Record<string, unknown>;
};

export type PublicScannerSnapshot = {
  snapshot?: PublicSnapshotMeta | null;
  filters?: PublicFilterMeta | null;
  rows: PublicSignalRow[];
};

export type PublicUserScorePreset = "default" | "rs_focus" | "chart_focus" | "stability" | "custom";

export type PublicUserScoreWeights = {
  lead_lag: number;
  chart_type: number;
  trend_structure: number;
  quality: number;
};

export type PublicQualityDetailWeights = {
  atr: number;
  vol_ratio: number;
};

export type PublicChartTypeScores = {
  TIGHT_BASE: number;
  BREAKOUT_READY: number;
  EARLY_TURN: number;
  UP_CHANNEL: number;
  WEAK_MIXED: number;
  EXTENDED: number;
  NONE: number;
};

export type PublicUserScoreState = {
  preset: PublicUserScorePreset;
  panelOpen: boolean;
  qualityDetailOpen: boolean;
  customActive: boolean;
  mainWeights: PublicUserScoreWeights;
  qualityWeights: PublicQualityDetailWeights;
  chartTypeScores: PublicChartTypeScores;
};
