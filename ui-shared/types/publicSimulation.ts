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
    window_label?: string;
    research_note?: string;
  };
  meta?: {
    snapshot_scanned_at?: string | null;
    static_fallback?: boolean;
    static_fallback_limited?: boolean;
    raw_row_count?: number;
    raw_bullish_count?: number;
    included_row_count?: number;
    included_bullish_count?: number;
    excluded_row_count?: number;
    excluded_bullish_count?: number;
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
