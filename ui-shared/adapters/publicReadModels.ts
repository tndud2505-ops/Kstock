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

type LongTermCandidateLike = Partial<PublicLongTermCandidate> & Pick<PublicLongTermCandidate, "code" | "name"> & {
  sector?: string | null;
};
type LongTermThemeLike = Partial<PublicLongTermTheme> & Pick<PublicLongTermTheme, "theme_id">;
type LongTermBoardLike = Partial<PublicLongTermBoard> & {
  candidates?: LongTermCandidateLike[] | null;
  themes?: LongTermThemeLike[] | null;
  sectors?: LongTermSectorLike[] | null;
};
type LongTermSectorLike = {
  sector?: string | null;
  group_key?: string | null;
  industry?: string | null;
  return_5d_pct?: number | null;
  return_1m_pct?: number | null;
  return_3m_pct?: number | null;
  return_6m_pct?: number | null;
  return_12m_pct?: number | null;
};
type StringListLike = string[] | string | null | undefined;
type LongTermIndustryLike = Omit<Partial<PublicLongTermIndustry>, "sub_industries" | "raw_industries" | "raw_sub_industries"> &
  Pick<PublicLongTermIndustry, "industry"> & {
    sub_industries?: StringListLike;
    raw_industries?: StringListLike;
    raw_sub_industries?: StringListLike;
  };
type LongTermMappedThemeLike = Partial<PublicLongTermMappedTheme> & Pick<PublicLongTermMappedTheme, "theme_id">;
type LongTermEvidenceGroupLike = Partial<PublicLongTermEvidenceGroup> & Pick<PublicLongTermEvidenceGroup, "key" | "label">;
type StockDetailLike = Partial<PublicStockDetail> & Pick<PublicStockDetail, "code" | "name">;

type ShortTradeValueDisplay = Pick<PublicSignalRow, "short_trade_value_ratio" | "observed_short_trade_value_ratio_pct">;

/** Display only. An explicit null wins; only legacy absence permits fallback. */
export function publicShortTradeValueRatio(...sources: Array<ShortTradeValueDisplay | null | undefined>): number | null {
  const observed = sources.find(source => source?.observed_short_trade_value_ratio_pct !== undefined);
  const value = observed
    ? observed.observed_short_trade_value_ratio_pct
    : sources.find(source => source?.short_trade_value_ratio != null)?.short_trade_value_ratio;
  return typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 100 ? value : null;
}

function numberValue(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function stringList(value: unknown) {
  if (Array.isArray(value)) {
    return value.map((item) => String(item || "").trim()).filter(Boolean);
  }
  if (typeof value === "string") {
    const item = value.trim();
    return item ? [item] : [];
  }
  return [];
}

function buildSectorReturnMap(sectors: LongTermSectorLike[] | null | undefined) {
  const entries = new Map<string, LongTermSectorLike>();
  for (const sector of sectors || []) {
    for (const key of [sector.group_key, sector.sector, sector.industry]) {
      const normalized = String(key || "").trim();
      if (normalized) entries.set(normalized, sector);
    }
  }
  return entries;
}

function sectorKey(candidate: LongTermCandidateLike) {
  return String(candidate.group_key || candidate.industry || candidate.sector || "").trim();
}

function excessReturn(
  candidate: LongTermCandidateLike,
  sectorsByKey: Map<string, LongTermSectorLike>,
  candidateKey: "return_5d_pct" | "return_1m_pct" | "return_3m_pct" | "return_6m_pct" | "return_12m_pct",
  explicitKey:
    | "industry_excess_return_5d_pct"
    | "industry_excess_return_1m_pct"
    | "industry_excess_return_3m_pct"
    | "industry_excess_return_6m_pct"
    | "industry_excess_return_12m_pct",
) {
  const explicit = numberValue(candidate[explicitKey]);
  if (explicit !== null) return explicit;
  const sector = sectorsByKey.get(sectorKey(candidate));
  const stockReturn = numberValue(candidate[candidateKey]);
  const industryReturn = numberValue(sector?.[candidateKey]);
  if (stockReturn === null || industryReturn === null) return null;
  return Number((stockReturn - industryReturn).toFixed(2));
}

function clamp(value: number, min = 0, max = 100) {
  return Math.min(max, Math.max(min, value));
}

function average(values: Array<number | null | undefined>) {
  const numbers = values.map(numberValue).filter((value): value is number => value !== null);
  if (!numbers.length) return null;
  return numbers.reduce((sum, value) => sum + value, 0) / numbers.length;
}

function roundScore(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null) return null;
  return Number(clamp(numeric).toFixed(1));
}

