export type PublicBoxStatus = "observed" | "not_formed" | "insufficient_data" | "unavailable";

export type PublicStockCandle = {
  date: string;
  open?: number | null;
  high?: number | null;
  low?: number | null;
  close?: number | null;
  volume?: number | null;
  ma5?: number | null;
  ma20?: number | null;
  ma60?: number | null;
  ma120?: number | null;
};

export type PublicStockChart = {
  code?: string;
  name?: string;
  period?: number;
  static_fallback?: boolean;
  box_upper?: number | null;
  box_lower?: number | null;
  foreign_avg?: Record<string, number | null> | number | null;
  foreign_avg_source?: string | null;
  foreign_avg_method?: string | null;
  candles?: PublicStockCandle[];
  indicator_history?: PublicStockCandle[];
};

export type PublicStockEventItem = {
  source?: string | null;
  code?: string | null;
  name?: string | null;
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

export type PublicStockEventPayload = {
  code?: string | null;
  name?: string | null;
  last_updated_at?: string | null;
  last_event_summary?: string | null;
  event_direction?: string | null;
  event_severity?: number | null;
  event_signal_level?: string | null;
  direct_events?: PublicStockEventItem[];
  sector_events?: PublicStockEventItem[];
  macro_events?: PublicStockEventItem[];
  top_risks?: string[];
  top_catalysts?: string[];
  total_events?: number | null;
};

export type PublicStockDisclosureItem = {
  receipt_no: string;
  received_at: string;
  category: string;
  title: string;
  source: "OpenDART";
  source_url: string;
};

export type PublicStockDisclosurePayload = {
  code: string;
  name?: string | null;
  updated_at?: string | null;
  disclosures: PublicStockDisclosureItem[];
};

export type PublicStockDetail = {
  code: string;
  name: string;
  group_key?: string | null;
  signal_state?: string | null;
  ma_status?: string | null;
  pattern_name?: string | null;
  primary_chart_state?: string | null;
  chart_conditions?: string[];
  pattern_score?: number | null;
  total_score?: number | null;
  rs_score?: number | null;
  lead_lag_score?: number | null;
  chart_type_score?: number | null;
  trend_structure_score?: number | null;
  score_model_version?: string | null;
  rs_scoring_version?: string | null;
  leader_code?: string | null;
  leader_name?: string | null;
  rs_gap?: number | null;
  similarity?: number | null;
  lead_lag_status?: string | null;
  lead_lag_days?: number | null;
  /** Selected follower pair's R; display provenance only, absent on older payloads. */
  lead_lag_correlation?: number | null;
  quality_score?: number | null;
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
  /** Public display observation; absent on older artifacts, null when unverified. */
  observed_short_trade_value_ratio_pct?: number | null;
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
  short_overheat_component_status?: "observed" | "missing" | "not_collected" | null;
  short_overheat_designated?: boolean | null;
  short_overheat_restriction_start_date?: string | null;
  short_overheat_restriction_end_date?: string | null;
  loan_component_status?: string | null;
  anomaly_as_of_date?: string | null;
  anomaly_risk_scoring_version?: string | null;
  gap20?: number | null;
  gap60?: number | null;
  atr?: number | null;
  atr_definition?: string | null;
  box_width_pct?: number | null;
  box_upper?: number | null;
  box_lower?: number | null;
  box_status?: PublicBoxStatus | null;
  vol_ratio?: number | null;
  action_hint?: string | null;
  reason?: string | null;
  signal_reasons?: string[];
  last_event_summary?: string | null;
  event_direction?: string | null;
  event_severity?: number | null;
  event_signal_level?: string | null;
  event_updated_at?: string | null;
  top_risks?: string[];
  top_catalysts?: string[];
  event_payload?: PublicStockEventPayload | null;
};

export type PublicStockIndustryPerformancePeriod = {
  key: "5d" | "1m" | "3m" | "6m" | "12m";
  label: string;
  stock_return_pct?: number | null;
  industry_return_pct?: number | null;
  market_return_pct?: number | null;
  excess_return_pct?: number | null;
};

export type PublicStockIndustryPerformance = {
  code: string;
  stock_name: string;
  group_key: string;
  industry_label: string;
  sub_industry_label?: string | null;
  candidate_count?: number | null;
  as_of?: string | null;
  periods: PublicStockIndustryPerformancePeriod[];
};
