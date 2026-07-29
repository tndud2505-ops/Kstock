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

export type PublicShorttermSimulationSummary = {
  filters: {
    window: string;
    industry: string;
    top_n: number;
    start_date: string;
    end_date: string;
    available_start_date: string;
    available_end_date: string;
    date_options: string[];
    score_preset: PublicUserScorePreset;
    score_weights: PublicUserScoreWeights;
    quality_weights: PublicQualityDetailWeights;
    window_options: PublicSimulationOption[];
    industry_options: PublicSimulationOption[];
    top_n_min: number;
    top_n_max: number;
  };
  coverage: {
    source_symbols: number;
    simulated_symbols: number;
    excluded_symbols?: number;
    recommendation_episodes: number;
    completed_trades: number;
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
  };
};

export type PublicCandidateWeightPolicy = {
  schema_version: 1;
  policy_id: string;
  window: "3m";
  generated_at: string;
  session_date: string;
  display_performance_window: "1m";
  automatic_daily_apply: true;
  candidate_score_source: "operator_approved_auto_3m";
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
  promotion_eligible: boolean;
  operator_override_required: boolean;
  risk_acceptance: string;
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
  top_n?: number;
  start_date?: string;
  end_date?: string;
  score_preset?: PublicUserScorePreset;
  score_weights?: Partial<PublicUserScoreWeights>;
  quality_weights?: Partial<PublicQualityDetailWeights>;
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
  quality_score: number | null;
  gap20: number | null;
  gap60: number | null;
  atr: number | null;
  vol_ratio: number | null;
  stop_loss: number | null;
  target_1: number | null;
};

export type PublicSimulationSymbolMeta = {
  code: string;
  name: string;
  group_key: string;
  rs_score: number;
};

export type PublicShorttermSimulationBase = {
  schema_version: number;
  max_window: string;
  symbol_meta: PublicSimulationSymbolMeta[];
  replays: Array<{
    code: string;
    name: string;
    rows: PublicSimulationReplayRow[];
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
  };
};