function deriveIndustryTurnaroundScore(candidate: LongTermCandidateLike) {
  const explicit = numberValue(candidate.industry_turnaround_score);
  if (explicit !== null) return explicit;

  const horizonScore = average([
    numberValue(candidate.industry_excess_return_3m_pct) === null ? null : 50 + clamp(numberValue(candidate.industry_excess_return_3m_pct)!, -25, 25) * 1.1,
    numberValue(candidate.industry_excess_return_6m_pct) === null ? null : 50 + clamp(numberValue(candidate.industry_excess_return_6m_pct)!, -35, 35) * 0.7,
    numberValue(candidate.industry_excess_return_12m_pct) === null ? null : 50 + clamp(numberValue(candidate.industry_excess_return_12m_pct)!, -45, 45) * 0.45,
  ]);
  const persistence = numberValue(candidate.industry_persistence_3m_score);
  if (horizonScore === null && persistence === null) return null;
  const persistenceBoost = persistence === null ? 0 : persistence * 8 - 4;
  return roundScore((horizonScore ?? 50) + persistenceBoost);
}

function deriveStockRecoveryScore(candidate: LongTermCandidateLike) {
  const explicit = numberValue(candidate.stock_recovery_score);
  if (explicit !== null) return explicit;

  const returnScore = average([
    numberValue(candidate.return_3m_pct) === null ? null : 50 + clamp(numberValue(candidate.return_3m_pct)!, -35, 35) * 1.0,
    numberValue(candidate.return_6m_pct) === null ? null : 50 + clamp(numberValue(candidate.return_6m_pct)!, -45, 45) * 0.6,
    numberValue(candidate.return_12m_pct) === null ? null : 50 + clamp(numberValue(candidate.return_12m_pct)!, -60, 60) * 0.35,
  ]);
  const percentile = numberValue(candidate.industry_relative_percentile);
  if (returnScore === null && percentile === null && typeof candidate.above_ma120 !== "boolean") return null;

  let score = returnScore ?? 50;
  if (candidate.above_ma120 === true) score += 8;
  if (candidate.above_ma120 === false) score -= 8;
  if (percentile !== null) score += (50 - percentile) * 0.18;
  return roundScore(score);
}

