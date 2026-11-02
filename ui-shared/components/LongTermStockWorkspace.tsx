import { useEffect, useMemo, useState, type CSSProperties, type ReactNode } from "react";
import { normalizePublicLongTermBoard, normalizePublicLongTermTaxonomy } from "../adapters/publicReadModels";
import type { PublicLongTermBoard, PublicLongTermCandidate, PublicLongTermTaxonomy } from "../types/publicLongterm";
import { formatDateTime, formatInteger, formatNumber } from "../utils/formatters";
import { formatPublicIndustryLabel } from "../utils/publicLabels";
import { PublicPageSummary } from "./PublicPageSummary";
import { PublicPagination, PUBLIC_LIST_PAGE_SIZE } from "./PublicPagination";
import { EmptyState } from "./EmptyState";
import { buildIndustryRows, buildTrendState, LongTermIndustryExplorer, renderSelectedIndustryFlow } from "./LongTermIndustryExplorer";
import { PublicInfoHint } from "./PublicInfoHint";
import { MobileResearchRow } from "./MobileResearchRow";
import { ResizableGridHeader, useResizableTableColumns, type ResizableColumnSpec } from "./ResizableTableHeader";

const LONGTERM_SCORE_WEIGHTS = {
  industryTurnaround: 60,
  stockRecovery: 25,
  liquidityStability: 15,
} as const;

const INDUSTRY_STOCK_PAGE_SIZE = PUBLIC_LIST_PAGE_SIZE;
const LONGTERM_QUERY_KEYS = {
  search: "stock_q",
  sort: "stock_sort",
  direction: "stock_dir",
  page: "stock_page",
  subIndustry: "sub_industry",
} as const;
const LONGTERM_STOCK_COLUMNS: ResizableColumnSpec[] = [
  { key: "stock", initialWidth: 150, minWidth: 112, maxWidth: 300 },
  { key: "relative", initialWidth: 340, minWidth: 240, maxWidth: 560 },
  { key: "stability", initialWidth: 230, minWidth: 170, maxWidth: 420 },
  { key: "judgment", initialWidth: 250, minWidth: 180, maxWidth: 440 },
];

const LONGTERM_STOCK_COLUMN_HELP: Record<string, string> = {
  stock: "선택한 산업에 속한 종목명과 거래소 종목코드입니다.",
  relative: "종목 수익률에서 같은 산업의 평균 수익률을 뺀 기간별 차이입니다. 예: +4%p면 산업 평균보다 4%p 높았습니다.",
  stability: "14일 ATR, 거래량, 거래대금 등 가격·거래 안정성 근거를 요약합니다. 높음·낮음은 수익 보장이 아닙니다.",
  judgment: "현재 산업 상태와 종목 회복 흐름을 합쳐 정리한 연구 판단입니다. 주문이나 매수·매도 확정 지시가 아닙니다.",
};
const COMPARISON_HORIZONS = [
  { label: "12M", excessKey: "industry_excess_return_12m_pct" },
  { label: "6M", excessKey: "industry_excess_return_6m_pct" },
  { label: "3M", excessKey: "industry_excess_return_3m_pct" },
  { label: "1M", excessKey: "industry_excess_return_1m_pct", compareKey: "industry_excess_return_3m_pct" },
  { label: "5D", excessKey: "industry_excess_return_5d_pct", compareKey: "industry_excess_return_1m_pct" },
] as const;

type ComparisonExcessKey = (typeof COMPARISON_HORIZONS)[number]["excessKey"];
export type StockSortKey = "judgment" | "relative" | "stability";
export type StockSortDirection = "desc" | "asc";

const CLASSIFICATION_REVIEW_FLAGS = new Set([
  "low_classification_confidence",
  "industry_classification_missing",
  "sub_industry_missing",
  "manual_review_required",
  "classification_confidence_block",
  "manual_review_block",
]);

const DATA_BLOCK_FLAGS = new Set([
  "daily_cache_missing",
  "insufficient_12m_history",
  "data_readiness_block",
]);

function numberValue(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function normalizeIndustrySelectionKey(value: string | null | undefined) {
  const text = String(value || "").trim();
  if (!text) return "other";
  const key = text.replace(/[\s\/-]+/g, "_").toLowerCase();
  return /^unclassified_\d{6}$/.test(key) ? "other" : key;
}

export function isUnclassifiedIndustrySelection(value: string | null | undefined) {
  const normalized = normalizeIndustrySelectionKey(value);
  return normalized === "other" || normalized === "none" || normalized === "ungrouped" || normalized === "기타_미분류";
}

function chunkItems<T>(items: T[], size: number) {
  const pages: T[][] = [];
  for (let index = 0; index < items.length; index += size) {
    pages.push(items.slice(index, index + size));
  }
  return pages;
}


function readLongTermSearchParam(key: string) {
  if (typeof window === "undefined") return "";
  return new URLSearchParams(window.location.search).get(key) || "";
}

function readLongTermSort(): StockSortKey {
  const value = readLongTermSearchParam(LONGTERM_QUERY_KEYS.sort);
  return value === "relative" || value === "stability" || value === "judgment" ? value : "judgment";
}

function readLongTermSortDirection(): StockSortDirection {
  return readLongTermSearchParam(LONGTERM_QUERY_KEYS.direction) === "asc" ? "asc" : "desc";
}

function readLongTermPageIndex() {
  const value = Number.parseInt(readLongTermSearchParam(LONGTERM_QUERY_KEYS.page), 10);
  return Number.isFinite(value) && value > 0 ? value - 1 : 0;
}

export function normalizeCandidateSearch(value: string) {
  return value.trim().toLocaleLowerCase("ko-KR").replace(/\s+/g, "");
}

export function candidateMatchesSearch(candidate: PublicLongTermCandidate, query: string) {
  if (!query) return true;
  return [
    candidate.name,
    candidate.code,
    candidate.industry,
    candidate.sub_industry,
    ...(candidate.linked_themes || []),
  ].some((value) => normalizeCandidateSearch(String(value || "")).includes(query));
}

function candidateFlags(candidate: PublicLongTermCandidate) {
  return new Set(
    [...(candidate.risk_flags || []), ...(candidate.score_entry_blockers || []), candidate.score_state || ""]
      .map((item) => String(item || "").trim())
      .filter(Boolean),
  );
}

function isClassificationReviewCandidate(candidate: PublicLongTermCandidate) {
  const flags = candidateFlags(candidate);
  return [...CLASSIFICATION_REVIEW_FLAGS].some((flag) => flags.has(flag));
}

function isDataBlockedCandidate(candidate: PublicLongTermCandidate) {
  const flags = candidateFlags(candidate);
  return candidate.score_state === "data_check" || [...DATA_BLOCK_FLAGS].some((flag) => flags.has(flag));
}

function candidateCompositeScore(candidate: PublicLongTermCandidate) {
  const serverScore = numberValue(candidate.longterm_score);
  if (serverScore !== null) return serverScore;

  const stockRecovery = numberValue(candidate.stock_recovery_score) ?? 0;
  const industryTurnaround = numberValue(candidate.industry_turnaround_score) ?? 0;
  const liquidityStability = numberValue(candidate.liquidity_risk_score) ?? 0;
  const anomalyRiskPenalty = numberValue(candidate.anomaly_risk_penalty) ?? 0;
  return (
    industryTurnaround * LONGTERM_SCORE_WEIGHTS.industryTurnaround
    + stockRecovery * LONGTERM_SCORE_WEIGHTS.stockRecovery
    + liquidityStability * LONGTERM_SCORE_WEIGHTS.liquidityStability
  ) / 100 - anomalyRiskPenalty;
}

function compareMainCandidates(left: PublicLongTermCandidate, right: PublicLongTermCandidate) {
  const blockedDelta = Number(isDataBlockedCandidate(left)) - Number(isDataBlockedCandidate(right));
  if (blockedDelta !== 0) return blockedDelta;

  const scoreDelta = candidateCompositeScore(right) - candidateCompositeScore(left);
  if (scoreDelta !== 0) return scoreDelta;

  const recoveryDelta = (right.stock_recovery_score ?? Number.NEGATIVE_INFINITY) - (left.stock_recovery_score ?? Number.NEGATIVE_INFINITY);
  if (recoveryDelta !== 0) return recoveryDelta;

  const industryDelta = (right.industry_turnaround_score ?? Number.NEGATIVE_INFINITY) - (left.industry_turnaround_score ?? Number.NEGATIVE_INFINITY);
  if (industryDelta !== 0) return industryDelta;

  return String(left.code || "").localeCompare(String(right.code || ""));
}

function formatSignedPercentPoint(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null) return null;
  return `${numeric > 0 ? "+" : ""}${formatNumber(numeric, 1)}%p`;
}

