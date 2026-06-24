export type LongTermSourceTier = "official" | "semi_official" | "government" | "exchange" | "disclosure" | "major_news" | "other";

type IssuerClearTopicBreakdown = Record<string, {
  visible: number;
  exact_code: number;
  alias_match: number;
  still_review: number;
}>;

type IssuerClearFastPathPendingTopicBreakdown = Record<string, {
  exact_code: number;
  alias_match: number;
  total: number;
}>;

export type OfficialSourceReadiness = Record<string, {
  source_name: string;
  topic_key?: string | null;
  enabled: boolean;
  status: string;
  message: string;
}>;

export type LongTermThemeType =
  | "none"
  | "verified_policy"
  | "news_theme"
  | "rumor_theme"
  | "structural_theme"
  | "official_policy_theme"
  | "contract_order_theme"
  | "earnings_revision_theme"
  | "supply_chain_theme"
  | "news_watch_theme"
  | "political_watch_theme"
  | "data_insufficient";

export type LongTermSector = {
  sector: string;
  member_count: number;
  sector_rotation_score: number;
  industry_turnaround_score?: number;
  legacy_momentum_score?: number;
  cycle_phase?: string;
  rs_score: number | null;
  return_5d_pct: number | null;
  return_1m_pct: number | null;
  return_3m_pct: number | null;
  return_6m_pct: number | null;
  return_12m_pct: number | null;
  breadth_positive_pct: number | null;
  long_ma_above_pct: number | null;
  official_event_count: number;
  news_watch_count: number;
  classification_coverage_pct?: number | null;
  classification_source_counts?: Record<string, number>;
  top_codes: Array<{ code: string; name: string }>;
  data_quality: string;
};

export type LongTermCandidate = {
  strategy_scope: "longterm_research_only";
  research_only: boolean;
  paper_only?: boolean;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  live_trading_approved: boolean;
  rank_eligible?: boolean;
  score_blocked?: boolean;
  score_block_reason?: string;
  score_entry_blockers?: string[];
  score_state?: "score_input_ready" | "official_but_not_ready" | "watch_only" | "data_check" | string;
  rank: number;
  code: string;
  name: string;
  sector: string;
  industry: string;
  sub_industry: string;
  value_chain: string;
  linked_themes: string[];
  theme_types?: string[];
  official_evidence_tier?: string;
  theme_score_context?: {
    score_input_ready: number;
    official_but_not_ready: number;
    watch_only: number;
  };
  official_evidence_count: number;
  watch_evidence_count: number;
  issue_heat_score?: number;
  recent_issue_count_7d?: number;
  official_issue_count_30d?: number;
  independent_source_count_7d?: number;
  longterm_score: number;
  sector_rotation_score: number;
  industry_turnaround_score?: number;
  stock_trend_score: number;
  stock_recovery_score?: number;
  liquidity_risk_score: number;
  official_event_score: number;
  classification_quality_score?: number;
  classification_confidence?: number | null;
  classification_review_reason?: string;
  cycle_phase?: string;
  return_5d_pct?: number | null;
  return_1m_pct?: number | null;
  return_3m_pct: number | null;
  return_6m_pct: number | null;
  return_12m_pct: number | null;
  history_bar_count?: number | null;
  horizon_availability?: Record<string, boolean>;
  close: number | null;
  above_ma120?: boolean | null;
  classification?: {
    sector: string;
    raw_sector?: string | null;
    industry_group?: string;
    theme_tags?: string[];
    source?: string;
    confidence?: number | null;
    is_classified?: boolean;
  };
  rs_score: number | null;
  gap20: number | null;
  gap60: number | null;
  atr: number | null;
  vol_ratio: number | null;
  volatility_60d_pct: number | null;
  max_drawdown_6m_pct: number | null;
  trend_consistency_score: number | null;
  review_bucket: string;
  review_bucket_reason: string;
  risk_flags: string[];
  watch_reason: string;
  research_note: string;
  data_quality: string;
  score_breakdown?: {
    primary_strategy?: string;
    industry_turnaround_weight?: number;
    stock_recovery_weight?: number;
    classification_quality_weight?: number;
    sector_rotation_weight?: number;
    stock_trend_weight?: number;
    liquidity_risk_weight: number;
    official_event_weight: number;
  };
};

export type LongTermEvidence = {
  evidence_id: string;
  claim: string;
  title?: string;
  summary?: string;
  corp_name?: string | null;
  source_name?: string;
  source_url: string;
  source_domain?: string;
  source_tier: LongTermSourceTier | string;
  published_at: string | null;
  affected_sector: string | null;
  affected_industries?: string[];
  affected_sub_industries?: string[];
  affected_themes?: string[];
  affected_codes: string[];
  confidence: number | null;
  score_eligible: boolean;
  source_eligible?: boolean;
  score_input_ready: boolean;
  score_block_reason: string;
  score_input_age_days?: number | null;
  blocked_reasons?: string[];
  stale?: boolean;
  days_old?: number;
  theme_id?: string;
  theme_name?: string;
  theme_type: LongTermThemeType | string;
  news_topic_id?: string;
  news_topic_name?: string;
  matched_aliases?: string[];
  bridge_path?: string[];
  entity_match_method?: string;
  mapping_method?: string | null;
  review_required?: boolean;
  matched_company_aliases?: string[];
  bridge_upgrade_template?: string;
  bridge_upgrade_next_action?: string;
  bridge_seed_target?: string;
  bridge_seed_followup?: string;
  bridge_audit_scope?: string;
  bridge_scope_priority?: string;
  bridge_taxonomy_target?: string;
  bridge_code_rule?: string;
  mapping_audit_status?: string;
  mapping_audited_at?: string | null;
  theme_risk: string;
  watch_reason: string;
  research_note: string;
};

export type LongTermTheme = {
  theme_id: string;
  theme_name: string;
  theme_type: LongTermThemeType | string;
  linked_industries: string[];
  linked_sub_industries: string[];
  linked_value_chains?: string[];
  linked_codes: string[];
  evidence_items: string[];
  official_evidence_count?: number;
  watch_evidence_count?: number;
  blocked_reasons?: string[];
  score_input_ready?: boolean;
  official_but_not_ready?: boolean;
  score_allowed: boolean;
  watch_only: boolean;
  status?: "score_input_ready" | "official_but_not_ready" | "watch_only" | string;
  last_updated_at?: string | null;
  reason: string;
  research_only: boolean;
  paper_only?: boolean;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  live_trading_approved?: boolean;
};

export type LongTermThemesPayload = {
  research_only: boolean;
  paper_only: boolean;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  live_trading_approved: boolean;
  freshness_status?: "fresh" | "research_stale" | "snapshot_stale" | "both_stale" | string;
  requires_refresh_before_interpretation?: boolean;
  research_stale?: boolean;
  snapshot_stale?: boolean;
  themes: LongTermTheme[];
};

export type LongTermTaxonomy = {
  schema_version: number;
  research_only: boolean;
  paper_only: boolean;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  live_trading_approved: boolean;
  freshness_status?: "fresh" | "research_stale" | "snapshot_stale" | "both_stale" | string;
  requires_refresh_before_interpretation?: boolean;
  research_stale?: boolean;
  snapshot_stale?: boolean;
  industries: Array<{
    industry_key?: string;
    industry: string;
    derived?: boolean;
    candidate_count?: number;
    avg_score?: number;
    official_evidence_count?: number;
    watch_evidence_count?: number;
    score_state_counts?: Record<string, number>;
    review_bucket_counts?: Record<string, number>;
    sample_codes?: string[];
    linked_theme_ids: string[];
    sub_industries?: Array<{
      sub_industry_key?: string;
      sub_industry: string;
      derived?: boolean;
      candidate_count?: number;
      avg_score?: number;
      official_evidence_count?: number;
      watch_evidence_count?: number;
      score_state_counts?: Record<string, number>;
      review_bucket_counts?: Record<string, number>;
      sample_codes?: string[];
      linked_theme_ids: string[];
      value_chains?: Array<{
        value_chain_key?: string;
        value_chain: string;
        derived?: boolean;
        theme_ids?: string[];
        codes?: string[];
        candidate_count?: number;
        avg_score?: number;
        official_evidence_count?: number;
        watch_evidence_count?: number;
        score_state_counts?: Record<string, number>;
        review_bucket_counts?: Record<string, number>;
        sample_codes?: string[];
        linked_theme_ids: string[];
      }>;
    }>;
  }>;
  news_topics?: Array<{
    news_topic_id: string;
    news_topic_name: string;
    aliases_ko?: string[];
    aliases_en?: string[];
    mapped_theme_ids?: string[];
    mapped_theme_names?: string[];
    mapped_industries?: string[];
    mapped_sub_industries?: string[];
    mapped_value_chains?: string[];
    candidate_count?: number;
    sample_codes?: string[];
    bridge_path?: string[];
  }>;
};