function deriveLiquidityRiskScore(candidate: LongTermCandidateLike) {
  const explicit = numberValue(candidate.liquidity_risk_score);
  if (explicit !== null) return explicit;

  const riskFlags = new Set((candidate.risk_flags || []).map((flag) => String(flag || "").trim()).filter(Boolean));
  const volatilityScore =
    numberValue(candidate.volatility_60d_pct) === null ? null : 90 - clamp(numberValue(candidate.volatility_60d_pct)!, 0, 90) * 0.55;
  const drawdownScore =
    numberValue(candidate.max_drawdown_6m_pct) === null ? null : 88 - clamp(Math.abs(numberValue(candidate.max_drawdown_6m_pct)!), 0, 75) * 0.75;
  if (volatilityScore === null && drawdownScore === null && !riskFlags.size) return null;

  let score = average([volatilityScore, drawdownScore]) ?? 58;
  if (riskFlags.has("high_volatility_60d")) score -= 18;
  if (riskFlags.has("high_drawdown_6m")) score -= 18;
  if (riskFlags.has("extended_momentum_chase_risk")) score -= 10;
  if (riskFlags.has("overheated_3m")) score -= 8;
  if (riskFlags.has("overheated_12m")) score -= 10;
  if (riskFlags.has("trend_rollover_3m")) score -= 8;
  if (riskFlags.has("weak_12m_trend")) score -= 8;
  return roundScore(score);
}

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
    lead_lag_score: row.lead_lag_score ?? null,
    chart_type_score: row.chart_type_score ?? null,
    trend_structure_score: row.trend_structure_score ?? null,
    score_model_version: row.score_model_version ?? null,
    slope20: row.slope20 ?? null,
    slope60: row.slope60 ?? null,
    ma20_slope: row.ma20_slope ?? null,
    ma60_slope: row.ma60_slope ?? null,
    rs_scoring_version: row.rs_scoring_version ?? null,
    lead_lag_status: row.lead_lag_status ?? null,
    lead_lag_days: row.lead_lag_days ?? null,
    lead_lag_correlation: row.lead_lag_correlation ?? null,
    quality_score: row.quality_score ?? null,
    short_sale_risk_score: row.short_sale_risk_score ?? null,
    loan_risk_score: row.loan_risk_score ?? null,
    anomaly_risk_penalty: row.anomaly_risk_penalty ?? null,
    anomaly_risk_flags: row.anomaly_risk_flags || [],
    short_trade_ratio: row.short_trade_ratio ?? null,
    short_trade_ratio_5d: row.short_trade_ratio_5d ?? null,
    short_trade_ratio_20d: row.short_trade_ratio_20d ?? null,
    short_trade_qty: row.short_trade_qty ?? null,
    short_trade_qty_5d: row.short_trade_qty_5d ?? null,
    short_trade_qty_20d: row.short_trade_qty_20d ?? null,
    short_trade_value_krw: row.short_trade_value_krw ?? null,
    short_trade_value_ratio: row.short_trade_value_ratio ?? null,
    observed_short_trade_value_ratio_pct: row.observed_short_trade_value_ratio_pct,
    short_trade_value_40d_avg_krw: row.short_trade_value_40d_avg_krw ?? null,
    short_trade_value_40d_multiple: row.short_trade_value_40d_multiple ?? null,
    short_avg_price_krw: row.short_avg_price_krw ?? null,
    net_short_balance_ratio: row.net_short_balance_ratio ?? null,
    net_short_balance_change_5d_pct: row.net_short_balance_change_5d_pct ?? null,
    net_short_as_of_date: row.net_short_as_of_date ?? null,
    loan_balance: row.loan_balance ?? null,
    loan_change_5d_pct: row.loan_change_5d_pct ?? null,
    short_component_status: row.short_component_status ?? null,
    net_short_component_status: row.net_short_component_status ?? "not_collected",
    loan_component_status: row.loan_component_status ?? null,
    anomaly_as_of_date: row.anomaly_as_of_date ?? null,
    anomaly_risk_scoring_version: row.anomaly_risk_scoring_version ?? null,
    total_score: row.total_score ?? null,
    similarity: row.similarity ?? null,
    rs_gap: row.rs_gap ?? null,
    rs_value: row.rs_value ?? null,
    leader_code: row.leader_code ?? null,
    leader_name: row.leader_name ?? null,
    leader_rs_value: row.leader_rs_value ?? null,
    is_laggard_candidate: row.is_laggard_candidate ?? null,
    gap20: row.gap20 ?? null,
    gap60: row.gap60 ?? null,
    ma120: row.ma120 ?? null,
    foreign_avg_5: row.foreign_avg_5 ?? null,
    foreign_avg_20: row.foreign_avg_20 ?? null,
    foreign_avg_40: row.foreign_avg_40 ?? null,
    foreign_avg_method: row.foreign_avg_method ?? null,
    atr: row.atr ?? null,
    atr_definition: row.atr_definition ?? null,
    pullback20: row.pullback20 ?? null,
    rebound20: row.rebound20 ?? null,
    vol_ratio: row.vol_ratio ?? null,
    ma_status: row.ma_status ?? null,
    group_key: row.group_key ?? null,
    rs_group_key: row.rs_group_key ?? null,
    reason: row.reason ?? null,
    signal_reasons: row.signal_reasons || [],
    action_hint: row.action_hint ?? null,
    scanned_at: row.scanned_at ?? null,
  }));
}