function formatPeriodValues(values: Array<[string, number | null | undefined]>) {
  const parts = values.flatMap(([label, value]) => {
    const formatted = formatSignedPercentPoint(value);
    return formatted ? [`${label} ${formatted}`] : [];
  });
  return parts.length ? parts.join(" · ") : null;
}

function countPositive(values: Array<number | null | undefined>) {
  return values.map(numberValue).filter((value): value is number => value !== null && value > 0).length;
}

function countNegative(values: Array<number | null | undefined>) {
  return values.map(numberValue).filter((value): value is number => value !== null && value < 0).length;
}

function buildIndustryPersistenceScore(row: NonNullable<PublicLongTermTaxonomy["industries"]>[number] | null | undefined) {
  const explicit = numberValue(row?.persistence_3m_score);
  if (explicit !== null) return explicit;
  const r3 = numberValue(row?.excess_return_3m_pct);
  const r6 = numberValue(row?.excess_return_6m_pct);
  const r12 = numberValue(row?.excess_return_12m_pct);
  let score = 0;
  if (r3 !== null && r3 > 0) score += 1;
  if (r6 !== null && r6 > 0) score += 1;
  if (r3 !== null && r12 !== null && r3 > r12) score += 1;
  return score;
}

export function buildSelectedIndustryTrend(row: NonNullable<PublicLongTermTaxonomy["industries"]>[number] | null | undefined) {
  if (!row) return { label: "혼조 구간", tone: "mixed" as const };
  return buildTrendState({
    return5d: row.excess_return_5d_pct,
    return1m: row.excess_return_1m_pct,
    return3m: row.excess_return_3m_pct,
    return6m: row.excess_return_6m_pct,
    return12m: row.excess_return_12m_pct,
    persistenceScore: buildIndustryPersistenceScore(row),
    industryTurnaroundScore: row.industry_turnaround_score,
    leaderRatio: row.leader_ratio,
    leaderCount: row.leader_count,
  });
}

function trendPosition(candidate: PublicLongTermCandidate) {
  if (candidate.above_ma120 === true) return "120일선 위";
  if (candidate.above_ma120 === false) return "120일선 아래";
  return "장기선 확인";
}

function scoreTone(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null) return "mixed";
  if (numeric >= 75) return "positive";
  if (numeric >= 55) return "watch";
  return "weak";
}

function stabilityLabel(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null) return null;
  if (numeric >= 75) return "안정";
  if (numeric >= 55) return "보통";
  return "변동 큼";
}

function formatMoneyKrw(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null || numeric <= 0) return null;
  if (numeric >= 100000000) return `${formatNumber(numeric / 100000000, 0)}억`;
  if (numeric >= 10000000) return `${formatNumber(numeric / 10000000, 0)}천만`;
  return `${formatNumber(numeric, 0)}`;
}

function atrKeyword(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null) return null;
  if (numeric <= 3) return "14일 ATR 낮음";
  if (numeric <= 6) return "14일 ATR 보통";
  return "14일 ATR 높음";
}

export function volumeKeyword(candidate: PublicLongTermCandidate) {
  const volumeRatio = numberValue(candidate.vol_ratio);
  const averageVolume = numberValue(candidate.avg_volume_20);
  if (volumeRatio !== null) {
    if (volumeRatio >= 1.6) return "거래량 유입";
    if (volumeRatio >= 0.9) return "거래량 보통";
    return "거래량 얕음";
  }
  if (averageVolume !== null && averageVolume >= 1000000) return "거래량 풍부";
  if (averageVolume !== null && averageVolume >= 200000) return "거래량 보통";
  if (averageVolume !== null) return "거래량 얕음";
  return null;
}

function tradingValueKeyword(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null) return null;
  if (numeric >= 30000000000) return "거래대금 충분";
  if (numeric >= 10000000000) return "거래대금 보통";
  return "거래대금 얕음";
}

function relativeFlowScore(candidate: PublicLongTermCandidate) {
  return (
    (numberValue(candidate.industry_excess_return_12m_pct) ?? 0) * 1.4 +
    (numberValue(candidate.industry_excess_return_6m_pct) ?? 0) * 1.2 +
    (numberValue(candidate.industry_excess_return_3m_pct) ?? 0) * 1.0 +
    (numberValue(candidate.industry_excess_return_1m_pct) ?? 0) * 0.8 +
    (numberValue(candidate.industry_excess_return_5d_pct) ?? 0) * 0.6
  );
}

function stabilityScore(candidate: PublicLongTermCandidate) {
  const liquidity = numberValue(candidate.liquidity_risk_score) ?? 0;
  const atr = numberValue(candidate.atr);
  const atrScore = atr === null ? 0 : atr <= 3 ? 12 : atr <= 6 ? 7 : 1;
  const value = numberValue(candidate.avg_trading_value_20);
  const valueScore = value === null ? 0 : value >= 30000000000 ? 12 : value >= 10000000000 ? 7 : 2;
  return liquidity + atrScore + valueScore;
}

function relativeFlowKeyword(label: string, excess: number | null, previous: number | null) {
  if (excess === null) return null;
  if ((label === "1M" || label === "5D") && previous !== null) {
    if (excess > previous + 1) return `${label} 개선`;
    if (excess < previous - 1) return `${label} 둔화`;
  }
  if (excess >= 3) return `${label} 우위`;
  if (excess <= -3) return `${label} 열세`;
  return `${label} 중립`;
}

