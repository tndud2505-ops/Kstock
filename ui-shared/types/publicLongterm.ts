export type PublicLongTermCandidate = {
  code: string;
  name: string;
  group_key?: string | null;
  rank?: number | null;
  longterm_score: number | null;
  review_bucket?: string | null;
  score_state?: string | null;
  watch_reason?: string | null;
  research_note?: string | null;
  recommendation_group?: string | null;
  industry?: string | null;
  sub_industry?: string | null;
  linked_themes?: string[];
  return_5d_pct?: number | null;
  return_1m_pct?: number | null;
  return_3m_pct?: number | null;
  return_6m_pct?: number | null;
  return_12m_pct?: number | null;
  industry_turnaround_score?: number | null;
  stock_recovery_score?: number | null;
  liquidity_risk_score?: number | null;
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
  loan_component_status?: string | null;
  anomaly_as_of_date?: string | null;
  anomaly_risk_scoring_version?: string | null;
  atr?: number | null;
  atr_definition?: string | null;
  vol_ratio?: number | null;
  avg_volume_20?: number | null;
  avg_trading_value_20?: number | null;
  above_ma120?: boolean | null;
  volatility_60d_pct?: number | null;
  max_drawdown_6m_pct?: number | null;
  data_quality?: string | null;
  risk_flags?: string[];
  score_entry_blockers?: string[];
  industry_excess_return_5d_pct?: number | null;
  industry_excess_return_1m_pct?: number | null;
  industry_excess_return_3m_pct?: number | null;
  industry_excess_return_6m_pct?: number | null;
  industry_excess_return_12m_pct?: number | null;
  industry_relative_rank?: number | null;
  industry_relative_percentile?: number | null;
  industry_persistence_3m_score?: number | null;
  industry_persistence_3m_label?: string | null;
};

export type PublicLongTermTheme = {
  theme_id: string;
  theme_name?: string | null;
  candidate_count?: number | null;
  status?: string | null;
  reason?: string | null;
  watch_only?: boolean | null;
  last_updated_at?: string | null;
};

export type PublicLongTermBoard = {
  candidates?: PublicLongTermCandidate[];
  themes?: PublicLongTermTheme[];
  snapshot_scanned_at?: string | null;
  updated_at?: string | null;
  research_only?: boolean;
  autotrade_eligible?: boolean;
  freshness_status?: string | null;
  strategy_scope?: string | null;
};

export type PublicLongTermIndustry = {
  industry: string;
  group_key?: string | null;
  candidate_count: number;
  sub_industries: string[];
  raw_industries?: string[];
  raw_sub_industries?: string[];
  industry_turnaround_score?: number | null;
  avg_return_5d_pct?: number | null;
  avg_return_1m_pct?: number | null;
  avg_return_3m_pct?: number | null;
  avg_return_6m_pct?: number | null;
  avg_return_12m_pct?: number | null;
  baseline_return_5d_pct?: number | null;
  baseline_return_1m_pct?: number | null;
  baseline_return_3m_pct?: number | null;
  baseline_return_6m_pct?: number | null;
  baseline_return_12m_pct?: number | null;
  excess_return_5d_pct?: number | null;
  excess_return_1m_pct?: number | null;
  excess_return_3m_pct?: number | null;
  excess_return_6m_pct?: number | null;
  excess_return_12m_pct?: number | null;
  persistence_3m_score?: number | null;
  persistence_3m_label?: string | null;
  leader_count?: number | null;
  leader_ratio?: number | null;
};

export type PublicLongTermTaxonomy = PublicLongTermBoard & {
  industries?: PublicLongTermIndustry[];
  news_topics?: string[];
  sector_aliases?: string[];
  industry_keyword_overrides?: string[];
  code_overrides?: string[];
};

export type PublicLongTermThemeSample = {
  code: string;
  name: string;
};

export type PublicLongTermMappedTheme = PublicLongTermTheme & {
  sample_candidates?: PublicLongTermThemeSample[];
  linked_candidate_count?: number | null;
};

export type PublicLongTermThemeMap = Omit<PublicLongTermBoard, "themes"> & {
  themes?: PublicLongTermMappedTheme[];
};

export type PublicLongTermEvidenceCounts = {
  candidates?: number;
  core_review?: number;
  watch_review?: number;
  risk_review?: number;
  data_check?: number;
  score_input_ready?: number;
  official_but_not_ready?: number;
  watch_only?: number;
};

export type PublicLongTermEvidenceGroup = {
  key: string;
  label: string;
  count: number;
};

export type PublicLongTermEvidence = Omit<PublicLongTermBoard, "candidates" | "themes"> & {
  counts?: PublicLongTermEvidenceCounts;
  groups?: PublicLongTermEvidenceGroup[];
};