export type LongTermThemeMap = {
  research_only: boolean;
  paper_only: boolean;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  live_trading_approved: boolean;
  freshness_status?: "fresh" | "research_stale" | "snapshot_stale" | "both_stale" | string;
  requires_refresh_before_interpretation?: boolean;
  research_stale?: boolean;
  snapshot_stale?: boolean;
  themes: Array<{
    theme_id: string;
    theme_name: string;
    theme_type: string;
    linked_industries: string[];
    linked_sub_industries: string[];
    linked_value_chains?: string[];
    linked_codes: string[];
    reference_codes?: string[];
    candidate_codes?: string[];
    candidate_count: number;
    official_evidence_count?: number;
    watch_evidence_count?: number;
    blocked_reason_counts?: Record<string, number>;
    last_updated_at?: string | null;
    reason?: string;
    status: string;
    score_allowed: boolean;
    watch_only: boolean;
  }>;
};

export type LongTermEvidenceBoard = {
  research_only: boolean;
  paper_only: boolean;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  live_trading_approved: boolean;
  freshness_status?: "fresh" | "research_stale" | "snapshot_stale" | "both_stale" | string;
  requires_refresh_before_interpretation?: boolean;
  research_stale?: boolean;
  snapshot_stale?: boolean;
  groups: {
    score_input_ready: LongTermEvidence[];
    official_but_not_ready: LongTermEvidence[];
    watch_only: LongTermEvidence[];
  };
  issue_queue_count?: number;
  counts?: Record<string, number>;
  last_collect_summary?: {
    captured_at?: string | null;
    collector_mode: string;
    collected_count: number;
    classified_count: number;
    issuer_clear_visible_count: number;
    issuer_clear_exact_code_count: number;
    issuer_clear_alias_match_count: number;
    issuer_clear_fast_path_pending_count?: number;
    issuer_clear_fast_path_pending_exact_count?: number;
    issuer_clear_fast_path_pending_alias_count?: number;
    issuer_clear_fast_path_pending_topic_breakdown?: IssuerClearFastPathPendingTopicBreakdown;
    issuer_clear_fast_path_confirmed_count?: number;
    issuer_clear_fast_path_confirmed_exact_count?: number;
    issuer_clear_fast_path_confirmed_alias_count?: number;
    issuer_clear_fast_path_confirmed_topic_breakdown?: IssuerClearFastPathPendingTopicBreakdown;
    issuer_clear_still_review_count: number;
    generic_official_count: number;
    issuer_clear_bridge_rate?: number | null;
    mapping_method_counts?: Record<string, number>;
    source_counts?: Record<string, number>;
    issuer_clear_topic_breakdown?: IssuerClearTopicBreakdown;
    source_readiness?: OfficialSourceReadiness;
  };
  mapping_audit?: LongTermIssueQueue["mapping_audit"];
  mapping_audit_trend_summary?: LongTermIssueQueue["mapping_audit_trend_summary"];
  mapping_audit_action_summary?: LongTermIssueQueue["mapping_audit_action_summary"];
  saved_raw_queue_repair_status?: LongTermIssueQueue["saved_raw_queue_repair_status"];
  saved_evidence_repair_status?: {
    status: string;
    label: string;
    reason: string;
    next_step: string;
    persist_blocker?: string | null;
    official_row_count: number;
    repair_needed_count: number;
    runtime_repaired_count: number;
    missing_topic_count: number;
    missing_bridge_count: number;
    codes_missing_mapping_count: number;
    codes_missing_entity_match_count: number;
  };
};

export type LongTermIssueQueueItem = {
  issue_id: string;
  item_id: string;
  item_kind: "issue" | string;
  title: string;
  claim: string;
  summary?: string;
  corp_name?: string | null;
  source_name?: string;
  source_url?: string;
  source_tier: string;
  collector_mode?: string | null;
  collected_at?: string | null;
  published_at?: string | null;
  code?: string | null;
  theme_id?: string | null;
  theme_name?: string | null;
  news_topic_id?: string | null;
  news_topic_name?: string | null;
  entity_match_method?: string | null;
  source_class?: string | null;
  mapping_tier?: string | null;
  mapping_method?: string | null;
  mapping_confidence?: number | null;
  review_required?: boolean;
  matched_aliases?: string[];
  bridge_path?: string[];
  matched_company_aliases?: string[];
  bridge_audit_scope?: string | null;
  bridge_scope_priority?: string | null;
  mapping_audit_status?: string | null;
  mapping_audited_at?: string | null;
  affected_sector?: string | null;
  affected_industries?: string[];
  affected_sub_industries?: string[];
  affected_themes?: string[];
  affected_codes?: string[];
  reference_codes?: string[];
  review_status: string;
  classification?: Record<string, unknown>;
  seen?: boolean;
  hidden?: boolean;
  created_at?: string;
  updated_at?: string;
  classified_at?: string | null;
  classifier_mode?: string | null;
  classification_rationale?: string | null;
  promoted_at?: string | null;
};