function buildRelativeFlowProfile(candidate: PublicLongTermCandidate) {
  const score = relativeFlowScore(candidate);
  const positives = countPositive([
    candidate.industry_excess_return_12m_pct,
    candidate.industry_excess_return_6m_pct,
    candidate.industry_excess_return_3m_pct,
    candidate.industry_excess_return_1m_pct,
    candidate.industry_excess_return_5d_pct,
  ]);
  const negatives = countNegative([
    candidate.industry_excess_return_12m_pct,
    candidate.industry_excess_return_6m_pct,
    candidate.industry_excess_return_3m_pct,
    candidate.industry_excess_return_1m_pct,
    candidate.industry_excess_return_5d_pct,
  ]);
  const keywords = COMPARISON_HORIZONS.map((horizon) => {
    const excess = numberValue(candidate[horizon.excessKey as ComparisonExcessKey]);
    const previous = "compareKey" in horizon ? numberValue(candidate[horizon.compareKey as ComparisonExcessKey]) : null;
    return relativeFlowKeyword(horizon.label, excess, previous);
  }).filter((keyword): keyword is string => Boolean(keyword));

  if (positives >= 4 && score > 12) {
    return {
      label: "산업 대비 강함",
      tone: "positive" as const,
      score,
      keywords,
      detail: formatPeriodValues([["3M", candidate.industry_excess_return_3m_pct], ["1M", candidate.industry_excess_return_1m_pct]]),
    };
  }
  if ((numberValue(candidate.industry_excess_return_1m_pct) ?? -99) > 0 && (numberValue(candidate.industry_excess_return_5d_pct) ?? -99) > 0) {
    return {
      label: "단기 회복",
      tone: "watch" as const,
      score,
      keywords,
      detail: formatPeriodValues([["1M", candidate.industry_excess_return_1m_pct], ["5D", candidate.industry_excess_return_5d_pct]]),
    };
  }
  if (negatives >= 4 || score < -12) {
    return {
      label: "산업 대비 약함",
      tone: "weak" as const,
      score,
      keywords,
      detail: formatPeriodValues([["3M", candidate.industry_excess_return_3m_pct], ["1M", candidate.industry_excess_return_1m_pct]]),
    };
  }
  return {
    label: hasEqualIndustryReturns(candidate) ? "산업과 같은 수준" : "혼조 흐름",
    tone: "mixed" as const,
    score,
    keywords,
    detail: formatPeriodValues([["6M", candidate.industry_excess_return_6m_pct], ["3M", candidate.industry_excess_return_3m_pct]]),
  };
}

export function buildStabilityProfile(candidate: PublicLongTermCandidate) {
  const liquidity = stabilityLabel(candidate.liquidity_risk_score);
  const tradingValue = formatMoneyKrw(candidate.avg_trading_value_20);
  const detailParts = [
    numberValue(candidate.atr) === null ? null : `14일 ATR ${formatNumber(candidate.atr, 1)}%`,
    tradingValue ? `거래대금 ${tradingValue}` : null,
    (numberValue(candidate.anomaly_risk_penalty) ?? 0) > 0
      ? `공매도·대차 감점 -${formatNumber(candidate.anomaly_risk_penalty, 1)}`
      : null,
  ].filter((item): item is string => Boolean(item));
  return {
    label: liquidity,
    tone: scoreTone(candidate.liquidity_risk_score),
    score: stabilityScore(candidate),
    keywords: [atrKeyword(candidate.atr), volumeKeyword(candidate), tradingValueKeyword(candidate.avg_trading_value_20)].filter((item): item is string => Boolean(item)),
    detail: detailParts.length ? detailParts.join(" · ") : null,
  };
}

function judgmentPriority(label: string) {
  const priorities: Record<string, number> = {
    "강한 흐름 유지": 9,
    "회복 흐름 동참": 8,
    "먼저 돌아서는 중": 8,
    "산업보다 강한 편": 7,
    "덜 약하게 버팀": 6,
    "회복 신호 확인": 5,
    "확인 더 필요": 4,
    "최근 힘 약화": 4,
    "방향 섞여 있음": 3,
    "산업과 같은 수준": 3,
    "낙폭·변동성 부담": 2,
    "지금 추격 부담": 2,
    "약한 흐름 지속": 1,
    "아직 반응 약함": 1,
    "전환 신호 약함": 1,
    "우선 제외 구간": 0,
  };
  return priorities[label] ?? 0;
}

function judgmentDescription(label: string) {
  const descriptions: Record<string, string> = {
    "산업과 같은 수준": "공개된 모든 기간의 산업 대비 수익률이 0.00%p입니다. 산업 내 종목이 하나라면 자기 자신과의 비교이므로 상대적 강약을 판단할 수 없습니다.",
    "강한 흐름 유지": "산업도 강하고 종목도 계속 앞서는 흐름",
    "산업보다 강한 편": "선두권은 아니어도 같은 산업 안에서 강함",
    "최근 힘 약화": "산업 흐름보다 최근 1M/5D 힘이 꺾임",
    "낙폭·변동성 부담": "6개월 최대 낙폭이 -45% 이하이거나 60일 변동성이 120% 이상",
    "회복 흐름 동참": "산업 회복에 종목도 같이 붙는 중",
    "회복 신호 확인": "회복 조짐은 있지만 아직 더 확인 필요",
    "아직 반응 약함": "산업은 회복 중인데 종목 반응은 약함",
    "먼저 돌아서는 중": "산업 전환 초입에서 먼저 움직이는 종목",
    "덜 약하게 버팀": "종목 자체는 약해도 산업 안에서는 덜 무너짐",
    "확인 더 필요": "반응은 있으나 방향 확정은 이른 구간",
    "전환 신호 약함": "산업 전환 수혜가 아직 거의 안 보임",
    "지금 추격 부담": "이미 많이 오른 뒤라 새로 따라붙기 부담",
    "약한 흐름 지속": "산업도 약하고 종목도 약한 흐름",
    "우선 제외 구간": "비교 우선순위에서 뒤로 미루는 구간",
    "방향 섞여 있음": "좋고 나쁨을 아직 단정하기 어려움",
  };
  return descriptions[label] || "산업 상태와 종목 흐름을 함께 본 판단";
}

function hasEqualIndustryReturns(candidate: PublicLongTermCandidate) {
  return COMPARISON_HORIZONS.every(horizon => {
    const value = numberValue(candidate[horizon.excessKey as ComparisonExcessKey]);
    return value !== null && Math.abs(value) < 0.005;
  });
}

