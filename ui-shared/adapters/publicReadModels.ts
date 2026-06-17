import type {
  PublicLongTermBoard,
  PublicLongTermCandidate,
  PublicLongTermEvidence,
  PublicLongTermEvidenceGroup,
  PublicLongTermIndustry,
  PublicLongTermMappedTheme,
  PublicLongTermTaxonomy,
  PublicLongTermTheme,
  PublicLongTermThemeMap,
} from "../types/publicLongterm";
import type { PublicSignalRow } from "../types/publicSignals";
import type { PublicStockDetail } from "../types/publicStocks";

type SignalRowLike = Partial<PublicSignalRow> & Pick<PublicSignalRow, "code" | "name" | "signal_state">;

type LongTermCandidateLike = Partial<PublicLongTermCandidate> & Pick<PublicLongTermCandidate, "code" | "name">;
type LongTermThemeLike = Partial<PublicLongTermTheme> & Pick<PublicLongTermTheme, "theme_id">;
type LongTermBoardLike = Partial<PublicLongTermBoard> & {
  candidates?: LongTermCandidateLike[] | null;
  themes?: LongTermThemeLike[] | null;
};
type LongTermIndustryLike = Partial<PublicLongTermIndustry> & Pick<PublicLongTermIndustry, "industry">;
type LongTermMappedThemeLike = Partial<PublicLongTermMappedTheme> & Pick<PublicLongTermMappedTheme, "theme_id">;
type LongTermEvidenceGroupLike = Partial<PublicLongTermEvidenceGroup> & Pick<PublicLongTermEvidenceGroup, "key" | "label">;
type StockDetailLike = Partial<PublicStockDetail> & Pick<PublicStockDetail, "code" | "name">;

export function normalizePublicSignalRows(rows: SignalRowLike[] | null | undefined): PublicSignalRow[] {
  return (rows || []).map((row) => ({
    code: row.code,
    name: row.name,
    signal_state: row.signal_state,
    pattern_name: row.pattern_name || "NONE",
    primary_chart_state: row.primary_chart_state || row.pattern_name || "NONE",
    chart_conditions: row.chart_conditions || [],
    pattern_score: row.pattern_score ?? null,
    bullish_score: row.bullish_score ?? null,
    bearish_score: row.bearish_score ?? null,
    breakdown_score: row.breakdown_score ?? null,
    rs_score: row.rs_score ?? null,
    quality_score: row.quality_score ?? null,
    total_score: row.total_score ?? null,
    similarity: row.similarity ?? null,
    gap20: row.gap20 ?? null,
    gap60: row.gap60 ?? null,
    ma120: row.ma120 ?? null,
    atr: row.atr ?? null,
    pullback20: row.pullback20 ?? null,
    rebound20: row.rebound20 ?? null,
    vol_ratio: row.vol_ratio ?? null,
    ma_status: row.ma_status ?? null,
    group_key: row.group_key ?? null,
    reason: row.reason ?? null,
    signal_reasons: row.signal_reasons || [],
    action_hint: row.action_hint ?? null,
    scanned_at: row.scanned_at ?? null,
  }));
}

export function normalizePublicLongTermBoard(board: LongTermBoardLike | null | undefined): PublicLongTermBoard {
  return {
    candidates: (board?.candidates || []).map((candidate) => ({
      code: candidate.code,
      name: candidate.name,
      rank: candidate.rank ?? null,
      longterm_score: candidate.longterm_score ?? null,
      review_bucket: candidate.review_bucket ?? null,
      score_state: candidate.score_state ?? null,
      watch_reason: candidate.watch_reason ?? null,
      research_note: candidate.research_note ?? null,
      recommendation_group: candidate.recommendation_group ?? null,
      industry: candidate.industry ?? null,
      sub_industry: candidate.sub_industry ?? null,
      linked_themes: candidate.linked_themes || [],
      return_3m_pct: candidate.return_3m_pct ?? null,
      return_6m_pct: candidate.return_6m_pct ?? null,
      return_12m_pct: candidate.return_12m_pct ?? null,
      data_quality: candidate.data_quality ?? null,
      risk_flags: candidate.risk_flags || [],
      score_entry_blockers: candidate.score_entry_blockers || [],
      industry_excess_return_3m_pct: candidate.industry_excess_return_3m_pct ?? null,
      industry_excess_return_6m_pct: candidate.industry_excess_return_6m_pct ?? null,
      industry_excess_return_12m_pct: candidate.industry_excess_return_12m_pct ?? null,
      industry_relative_rank: candidate.industry_relative_rank ?? null,
      industry_relative_percentile: candidate.industry_relative_percentile ?? null,
      industry_persistence_3m_score: candidate.industry_persistence_3m_score ?? null,
      industry_persistence_3m_label: candidate.industry_persistence_3m_label ?? null,
    })),
    themes: (board?.themes || []).map((theme) => ({
      theme_id: theme.theme_id,
      theme_name: theme.theme_name ?? null,
      candidate_count: theme.candidate_count ?? null,
      status: theme.status ?? null,
      reason: theme.reason ?? null,
      watch_only: theme.watch_only ?? null,
      last_updated_at: theme.last_updated_at ?? null,
    })),
    snapshot_scanned_at: board?.snapshot_scanned_at ?? null,
    updated_at: board?.updated_at ?? null,
    research_only: board?.research_only ?? true,
    autotrade_eligible: board?.autotrade_eligible ?? false,
    freshness_status: board?.freshness_status ?? null,
    strategy_scope: board?.strategy_scope ?? null,
  };
}

