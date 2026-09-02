export type PublicAnomalySnapshot = {
  as_of_date: string;
  collected_at: string;
  source_note: string;
  source: "kiwoom_rest";
  source_api_ids: string[];
  freshness_status: "fresh";
  universe_count: number;
  collected_count: number;
  excluded_count: number;
  calculation_version: string;
};

export type PublicLoanPressureRow = {
  code: string;
  name: string;
  loan_balance: number | null;
  loan_change_5d_pct: number | null;
  loan_repayment_qty?: number | null;
  price_change_5d_pct?: number | null;
  status: string;
  summary_line: string;
  risk_policy_version?: string;
  anomaly_risk_score?: number | null;
  anomaly_risk_coverage_ratio?: number | null;
  anomaly_risk_confidence?: string | null;
  net_short_component_status?: string | null;
};

export type PublicShortPressureRow = {
  code: string;
  name: string;
  short_trade_qty: number | null;
  short_trade_qty_5d?: number | null;
  short_trade_qty_20d?: number | null;
  short_trade_ratio: number | null;
  short_trade_ratio_5d?: number | null;
  short_trade_ratio_20d?: number | null;
  volume_ratio?: number | null;
  price_change_5d_pct?: number | null;
  status: string;
  summary_line: string;
  risk_policy_version?: string;
  anomaly_risk_score?: number | null;
  anomaly_risk_coverage_ratio?: number | null;
  anomaly_risk_confidence?: string | null;
  net_short_component_status?: string | null;
};

export type PublicAnomalyRiskRow = {
  code: string;
  name: string;
  anomaly_risk_score: number | null;
  anomaly_risk_coverage_ratio: number | null;
  anomaly_risk_confidence: string | null;
  short_component_status?: string | null;
  short_trade_ratio: number | null;
  short_trade_ratio_5d: number | null;
  short_trade_ratio_20d: number | null;
  short_trade_qty?: number | null;
  short_trade_qty_5d?: number | null;
  short_trade_qty_20d?: number | null;
  net_short_balance_ratio: number | null;
  net_short_balance_change_5d_pct: number | null;
  net_short_component_status: string;
  loan_component_status?: string | null;
  loan_balance?: number | null;
  loan_change_5d_pct: number | null;
  risk_policy_version: string;
  status: string;
  summary_line?: string;
};

export type PublicAnomalySummary = {
  snapshot: PublicAnomalySnapshot;
  loan_pressure: PublicLoanPressureRow[];
  short_pressure: PublicShortPressureRow[];
  risk_pressure?: PublicAnomalyRiskRow[];
};
