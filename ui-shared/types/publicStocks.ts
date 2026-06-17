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
  gap20?: number | null;
  gap60?: number | null;
  atr?: number | null;
  box_width_pct?: number | null;
  vol_ratio?: number | null;
  action_hint?: string | null;
  reason?: string | null;
  signal_reasons?: string[];
};