function stockJudgment(candidate: PublicLongTermCandidate, trendLabel: string) {
  if (hasEqualIndustryReturns(candidate)) return { label: "산업과 같은 수준", tone: "mixed" as const };
  const recentPositive = countPositive([candidate.return_5d_pct, candidate.return_1m_pct]);
  const recentNegative = countNegative([candidate.return_5d_pct, candidate.return_1m_pct]);
  const industryRecentPositive = countPositive([
    candidate.industry_excess_return_5d_pct,
    candidate.industry_excess_return_1m_pct,
    candidate.industry_excess_return_3m_pct,
  ]);
  const industryRecentNegative = countNegative([candidate.industry_excess_return_5d_pct, candidate.industry_excess_return_1m_pct]);
  const drawdown = numberValue(candidate.max_drawdown_6m_pct);
  const volatility = numberValue(candidate.volatility_60d_pct);
  const stableRisk = (drawdown === null || drawdown > -45) && (volatility === null || volatility < 120);
  const aboveLongTrend = candidate.above_ma120 === true;
  const recentAbsoluteWeak = countNegative([candidate.return_3m_pct, candidate.return_1m_pct, candidate.return_5d_pct]) >= 2;

  if (trendLabel === "상승 추세") {
    if (recentNegative > 0 || industryRecentNegative > 0) return { label: "최근 힘 약화", tone: "watch" as const };
    if (!stableRisk) return { label: "낙폭·변동성 부담", tone: "watch" as const };
    if (industryRecentPositive >= 2 && aboveLongTrend) return { label: "강한 흐름 유지", tone: "positive" as const };
    return { label: "산업보다 강한 편", tone: "mixed" as const };
  }

  if (trendLabel === "회복 진행") {
    if (recentPositive >= 2 && (aboveLongTrend || industryRecentPositive >= 2)) return { label: "회복 흐름 동참", tone: "positive" as const };
    if (recentPositive >= 1 || industryRecentPositive >= 1) return { label: "회복 신호 확인", tone: "watch" as const };
    return { label: "아직 반응 약함", tone: "weak" as const };
  }

  if (trendLabel === "전환 초입") {
    if (recentAbsoluteWeak && industryRecentPositive >= 2) return { label: "덜 약하게 버팀", tone: "watch" as const };
    if (recentPositive >= 2 && industryRecentPositive >= 2) return { label: "먼저 돌아서는 중", tone: "positive" as const };
    if (recentPositive >= 1 || industryRecentPositive >= 1) return { label: "확인 더 필요", tone: "watch" as const };
    return { label: "전환 신호 약함", tone: "weak" as const };
  }

  if (trendLabel === "과열 후 둔화") {
    if (recentNegative > 0 || industryRecentNegative > 0) return { label: "최근 힘 약화", tone: "weak" as const };
    if (stableRisk && (industryRecentPositive >= 1 || aboveLongTrend)) return { label: "덜 약하게 버팀", tone: "positive" as const };
    return { label: "지금 추격 부담", tone: "watch" as const };
  }

  if (trendLabel === "약세 지속") {
    if (recentPositive >= 1 && industryRecentPositive >= 1 && stableRisk) return { label: "회복 신호 확인", tone: "watch" as const };
    if (recentNegative > 0 || industryRecentNegative > 0) return { label: "약한 흐름 지속", tone: "weak" as const };
    return { label: "우선 제외 구간", tone: "weak" as const };
  }

  if (industryRecentPositive >= 2 && recentPositive >= 1) return { label: "산업보다 강한 편", tone: "positive" as const };
  if (recentNegative > 0 || industryRecentNegative > 0) return { label: "최근 힘 약화", tone: "weak" as const };
  return { label: "방향 섞여 있음", tone: "mixed" as const };
}

export function buildJudgmentMeta(candidate: PublicLongTermCandidate, trendLabel: string) {
  const judgment = stockJudgment(candidate, trendLabel);
  const position = trendPosition(candidate);
  const relative = buildRelativeFlowProfile(candidate);
  const keywords = [position, relative.label];
  if (trendLabel === "전환 초입" && (numberValue(candidate.industry_turnaround_score) ?? 0) >= 60) {
    return {
      ...judgment,
      priority: judgmentPriority(judgment.label),
      emphasis: "산업 전환",
      emphasisTone: "watch" as const,
      keywords,
      description: judgmentDescription(judgment.label),
      title: judgmentDescription(judgment.label),
    };
  }
  if (trendLabel === "회복 진행" && (numberValue(candidate.stock_recovery_score) ?? 0) >= 60) {
    return {
      ...judgment,
      priority: judgmentPriority(judgment.label),
      emphasis: "회복 확인",
      emphasisTone: "positive" as const,
      keywords,
      description: judgmentDescription(judgment.label),
      title: judgmentDescription(judgment.label),
    };
  }
  return {
    ...judgment,
    priority: judgmentPriority(judgment.label),
    emphasis: null,
    emphasisTone: "mixed" as const,
    keywords,
    description: judgmentDescription(judgment.label),
    title: judgmentDescription(judgment.label),
  };
}

function compareNullableDesc(left: number | null, right: number | null) {
  if (left === null && right === null) return 0;
  if (left === null) return 1;
  if (right === null) return -1;
  return right - left;
}

function compareNullableAsc(left: number | null, right: number | null) {
  if (left === null && right === null) return 0;
  if (left === null) return 1;
  if (right === null) return -1;
  return left - right;
}

function compareCandidateIdentity(left: PublicLongTermCandidate, right: PublicLongTermCandidate) {
  const leftKey = left.code || left.name || "";
  const rightKey = right.code || right.name || "";
  return leftKey.localeCompare(rightKey, "ko-KR");
}

function compareStabilityEvidence(left: PublicLongTermCandidate, right: PublicLongTermCandidate) {
  const valueDelta = compareNullableDesc(numberValue(left.avg_trading_value_20), numberValue(right.avg_trading_value_20));
  if (valueDelta !== 0) return valueDelta;
  const volumeDelta = compareNullableDesc(numberValue(left.vol_ratio), numberValue(right.vol_ratio));
  if (volumeDelta !== 0) return volumeDelta;
  const averageVolumeDelta = compareNullableDesc(numberValue(left.avg_volume_20), numberValue(right.avg_volume_20));
  if (averageVolumeDelta !== 0) return averageVolumeDelta;
  const atrDelta = compareNullableAsc(numberValue(left.atr), numberValue(right.atr));
  if (atrDelta !== 0) return atrDelta;
  return compareCandidateIdentity(left, right);
}

export function compareCandidatesBySort(
  left: PublicLongTermCandidate,
  right: PublicLongTermCandidate,
  trendLabel: string,
  sortKey: StockSortKey,
) {
  if (sortKey === "judgment") {
    const judgmentDelta = buildJudgmentMeta(right, trendLabel).priority - buildJudgmentMeta(left, trendLabel).priority;
    if (judgmentDelta !== 0) return judgmentDelta;
    const relativeDelta = buildRelativeFlowProfile(right).score - buildRelativeFlowProfile(left).score;
    if (relativeDelta !== 0) return relativeDelta;
    return compareMainCandidates(left, right);
  }
  if (sortKey === "relative") {
    const delta = buildRelativeFlowProfile(right).score - buildRelativeFlowProfile(left).score;
    if (delta !== 0) return delta;
    return compareMainCandidates(left, right);
  }
  if (sortKey === "stability") {
    const evidenceDelta = compareStabilityEvidence(left, right);
    if (evidenceDelta !== 0) return evidenceDelta;
    const delta = buildStabilityProfile(right).score - buildStabilityProfile(left).score;
    if (delta !== 0) return delta;
    return compareMainCandidates(left, right);
  }
  return compareMainCandidates(left, right);
}

function applySortDirection(result: number, direction: StockSortDirection) {
  return direction === "asc" ? -result : result;
}

function renderEvidenceCell(primary?: string | null, secondary?: string | null, tertiary?: string | null) {
  if (!primary && !secondary && !tertiary) return null;
  return (
    <div className="longterm-evidence-cell">
      {primary ? <strong>{primary}</strong> : null}
      {secondary ? <small>{secondary}</small> : null}
      {tertiary ? <small>{tertiary}</small> : null}
    </div>
  );
}

function relativeValueTone(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null) return "empty";
  if (numeric >= 3) return "positive";
  if (numeric <= -3) return "weak";
  return "flat";
}

