import type { PublicLongTermBoard, PublicLongTermCandidate, PublicLongTermTheme } from "../types/publicLongterm";
import type { PublicSignalRow } from "../types/publicSignals";
import type { PublicStockDetail } from "../types/publicStocks";

type SignalRowLike = Partial<PublicSignalRow> & Pick<PublicSignalRow, "code" | "name" | "signal_state">;

type LongTermCandidateLike = Partial<PublicLongTermCandidate> & Pick<PublicLongTermCandidate, "code" | "name">;
type LongTermThemeLike = Partial<PublicLongTermTheme> & Pick<PublicLongTermTheme, "theme_id">;
type LongTermBoardLike = Partial<PublicLongTermBoard> & {
  candidates?: LongTermCandidateLike[] | null;
  themes?: LongTermThemeLike[] | null;
};
type StockDetailLike = Partial<PublicStockDetail> & Pick<PublicStockDetail, "code" | "name">;

export function normalizePublicSignalRows(rows: SignalRowLike[] | null | undefined): PublicSignalRow[] {
  return (rows || []).map((row) => ({
    code: row.code,
    name: row.name,
    signal_state: row.signal_state,
    pattern_name: row.pattern_name || "NONE",
    pattern_score: row.pattern_score ?? null,
    bullish_score: row.bullish_score ?? null,
    bearish_score: row.bearish_score ?? null,
    breakdown_score: row.breakdown_score ?? null,
    rs_score: row.rs_score ?? null,
    quality_score: row.quality_score ?? null,
    total_score: row.total_score ?? null,
    gap20: row.gap20 ?? null,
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
      industry: candidate.industry ?? null,
      sub_industry: candidate.sub_industry ?? null,
      linked_themes: candidate.linked_themes || [],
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

export function normalizePublicStockDetail(detail: StockDetailLike | null | undefined): PublicStockDetail | null {
  if (!detail) return null;
  return {
    code: detail.code,
    name: detail.name,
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
