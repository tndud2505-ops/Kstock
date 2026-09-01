import type { PublicQualityDetailWeights, PublicUserScorePreset, PublicUserScoreWeights } from "./publicSignals";

export type PublicSimulationOption = {
  key: string;
  label: string;
};

export type PublicSimulationEquityPoint = {
  date: string;
  daily_return_pct: number;
  cumulative_return_pct: number;
  open_position_count: number;
};

export type PublicSimulationTradeRow = {
  model: string;
  code: string;
  name: string;
  group_key: string;
  setup: string;
  signal_date: string;
  entry_date: string;
  exit_date: string;
  entry_price: number;
  exit_price: number;
  return_pct: number;
  hold_days: number;
  exit_reason: string;
  entry_score: number;
};

export type PublicSimulationModelSummary = {
  cumulative_return_pct: number;
  max_drawdown_pct: number;
  win_rate_pct: number;
  average_trade_return_pct: number;
  median_hold_days: number;
  trade_count: number;
  equity_curve: PublicSimulationEquityPoint[];
  trade_rows: PublicSimulationTradeRow[];
};

export type PublicRsScoreParameters = {
  gap_weight: number;
  similarity_weight: number;
  score_max: number;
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
  short_ratio_risk_start_pct: number;
  short_ratio_risk_full_pct: number;
  loan_change_risk_start_pct: number;
  loan_change_risk_full_pct: number;
  loan_requires_short_confirmation: true;
  net_short_balance_enabled: false;
};

export type PublicShorttermSimulationSummary = {
  filters: {
    window: string;
    industry: string;
    symbol_codes?: string[];
    top_n: number;
    min_total_score: number;
    start_date: string;
    end_date: string;
    available_start_date: string;
    available_end_date: string;
    date_options: string[];
    score_preset: PublicUserScorePreset;
    score_weights: PublicUserScoreWeights;
    quality_weights: PublicQualityDetailWeights;
    rs_score_parameters: PublicRsScoreParameters;
    anomaly_risk_weights: PublicAnomalyRiskWeights;
    anomaly_score_parameters: PublicAnomalyScoreParameters;
    window_options: PublicSimulationOption[];
    industry_options: PublicSimulationOption[];
    symbol_options?: PublicSimulationOption[];
    top_n_min: number;
    top_n_max: number;
    min_total_score_min: number;
    min_total_score_max: number;
  };
  coverage: {
    source_symbols: number;
    simulated_symbols: number;
    excluded_symbols?: number;
    recommendation_episodes: number;
    completed_trades: number;
    replay_rows?: number;
    rs_component_rows?: number;
    rs_component_coverage_ratio?: number;
    anomaly_history_rows?: number;
  };
  models: {
    recommendation_lifecycle: PublicSimulationModelSummary;
    recommendation_plan_guard: PublicSimulationModelSummary;
  };
  trade_rows: PublicSimulationTradeRow[];
  methodology: {
    entry_rule: string;
    exit_rule: string;
    reentry_rule: string;
    portfolio_rule: string;
    price_basis: string;
    fees_slippage_included: boolean;
    selection_mode?: string;
    membership_mode?: string;
    anomaly_history_mode?: string;
    window_label?: string;
    research_note?: string;
    anomaly_research_note?: string;
  };
  meta?: {
    snapshot_scanned_at?: string | null;
    static_fallback?: boolean;
    static_fallback_limited?: boolean;
    static_replay?: boolean;
    static_replay_schema_version?: number;
    simulation_filter_version?: number;
    raw_row_count?: number;
    raw_bullish_count?: number;
    included_row_count?: number;
    included_bullish_count?: number;
    excluded_row_count?: number;
    excluded_bullish_count?: number;
    base_id?: string;
    simulation_logic_version?: string;
    rs_scoring_version?: string;
    universe_id?: string;
    universe_count?: number;
    membership_fingerprint?: string;
    membership_mode?: string;
    selection_mode?: string;
    signal_price_cutoff?: string;
    execution_price_basis?: string;
    anomaly_history_mode?: string;
    anomaly_scoring_version?: string;
    anomaly_history_row_count?: number;
    replay_row_count?: number;
    rs_component_row_count?: number;
    rs_component_coverage_ratio?: number;
  };
};

