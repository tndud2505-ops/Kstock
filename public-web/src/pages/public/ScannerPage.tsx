import { useDeferredValue, useEffect, useMemo, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { PageMeta } from "../../app/PageMeta";
import { fetchRsLeadLagManifest, fetchScannerSnapshot, PUBLIC_SCAN_SNAPSHOT_QUERY_KEY } from "../../api/signalsApi";
import { loadStaticParameterDefaults } from "../../api/staticFallback";
import { Panel } from "@shared/components/Panel";
import { PublicControlShell } from "@shared/components/PublicControlShell";
import { PublicInfoHint } from "@shared/components/PublicInfoHint";
import { ScannerPublicOverview } from "@shared/components/ScannerPublicOverview";
import { StatusBadge } from "@shared/components/StatusBadge";
import type {
  PublicQualityDetailWeights,
  PublicSignalRow,
  PublicUserScoreState,
  PublicUserScoreWeights,
} from "@shared/types/publicSignals";
import { formatInteger, formatNumber } from "@shared/utils/formatters";
import { formatPublicChartCondition, formatPublicIndustryLabel, formatPublicSignalReason } from "@shared/utils/publicLabels";
import {
  DEFAULT_QUALITY_WEIGHTS,
  USER_SCORE_PRESETS,
  computeUserQualityScore,
  computeUserScore,
  createDefaultUserScoreState,
  normalizeWeightMap,
  qualityScoreBreakdown,
} from "@shared/utils/userScore";
import {
  DEFAULT_RS_SCORE_SETTINGS,
  buildRsDisplayScoreMap,
  normalizeRsScoreSettings,
} from "@shared/utils/rsScoreSettings";
import type { PublicRsScoreSettings } from "@shared/utils/rsScoreSettings";
import {
  anomalySettingsFromScoreParameters,
  anomalySettingsProfileFingerprint,
  computePublicAnomalyPenalty,
  type PublicAnomalySimulationSettings,
} from "@shared/utils/anomalySimulationSettings";
import {
  PUBLIC_PARAMETER_SETTINGS_EVENT,
  readPublicParameterSettings,
  type PublicParameterSettings,
} from "@shared/utils/publicParameterSettings";
import {
  addRsLeadLagRoleBonus,
  buildRsLeadLagDisplayScoreMap,
  buildRsLeadLagRoleBonusMap,
  validateRsLeadLagCompatibility,
} from "@shared/lib/rsLeadLag";
import {
  DEFAULT_RS_LEAD_LAG_SETTINGS,
  RS_LEAD_LAG_SETTINGS_EVENT,
  readRsLeadLagSettings,
  rsLeadLagSettingsFromWireDefaults,
  type RsLeadLagSettings,
} from "@shared/utils/rsLeadLagSettings";

const SCANNER_PAGE_SIZE = 20;
const PAGE_NUMBER_WINDOW = 5;
const INDUSTRY_COLLAPSED_LIMIT = 6;
const PRIMARY_SORT_KEYS = ["total_score", "rs_score", "quality_score", "pattern_score"] as const;
const DEFAULT_ANOMALY_MAX_PENALTY = 10;

function parameterEvidenceLabel(status?: string | null) {
  return status === "validated_runtime_profile_automatically_applied"
    ? "주간 검증값"
    : "검증 기본값";
}

type NumericField =
  | "pattern_score"
  | "rs_score"
  | "similarity"
  | "gap20"
  | "gap60"
  | "ma120"
  | "pullback20"
  | "rebound20"
  | "vol_ratio"
  | "atr"
  | "total_score"
  | "quality_score"
  | "bullish_score"
  | "bearish_score"
  | "breakdown_score";

type RuleOperator = ">=" | ">" | "<=" | "<";

type NumericRule = {
  field: NumericField;
  operator: RuleOperator;
  value: number;
};

type NumericFieldOption = {
  value: NumericField;
  label: string;
  category: "score" | "metric";
  unit: "점" | "%" | "배" | "원";
  defaultOperator: RuleOperator;
  defaultValue: number;
  inputStep: number;
  inputScale?: number;
  detail: string;
};

type SortKey = NumericField | "scanned_at" | "user_score" | "anomaly_penalty";
type SortDirection = "asc" | "desc";
type ScannerRouteState = {
  query: string;
  groupKey: string;
  patternName: string;
  selectedChartConditions: string[];
  metricRules: NumericRule[];
  sortBy: SortKey;
  sortDirection: SortDirection;
  currentPage: number;
};

const NUMERIC_FIELD_OPTIONS: NumericFieldOption[] = [
  {
    value: "total_score",
    label: "종합 비교점수",
    category: "score",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 50,
    inputStep: 1,
    detail: "선후행주·차트 유형·가격·거래 안정성을 합산하고 공매도·대차 감점을 뺀 0~100점입니다. 분석 자료가 없는 종목은 관측 가능한 항목만으로 다시 계산합니다.",
  },
  {
    value: "rs_score",
    label: "선후행주 점수",
    category: "score",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 60,
    inputStep: 1,
    detail: "업종 안에서 먼저 움직인 선행주와 뒤따를 관계가 확인된 후행주의 0~100점입니다. 관계 미확인 종목은 이 항목이 미관측으로 표시됩니다.",
  },
  {
    value: "quality_score",
    label: "가격·거래 안정성 점수",
    category: "score",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 50,
    inputStep: 1,
    detail: "14일 ATR, 20·60일선 거리, 거래량 비율이 사이트 기준에 얼마나 가까운지 계산한 0~100점입니다. 50점 이상은 넓게, 60점 이상은 엄격한 시작값입니다.",
  },
  {
    value: "pattern_score",
    label: "차트 유형 점수",
    category: "score",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 60,
    inputStep: 1,
    detail: "선택된 차트 유형의 근거가 얼마나 뚜렷한지 나타내는 사이트 내부 0~100점입니다. 60점 이상은 비교적 뚜렷한 후보이며 매수 점수는 아닙니다.",
  },
  {
    value: "similarity",
    label: "리더 일간수익률 상관",
    category: "metric",
    unit: "%",
    defaultOperator: ">=",
    defaultValue: 0.5,
    inputStep: 1,
    inputScale: 100,
    detail: "최근 일간수익률이 같은 산업 리더와 비슷하게 움직인 정도입니다. 50%는 상관계수 0.5이며, 70% 이상은 동행성이 강한 편이지만 미래 방향을 보장하지 않습니다.",
  },
  {
    value: "bullish_score",
    label: "상승 흐름 점수",
    category: "score",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 45,
    inputStep: 1,
    detail: "차트 유형 점수에 이동평균선 상승 상태를 더한 사이트 내부 0~100점입니다. 45점 이상부터 상승 후보로 분류하지만 상승확률은 아닙니다.",
  },
  {
    value: "bearish_score",
    label: "하락 부담 점수",
    category: "score",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 40,
    inputStep: 1,
    detail: "하락 기울기, 이동평균선 아래 위치, 큰 낙폭과 변동성을 합친 0~100점입니다. 40점 이상은 하락 주의 후보이며, 제외하려면 40점 미만으로 설정합니다.",
  },
  {
    value: "breakdown_score",
    label: "하단 이탈 점수",
    category: "score",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 35,
    inputStep: 1,
    detail: "40일 가격 범위 하단과 20·60일선 하향 이탈 등을 합친 0~100점입니다. 35점 이상은 하단 이탈 후보이며, 제외하려면 35점 미만으로 설정합니다.",
  },
  {
    value: "gap20",
    label: "20일선 거리",
    category: "metric",
    unit: "%",
    defaultOperator: "<=",
    defaultValue: 3,
    inputStep: 0.1,
    detail: "현재가가 20일 이동평균선에서 떨어진 거리입니다. +3%는 선보다 3% 위, -2%는 2% 아래이며, 근처 후보는 -2% 이상과 +3% 이하를 함께 추가합니다.",
  },
  {
    value: "gap60",
    label: "60일선 거리",
    category: "metric",
    unit: "%",
    defaultOperator: ">=",
    defaultValue: 0,
    inputStep: 0.1,
    detail: "현재가가 60일 이동평균선에서 떨어진 거리입니다. 0% 이상은 60일선 위, 0% 미만은 60일선 아래라는 뜻입니다.",
  },
  {
    value: "ma120",
    label: "120일 평균가격",
    category: "metric",
    unit: "원",
    defaultOperator: ">=",
    defaultValue: 10000,
    inputStep: 100,
    detail: "최근 120거래일 종가의 평균가격 자체입니다. 10,000원 이상은 평균가격대를 거르는 조건이며, 현재가가 120일선 위인지 아래인지는 뜻하지 않습니다.",
  },
  {
    value: "pullback20",
    label: "최근 20거래일 고점 대비 조정폭",
    category: "metric",
    unit: "%",
    defaultOperator: ">=",
    defaultValue: 3,
    inputStep: 0.1,
    detail: "현재가가 최근 20일 고점보다 얼마나 낮은지 나타냅니다. 0%는 고점 부근이며, 눌림 후보는 3% 이상과 12% 이하를 함께 추가합니다.",
  },
  {
    value: "rebound20",
    label: "최근 저점 대비 반등폭",
    category: "metric",
    unit: "%",
    defaultOperator: ">=",
    defaultValue: 5,
    inputStep: 0.1,
    detail: "현재가가 최근 20일 저점보다 얼마나 올라왔는지 나타냅니다. 5% 이상은 저점에서 5% 이상 반등한 후보입니다.",
  },
  {
    value: "vol_ratio",
    label: "최근 거래량 비율",
    category: "metric",
    unit: "배",
    defaultOperator: ">=",
    defaultValue: 1.2,
    inputStep: 0.1,
    detail: "최근 5일 평균 거래량을 20일 평균으로 나눈 값입니다. 1배는 비슷함, 1.2배는 20% 증가, 1.5배는 50% 증가입니다.",
  },
  {
    value: "atr",
    label: "14일 평균 변동폭",
    category: "metric",
    unit: "%",
    defaultOperator: "<=",
    defaultValue: 4,
    inputStep: 0.1,
    detail: "최근 14일의 하루 가격 변동폭을 현재가 대비 비율로 나타낸 ATR입니다. 낮을수록 비교적 조용하고, 5% 이상이면 흔들림이 큰 편입니다.",
  },
];

const NUMERIC_FIELD_CONFIG = Object.fromEntries(
  NUMERIC_FIELD_OPTIONS.map((option) => [option.value, option]),
) as Record<NumericField, NumericFieldOption>;
// Keep the legacy field parser for old URLs, but do not offer the obsolete
// same-day RS correlation as a new user-facing filter.
const VISIBLE_NUMERIC_FIELD_OPTIONS = NUMERIC_FIELD_OPTIONS.filter((option) => option.value !== "similarity");

const SORT_ACCESSORS: Record<string, (row: PublicSignalRow) => number> = {
  total_score: (row) => row.total_score ?? Number.NEGATIVE_INFINITY,
  bullish_score: (row) => row.bullish_score ?? Number.NEGATIVE_INFINITY,
  bearish_score: (row) => row.bearish_score ?? Number.NEGATIVE_INFINITY,
  breakdown_score: (row) => row.breakdown_score ?? Number.NEGATIVE_INFINITY,
  rs_score: (row) => row.rs_score ?? Number.NEGATIVE_INFINITY,
  quality_score: (row) => row.quality_score ?? Number.NEGATIVE_INFINITY,
  pattern_score: (row) => row.pattern_score ?? Number.NEGATIVE_INFINITY,
  similarity: (row) => row.similarity ?? Number.NEGATIVE_INFINITY,
  gap20: (row) => row.gap20 ?? Number.NEGATIVE_INFINITY,
  gap60: (row) => row.gap60 ?? Number.NEGATIVE_INFINITY,
  ma120: (row) => row.ma120 ?? Number.NEGATIVE_INFINITY,
  atr: (row) => row.atr ?? Number.NEGATIVE_INFINITY,
  vol_ratio: (row) => row.vol_ratio ?? Number.NEGATIVE_INFINITY,
  pullback20: (row) => row.pullback20 ?? Number.NEGATIVE_INFINITY,
  rebound20: (row) => row.rebound20 ?? Number.NEGATIVE_INFINITY,
  scanned_at: (row) => (row.scanned_at ? new Date(row.scanned_at).getTime() : Number.NEGATIVE_INFINITY),
};

const PATTERN_LABELS: Record<string, string> = {
  BREAKOUT_READY: "최근 20일 고점 근처",
  EARLY_TURN: "단기 흐름 회복 후보",
  TIGHT_BASE: "눌림목 후보",
  UP_CHANNEL: "20·60일선 상승 흐름",
  WEAK_MIXED: "방향성 혼조",
  EXTENDED: "이평선에서 멀어짐",
  NONE: "차트 상태 미분류",
};

const PATTERN_HELP: Record<string, string> = {
  BREAKOUT_READY: "최근 20일 고점에서 4% 이내인 후보입니다. 고점 돌파 확정은 아닙니다.",
  EARLY_TURN: "이평선 혼조 상태에서 20일선 기울기와 최근 반등이 개선된 후보입니다. 추세전환 확정은 아닙니다.",
  TIGHT_BASE: "20일선 부근에서 최근 고점 대비 3~12% 조정된 후보입니다. 지지·반등 확정은 아닙니다.",
  UP_CHANNEL: "20·60일선 기울기가 함께 오르는 후보입니다. 실제 가격 채널선을 계산한 값은 아닙니다.",
  WEAK_MIXED: "이동평균선 배열이 섞여 방향이 뚜렷하지 않은 후보입니다. 실제 박스권 판정은 아닙니다.",
};

const CHART_CONDITION_HELP: Record<string, string> = {
  EXTENDED: "20일선보다 10% 초과 또는 60일선보다 18% 초과 높은 후보입니다. 과열 여부 확인용입니다.",
  VOLUME_EXPANSION: "최근 5일 평균 거래량이 20일 평균의 1.5배 이상인 후보입니다. 상승 방향을 뜻하지는 않습니다.",
  VOLATILITY_EXPANSION: "14일 ATR이 현재가의 3.5% 이상인 후보입니다. 가격 흔들림이 큰 종목을 따로 봅니다.",
  BOX_TOP_NEAR: "최근 40일 가격 범위의 상단 부근에 있는 후보입니다. 상단 돌파 확정은 아닙니다.",
};

const CHART_TYPE_VALUES = ["BREAKOUT_READY", "EARLY_TURN", "TIGHT_BASE", "UP_CHANNEL", "WEAK_MIXED"];

const DEFAULT_CHART_CONDITIONS = [
  "EXTENDED",
  "VOLUME_EXPANSION",
  "VOLATILITY_EXPANSION",
  "BOX_TOP_NEAR",
];

const SEARCH_ALIASES: Record<string, string[]> = {
  "삼전": ["삼성전자", "005930"],
  "삼성": ["삼성전자", "005930"],
  "하닉": ["SK하이닉스", "000660"],
  "하이닉스": ["SK하이닉스", "000660"],
  "네이버": ["NAVER", "035420"],
  "카카오": ["Kakao", "035720"],
  "현차": ["현대차", "005380"],
  "기아차": ["기아", "000270"],
  "셀트": ["셀트리온", "068270", "091990"],
  "엘전": ["LG전자", "066570"],
  "엘지엔솔": ["LG에너지솔루션", "373220"],
  "lg엔솔": ["LG에너지솔루션", "373220"],
  "현대일렉": ["HD현대일렉트릭", "267260", "전력기기"],
  "현일렉": ["HD현대일렉트릭", "267260", "전력기기"],
  "전력": ["전력/유틸리티", "HD현대일렉트릭", "LS ELECTRIC", "효성중공업", "제룡전기", "일진전기", "산일전기", "가온전선", "대한전선"],
  "전력기기": ["전력/유틸리티", "HD현대일렉트릭", "LS ELECTRIC", "효성중공업", "제룡전기", "일진전기", "산일전기", "가온전선", "대한전선"],
  "전선": ["대한전선", "가온전선", "일진전기", "산일전기", "전력/유틸리티"],
  "변압기": ["HD현대일렉트릭", "효성중공업", "제룡전기", "일진전기", "전력기기"],
  "전력망": ["전력/유틸리티", "AI 전력 인프라", "HD현대일렉트릭", "LS ELECTRIC", "효성중공업", "대한전선"],
  "금융": ["은행", "보험", "증권", "KB금융", "신한지주", "하나금융지주", "우리금융지주", "금융지주"],
  "헬스케어": ["바이오", "제약", "의료기기", "삼성바이오로직스", "셀트리온"],
  "의료": ["바이오", "제약", "의료기기"],
  "플랫폼": ["인터넷", "NAVER", "카카오", "플랫폼"],
  "엔터": ["엔터테인먼트", "콘텐츠", "게임"],
  "콘텐츠": ["엔터테인먼트", "게임", "방송"],
  "조선기자재": ["조선", "STX엔진", "한국카본", "오리엔탈정공"],
  "로봇": ["기계", "자동화", "유진로봇", "로봇"],
  "ai": ["AI", "반도체", "소프트웨어", "데이터센터", "AI 반도체"],
  "데이터센터": ["AI", "전력망", "반도체", "소프트웨어", "전력/유틸리티"],
};

const TOPIC_QUICK_SEARCHES = [
  { label: "반도체", query: "반도체" },
  { label: "반도체 장비", query: "반도체 장비" },
  { label: "전력기기", query: "전력기기" },
  { label: "전선/변압기", query: "변압기" },
  { label: "2차전지", query: "2차전지" },
  { label: "헬스케어", query: "헬스케어" },
  { label: "금융", query: "금융" },
  { label: "플랫폼", query: "플랫폼" },
  { label: "조선기자재", query: "조선기자재" },
  { label: "방산", query: "방산" },
  { label: "AI/데이터센터", query: "데이터센터" },
  { label: "로봇", query: "로봇" },
];

const PUBLIC_INDUSTRY_OVERRIDES_BY_CODE: Record<string, string> = {
  "000500": "전선",
  "001440": "전선",
  "033100": "전력기기",
  "062040": "전력기기",
  "103590": "전력기기",
  "189860": "전력기기",
  "267260": "전력기기",
  "298040": "전력기기",
};

const SORT_LABELS: Record<string, string> = {
  total_score: "종합 비교점수",
  bullish_score: "상승 흐름 점수",
  bearish_score: "하락 부담 점수",
  breakdown_score: "하단 이탈 점수",
  rs_score: "선후행주 점수",
  quality_score: "가격·거래 안정성 점수",
  pattern_score: "차트 유형 점수",
  anomaly_penalty: "공매도·대차 감점",
  similarity: "리더 일간수익률 상관",
  gap20: "20일선 거리",
  gap60: "60일선 거리",
  ma120: "120일 평균가격",
  atr: "14일 평균 변동폭",
  vol_ratio: "최근 거래량 비율",
  pullback20: "최근 20거래일 고점 대비 조정폭",
  rebound20: "최근 저점 대비 반등폭",
};

const OPERATOR_LABELS: Record<RuleOperator, string> = {
  ">=": "이상",
  ">": "초과",
  "<=": "이하",
  "<": "미만",
};

const RULE_OPERATORS = new Set<RuleOperator>([">=", ">", "<=", "<"]);
const ROUTE_SORT_KEYS = new Set<SortKey>([
  "pattern_score",
  "rs_score",
  "similarity",
  "gap20",
  "gap60",
  "ma120",
  "pullback20",
  "rebound20",
  "vol_ratio",
  "atr",
  "total_score",
  "quality_score",
  "bullish_score",
  "bearish_score",
  "breakdown_score",
  "scanned_at",
  "user_score",
  "anomaly_penalty",
]);

function parseRouteRule(value: string): NumericRule | null {
  const [fieldValue, operatorValue, numericValue] = value.split(":");
  const field = fieldValue as NumericField;
  const operator = operatorValue as RuleOperator;
  const numeric = Number(numericValue);
  if (!NUMERIC_FIELD_OPTIONS.some((option) => option.value === field)) return null;
  if (!RULE_OPERATORS.has(operator) || !Number.isFinite(numeric)) return null;
  return { field, operator, value: numeric };
}

function readScannerRouteState(searchParams: URLSearchParams): ScannerRouteState {
  const routeSort = searchParams.get("sort") as SortKey | null;
  const routePage = Number(searchParams.get("page"));
  return {
    query: searchParams.get("q") || "",
    groupKey: searchParams.get("industry") || "",
    patternName: searchParams.get("pattern") || "",
    selectedChartConditions: uniqueValues(searchParams.getAll("condition")),
    metricRules: searchParams.getAll("rule").map(parseRouteRule).filter((rule): rule is NumericRule => Boolean(rule)),
    sortBy: routeSort && ROUTE_SORT_KEYS.has(routeSort) ? routeSort : "total_score",
    sortDirection: searchParams.get("order") === "asc" ? "asc" : "desc",
    currentPage: Number.isInteger(routePage) && routePage > 0 ? routePage : 1,
  };
}

function writeScannerRouteState(state: ScannerRouteState) {
  const nextParams = new URLSearchParams();
  const query = state.query.trim();
  if (query) nextParams.set("q", query);
  if (state.groupKey) nextParams.set("industry", state.groupKey);
  if (state.patternName) nextParams.set("pattern", state.patternName);
  state.selectedChartConditions.forEach((condition) => nextParams.append("condition", condition));
  state.metricRules.forEach((rule) => nextParams.append("rule", `${rule.field}:${rule.operator}:${rule.value}`));
  if (state.sortBy !== "total_score") nextParams.set("sort", state.sortBy);
  if (state.sortDirection === "asc") nextParams.set("order", "asc");
  if (state.currentPage > 1) nextParams.set("page", String(state.currentPage));
  return nextParams;
}

function normalizeSearchToken(value: string | null | undefined) {
  return String(value || "")
    .trim()
    .toLowerCase()
    .replace(/[\s._-]+/g, "");
}

function buildSearchQueries(value: string) {
  const query = value.trim().toLowerCase();
  const compact = normalizeSearchToken(query);
  const aliases = SEARCH_ALIASES[compact] ?? SEARCH_ALIASES[query] ?? [];
  const allQueries = [query, compact, ...aliases.map((alias) => alias.toLowerCase()), ...aliases.map(normalizeSearchToken)];
  return uniqueValues(allQueries);
}

function formatPatternLabel(value: string | null | undefined) {
  if (!value) return "차트 상태 미분류";
  return PATTERN_LABELS[value] || value;
}

function formatCompactPatternLabel(value: string | null | undefined) {
  const label = formatPatternLabel(value);
  if (label === "최근 20일 고점 근처") return "20일 고점 근처";
  if (label === "단기 흐름 회복 후보") return "흐름 회복 후보";
  if (label === "20·60일선 상승 흐름") return "이평선 상승 흐름";
  return label;
}

function mobileSignalLabel(value: string | null | undefined) {
  const labels: Record<string, string> = {
    BULLISH_CANDIDATE: "상승형 분류",
    NEUTRAL: "중립",
    BEARISH_WATCH: "주의형 분류",
    BREAKDOWN: "범위 이탈",
  };
  return value ? labels[value] || value : "중립";
}

function primaryChartState(row: PublicSignalRow) {
  return row.primary_chart_state || row.pattern_name || "NONE";
}

function chartConditionsForRow(row: PublicSignalRow) {
  const conditions = new Set<string>((row.chart_conditions || []).filter(Boolean));
  if ((row.gap20 ?? 0) > 10 || (row.gap60 ?? 0) > 18) conditions.add("EXTENDED");
  if ((row.vol_ratio ?? 0) >= 1.5) conditions.add("VOLUME_EXPANSION");
  if ((row.atr ?? 0) >= 3.5) conditions.add("VOLATILITY_EXPANSION");
  return Array.from(conditions);
}

function formatCategoryLabel(value: string | null | undefined) {
  return formatPublicIndustryLabel(value);
}

function formatRowCategoryLabel(row: PublicSignalRow) {
  return PUBLIC_INDUSTRY_OVERRIDES_BY_CODE[row.code] || formatCategoryLabel(row.group_key);
}

function formatSortLabel(value: string, fallback?: string | null) {
  return SORT_LABELS[value] || fallback || value;
}

function numericFieldLabel(value: NumericField) {
  return NUMERIC_FIELD_OPTIONS.find((item) => item.value === value)?.label || value;
}

function defaultNumericRule(field: NumericField): NumericRule {
  const config = NUMERIC_FIELD_CONFIG[field];
  return { field, operator: config.defaultOperator, value: config.defaultValue };
}

function numericRuleDisplayValue(field: NumericField, value: number) {
  return value * (NUMERIC_FIELD_CONFIG[field].inputScale ?? 1);
}

function numericRuleInternalValue(field: NumericField, value: number) {
  return value / (NUMERIC_FIELD_CONFIG[field].inputScale ?? 1);
}

function numericRuleValueLabel(field: NumericField, value: number) {
  const config = NUMERIC_FIELD_CONFIG[field];
  const displayValue = numericRuleDisplayValue(field, value);
  const digits = Number.isInteger(displayValue) ? 0 : config.unit === "배" ? 2 : 1;
  return `${formatNumber(displayValue, digits)}${config.unit}`;
}

type DisplayScoreContext = {
  leadLagScoreByCode?: Map<string, number>;
  legacyRsScoreByCode?: Map<string, number>;
  totalScoreByCode?: Map<string, number>;
};

function weightedCompositeScore(
  row: PublicSignalRow,
  leadLagScore: number | null | undefined,
  weights: PublicUserScoreWeights,
  anomalySettings: PublicAnomalySimulationSettings,
  qualityScore = row.quality_score ?? 0,
) {
  const rsWeight = Math.max(0, weights.rs);
  const chartWeight = Math.max(0, weights.chart);
  const qualityWeight = Math.max(0, weights.quality);
  const totalWeight = rsWeight + chartWeight + qualityWeight;
  if (totalWeight <= 0) return row.total_score ?? 0;
  const candidates: Array<[number | null | undefined, number]> = [
    [leadLagScore, rsWeight],
    [row.pattern_score, chartWeight],
    [qualityScore, qualityWeight],
  ];
  const observed = candidates.filter(([value, weight]) => (
    typeof value === "number" && Number.isFinite(value) && Number.isFinite(weight) && weight > 0
  )) as Array<[number, number]>;
  const observedWeight = observed.reduce((sum, [, weight]) => sum + weight, 0);
  if (observedWeight <= 0) return row.total_score ?? 0;
  const score = observed.reduce((sum, [value, weight]) => sum + value * weight, 0);
  const appliedRiskPenalty = anomalyPenalty(displayAnomalyPenalty(row, anomalySettings));
  return Math.round(Math.max(0, score / observedWeight - appliedRiskPenalty) * 10) / 10;
}

function displayAnomalyPenalty(row: PublicSignalRow, settings: PublicAnomalySimulationSettings) {
  return computePublicAnomalyPenalty(row, settings);
}

function anomalyPenalty(penalty: number | null | undefined) {
  return penalty == null ? 0 : Math.max(0, penalty);
}

function anomalyPenaltyTone(penalty: number | null | undefined, maxPenalty: number): "danger" | "warning" | "muted" {
  if (penalty == null || maxPenalty <= 0) return "muted";
  if (penalty >= maxPenalty * 0.7) return "danger";
  if (penalty > 0) return "warning";
  return "muted";
}

function numericValue(row: PublicSignalRow, field: NumericField, displayScores?: DisplayScoreContext) {
  if (field === "rs_score") {
    const value = displayScores?.leadLagScoreByCode?.get(row.code)
      ?? displayScores?.legacyRsScoreByCode?.get(row.code);
    return typeof value === "number" && Number.isFinite(value) ? value : null;
  }
  if (field === "total_score") {
    const value = displayScores?.totalScoreByCode?.get(row.code) ?? row.total_score;
    return typeof value === "number" && Number.isFinite(value) ? value : null;
  }
  const value = row[field];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function formatMetricParts(parts: Array<{ label: string; value: number | null | undefined; digits?: number }>) {
  const visibleParts = parts.flatMap(({ label, value, digits = 1 }) =>
    typeof value === "number" && Number.isFinite(value) ? [`${label} ${formatNumber(value, digits)}`] : [],
  );
  return visibleParts.length ? visibleParts.join(" · ") : null;
}

type ScannerScoreDetailRow = {
  label: string;
  value: ReactNode;
};

function ScannerScoreDetail({ title, rows, footer }: { title: string; rows: ScannerScoreDetailRow[]; footer?: string }) {
  return (
    <div className="scanner-score-detail">
      <strong className="scanner-score-detail-title">{title}</strong>
      <dl>
        {rows.map((row) => (
          <div key={`${row.label}-${String(row.value)}`}>
            <dt>{row.label}</dt>
            <dd>{row.value}</dd>
          </div>
        ))}
      </dl>
      {footer ? <strong className="scanner-score-detail-footer">{footer}</strong> : null}
    </div>
  );
}

function qualityRawValueLabel(key: keyof PublicQualityDetailWeights, value: number) {
  if (key === "atr") return `${formatNumber(value, 2)}%`;
  if (key === "gap20" || key === "gap60") return `${formatNumber(value, 2)}%`;
  return `${formatNumber(value, 2)}배`;
}

function qualityDetailRows(
  row: PublicSignalRow,
  weights: PublicQualityDetailWeights,
  excludeVolumeConfirmation = false,
): ScannerScoreDetailRow[] {
  const labels: Record<keyof PublicQualityDetailWeights, string> = {
    atr: "14일 ATR(%)",
    gap20: "20일선 거리",
    gap60: "60일선 거리",
    vol_ratio: "거래량",
  };
  return qualityScoreBreakdown(row, weights, { excludeVolumeConfirmation }).items.map((item) => ({
    label: labels[item.key],
    value: excludeVolumeConfirmation && item.key === "vol_ratio"
      ? "선행·후행 역할 점수에서 반영"
      : item.rawValue === null || item.componentScore === null || item.contribution === null
      ? "미관측"
      : `${qualityRawValueLabel(item.key, item.rawValue)} → ${formatNumber(item.componentScore, 1)}점 × ${formatNumber(item.weight, 0)}% = ${formatNumber(item.contribution, 1)}점`,
  }));
}

function weightedScoreDetail(score: number | null | undefined, weight: number) {
  if (typeof score !== "number" || !Number.isFinite(score)) return "미관측";
  return `${formatNumber(score, 1)} × ${formatNumber(weight, 0)}% = ${formatNumber(score * weight / 100, 1)}점`;
}

function ScannerHoverHint({ label, detail, children }: { label: string; detail: ReactNode; children: ReactNode }) {
  return <PublicInfoHint label={label} detail={detail}>{children}</PublicInfoHint>;
}

function evaluateNumericRule(row: PublicSignalRow, rule: NumericRule | null, displayScores?: DisplayScoreContext) {
  if (!rule) return true;
  const left = numericValue(row, rule.field, displayScores);
  if (left === null) return false;
  if (rule.operator === ">=") return left >= rule.value;
  if (rule.operator === ">") return left > rule.value;
  if (rule.operator === "<=") return left <= rule.value;
  return left < rule.value;
}

function metricChipLabel(rule: NumericRule) {
  return `${numericFieldLabel(rule.field)} ${numericRuleValueLabel(rule.field, rule.value)} ${OPERATOR_LABELS[rule.operator]}`;
}

function formatSimilarityPercent(value: number) {
  return `${formatNumber(value * 100, 0)}%`;
}

function buildRowSearchText(row: PublicSignalRow) {
  return [
    row.code,
    row.name,
    row.group_key,
    formatCategoryLabel(row.group_key),
    formatRowCategoryLabel(row),
    primaryChartState(row),
    formatPatternLabel(primaryChartState(row)),
    ...chartConditionsForRow(row).map(formatPublicChartCondition),
    row.ma_status,
    row.signal_state,
    ...(row.signal_reasons || []).map(formatPublicSignalReason),
  ]
    .filter(Boolean)
    .join(" ");
}

function rowMatchesSearch(row: PublicSignalRow, queryText: string, compactQuery: string, queryVariants = buildSearchQueries(queryText)) {
  if (!queryText) return true;
  const searchText = buildRowSearchText(row).toLowerCase();
  const compactSearchText = normalizeSearchToken(searchText);
  return queryVariants.some((query) => Boolean(query) && (searchText.includes(query) || compactSearchText.includes(normalizeSearchToken(query)))) || compactSearchText.includes(compactQuery);
}

function rankSearchMatch(row: PublicSignalRow, queryText: string, compactQuery: string, queryVariants = buildSearchQueries(queryText)) {
  const code = normalizeSearchToken(row.code);
  const name = normalizeSearchToken(row.name);
  const normalizedQueries = queryVariants.map(normalizeSearchToken).filter(Boolean);
  const rawGroup = normalizeSearchToken(row.group_key);
  const group = normalizeSearchToken(formatRowCategoryLabel(row));
  const pattern = normalizeSearchToken(`${primaryChartState(row)} ${formatPatternLabel(primaryChartState(row))} ${chartConditionsForRow(row).map(formatPublicChartCondition).join(" ")}`);
  if (normalizedQueries.some((query) => code === query || name === query)) return 0;
  if (normalizedQueries.some((query) => rawGroup === query || group === query)) return 1;
  if (normalizedQueries.some((query) => group.includes(query) || (query.length >= 3 && rawGroup.includes(query)))) return 2;
  if (normalizedQueries.some((query) => code.startsWith(query) || name.startsWith(query))) return 3;
  if (normalizedQueries.some((query) => pattern.startsWith(query))) return 4;
  if (buildRowSearchText(row).toLowerCase().includes(queryText)) return 3;
  return 4;
}

function uniqueValues(values: Array<string | null | undefined>) {
  return Array.from(new Set(values.map((value) => String(value || "").trim()).filter(Boolean)));
}

function userScoreStateFromPublicSettings(
  settings: PublicParameterSettings,
  previous?: PublicUserScoreState,
): PublicUserScoreState {
  return {
    ...createDefaultUserScoreState(settings.mainWeights, settings.qualityWeights),
    panelOpen: previous?.panelOpen ?? false,
    preset: settings.customActive.score ? "custom" : "default",
    customActive: settings.customActive.score,
  };
}

export function ScannerPage() {
  const location = useLocation();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialRouteStateRef = useRef<ScannerRouteState | null>(null);
  if (initialRouteStateRef.current === null) {
    initialRouteStateRef.current = readScannerRouteState(searchParams);
  }
  const initialRouteState = initialRouteStateRef.current;
  const lastSyncedSearchRef = useRef(searchParams.toString());
  const applyingRouteStateRef = useRef(false);
  const [query, setQuery] = useState(initialRouteState.query);
  const [groupKey, setGroupKey] = useState(initialRouteState.groupKey);
  const [patternName, setPatternName] = useState(initialRouteState.patternName);
  const [selectedChartConditions, setSelectedChartConditions] = useState<string[]>(initialRouteState.selectedChartConditions);
  const [sortBy, setSortBy] = useState<SortKey>(initialRouteState.sortBy);
  const [sortDirection, setSortDirection] = useState<SortDirection>(initialRouteState.sortDirection);
  const [isQuickExploreOpen, setIsQuickExploreOpen] = useState(Boolean(initialRouteState.groupKey));
  const [showAllIndustries, setShowAllIndustries] = useState(Boolean(initialRouteState.groupKey));
  const [nameColumnWidth, setNameColumnWidth] = useState(14);
  const [currentPage, setCurrentPage] = useState(initialRouteState.currentPage);
  const [metricDraft, setMetricDraft] = useState<NumericRule>(() => defaultNumericRule("rs_score"));
  const metricDraftConfig = NUMERIC_FIELD_CONFIG[metricDraft.field];
  const [metricRules, setMetricRules] = useState<NumericRule[]>(initialRouteState.metricRules);
  const initialParameterSettingsRef = useRef(readPublicParameterSettings());
  const [userScore, setUserScore] = useState<PublicUserScoreState>(
    () => userScoreStateFromPublicSettings(initialParameterSettingsRef.current),
  );
  const [anomalySettings, setAnomalySettings] = useState<PublicAnomalySimulationSettings>(
    () => initialParameterSettingsRef.current.anomaly,
  );
  const [rsLeadLagSettings, setRsLeadLagSettings] = useState<RsLeadLagSettings>(
    () => readRsLeadLagSettings(DEFAULT_RS_LEAD_LAG_SETTINGS),
  );
  const deferredQuery = useDeferredValue(query.trim().toLowerCase());
  const compactQuery = useMemo(() => normalizeSearchToken(deferredQuery), [deferredQuery]);
  const queryVariants = useMemo(() => buildSearchQueries(deferredQuery), [deferredQuery]);

  const snapshotQuery = useQuery({
    queryKey: PUBLIC_SCAN_SNAPSHOT_QUERY_KEY,
    queryFn: fetchScannerSnapshot,
  });
  const rsLeadLagQuery = useQuery({
    queryKey: ["public", "rs", "lead-lag", "manifest"],
    queryFn: fetchRsLeadLagManifest,
    retry: false,
  });
  const parameterDefaultsQuery = useQuery({
    queryKey: ["public", "parameter-defaults"],
    queryFn: loadStaticParameterDefaults,
    staleTime: Infinity,
    retry: false,
  });

  const rows = snapshotQuery.data?.rows ?? [];
  const snapshotMeta = snapshotQuery.data?.snapshot;
  const filters = snapshotQuery.data?.filters;
  const parameterDefaults = parameterDefaultsQuery.data ?? null;
  const rsLeadLagManifest = rsLeadLagQuery.data ?? null;
  const parameterProfileLabel = parameterEvidenceLabel(parameterDefaults?.selection.status);
  const hasDataConnectionIssue = snapshotQuery.isError && rows.length === 0;
  const baselineWeights = useMemo<PublicUserScoreWeights>(
    () => ({
      rs: parameterDefaults?.shortterm.score.outer.rs ?? snapshotMeta?.weights?.rs ?? 50,
      chart: parameterDefaults?.shortterm.score.outer.pattern ?? snapshotMeta?.weights?.pattern ?? 35,
      quality: parameterDefaults?.shortterm.score.outer.quality ?? snapshotMeta?.weights?.quality ?? 15,
    }),
    [
      parameterDefaults?.shortterm.score.outer.pattern,
      parameterDefaults?.shortterm.score.outer.quality,
      parameterDefaults?.shortterm.score.outer.rs,
      snapshotMeta?.weights?.pattern,
      snapshotMeta?.weights?.quality,
      snapshotMeta?.weights?.rs,
    ],
  );
  const baselineQualityWeights = useMemo<PublicQualityDetailWeights>(
    () => ({
      atr: parameterDefaults?.shortterm.score.quality.component_weights.atr ?? DEFAULT_QUALITY_WEIGHTS.atr,
      gap20: parameterDefaults?.shortterm.score.quality.component_weights.gap20 ?? DEFAULT_QUALITY_WEIGHTS.gap20,
      gap60: parameterDefaults?.shortterm.score.quality.component_weights.gap60 ?? DEFAULT_QUALITY_WEIGHTS.gap60,
      vol_ratio: parameterDefaults?.shortterm.score.quality.component_weights.volume ?? DEFAULT_QUALITY_WEIGHTS.vol_ratio,
    }),
    [
      parameterDefaults?.shortterm.score.quality.component_weights.atr,
      parameterDefaults?.shortterm.score.quality.component_weights.gap20,
      parameterDefaults?.shortterm.score.quality.component_weights.gap60,
      parameterDefaults?.shortterm.score.quality.component_weights.volume,
    ],
  );
  const baselineRsSettings = useMemo<PublicRsScoreSettings>(
    () => normalizeRsScoreSettings({
      gapWeight: parameterDefaults?.shortterm.score.rs?.gap_weight
        ?? DEFAULT_RS_SCORE_SETTINGS.gapWeight,
      similarityWeight: parameterDefaults?.shortterm.score.rs?.similarity_weight
        ?? DEFAULT_RS_SCORE_SETTINGS.similarityWeight,
      scoreMax: parameterDefaults?.shortterm.score.rs?.score_max
        ?? DEFAULT_RS_SCORE_SETTINGS.scoreMax,
    }),
    [
      parameterDefaults?.shortterm.score.rs?.gap_weight,
      parameterDefaults?.shortterm.score.rs?.similarity_weight,
      parameterDefaults?.shortterm.score.rs?.score_max,
    ],
  );
  // Compatibility-only map used when the new manifest is unavailable. It is
  // never shown as RS in the UI and is not used when lead/lag analysis is active.
  const legacyRsScoreByCode = useMemo(
    () => buildRsDisplayScoreMap(rows, baselineRsSettings),
    [baselineRsSettings, rows],
  );
  const baselineAnomalySettings = useMemo<PublicAnomalySimulationSettings>(
    () => anomalySettingsFromScoreParameters(
      parameterDefaults?.anomaly.score_parameters,
      parameterDefaults?.anomaly.max_penalty ?? DEFAULT_ANOMALY_MAX_PENALTY,
      parameterDefaults?.anomaly.risk_scoring_version,
    ),
    [parameterDefaults?.anomaly.max_penalty, parameterDefaults?.anomaly.risk_scoring_version, parameterDefaults?.anomaly.score_parameters],
  );
  const anomalyProfileFingerprint = anomalySettingsProfileFingerprint(
    parameterDefaults?.selection.effective_profile_id ?? parameterDefaults?.profile_id,
    parameterDefaults?.config_fingerprint,
  );
  const deployedParameterSettings = useMemo<PublicParameterSettings>(() => ({
    rs: baselineRsSettings,
    mainWeights: baselineWeights,
    qualityWeights: baselineQualityWeights,
    anomaly: baselineAnomalySettings,
    customActive: { score: false, rs: false, anomaly: false },
  }), [baselineAnomalySettings, baselineQualityWeights, baselineRsSettings, baselineWeights]);

  useEffect(() => {
    const syncSharedParameterSettings = () => {
      const sharedSettings = readPublicParameterSettings(
        deployedParameterSettings,
        anomalyProfileFingerprint,
      );
      setUserScore((previous) => userScoreStateFromPublicSettings(sharedSettings, previous));
      setAnomalySettings(sharedSettings.anomaly);
      const leadLagDefaults = rsLeadLagManifest
        ? rsLeadLagSettingsFromWireDefaults(rsLeadLagManifest.default_weights)
        : DEFAULT_RS_LEAD_LAG_SETTINGS;
      setRsLeadLagSettings(readRsLeadLagSettings(leadLagDefaults));
    };
    syncSharedParameterSettings();
    window.addEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSharedParameterSettings);
    window.addEventListener(RS_LEAD_LAG_SETTINGS_EVENT, syncSharedParameterSettings);
    window.addEventListener("storage", syncSharedParameterSettings);
    return () => {
      window.removeEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSharedParameterSettings);
      window.removeEventListener(RS_LEAD_LAG_SETTINGS_EVENT, syncSharedParameterSettings);
      window.removeEventListener("storage", syncSharedParameterSettings);
    };
  }, [anomalyProfileFingerprint, deployedParameterSettings, rsLeadLagManifest]);

  useEffect(() => {
    if (!rsLeadLagManifest) return;
    setRsLeadLagSettings(readRsLeadLagSettings(
      rsLeadLagSettingsFromWireDefaults(rsLeadLagManifest.default_weights),
    ));
  }, [rsLeadLagManifest?.formula_fingerprint]);

  const rsLeadLagActive = validateRsLeadLagCompatibility(rsLeadLagManifest, [], {
    asOfDate: String(snapshotMeta?.scanned_at || "").slice(0, 10) || undefined,
    universeFingerprint: snapshotMeta?.membership_fingerprint
      || snapshotMeta?.universe_fingerprint
      || undefined,
  }).compatible;
  const roleBonusByCode = useMemo(
    () => rsLeadLagActive && rsLeadLagManifest
      ? buildRsLeadLagRoleBonusMap(rsLeadLagManifest.score_inputs, rsLeadLagSettings)
      : new Map(),
    [rsLeadLagActive, rsLeadLagManifest, rsLeadLagSettings],
  );
  const leadLagScoreByCode = useMemo(
    () => rsLeadLagActive && rsLeadLagManifest
      ? buildRsLeadLagDisplayScoreMap(rsLeadLagManifest.score_inputs, rsLeadLagSettings)
      : new Map<string, number>(),
    [rsLeadLagActive, rsLeadLagManifest, rsLeadLagSettings],
  );
  const anomalyPenaltyByCode = useMemo(
    () => new Map(rows.map((row) => [row.code, displayAnomalyPenalty(row, anomalySettings)])),
    [anomalySettings, rows],
  );
  const displayTotalScoreByCode = useMemo(
    () =>
      new Map(
        rows.map((row) => [
          row.code,
          weightedCompositeScore(
            row,
            rsLeadLagActive
              ? leadLagScoreByCode.get(row.code)
              : legacyRsScoreByCode.get(row.code) ?? row.rs_score,
            baselineWeights,
            anomalySettings,
            rsLeadLagActive
              ? computeUserQualityScore(row, baselineQualityWeights, { excludeVolumeConfirmation: true })
              : row.quality_score ?? 0,
          ) + (roleBonusByCode.get(row.code)?.bonus ?? 0),
        ]),
      ),
    [anomalySettings, baselineQualityWeights, baselineWeights, leadLagScoreByCode, legacyRsScoreByCode, roleBonusByCode, rows, rsLeadLagActive],
  );
  const derivedScoreByCode = useMemo(() => {
    if (!userScore.customActive && !rsLeadLagActive) return new Map<string, number>();
    const scoring = userScore.customActive
      ? userScore
      : { mainWeights: baselineWeights, qualityWeights: baselineQualityWeights };
    return new Map(
      rows.map((row) => [
        row.code,
        Math.round(
          Math.max(
            0,
            addRsLeadLagRoleBonus(computeUserScore(
              {
                ...row,
                rs_score: rsLeadLagActive
                  ? row.rs_score
                  : legacyRsScoreByCode.get(row.code) ?? row.rs_score,
              },
              scoring,
              {
                excludeVolumeConfirmation: rsLeadLagActive,
                ...(rsLeadLagActive ? { primaryScore: leadLagScoreByCode.get(row.code) ?? null } : {}),
              },
            ) - (
              anomalyPenalty(displayAnomalyPenalty(row, anomalySettings))
            ), roleBonusByCode.get(row.code)?.bonus),
          ) * 10,
        ) / 10,
      ]),
    );
  }, [anomalySettings, baselineQualityWeights, baselineWeights, leadLagScoreByCode, legacyRsScoreByCode, roleBonusByCode, rows, rsLeadLagActive, userScore]);
  const includeUserScore = userScore.customActive || rsLeadLagActive;
  const currentPrimaryScoreLabel = rsLeadLagActive ? "선후행주 기반 추천점수" : "추천점수";
  const activeMainWeights = userScore.customActive ? userScore.mainWeights : baselineWeights;
  const activeQualityWeights = userScore.customActive ? userScore.qualityWeights : baselineQualityWeights;
  const sortKeyOptions = useMemo(() => [...PRIMARY_SORT_KEYS, ...(includeUserScore ? ["user_score"] : []), "anomaly_penalty"] as SortKey[], [includeUserScore]);

  useEffect(() => {
    // Keep the default scanner order aligned with the active score basis.
    if (includeUserScore && sortBy === "total_score") {
      setSortBy("user_score");
      setSortDirection("desc");
      return;
    }
    if (!includeUserScore && sortBy === "user_score") {
      setSortBy("total_score");
      setSortDirection("desc");
    }
  }, [includeUserScore, sortBy]);

  useEffect(() => {
    const currentSearch = searchParams.toString();
    if (currentSearch === lastSyncedSearchRef.current) return;

    applyingRouteStateRef.current = true;
    lastSyncedSearchRef.current = currentSearch;
    const routeState = readScannerRouteState(searchParams);
    setQuery(routeState.query);
    setGroupKey(routeState.groupKey);
    setPatternName(routeState.patternName);
    setSelectedChartConditions(routeState.selectedChartConditions);
    setMetricRules(routeState.metricRules);
    setSortBy(routeState.sortBy);
    setSortDirection(routeState.sortDirection);
    setCurrentPage(routeState.currentPage);
    if (routeState.groupKey) {
      setIsQuickExploreOpen(true);
      setShowAllIndustries(true);
    }
  }, [searchParams]);

  useEffect(() => {
    if (applyingRouteStateRef.current) {
      applyingRouteStateRef.current = false;
      return;
    }

    const nextParams = writeScannerRouteState({
      query,
      groupKey,
      patternName,
      selectedChartConditions,
      metricRules,
      sortBy,
      sortDirection,
      currentPage,
    });
    const nextSearch = nextParams.toString();
    if (nextSearch === searchParams.toString()) {
      lastSyncedSearchRef.current = nextSearch;
      return;
    }
    lastSyncedSearchRef.current = nextSearch;
    setSearchParams(nextParams, { replace: true });
  }, [
    currentPage,
    groupKey,
    metricRules,
    patternName,
    query,
    searchParams,
    selectedChartConditions,
    setSearchParams,
    sortBy,
    sortDirection,
  ]);

  useEffect(() => {
    if (!sortKeyOptions.includes(sortBy)) {
      setSortBy("total_score");
    }
  }, [sortBy, sortKeyOptions]);

  const filteredRows = useMemo(() => {
    return [...rows]
      .filter((row) => {
        if (groupKey && (row.group_key || "") !== groupKey) return false;
        if (patternName && primaryChartState(row) !== patternName) return false;
        if (selectedChartConditions.length) {
          const rowConditions = chartConditionsForRow(row);
          if (!selectedChartConditions.every((condition) => rowConditions.includes(condition))) return false;
        }
        if (!rowMatchesSearch(row, deferredQuery, compactQuery, queryVariants)) return false;
        if (!metricRules.every((rule) => evaluateNumericRule(row, rule, {
          leadLagScoreByCode: rsLeadLagActive ? leadLagScoreByCode : undefined,
          legacyRsScoreByCode: rsLeadLagActive ? undefined : legacyRsScoreByCode,
          totalScoreByCode: displayTotalScoreByCode,
        }))) return false;
        return true;
      })
      .sort((left, right) => {
        if (deferredQuery) {
          const rankDelta = rankSearchMatch(left, deferredQuery, compactQuery, queryVariants) - rankSearchMatch(right, deferredQuery, compactQuery, queryVariants);
          if (rankDelta !== 0) return rankDelta;
        }
        if (sortBy === "user_score") {
          const delta = (derivedScoreByCode.get(right.code) ?? Number.NEGATIVE_INFINITY) - (derivedScoreByCode.get(left.code) ?? Number.NEGATIVE_INFINITY);
          const directedDelta = sortDirection === "asc" ? -delta : delta;
          if (Number.isFinite(directedDelta) && directedDelta !== 0) return directedDelta;
          return left.code.localeCompare(right.code);
        }
        if (sortBy === "anomaly_penalty") {
          const leftPenalty = anomalyPenaltyByCode.get(left.code);
          const rightPenalty = anomalyPenaltyByCode.get(right.code);
          if (leftPenalty == null && rightPenalty == null) return left.code.localeCompare(right.code);
          if (leftPenalty == null) return 1;
          if (rightPenalty == null) return -1;
          const delta = rightPenalty - leftPenalty;
          const directedDelta = sortDirection === "asc" ? -delta : delta;
          return directedDelta || left.code.localeCompare(right.code);
        }
        const rightValue =
          sortBy === "rs_score"
            ? (rsLeadLagActive
              ? leadLagScoreByCode.get(right.code)
              : legacyRsScoreByCode.get(right.code) ?? right.rs_score) ?? Number.NEGATIVE_INFINITY
            : sortBy === "total_score"
              ? displayTotalScoreByCode.get(right.code) ?? SORT_ACCESSORS.total_score(right)
              : (SORT_ACCESSORS[sortBy] ?? SORT_ACCESSORS.total_score)(right);
        const leftValue =
          sortBy === "rs_score"
            ? (rsLeadLagActive
              ? leadLagScoreByCode.get(left.code)
              : legacyRsScoreByCode.get(left.code) ?? left.rs_score) ?? Number.NEGATIVE_INFINITY
            : sortBy === "total_score"
              ? displayTotalScoreByCode.get(left.code) ?? SORT_ACCESSORS.total_score(left)
              : (SORT_ACCESSORS[sortBy] ?? SORT_ACCESSORS.total_score)(left);
        const delta = rightValue - leftValue;
        const directedDelta = sortDirection === "asc" ? -delta : delta;
        if (Number.isFinite(directedDelta) && directedDelta !== 0) return directedDelta;
        return left.code.localeCompare(right.code);
      });
  }, [anomalyPenaltyByCode, compactQuery, deferredQuery, derivedScoreByCode, displayTotalScoreByCode, groupKey, leadLagScoreByCode, legacyRsScoreByCode, metricRules, patternName, queryVariants, rows, rsLeadLagActive, selectedChartConditions, sortBy, sortDirection]);

  const paginationResetKey = useMemo(
    () =>
      JSON.stringify({
        deferredQuery,
        groupKey,
        patternName,
        selectedChartConditions,
        metricRules,
        sortBy,
        sortDirection,
        rsLeadLagSettings,
        userScore: userScore.customActive
          ? {
              preset: userScore.preset,
              mainWeights: userScore.mainWeights,
              qualityWeights: userScore.qualityWeights,
            }
          : "default",
      }),
    [deferredQuery, groupKey, metricRules, patternName, rsLeadLagSettings, selectedChartConditions, sortBy, sortDirection, userScore.customActive, userScore.mainWeights, userScore.preset, userScore.qualityWeights],
  );
  const previousPaginationResetKeyRef = useRef<string | null>(null);

  useEffect(() => {
    if (previousPaginationResetKeyRef.current === null) {
      previousPaginationResetKeyRef.current = paginationResetKey;
      return;
    }
    if (previousPaginationResetKeyRef.current === paginationResetKey) return;
    previousPaginationResetKeyRef.current = paginationResetKey;
    setCurrentPage(1);
  }, [paginationResetKey]);

  const groupCounts = useMemo(() => {
    const counts = new Map<string, number>();
    rows.forEach((row) => {
      const key = String(row.group_key || "").trim();
      if (!key) return;
      counts.set(key, (counts.get(key) || 0) + 1);
    });
    return Array.from(counts.entries())
      .map(([value, count]) => ({ value, count }))
      .sort((left, right) => {
        if (right.count !== left.count) return right.count - left.count;
        return formatCategoryLabel(left.value).localeCompare(formatCategoryLabel(right.value), "ko");
      });
  }, [rows]);
  const populatedGroups = groupCounts.map((group) => group.value);
  const industryOptions = uniqueValues([...(filters?.industry_options ?? []), ...(filters?.group_keys ?? []), ...populatedGroups]);
  const visibleIndustryButtons = showAllIndustries ? groupCounts : groupCounts.slice(0, INDUSTRY_COLLAPSED_LIMIT);
  const matchedIndustry = deferredQuery
    ? industryOptions.find((industry) => normalizeSearchToken(industry) === compactQuery || normalizeSearchToken(industry).includes(compactQuery))
    : null;
  const matchedIndustryLabel = matchedIndustry ? formatCategoryLabel(matchedIndustry) : null;
  const isKnownEmptyIndustry = Boolean(deferredQuery && matchedIndustry && filteredRows.length === 0);
  const totalPages = Math.max(1, Math.ceil(filteredRows.length / SCANNER_PAGE_SIZE));
  const safePage = Math.min(currentPage, totalPages);
  const pageStart = (safePage - 1) * SCANNER_PAGE_SIZE;
  const visibleRows = filteredRows.slice(pageStart, pageStart + SCANNER_PAGE_SIZE);
  const pageNumbers = useMemo(() => {
    const windowStart = Math.max(1, Math.min(safePage - Math.floor(PAGE_NUMBER_WINDOW / 2), totalPages - PAGE_NUMBER_WINDOW + 1));
    const windowEnd = Math.min(totalPages, windowStart + PAGE_NUMBER_WINDOW - 1);
    return Array.from({ length: windowEnd - windowStart + 1 }, (_, index) => windowStart + index);
  }, [safePage, totalPages]);
  const chartTypeOptions = uniqueValues([...(filters?.primary_chart_states ?? []), ...(filters?.pattern_names ?? []), ...CHART_TYPE_VALUES]).filter((value) =>
    CHART_TYPE_VALUES.includes(value),
  );
  const chartConditionOptions = uniqueValues([...(filters?.chart_condition_options ?? []), ...DEFAULT_CHART_CONDITIONS]).filter(
    (value) => !CHART_TYPE_VALUES.includes(value) && value !== "NONE",
  );
  const activeChips = [
    groupKey ? { key: "group", label: `산업군: ${formatCategoryLabel(groupKey)}`, clear: () => setGroupKey("") } : null,
    patternName ? { key: "pattern", label: `차트 유형: ${formatPatternLabel(patternName)}`, clear: () => setPatternName("") } : null,
    ...selectedChartConditions.map((condition) => ({ key: `condition-${condition}`, label: `보조 조건: ${formatPublicChartCondition(condition)}`, clear: () => setSelectedChartConditions((prev) => prev.filter((item) => item !== condition)) })),
    deferredQuery ? { key: "query", label: `검색: ${query}`, clear: () => setQuery("") } : null,
    ...metricRules.map((rule, index) => ({ key: `metric-${index}`, label: metricChipLabel(rule), clear: () => setMetricRules((prev) => prev.filter((_, itemIndex) => itemIndex !== index)) })),
    userScore.customActive
      ? {
          key: "user-score",
          label: `사용자 기준 점수: ${USER_SCORE_PRESETS.find((item) => item.value === userScore.preset)?.label || "직접 조정"}`,
           clear: () => {
             setUserScore((prev) => ({ ...createDefaultUserScoreState(baselineWeights, baselineQualityWeights), panelOpen: prev.panelOpen }));
             setSortBy("total_score");
             setSortDirection("desc");
           },
        }
      : null,
  ].filter((chip): chip is { key: string; label: string; clear: () => void } => Boolean(chip));
  const hasResettableState = Boolean(
    query.trim() ||
      groupKey ||
      patternName ||
      selectedChartConditions.length ||
       metricRules.length ||
       sortBy !== "total_score" ||
       sortDirection !== "desc" ||
       userScore.customActive,
  );
  const scannerEmptyDescription = snapshotQuery.isLoading
    ? "데이터를 불러오는 중입니다."
    : hasDataConnectionIssue
      ? "잠시 후 다시 확인해주세요."
      : "검색어나 필터를 바꿔 다시 확인해보세요.";

  const scannerTableStyle = { "--scanner-name-col": `${nameColumnWidth}rem` } as CSSProperties;
  const resolvedScannerEmptyDescription =
    isKnownEmptyIndustry && matchedIndustryLabel
      ? `${matchedIndustryLabel} 산업군은 현재 종목검색 결과가 없습니다.`
      : scannerEmptyDescription;
  const stockDetailReturnLocation = `${location.pathname}${location.search}${location.hash}`;

  const clearAllFilters = () => {
    setQuery("");
    setGroupKey("");
    setPatternName("");
    setSelectedChartConditions([]);
    setSortBy("total_score");
    setSortDirection("desc");
    setMetricRules([]);
  };

  const handleNameColumnResizeStart = (event: ReactPointerEvent<HTMLButtonElement>) => {
    event.preventDefault();
    const startX = event.clientX;
    const startWidth = nameColumnWidth;
    event.currentTarget.setPointerCapture?.(event.pointerId);

    const handlePointerMove = (moveEvent: PointerEvent) => {
      const nextWidth = Math.min(28, Math.max(10, startWidth + (moveEvent.clientX - startX) / 16));
      setNameColumnWidth(Math.round(nextWidth * 10) / 10);
    };

    const stopResize = () => {
      window.removeEventListener("pointermove", handlePointerMove);
      window.removeEventListener("pointerup", stopResize);
      window.removeEventListener("pointercancel", stopResize);
    };

    window.addEventListener("pointermove", handlePointerMove);
    window.addEventListener("pointerup", stopResize);
    window.addEventListener("pointercancel", stopResize);
  };

  const renderSortHeader = (field: SortKey, label: string) => {
    const active = sortBy === field;
    const nextDirection: SortDirection = active && sortDirection === "desc" ? "asc" : "desc";
    const nextDirectionLabel = nextDirection === "asc" ? "낮은 순" : "높은 순";
    return (
      <button
        type="button"
        className={active ? "table-sort-button is-active" : "table-sort-button"}
        aria-label={`${label} ${nextDirectionLabel}으로 정렬`}
        aria-pressed={active}
        onClick={() => {
          setSortBy(field);
          setSortDirection(nextDirection);
        }}
      >
        <span>{label}</span>
        {active ? <span aria-hidden="true">{sortDirection === "desc" ? "↓" : "↑"}</span> : null}
      </button>
    );
  };

  const mobileSortLabels: Partial<Record<SortKey, string>> = {
    total_score: "추천점수",
    user_score: "선후행 기반 추천점수",
    rs_score: "선후행주 점수",
    quality_score: "안정성",
    pattern_score: "차트 유형",
    anomaly_penalty: "공매도 감점",
  };
  const mobileSortKeyOptions = sortKeyOptions.filter((key) => (
    includeUserScore ? key !== "total_score" : key !== "user_score"
  ));
  const mobileSortControls = (
    <div className="scanner-mobile-sort-controls" aria-label="검색 결과 정렬">
      <label>
        <span>정렬</span>
        <select
          value={sortBy}
          onChange={(event) => {
            const nextSort = event.target.value as SortKey;
            setSortBy(nextSort);
            setSortDirection("desc");
            setCurrentPage(1);
          }}
        >
          {mobileSortKeyOptions.map((key) => (
            <option key={key} value={key}>{mobileSortLabels[key] || formatSortLabel(key)}</option>
          ))}
        </select>
      </label>
      <button
        type="button"
        aria-label={sortDirection === "desc" ? "낮은 순으로 변경" : "높은 순으로 변경"}
        onClick={() => {
          setSortDirection((current) => (current === "desc" ? "asc" : "desc"));
          setCurrentPage(1);
        }}
      >
        {sortDirection === "desc" ? "높은 순" : "낮은 순"}
      </button>
    </div>
  );

  return (
    <div className="page-grid">
      <PageMeta
        title="한국 주식 종목검색 | K Stock"
        description="한국 주식 종목을 코드, 이름, 산업군, 차트 유형, 변동성 필터로 검색하고 공개 스냅샷 기준으로 비교합니다."
      />
      <Panel title="" hideHeader className="scanner-page-panel">
        <PublicControlShell
          className="scanner-public-control-shell"
          search={(
            <section className="scanner-command" aria-label="종목 빠른 검색">
              <div className="scanner-command-main">
                <label className="field-block scanner-search-field">
                  <span>종목명 또는 코드</span>
                  <div className="scanner-search-input-row">
                    <input
                      value={query}
                      onChange={(event) => setQuery(event.target.value)}
                      placeholder="예: 삼성전자, 005930, 조선"
                      aria-label="종목명 또는 코드 검색"
                      autoComplete="off"
                    />
                    {hasResettableState ? (
                      <button type="button" onClick={clearAllFilters}>
                        초기화
                      </button>
                    ) : null}
                  </div>
                </label>
              </div>
            </section>
          )}
          meta={(
            <div className="scanner-toolbar-meta" aria-live="polite">
              <PublicInfoHint
                label="선후행주 기준"
                detail="업종 내 선행·후행 관계 점수를 우선 사용합니다. 관계가 확인되지 않은 종목은 차트·안정성 점수만으로 순위를 계산합니다."
              >
                <span>{rsLeadLagActive ? "분석 적용" : "분석 미적용"}</span>
              </PublicInfoHint>
              <span>{`${formatInteger(filteredRows.length)}종목 검색 결과`}</span>
              <span>{`${formatInteger(rows.length)}종목 공통 표`}</span>
              <span>{parameterProfileLabel}</span>
            </div>
          )}
          notices={hasDataConnectionIssue ? <p className="scanner-control-notice is-warning">공개 데이터를 확인 중입니다.</p> : null}
          mobileSort={mobileSortControls}
        >

        <details
          className={`scanner-topic-map${showAllIndustries ? " is-expanded" : ""}`}
          open={isQuickExploreOpen}
          onToggle={(event) => setIsQuickExploreOpen(event.currentTarget.open)}
        >
          <summary
            className="scanner-topic-heading"
            aria-label={`빠른 탐색 ${isQuickExploreOpen ? "접기" : "펼치기"}`}
          >
            <strong>빠른 탐색</strong>
            <span className="scanner-topic-disclosure" aria-hidden="true">{isQuickExploreOpen ? "-" : "+"}</span>
          </summary>
          <div className="scanner-topic-content">
            <div className="scanner-topic-group">
              <span>테마</span>
              <div className="scanner-topic-buttons">
                {TOPIC_QUICK_SEARCHES.map((topic) => (
                  <button
                    key={topic.query}
                    type="button"
                    className={normalizeSearchToken(query) === normalizeSearchToken(topic.query) ? "is-active" : ""}
                    onClick={() => {
                      setQuery(topic.query);
                      setGroupKey("");
                      setPatternName("");
                    }}
                  >
                    <strong>{topic.label}</strong>
                  </button>
                ))}
              </div>
            </div>
            {industryOptions.length ? (
              <div className="scanner-topic-group">
                <span>산업군</span>
                <div className="scanner-topic-buttons">
                  {visibleIndustryButtons.map(({ value: industry, count }) => {
                    return (
                      <button
                        key={industry}
                        type="button"
                        className={groupKey === industry || deferredQuery === industry.toLowerCase() ? "is-active" : ""}
                        onClick={() => {
                          setQuery("");
                          setGroupKey(industry);
                        }}
                      >
                        <strong>{formatCategoryLabel(industry)}</strong>
                        <span>{`${formatInteger(count)}개`}</span>
                      </button>
                    );
                  })}
                  {groupCounts.length > INDUSTRY_COLLAPSED_LIMIT ? (
                    <button type="button" className="scanner-industry-more" onClick={() => setShowAllIndustries((value) => !value)}>
                      <strong>{showAllIndustries ? "간단히 보기" : `전체 ${formatInteger(groupCounts.length)}개 보기`}</strong>
                      <span>{showAllIndustries ? "접기" : `+${formatInteger(groupCounts.length - INDUSTRY_COLLAPSED_LIMIT)}개`}</span>
                    </button>
                  ) : null}
                </div>
              </div>
            ) : null}
          </div>
        </details>

        <details className="scanner-advanced-panel">
          <summary>필터</summary>
          <div className="scanner-workbench-panel">
            <section className="scanner-condition-filter" aria-label="차트 유형">
                <div className="scanner-condition-filter-head">
                  <PublicInfoHint label="차트 유형" detail="최근 가격 흐름을 분류한 유형입니다. 매수 신호나 확정 예측은 아닙니다.">
                    <strong>차트 유형</strong>
                  </PublicInfoHint>
                </div>
                <div className="scanner-condition-buttons">
                  <PublicInfoHint
                    label="전체 종목"
                    detail="차트 유형을 제한하지 않고 모든 종목을 표시합니다."
                    focusable={false}
                    touchEnabled={false}
                  >
                    <button
                      type="button"
                      aria-label="전체 종목. 차트 유형을 제한하지 않고 모든 종목을 표시합니다."
                      className={!patternName ? "is-active" : ""}
                      onClick={() => setPatternName("")}
                    >
                      전체 종목
                    </button>
                  </PublicInfoHint>
                  {chartTypeOptions.map((pattern) => {
                    const active = patternName === pattern;
                    const label = formatPatternLabel(pattern);
                    const detail = PATTERN_HELP[pattern] || "최근 가격 흐름을 분류한 후보입니다. 매수 신호나 확정 예측은 아닙니다.";
                    return (
                      <PublicInfoHint key={pattern} label={label} detail={detail} focusable={false} touchEnabled={false}>
                        <button
                          type="button"
                          aria-label={`${label}. ${detail}`}
                          className={active ? "is-active" : ""}
                          onClick={() => setPatternName((prev) => (prev === pattern ? "" : pattern))}
                        >
                          {label}
                        </button>
                      </PublicInfoHint>
                    );
                  })}
                </div>
            </section>

            <section className="scanner-condition-filter" aria-label="보조 조건">
                <div className="scanner-condition-filter-head">
                  <PublicInfoHint label="보조 조건" detail="차트 유형과 함께 확인할 거래량·변동성·추세 조건입니다.">
                    <strong>보조 조건</strong>
                  </PublicInfoHint>
                </div>
                <div className="scanner-condition-buttons">
                  {chartConditionOptions.map((condition) => {
                    const active = selectedChartConditions.includes(condition);
                    const label = formatPublicChartCondition(condition);
                    const detail = CHART_CONDITION_HELP[condition] || "차트 유형과 함께 확인하는 보조 조건입니다.";
                    return (
                      <PublicInfoHint key={condition} label={label} detail={detail} focusable={false} touchEnabled={false}>
                        <button
                          type="button"
                          aria-label={`${label}. ${detail}`}
                          className={active ? "is-active" : ""}
                          onClick={() =>
                            setSelectedChartConditions((prev) =>
                              prev.includes(condition) ? prev.filter((item) => item !== condition) : [...prev, condition],
                            )
                          }
                        >
                          {label}
                        </button>
                      </PublicInfoHint>
                    );
                  })}
                </div>
            </section>

            <section className="scanner-condition-filter" aria-label="수치 조건">
                <div className="scanner-condition-filter-head">
                  <PublicInfoHint label="수치 조건" detail="선택한 수치가 현재 공개 스냅샷의 조건을 만족하는 종목만 남깁니다.">
                    <strong>수치 조건</strong>
                  </PublicInfoHint>
                </div>
                <div className="scanner-rule-builder">
                  <label className="field-block">
                    <span>항목</span>
                    <div className="scanner-rule-field-hint">
                      <PublicInfoHint
                        label={metricDraftConfig.label}
                        detail={metricDraftConfig.detail}
                        focusable={false}
                        touchEnabled={false}
                      >
                        <select
                          value={metricDraft.field}
                          aria-label={`수치 조건 항목. 현재 ${metricDraftConfig.label}. ${metricDraftConfig.detail}`}
                          onChange={(event) => setMetricDraft(defaultNumericRule(event.target.value as NumericField))}
                        >
                          <optgroup label="KSTOCK 점수 · 사이트 내부 0~100">
                            {VISIBLE_NUMERIC_FIELD_OPTIONS.filter((item) => item.category === "score").map((item) => (
                              <option key={item.value} value={item.value}>
                                {item.label}
                              </option>
                            ))}
                          </optgroup>
                          <optgroup label="시장·통계 지표">
                            {VISIBLE_NUMERIC_FIELD_OPTIONS.filter((item) => item.category === "metric").map((item) => (
                              <option key={item.value} value={item.value}>
                                {item.label}
                              </option>
                            ))}
                          </optgroup>
                        </select>
                      </PublicInfoHint>
                    </div>
                  </label>
                  <label className="field-block">
                    <span>조건</span>
                    <select value={metricDraft.operator} onChange={(event) => setMetricDraft((prev) => ({ ...prev, operator: event.target.value as RuleOperator }))}>
                      {Object.entries(OPERATOR_LABELS).map(([value, label]) => (
                        <option key={value} value={value}>
                          {label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="field-block">
                    <span>{`기준값 (${metricDraftConfig.unit})`}</span>
                    <div className="scanner-rule-value-control">
                      <input
                        type="number"
                        step={metricDraftConfig.inputStep}
                        value={numericRuleDisplayValue(metricDraft.field, metricDraft.value)}
                        aria-label={`${metricDraftConfig.label} 기준값 ${metricDraftConfig.unit}`}
                        onChange={(event) => setMetricDraft((prev) => ({
                          ...prev,
                          value: numericRuleInternalValue(prev.field, Number(event.target.value || 0)),
                        }))}
                      />
                      <span aria-hidden="true">{metricDraftConfig.unit}</span>
                    </div>
                  </label>
                  <button type="button" className="scanner-rule-apply" onClick={() => setMetricRules((prev) => [...prev, metricDraft])}>
                    조건 적용
                  </button>
                </div>
            </section>
          </div>
        </details>

        {activeChips.length ? (
          <div className="scanner-chip-row" aria-label="적용된 검색 조건">
            {activeChips.map((chip) => (
              <button key={chip.key} type="button" onClick={chip.clear}>
                {chip.label}
                <span aria-hidden="true">×</span>
              </button>
            ))}
          </div>
        ) : null}

        </PublicControlShell>

        <ScannerPublicOverview
          rows={visibleRows}
          summaryRows={filteredRows}
          snapshotMeta={snapshotMeta}
          showStateColumn={false}
          showSnapshotStrip
          tableClassName="data-table scanner-data-table"
          tableShellClassName="scanner-data-table-shell"
          tableStyle={scannerTableStyle}
          mobileVariant="decision"
          mobileRankOffset={pageStart}
          onNameColumnResizeStart={handleNameColumnResizeStart}
          renderTotalHeader={renderSortHeader(includeUserScore ? "user_score" : "total_score", currentPrimaryScoreLabel)}
          renderPatternHeader={renderSortHeader("pattern_score", "차트 유형")}
          renderCodeCell={(row) => <Link to={`/stocks/${row.code}`} state={{ from: stockDetailReturnLocation }}>{row.code}</Link>}
          renderNameCell={(row) => (
            <div className="cell-stack">
              <Link to={`/stocks/${row.code}`} state={{ from: stockDetailReturnLocation }}>{row.name || row.code}</Link>
              <span className="cell-subtle">{formatRowCategoryLabel(row)}</span>
            </div>
          )}
          renderTotalCell={(row) => {
            const finalScore = includeUserScore
              ? derivedScoreByCode.get(row.code)
              : displayTotalScoreByCode.get(row.code);
            const appliedDeduction = anomalyPenalty(anomalyPenaltyByCode.get(row.code));
            const roleInfo = roleBonusByCode.get(row.code);
            const roleBonus = roleInfo?.bonus ?? 0;
            const baseRecommendationScore = finalScore != null
              ? finalScore + appliedDeduction - roleBonus
              : null;
            const normalizedMainWeights = normalizeWeightMap(activeMainWeights);
            const leadLagScore = leadLagScoreByCode.get(row.code);
            const qualityScore = includeUserScore
              ? computeUserQualityScore(row, activeQualityWeights, { excludeVolumeConfirmation: rsLeadLagActive })
              : row.quality_score;
            return (
              <ScannerHoverHint
                label={`${currentPrimaryScoreLabel} 상세`}
                detail={(
                  <ScannerScoreDetail
                    title={`${currentPrimaryScoreLabel} ${formatNumber(finalScore, 1)}`}
                    rows={[
                      { label: "선후행주 점수", value: weightedScoreDetail(leadLagScore, normalizedMainWeights.rs) },
                      { label: "차트 유형 점수", value: weightedScoreDetail(row.pattern_score, normalizedMainWeights.chart) },
                      { label: "가격·거래 안정성", value: weightedScoreDetail(qualityScore, normalizedMainWeights.quality) },
                      { label: "공매도·대차", value: `-${formatNumber(appliedDeduction, 1)}점` },
                      { label: "선행·후행 역할", value: roleBonus > 0 ? `+${formatNumber(roleBonus, 1)}점 · ${roleInfo?.role === "leader" ? "선행주" : "후행주"}` : "가산 없음" },
                    ]}
                    footer={baseRecommendationScore != null
                      ? `기본 ${formatNumber(baseRecommendationScore, 1)} - 감점 ${formatNumber(appliedDeduction, 1)} + 역할 ${formatNumber(roleBonus, 1)} = 최종 ${formatNumber(finalScore, 1)}`
                      : undefined}
                  />
                )}
              >
                <div className="cell-stack">
                  <strong className="table-emphasis">
                    {`${currentPrimaryScoreLabel} ${formatNumber(finalScore, 1)}`}
                  </strong>
                </div>
              </ScannerHoverHint>
            );
          }}
          renderPatternCell={(row) => {
            const patternMetrics = formatMetricParts([
              { label: "유형점수", value: row.pattern_score },
              { label: "20일선", value: row.gap20, digits: 2 },
            ]);
            const chartConditions = chartConditionsForRow(row).slice(0, 3).map(formatPublicChartCondition).filter(Boolean).join(" · ");
            return (
              <ScannerHoverHint
                label="차트 유형 구성"
                detail={(
                  <ScannerScoreDetail
                    title={formatPatternLabel(primaryChartState(row))}
                    rows={[
                      { label: "차트 유형 점수", value: `${formatNumber(row.pattern_score, 1)}점` },
                      { label: "20일선 거리", value: typeof row.gap20 === "number" && Number.isFinite(row.gap20) ? `${formatNumber(row.gap20, 2)}%` : "미관측" },
                      { label: "조건", value: chartConditions || "해당 없음" },
                    ]}
                  />
                )}
              >
                <div className="cell-stack">
                  <strong className="scanner-single-line">{formatCompactPatternLabel(primaryChartState(row))}</strong>
                  {patternMetrics ? <span className="cell-subtle scanner-single-line">{patternMetrics}</span> : null}
                </div>
              </ScannerHoverHint>
            );
          }}
          renderMobileSummary={(row) => {
            const primaryReason = (row.signal_reasons || []).map(formatPublicSignalReason).filter(Boolean)[0];
            return (
              <>
                <strong>{formatPatternLabel(primaryChartState(row))}</strong>
                <small>{primaryReason || "분류 사유 미관측"}</small>
              </>
            );
          }}
          renderMobileBadge={(row) => {
            const appliedDeduction = anomalyPenalty(anomalyPenaltyByCode.get(row.code));
            const penaltySource = anomalyPenaltyByCode.get(row.code);
            return (
              <>
                <StatusBadge tone="info">{mobileSignalLabel(row.signal_state)}</StatusBadge>
                {penaltySource == null ? <StatusBadge tone="muted">공매도 미관측</StatusBadge> : null}
                {penaltySource != null && appliedDeduction > 0 ? (
                  <StatusBadge tone={anomalyPenaltyTone(penaltySource, anomalySettings.maxPenalty)}>
                    {`공매도 감점 -${formatNumber(appliedDeduction, 1)}점`}
                  </StatusBadge>
                ) : null}
              </>
            );
          }}
          renderMobilePrimaryMetric={(row) =>
            includeUserScore
              ? formatNumber(derivedScoreByCode.get(row.code), 1)
              : formatNumber(displayTotalScoreByCode.get(row.code), 1)
          }
          renderMobileSecondaryMetric={(row) =>
            formatMetricParts([
              { label: "선후행주", value: leadLagScoreByCode.get(row.code) },
              { label: "차트", value: row.pattern_score },
              { label: "안정성", value: includeUserScore ? computeUserQualityScore(row, activeQualityWeights, { excludeVolumeConfirmation: rsLeadLagActive }) : row.quality_score },
            ])
          }
          renderMobileExplanation={(row) => {
            const finalScore = includeUserScore
              ? derivedScoreByCode.get(row.code)
              : displayTotalScoreByCode.get(row.code);
            const appliedDeduction = anomalyPenalty(anomalyPenaltyByCode.get(row.code));
            const roleBonus = roleBonusByCode.get(row.code)?.bonus ?? 0;
            const baseRecommendationScore = finalScore != null
              ? finalScore + appliedDeduction - roleBonus
              : null;
            const normalizedMainWeights = normalizeWeightMap(activeMainWeights);
            const leadLagScore = leadLagScoreByCode.get(row.code);
            const qualityScore = includeUserScore
              ? computeUserQualityScore(row, activeQualityWeights, { excludeVolumeConfirmation: rsLeadLagActive })
              : row.quality_score;
            const chartConditions = chartConditionsForRow(row).slice(0, 3).map(formatPublicChartCondition).filter(Boolean).join(" · ");
            return (
              <>
                <p className="mobile-result-score-boundary">
                  현재 스냅샷의 비교·정렬값입니다. 매수 신호·상승확률·수익 예측이 아닙니다.
                </p>
                <ScannerScoreDetail
                  title={`비교점수 ${formatNumber(finalScore, 1)}`}
                  rows={[
                    { label: "선후행주 점수", value: weightedScoreDetail(leadLagScore, normalizedMainWeights.rs) },
                    { label: "차트 유형 점수", value: weightedScoreDetail(row.pattern_score, normalizedMainWeights.chart) },
                    { label: "가격·거래 안정성", value: weightedScoreDetail(qualityScore, normalizedMainWeights.quality) },
                    { label: "공매도·대차", value: `-${formatNumber(appliedDeduction, 1)}점` },
                    { label: "선행·후행 역할", value: roleBonus > 0 ? `+${formatNumber(roleBonus, 1)}점` : "가산 없음" },
                  ]}
                  footer={baseRecommendationScore != null
                    ? `기본 ${formatNumber(baseRecommendationScore, 1)} - 감점 ${formatNumber(appliedDeduction, 1)} + 역할 ${formatNumber(roleBonus, 1)} = 최종 ${formatNumber(finalScore, 1)}`
                    : undefined}
                />
                <ScannerScoreDetail
                  title={formatPatternLabel(primaryChartState(row))}
                  rows={[
                    { label: "차트 유형 점수", value: `${formatNumber(row.pattern_score, 1)}점` },
                    { label: "20일선 거리", value: typeof row.gap20 === "number" && Number.isFinite(row.gap20) ? `${formatNumber(row.gap20, 2)}%` : "미관측" },
                    { label: "조건", value: chartConditions || "해당 없음" },
                  ]}
                />
                <ScannerScoreDetail
                  title={`가격·거래 안정성 ${formatNumber(qualityScore, 1)}`}
                  rows={qualityDetailRows(row, activeQualityWeights, rsLeadLagActive)}
                  footer={`가중 합산 ${formatNumber(qualityScore, 1)}점`}
                />
              </>
            );
          }}
          mobilePrimaryLabel={rsLeadLagActive ? "선후행주 기반 추천점수" : "추천점수"}
          mobileSecondaryLabel="구성 점수"
          renderMobileDetailHref={(row) => `/stocks/${row.code}`}
          renderMobileTitleLink={(href, _row, _normalized, children) => (
            <Link className="mobile-result-title-link" to={href} state={{ from: stockDetailReturnLocation }}>
              {children}
            </Link>
          )}
          renderMobileDetailLink={(href) => (
            <Link
              className="mobile-result-action"
              to={href}
              state={{ from: stockDetailReturnLocation }}
            >
              상세
            </Link>
          )}
          trailingColumns={[
            {
              header: renderSortHeader("rs_score", "선후행주 점수"),
              dataLabel: "선후행주 점수",
              renderCell: (row) => (
                <div className="cell-stack">
                  <strong>{formatNumber(leadLagScoreByCode.get(row.code), 1)}</strong>
                  <span className="cell-subtle">관계 확인 점수</span>
                </div>
              ),
            },
            {
              header: renderSortHeader("anomaly_penalty", "공매도·대차 감점"),
              dataLabel: "공매도·대차 감점",
              renderCell: (row) => {
                const penalty = anomalyPenaltyByCode.get(row.code);
                if (penalty == null) {
                  return (
                    <div className="cell-stack">
                      <strong>—</strong>
                      <span className="cell-subtle">미관측</span>
                    </div>
                  );
                }
                return (
                  <div className="cell-stack">
                    <strong>{`-${formatNumber(penalty, 1)}점`}</strong>
                    <span className="cell-subtle">종합점수 반영값</span>
                  </div>
                );
              },
            },
            {
              header: renderSortHeader("quality_score", "가격·거래 안정성"),
              dataLabel: "가격·거래 안정성",
              renderCell: (row) => {
                const qualityScore = includeUserScore
                  ? computeUserQualityScore(row, activeQualityWeights, { excludeVolumeConfirmation: rsLeadLagActive })
                  : row.quality_score;
                const stabilityMetrics = formatMetricParts([
                  { label: "14일 ATR(%)", value: row.atr, digits: 2 },
                  { label: "거래량", value: row.vol_ratio, digits: 2 },
                ]);
                return (
                  <ScannerHoverHint
                    label="가격·거래 안정성 구성"
                    detail={(
                      <ScannerScoreDetail
                        title={`가격·거래 안정성 ${formatNumber(qualityScore, 1)}`}
                        rows={qualityDetailRows(row, activeQualityWeights, rsLeadLagActive)}
                        footer={`가중 합산 ${formatNumber(qualityScore, 1)}점`}
                      />
                    )}
                  >
                    <div className="cell-stack">
                      {typeof qualityScore === "number" && Number.isFinite(qualityScore) ? <strong>{formatNumber(qualityScore, 1)}</strong> : null}
                      {stabilityMetrics ? <span className="cell-subtle scanner-single-line">{stabilityMetrics}</span> : null}
                    </div>
                  </ScannerHoverHint>
                );
              },
            },
            {
              header: "다음",
              dataLabel: "다음",
              renderCell: (row) => (
                <Link className="table-action-link" to={`/stocks/${row.code}`} state={{ from: stockDetailReturnLocation }}>
                  상세
                </Link>
              ),
            },
          ]}
          emptyTitle={snapshotQuery.isLoading ? "불러오는 중" : hasDataConnectionIssue ? "연결 확인 필요" : "결과 없음"}
          emptyDescription={resolvedScannerEmptyDescription}
        />
        {totalPages > 1 ? (
          <div className="scanner-pagination" aria-label="종목검색 페이지 이동">
            <div className="scanner-page-number-group">
              <button type="button" className="scanner-page-nav" disabled={safePage <= 1} onClick={() => setCurrentPage((page) => Math.max(1, page - 1))}>
                이전
              </button>
              {pageNumbers[0] > 1 ? (
                <>
                  <button type="button" className="scanner-page-number" onClick={() => setCurrentPage(1)}>
                    1
                  </button>
                  {pageNumbers[0] > 2 ? <span className="scanner-page-gap">…</span> : null}
                </>
              ) : null}
              {pageNumbers.map((page) => (
                <button key={page} type="button" className={`scanner-page-number${page === safePage ? " active" : ""}`} onClick={() => setCurrentPage(page)}>
                  {page}
                </button>
              ))}
              {pageNumbers[pageNumbers.length - 1] < totalPages ? (
                <>
                  {pageNumbers[pageNumbers.length - 1] < totalPages - 1 ? <span className="scanner-page-gap">…</span> : null}
                  <button type="button" className="scanner-page-number" onClick={() => setCurrentPage(totalPages)}>
                    {totalPages}
                  </button>
                </>
              ) : null}
              <button
                type="button"
                className="scanner-page-nav"
                disabled={safePage >= totalPages}
                onClick={() => setCurrentPage((page) => Math.min(totalPages, page + 1))}
              >
                다음
              </button>
            </div>
          </div>
        ) : null}
      </Panel>
    </div>
  );
}
