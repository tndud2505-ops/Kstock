export const RS_LEAD_LAG_MODEL_VERSION = "industry_lead_lag_v1" as const;

export type RsLeadLagAnalysisStatus = "ready" | "insufficient_data";

export type RsLeadLagPairStatus =
  | "insufficient_sample"
  | "relationship_unconfirmed"
  | "relationship_departed"
  | "waiting"
  | "reaction_start"
  | "caught_up";

export type RsLeadLagWeightGroup = Record<string, number>;

export type RsLeadLagDefaultWeights = {
  current_strength: {
    return_20d_rank_score: number;
    return_60d_rank_score: number;
    volume_confirmation_score: number;
  };
  historical_lead: {
    relationship_coverage_score: number;
    lag_correlation_score: number;
    direction_asymmetry_score: number;
    mean_car_3d_score: number;
    stability_score: number;
  };
  leader: {
    current_strength_score: number;
    historical_lead_score: number;
  };
  historical_relation: {
    lag_correlation_score: number;
    direction_asymmetry_score: number;
    mean_car_3d_score: number;
    positive_car_ratio_score: number;
    stability_score: number;
  };
  current_response: {
    positive_spread_opportunity_score: number;
    volume_confirmation_score: number;
    short_response_turn_score: number;
  };
  follower: {
    historical_relation_score: number;
    current_response_score: number;
  };
  role_bonus_caps: {
    leader: number;
    follower: number;
    maximum: number;
  };
};

export type RsLeadLagLeaderComponents = {
  return_20d_rank_score: number | null;
  return_60d_rank_score: number | null;
  volume_confirmation_score: number | null;
  relationship_coverage_score: number | null;
  lag_correlation_score: number | null;
  direction_asymmetry_score: number | null;
  mean_car_3d_score: number | null;
  stability_score: number | null;
};

export type RsLeadLagLeader = {
  code: string;
  name: string;
  industry: string;
  current_strength_score: number | null;
  historical_lead_score: number | null;
  leader_score: number | null;
  confirmed_follower_count: number;
  coverage_pct: number | null;
  volume_ratio_5_20: number | null;
  adjusted_return_20d: number | null;
  adjusted_return_60d: number | null;
  is_valid: boolean;
  components: RsLeadLagLeaderComponents | null;
};

export type RsLeadLagPairComponents = {
  lag_correlation_score: number | null;
  direction_asymmetry_score: number | null;
  mean_car_3d_score: number | null;
  positive_car_ratio_score: number | null;
  stability_score: number | null;
  positive_spread_opportunity_score: number | null;
  volume_confirmation_score: number | null;
  short_response_turn_score: number | null;
};

export type RsLeadLagPair = {
  industry: string;
  leader_code: string;
  leader_name: string;
  follower_code: string;
  follower_name: string;
  optimal_lag: number | null;
  lag_correlation: number | null;
  reverse_lag_correlation: number | null;
  same_day_correlation: number | null;
  direction_asymmetry: number | null;
  mean_car_3d: number | null;
  positive_car_ratio: number | null;
  valid_event_count: number;
  sample_count: number;
  spread_20d: number | null;
  spread_zscore: number | null;
  follower_volume_ratio_5_20: number | null;
  stability_score: number | null;
  short_term_response_delta: number | null;
  historical_relation_score: number | null;
  current_response_score: number | null;
  follower_score: number | null;
  relation_confirmed: boolean;
  status: RsLeadLagPairStatus;
  components: RsLeadLagPairComponents | null;
  lag_correlations: Record<string, number | null>;
  reverse_lag_correlations: Record<string, number | null>;
  correlation_60: number | null;
  correlation_120: number | null;
  event_cars_3d: number[];
};

export type RsLeadLagFollower = {
  code: string;
  name: string;
  primary_leader_code?: string | null;
  primary_leader_name?: string | null;
  follower_score?: number | null;
  optimal_lag?: number | null;
  relationship_strength?: number | null;
  status?: RsLeadLagPairStatus;
  alternative_leader_codes?: string[];
  adjusted_return_20d?: number | null;
  adjusted_return_60d?: number | null;
  volume_ratio_5_20?: number | null;
};

export type RsLeadLagIndustrySummary = {
  industry_key: string;
  industry_label: string;
  member_count: number;
  eligible_member_count: number;
  leaders: RsLeadLagLeader[];
  confirmed_follower_count: number;
  industry_return_20d_pct?: number | null;
  industry_return_60d_pct?: number | null;
  breadth_positive_20d_pct?: number | null;
  industry_momentum_score?: number | null;
};

export type RsLeadLagArtifactIdentity = {
  schema_version: number;
  analysis_model_version: typeof RS_LEAD_LAG_MODEL_VERSION;
  status: RsLeadLagAnalysisStatus;
  as_of_date: string;
  source_snapshot_scanned_at: string | null;
  universe_fingerprint: string;
  industry_taxonomy_version: string;
  minimum_industry_size: number;
  formula_fingerprint: string;
};

export type RsLeadLagManifest = RsLeadLagArtifactIdentity & {
  default_weights: RsLeadLagDefaultWeights;
  industries: RsLeadLagIndustrySummary[];
  universe_count: number;
  analysis_universe_fingerprint: string;
  analysis_universe_count: number;
  classification_coverage_ratio: number;
  excluded_symbols: Array<{ code: string; name: string; reason: string }>;
  score_inputs: RsLeadLagScoreInputs;
};

export type RsLeadLagScoreInputs = {
  leaders: RsLeadLagLeader[];
  pairs: RsLeadLagPairScoreInput[];
};

export type RsLeadLagPairScoreInput = Pick<
  RsLeadLagPair,
  | "leader_code"
  | "leader_name"
  | "follower_code"
  | "follower_name"
  | "historical_relation_score"
  | "current_response_score"
  | "follower_score"
  | "relation_confirmed"
  | "status"
  | "components"
>;

export type RsLeadLagEvent = {
  leader_code: string;
  follower_code: string;
  event_date: string;
  leader_adjusted_return: number;
  leader_volume_ratio: number;
  follower_car_3d: number | null;
};

export type RsLeadLagIndustryDetail = RsLeadLagArtifactIdentity & {
  industry_key: string;
  industry_label: string;
  leaders: RsLeadLagLeader[];
  followers: RsLeadLagFollower[];
  pairs: RsLeadLagPair[];
  industry_return_20d_pct?: number | null;
  industry_return_60d_pct?: number | null;
  breadth_positive_20d_pct?: number | null;
  industry_momentum_score?: number | null;
};
