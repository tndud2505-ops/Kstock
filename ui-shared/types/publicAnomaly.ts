export type PublicAnomalySnapshot = {
  as_of_date: string;
  collected_at?: string | null;
  source_note?: string | null;
};

export type PublicLoanPressureRow = {
  code: string;
  name: string;
  loan_balance: number | null;
  loan_change_5d_pct: number | null;
  loan_repay_change_5d_pct?: number | null;
  price_change_5d_pct?: number | null;
  status: string;
  summary_line: string;
};

export type PublicShortPressureRow = {
  code: string;
  name: string;
  short_balance_ratio: number | null;
  short_trade_ratio: number | null;
  volume_ratio?: number | null;
  price_change_5d_pct?: number | null;
  status: string;
  summary_line: string;
};

export type PublicAnomalyNewsRow = {
  code: string;
  name: string;
  headline: string;
  published_at?: string | null;
  source?: string | null;
  source_url?: string | null;
  catalyst_tag?: string | null;
};

export type PublicAnomalySummary = {
  snapshot: PublicAnomalySnapshot;
  loan_pressure: PublicLoanPressureRow[];
  short_pressure: PublicShortPressureRow[];
  news: PublicAnomalyNewsRow[];
};