export type LongTermIssueQueue = {
  schema_version: number;
  classifier_status: {
    mode: string;
    automatic_effect: string;
    requires_operator_approval_for_promotion: boolean;
    llm_configured?: boolean;
    model?: string;
    base_url?: string;
  };
  counts?: {
    total: number;
    pending_review: number;
    seen: number;
    hidden: number;
    promoted: number;
    high_confidence?: number;
    exact_or_alias?: number;
    issuer_clear_visible?: number;
    issuer_clear_exact_code?: number;
    issuer_clear_alias_match?: number;
    issuer_clear_still_review?: number;
    generic_official?: number;
  };
  mapping_method_counts?: Record<string, number>;
  last_collect_summary?: {
    captured_at?: string | null;
    collector_mode: string;
    collected_count: number;
    classified_count: number;
    issuer_clear_visible_count: number;
    issuer_clear_exact_code_count: number;
    issuer_clear_alias_match_count: number;
    issuer_clear_fast_path_pending_count?: number;
    issuer_clear_fast_path_pending_exact_count?: number;
    issuer_clear_fast_path_pending_alias_count?: number;
    issuer_clear_fast_path_pending_topic_breakdown?: IssuerClearFastPathPendingTopicBreakdown;
    issuer_clear_still_review_count: number;
    generic_official_count: number;
    issuer_clear_bridge_rate?: number | null;
    mapping_method_counts?: Record<string, number>;
    source_counts?: Record<string, number>;
    issuer_clear_topic_breakdown?: Record<string, {
      visible: number;
      exact_code: number;
      alias_match: number;
      still_review: number;
    }>;
    source_readiness?: OfficialSourceReadiness;
  };
  saved_raw_queue_repair_status?: {
    status: string;
    label: string;
    reason: string;
    next_step: string;
    persist_blocker?: string | null;
    official_row_count: number;
    repair_needed_count: number;
    runtime_repaired_count: number;
    missing_topic_count: number;
    missing_source_class_count: number;
    missing_scope_count?: number;
    missing_taxonomy_target_count?: number;
    codes_missing_mapping_count: number;
    fast_path_review_required_count: number;
  };
  saved_evidence_repair_status?: LongTermEvidenceBoard["saved_evidence_repair_status"];
  mapping_audit?: {
    target_match_rate: number;
    reviewed_count: number;
    unreviewed_count: number;
    confirmed_count: number;
    rejected_count: number;
    needs_taxonomy_update_count: number;
    audited_match_rate?: number | null;
    reviewed_coverage_rate?: number | null;
    issuer_clear_visible_count?: number;
    issuer_clear_exact_code_count?: number;
    issuer_clear_alias_match_count?: number;
    issuer_clear_fast_path_pending_count?: number;
    issuer_clear_fast_path_pending_exact_count?: number;
    issuer_clear_fast_path_pending_alias_count?: number;
    issuer_clear_fast_path_pending_topic_breakdown?: IssuerClearFastPathPendingTopicBreakdown;
    issuer_clear_fast_path_confirmed_count?: number;
    issuer_clear_fast_path_confirmed_exact_count?: number;
    issuer_clear_fast_path_confirmed_alias_count?: number;
    issuer_clear_fast_path_confirmed_topic_breakdown?: IssuerClearFastPathPendingTopicBreakdown;
    issuer_clear_still_review_count?: number;
    generic_official_count?: number;
    issuer_clear_bridge_rate?: number | null;
    issuer_clear_topic_breakdown?: IssuerClearTopicBreakdown;
    latest_snapshot_at?: string | null;
    previous_snapshot_at?: string | null;
    previous_audited_match_rate?: number | null;
    previous_reviewed_coverage_rate?: number | null;
    audited_match_rate_delta?: number | null;
    reviewed_coverage_rate_delta?: number | null;
    confirmed_count_delta?: number;
    rejected_count_delta?: number;
    needs_taxonomy_update_count_delta?: number;
    target_met: boolean;
    method_breakdown: Array<{
      mapping_method: string;
      total_count: number;
      reviewed_count: number;
      confirmed_count: number;
      rejected_count: number;
      needs_taxonomy_update_count: number;
      audited_match_rate?: number | null;
    }>;
    pipeline_breakdown: Array<{
      pipeline_key: string;
      collector_mode: string;
      classifier_mode: string;
      total_count: number;
      reviewed_count: number;
      confirmed_count: number;
      rejected_count: number;
      needs_taxonomy_update_count: number;
      audited_match_rate?: number | null;
    }>;
  };
  mapping_audit_history?: Array<{
    captured_at?: string | null;
    trigger: string;
    total_count: number;
    reviewed_count: number;
    unreviewed_count: number;
    confirmed_count: number;
    rejected_count: number;
    needs_taxonomy_update_count: number;
    audited_match_rate?: number | null;
    reviewed_coverage_rate?: number | null;
    issuer_clear_visible_count?: number;
    issuer_clear_exact_code_count?: number;
    issuer_clear_alias_match_count?: number;
    issuer_clear_fast_path_confirmed_count?: number;
    issuer_clear_fast_path_confirmed_exact_count?: number;
    issuer_clear_fast_path_confirmed_alias_count?: number;
    issuer_clear_fast_path_confirmed_topic_breakdown?: IssuerClearFastPathPendingTopicBreakdown;
    issuer_clear_still_review_count?: number;
    generic_official_count?: number;
    issuer_clear_bridge_rate?: number | null;
    issuer_clear_topic_breakdown?: IssuerClearTopicBreakdown;
    target_met: boolean;
    phase1500_ready_now_count: number;
    phase1500_blocked_taxonomy_count: number;
    phase1500_blocked_daily_cache_count: number;
    phase1500_remaining_gap_after_ready_now: number;
    playbook_combo_key?: string | null;
    playbook_status?: string | null;
    playbook_expected_ready_now_delta_per_week?: number | null;
    playbook_expected_blocked_taxonomy_delta_per_week?: number | null;
    playbook_expected_audited_match_rate_delta_avg?: number | null;
    playbook_combo_pipeline_key?: string | null;
    playbook_pipeline_key?: string | null;
    playbook_expected_pipeline_audited_match_rate?: number | null;
    playbook_expected_pipeline_reviewed_coverage_rate?: number | null;
    playbook_expected_pipeline_rejection_rate?: number | null;
    playbook_expected_pipeline_taxonomy_update_rate?: number | null;
    pipeline_breakdown?: NonNullable<LongTermIssueQueue["mapping_audit"]>["pipeline_breakdown"];
  }>;
  mapping_audit_trend_summary?: {
    checkpoint_count: number;
    first_snapshot_at?: string | null;
    latest_snapshot_at?: string | null;
    target_match_rate: number;
    status: string;
    first: {
      audited_match_rate?: number | null;
      reviewed_coverage_rate?: number | null;
      issuer_clear_visible_count: number;
      issuer_clear_exact_code_count: number;
      issuer_clear_alias_match_count: number;
      issuer_clear_fast_path_confirmed_count?: number;
      issuer_clear_fast_path_confirmed_exact_count?: number;
      issuer_clear_fast_path_confirmed_alias_count?: number;
      issuer_clear_fast_path_confirmed_topic_breakdown?: IssuerClearFastPathPendingTopicBreakdown;
      issuer_clear_still_review_count: number;
      generic_official_count: number;
      issuer_clear_bridge_rate?: number | null;
      issuer_clear_topic_breakdown?: IssuerClearTopicBreakdown;
      phase1500_ready_now_count: number;
      phase1500_blocked_taxonomy_count: number;
      phase1500_blocked_daily_cache_count: number;
      phase1500_remaining_gap_after_ready_now: number;
    };
    latest: {
      audited_match_rate?: number | null;
      reviewed_coverage_rate?: number | null;
      issuer_clear_visible_count: number;
      issuer_clear_exact_code_count: number;
      issuer_clear_alias_match_count: number;
      issuer_clear_fast_path_confirmed_count?: number;
      issuer_clear_fast_path_confirmed_exact_count?: number;
      issuer_clear_fast_path_confirmed_alias_count?: number;
      issuer_clear_fast_path_confirmed_topic_breakdown?: IssuerClearFastPathPendingTopicBreakdown;
      issuer_clear_still_review_count: number;
      generic_official_count: number;
      issuer_clear_bridge_rate?: number | null;
      issuer_clear_topic_breakdown?: IssuerClearTopicBreakdown;
      phase1500_ready_now_count: number;
      phase1500_blocked_taxonomy_count: number;
      phase1500_blocked_daily_cache_count: number;
      phase1500_remaining_gap_after_ready_now: number;
    };
    delta: {
      audited_match_rate?: number | null;
      reviewed_coverage_rate?: number | null;
      issuer_clear_visible_count: number;
      issuer_clear_exact_code_count: number;
      issuer_clear_alias_match_count: number;
      issuer_clear_fast_path_confirmed_count?: number;
      issuer_clear_fast_path_confirmed_exact_count?: number;
      issuer_clear_fast_path_confirmed_alias_count?: number;
      issuer_clear_fast_path_confirmed_topic_breakdown?: IssuerClearFastPathPendingTopicBreakdown;
      issuer_clear_still_review_count: number;
      generic_official_count: number;
      issuer_clear_bridge_rate?: number | null;
      issuer_clear_topic_breakdown?: IssuerClearTopicBreakdown;
      phase1500_ready_now_count: number;
      phase1500_blocked_taxonomy_count: number;
      phase1500_blocked_daily_cache_count: number;
      phase1500_remaining_gap_after_ready_now: number;
    };
  };
  mapping_audit_projection_summary?: {
    checkpoint_count: number;
    audited_gap_to_target?: number | null;
    audited_delta_per_checkpoint?: number | null;
    reviewed_coverage_delta_per_checkpoint?: number | null;
    ready_now_delta_per_checkpoint: number;
    blocked_taxonomy_delta_per_checkpoint: number;
    remaining_gap_delta_per_checkpoint: number;
    estimated_checkpoints_to_match_target?: number | null;
    estimated_checkpoints_to_clear_taxonomy?: number | null;
    estimated_checkpoints_to_close_ready_gap?: number | null;
    match_target_status: string;
    taxonomy_clearance_status: string;
    phase1500_gap_status: string;
  };
  mapping_audit_action_summary?: {
    current_focus: string;
    current_focus_reason: string;
    intake_focus?: string | null;
    intake_focus_label?: string | null;
    intake_reason?: string | null;
    intake_blocker_label?: string | null;
    intake_next_step?: string | null;
    next_workbench_label?: string | null;
    next_workbench_scope?: string | null;
    next_workbench_surface_label?: string | null;
    next_workbench_route?: string | null;
    external_gate_key?: string | null;
    external_gate_status?: string | null;
    external_gate_label?: string | null;
    external_gate_reason?: string | null;
    external_gate_next_step?: string | null;
    lane_statuses?: Array<{
      topic_key: string;
      topic_label: string;
      status: string;
      visible_count: number;
      exact_count: number;
      alias_count: number;
      review_count: number;
      pending_count: number;
      confirmed_count: number;
      source_name?: string | null;
      source_status?: string | null;
      reason?: string | null;
      next_step?: string | null;
    }>;
    fast_path_audit_focus?: {
      topic_key: string;
      pending_count: number;
      exact_count: number;
      alias_count: number;
    } | null;
    fast_path_audit_reason?: string | null;
    best_ready_now_lever?: {
      suggestion_type: string;
      apply_count: number;
      ready_now_delta_sum?: number | null;
    } | null;
    best_taxonomy_reducer?: {
      suggestion_type: string;
      apply_count: number;
      blocked_taxonomy_delta_sum?: number | null;
    } | null;
    best_audited_gain_lever?: {
      suggestion_type: string;
      apply_count: number;
      audited_match_rate_delta_avg?: number | null;
    } | null;
  };
  operator_pipeline_summary?: {
    current_focus: string;
    pipeline_count: number;
    recommended_pipeline_key?: string | null;
    recommended_pipeline_status: string;
    recommended_reason: string;
    best_match_pipeline_key?: string | null;
    most_reviewed_pipeline_key?: string | null;
    highest_review_debt_pipeline_key?: string | null;
    highest_taxonomy_pressure_pipeline_key?: string | null;
    pipelines: Array<{
      pipeline_key: string;
      collector_mode: string;
      classifier_mode: string;
      total_count: number;
      reviewed_count: number;
      unreviewed_count: number;
      confirmed_count: number;
      rejected_count: number;
      needs_taxonomy_update_count: number;
      audited_match_rate?: number | null;
      reviewed_coverage_rate?: number | null;
      rejection_rate?: number | null;
      taxonomy_update_rate?: number | null;
      fit_status: string;
      priority_score: number;
    }>;
  };
  operator_weekly_pipeline_leaderboard?: {
    current_focus: string;
    tracked_week_count: number;
    pipeline_count: number;
    recommended_pipeline_key?: string | null;
    recommended_pipeline_status: string;
    recommended_reason: string;
    best_match_pipeline_key?: string | null;
    highest_coverage_pipeline_key?: string | null;
    highest_review_debt_pipeline_key?: string | null;
    highest_taxonomy_pressure_pipeline_key?: string | null;
    pipelines: Array<{
      pipeline_key: string;
      collector_mode: string;
      classifier_mode: string;
      week_count: number;
      latest_snapshot_at?: string | null;
      avg_total_count: number;
      avg_reviewed_count: number;
      avg_unreviewed_count: number;
      confirmed_count_sum: number;
      rejected_count_sum: number;
      needs_taxonomy_update_count_sum: number;
      avg_audited_match_rate?: number | null;
      reviewed_coverage_rate?: number | null;
      rejection_rate?: number | null;
      taxonomy_update_rate?: number | null;
      fit_status: string;
      priority_score: number;
    }>;
  };
  operator_weekly_pipeline_combo_leaderboard?: {
    current_focus: string;
    tracked_week_count: number;
    pair_count: number;
    recommended_combo_pipeline_key?: string | null;
    recommended_reason: string;
    selection_mode: string;
    selection_reason: string;
    calibration_override_applied: boolean;
    focus_candidate_combo_pipeline_key?: string | null;
    calibration_candidate_combo_pipeline_key?: string | null;
    best_match_combo_pipeline_key?: string | null;
    highest_review_debt_combo_pipeline_key?: string | null;
    highest_taxonomy_pressure_combo_pipeline_key?: string | null;
    best_calibrated_combo_pipeline_key?: string | null;
    worst_calibrated_combo_pipeline_key?: string | null;
    pairs: Array<{
      combo_pipeline_key: string;
      combo_key: string;
      playbook_status?: string | null;
      pipeline_key: string;
      collector_mode: string;
      classifier_mode: string;
      week_count: number;
      latest_snapshot_at?: string | null;
      avg_total_count: number;
      avg_reviewed_count: number;
      avg_unreviewed_count: number;
      confirmed_count_sum: number;
      rejected_count_sum: number;
      needs_taxonomy_update_count_sum: number;
      avg_audited_match_rate?: number | null;
      reviewed_coverage_rate?: number | null;
      rejection_rate?: number | null;
      taxonomy_update_rate?: number | null;
      fit_status: string;
      priority_score: number;
      pair_calibration_status?: string | null;
      pair_calibration_run_count: number;
      pair_calibration_score: number;
      pair_missing_count: number;
      combo_calibration_status?: string | null;
      combo_calibration_score: number;
      effective_calibration_status?: string | null;
      effective_calibration_score: number;
      effective_calibration_source: string;
    }>;
  };
  operator_weekly_pipeline_combo_playbook_summary?: {
    current_focus: string;
    playbook_status: string;
    recommended_combo_pipeline_key?: string | null;
    recommended_reason: string;
    selection_mode: string;
    selection_reason: string;
    calibration_override_applied: boolean;
    focus_candidate_combo_pipeline_key?: string | null;
    calibration_candidate_combo_pipeline_key?: string | null;
    calibration_status?: string | null;
    calibration_score: number;
    calibration_note: string;
    target_combo_key?: string | null;
    target_suggestion_type?: string | null;
    target_batch_key?: string | null;
    target_pipeline_key?: string | null;
    target_collector_mode?: string | null;
    target_classifier_mode?: string | null;
    expected_ready_now_delta_per_week?: number | null;
    expected_blocked_taxonomy_delta_per_week?: number | null;
    expected_audited_match_rate_delta_avg?: number | null;
    expected_pipeline_audited_match_rate?: number | null;
    expected_pipeline_reviewed_coverage_rate?: number | null;
    expected_pipeline_rejection_rate?: number | null;
    expected_pipeline_taxonomy_update_rate?: number | null;
    expected_pipeline_unreviewed_load?: number | null;
    playbook_steps: string[];
  };
  operator_weekly_pipeline_combo_calibration_rollup?: {
    pair_count: number;
    best_calibrated_combo_pipeline_key?: string | null;
    worst_calibrated_combo_pipeline_key?: string | null;
    pairs: Array<{
      combo_pipeline_key: string;
      pipeline_key?: string | null;
      calibration_run_count: number;
      latest_calibration_status?: string | null;
      latest_comparison_snapshot_at?: string | null;
      pair_missing_count: number;
      aligned_count: number;
      ahead_count: number;
      slow_count: number;
      missed_count: number;
      calibration_score: number;
    }>;
  };
  operator_weekly_pipeline_combo_playbook_calibration_summary?: {
    status: string;
    baseline_snapshot_at?: string | null;
    comparison_snapshot_at?: string | null;
    baseline_combo_key?: string | null;
    baseline_playbook_status?: string | null;
    baseline_combo_pipeline_key?: string | null;
    baseline_pipeline_key?: string | null;
    pair_present_in_comparison: boolean;
    expected_ready_now_delta?: number | null;
    actual_ready_now_delta?: number | null;
    expected_blocked_taxonomy_delta?: number | null;
    actual_blocked_taxonomy_delta?: number | null;
    expected_audited_match_rate_delta?: number | null;
    actual_audited_match_rate_delta?: number | null;
    expected_pipeline_audited_match_rate?: number | null;
    actual_pipeline_audited_match_rate?: number | null;
    expected_pipeline_reviewed_coverage_rate?: number | null;
    actual_pipeline_reviewed_coverage_rate?: number | null;
    expected_pipeline_rejection_rate?: number | null;
    actual_pipeline_rejection_rate?: number | null;
    expected_pipeline_taxonomy_update_rate?: number | null;
    actual_pipeline_taxonomy_update_rate?: number | null;
  };
  operator_workloop_summary?: {
    current_focus: string;
    current_focus_reason: string;
    coordination_status: string;
    coordination_reason: string;
    primary_metric: string;
    primary_suggestion_type?: string | null;
    primary_suggestion_apply_count: number;
    primary_suggestion_effect?: number | null;
    recommended_batch_key: string;
    recommended_batch_count: number;
    recommended_batch_reason: string;
    next_steps: string[];
  };
  operator_weekly_mix_summary?: {
    current_focus: string;
    source_week_key?: string | null;
    source_week_status?: string | null;
    recommended_suggestion_type?: string | null;
    recommended_batch_key?: string | null;
    combo_status: string;
    rationale: string;
    ready_now_delta_sum: number;
    blocked_taxonomy_delta_sum: number;
    audited_match_rate_delta_avg?: number | null;
    activity_count: number;
    mapping_apply_count: number;
    batch_export_count: number;
  };
  last_mapping_apply_impact?: {
    suggestion_type: string;
    target_key: string;
    applied_at: string;
    impact_label: string;
    before: {
      ready_now_count: number;
      blocked_taxonomy_count: number;
      blocked_daily_cache_count: number;
      blocked_code_overlap_count: number;
      blocked_codes_without_queue_coverage: number;
      queue_items_touching_blocked_codes: number;
      audited_match_rate?: number | null;
      reviewed_coverage_rate?: number | null;
    };
    after: {
      ready_now_count: number;
      blocked_taxonomy_count: number;
      blocked_daily_cache_count: number;
      blocked_code_overlap_count: number;
      blocked_codes_without_queue_coverage: number;
      queue_items_touching_blocked_codes: number;
      audited_match_rate?: number | null;
      reviewed_coverage_rate?: number | null;
    };
    delta: {
      ready_now_count?: number | null;
      blocked_taxonomy_count?: number | null;
      blocked_daily_cache_count?: number | null;
      blocked_code_overlap_count?: number | null;
      blocked_codes_without_queue_coverage?: number | null;
      queue_items_touching_blocked_codes?: number | null;
      audited_match_rate?: number | null;
      reviewed_coverage_rate?: number | null;
    };
    note?: string;
  };
  mapping_apply_impact_history?: Array<NonNullable<LongTermIssueQueue["last_mapping_apply_impact"]>>;
  mapping_apply_impact_summary?: {
    recent_window_count: number;
    latest_applied_at?: string | null;
    total_ready_now_delta: number;
    total_blocked_taxonomy_delta: number;
    total_blocked_overlap_delta: number;
    total_queue_touch_delta: number;
    by_suggestion_type: Array<{
      suggestion_type: string;
      apply_count: number;
      ready_now_delta_sum: number;
      blocked_taxonomy_delta_sum: number;
      blocked_overlap_delta_sum: number;
      queue_touch_delta_sum: number;
      audited_match_rate_delta_avg?: number | null;
      reviewed_coverage_rate_delta_avg?: number | null;
    }>;
  };
  phase1500_batch_export_history?: Array<{
    batch_key: string;
    row_count: number;
    exported_at?: string | null;
    source?: string | null;
    export_scope?: string | null;
    lane_type?: string | null;
    lane_label?: string | null;
    sample_codes: string[];
    recommended_batch_key?: string | null;
    recommended_batch_count: number;
    snapshot_before_export: {
      ready_now_count: number;
      blocked_taxonomy_count: number;
      blocked_daily_cache_count: number;
      remaining_gap_after_ready_now: number;
      blocked_code_overlap_count: number;
      blocked_codes_without_queue_coverage: number;
      queue_items_touching_blocked_codes: number;
      audited_match_rate?: number | null;
      reviewed_coverage_rate?: number | null;
    };
    lane_snapshot_before_export?: {
      lane_type?: string | null;
      lane_label?: string | null;
      count: number;
      batch_row_count: number;
      remaining_after_batch_count: number;
      review_required_count: number;
      dominant_reason?: string | null;
      dominant_reason_count: number;
      dominant_bridge_method?: string | null;
    } | null;
  }>;
  operator_weekly_scorecard?: {
    recent_week_count: number;
    busiest_week_key?: string | null;
    strongest_ready_week_key?: string | null;
    strongest_taxonomy_week_key?: string | null;
    strongest_match_week_key?: string | null;
    weeks: Array<{
      week_key: string;
      latest_activity_at?: string | null;
      mapping_apply_count: number;
      batch_export_count: number;
      exported_row_count: number;
      ready_now_delta_sum: number;
      blocked_taxonomy_delta_sum: number;
      audited_match_rate_delta_avg?: number | null;
      reviewed_coverage_rate_delta_avg?: number | null;
      top_suggestion_type?: string | null;
      top_batch_key?: string | null;
      status: string;
      activity_count: number;
    }>;
  };
  operator_weekly_combo_leaderboard?: {
    current_focus: string;
    leader_count: number;
    calibration_aware: boolean;
    busiest_combo_key?: string | null;
    strongest_ready_combo_key?: string | null;
    strongest_taxonomy_combo_key?: string | null;
    strongest_match_combo_key?: string | null;
    best_calibrated_combo_key?: string | null;
    worst_calibrated_combo_key?: string | null;
    recommended_combo_key?: string | null;
    recommended_combo_reason: string;
    combos: Array<{
      combo_key: string;
      suggestion_type?: string | null;
      batch_key?: string | null;
      week_count: number;
      latest_activity_at?: string | null;
      mapping_apply_count: number;
      batch_export_count: number;
      exported_row_count: number;
      ready_now_delta_sum: number;
      blocked_taxonomy_delta_sum: number;
      audited_match_rate_delta_avg?: number | null;
      reviewed_coverage_rate_delta_avg?: number | null;
      activity_count: number;
      status: string;
      latest_calibration_status?: string | null;
      calibration_run_count: number;
      aligned_count: number;
      ahead_count: number;
      slow_count: number;
      missed_count: number;
      calibration_score: number;
    }>;
  };
  operator_weekly_playbook_summary?: {
    current_focus: string;
    playbook_status: string;
    recommended_combo_key?: string | null;
    recommended_combo_reason: string;
    calibration_status?: string | null;
    calibration_score: number;
    calibration_note: string;
    target_suggestion_type?: string | null;
    target_batch_key?: string | null;
    target_mapping_apply_count: number;
    target_batch_export_count: number;
    target_exported_row_count: number;
    expected_ready_now_delta_per_week?: number | null;
    expected_blocked_taxonomy_delta_per_week?: number | null;
    expected_audited_match_rate_delta_avg?: number | null;
    playbook_steps: string[];
  };
  operator_weekly_playbook_calibration_summary?: {
    status: string;
    baseline_snapshot_at?: string | null;
    comparison_snapshot_at?: string | null;
    baseline_combo_key?: string | null;
    baseline_playbook_status?: string | null;
    expected_ready_now_delta?: number | null;
    actual_ready_now_delta?: number | null;
    expected_blocked_taxonomy_delta?: number | null;
    actual_blocked_taxonomy_delta?: number | null;
    expected_audited_match_rate_delta?: number | null;
    actual_audited_match_rate_delta?: number | null;
  };
  mapping_improvement_suggestions?: Array<{
    suggestion_type: string;
    target_key: string;
    label: string;
    affected_issue_count: number;
    issue_ids: string[];
    sample_titles: string[];
    sample_codes: string[];
    aliases: string[];
    bridge_path: string[];
    affected_industries?: string[];
    affected_sub_industries?: string[];
    recommended_action: string;
    apply_supported?: boolean;
    proposal_target_file: string;
    proposal_payload: Record<string, unknown>;
  }>;
  items: LongTermIssueQueueItem[];
};