export function normalizePublicLongTermBoard(board: LongTermBoardLike | null | undefined): PublicLongTermBoard {
  const sectorsByKey = buildSectorReturnMap(board?.sectors);
  return {
    candidates: (board?.candidates || []).map((candidate) => ({
      code: candidate.code,
      name: candidate.name,
      group_key: candidate.group_key ?? null,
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
      return_5d_pct: candidate.return_5d_pct ?? null,
      return_1m_pct: candidate.return_1m_pct ?? null,
      return_3m_pct: candidate.return_3m_pct ?? null,
      return_6m_pct: candidate.return_6m_pct ?? null,
      return_12m_pct: candidate.return_12m_pct ?? null,
      industry_turnaround_score: deriveIndustryTurnaroundScore(candidate),
      stock_recovery_score: deriveStockRecoveryScore(candidate),
      liquidity_risk_score: deriveLiquidityRiskScore(candidate),
      short_sale_risk_score: candidate.short_sale_risk_score ?? null,
      loan_risk_score: candidate.loan_risk_score ?? null,
      anomaly_risk_penalty: candidate.anomaly_risk_penalty ?? null,
      anomaly_risk_flags: candidate.anomaly_risk_flags || [],
      short_trade_ratio: candidate.short_trade_ratio ?? null,
      short_trade_ratio_5d: candidate.short_trade_ratio_5d ?? null,
      short_trade_ratio_20d: candidate.short_trade_ratio_20d ?? null,
      short_trade_qty: candidate.short_trade_qty ?? null,
      short_trade_qty_5d: candidate.short_trade_qty_5d ?? null,
      short_trade_qty_20d: candidate.short_trade_qty_20d ?? null,
      short_trade_value_krw: candidate.short_trade_value_krw ?? null,
      short_trade_value_ratio: candidate.short_trade_value_ratio ?? null,
      observed_short_trade_value_ratio_pct: candidate.observed_short_trade_value_ratio_pct,
      short_trade_value_40d_avg_krw: candidate.short_trade_value_40d_avg_krw ?? null,
      short_trade_value_40d_multiple: candidate.short_trade_value_40d_multiple ?? null,
      short_avg_price_krw: candidate.short_avg_price_krw ?? null,
      net_short_balance_ratio: candidate.net_short_balance_ratio ?? null,
      net_short_balance_change_5d_pct: candidate.net_short_balance_change_5d_pct ?? null,
      net_short_as_of_date: candidate.net_short_as_of_date ?? null,
      loan_balance: candidate.loan_balance ?? null,
      loan_change_5d_pct: candidate.loan_change_5d_pct ?? null,
      short_component_status: candidate.short_component_status ?? null,
      net_short_component_status: candidate.net_short_component_status ?? "not_collected",
      loan_component_status: candidate.loan_component_status ?? null,
      anomaly_as_of_date: candidate.anomaly_as_of_date ?? null,
      anomaly_risk_scoring_version: candidate.anomaly_risk_scoring_version ?? null,
      atr: candidate.atr_definition === "wilder_true_range_14_v1" ? candidate.atr ?? null : null,
      atr_definition: candidate.atr_definition === "wilder_true_range_14_v1" ? candidate.atr_definition : null,
      vol_ratio: candidate.vol_ratio ?? null,
      avg_volume_20: candidate.avg_volume_20 ?? null,
      avg_trading_value_20: candidate.avg_trading_value_20 ?? null,
      above_ma120: candidate.above_ma120 ?? null,
      volatility_60d_pct: candidate.volatility_60d_pct ?? null,
      max_drawdown_6m_pct: candidate.max_drawdown_6m_pct ?? null,
      data_quality: candidate.data_quality ?? null,
      risk_flags: candidate.risk_flags || [],
      score_entry_blockers: candidate.score_entry_blockers || [],
      industry_excess_return_5d_pct: excessReturn(candidate, sectorsByKey, "return_5d_pct", "industry_excess_return_5d_pct"),
      industry_excess_return_1m_pct: excessReturn(candidate, sectorsByKey, "return_1m_pct", "industry_excess_return_1m_pct"),
      industry_excess_return_3m_pct: excessReturn(candidate, sectorsByKey, "return_3m_pct", "industry_excess_return_3m_pct"),
      industry_excess_return_6m_pct: excessReturn(candidate, sectorsByKey, "return_6m_pct", "industry_excess_return_6m_pct"),
      industry_excess_return_12m_pct: excessReturn(candidate, sectorsByKey, "return_12m_pct", "industry_excess_return_12m_pct"),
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
      group_key: industry.group_key ?? null,
      candidate_count: Number(industry.candidate_count ?? 0),
      sub_industries: stringList(industry.sub_industries),
      raw_industries: stringList(industry.raw_industries),
      raw_sub_industries: stringList(industry.raw_sub_industries),
      industry_turnaround_score: industry.industry_turnaround_score ?? null,
      avg_return_5d_pct: industry.avg_return_5d_pct ?? null,
      avg_return_1m_pct: industry.avg_return_1m_pct ?? null,
      avg_return_3m_pct: industry.avg_return_3m_pct ?? null,
      avg_return_6m_pct: industry.avg_return_6m_pct ?? null,
      avg_return_12m_pct: industry.avg_return_12m_pct ?? null,
      baseline_return_5d_pct: industry.baseline_return_5d_pct ?? null,
      baseline_return_1m_pct: industry.baseline_return_1m_pct ?? null,
      baseline_return_3m_pct: industry.baseline_return_3m_pct ?? null,
      baseline_return_6m_pct: industry.baseline_return_6m_pct ?? null,
      baseline_return_12m_pct: industry.baseline_return_12m_pct ?? null,
      excess_return_5d_pct: industry.excess_return_5d_pct ?? null,
      excess_return_1m_pct: industry.excess_return_1m_pct ?? null,
      excess_return_3m_pct: industry.excess_return_3m_pct ?? null,
      excess_return_6m_pct: industry.excess_return_6m_pct ?? null,
      excess_return_12m_pct: industry.excess_return_12m_pct ?? null,
      persistence_3m_score: industry.persistence_3m_score ?? null,
      persistence_3m_label: industry.persistence_3m_label ?? null,
      leader_count: industry.leader_count ?? null,
      leader_ratio: industry.leader_ratio ?? null,
    })),
    news_topics: stringList(payload?.news_topics),
    sector_aliases: stringList(payload?.sector_aliases),
    industry_keyword_overrides: stringList(payload?.industry_keyword_overrides),
    code_overrides: stringList(payload?.code_overrides),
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
    primary_chart_state: detail.primary_chart_state ?? null,
    chart_conditions: detail.chart_conditions || [],
    pattern_score: detail.pattern_score ?? null,
    lead_lag_score: detail.lead_lag_score ?? detail.rs_score ?? null,
    chart_type_score: detail.chart_type_score ?? null,
    trend_structure_score: detail.trend_structure_score ?? null,
    score_model_version: detail.score_model_version ?? null,
    total_score: detail.total_score ?? null,
    rs_score: detail.rs_score ?? null,
    rs_scoring_version: detail.rs_scoring_version ?? null,
    lead_lag_status: detail.lead_lag_status ?? null,
    lead_lag_days: detail.lead_lag_days ?? null,
    lead_lag_correlation: detail.lead_lag_correlation ?? null,
    leader_code: detail.leader_code ?? null,
    leader_name: detail.leader_name ?? null,
    quality_score: detail.quality_score ?? null,
    short_sale_risk_score: detail.short_sale_risk_score ?? null,
    loan_risk_score: detail.loan_risk_score ?? null,
    anomaly_risk_score: detail.anomaly_risk_score ?? null,
    anomaly_risk_coverage_ratio: detail.anomaly_risk_coverage_ratio ?? null,
    anomaly_risk_confidence: detail.anomaly_risk_confidence ?? null,
    anomaly_risk_penalty: detail.anomaly_risk_penalty ?? null,
    anomaly_risk_flags: detail.anomaly_risk_flags || [],
    short_trade_ratio: detail.short_trade_ratio ?? null,
    short_trade_ratio_5d: detail.short_trade_ratio_5d ?? null,
    short_trade_ratio_20d: detail.short_trade_ratio_20d ?? null,
    short_trade_qty: detail.short_trade_qty ?? null,
    short_trade_qty_5d: detail.short_trade_qty_5d ?? null,
    short_trade_qty_20d: detail.short_trade_qty_20d ?? null,
    short_trade_value_krw: detail.short_trade_value_krw ?? null,
    short_trade_value_ratio: detail.short_trade_value_ratio ?? null,
    observed_short_trade_value_ratio_pct: detail.observed_short_trade_value_ratio_pct,
    short_trade_value_40d_avg_krw: detail.short_trade_value_40d_avg_krw ?? null,
    short_trade_value_40d_multiple: detail.short_trade_value_40d_multiple ?? null,
    short_avg_price_krw: detail.short_avg_price_krw ?? null,
    net_short_balance_ratio: detail.net_short_balance_ratio ?? null,
    net_short_balance_change_5d_pct: detail.net_short_balance_change_5d_pct ?? null,
    net_short_as_of_date: detail.net_short_as_of_date ?? null,
    loan_balance: detail.loan_balance ?? null,
    loan_change_5d_pct: detail.loan_change_5d_pct ?? null,
    short_component_status: detail.short_component_status ?? null,
    net_short_component_status: detail.net_short_component_status ?? "not_collected",
    loan_component_status: detail.loan_component_status ?? null,
    short_overheat_component_status: detail.short_overheat_component_status ?? "not_collected",
    short_overheat_designated: detail.short_overheat_designated ?? null,
    short_overheat_restriction_start_date: detail.short_overheat_restriction_start_date ?? null,
    short_overheat_restriction_end_date: detail.short_overheat_restriction_end_date ?? null,
    anomaly_as_of_date: detail.anomaly_as_of_date ?? null,
    anomaly_risk_scoring_version: detail.anomaly_risk_scoring_version ?? null,
    gap20: detail.gap20 ?? null,
    gap60: detail.gap60 ?? null,
    atr: detail.atr ?? null,
    atr_definition: detail.atr_definition ?? null,
    box_width_pct: detail.box_width_pct ?? null,
    box_upper: detail.box_upper ?? null,
    box_lower: detail.box_lower ?? null,
    box_status: detail.box_status ?? null,
    vol_ratio: detail.vol_ratio ?? null,
    action_hint: detail.action_hint ?? null,
    reason: detail.reason ?? null,
    signal_reasons: detail.signal_reasons || [],
    last_event_summary: detail.last_event_summary ?? null,
    event_direction: detail.event_direction ?? null,
    event_severity: detail.event_severity ?? null,
    event_signal_level: detail.event_signal_level ?? null,
    event_updated_at: detail.event_updated_at ?? null,
    top_risks: detail.top_risks || [],
    top_catalysts: detail.top_catalysts || [],
    event_payload: detail.event_payload
      ? {
          code: detail.event_payload.code ?? detail.code,
          name: detail.event_payload.name ?? detail.name,
          last_updated_at: detail.event_payload.last_updated_at ?? detail.event_updated_at ?? null,
          last_event_summary: detail.event_payload.last_event_summary ?? detail.last_event_summary ?? null,
          event_direction: detail.event_payload.event_direction ?? detail.event_direction ?? null,
          event_severity: detail.event_payload.event_severity ?? detail.event_severity ?? null,
          event_signal_level: detail.event_payload.event_signal_level ?? detail.event_signal_level ?? null,
          direct_events: detail.event_payload.direct_events || [],
          sector_events: detail.event_payload.sector_events || [],
          macro_events: detail.event_payload.macro_events || [],
          top_risks: detail.event_payload.top_risks || detail.top_risks || [],
          top_catalysts: detail.event_payload.top_catalysts || detail.top_catalysts || [],
          total_events: detail.event_payload.total_events ?? null,
        }
      : null,
  };
}
