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

function repairDisplayText(value: string | null | undefined): string | null {
  if (value === null || value === undefined) return null;
  const text = String(value);
  if (!/[À-ÿ\u0080-\u00ff]/.test(text)) return text;
  try {
    const bytes = Uint8Array.from(Array.from(text, (char) => char.charCodeAt(0) & 0xff));
    const decoded = new TextDecoder("utf-8", { fatal: false }).decode(bytes);
    return decoded.includes("�") ? text : decoded;
  } catch {
    return text;
  }
}

function repairDisplayList(values: Array<string | null | undefined> | null | undefined): string[] {
  return (values || []).map((value) => repairDisplayText(value)).filter((value): value is string => Boolean(value));
}

export function formatPublicCategoryLabel(value: string | null | undefined): string {
  const text = repairDisplayText(value) || "";
  const labels: Record<string, string> = {
    auto: "자동차",
    bank: "은행",
    battery: "배터리",
    bio: "바이오",
    chemical: "화학",
    communication_services: "통신 서비스",
    construction: "건설",
    consumer: "소비재",
    content: "콘텐츠",
    defense: "방산",
    defensive_infrastructure: "방어 인프라",
    digital_platform: "디지털 플랫폼",
    display: "디스플레이",
    energy: "에너지",
    energy_transition: "에너지 전환",
    entertainment: "엔터",
    financials: "금융",
    food: "식품",
    game: "게임",
    healthcare: "헬스케어",
    holding: "지주",
    holding_company: "지주회사",
    industrial_capex: "산업재",
    infrastructure: "인프라",
    insurance: "보험",
    internet: "인터넷",
    knowledge_services: "지식 서비스",
    logistics: "물류",
    machinery: "기계",
    materials: "소재",
    medical_device: "의료기기",
    mobility: "모빌리티",
    other: "기타",
    pharma: "제약",
    platform: "플랫폼",
    retail: "유통",
    securities: "증권",
    semicon_equipment: "반도체 장비",
    semicon_material: "반도체 소재",
    semiconductor: "반도체",
    shipbuilding: "조선",
    software: "소프트웨어",
    steel: "철강",
    technology_hardware: "기술 하드웨어",
    telecom: "통신",
    transport: "운송",
    utility: "유틸리티",
  };
  return labels[text] || text || "미분류";
}

export function normalizePublicSignalRows(rows: SignalRowLike[] | null | undefined): PublicSignalRow[] {
  return (rows || []).map((row) => ({
    code: row.code,
    name: repairDisplayText(row.name) || row.name,
    signal_state: row.signal_state,
    pattern_name: repairDisplayText(row.pattern_name) || "NONE",
    pattern_score: row.pattern_score ?? null,
    bullish_score: row.bullish_score ?? null,
    bearish_score: row.bearish_score ?? null,
    breakdown_score: row.breakdown_score ?? null,
    rs_score: row.rs_score ?? null,
    quality_score: row.quality_score ?? null,
    total_score: row.total_score ?? null,
    gap20: row.gap20 ?? null,
    group_key: repairDisplayText(row.group_key) ?? null,
    reason: repairDisplayText(row.reason),
    signal_reasons: repairDisplayList(row.signal_reasons),
    action_hint: repairDisplayText(row.action_hint),
    scanned_at: row.scanned_at ?? null,
  }));
}

export function normalizePublicLongTermBoard(board: LongTermBoardLike | null | undefined): PublicLongTermBoard {
  return {
    candidates: (board?.candidates || []).map((candidate) => ({
      code: candidate.code,
      name: repairDisplayText(candidate.name) || candidate.name,
      rank: candidate.rank ?? null,
      longterm_score: candidate.longterm_score ?? null,
      review_bucket: candidate.review_bucket ?? null,
      score_state: candidate.score_state ?? null,
      watch_reason: repairDisplayText(candidate.watch_reason),
      research_note: repairDisplayText(candidate.research_note),
      industry: repairDisplayText(candidate.industry),
      sub_industry: repairDisplayText(candidate.sub_industry),
      linked_themes: repairDisplayList(candidate.linked_themes),
    })),
    themes: (board?.themes || []).map((theme) => ({
      theme_id: repairDisplayText(theme.theme_id) || theme.theme_id,
      theme_name: repairDisplayText(theme.theme_name),
      candidate_count: theme.candidate_count ?? null,
      status: theme.status ?? null,
      reason: repairDisplayText(theme.reason),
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
      industry: repairDisplayText(industry.industry) || industry.industry,
      candidate_count: Number(industry.candidate_count ?? 0),
      sub_industries: repairDisplayList(industry.sub_industries || []),
    })),
    news_topics: repairDisplayList(payload?.news_topics || []),
    sector_aliases: repairDisplayList(payload?.sector_aliases || []),
    industry_keyword_overrides: repairDisplayList(payload?.industry_keyword_overrides || []),
    code_overrides: repairDisplayList(payload?.code_overrides || []),
  };
}

export function normalizePublicLongTermThemeMap(payload: (Partial<PublicLongTermThemeMap> & { themes?: LongTermMappedThemeLike[] | null }) | null | undefined): PublicLongTermThemeMap {
  const board = normalizePublicLongTermBoard(payload);
  return {
    ...board,
    themes: (payload?.themes || []).map((theme) => ({
      theme_id: repairDisplayText(theme.theme_id) || theme.theme_id,
      theme_name: repairDisplayText(theme.theme_name),
      candidate_count: theme.candidate_count ?? null,
      status: theme.status ?? null,
      reason: repairDisplayText(theme.reason),
      watch_only: theme.watch_only ?? null,
      last_updated_at: theme.last_updated_at ?? null,
      linked_candidate_count: theme.linked_candidate_count ?? null,
      sample_candidates: (theme.sample_candidates || []).map((candidate) => ({
        code: String(candidate.code || ""),
        name: repairDisplayText(candidate.name) || String(candidate.name || ""),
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
      label: repairDisplayText(group.label) || group.label,
      count: Number(group.count ?? 0),
    })),
  };
}

export function normalizePublicStockDetail(detail: StockDetailLike | null | undefined): PublicStockDetail | null {
  if (!detail) return null;
  return {
    code: detail.code,
    name: repairDisplayText(detail.name) || detail.name,
    signal_state: detail.signal_state ?? null,
    ma_status: detail.ma_status ?? null,
    pattern_name: repairDisplayText(detail.pattern_name),
    total_score: detail.total_score ?? null,
    rs_score: detail.rs_score ?? null,
    quality_score: detail.quality_score ?? null,
    gap20: detail.gap20 ?? null,
    gap60: detail.gap60 ?? null,
    atr: detail.atr ?? null,
    box_width_pct: detail.box_width_pct ?? null,
    vol_ratio: detail.vol_ratio ?? null,
    action_hint: repairDisplayText(detail.action_hint),
    reason: repairDisplayText(detail.reason),
    signal_reasons: repairDisplayList(detail.signal_reasons),
  };
}