export type LongTermApplyMappingSuggestionResponse = {
  applied: {
    suggestion_type: string;
    target_key: string;
    proposal_target_file: string;
    issue_ids: string[];
    applied_issue_count: number;
    reclassified_count: number;
  };
  impact_summary: NonNullable<LongTermIssueQueue["last_mapping_apply_impact"]>;
  queue: LongTermIssueQueue;
};

export type LongTermIssuePromoteResponse = {
  promoted_count: number;
  queue: LongTermIssueQueue;
  board: LongTermBoard;
};

export type LongTermPortfolioReview = {
  review_mode: "manual_monthly_review_only" | string;
  strategy_scope: "longterm_research_only" | string;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  candidate_count: number;
  top_n: number;
  top_sector: {
    sector: string | null;
    count: number;
    pct: number;
  };
  concentration_warning: boolean;
  top_theme: {
    theme: string | null;
    count: number;
    pct: number;
  };
  top_value_chain: {
    value_chain: string | null;
    count: number;
    pct: number;
  };
  theme_concentration_warning: boolean;
  value_chain_concentration_warning: boolean;
  bucket_counts: Record<string, number>;
  risk_flag_counts: Record<string, number>;
  data_quality_counts: Record<string, number>;
  source_quality: {
    score_eligible: number;
    score_input_ready?: number;
    score_blocked?: number;
    score_block_reason_counts?: Record<string, number>;
    watch_only: number;
  };
  warnings: string[];
  action_items: string[];
};