export type PublicCandidateWeightPolicy = {
  schema_version: 2;
  policy_id: string;
  window: "3m";
  generated_at: string;
  session_date: string;
  display_performance_window: "1m";
  research_only: true;
  live_authority: false;
  candidate_score_source: "public_3m_research_replay";
  selection_objective: string;
  selected_weights: {
    rs: number;
    pattern: number;
    quality: number;
  };
  selected_metrics: {
    cumulative_return_pct: number;
    max_drawdown_pct: number;
    average_trade_return_pct: number;
    win_rate_pct: number;
    trade_count: number;
  };
  evaluated_count: number;
  promotion_eligible: false;
  evidence_status: "needs_evidence";
  limitations: {
    point_in_time_membership_included: false;
    fees_slippage_included: false;
    historical_anomaly_scoring_included: false;
  };
  meta: {
    base_id: string;
    membership_fingerprint: string;
    universe_count: number;
    snapshot_scanned_at?: string;
  };
};

export type PublicSimulationQuery = {
  window?: string;
  industry?: string;
  symbol_codes?: string[];
  top_n?: number;
  min_total_score?: number;
  start_date?: string;
  end_date?: string;
  score_preset?: PublicUserScorePreset;
  score_weights?: Partial<PublicUserScoreWeights>;
  quality_weights?: Partial<PublicQualityDetailWeights>;
  rs_score_parameters?: Partial<PublicRsScoreParameters>;
  anomaly_risk_weights?: Partial<PublicAnomalyRiskWeights>;
  anomaly_score_parameters?: PublicAnomalyScoreParameters;
};

export type PublicSimulationReplayRow = {
  date: string;
  close: number;
  open: number;
  high: number;
  low: number;
  trade_setup: string;
  trade_side: string;
  total_score: number;
  pattern_score: number;
  rs_score: number | null;
  rs_gap: number | null;
  similarity: number | null;
  quality_score: number | null;
  gap20: number | null;
  gap60: number | null;
  atr: number | null;
  vol_ratio: number | null;
  stop_loss: number | null;
  target_1: number | null;
  rs_model_version?: string | null;
  candidate_rs_model_version?: string | null;
  legacy_rs_score?: number | null;
  candidate_rs_score?: number | null;
  rs_industry_key?: string | null;
  industry_momentum_score?: number | null;
  stock_leadership_score?: number | null;
  industry_return_20d?: number | null;
  industry_return_60d?: number | null;
  stock_return_20d?: number | null;
  stock_return_60d?: number | null;
  industry_breadth_20d?: number | null;
  volume_confirmation_score?: number | null;
  leader_confidence?: number | null;
};

export type PublicSimulationSymbolMeta = {
  code: string;
  name: string;
  group_key: string;
  rs_industry_key?: string;
  rs_score: number;
};

export type PublicShorttermSimulationBase = {
  schema_version: 5 | 6;
  base_id: string;
  max_window: string;
  symbol_meta: PublicSimulationSymbolMeta[];
  replays: Array<{
    code: string;
    name: string;
    rows: PublicSimulationReplayRow[];
  }>;
  anomaly_history?: Array<{
    code: string;
    rows: Array<{
      date: string;
      short_trade_ratio: number | null;
      short_trade_ratio_5d: number | null;
      short_trade_ratio_20d: number | null;
      net_short_balance_ratio: number | null;
      net_short_balance_change_5d_pct: number | null;
      net_short_as_of_date: string | null;
      loan_change_5d_pct: number | null;
      availability_status: string;
    }>;
  }>;
  meta: {
    snapshot_scanned_at: string | null;
    simulation_filter_version: number;
    raw_row_count: number;
    raw_bullish_count: number;
    included_row_count: number;
    included_bullish_count: number;
    excluded_row_count: number;
    excluded_bullish_count: number;
    base_id?: string;
    simulation_logic_version?: string;
    rs_scoring_version?: string;
    candidate_rs_scoring_version?: string;
    formula_fingerprint?: string;
    taxonomy_fingerprint?: string;
    universe_id?: string;
    universe_count?: number;
    membership_fingerprint?: string;
    membership_mode?: string;
    selection_mode?: string;
    signal_price_cutoff?: string;
    execution_price_basis?: string;
    anomaly_history_mode?: string;
    anomaly_scoring_version?: string;
    anomaly_history_row_count?: number;
    replay_row_count?: number;
    rs_component_row_count?: number;
    rs_component_coverage_ratio?: number;
    anomaly_snapshot_id?: string;
    anomaly_snapshot_universe_fingerprint?: string;
    anomaly_snapshot_artifact_fingerprint?: string;
  };
};
