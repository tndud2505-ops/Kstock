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
  box_upper?: number | null;
  box_lower?: number | null;
  foreign_avg?: Record<string, number | null> | number | null;
  foreign_avg_source?: string | null;
  candles?: PublicStockCandle[];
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

export type PublicStockDetail = {
  code: string;
  name: string;
  group_key?: string | null;
  signal_state?: string | null;
  ma_status?: string | null;
  pattern_name?: string | null;
  total_score?: number | null;
  rs_score?: number | null;
  quality_score?: number | null;
  short_sale_risk_score?: number | null;
  loan_risk_score?: number | null;
  anomaly_risk_penalty?: number | null;
  anomaly_risk_flags?: string[];
  short_trade_ratio?: number | null;
  loan_change_5d_pct?: number | null;
  anomaly_as_of_date?: string | null;
  anomaly_risk_scoring_version?: string | null;
  gap20?: number | null;
  gap60?: number | null;
  atr?: number | null;
  box_width_pct?: number | null;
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