export type LongTermBenchmarkReadiness = {
  strategy_scope: "longterm_research_only" | string;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  default_benchmark: {
    code: string;
    label: string;
    source: string;
    available: boolean;
  };
  sector_benchmarks: Array<{
    code: string;
    label: string;
    mapped_keys: string[];
    source: string;
    available: boolean;
    relevant: boolean;
  }>;
  sector_total_count: number;
  sector_available_count: number;
  sector_missing_count: number;
  configured_sector_total_count: number;
  configured_sector_available_count: number;
  configured_sector_missing_count: number;
  available_count: number;
  missing_count: number;
  warnings: string[];
};

export type LongTermCaptureReadiness = {
  strategy_scope: "longterm_research_only" | string;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  status: string;
  recommended_action: string;
  label: string;
  tone: "positive" | "warning" | "danger" | "muted" | "info" | string;
  eligible_candidate_count: number;
  minimum_candidate_count_for_gate: number;
  score_input_ready_count: number;
  missing_benchmark_count: number;
  warnings: string[];
};

export type LongTermReviewDeltaCandidate = {
  strategy_scope: "longterm_research_only" | string;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  rank: number | null;
  code: string;
  name: string;
  sector: string;
  industry?: string;
  sub_industry?: string;
  value_chain?: string;
  linked_themes?: string[];
  theme_types?: string[];
  longterm_score: number | null;
  review_bucket: string;
  risk_flags: string[];
};

export type LongTermReviewDelta = {
  schema_version: number;
  strategy_scope: "longterm_research_only" | string;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  baseline_review_id: string | null;
  baseline_review_month: string | null;
  compared_at: string;
  current_candidate_count: number;
  baseline_candidate_count: number;
  changed_candidate_count: number;
  turnover_pct: number;
  new_candidates: LongTermReviewDeltaCandidate[];
  removed_candidates: LongTermReviewDeltaCandidate[];
  score_changes: Array<{
    code: string;
    name: string;
    previous_score: number | null;
    current_score: number | null;
    delta: number | null;
  }>;
  rank_changes: Array<{
    code: string;
    name: string;
    previous_rank: number;
    current_rank: number;
    delta: number;
  }>;
  bucket_changes: Array<{
    code: string;
    name: string;
    previous_bucket: string;
    current_bucket: string;
    direction: string;
  }>;
  warnings: string[];
};

export type LongTermScenarioAllocation = {
  strategy_scope: "longterm_research_only" | string;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  rank: number;
  code: string;
  name: string;
  sector: string;
  review_bucket: string;
  longterm_score: number;
  paper_weight_pct: number;
  risk_flags: string[];
  data_quality: string;
};

export type LongTermScenario = {
  scenario_id: string;
  label: string;
  objective: string;
  rebalance_interval: string;
  paper_only: boolean;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  min_score: number;
  max_positions: number;
  max_sector_weight_pct: number;
  max_single_weight_pct: number;
  estimated_round_trip_cost_bps: number;
  estimated_cost_drag_pct: number | null;
  cost_stress: {
    multiplier: number;
    stress_cost_drag_pct: number | null;
  };
  cost_assumption: {
    turnover_pct: number | null;
    reported_turnover_pct: number | null;
    has_review_baseline: boolean;
    turnover_basis: string;
    round_trip_cost_bps: number;
    limitations: string[];
  };
  eligible_count: number;
  selected_count: number;
  cash_weight_pct: number;
  sector_weights_pct: Record<string, number>;
  excluded_counts: Record<string, number>;
  recent_diagnostic: {
    status: string;
    coverage_pct: number;
    profit_quality_score: number | null;
    avg_return_3m_pct: number | null;
    avg_return_6m_pct: number | null;
    avg_return_12m_pct: number | null;
    net_return_3m_after_cost_pct: number | null;
    net_return_6m_after_cost_pct: number | null;
    net_return_12m_after_cost_pct: number | null;
    stress_net_return_3m_after_cost_pct: number | null;
    stress_net_return_6m_after_cost_pct: number | null;
    stress_net_return_12m_after_cost_pct: number | null;
    win_rate_3m_pct: number | null;
    avg_max_drawdown_6m_pct: number | null;
    avg_volatility_60d_pct: number | null;
    warnings: string[];
  };
  operator_action: {
    action: string;
    label: string;
    tone: "positive" | "warning" | "danger" | "muted" | "info" | string;
    reasons: string[];
    order_enabled: boolean;
    autotrade_eligible: boolean;
  };
  common_risk_notes: string[];
  warnings: string[];
  allocations: LongTermScenarioAllocation[];
};

