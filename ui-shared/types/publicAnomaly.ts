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
  short_trade_value_krw?: number | null;
  short_trade_value_ratio?: number | null;
  /** Public display observation; never an input to the stored risk calculation. */
  observed_short_trade_value_ratio_pct?: number | null;
  short_trade_value_40d_avg_krw?: number | null;
  short_trade_value_40d_multiple?: number | null;
  short_avg_price_krw?: number | null;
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
  short_trade_value_krw?: number | null;
  short_trade_value_ratio?: number | null;
  /** Public display observation; never an input to the stored risk calculation. */
  observed_short_trade_value_ratio_pct?: number | null;
  short_trade_value_40d_avg_krw?: number | null;
  short_trade_value_40d_multiple?: number | null;
  short_avg_price_krw?: number | null;
  net_short_balance_ratio: number | null;
  net_short_balance_change_5d_pct: number | null;
  net_short_component_status: string;
  short_overheat_component_status?: "observed" | "missing" | "not_collected" | null;
  short_overheat_designated?: boolean | null;
  short_overheat_restriction_start_date?: string | null;
  short_overheat_restriction_end_date?: string | null;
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

export type PublicAnomalyRiskWeights = {
  max_penalty: number;
};

export type PublicAnomalyScoreParameters = {
  short_window_weights: {
    short_today: number;
    short_5d: number;
    short_20d: number;
  };
  composite_weights: {
    short_flow: number;
    loan_balance: number;
  };
  short_evidence_weights?: {
    volume_ratio_flow: number;
    trade_value_ratio: number;
    trade_value_spike: number;
  };
  short_ratio_risk_start_pct: number;
  short_ratio_risk_full_pct: number;
  short_value_ratio_risk_start_pct?: number;
  short_value_ratio_risk_full_pct?: number;
  short_value_multiple_risk_start?: number;
  short_value_multiple_risk_full?: number;
  loan_change_risk_start_pct: number;
  loan_change_risk_full_pct: number;
  loan_requires_short_confirmation: true;
  net_short_balance_enabled: false;
};