export function normalizePublicLongTermTaxonomy(payload: (Partial<PublicLongTermTaxonomy> & { industries?: LongTermIndustryLike[] | null }) | null | undefined): PublicLongTermTaxonomy {
  const board = normalizePublicLongTermBoard(payload);
  return {
    ...board,
    industries: (payload?.industries || []).map((industry) => ({
      industry: industry.industry,
      candidate_count: Number(industry.candidate_count ?? 0),
      sub_industries: (industry.sub_industries || []).map((item) => String(item)),
      excess_return_3m_pct: industry.excess_return_3m_pct ?? null,
      excess_return_6m_pct: industry.excess_return_6m_pct ?? null,
      excess_return_12m_pct: industry.excess_return_12m_pct ?? null,
      persistence_3m_score: industry.persistence_3m_score ?? null,
      persistence_3m_label: industry.persistence_3m_label ?? null,
      leader_count: industry.leader_count ?? null,
      leader_ratio: industry.leader_ratio ?? null,
    })),
    news_topics: (payload?.news_topics || []).map((item) => String(item)),
    sector_aliases: (payload?.sector_aliases || []).map((item) => String(item)),
    industry_keyword_overrides: (payload?.industry_keyword_overrides || []).map((item) => String(item)),
    code_overrides: (payload?.code_overrides || []).map((item) => String(item)),
  };
}

export function normalizePublicLongTermThemeMap(payload: (Partial<PublicLongTermThemeMap> & { themes?: LongTermMappedThemeLike[] | null }) | null | undefined): PublicLongTermThemeMap {
  const board = normalizePublicLongTermBoard(payload);
  return {
    ...board,
    themes: (payload?.themes || []).map((theme) => ({
      theme_id: theme.theme_id,
      theme_name: theme.theme_name ?? null,
      candidate_count: theme.candidate_count ?? null,
      status: theme.status ?? null,
      reason: theme.reason ?? null,
      watch_only: theme.watch_only ?? null,
      last_updated_at: theme.last_updated_at ?? null,
      linked_candidate_count: theme.linked_candidate_count ?? null,
      sample_candidates: (theme.sample_candidates || []).map((candidate) => ({
        code: String(candidate.code || ""),
        name: String(candidate.name || ""),
      })),
    })),
  };
}

export function normalizePublicLongTermEvidence(payload: (Partial<PublicLongTermEvidence> & { groups?: LongTermEvidenceGroupLike[] | null }) | null | undefined): PublicLongTermEvidence {
  const board = normalizePublicLongTermBoard(payload);
  return {
    snapshot_scanned_at: board.snapshot_scanned_at,
    updated_at: board.updated_at,
    research_only: board.research_only,
    autotrade_eligible: board.autotrade_eligible,
    freshness_status: board.freshness_status,
    strategy_scope: board.strategy_scope,
    counts: {
      candidates: Number(payload?.counts?.candidates ?? 0),
      core_review: Number(payload?.counts?.core_review ?? 0),
      watch_review: Number(payload?.counts?.watch_review ?? 0),
      risk_review: Number(payload?.counts?.risk_review ?? 0),
      data_check: Number(payload?.counts?.data_check ?? 0),
      score_input_ready: Number(payload?.counts?.score_input_ready ?? 0),
      official_but_not_ready: Number(payload?.counts?.official_but_not_ready ?? 0),
      watch_only: Number(payload?.counts?.watch_only ?? 0),
    },
    groups: (payload?.groups || []).map((group) => ({
      key: group.key,
      label: group.label,
      count: Number(group.count ?? 0),
    })),
  };
}

export function normalizePublicStockDetail(detail: StockDetailLike | null | undefined): PublicStockDetail | null {
  if (!detail) return null;
  return {
    code: detail.code,
    name: detail.name,
    group_key: detail.group_key ?? null,
    signal_state: detail.signal_state ?? null,
    ma_status: detail.ma_status ?? null,
    pattern_name: detail.pattern_name ?? null,
    total_score: detail.total_score ?? null,
    rs_score: detail.rs_score ?? null,
    quality_score: detail.quality_score ?? null,
    gap20: detail.gap20 ?? null,
    gap60: detail.gap60 ?? null,
    atr: detail.atr ?? null,
    box_width_pct: detail.box_width_pct ?? null,
    vol_ratio: detail.vol_ratio ?? null,
    action_hint: detail.action_hint ?? null,
    reason: detail.reason ?? null,
    signal_reasons: detail.signal_reasons || [],
  };
}