export type LongTermScenarioReview = {
  schema_version: number;
  strategy_scope: "longterm_research_only" | string;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  paper_only: boolean;
  latest_turnover_pct: number | null;
  cost_model: {
    turnover_basis: string;
    has_review_baseline: boolean;
    limitations: string[];
  };
  global_warnings: string[];
  scenarios: LongTermScenario[];
};

export type LongTermUniverseAudit = {
  schema_version?: number;
  strategy_scope: "longterm_research_only" | string;
  paper_only: boolean;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  universe_policy: string;
  generated_at?: string;
  source_files?: Record<string, string>;
  source_file_status?: Record<string, boolean>;
  daily_cache_min_12m_bars?: number;
  current_universe: {
    count: number;
    group_key_count: number;
    sub_industry_null_count: number;
    taxonomy_alias_coverage_pct: number;
    industry_keyword_override_count?: number;
    sample_industry_keyword_corrections?: Array<{
      code: string;
      name: string;
      raw_group: string;
      industry: string;
      corrected_sector: string;
    }>;
    daily_cache_readiness?: LongTermDailyCacheReadiness;
    group_counts: Record<string, number>;
    missing_group_keys: Record<string, number>;
  };
  all_stocks: {
    raw_count: number;
    listing_type_counts: Record<string, number>;
    common_equity_like_count: number;
  };
  phase_target_1500?: {
    target_count: number;
    current_count: number;
    target_gap: number;
    current_progress_pct: number;
    ready_now_count: number;
    ready_now_fill_count: number;
    ready_now_fill_pct_of_gap: number;
    remaining_gap_after_ready_now: number;
    blocked_taxonomy_count: number;
    blocked_daily_cache_count: number;
    ready_for_daily_cache_count: number;
    remaining_unresolved_taxonomy_count?: number;
    remaining_unresolved_taxonomy_codes?: string[];
    review_required_ready_now_count?: number;
    review_required_daily_cache_count?: number;
    kind_bridge_daily_cache_count?: number;
    heuristic_daily_cache_count?: number;
    daily_cache_block_reason_counts?: Record<string, number>;
    dominant_daily_cache_block_reason?: string | null;
    dominant_daily_cache_block_reason_count?: number;
    daily_cache_bridge_method_counts?: Record<string, number>;
    dominant_daily_cache_bridge_method?: string | null;
    dominant_daily_cache_bridge_count?: number;
    daily_cache_priority_lanes?: Array<{
      lane_type: string;
      lane_label: string;
      group_key?: string | null;
      industry?: string | null;
      sub_industry?: string | null;
      count: number;
      review_required_count: number;
      kind_bridge_count: number;
      heuristic_count: number;
      dominant_reason?: string | null;
      dominant_reason_count: number;
      dominant_bridge_method?: string | null;
      dominant_bridge_count: number;
      sample_codes: string[];
      sample_names: string[];
      batch_key?: string;
      batch_row_count: number;
      remaining_after_batch_count: number;
      batch_rows: Array<{
        code: string;
        name: string;
        group_key?: string;
        industry?: string | null;
        sub_industry?: string | null;
        taxonomy_ready?: boolean;
        taxonomy_resolution_method?: string;
        taxonomy_resolution_source?: string;
        taxonomy_resolution_source_tier?: string;
        taxonomy_resolution_source_url?: string | null;
        taxonomy_resolution_review_required?: boolean;
        bar_count: number;
        reason: string;
        score_entry_blockers?: string[];
        readiness_status?: string;
        next_action?: string;
      }>;
    }>;
    estimated_batches_to_target: number;
    batch_size: number;
    ready_now_batch_count: number;
    taxonomy_review_batch_count: number;
    daily_cache_prep_batch_count: number;
    recommended_batch_key: string;
    recommended_batch_count: number;
    recommended_batch_reason: string;
    ready_now_batch: Array<{
      code: string;
      name: string;
      group_key?: string;
      industry?: string | null;
      sub_industry?: string | null;
      taxonomy_ready?: boolean;
      taxonomy_resolution_method?: string;
      taxonomy_resolution_source?: string;
      taxonomy_resolution_source_tier?: string;
      taxonomy_resolution_source_url?: string | null;
      taxonomy_resolution_review_required?: boolean;
      bar_count: number;
      reason: string;
      score_entry_blockers?: string[];
      readiness_status?: string;
      next_action?: string;
    }>;
    taxonomy_review_batch: Array<{
      code: string;
      name: string;
      group_key?: string;
      industry?: string | null;
      sub_industry?: string | null;
      taxonomy_ready?: boolean;
      taxonomy_resolution_method?: string;
      taxonomy_resolution_source?: string;
      taxonomy_resolution_source_tier?: string;
      taxonomy_resolution_source_url?: string | null;
      taxonomy_resolution_review_required?: boolean;
      bar_count: number;
      reason: string;
      score_entry_blockers?: string[];
      readiness_status?: string;
      next_action?: string;
    }>;
    daily_cache_prep_batch: Array<{
      code: string;
      name: string;
      group_key?: string;
      industry?: string | null;
      sub_industry?: string | null;
      taxonomy_ready?: boolean;
      taxonomy_resolution_method?: string;
      taxonomy_resolution_source?: string;
      taxonomy_resolution_source_tier?: string;
      taxonomy_resolution_source_url?: string | null;
      taxonomy_resolution_review_required?: boolean;
      bar_count: number;
      reason: string;
      score_entry_blockers?: string[];
      readiness_status?: string;
      next_action?: string;
    }>;
    ready_now_sample: Array<{
      code: string;
      name: string;
      group_key?: string;
      industry?: string | null;
      sub_industry?: string | null;
      taxonomy_ready?: boolean;
      taxonomy_resolution_method?: string;
      taxonomy_resolution_source?: string;
      taxonomy_resolution_source_tier?: string;
      taxonomy_resolution_source_url?: string | null;
      taxonomy_resolution_review_required?: boolean;
      bar_count: number;
      reason: string;
      score_entry_blockers?: string[];
      readiness_status?: string;
      next_action?: string;
    }>;
    taxonomy_review_sample: Array<{
      code: string;
      name: string;
      group_key?: string;
      industry?: string | null;
      sub_industry?: string | null;
      taxonomy_ready?: boolean;
      taxonomy_resolution_method?: string;
      taxonomy_resolution_source?: string;
      taxonomy_resolution_source_tier?: string;
      taxonomy_resolution_source_url?: string | null;
      taxonomy_resolution_review_required?: boolean;
      bar_count: number;
      reason: string;
      score_entry_blockers?: string[];
      readiness_status?: string;
      next_action?: string;
    }>;
    daily_cache_prep_sample: Array<{
      code: string;
      name: string;
      group_key?: string;
      industry?: string | null;
      sub_industry?: string | null;
      taxonomy_ready?: boolean;
      taxonomy_resolution_method?: string;
      taxonomy_resolution_source?: string;
      taxonomy_resolution_source_tier?: string;
      taxonomy_resolution_source_url?: string | null;
      taxonomy_resolution_review_required?: boolean;
      bar_count: number;
      reason: string;
      score_entry_blockers?: string[];
      readiness_status?: string;
      next_action?: string;
    }>;
    paper_only: boolean;
    order_enabled: boolean;
    autotrade_eligible: boolean;
  };
  mapping_expansion_linkage?: {
    blocked_taxonomy_count: number;
    queue_total_count: number;
    queue_pending_review_count: number;
    mapping_reviewed_count: number;
    mapping_unreviewed_count: number;
    mapping_confirmed_count: number;
    mapping_rejected_count: number;
    mapping_needs_taxonomy_update_count: number;
    audited_match_rate?: number | null;
    audited_match_rate_delta?: number | null;
    reviewed_coverage_rate?: number | null;
    reviewed_coverage_rate_delta?: number | null;
    latest_snapshot_at?: string | null;
    previous_snapshot_at?: string | null;
    blocked_code_overlap_count: number;
    blocked_code_overlap_pct: number;
    blocked_codes_without_queue_coverage: number;
    queue_items_touching_blocked_codes: number;
    pipeline_breakdown?: NonNullable<LongTermIssueQueue["mapping_audit"]>["pipeline_breakdown"];
    mapping_apply_impact_summary?: LongTermIssueQueue["mapping_apply_impact_summary"];
    mapping_audit_projection_summary?: LongTermIssueQueue["mapping_audit_projection_summary"];
    operator_pipeline_summary?: LongTermIssueQueue["operator_pipeline_summary"];
    operator_weekly_pipeline_leaderboard?: LongTermIssueQueue["operator_weekly_pipeline_leaderboard"];
    operator_weekly_pipeline_combo_leaderboard?: LongTermIssueQueue["operator_weekly_pipeline_combo_leaderboard"];
    operator_weekly_pipeline_combo_playbook_summary?: LongTermIssueQueue["operator_weekly_pipeline_combo_playbook_summary"];
    operator_weekly_pipeline_combo_calibration_rollup?: LongTermIssueQueue["operator_weekly_pipeline_combo_calibration_rollup"];
    operator_weekly_pipeline_combo_playbook_calibration_summary?: LongTermIssueQueue["operator_weekly_pipeline_combo_playbook_calibration_summary"];
    operator_workloop_summary?: LongTermIssueQueue["operator_workloop_summary"];
    operator_weekly_mix_summary?: LongTermIssueQueue["operator_weekly_mix_summary"];
    operator_weekly_scorecard?: LongTermIssueQueue["operator_weekly_scorecard"];
    operator_weekly_combo_leaderboard?: LongTermIssueQueue["operator_weekly_combo_leaderboard"];
    operator_weekly_playbook_summary?: LongTermIssueQueue["operator_weekly_playbook_summary"];
    operator_weekly_playbook_calibration_summary?: LongTermIssueQueue["operator_weekly_playbook_calibration_summary"];
    phase1500_batch_export_summary?: {
      recent_window_count: number;
      last_exported_at?: string | null;
      last_batch_key?: string | null;
      last_lane_label?: string | null;
      since_last_export?: {
        ready_now_count?: number | null;
        blocked_taxonomy_count?: number | null;
        blocked_daily_cache_count?: number | null;
        blocked_code_overlap_count?: number | null;
        blocked_codes_without_queue_coverage?: number | null;
        queue_items_touching_blocked_codes?: number | null;
        audited_match_rate?: number | null;
        reviewed_coverage_rate?: number | null;
        remaining_gap_after_ready_now?: number | null;
      } | null;
      by_batch_key: Array<{
        batch_key: string;
        export_count: number;
        total_rows: number;
        latest_exported_at?: string | null;
        latest_recommended_batch_key?: string | null;
      }>;
      by_lane: Array<{
        lane_key: string;
        lane_type?: string | null;
        lane_label?: string | null;
        export_count: number;
        total_rows: number;
        latest_exported_at?: string | null;
        latest_batch_key?: string | null;
      }>;
      lane_pace_rollup?: {
        total_lane_count: number;
        covered_lane_count: number;
        active_lane_count: number;
        warming_lane_count: number;
        stalled_lane_count: number;
        largest_stalled_lane_label?: string | null;
        largest_stalled_lane_gap_count?: number | null;
        fastest_lane_label?: string | null;
        fastest_lane_coverage_pct?: number | null;
      } | null;
      lane_delta_rollup?: {
        total_lane_count: number;
        reduced_lane_count: number;
        flat_lane_count: number;
        grew_lane_count: number;
        unknown_lane_count: number;
        top_reduced_lane_label?: string | null;
        top_reduced_lane_count?: number | null;
        top_regressed_lane_label?: string | null;
        top_regressed_lane_count?: number | null;
      } | null;
      current_lane_progress: Array<{
        lane_key: string;
        lane_type?: string | null;
        lane_label?: string | null;
        current_count: number;
        current_batch_row_count: number;
        current_remaining_after_batch_count: number;
        recent_export_count: number;
        recent_exported_rows: number;
        recent_export_gap_count: number;
        recent_export_coverage_pct: number;
        recent_export_vs_batch_pct?: number | null;
        estimated_windows_to_clear_gap?: number | null;
        recent_export_pace_status?: string | null;
        last_export_snapshot_count?: number | null;
        last_export_snapshot_remaining_after_batch_count?: number | null;
        lane_count_delta_since_last_export?: number | null;
        remaining_after_batch_delta_since_last_export?: number | null;
        actual_lane_reduction_count?: number | null;
        actual_lane_reduction_pct?: number | null;
        lane_delta_status?: string | null;
        latest_exported_at?: string | null;
        latest_batch_key?: string | null;
        dominant_bridge_method?: string | null;
        dominant_reason?: string | null;
      }>;
    };
    phase1500_batch_export_history?: LongTermIssueQueue["phase1500_batch_export_history"];
    recent_mapping_apply_history?: Array<NonNullable<LongTermIssueQueue["last_mapping_apply_impact"]>>;
    coverage_note?: string;
    overlap_sample: Array<{
      issue_id: string;
      title: string;
      matched_codes: string[];
      mapping_method: string;
      mapping_confidence?: number | null;
      mapping_audit_status?: string | null;
      review_status?: string | null;
    }>;
  };
  expansion_review: {
    target_after_filters: number;
    additional_common_equity_candidates: number;
    daily_cache_readiness?: LongTermDailyCacheReadiness;
    daily_cache_backfill_plan?: LongTermDailyCacheBackfillPlan;
    sample_candidates: Array<{ code: string; name: string }>;
    required_before_expansion: string[];
  };
};

