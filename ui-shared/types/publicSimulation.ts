export type PublicSimulationPeriodFilter = {
  key: string;
  label: string;
  bars: number;
};

export type PublicSimulationPresetFilter = {
  key: string;
  label: string;
  min_total_score: number;
};

export type PublicSimulationTrendPoint = {
  day: number;
  average_return_pct: number;
  sample_count: number;
};

export type PublicSimulationActualSetupRow = {
  setup: string;
  recommendation_count: number;
  average_return_pct: number;
  positive_rate_pct: number;
  max_drawdown_pct: number;
};

export type PublicSimulationReplaySetupRow = {
  setup: string;
  total_trades: number;
  win_count: number;
  average_r: number;
  max_loss_r: number;
};

export type PublicSimulationActualPeriodSummary = {
  bars: number;
  recommendation_count: number;
  average_return_pct: number;
  positive_rate_pct: number;
  max_drawdown_pct: number;
  trend: PublicSimulationTrendPoint[];
  setup_rows: PublicSimulationActualSetupRow[];
};

export type PublicSimulationReplayPeriodSummary = {
  bars: number;
  total_signals: number;
  total_trades: number;
  win_rate_pct: number;
  average_r: number;
  max_loss_r: number;
  setup_rows: PublicSimulationReplaySetupRow[];
};

export type PublicSimulationActualPresetSummary = {
  label: string;
  min_total_score: number;
  by_period: Record<string, PublicSimulationActualPeriodSummary>;
};

export type PublicSimulationReplayPresetSummary = {
  label: string;
  min_total_score: number;
  by_period: Record<string, PublicSimulationReplayPeriodSummary>;
};

export type PublicShorttermSimulationSummary = {
  filters: {
    periods: PublicSimulationPeriodFilter[];
    presets: PublicSimulationPresetFilter[];
  };
  meta: {
    bullish_snapshot_count: number;
    source_code_count: number;
    snapshot_scanned_at?: string | null;
  };
  actual_outcomes: {
    by_preset: Record<string, PublicSimulationActualPresetSummary>;
  };
  rule_replay: {
    by_preset: Record<string, PublicSimulationReplayPresetSummary>;
  };
  disclosure: {
    rule_replay_research_only: boolean;
    message: string;
  };
};