function renderComparisonCell(candidate: PublicLongTermCandidate) {
  const availableHorizons = COMPARISON_HORIZONS.flatMap((horizon) => {
    const excess = numberValue(candidate[horizon.excessKey as ComparisonExcessKey]);
    return excess === null ? [] : [{ horizon, excess }];
  });
  if (!availableHorizons.length) return null;

  return (
    <div className="longterm-comparison-cell" aria-label={`${candidate.name || candidate.code} 상대 흐름`}>
      <span className="longterm-flow-caption">산업 평균 대비 수익률 차이</span>
      <span className="longterm-flow-values">
        {availableHorizons.map(({ horizon, excess }) => (
          <span key={horizon.label} className={`longterm-flow-value is-${relativeValueTone(excess)}`}>
            <b>{horizon.label}</b>
            <strong>{formatSignedPercentPoint(excess)}</strong>
          </span>
        ))}
      </span>
    </div>
  );
}

function renderMockCandidateRow(
  candidate: PublicLongTermCandidate,
  trendLabel: string,
  candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string,
) {
  const stability = buildStabilityProfile(candidate);

  return (
    <article className="longterm-candidate-mockup-row longterm-ranking-row" key={candidate.code}>
      <div className="longterm-ranking-stock">
        {renderStockName(candidate, candidateHrefBuilder)}
      </div>
      <div className="longterm-ranking-relative">{renderComparisonCell(candidate)}</div>
      <div className="longterm-ranking-stability">
        {renderEvidenceCell(stability.label ? `안정성 ${stability.label}` : null, stability.keywords.length ? stability.keywords.join(" · ") : null, stability.detail)}
      </div>
      <div className="longterm-ranking-judgment">{renderJudgmentCell(candidate, trendLabel)}</div>
    </article>
  );
}

function renderJudgmentCell(candidate: PublicLongTermCandidate, trendLabel: string) {
  const judgment = buildJudgmentMeta(candidate, trendLabel);
  return (
    <div className="longterm-decision-cell" title={judgment.title}>
      <span className={`longterm-decision-badge is-${judgment.tone}`}>{judgment.label}</span>
      <small>{judgment.description}</small>
    </div>
  );
}

function renderStockName(candidate: PublicLongTermCandidate, candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string) {
  const title = (
    <span className="longterm-stock-meta">
      <strong>{candidate.name || candidate.code}</strong>
      <small>{candidate.code}</small>
      {candidate.sub_industry ? <small>{candidate.sub_industry}</small> : null}
    </span>
  );

  const href = candidateHrefBuilder?.(candidate);
  return href ? <a href={href}>{title}</a> : title;
}

function renderMobileCandidateRow(
  candidate: PublicLongTermCandidate,
  trendLabel: string,
  candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string,
) {
  const href = candidateHrefBuilder?.(candidate);
  const judgment = buildJudgmentMeta(candidate, trendLabel);
  const stability = buildStabilityProfile(candidate);
  return (
    <article className="longterm-mobile-candidate-row" key={candidate.code}>
      <div className="longterm-mobile-candidate-main">
        {renderStockName(candidate, candidateHrefBuilder)}
        <span className={`longterm-decision-badge is-${judgment.tone}`}>{judgment.label}</span>
      </div>
      {renderComparisonCell(candidate)}
      {stability.label || stability.keywords.length ? (
        <div className="longterm-mobile-risk-line">
          {stability.label ? <span>{`안정성 ${stability.label}`}</span> : null}
          {stability.keywords.length ? <small>{stability.keywords.join(" · ")}</small> : null}
        </div>
      ) : null}
      <small className="longterm-mobile-judge-line">{judgment.description}</small>
      {href ? (
        <a className="longterm-mobile-candidate-action" href={href} aria-label={`${candidate.name || candidate.code} 상세 보기`}>
          상세
        </a>
      ) : null}
    </article>
  );
}

function renderPublicMobileCandidateRow(
  candidate: PublicLongTermCandidate,
  trendLabel: string,
  sortKey: StockSortKey,
  candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string,
) {
  const href = candidateHrefBuilder?.(candidate);
  const judgment = buildJudgmentMeta(candidate, trendLabel);
  const stability = buildStabilityProfile(candidate);
  const sortEvidence = sortKey === "stability"
    ? `20일 평균 거래대금 ${formatMoneyKrw(candidate.avg_trading_value_20) ?? "미관측"}${numberValue(candidate.avg_trading_value_20) === null ? "" : "원"}`
    : sortKey === "relative" ? `기간 종합 ${formatNumber(buildRelativeFlowProfile(candidate).score, 1)}점` : judgment.label;
  return (
    <MobileResearchRow className={sortKey === "judgment" ? "mobile-research-summary-repeated" : ""} key={candidate.code} name={candidate.name || candidate.code} code={candidate.code}
      value={formatSignedPercentPoint(candidate.industry_excess_return_3m_pct) ?? "미관측"}
      valueLabel="3개월 산업 평균 대비 차이" secondary={sortEvidence}
      action={href ? <a href={href} aria-label={`${candidate.name || candidate.code} 상세 차트`}>상세 차트 <span aria-hidden="true">→</span></a> : undefined}>
      <p className="mobile-research-section-label">산업 평균 대비 · %p</p>
      <dl className="mobile-research-metrics" aria-label="기간별 산업 평균 대비 수익률 차이">
        {candidate.sub_industry ? <div><dt>세부 업종</dt><dd>{candidate.sub_industry}</dd></div> : null}
        {COMPARISON_HORIZONS.map(horizon => <div key={horizon.label}><dt>{horizon.label}</dt><dd>{formatSignedPercentPoint(candidate[horizon.excessKey]) ?? "미관측"}</dd></div>)}
        <div><dt>흐름</dt><dd><PublicInfoHint label={judgment.label} detail={judgment.description}>{judgment.label} ⓘ</PublicInfoHint></dd></div>
        <div><dt>안정성</dt><dd><PublicInfoHint label="안정성" detail={<>{stability.keywords.join(" · ")} {stability.detail}</>}>{stability.label || "미관측"} ⓘ</PublicInfoHint></dd></div>
      </dl>
    </MobileResearchRow>
  );
}

function renderSortHeader(
  key: StockSortKey,
  label: string,
  sortKey: StockSortKey,
  sortDirection: StockSortDirection,
  onSortChange: (value: StockSortKey) => void,
  title: string,
) {
  const isActive = sortKey === key;
  return (
    <button
      type="button"
      className={`longterm-table-sort${isActive ? " is-active" : ""}`}
      aria-pressed={isActive}
      data-sort-direction={isActive ? sortDirection : undefined}
      title={title}
      onClick={() => onSortChange(key)}
    >
      {label}
    </button>
  );
}