export type LongTermDailyCacheReadiness = {
  daily_cache_dir_configured: boolean;
  min_12m_bars: number;
  total_count: number;
  ready_count: number;
  missing_count: number;
  short_history_count: number;
  unreadable_count: number;
  close_missing_count: number;
  unready_count: number;
  ready_pct: number;
  reason_counts: Record<string, number>;
  sample_unready: Array<{
    code: string;
    name: string;
    bar_count: number;
    reason: string;
  }>;
};

export type LongTermDailyCacheBackfillPlan = {
  paper_only: boolean;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  purpose: string;
  batch_size: number;
  pending_count: number;
  batch_count: number;
  score_blocked_until_ready: boolean;
  sample_taxonomy_ready_count?: number;
  sample_taxonomy_missing_count?: number;
  next_batch_sample: Array<{
    code: string;
    name: string;
    bar_count: number;
    reason: string;
    group_key?: string;
    industry?: string | null;
    sub_industry?: string | null;
    taxonomy_ready?: boolean;
    score_entry_blockers?: string[];
    readiness_status?: string;
    next_action?: string;
  }>;
};

export type LongTermBoard = {
  schema_version: number;
  strategy_scope: "longterm_research_only";
  research_only: boolean;
  paper_only: boolean;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  live_trading_approved: boolean;
  generated_at: string;
  snapshot_scanned_at: string | null;
  research_updated_at: string | null;
  freshness_status: "fresh" | "research_stale" | "snapshot_stale" | "both_stale" | string;
  requires_refresh_before_interpretation: boolean;
  research_stale: boolean;
  research_age_days: number | null;
  snapshot_stale: boolean;
  snapshot_age_minutes: number | null;
  snapshot_age_days: number | null;
  refresh_policy: {
    research_interval_days: number;
    snapshot_stale_after_hours: number;
    manual_refresh_enabled: boolean;
    rebalance_interval: string;
  };
  score_policy: Record<string, number | string | string[]>;
  candidate_ordering: {
    basis: string;
    label: string;
    priority: string[];
    notes: string[];
  };
  source_policy: {
    score_eligible: string[];
    watch_only: string[];
  };
  source_registry: Array<{
    name: string;
    source_tier: string;
    url: string;
    usage: string;
    score_eligible: boolean;
  }>;
  data_notes: string[];
  sectors: LongTermSector[];
  candidates: LongTermCandidate[];
  evidence: LongTermEvidence[];
  themes: LongTermTheme[];
  taxonomy?: LongTermTaxonomy;
  theme_map?: LongTermThemeMap;
  evidence_board?: LongTermEvidenceBoard;
  portfolio_review: LongTermPortfolioReview;
  benchmark_readiness: LongTermBenchmarkReadiness;
  capture_readiness: LongTermCaptureReadiness;
  latest_review_delta?: LongTermReviewDelta;
  scenario_review: LongTermScenarioReview;
  diagnostics: {
    input_rows: number;
    sector_count: number;
    candidate_count: number;
    classification?: {
      input_count: number;
      classified_count: number;
      missing_count: number;
      coverage_pct: number;
      manual_count: number;
      source_counts: Record<string, number>;
    };
    score_eligible_evidence_count: number;
    score_input_ready_evidence_count?: number;
    watch_only_evidence_count: number;
    daily_metric_count: number;
  };
  shared_group_workspace?: LongTermSharedGroupWorkspace;
};

export type LongTermSharedGroupIssuePreview = {
  issue_id: string;
  title: string;
  source_type: "official" | "major_news" | string;
  age_days?: number | null;
  approved_state: string;
  confidence?: number | null;
};

