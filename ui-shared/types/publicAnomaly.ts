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
};

export type PublicShortPressureRow = {
  code: string;
  name: string;
  short_trade_qty: number | null;
  short_trade_ratio: number | null;
  volume_ratio?: number | null;
  price_change_5d_pct?: number | null;
  status: string;
  summary_line: string;
};

export type PublicAnomalySummary = {
  snapshot: PublicAnomalySnapshot;
  loan_pressure: PublicLoanPressureRow[];
  short_pressure: PublicShortPressureRow[];
};