function CandidateTable({
  candidates,
  trendLabel,
  sortKey,
  sortDirection,
  onSortChange,
  candidateHrefBuilder,
  compactPublicMobile = false,
}: {
  candidates: PublicLongTermCandidate[];
  trendLabel: string;
  sortKey: StockSortKey;
  sortDirection: StockSortDirection;
  onSortChange: (value: StockSortKey) => void;
  candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string;
  compactPublicMobile?: boolean;
}) {
  const resizable = useResizableTableColumns(LONGTERM_STOCK_COLUMNS);
  const rankingColumnsWidth = LONGTERM_STOCK_COLUMNS.reduce((total, column) => total + resizable.widthFor(column.key), 0);
  const gridStyle = {
    "--longterm-stock-column": `${resizable.widthFor("stock")}px`,
    "--longterm-relative-column": `${resizable.widthFor("relative")}px`,
    "--longterm-stability-column": `${resizable.widthFor("stability")}px`,
    "--longterm-judgment-column": `${resizable.widthFor("judgment")}px`,
    "--longterm-ranking-width": `calc(${rankingColumnsWidth}px + ${(LONGTERM_STOCK_COLUMNS.length - 1) * 0.55}rem)`,
  } as CSSProperties;
  const renderGridHeader = (key: string, label: string, content?: ReactNode) => (
    <ResizableGridHeader
      columnKey={key}
      label={label}
      help={LONGTERM_STOCK_COLUMN_HELP[key]}
      onResizeStart={(event) => resizable.startResize(key, event)}
      onResizeKeyDown={(event) => resizable.handleResizeKeyDown(key, event)}
      onResetWidth={() => resizable.resetWidth(key)}
    >
      {content ?? label}
    </ResizableGridHeader>
  );
  return (
    <div className="table-shell longterm-ranking-shell longterm-ranking-mockup-shell is-resizable-grid" style={gridStyle}>
      <div className="longterm-ranking-table">
        <div className="longterm-ranking-head">
          {renderGridHeader("stock", "종목")}
          {renderGridHeader("relative", "상대 흐름", renderSortHeader("relative", "상대 흐름", sortKey, sortDirection, onSortChange, "산업 대비 기간별 강약 순서"))}
          {renderGridHeader("stability", "안정성", renderSortHeader("stability", "안정성", sortKey, sortDirection, onSortChange, "14일 ATR(종가 대비, %) · 거래량 · 거래대금 기준 안정성 순서"))}
          {renderGridHeader("judgment", "판단", renderSortHeader("judgment", "판단", sortKey, sortDirection, onSortChange, `${trendLabel} 기준 판단 순서`))}
        </div>
        <div className="longterm-ranking-mockup-list">
          {candidates.map((candidate) => renderMockCandidateRow(candidate, trendLabel, candidateHrefBuilder))}
        </div>
      </div>
      <div className="longterm-mobile-candidate-list">
        {compactPublicMobile ? <div className="mobile-list-column-head"><span>종목</span><PublicInfoHint label="3개월 산업 대비" detail={LONGTERM_STOCK_COLUMN_HELP.relative}>3개월 산업 대비</PublicInfoHint></div> : null}
        {candidates.map((candidate) => (
          compactPublicMobile
            ? renderPublicMobileCandidateRow(candidate, trendLabel, sortKey, candidateHrefBuilder)
            : renderMobileCandidateRow(candidate, trendLabel, candidateHrefBuilder)
        ))}
      </div>
    </div>
  );
}

function renderListPageButtons({
  pages,
  activeIndex,
  onSelect,
  label,
}: {
  pages: unknown[][];
  activeIndex: number;
  onSelect: (index: number) => void;
  label: string;
}) {
  return <PublicPagination pageIndex={activeIndex} pageCount={pages.length} onSelect={onSelect} label={label} />;
}

