export type PublicLongTermCandidate = {
  code: string;
  name: string;
  rank?: number | null;
  longterm_score: number | null;
  review_bucket?: string | null;
  score_state?: string | null;
  watch_reason?: string | null;
  research_note?: string | null;
  industry?: string | null;
  sub_industry?: string | null;
  linked_themes?: string[];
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
