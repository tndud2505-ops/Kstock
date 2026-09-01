export type PublicParameterDefaults = {
  schema_version: number;
  profile_id: string;
  config_fingerprint: string;
  mode: "research_default" | string;
  selection: {
    requested_profile_id: string;
    effective_profile_id: string;
    shortterm_profile_fingerprint?: string;
    evidence_fingerprint?: string | null;
    weekly_search_date?: string;
    status:
      | "validated_runtime_profile_automatically_applied"
      | "checked_in_fallback_automatically_applied";
    fallback_profile_id: string;
    source: string;
  };
  shortterm: {
    score: {
      rs: {
        model_version: string;
        comparison_model_version: string;
        customizable: false;
        industry_formula: {
          return_20d_rank_weight: number;
          return_60d_rank_weight: number;
          breadth_20d_rank_weight: number;
        };
        stock_formula: {
          return_20d_rank_weight: number;
          return_60d_rank_weight: number;
          relative_volume_weight: number;
          relative_volume_ideal: number;
        };
        final_formula: { industry_weight: number; stock_weight: number };
        legacy_read_only: {
          gap_weight: number;
          similarity_weight: number;
          score_max: number;
        };
        gap_weight?: number;
        similarity_weight?: number;
        score_max?: number;
      };
      outer: {
        rs: number;
        pattern: number;
        quality: number;
      };
      quality: {
        component_weights: {
          atr: number;
          gap20: number;
          gap60: number;
          volume: number;
        };
      };
      anomaly_max_penalty: number;
    };
    trade: {
      minimum_total_score: number;
      minimum_risk_reward: number;
      wait_now_tolerance_pct: number;
      maximum_positions: number;
      maximum_new_buys_per_day: number;
      maximum_new_buys_per_cycle: number;
    };
    deployment: {
      target_exposure_ratio: number;
      share_ratio: number;
      ramp_sessions: number;
      daily_hard_buy_ratio: number;
      rolling_20_buy_ratio: number;
    };
  };
  longterm: {
    score: {
      industry_turnaround_weight: number;
      stock_recovery_weight: number;
      liquidity_stability_weight: number;
    };
    trade: Record<string, number>;
    deployment: {
      target_exposure_ratio: number;
      share_ratio: number;
      ramp_sessions: number;
    };
  };
  anomaly: {
    risk_scoring_version: string;
    max_penalty: number;
    score_parameters?: {
      short_today_weight: number;
      short_5d_weight: number;
      short_flow_weight: number;
      risk_range_scale: number;
    };
    public_fields: string[];
  };
  public_scope: {
    account_values_included: false;
    live_order_controls_included: false;
  };
};