export function LongTermStockWorkspace({
  board,
  taxonomy,
  scannerSnapshotAt,
  candidateHrefBuilder,
  isLoading = false,
  selectedIndustry: selectedIndustryProp = null,
  showIndustryExplorer = true,
  autoSelectFirstIndustry = true,
  showSnapshotTimestamp = true,
  publicControls = false,
  officialIndustryComparison = false,
}: {
  board: Partial<PublicLongTermBoard> | null | undefined;
  taxonomy?: Partial<PublicLongTermTaxonomy> | null | undefined;
  scannerSnapshotAt?: string | null;
  candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string;
  isLoading?: boolean;
  selectedIndustry?: string | null;
  showIndustryExplorer?: boolean;
  autoSelectFirstIndustry?: boolean;
  showSnapshotTimestamp?: boolean;
  publicControls?: boolean;
  officialIndustryComparison?: boolean;
}) {
  const [selectedIndustryPageIndex, setSelectedIndustryPageIndex] = useState(readLongTermPageIndex);
  const [candidateSearch, setCandidateSearch] = useState(() => readLongTermSearchParam(LONGTERM_QUERY_KEYS.search));
  const [selectedSubIndustry, setSelectedSubIndustry] = useState(() => readLongTermSearchParam(LONGTERM_QUERY_KEYS.subIndustry));
  const [selectedStockSort, setSelectedStockSort] = useState<StockSortKey>(readLongTermSort);
  const [selectedStockSortDirection, setSelectedStockSortDirection] = useState<StockSortDirection>(readLongTermSortDirection);
  const [selectedIndustryState, setSelectedIndustryState] = useState<string | null>(() => {
    if (selectedIndustryProp) return normalizeIndustrySelectionKey(selectedIndustryProp);
    if (typeof window === "undefined") return null;
    const value = new URLSearchParams(window.location.search).get("industry");
    return value ? normalizeIndustrySelectionKey(value) : null;
  });
  const selectedIndustry = selectedIndustryState;

  const normalizedBoard = useMemo(() => {
    const normalized = normalizePublicLongTermBoard(board);
    // Keep stored research scores separate from reclassified peer comparisons.
    // The explorer consumes prepared rows so normalization cannot revive this score.
    if (officialIndustryComparison) normalized.candidates?.forEach(candidate => { candidate.industry_turnaround_score = null; });
    return normalized;
  }, [board, officialIndustryComparison]);
  const normalizedTaxonomy = useMemo(() => normalizePublicLongTermTaxonomy(taxonomy), [taxonomy]);
  const industryRows = useMemo(
    () => buildIndustryRows(normalizedBoard, normalizedTaxonomy, officialIndustryComparison),
    [normalizedBoard, normalizedTaxonomy, officialIndustryComparison],
  );
  const researchScoreDescription = officialIndustryComparison
    ? "연구 점수는 수집 당시 연구분류로 계산된 값입니다. 산업군 비교는 공식 세부 업종을 사업 성격별로 묶은 KSTOCK 기준입니다. 세부 업종 필터는 목록만 좁히며 산업군 평균은 유지합니다."
    : "산업 전환 60%, 종목 회복 25%, 안정성 15%를 합산한 연구용 비교점수입니다. 매수 확정 신호는 아닙니다.";
  const longTermUpdatedAt = normalizedBoard.updated_at || null;
  const longTermDataAsOf = normalizedBoard.snapshot_scanned_at || longTermUpdatedAt;
  const longTermIsStale = Boolean(normalizedBoard.freshness_status && normalizedBoard.freshness_status !== "fresh");
  const hasCandidates = Boolean(normalizedBoard.candidates?.length);
  const mainCandidates = useMemo(
    () => (normalizedBoard.candidates || [])
      .filter((candidate) => officialIndustryComparison || !isClassificationReviewCandidate(candidate))
      .sort(compareMainCandidates),
    [normalizedBoard, officialIndustryComparison],
  );
  const industryCandidates = useMemo(
    () =>
      selectedIndustry
        ? mainCandidates.filter((candidate) => normalizeIndustrySelectionKey(candidate.group_key || candidate.industry) === selectedIndustry)
        : [],
    [mainCandidates, selectedIndustry],
  );
  const normalizedCandidateQuery = normalizeCandidateSearch(candidateSearch);
  const subIndustryOptions = [...new Set(industryCandidates.map(candidate => candidate.sub_industry).filter((value): value is string => Boolean(value)))].sort((a, b) => a.localeCompare(b, "ko"));
  const filteredCandidates = useMemo(
    () => industryCandidates.filter((candidate) => (!selectedSubIndustry || candidate.sub_industry === selectedSubIndustry) && candidateMatchesSearch(candidate, normalizedCandidateQuery)),
    [industryCandidates, normalizedCandidateQuery, selectedSubIndustry],
  );
  const selectedIndustryRow = selectedIndustry
    ? (normalizedTaxonomy.industries || []).find((row) => normalizeIndustrySelectionKey(row.group_key || row.industry) === selectedIndustry)
    : null;
  const selectedIndustryFlowRow = selectedIndustry
    ? industryRows.find((row) => row.groupKey === selectedIndustry)
    : null;
  const selectedIndustryTrend = buildSelectedIndustryTrend(selectedIndustryRow);
  const selectedIndustryLabel = selectedIndustry ? selectedIndustryRow?.industry || formatPublicIndustryLabel(selectedIndustry) : "";
  const selectedIndustryIsUnclassified = isUnclassifiedIndustrySelection(selectedIndustry);
  const rsIndustryHref = selectedIndustry ? `/rs?q=${encodeURIComponent(selectedIndustryLabel || selectedIndustry)}` : null;
  const sortedFilteredCandidates = useMemo(
    () =>
      [...filteredCandidates].sort((left, right) =>
        applySortDirection(
          compareCandidatesBySort(left, right, selectedIndustryTrend.label, selectedStockSort),
          selectedStockSortDirection,
        ),
      ),
    [filteredCandidates, selectedIndustryTrend.label, selectedStockSort, selectedStockSortDirection],
  );
  const selectedIndustryPages = chunkItems(sortedFilteredCandidates, INDUSTRY_STOCK_PAGE_SIZE);
  const visibleSelectedIndustryCandidates = selectedIndustryPages[selectedIndustryPageIndex] || [];

  useEffect(() => {
    setSelectedIndustryState(selectedIndustryProp ? normalizeIndustrySelectionKey(selectedIndustryProp) : null);
  }, [selectedIndustryProp]);

  function handleIndustrySelection(value: string | null) {
    const nextIndustry = value ? normalizeIndustrySelectionKey(value) : null;
    setSelectedIndustryPageIndex(0);
    setSelectedSubIndustry("");
    setSelectedIndustryState(nextIndustry);
    if (!showIndustryExplorer || typeof window === "undefined") return;

    const url = new URL(window.location.href);
    url.pathname = nextIndustry ? `/longterm/${encodeURIComponent(nextIndustry)}` : "/longterm";
    url.searchParams.delete("industry");
    url.searchParams.delete(LONGTERM_QUERY_KEYS.page);
    url.searchParams.delete(LONGTERM_QUERY_KEYS.subIndustry);
    const nextLocation = `${url.pathname}${url.search}${url.hash}`;
    const currentLocation = `${window.location.pathname}${window.location.search}${window.location.hash}`;
    if (nextLocation === currentLocation) return;
    window.history.pushState(window.history.state, "", nextLocation);
    window.dispatchEvent(new PopStateEvent("popstate"));
  }

  useEffect(() => {
    if (!showIndustryExplorer || typeof window === "undefined") return;
    const url = new URL(window.location.href);
    if (selectedIndustry) {
      url.pathname = `/longterm/${encodeURIComponent(selectedIndustry)}`;
      url.searchParams.delete("industry");
    } else {
      url.pathname = "/longterm";
      url.searchParams.delete("industry");
    }
    const nextLocation = `${url.pathname}${url.search}${url.hash}`;
    const currentLocation = `${window.location.pathname}${window.location.search}${window.location.hash}`;
    if (nextLocation === currentLocation) return;
    window.history.replaceState(window.history.state, "", nextLocation);
    window.dispatchEvent(new PopStateEvent("popstate"));
  }, [selectedIndustry, showIndustryExplorer]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const url = new URL(window.location.href);
    if (candidateSearch.trim()) url.searchParams.set(LONGTERM_QUERY_KEYS.search, candidateSearch.trim());
    else url.searchParams.delete(LONGTERM_QUERY_KEYS.search);
    if (selectedSubIndustry) url.searchParams.set(LONGTERM_QUERY_KEYS.subIndustry, selectedSubIndustry);
    else url.searchParams.delete(LONGTERM_QUERY_KEYS.subIndustry);
    if (selectedStockSort !== "judgment") url.searchParams.set(LONGTERM_QUERY_KEYS.sort, selectedStockSort);
    else url.searchParams.delete(LONGTERM_QUERY_KEYS.sort);
    if (selectedStockSortDirection !== "desc") url.searchParams.set(LONGTERM_QUERY_KEYS.direction, selectedStockSortDirection);
    else url.searchParams.delete(LONGTERM_QUERY_KEYS.direction);
    if (selectedIndustryPageIndex > 0) url.searchParams.set(LONGTERM_QUERY_KEYS.page, String(selectedIndustryPageIndex + 1));
    else url.searchParams.delete(LONGTERM_QUERY_KEYS.page);
    const nextLocation = `${url.pathname}${url.search}${url.hash}`;
    const currentLocation = `${window.location.pathname}${window.location.search}${window.location.hash}`;
    if (nextLocation !== currentLocation) window.history.replaceState(window.history.state, "", nextLocation);
  }, [candidateSearch, selectedSubIndustry, selectedIndustryPageIndex, selectedStockSort, selectedStockSortDirection]);

  useEffect(() => {
    if (typeof window === "undefined") return undefined;
    const restoreControls = () => {
      setCandidateSearch(readLongTermSearchParam(LONGTERM_QUERY_KEYS.search));
      setSelectedSubIndustry(readLongTermSearchParam(LONGTERM_QUERY_KEYS.subIndustry));
      setSelectedStockSort(readLongTermSort());
      setSelectedStockSortDirection(readLongTermSortDirection());
      setSelectedIndustryPageIndex(readLongTermPageIndex());
    };
    window.addEventListener("popstate", restoreControls);
    return () => window.removeEventListener("popstate", restoreControls);
  }, []);

  function handleStockSortChange(value: StockSortKey) {
    setSelectedIndustryPageIndex(0);
    if (value === selectedStockSort) {
      setSelectedStockSortDirection((current) => (current === "desc" ? "asc" : "desc"));
      return;
    }
    setSelectedStockSort(value);
    setSelectedStockSortDirection("desc");
  }

  useEffect(() => {
    if (isLoading && !hasCandidates) return;
    setSelectedIndustryPageIndex((prev) => Math.min(prev, Math.max(selectedIndustryPages.length - 1, 0)));
  }, [hasCandidates, isLoading, selectedIndustryPages.length]);

  if (isLoading && !hasCandidates && !(normalizedTaxonomy.industries || []).length) {
    return <EmptyState title="불러오는 중" description="산업 흐름과 연결 종목을 준비하고 있습니다." />;
  }

  if (!hasCandidates && !(normalizedTaxonomy.industries || []).length) {
    return <EmptyState title="장기 후보 데이터가 아직 없습니다" description="데이터가 들어오면 산업군 선택과 연결 종목 비교를 이어서 볼 수 있습니다." />;
  }

  return (
    <section className={`longterm-stock-workspace${publicControls && selectedIndustry ? " has-mobile-industry-selection" : ""}`}>
      <div className="longterm-workspace-shell">
        {longTermDataAsOf || !showSnapshotTimestamp ? (
          <PublicPageSummary><p className="workspace-context-stamp">
            {publicControls ? <span>{selectedIndustry ? `${selectedIndustryLabel} ${formatInteger(sortedFilteredCandidates.length)} / ${formatInteger(industryCandidates.length)}종목 · ` : "산업군 · "}</span> : null}
            {showSnapshotTimestamp && longTermDataAsOf ? `${formatDateTime(longTermDataAsOf)} 기준 · ` : null}
            {publicControls ? (
              <PublicInfoHint label="장기점수 구성" detail={researchScoreDescription}>
                <span>{officialIndustryComparison ? "연구 스냅샷 점수 · 비교는 상위 산업군" : `장기점수 산업 ${LONGTERM_SCORE_WEIGHTS.industryTurnaround} / 종목 ${LONGTERM_SCORE_WEIGHTS.stockRecovery} / 안정성 ${LONGTERM_SCORE_WEIGHTS.liquidityStability}`}</span>
              </PublicInfoHint>
            ) : (
              <span>장기점수 산업 {LONGTERM_SCORE_WEIGHTS.industryTurnaround} / 종목 {LONGTERM_SCORE_WEIGHTS.stockRecovery} / 안정성 {LONGTERM_SCORE_WEIGHTS.liquidityStability}</span>
            )}
            {longTermIsStale ? <span> · 지연 데이터</span> : null}
          </p></PublicPageSummary>
        ) : null}
        {publicControls ? <div className="public-mobile-list-meta longterm-mobile-meta">
          {longTermIsStale ? <span>지연 데이터</span> : null}
          <PublicInfoHint label="장기점수 구성" detail={researchScoreDescription}>ⓘ</PublicInfoHint>
        </div> : null}
        <div className="longterm-industry-helper">
          {showIndustryExplorer ? (
            <LongTermIndustryExplorer
              rows={industryRows}
              selectedIndustry={selectedIndustry}
              onSelectIndustry={handleIndustrySelection}
              autoSelectFirst={autoSelectFirstIndustry}
              publicMobileView={publicControls}
            />
          ) : null}
          {selectedIndustry ? (
            <section className="longterm-stock-comparison-panel">
              {!publicControls ? (
                <header className="longterm-stock-comparison-header">
                  <div className="longterm-stock-comparison-title-row">
                    <h2>{`${selectedIndustryLabel} 종목 비교`}</h2>
                    <p>{`${formatInteger(sortedFilteredCandidates.length)} / ${formatInteger(industryCandidates.length)}개 종목`}</p>
                  </div>
                  {rsIndustryHref ? (
                    <div className="longterm-stock-comparison-actions">
                      <a className="longterm-row-action longterm-stock-comparison-link" href={rsIndustryHref}>
                        선행·후행 보기
                      </a>
                    </div>
                  ) : null}
                </header>
              ) : null}
              <div className="longterm-filtered-list longterm-industry-stocks longterm-stock-comparison-shell" id="longterm-industry-stocks">
                {selectedIndustryIsUnclassified ? (
                  <div className="longterm-industry-flow-fallback">
                    {publicControls ? <h2>{selectedIndustryLabel}</h2> : null}
                    <p className="longterm-unclassified-industry-note">
                      산업군 분류가 확정되지 않은 종목은 산업군 흐름 비교 차트를 생략합니다.
                    </p>
                  </div>
                ) : (
                  renderSelectedIndustryFlow(selectedIndustryFlowRow, { showLabel: false, showSummary: true, mobileValues: publicControls, expanded: publicControls })
                  ?? (publicControls ? (
                    <div className="longterm-industry-flow-fallback">
                      <h2>{selectedIndustryLabel}</h2>
                      <p className="longterm-unclassified-industry-note">기간별 산업군 흐름 데이터가 아직 없습니다.</p>
                    </div>
                  ) : null)
                )}
                <div className={`longterm-stock-mobile-toolbar${officialIndustryComparison ? " has-subindustry-filter" : ""}`} role="search">
                  <label className="longterm-stock-search-field">
                    <span>종목 검색</span>
                    <input
                      type="search"
                      value={candidateSearch}
                      placeholder="종목명·코드·세부 업종 검색"
                      onChange={(event) => {
                        setCandidateSearch(event.target.value);
                        setSelectedIndustryPageIndex(0);
                      }}
                    />
                  </label>
                  {officialIndustryComparison && subIndustryOptions.length > 0 ? <label className="longterm-subindustry-filter">
                    <span>세부 업종</span>
                    <select aria-label="세부 업종" value={selectedSubIndustry} onChange={event => {
                      setSelectedSubIndustry(event.target.value);
                      setSelectedIndustryPageIndex(0);
                    }}>
                      <option value="">전체 세부 업종 · {industryCandidates.length}종목</option>
                      {subIndustryOptions.map(industry => <option key={industry} value={industry}>{industry} · {industryCandidates.filter(candidate => candidate.sub_industry === industry).length}종목</option>)}
                    </select>
                  </label> : null}
                  <div className="longterm-stock-mobile-sort-controls">
                    <label>
                      <span>정렬</span>
                      <select
                        value={selectedStockSort}
                        aria-label="장기 추천 종목 정렬"
                        onChange={(event) => {
                          setSelectedStockSort(event.target.value as StockSortKey);
                          setSelectedStockSortDirection("desc");
                          setSelectedIndustryPageIndex(0);
                        }}
                      >
                        <option value="judgment">판단</option>
                        <option value="relative">상대 흐름</option>
                        <option value="stability">안정성</option>
                      </select>
                    </label>
                    <button
                      type="button"
                      aria-label={selectedStockSortDirection === "desc" ? "낮은 순으로 변경" : "높은 순으로 변경"}
                      onClick={() => {
                        setSelectedStockSortDirection((current) => (current === "desc" ? "asc" : "desc"));
                        setSelectedIndustryPageIndex(0);
                      }}
                    >
                      {selectedStockSortDirection === "desc" ? "높은 순" : "낮은 순"}
                    </button>
                    {candidateSearch ? (
                      <button
                        type="button"
                        className="longterm-stock-search-clear"
                        onClick={() => {
                          setCandidateSearch("");
                          setSelectedIndustryPageIndex(0);
                        }}
                      >
                        검색 지우기
                      </button>
                    ) : null}
                  </div>
                  {!publicControls && <p className="longterm-stock-result-count" aria-live="polite">
                    {`${formatInteger(sortedFilteredCandidates.length)}개 검색 결과`}
                  </p>}
                </div>
                {sortedFilteredCandidates.length ? (
                  <>
                    <CandidateTable
                      candidates={visibleSelectedIndustryCandidates}
                      trendLabel={selectedIndustryTrend.label}
                      sortKey={selectedStockSort}
                      sortDirection={selectedStockSortDirection}
                      onSortChange={handleStockSortChange}
                      candidateHrefBuilder={candidateHrefBuilder}
                      compactPublicMobile={publicControls}
                    />
                    {renderListPageButtons({
                      pages: selectedIndustryPages,
                      activeIndex: selectedIndustryPageIndex,
                      onSelect: setSelectedIndustryPageIndex,
                      label: "선택 산업 종목 목차",
                    })}
                  </>
                ) : (
                  <EmptyState
                    title={industryCandidates.length ? "검색 결과 없음" : "선택 산업 종목 없음"}
                    description={candidateSearch ? "검색어를 지우거나 다른 종목명·코드를 입력해 보세요." : undefined}
                  />
                )}
              </div>
            </section>
          ) : null}
        </div>
      </div>
    </section>
  );
}