export type LongTermSharedGroupNode = {
  group_id: string;
  parent_group_id?: string | null;
  name: string;
  description: string;
  origin: "system" | "user" | string;
  editable: boolean;
  display_order: number;
  member_count: number;
  member_codes: string[];
  rs_score?: number | null;
  research_ctx_score?: number | null;
  execution_ctx_score?: number | null;
  mapping_confidence_pct?: number | null;
  top_leader?: string | null;
  cycle_hint?: string | null;
  linked_theme_names: string[];
  stocks_preview: Array<{
    code: string;
    name: string;
    rs_score?: number | null;
    research_ctx_score?: number | null;
    longterm_score?: number | null;
    linked_themes: string[];
  }>;
  taxonomy_context: {
    sectors: string[];
    industries: string[];
    sub_industries: string[];
    value_chains: string[];
  };
  issue_summary: {
    official_count: number;
    major_news_count: number;
    pending_count: number;
    latest_age_days?: number | null;
    linked_issue_ids: string[];
    linked_issue_previews: LongTermSharedGroupIssuePreview[];
  };
  recent_changes: Array<{
    changed_at?: string | null;
    action: string;
    group_id?: string | null;
    issue_id?: string | null;
    summary: string;
  }>;
  children?: LongTermSharedGroupNode[];
};

export type LongTermSharedGroupWorkspace = {
  schema_version: number;
  shadow_only: boolean;
  hierarchy_depth_limit: number;
  labels: {
    research_ctx: string;
    execution_ctx: string;
  };
  workflow: {
    automatic_recommendation: string;
    review_cadence: string;
    llm_assist_available: boolean;
    weekly_review_due_count: number;
  };
  counts: {
    parent_count: number;
    child_count: number;
    user_parent_count: number;
    user_child_count: number;
    issue_count: number;
    official_issue_count: number;
    major_news_issue_count: number;
    pending_issue_count: number;
  };
  group_catalog: Array<{
    group_id: string;
    parent_group_id?: string | null;
    name: string;
    origin: string;
    editable: boolean;
  }>;
  parents: LongTermSharedGroupNode[];
  issue_catalog: Array<{
    issue_id: string;
    title: string;
    claim: string;
    source_type: "official" | "major_news" | string;
    source_tier: string;
    source_name: string;
    source_url?: string | null;
    published_at?: string | null;
    age_days?: number | null;
    confidence?: number | null;
    approved_state: string;
    matched_reason: string;
    llm_assisted: boolean;
    suggested_group_ids: string[];
    resolved_group_ids: string[];
    affected_codes: string[];
    reference_codes: string[];
    affected_sector?: string | null;
    affected_industries: string[];
    affected_sub_industries: string[];
    affected_themes: string[];
  }>;
  recent_changes: Array<{
    changed_at?: string | null;
    action: string;
    group_id?: string | null;
    issue_id?: string | null;
    summary: string;
  }>;
};

export type LongTermReviewOutcomeHorizon = {
  status: "pending" | "available" | "missing_price" | string;
  days: number;
  avg_return_pct?: number | null;
  return_pct?: number | null;
  winner_count?: number;
  loser_count?: number;
  hit_rate_pct?: number | null;
  benchmark_code?: string | null;
  benchmark_label?: string | null;
  benchmark_source?: "sector" | "default" | string | null;
  benchmark_source_counts?: Record<string, number>;
  benchmark_return_pct?: number | null;
  excess_return_pct?: number | null;
  excess_hurdle_pct?: number | null;
  hurdle_adjusted_excess_return_pct?: number | null;
  outperform_count?: number;
  underperform_count?: number;
  hurdle_outperform_count?: number;
  excess_hit_rate_pct?: number | null;
  hurdle_hit_rate_pct?: number | null;
  best_return_pct?: number | null;
  worst_return_pct?: number | null;
  evaluated_count?: number;
  sample_warning?: "small_sample" | string | null;
  paper_verdict?:
    | "pending"
    | "missing_price"
    | "needs_more_samples"
    | "benchmark_positive_watch"
    | "benchmark_weak_watch"
    | "hurdle_missed_watch"
    | "positive_watch"
    | "mixed_watch"
    | "weak_watch"
    | string;
};

export type LongTermReviewCandidateSnapshot = {
  strategy_scope: "longterm_research_only" | string;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  rank_eligible?: boolean;
  score_blocked?: boolean;
  score_block_reason?: string;
  score_entry_blockers?: string[];
  rank: number | null;
  code: string;
  name: string;
  sector: string;
  industry?: string;
  sub_industry?: string;
  value_chain?: string;
  score_state?: "score_input_ready" | "official_but_not_ready" | "watch_only" | "data_check" | string;
  linked_themes?: string[];
  theme_types?: string[];
  official_evidence_tier?: string;
  theme_score_context?: {
    score_input_ready: number;
    official_but_not_ready: number;
    watch_only: number;
  };
  official_evidence_count?: number;
  watch_evidence_count?: number;
  base_close: number | null;
  current_close?: number | null;
  longterm_score: number | null;
  review_bucket: string;
  risk_flags: string[];
  return_3m_pct?: number | null;
  return_6m_pct?: number | null;
  return_12m_pct?: number | null;
  data_quality: string;
  horizons?: Record<string, LongTermReviewOutcomeHorizon>;
};

export type LongTermOutcomeSegmentRow = {
  key: string;
  label: string;
  sample_count: number;
  horizons: Record<string, LongTermReviewOutcomeHorizon>;
};

export type LongTermOutcomeSegmentGroup = {
  dimension: string;
  label: string;
  overlap_allowed?: boolean;
  rows: LongTermOutcomeSegmentRow[];
};

export type LongTermReviewOutcome = {
  schema_version: number;
  review_id: string;
  review_month: string;
  strategy_scope: "longterm_research_only" | string;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  created_at: string;
  evaluated_at: string;
  age_days: number | null;
  review_candidate_count?: number;
  outcome_excluded_count?: number;
  outcome_excluded_counts?: Record<string, number>;
  candidate_count: number;
  horizons: Record<string, LongTermReviewOutcomeHorizon>;
  cohorts?: Record<string, LongTermOutcomeSegmentGroup>;
  candidates: LongTermReviewCandidateSnapshot[];
};

export type LongTermPaperValidationGate = {
  schema_version: number;
  strategy_scope: "longterm_research_only" | string;
  paper_only: boolean;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  live_trading_approved: boolean;
  promotion_status: string;
  decision_label: string;
  evaluated_at: string;
  policy: {
    min_monthly_baselines: number;
    min_outcome_candidates_per_baseline: number;
    min_available_3m_outcomes: number;
    min_3m_positive_count: number;
    requires_benchmark_positive_3m: boolean;
    requires_6m_before_live_review?: boolean;
    full_validation_horizon?: string;
    live_order_link: string;
  };
  metrics: {
    baseline_count: number;
    raw_review_count?: number;
    unique_review_month_count?: number;
    outcome_ready_baseline_count: number;
    total_outcome_candidate_count: number;
    excluded_candidate_count: number;
  };
  maturity?: {
    stage: string;
    label: string;
    available_3m_outcomes: number;
    available_6m_outcomes: number;
    note: string;
  };
  horizons: Record<
    string,
    {
      available_review_count: number;
      positive_verdict_count: number;
      benchmark_positive_count: number;
      weak_verdict_count: number;
      avg_excess_return_pct: number | null;
      avg_hurdle_adjusted_excess_return_pct: number | null;
      avg_hit_rate_pct: number | null;
    }
  >;
  segment_outcomes?: Record<string, LongTermOutcomeSegmentGroup>;
  blockers: string[];
  warnings: string[];
  next_actions: string[];
};

export type LongTermReviewEntry = {
  schema_version: number;
  review_id: string;
  created_at: string;
  review_month: string;
  review_mode: "manual_monthly_review_only" | string;
  strategy_scope: "longterm_research_only" | string;
  order_enabled: boolean;
  autotrade_eligible: boolean;
  note: string;
  board_generated_at?: string | null;
  research_updated_at?: string | null;
  snapshot_scanned_at?: string | null;
  research_stale?: boolean;
  snapshot_stale?: boolean;
  capture_policy?: string;
  board_candidate_count?: number;
  eligible_candidate_count?: number;
  outcome_excluded_count?: number;
  outcome_excluded_counts?: Record<string, number>;
  candidate_count: number;
  source_quality?: {
    score_eligible: number;
    score_input_ready?: number;
    score_blocked?: number;
    score_block_reason_counts?: Record<string, number>;
    watch_only: number;
  };
  warnings: string[];
  portfolio_review?: LongTermPortfolioReview;
  benchmark_readiness?: LongTermBenchmarkReadiness;
  capture_readiness?: LongTermCaptureReadiness;
  outcome_policy?: {
    horizons: Record<string, number>;
    benchmark: string;
    benchmark_code?: string;
    excess_hurdle_pct?: Record<string, number>;
    order_link: string;
  };
  candidates: LongTermReviewCandidateSnapshot[];
  outcome?: LongTermReviewOutcome;
};

export type LongTermReviewLog = {
  schema_version: number;
  validation_gate?: LongTermPaperValidationGate;
  reviews: LongTermReviewEntry[];
};
