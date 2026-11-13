import { readPeriodPattern, writePeriodPattern, matchingPeriodPattern, periodFilterLabel, periodStageLabel, PERIOD_NAMES, PERIOD_SEARCH_HELP, type PeriodPatternFilter } from "../../features/chartPatterns/timeframeSearch";
import { leadLagExplanation, qualityExplanation, penaltyExplanation, weightedScoreExplanation } from "@shared/utils/publicScoreExplanation";
import { CHART_SCORE_HELP, TOTAL_SCORE_HELP, TREND_SCORE_HELP, LEAD_LAG_SCORE_HELP, QUALITY_SCORE_HELP, SHORT_LOAN_PENALTY_HELP } from "@shared/utils/publicChartScoreHelp";
import { comparisonScoreRows, comparisonStateLabel } from "../../features/chartPatterns/comparisonScoreView";
import { CHART_FILTER_PRESETS, primaryChartState, chartConditionsForRow, recommendationNumericValue, evaluateComparisonRule, comparisonFieldValue, comparisonEventDays, formatChartSearchCondition } from "../../features/chartPatterns/recommendationDefinitions";
import { ConditionSearchDialog, type ConditionSelection } from "../../features/chartPatterns/ConditionSearchDialog";
import { combinationLabel, combinationOwnsChip, presetModified, removeCombinationCriteria } from "../../features/savedResearch/savedCombinations";
import { WatchlistButton } from "../../features/savedResearch/WatchlistButton";
import { useBrowserResearch } from "../../features/savedResearch/useBrowserResearch";
import { publicIndustryKey, publicIndustryLabel, publicIndustrySearchText } from "../../features/publicIndustry";
import { scannerIndustryLabel, scannerIndustryOptions, matchesScannerIndustries } from "../../features/publicComparisonIndustry";
import { mergeRecommendationRules, recommendationKeys, removeRuleSource, ruleSources, withSources, MANUAL_SOURCE, type ConditionSources } from "../../features/chartPatterns/recommendationSelection";
import { evaluateEventHistory, eventRuleToken, eventRuleLabel, eventCurrentLabel, eventValueLabel, parseEventRule, type SearchEventRule } from "../../features/chartPatterns/searchEvents";
import { evaluateHistory, satisfies, numericRuleToken, lineRuleToken, tokenTiming, type NumericSearchRule, type LineSearchRule } from "../../features/chartPatterns/searchRuleHistory";
import { type NumericField, type RuleOperator, type ComparisonField, type ComparisonOperator, SCORE_FIELD_OPTIONS, NUMERIC_FIELD_OPTIONS, NUMERIC_FIELD_CONFIG, COMPARISON_FIELD_LABELS, COMPARISON_OPERATOR_LABELS, COMPARISON_OPERATOR_HELP, numericFieldLabel, numericFieldShortLabel, numericResultValueLabel, numericRuleValueLabel, metricChipLabel, comparisonChipLabel } from "../../features/chartPatterns/searchConditionDefinitions";
import { useDeferredValue, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { PageMeta } from "../../app/PageMeta";
import { fetchScannerSnapshot, PUBLIC_SCAN_SNAPSHOT_QUERY_KEY } from "../../api/signalsApi";
import { loadStaticParameterDefaults } from "../../api/staticFallback";
import { DEFAULT_PATTERN_OPTIONS, PATTERN_LABELS as CLASSIC_PATTERN_LABELS, SETUP_LABELS, hasChartSelection, readPatternOptions, writePatternOptions, matchingPattern, patternStageLabel, displayPatternDate, patternChipLabel, type PatternOptions } from "../../features/chartPatterns/patternPresentation";
import { usePatternScan } from "../../features/chartPatterns/usePatternScan";
import { rememberScannerMatchContext } from "./scannerMatchContext";
import { compareScannerNumbers } from "./scannerNumericSort";
import { PatternProgress } from "../../features/chartPatterns/PatternControls";
import { ChartCharacteristics } from "../../features/chartPatterns/ChartCharacteristics";
import { DailyLeadLagDataError } from "@shared/utils/dailyLeadLagScore";
import { Panel } from "@shared/components/Panel";
import { PublicPagination, PUBLIC_LIST_PAGE_SIZE } from "@shared/components/PublicPagination";
import { PublicControlShell } from "@shared/components/PublicControlShell";
import { PublicInfoHint } from "@shared/components/PublicInfoHint";
import { ScannerPublicOverview } from "@shared/components/ScannerPublicOverview";
import { SignalSnapshotStrip } from "@shared/components/SignalSnapshotStrip";
import { StatusBadge } from "@shared/components/StatusBadge";
import type {
  PublicChartTypeScores,
  PublicQualityDetailWeights,
  PublicSignalRow,
  PublicUserScoreState,
  PublicUserScoreWeights,
} from "@shared/types/publicSignals";
import { formatInteger, formatNumber } from "@shared/utils/formatters";
import { formatPublicChartCondition, formatPublicSignalReason } from "@shared/utils/publicLabels";
import {
  DEFAULT_CHART_TYPE_SCORES,
  DEFAULT_MAIN_WEIGHTS,
  DEFAULT_QUALITY_WEIGHTS,
  createDefaultUserScoreState,
  effectiveLeadLagScore,
  normalizeChartTypeScores,
  normalizeWeightMap,
} from "@shared/utils/userScore";
import {
  anomalySettingsFromScoreParameters,
  anomalySettingsProfileFingerprint,
  type PublicAnomalySimulationSettings,
} from "@shared/utils/anomalySimulationSettings";
import {
  PUBLIC_PARAMETER_SETTINGS_EVENT,
  effectivePublicScore,
  readPublicParameterSettings,
  type PublicParameterSettings,
} from "@shared/utils/publicParameterSettings";

const SCANNER_PAGE_SIZE = PUBLIC_LIST_PAGE_SIZE;
const PRIMARY_SORT_KEYS = ["total_score", "rs_score", "chart_type_score", "trend_structure_score", "quality_score"] as const;
const DEFAULT_ANOMALY_MAX_PENALTY = 0;


type ConditionOrigin = "quick" | "metric" | "comparison" | "score";

type NumericRule = NumericSearchRule & {
  field: NumericField;
  operator: RuleOperator;
  value: number;
  origin?: ConditionOrigin;
  sourceKey?: string;
};


type ComparisonRule = LineSearchRule & {
  left: ComparisonField;
  operator: ComparisonOperator;
  right: Exclude<ComparisonField, "current_price">;
  withinDays: 3 | 5 | 10 | 20 | null;
  origin?: ConditionOrigin;
  sourceKey?: string;
};

type QuickPatternRule = {
  patternName: string;
  sourceKey: string;
};

type SortKey = NumericField | "scanned_at" | "user_score" | "anomaly_penalty" | `metric:${string}`;
type SortDirection = "asc" | "desc";
type ScannerRouteState = {
  savedCombinationId?: string;
  query: string;
  watchOnly: boolean;
  groupKeys: string[];
  patternName: string;
  classicPattern: PatternOptions;
  periodPattern: PeriodPatternFilter | null;
  quickPatternRules: QuickPatternRule[];
  selectedChartConditions: string[];
  conditionSources: ConditionSources;
  metricRules: NumericRule[];
  comparisonRules: ComparisonRule[];
  eventRules: SearchEventRule[];
  sortBy: SortKey;
  sortDirection: SortDirection;
  currentPage: number;
};

type ConditionTone = "stock" | "chart" | "quick" | "metric" | "comparison" | "score";
type ActiveFilterChip = {
  key: string;
  label: string;
  sourceLabel: string;
  tone: ConditionTone;
  clear: () => void;
};

const SORT_ACCESSORS: Record<string, (row: PublicSignalRow) => number> = {
  total_score: (row) => row.total_score ?? Number.NEGATIVE_INFINITY,
  bullish_score: (row) => row.bullish_score ?? Number.NEGATIVE_INFINITY,
  bearish_score: (row) => row.bearish_score ?? Number.NEGATIVE_INFINITY,
  breakdown_score: (row) => row.breakdown_score ?? Number.NEGATIVE_INFINITY,
  rs_score: (row) => row.rs_score ?? Number.NEGATIVE_INFINITY,
  // A stock without a computed total (e.g. no trading) has no meaningful quality reading.
  quality_score: (row) => row.total_score == null ? Number.NEGATIVE_INFINITY : row.quality_score ?? Number.NEGATIVE_INFINITY,
  chart_type_score: (row) => row.chart_type_score ?? Number.NEGATIVE_INFINITY,
  trend_structure_score: (row) => row.trend_structure_score ?? Number.NEGATIVE_INFINITY,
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
  BREAKOUT_READY: SETUP_LABELS.BREAKOUT_READY,
  EARLY_TURN: "단기 흐름 회복 후보",
  TIGHT_BASE: "눌림목 후보",
  UP_CHANNEL: "20·60거래일 종가 상승 추세",
  WEAK_MIXED: "방향성 혼조",
  EXTENDED: "현재가가 이평선보다 크게 높음",
  NONE: "차트 상태 미분류",
};

const PATTERN_HELP: Record<string, string> = {
  BREAKOUT_READY: "최근 20거래일 최고 종가보다 0~4% 낮고, 추세·20일선 거리·거래량 조건을 함께 충족한 후보입니다. 돌파 확인은 아닙니다.",
  EARLY_TURN: "이평선 혼조 상태에서 최근 20거래일 최저 종가 대비 5% 이상 반등하고 기울기·이격·ATR 조건을 충족한 후보입니다. 추세전환 확정은 아닙니다.",
  TIGHT_BASE: "20일선 대비 -2~+3%, 최근 20거래일 최고 종가 대비 3~12% 낮은 후보입니다. 기울기·ATR 조건도 적용하며 지지·반등 확정은 아닙니다.",
  UP_CHANNEL: "20·60거래일 종가의 회귀 기울기가 각각 0.03%/일·0.01%/일 초과, 현재가와 20일선 거리 -1.5~8%, 14일 ATR 3.8% 미만인 후보입니다. 매일 상승하거나 채널선이 확인됐다는 뜻은 아닙니다.",
  WEAK_MIXED: "이동평균선 배열이 섞여 방향이 뚜렷하지 않은 후보입니다. 실제 박스권 판정은 아닙니다.",
};

const CHART_CONDITION_HELP: Record<string, string> = {
  EXTENDED: "20일선보다 10% 초과 또는 60일선보다 18% 초과 높은 후보입니다. 과열 여부 확인용입니다.",
  VOLUME_EXPANSION: "최근 5일 평균 거래량이 20일 평균의 1.5배 이상인 후보입니다. 상승 방향을 뜻하지는 않습니다.",
  VOLATILITY_EXPANSION: "14일 ATR이 현재가의 3.5% 이상인 후보입니다. 가격 흔들림이 큰 종목을 따로 봅니다.",
  BOX_TOP_NEAR: "40거래일 박스 상단까지 거리 -1~3%, 또는 박스 폭 16% 이하이면서 20거래일 최고 종가 대비 조정폭 0~3%인 후보입니다. 상단 돌파 확정은 아닙니다.",
};

const CHART_TYPE_VALUES = ["BREAKOUT_READY", "EARLY_TURN", "TIGHT_BASE", "UP_CHANNEL"];

const DEFAULT_CHART_CONDITIONS = [
  "EXTENDED",
  "VOLUME_EXPANSION",
  "VOLATILITY_EXPANSION",
  "BOX_TOP_NEAR",
];




const COMPARISON_FIELDS: ComparisonField[] = ["current_price", "ma5", "ma20", "ma60", "ma120"];
const COMPARISON_RIGHT_FIELDS: Array<Exclude<ComparisonField, "current_price">> = ["ma5", "ma20", "ma60", "ma120"];
const RECENT_DAY_OPTIONS: Array<3 | 5 | 10 | 20> = [3, 5, 10, 20];

function comparisonOperatorOptions(_left: ComparisonField): ComparisonOperator[] {
  return [">", "<", "cross_up", "cross_down"];
}
function comparisonRightOptions(left: ComparisonField, _operator: ComparisonOperator) {
  return COMPARISON_RIGHT_FIELDS.filter((field) => field !== left);
}

type ChartTypeShapeSpec = {
  price: string;
  guide?: string;
  secondaryGuide?: string;
  endX: number;
  endY: number;
};

const CHART_TYPE_SHAPES: Record<string, ChartTypeShapeSpec> = {
  ALL: {
    price: "M4 25 L15 20 L25 23 L37 13 L49 18 L61 10 L79 13",
    guide: "M4 29 C28 27 54 20 80 8",
    secondaryGuide: "M4 12 C22 16 44 12 80 18",
    endX: 79,
    endY: 13,
  },
  BREAKOUT_READY: {
    price: "M4 28 L15 25 L25 26 L36 20 L47 17 L58 13 L68 11 L79 10",
    guide: "M4 7.5 H80",
    endX: 79,
    endY: 10,
  },
  EARLY_TURN: {
    price: "M4 10 C15 12 22 21 33 25 C43 28 51 23 58 18 C65 13 72 10 80 9",
    guide: "M4 19 C24 21 46 21 80 13",
    endX: 80,
    endY: 9,
  },
  TIGHT_BASE: {
    price: "M4 27 L15 19 L25 11 L35 15 L45 17 L56 14 L67 15 L79 11",
    guide: "M4 29 L80 17",
    endX: 79,
    endY: 11,
  },
  UP_CHANNEL: {
    price: "M4 25 L15 20 L25 22 L36 16 L47 18 L58 12 L69 14 L80 8",
    guide: "M4 28 C27 27 51 19 80 7",
    secondaryGuide: "M4 31 C30 30 57 25 80 17",
    endX: 80,
    endY: 8,
  },
  WEAK_MIXED: {
    price: "M4 18 L14 12 L25 22 L36 15 L47 23 L58 13 L69 20 L80 17",
    guide: "M4 14 C25 18 55 18 80 20",
    secondaryGuide: "M4 23 C29 18 54 16 80 14",
    endX: 80,
    endY: 17,
  },
};

function ScannerChartTypeShape({ type }: { type: string }) {
  const shape = CHART_TYPE_SHAPES[type] || CHART_TYPE_SHAPES.ALL;
  return (
    <svg className="scanner-chart-type-shape" viewBox="0 0 84 34" aria-hidden="true" focusable="false">
      <path className="scanner-chart-type-axis" d="M3 31.5 H81" />
      {shape.guide ? <path className="scanner-chart-type-guide" d={shape.guide} /> : null}
      {shape.secondaryGuide ? <path className="scanner-chart-type-guide is-secondary" d={shape.secondaryGuide} /> : null}
      <path className="scanner-chart-type-price" d={shape.price} />
      <circle className="scanner-chart-type-end" cx={shape.endX} cy={shape.endY} r="2.2" />
    </svg>
  );
}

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
  total_score: "사용자 점수",
  bullish_score: "상승 흐름 점수",
  bearish_score: "하락 부담 점수",
  breakdown_score: "하단 이탈 점수",
  rs_score: "선행·후행 점수",
  quality_score: "거래 품질 점수",
  chart_type_score: "차트 점수",
  trend_structure_score: "추세·가격 위치 점수",
  anomaly_penalty: "공매도·대차 감점",
  similarity: "리더 일간수익률 상관",
  gap20: NUMERIC_FIELD_CONFIG.gap20.label,
  gap60: NUMERIC_FIELD_CONFIG.gap60.label,
  ma120: "120일 평균가격",
  atr: NUMERIC_FIELD_CONFIG.atr.label,
  vol_ratio: NUMERIC_FIELD_CONFIG.vol_ratio.label,
  pullback20: NUMERIC_FIELD_CONFIG.pullback20.label,
  rebound20: NUMERIC_FIELD_CONFIG.rebound20.label,
};


const RULE_OPERATORS = new Set<RuleOperator>([">=", ">", "<=", "<", "between"]);
const CONDITION_ORIGINS = new Set<ConditionOrigin>(["quick", "metric", "comparison", "score"]);
const ROUTE_SORT_KEYS = new Set<SortKey>([
  "chart_type_score",
  "trend_structure_score",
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

function parseRouteRule(value: string, draft = false): NumericRule | null {
  const [fieldValue, operatorValue, numericValue, originValue, sourceKeyValue] = value.split(":");
  const field = fieldValue as NumericField;
  const operator = operatorValue as RuleOperator;
  const numeric = Number(numericValue);
  if (!NUMERIC_FIELD_OPTIONS.some((option) => option.value === field)) return null;
  if (!RULE_OPERATORS.has(operator) || !Number.isFinite(numeric)) return null;
  const fallbackOrigin: ConditionOrigin = SCORE_FIELD_OPTIONS.some((option) => option.value === field) ? "score" : "metric";
  const origin = CONDITION_ORIGINS.has(originValue as ConditionOrigin) ? originValue as ConditionOrigin : fallbackOrigin;
  if (!draft && operator === "between" && (!Number.isFinite(tokenTiming(value.split(":"), true).upper) || numeric > tokenTiming(value.split(":"), true).upper!)) return null;
  // RSI has always lived in the dated history, including older short links.
  return { ...tokenTiming(value.split(":"), true), ...(["rsi14", "macd", "macd_histogram", "bbw20"].includes(field) ? { version: 2 as const } : {}), ...(fallbackOrigin === "score" ? { recentDays: undefined, requireCurrent: false } : {}), field, operator, value: numeric, origin, sourceKey: origin === "quick" && sourceKeyValue ? sourceKeyValue : undefined };
}

const metricSortKey = (rule: NumericRule): SortKey => `metric:${numericRuleToken(rule)}`;
const isScoreRule = (rule: NumericRule) => SCORE_FIELD_OPTIONS.some((option) => option.value === rule.field);
const metricColumnLabel = (rule: NumericRule) => `${numericFieldShortLabel(rule.field)}${["macd", "macd_histogram", "bbw20"].includes(rule.field) ? ` (${NUMERIC_FIELD_CONFIG[rule.field].unit})` : ""}${rule.recentDays ? ` · 최근 ${rule.recentDays}일` : ""}`;

function parseComparisonRule(value: string): ComparisonRule | null {
  const [leftValue, operatorValue, rightValue, withinDaysValue, originValue, sourceKeyValue] = value.split(":");
  const left = leftValue as ComparisonField;
  const operator = operatorValue as ComparisonOperator;
  const right = rightValue as Exclude<ComparisonField, "current_price">;
  const withinDaysNumber = Number(withinDaysValue);
  const withinDays = RECENT_DAY_OPTIONS.includes(withinDaysNumber as 3 | 5 | 10 | 20)
    ? withinDaysNumber as 3 | 5 | 10 | 20
    : null;
  if (!COMPARISON_FIELDS.includes(left)) return null;
  if (!Object.prototype.hasOwnProperty.call(COMPARISON_OPERATOR_LABELS, operator)) return null;
  if (!COMPARISON_RIGHT_FIELDS.includes(right) || left === right) return null;
  const origin = CONDITION_ORIGINS.has(originValue as ConditionOrigin) ? originValue as ConditionOrigin : "comparison";
  return {
    ...tokenTiming(value.split(":"), false),
    left,
    operator,
    right,
    withinDays: operator.startsWith("cross_") ? withinDays : null,
    origin,
    sourceKey: origin === "quick" && sourceKeyValue ? sourceKeyValue : undefined,
  };
}

function parseQuickPatternRule(value: string): QuickPatternRule | null {
  const [sourceKey, patternName] = value.split(":");
  if (!sourceKey || !CHART_FILTER_PRESETS.some((preset) => preset.key === sourceKey && preset.patternName === patternName)) return null;
  if (!CHART_TYPE_VALUES.includes(patternName)) return null;
  return { sourceKey, patternName };
}

function readScannerRouteState(searchParams: URLSearchParams): ScannerRouteState {
  const normalizeSources = <T extends NumericRule | ComparisonRule>(rule: T): T => withSources(rule, ruleSources(rule).map(owner => CHART_FILTER_PRESETS.some(preset => preset.key === owner) ? owner : MANUAL_SOURCE));
  const routeSort = searchParams.get("sort") as SortKey | null;
  const routePage = Number(searchParams.get("page"));
  const routePattern = searchParams.get("pattern") || "";
  const parsedQuickPatternRules = searchParams.getAll("quick_pattern").map(parseQuickPatternRule).filter((rule): rule is QuickPatternRule => Boolean(rule));
  const parsedChartConditions = uniqueValues(searchParams.getAll("condition"));
  const parsedMetricRules = searchParams.getAll("rule").map((value) => parseRouteRule(value)).filter((rule): rule is NumericRule => Boolean(rule));
  const parsedComparisonRules = searchParams.getAll("compare").map(parseComparisonRule).filter((rule): rule is ComparisonRule => Boolean(rule));
  const conditionSources: ConditionSources = {};
  for (const token of searchParams.getAll("condition_source")) {
    const [key, owners = ""] = token.split(":");
    if (parsedChartConditions.includes(key)) conditionSources[key] = uniqueValues(owners.split(",").filter(owner => owner === MANUAL_SOURCE || CHART_FILTER_PRESETS.some(preset => preset.key === owner)));
  }
  // Older links carried complete preset rules but no chart-condition provenance.
  for (const key of parsedChartConditions) if (!conditionSources[key]?.length) {
    const owners = CHART_FILTER_PRESETS.filter(preset => preset.chartConditions?.includes(key)
      && parsedQuickPatternRules.some(rule => rule.sourceKey === preset.key)).map(preset => preset.key);
    conditionSources[key] = owners.length ? owners : [MANUAL_SOURCE];
  }
  return {
    savedCombinationId: searchParams.get("combination") || undefined,
    query: searchParams.get("q") || "",
    watchOnly: searchParams.get("watch") === "1",
    groupKeys: uniqueValues(searchParams.getAll("industry").filter(Boolean)),
    patternName: CHART_TYPE_VALUES.includes(routePattern) ? routePattern : "",
    classicPattern: readPatternOptions(searchParams),
    periodPattern: readPeriodPattern(searchParams),
    quickPatternRules: [...new Map(parsedQuickPatternRules.map(rule => [`${rule.sourceKey}:${rule.patternName}`, rule])).values()],
    selectedChartConditions: parsedChartConditions,
    conditionSources,
    metricRules: mergeRecommendationRules(parsedMetricRules.map(normalizeSources)),
    comparisonRules: mergeRecommendationRules(parsedComparisonRules.map(normalizeSources)),
    eventRules: searchParams.getAll("event").map((raw) => parseEventRule(raw)).filter((rule): rule is SearchEventRule => Boolean(rule)),
    sortBy: routeSort && (ROUTE_SORT_KEYS.has(routeSort) || parsedMetricRules.map(normalizeSources).some(rule => !isScoreRule(rule) && metricSortKey(rule) === routeSort)) ? routeSort : "total_score",
    sortDirection: searchParams.get("order") === "asc" ? "asc" : "desc",
    currentPage: Number.isInteger(routePage) && routePage > 0 ? routePage : 1,
  };
}

function writeScannerRouteState(state: ScannerRouteState) {
  const nextParams = new URLSearchParams();
  if (state.savedCombinationId) nextParams.set("combination", state.savedCombinationId);
  const query = state.query.trim();
  if (query) nextParams.set("q", query);
  if (state.watchOnly) nextParams.set("watch", "1");
  state.groupKeys.forEach(key => nextParams.append("industry", key));
  if (state.patternName) nextParams.set("pattern", state.patternName);
  state.quickPatternRules.forEach((rule) => nextParams.append("quick_pattern", `${rule.sourceKey}:${rule.patternName}`));
  state.selectedChartConditions.forEach((condition) => nextParams.append("condition", condition));
  state.selectedChartConditions.forEach(condition => {
    const owners = state.conditionSources[condition];
    if (owners?.length) nextParams.append("condition_source", `${condition}:${owners.join(",")}`);
  });
  state.metricRules.forEach((rule) => nextParams.append("rule", numericRuleToken(rule)));
  state.comparisonRules.forEach((rule) => nextParams.append("compare", lineRuleToken(rule)));
  state.eventRules.forEach((rule) => nextParams.append("event", eventRuleToken(rule)));
  if (state.sortBy !== "total_score") nextParams.set("sort", state.sortBy);
  if (state.sortDirection === "asc") nextParams.set("order", "asc");
  if (state.currentPage > 1) nextParams.set("page", String(state.currentPage));
  writePatternOptions(nextParams, state.classicPattern);
  writePeriodPattern(nextParams, state.periodPattern);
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
  if (label === "20거래일 최고 종가 근처") return "20일 최고 종가 근처";
  if (label === "단기 흐름 회복 후보") return "흐름 회복 후보";
  if (label === "20·60거래일 종가 상승 추세") return "20·60일 종가 상승";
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

function formatCategoryLabel(value: string | null | undefined) {
  return scannerIndustryLabel(value || "");
}

function formatRowCategoryLabel(row: PublicSignalRow) {
  const key = publicIndustryKey(row);
  return key.startsWith("industry:") ? publicIndustryLabel(key) : PUBLIC_INDUSTRY_OVERRIDES_BY_CODE[row.code] || publicIndustryLabel(key);
}

function formatSortLabel(value: string, fallback?: string | null) {
  return SORT_LABELS[value] || fallback || value;
}


function defaultNumericRule(field: NumericField): NumericRule {
  const config = NUMERIC_FIELD_CONFIG[field];
  return { field, operator: config.defaultOperator, value: config.defaultValue, version: 2 };
}


type DisplayScoreContext = {
  rsScoreByCode?: Map<string, number>;
  chartTypeScoreByCode?: Map<string, number | null>;
  trendScoreByCode?: Map<string, number | null>;
  totalScoreByCode?: Map<string, number | null>;
  qualityScoreByCode?: Map<string, number>;
};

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
    const value = displayScores?.rsScoreByCode?.get(row.code) ?? row.rs_score;
    return typeof value === "number" && Number.isFinite(value) ? value : null;
  }
  if (field === "chart_type_score") {
    const value = displayScores?.chartTypeScoreByCode ? displayScores.chartTypeScoreByCode.get(row.code) : row.chart_type_score;
    return typeof value === "number" && Number.isFinite(value) ? value : null;
  }
  if (field === "total_score") {
    const value = displayScores?.totalScoreByCode ? displayScores.totalScoreByCode.get(row.code) : row.total_score;
    return typeof value === "number" && Number.isFinite(value) ? value : null;
  }
  if (field === "quality_score") {
    const value = row.total_score == null ? null : displayScores?.qualityScoreByCode?.get(row.code) ?? row.quality_score;
    return typeof value === "number" && Number.isFinite(value) ? value : null;
  }
  if (field === "trend_structure_score" && displayScores?.trendScoreByCode) return displayScores.trendScoreByCode.get(row.code) ?? null;
  return recommendationNumericValue(row, field);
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

function ScannerScoreDetail({ title, rows, footer }: { title?: string; rows: ScannerScoreDetailRow[]; footer?: string }) {
  return (
    <div className="scanner-score-detail">
      {title && <strong className="scanner-score-detail-title">{title}</strong>}
      <dl>
        {rows.map((row) => (
          <div key={`${row.label}-${String(row.value)}`}>
            <dt>{row.label}</dt>
            <dd style={{ whiteSpace: "pre-line" }}>{row.value}</dd>
          </div>
        ))}
      </dl>
      {footer ? <strong className="scanner-score-detail-footer">{footer}</strong> : null}
    </div>
  );
}

const qualityDetailRows = qualityExplanation;
const weightedScoreDetail = weightedScoreExplanation;

function finalScoreDetail(base: number, deduction: number, final: number | null | undefined) {
  if (final == null) return "미산출";
  const displayed = Number(base.toFixed(1)) - Number(deduction.toFixed(1));
  const relation = displayed.toFixed(1) === final.toFixed(1) ? "=" : "≈";
  return `감점 전 ${formatNumber(base, 1)} - 감점 ${formatNumber(deduction, 1)} ${relation} 최종 ${formatNumber(final, 1)}`;
}

function ScannerHoverHint({ label, detail, children }: { label: string; detail: ReactNode; children: ReactNode }) {
  return <PublicInfoHint label={label} detail={detail}>{children}</PublicInfoHint>;
}

function evaluateNumericRule(row: PublicSignalRow, rule: NumericRule | null, displayScores?: DisplayScoreContext) {
  if (!rule) return true;
  const left = numericValue(row, rule.field, displayScores);
  return satisfies(left, rule);
}


function rowStructureSummary(row: PublicSignalRow) {
  const parts: string[] = [];
  if (typeof row.gap20 === "number") parts.push(`20일선 ${row.gap20 >= 0 ? "+" : ""}${formatNumber(row.gap20, 1)}%`);
  if (typeof row.ma20 === "number" && typeof row.ma60 === "number") parts.push(row.ma20 > row.ma60 ? "20일선 > 60일선" : "20일선 < 60일선");
  if (typeof row.days_since_price_cross_above_ma20 === "number" && row.days_since_price_cross_above_ma20 <= 10) {
    parts.push(`20일선 상향 돌파 ${row.days_since_price_cross_above_ma20}일`);
  }
  return parts.slice(0, 3).join(" · ");
}

function formatSimilarityPercent(value: number) {
  return `${formatNumber(value * 100, 0)}%`;
}

function buildRowSearchText(row: PublicSignalRow) {
  return [
    row.code,
    row.name,
    publicIndustrySearchText(row),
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
  const rawGroup = normalizeSearchToken(publicIndustryKey(row));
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
    ...createDefaultUserScoreState(
      settings.mainWeights,
      settings.qualityWeights,
      settings.chartTypeScores,
    ),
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
  const [watchOnly, setWatchOnly] = useState(initialRouteState.watchOnly);
  const { watchlist, searches } = useBrowserResearch();
  const [savedCombinationId, setSavedCombinationId] = useState(initialRouteState.savedCombinationId);
  const watchedCodes = useMemo(() => new Set(watchlist), [watchlist]);
  const [groupKeys, setGroupKeys] = useState(initialRouteState.groupKeys);
  const [patternName, setPatternName] = useState(initialRouteState.patternName);
  const [classicPattern, setClassicPattern] = useState(initialRouteState.classicPattern);
  const [periodPattern, setPeriodPattern] = useState(initialRouteState.periodPattern);
  const chartSelectionActive = hasChartSelection(classicPattern) || Boolean(periodPattern?.kind);
  const [quickPatternRules, setQuickPatternRules] = useState<QuickPatternRule[]>(initialRouteState.quickPatternRules);
  const [selectedChartConditions, setSelectedChartConditions] = useState<string[]>(initialRouteState.selectedChartConditions);
  const [conditionSources, setConditionSources] = useState<ConditionSources>(initialRouteState.conditionSources);
  const [sortBy, setSortBy] = useState<SortKey>(initialRouteState.sortBy);
  const [sortDirection, setSortDirection] = useState<SortDirection>(initialRouteState.sortDirection);
  // Disclosure state is independent of the filter URL: restoring a selection
  // must not reopen long option lists and push the results below the fold.
  const [conditionDialogOpen, setConditionDialogOpen] = useState(false);
  const conditionTriggerRef = useRef<HTMLButtonElement>(null);
  // Shift+F opens the existing condition editor, as in common screeners; ignored while typing.
  useEffect(() => {
    const openOnShortcut = (event: KeyboardEvent) => {
      if (!event.shiftKey || event.ctrlKey || event.metaKey || event.altKey || event.repeat || event.key.toLowerCase() !== "f") return;
      const target = event.target as HTMLElement | null;
      if (target?.closest("input, textarea, select, [contenteditable=''], [contenteditable='true'], dialog[open]")) return;
      event.preventDefault();
      setConditionDialogOpen(true);
    };
    window.addEventListener("keydown", openOnShortcut);
    return () => window.removeEventListener("keydown", openOnShortcut);
  }, []);
  const [currentPage, setCurrentPage] = useState(initialRouteState.currentPage);
  const [metricRules, setMetricRules] = useState<NumericRule[]>(initialRouteState.metricRules);
  const [comparisonRules, setComparisonRules] = useState<ComparisonRule[]>(initialRouteState.comparisonRules);
  const [eventRules, setEventRules] = useState<SearchEventRule[]>(initialRouteState.eventRules);
  const historySearchActive = eventRules.length > 0 || metricRules.some((r) => r.recentDays || r.version === 2 && !SCORE_FIELD_OPTIONS.some((f) => f.value === r.field)) || comparisonRules.some((r) => r.version === 2 || r.recentDays);
  const initialParameterSettingsRef = useRef(readPublicParameterSettings());
  const [userScore, setUserScore] = useState<PublicUserScoreState>(
    () => userScoreStateFromPublicSettings(initialParameterSettingsRef.current),
  );
  const [anomalySettings, setAnomalySettings] = useState<PublicAnomalySimulationSettings>(
    () => initialParameterSettingsRef.current.anomaly,
  );
  const deferredQuery = useDeferredValue(query.trim().toLowerCase());
  const compactQuery = useMemo(() => normalizeSearchToken(deferredQuery), [deferredQuery]);
  const queryVariants = useMemo(() => buildSearchQueries(deferredQuery), [deferredQuery]);

  const snapshotQuery = useQuery({
    queryKey: PUBLIC_SCAN_SNAPSHOT_QUERY_KEY,
    queryFn: fetchScannerSnapshot,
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
  const hasDataConnectionIssue = snapshotQuery.isError && rows.length === 0;
  const hasModelDataIssue = hasDataConnectionIssue && snapshotQuery.error instanceof DailyLeadLagDataError;
  const baselineWeights = useMemo<PublicUserScoreWeights>(
    () => ({
      lead_lag: parameterDefaults?.shortterm.score.outer.lead_lag ?? snapshotMeta?.weights?.lead_lag ?? DEFAULT_MAIN_WEIGHTS.lead_lag,
      chart_type: parameterDefaults?.shortterm.score.outer.chart_type ?? snapshotMeta?.weights?.chart_type ?? DEFAULT_MAIN_WEIGHTS.chart_type,
      trend_structure: parameterDefaults?.shortterm.score.outer.trend_structure ?? snapshotMeta?.weights?.trend_structure ?? DEFAULT_MAIN_WEIGHTS.trend_structure,
      quality: parameterDefaults?.shortterm.score.outer.quality ?? snapshotMeta?.weights?.quality ?? DEFAULT_MAIN_WEIGHTS.quality,
    }),
    [
      parameterDefaults?.shortterm.score.outer.chart_type,
      parameterDefaults?.shortterm.score.outer.lead_lag,
      parameterDefaults?.shortterm.score.outer.quality,
      parameterDefaults?.shortterm.score.outer.trend_structure,
      snapshotMeta?.weights?.chart_type,
      snapshotMeta?.weights?.lead_lag,
      snapshotMeta?.weights?.quality,
      snapshotMeta?.weights?.trend_structure,
    ],
  );
  const baselineChartTypeScores = useMemo<PublicChartTypeScores>(
    () => normalizeChartTypeScores(
      parameterDefaults?.shortterm.score.chart_type?.type_scores as Partial<PublicChartTypeScores> | undefined,
      DEFAULT_CHART_TYPE_SCORES,
    ),
    [parameterDefaults?.shortterm.score.chart_type?.type_scores],
  );
  const baselineQualityWeights = useMemo<PublicQualityDetailWeights>(
    () => ({
      atr: parameterDefaults?.shortterm.score.quality.component_weights.atr ?? DEFAULT_QUALITY_WEIGHTS.atr,
      vol_ratio: parameterDefaults?.shortterm.score.quality.component_weights.volume ?? DEFAULT_QUALITY_WEIGHTS.vol_ratio,
    }),
    [
      parameterDefaults?.shortterm.score.quality.component_weights.atr,
      parameterDefaults?.shortterm.score.quality.component_weights.volume,
    ],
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
    mainWeights: baselineWeights,
    qualityWeights: baselineQualityWeights,
    chartTypeScores: baselineChartTypeScores,
    anomaly: baselineAnomalySettings,
    customActive: { score: false, anomaly: false },
  }), [baselineAnomalySettings, baselineChartTypeScores, baselineQualityWeights, baselineWeights]);

  const [scoreBasis, setScoreBasis] = useState(() => readPublicParameterSettings().scoreBasis);
  useEffect(() => {
    const syncSharedParameterSettings = () => {
      const sharedSettings = readPublicParameterSettings(
        deployedParameterSettings,
        anomalyProfileFingerprint,
      );
      setUserScore((previous) => userScoreStateFromPublicSettings(sharedSettings, previous));
      setAnomalySettings(sharedSettings.anomaly);
      setScoreBasis(sharedSettings.scoreBasis);
    };
    syncSharedParameterSettings();
    window.addEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSharedParameterSettings);
    window.addEventListener("storage", syncSharedParameterSettings);
    return () => {
      window.removeEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSharedParameterSettings);
      window.removeEventListener("storage", syncSharedParameterSettings);
    };
  }, [anomalyProfileFingerprint, deployedParameterSettings]);

  const rsDisplayScoreByCode = useMemo(
    () => new Map(rows.map((row) => [row.code, effectiveLeadLagScore(row)])),
    [rows],
  );
  const patternScan = usePatternScan(rows, classicPattern, snapshotMeta?.scanned_at || "", () => { void snapshotQuery.refetch(); }, scoreBasis === "comparison");
  const searchRows = useMemo(() => patternScan.ready && patternScan.searchAsOf ? rows.filter(row => patternScan.searchCodes.has(row.code)) : rows, [rows, patternScan.ready, patternScan.searchAsOf, patternScan.searchCodes]);
  const effectiveScores = useMemo(() => new Map(rows.map((row) => [row.code,
    effectivePublicScore(row, {
      scoreBasis,
      mainWeights: userScore.customActive ? userScore.mainWeights : baselineWeights,
      qualityWeights: userScore.customActive ? userScore.qualityWeights : baselineQualityWeights,
      chartTypeScores: userScore.customActive ? userScore.chartTypeScores : baselineChartTypeScores,
      anomaly: anomalySettings,
      customActive: { score: userScore.customActive, anomaly: false },
    }, patternScan.publishedRows.get(row.code)?.comparison),
  ])), [scoreBasis, patternScan.publishedRows, anomalySettings, baselineChartTypeScores, baselineQualityWeights, baselineWeights, rows, userScore]);
  const anomalyPenaltyByCode = useMemo(
    () => new Map([...effectiveScores].map(([code, score]) => [code, score.anomalyPenalty])), [effectiveScores]);
  const displayTotalScoreByCode = useMemo(
    () => new Map([...effectiveScores].map(([code, score]) => [code, score.totalScore])), [effectiveScores]);
  const qualityScoreByCode = useMemo(
    () => new Map(rows.flatMap((row) => {
      const score = effectiveScores.get(row.code);
      return score && row.total_score != null ? [[row.code, score.qualityScore] as [string, number]] : [];
    })), [effectiveScores, rows]);
  const chartTypeScoreByCode = useMemo(
    () => new Map([...effectiveScores].map(([code, score]) => [code, score.chartTypeScore])), [effectiveScores]);
  const trendScoreByCode = useMemo(() => new Map([...effectiveScores].map(([code, score]) => [code, score.trendStructureScore])), [effectiveScores]);
  const derivedScoreByCode = displayTotalScoreByCode;
  const currentPrimaryScoreLabel = "사용자 점수";
  const activeMainWeights = userScore.customActive ? userScore.mainWeights : baselineWeights;
  const activeQualityWeights = userScore.customActive ? userScore.qualityWeights : baselineQualityWeights;
  const includeUserScore = userScore.customActive;
  const resultMetricRules = useMemo(() => metricRules.filter((rule, index) => !isScoreRule(rule)
    // Latest price bounds read the same close; keep the rules but show it once.
    && !(rule.field === "current_price" && !rule.recentDays && metricRules.slice(0, index)
      .some(previous => previous.field === rule.field && !previous.recentDays))), [metricRules]);
  const resultMetricLabel = (rule: NumericRule) => resultMetricRules.filter(other => other.field === rule.field).length > 1
    ? metricChipLabel(rule).replace(/^기존 조건 · /, "").replace(/ · 최신 (일봉|자료) 기준$/, "") : metricColumnLabel(rule);
  const activeResultMetric = resultMetricRules.find(rule => metricSortKey(rule) === sortBy);
  const metricHelp = (rule: NumericRule) => {
    const meaning = ({
      macd: "12일 EMA에서 26일 EMA를 뺀 가격 차이(원)입니다. 0보다 크면 단기 평균이 위에 있습니다. 수익률은 아닙니다.",
      macd_histogram: "MACD에서 9일 신호선을 뺀 값(원)입니다. 양수이면 MACD가 신호선 위에 있습니다. 검색은 12·26·9 기준입니다.",
      rsi14: "14일간 상승·하락 폭으로 계산한 0~100 값입니다. 30·70은 참고 구간이며 매수·매도 신호는 아닙니다.",
      bbw20: "20일·2배 볼린저 밴드의 폭을 중심선으로 나눈 비율(%)입니다. 작을수록 폭이 좁으며 상승 방향을 뜻하지는 않습니다.",
    } as Partial<Record<NumericField, string>>)[rule.field] ?? NUMERIC_FIELD_CONFIG[rule.field].detail;
    return <><p>{meaning}</p><p>{rule.recentDays ? "충족일의 값이며 현재와 다를 수 있습니다." : "최신 일봉 기준입니다."}</p><small>표시만 반올림하며 검색·정렬은 원래 값으로 계산합니다.</small></>;
  };
  const metricReadingsByCode = useMemo(() => {
    const scoreContext = { rsScoreByCode: rsDisplayScoreByCode, chartTypeScoreByCode, trendScoreByCode, totalScoreByCode: displayTotalScoreByCode, qualityScoreByCode };
    return new Map(rows.map(row => [row.code, new Map(metricRules.map(rule => {
      const dated = (rule.version === 2 || rule.recentDays) && !isScoreRule(rule);
      const match = dated ? evaluateHistory(patternScan.publishedRows.get(row.code)?.search_history, rule).matches[0] : undefined;
      return [numericRuleToken(rule), {
        value: dated ? match?.value ?? null : numericValue(row, rule.field, scoreContext),
        date: match?.date ?? (dated || isScoreRule(rule) ? undefined : row.scanned_at?.slice(0, 10).replace(/-/g, "")),
      }];
    }))]));
  }, [rows, metricRules, patternScan.publishedRows, rsDisplayScoreByCode, chartTypeScoreByCode, trendScoreByCode, displayTotalScoreByCode, qualityScoreByCode]);
  const latestMetricDate = useMemo(() => [...patternScan.publishedRows.values()].reduce((latest, row) => {
    const day = row.search_history?.dates.slice(-1)[0] ?? "";
    return day > latest ? day : latest;
  }, ""), [patternScan.publishedRows]);
  const sortKeyOptions = useMemo(() => [...PRIMARY_SORT_KEYS, ...(includeUserScore ? ["user_score"] : []), "anomaly_penalty", ...resultMetricRules.map(metricSortKey)] as SortKey[], [includeUserScore, resultMetricRules]);

  useEffect(() => {
    // Keep the default scanner order aligned with the active score basis.
    if (userScore.customActive && sortBy === "total_score") {
      setSortBy("user_score");
      setSortDirection("desc");
      return;
    }
    if (!userScore.customActive && sortBy === "user_score") {
      setSortBy("total_score");
      setSortDirection("desc");
    }
  }, [sortBy, userScore.customActive]);

  useEffect(() => {
    const currentSearch = searchParams.toString();
    if (currentSearch === lastSyncedSearchRef.current) return;

    applyingRouteStateRef.current = true;
    lastSyncedSearchRef.current = currentSearch;
    const routeState = readScannerRouteState(searchParams);
    setSavedCombinationId(routeState.savedCombinationId);
    setQuery(routeState.query);
    setWatchOnly(routeState.watchOnly);
    setGroupKeys(routeState.groupKeys);
    setPatternName(routeState.patternName);
    setClassicPattern(routeState.classicPattern); setPeriodPattern(routeState.periodPattern);
    setQuickPatternRules(routeState.quickPatternRules);
    setSelectedChartConditions(routeState.selectedChartConditions); setConditionSources(routeState.conditionSources);
    setMetricRules(routeState.metricRules);
    setComparisonRules(routeState.comparisonRules);
    setEventRules(routeState.eventRules);
    setSortBy(routeState.sortBy);
    setSortDirection(routeState.sortDirection);
    setCurrentPage(routeState.currentPage);
  }, [searchParams]);

  useEffect(() => {
    if (applyingRouteStateRef.current) {
      applyingRouteStateRef.current = false;
      return;
    }

    const nextParams = writeScannerRouteState({
      savedCombinationId,
      query,
      watchOnly,
      groupKeys,
      patternName,
      classicPattern, periodPattern,
      quickPatternRules,
      selectedChartConditions, conditionSources,
      metricRules,
      comparisonRules,
      eventRules,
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
    savedCombinationId,
    currentPage,
    watchOnly,
    classicPattern, periodPattern,
    comparisonRules,
    eventRules,
    groupKeys,
    metricRules,
    patternName,
    query,
    quickPatternRules,
    searchParams,
    selectedChartConditions, conditionSources,
    setSearchParams,
    sortBy,
    sortDirection,
  ]);

  useEffect(() => {
    if (!sortKeyOptions.includes(sortBy)) {
      setSortBy("total_score");
    }
  }, [sortBy, sortKeyOptions]);

  const eventEvaluations = useMemo(() => new Map(rows.map((row) => [row.code,
    eventRules.map((rule) => evaluateEventHistory(patternScan.publishedRows.get(row.code)?.search_history, rule)),
  ])), [rows, eventRules, patternScan.publishedRows]);
  const missingHistoryCount = useMemo(() => !historySearchActive || !patternScan.ready ? 0 : rows.filter((row) => {
    const history = patternScan.publishedRows.get(row.code)?.search_history;
    return metricRules.some((rule) => (rule.recentDays || rule.version === 2 && !SCORE_FIELD_OPTIONS.some((f) => f.value === rule.field)) && evaluateHistory(history, rule).insufficient)
      || comparisonRules.some((rule) => (rule.version === 2 || rule.recentDays) && evaluateHistory(history, rule).insufficient)
      || eventEvaluations.get(row.code)?.some((result) => result.insufficient);
  }).length, [historySearchActive, patternScan.ready, patternScan.publishedRows, rows, metricRules, comparisonRules, eventEvaluations]);
  const baseFilteredRows = useMemo(() => {
    return [...searchRows]
      .filter((row) => {
        if (watchOnly && !watchedCodes.has(row.code)) return false;
        if (!matchesScannerIndustries(row, groupKeys)) return false;
        if (patternName && primaryChartState(row) !== patternName) return false;
        if (!quickPatternRules.every((rule) => primaryChartState(row) === rule.patternName)) return false;
        if (selectedChartConditions.length) {
          const rowConditions = chartConditionsForRow(row);
          if (!selectedChartConditions.every((condition) => rowConditions.includes(condition))) return false;
        }
        if (!rowMatchesSearch(row, deferredQuery, compactQuery, queryVariants)) return false;
        if (!metricRules.every((rule) => rule.version === 2 && !SCORE_FIELD_OPTIONS.some((f) => f.value === rule.field) || rule.recentDays
          ? evaluateHistory(patternScan.publishedRows.get(row.code)?.search_history, rule).included
          : evaluateNumericRule(row, rule, {
          rsScoreByCode: rsDisplayScoreByCode,
          chartTypeScoreByCode, trendScoreByCode,
          totalScoreByCode: displayTotalScoreByCode,
          qualityScoreByCode,
        }))) return false;
        if (!comparisonRules.every((rule) => rule.version === 2 || rule.recentDays ? evaluateHistory(patternScan.publishedRows.get(row.code)?.search_history, rule).included : evaluateComparisonRule(row, rule))) return false;
        if (!eventRules.every((_, index) => eventEvaluations.get(row.code)?.[index].included)) return false;
        return true;
      })
      .sort((left, right) => {
        const tieBreak = () => (deferredQuery ? rankSearchMatch(left, deferredQuery, compactQuery, queryVariants)
          - rankSearchMatch(right, deferredQuery, compactQuery, queryVariants) : 0) || left.code.localeCompare(right.code);
        if (sortBy.startsWith("metric:")) {
          const token = sortBy.slice("metric:".length);
          const l = metricReadingsByCode.get(left.code)?.get(token)?.value;
          const r = metricReadingsByCode.get(right.code)?.get(token)?.value;
          return compareScannerNumbers(l, r, sortDirection) || tieBreak();
        }
        if (["user_score", "total_score", "chart_type_score", "trend_structure_score"].includes(sortBy)) {
          const map = sortBy === "chart_type_score" ? chartTypeScoreByCode : sortBy === "trend_structure_score" ? trendScoreByCode : displayTotalScoreByCode;
          const l = map.get(left.code), r = map.get(right.code);
          return compareScannerNumbers(l, r, sortDirection) || tieBreak();
        }
        if (sortBy === "anomaly_penalty") {
          const leftPenalty = anomalyPenaltyByCode.get(left.code);
          const rightPenalty = anomalyPenaltyByCode.get(right.code);
          return compareScannerNumbers(leftPenalty, rightPenalty, sortDirection) || tieBreak();
        }
        const rightValue =
          sortBy === "rs_score"
            ? rsDisplayScoreByCode.get(right.code) ?? SORT_ACCESSORS.rs_score(right)

              : sortBy === "quality_score" ? qualityScoreByCode.get(right.code) ?? SORT_ACCESSORS.quality_score(right)
              : (SORT_ACCESSORS[sortBy] ?? SORT_ACCESSORS.total_score)(right);
        const leftValue =
          sortBy === "rs_score"
            ? rsDisplayScoreByCode.get(left.code) ?? SORT_ACCESSORS.rs_score(left)

              : sortBy === "quality_score" ? qualityScoreByCode.get(left.code) ?? SORT_ACCESSORS.quality_score(left)
              : (SORT_ACCESSORS[sortBy] ?? SORT_ACCESSORS.total_score)(left);
        return compareScannerNumbers(leftValue, rightValue, sortDirection) || tieBreak();
      });
  }, [watchOnly, watchedCodes, metricReadingsByCode, patternScan.publishedRows, trendScoreByCode, anomalyPenaltyByCode, chartTypeScoreByCode, compactQuery, comparisonRules, eventRules, eventEvaluations, deferredQuery, derivedScoreByCode, displayTotalScoreByCode, groupKeys, metricRules, patternName, qualityScoreByCode, queryVariants, quickPatternRules, searchRows, rsDisplayScoreByCode, selectedChartConditions, sortBy, sortDirection]);

  const periodUnavailable = periodPattern?.kind && patternScan.ready ? rows.filter(row => {
    const saved = patternScan.publishedRows.get(row.code)?.period_patterns?.[periodPattern.interval];
    return !saved || saved.status !== "ok";
  }).length : 0;
  const filteredRows = useMemo(() => chartSelectionActive
    ? baseFilteredRows.filter((row) => patternScan.matches(row.code) && (!periodPattern?.kind || Boolean(matchingPeriodPattern(patternScan.publishedRows.get(row.code)?.period_patterns, periodPattern))))
    : baseFilteredRows, [baseFilteredRows, classicPattern, periodPattern, chartSelectionActive, patternScan.publishedRows]);

  const paginationResetKey = useMemo(
    () =>
      JSON.stringify({
        scoreBasis,
        deferredQuery,
        groupKeys,
        patternName,
        classicPattern, periodPattern,
        quickPatternRules,
        selectedChartConditions, conditionSources,
        metricRules,
        comparisonRules,
        eventRules,
        sortBy,
        sortDirection,
        userScore: userScore.customActive
          ? {
              preset: userScore.preset,
              mainWeights: userScore.mainWeights,
              qualityWeights: userScore.qualityWeights,
            }
          : "default",
      }),
    [scoreBasis, classicPattern, periodPattern, comparisonRules, eventRules, deferredQuery, groupKeys, metricRules, patternName, quickPatternRules, selectedChartConditions, conditionSources, sortBy, sortDirection, userScore.customActive, userScore.mainWeights, userScore.preset, userScore.qualityWeights],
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

  const groupCounts = useMemo(() => scannerIndustryOptions(searchRows), [searchRows]);
  const populatedGroups = groupCounts.map((group) => group.value);
  const industryOptions = populatedGroups;
  const selectedTheme = TOPIC_QUICK_SEARCHES.find((topic) => normalizeSearchToken(query) === normalizeSearchToken(topic.query));
  const matchedIndustry = deferredQuery
    ? industryOptions.find((industry) => normalizeSearchToken(industry) === compactQuery || normalizeSearchToken(industry).includes(compactQuery))
    : null;
  const matchedIndustryLabel = matchedIndustry ? formatCategoryLabel(matchedIndustry) : null;
  const isKnownEmptyIndustry = Boolean(deferredQuery && matchedIndustry && filteredRows.length === 0);
  const totalPages = Math.max(1, Math.ceil(filteredRows.length / SCANNER_PAGE_SIZE));
  const safePage = Math.min(currentPage, totalPages);
  const pageStart = (safePage - 1) * SCANNER_PAGE_SIZE;
  const visibleRows = filteredRows.slice(pageStart, pageStart + SCANNER_PAGE_SIZE);
  const chartConditionOptions = uniqueValues([...(filters?.chart_condition_options ?? []), ...DEFAULT_CHART_CONDITIONS]).filter(
    (value) => DEFAULT_CHART_CONDITIONS.includes(value),
  );
  const appliedPresetKeys = recommendationKeys([...metricRules, ...comparisonRules], quickPatternRules, conditionSources);
  const activeQuickPresets = CHART_FILTER_PRESETS.filter(preset => appliedPresetKeys.has(preset.key));
  const clearQuickFilter = (key: string) => {
    setQuickPatternRules(prev => prev.filter(rule => rule.sourceKey !== key));
    setMetricRules(prev => removeRuleSource(prev, key));
    setComparisonRules(prev => removeRuleSource(prev, key));
    const nextSources = Object.fromEntries(selectedChartConditions.map(condition => [condition, (conditionSources[condition] ?? [MANUAL_SOURCE]).filter(owner => owner !== key)]));
    setConditionSources(nextSources);
    setSelectedChartConditions(prev => prev.filter(condition => nextSources[condition].length));
  };
  const scannerSelection: ConditionSelection = { query, watchOnly, groupKeys, patternName, classicPattern, periodPattern,
    quickPatternRules, selectedChartConditions, conditionSources, metricRules, comparisonRules, eventRules, savedCombinationId };
  const applyConditionSelection = (value: ConditionSelection) => {
    setSavedCombinationId(value.savedCombinationId);
    setQuery(value.query); setWatchOnly(value.watchOnly); setGroupKeys(value.groupKeys);
    setPatternName(value.patternName); setClassicPattern(value.classicPattern); setPeriodPattern(value.periodPattern ?? null);
    setQuickPatternRules(value.quickPatternRules); setSelectedChartConditions(value.selectedChartConditions); setConditionSources(value.conditionSources ?? {});
    setMetricRules(value.metricRules); setComparisonRules(value.comparisonRules); setEventRules(value.eventRules);
  };
  const allActiveChips = [
    watchOnly ? { key: "watchlist", label: "관심종목만 보기", sourceLabel: "종목", tone: "stock" as const, clear: () => setWatchOnly(false) } : null,
    periodPattern?.kind ? { key: "period-pattern", label: periodFilterLabel(periodPattern), sourceLabel: "패턴", tone: "chart" as const, clear: () => setPeriodPattern(null) } : null,
    ...classicPattern.setups.map((setup) => ({ key: `setup-${setup}`, label: SETUP_LABELS[setup], sourceLabel: "추천 조합", tone: "chart" as const,
      clear: () => setClassicPattern((prev) => ({ ...prev, setups: prev.setups.filter((value) => value !== setup) })) })),
    ...classicPattern.facts.map((fact) => ({ key: `fact-${fact}`, label: patternChipLabel(fact, { ...classicPattern, lookback: scoreBasis === "comparison" ? 120 : classicPattern.lookback }), sourceLabel: "추세·위치", tone: "chart" as const,
      clear: () => setClassicPattern((prev) => ({ ...prev, facts: prev.facts.filter((value) => value !== fact) })) })),
    classicPattern.kind ? { key: "classic-pattern", label: patternChipLabel(classicPattern.kind, { ...classicPattern, lookback: scoreBasis === "comparison" ? 120 : classicPattern.lookback }, true), sourceLabel: "패턴", tone: "chart" as const, clear: () => setClassicPattern((prev) => ({ ...prev, kind: "", volume: false })) } : null,
    groupKeys.length ? { key: "group", label: `산업군: ${groupKeys.map(formatCategoryLabel).join(" 또는 ")}`, sourceLabel: "종목", tone: "stock" as const, clear: () => setGroupKeys([]) } : null,
    deferredQuery ? { key: "query", label: selectedTheme ? `테마: ${selectedTheme.label}` : `검색: ${query}`, sourceLabel: "종목", tone: "stock" as const, clear: () => setQuery("") } : null,
    patternName ? { key: "pattern", label: `이전 검색 조건: ${formatPatternLabel(patternName)}`, sourceLabel: "호환", tone: "chart" as const, clear: () => setPatternName("") } : null,
    ...activeQuickPresets.map(preset => ({
      key: `quick-preset-${preset.key}`, label: `${preset.label}${presetModified(scannerSelection, preset) ? " · 수정됨" : ""}`, sourceLabel: "추천 조합", tone: "quick" as const,
      clear: () => clearQuickFilter(preset.key),
    })),
    ...selectedChartConditions.filter(condition => (conditionSources[condition] ?? [MANUAL_SOURCE]).includes(MANUAL_SOURCE)).map(condition => ({
      key: `condition-${condition}`, label: formatChartSearchCondition(condition), sourceLabel: "추천 조합", tone: "quick" as const,
      clear: () => {
        const owners = (conditionSources[condition] ?? [MANUAL_SOURCE]).filter(owner => owner !== MANUAL_SOURCE);
        setConditionSources(prev => ({ ...prev, [condition]: owners }));
        if (!owners.length) setSelectedChartConditions(prev => prev.filter(value => value !== condition));
      },
    })),
    ...metricRules.filter((rule) => ruleSources(rule).includes(MANUAL_SOURCE)).map((rule, index) => {
      const tone: ConditionTone = rule.origin === "score" ? "score" : "metric";
      const sourceLabel = tone === "score" ? "점수" : "일반";
      return { key: `metric-${index}`, label: metricChipLabel(rule), sourceLabel, tone, clear: () => setMetricRules((prev) => prev.flatMap(candidate => candidate === rule ? removeRuleSource([candidate], MANUAL_SOURCE) : [candidate])) };
    }),
    ...comparisonRules.filter((rule) => ruleSources(rule).includes(MANUAL_SOURCE)).map((rule, index) => ({
      key: `compare-${index}`,
      label: comparisonChipLabel(rule),
      sourceLabel: "선 관계",
      tone: "comparison" as ConditionTone,
      clear: () => setComparisonRules((prev) => prev.flatMap(candidate => candidate === rule ? removeRuleSource([candidate], MANUAL_SOURCE) : [candidate])),
    })),
    ...eventRules.map((rule, index) => ({
      key: `event-${index}`, label: eventRuleLabel(rule), sourceLabel: "이벤트", tone: "comparison" as const,
      clear: () => setEventRules((prev) => prev.filter((candidate) => candidate !== rule)),
    })),
  ].filter((chip): chip is ActiveFilterChip => Boolean(chip));
  const namedCombination = searches.find(search => search.id === savedCombinationId);
  const namedCriteria = namedCombination ? readScannerRouteState(new URLSearchParams(namedCombination.query)) : null;
  const activeChips: ActiveFilterChip[] = namedCombination && namedCriteria ? [
    { key: `saved-combination-${namedCombination.id}`, label: combinationLabel(namedCombination.name, scannerSelection, namedCriteria),
      sourceLabel: "저장된 조합", tone: "quick", clear: () => applyConditionSelection(removeCombinationCriteria(scannerSelection, namedCriteria)) },
    ...allActiveChips.filter(chip => !combinationOwnsChip(chip.key, scannerSelection, namedCriteria)),
  ] : allActiveChips;
  // Detail evidence always lists the underlying criteria, independently of grouped display chips.
  const evidenceConditionLabels = uniqueValues([
    ...allActiveChips.filter(chip => !chip.key.startsWith("quick-preset-")).map(chip => chip.label),
    ...metricRules.map(metricChipLabel), ...comparisonRules.map(comparisonChipLabel),
    ...selectedChartConditions.map(formatChartSearchCondition),
    ...quickPatternRules.map(rule => SETUP_LABELS[rule.patternName] || formatPatternLabel(rule.patternName)),
  ]);
  const dialogSortState = (resetSort: boolean, savedQuery?: string) => {
    const saved = savedQuery ? readScannerRouteState(new URLSearchParams(savedQuery)) : null;
    return { sortBy: resetSort ? (userScore.customActive ? "user_score" as const : "total_score" as const) : saved?.sortBy ?? sortBy,
      sortDirection: resetSort ? "desc" as const : saved?.sortDirection ?? sortDirection };
  };
  const hasCustomSort = sortBy !== (userScore.customActive ? "user_score" : "total_score") || sortDirection !== "desc";
  const scannerEmptyDescription = snapshotQuery.isLoading
    ? "데이터를 불러오는 중입니다."
    : (chartSelectionActive || historySearchActive) && patternScan.running
      ? "서버에서 저장한 분석 요약을 불러오고 있습니다. 브라우저에서 일봉을 다시 검사하지 않습니다."
    : (chartSelectionActive || historySearchActive) && patternScan.message
      ? patternScan.message
    : hasModelDataIssue
      ? "선행·후행 일봉 분석으로 다시 계산한 자료가 필요합니다. 구형 RS 결과는 대신 표시하지 않습니다."
    : hasDataConnectionIssue
      ? "잠시 후 다시 확인해주세요."
      : "검색어나 필터를 바꿔 다시 확인해보세요.";
  const showResultCounts = !snapshotQuery.isLoading && !hasDataConnectionIssue && !((chartSelectionActive || historySearchActive) && (patternScan.running || !patternScan.ready));

  const resolvedScannerEmptyDescription =
    watchOnly && !watchlist.length && !snapshotQuery.isLoading && !hasDataConnectionIssue
      ? "종목명 옆 별표를 눌러 관심종목을 추가하세요."
      : isKnownEmptyIndustry && matchedIndustryLabel
      ? `${matchedIndustryLabel} 산업군은 현재 종목검색 결과가 없습니다.`
      : scannerEmptyDescription;
  const stockDetailReturnLocation = `${location.pathname}${location.search}${location.hash}`;
  const stockChartSearchParams = () => {
    const params = writePeriodPattern(writePatternOptions(new URLSearchParams(), classicPattern), periodPattern);
    groupKeys.forEach(key => params.append("industry", key));
    if (deferredQuery) params.set("q", deferredQuery);
    if (patternName) params.set("pattern", patternName);
    quickPatternRules.forEach(rule => params.append("quick_pattern", `${rule.sourceKey}:${rule.patternName}`));
    selectedChartConditions.forEach(condition => {
      params.append("condition", condition);
      const owners = conditionSources[condition];
      if (owners?.length) params.append("condition_source", `${condition}:${owners.join(",")}`);
    });
    metricRules.forEach((rule) => params.append("rule", numericRuleToken(rule)));
    comparisonRules.forEach((rule) => params.append("compare", lineRuleToken(rule)));
    eventRules.forEach((rule) => params.append("event", eventRuleToken(rule)));
    return params;
  };
  const stockDetailState = (row: PublicSignalRow) => {
    const scoreContext = { rsScoreByCode: rsDisplayScoreByCode, chartTypeScoreByCode, trendScoreByCode, totalScoreByCode: displayTotalScoreByCode, qualityScoreByCode };
    const values = metricRules.map((rule) => {
      const reading = metricReadingsByCode.get(row.code)?.get(numericRuleToken(rule));
      return { label: metricChipLabel(rule), value: reading?.value == null ? "자료 부족" : `${numericRuleValueLabel(rule.field, reading.value)}${reading.date ? ` · ${displayPatternDate(reading.date)}` : ""}` };
    });
    comparisonRules.forEach((rule) => {
      if (rule.version === 2 || rule.recentDays) {
        const match = evaluateHistory(patternScan.publishedRows.get(row.code)?.search_history, rule).matches[0];
        values.push({ label: comparisonChipLabel(rule), value: match ? `${formatNumber(match.value, 2)} / ${formatNumber(match.right!, 2)} · ${displayPatternDate(match.date)}` : "자료 부족" });
        return;
      }
      const left = comparisonFieldValue(row, rule.left);
      const right = comparisonFieldValue(row, rule.right);
      const days = comparisonEventDays(row, rule);
      values.push({ label: comparisonChipLabel(rule), value: `${left === null ? "미관측" : formatNumber(left, 2)} / ${right === null ? "미관측" : formatNumber(right, 2)}${rule.operator.startsWith("cross_") && days !== null ? ` · ${days}거래일 전` : ""}` });
    });
    eventRules.forEach((rule, index) => {
      const result = eventEvaluations.get(row.code)?.[index], match = result?.matches[0];
      values.push({ label: eventRuleLabel(rule), value: result && match
        ? `${displayPatternDate(match.date)} · 당시 ${eventValueLabel(rule, match.value)} · ${eventCurrentLabel(rule, result)}` : "확인된 이벤트 없음" });
    });
    if (patternName || quickPatternRules.length || selectedChartConditions.length) {
      values.push({ label: "검색 조합 · 점수 가점 없음", value: formatPatternLabel(primaryChartState(row)) });
      (["gap20", "pullback20", "rebound20", "slope20", "slope60", "breakout_proximity_pct", "box_width_pct", "atr", "vol_ratio"] as NumericField[]).forEach((field) => {
        if (metricRules.some((rule) => rule.field === field)) return;
        const actual = numericValue(row, field, scoreContext);
        if (actual !== null) values.push({ label: numericFieldLabel(field), value: numericRuleValueLabel(field, actual) });
      });
    }
    const matchedShape = matchingPattern(patternScan.results.get(row.code), classicPattern);
    if (matchedShape) {
      values.push({ label: "실제 일봉 모양", value: `${CLASSIC_PATTERN_LABELS[matchedShape.kind]} · ${patternStageLabel(matchedShape)}` });
      values.push({ label: "패턴 데이터 기준", value: displayPatternDate(matchedShape.asOf) });
      values.push({ label: "극점 인식 가능일", value: displayPatternDate(matchedShape.knownAt) });
    }
    return {
      from: stockDetailReturnLocation,
      scannerMatch: { code: row.code, scannedAt: row.scanned_at ?? null, snapshotAsOf: snapshotMeta?.scanned_at ?? undefined, query: stockChartSearchParams().toString(), conditions: evidenceConditionLabels, values,
        history: patternScan.publishedRows.get(row.code)?.search_history,
        metricValues: Object.fromEntries(metricRules.map((rule) => [rule.field, numericValue(row, rule.field, scoreContext)])),
      },
    };
  };
  const stockFullChartPath = (code: string) => {
    const params = stockChartSearchParams();
    const match = matchingPeriodPattern(patternScan.publishedRows.get(code)?.period_patterns, periodPattern);
    if (match) { params.set("period_match", match.id); params.set("period_asof", match.asOf); const source = patternScan.publishedRows.get(code)?.period_source_sha256; if (source) params.set("period_source", source); }
    const shapeQuery = params.toString();
    return `/stocks/${code}${shapeQuery ? `?${shapeQuery}` : ""}`;
  };
  const stockSelectionHandlers = (row: PublicSignalRow) => {
    const remember = () => { const selected = stockDetailState(row); rememberScannerMatchContext(selected.scannerMatch, selected.from); };
    return { onClick: remember, onAuxClick: remember, onContextMenu: remember };
  };
  const renderPeriodPattern = (row: PublicSignalRow) => {
    const match = matchingPeriodPattern(patternScan.publishedRows.get(row.code)?.period_patterns, periodPattern);
    return match ? <Link className="cell-stack" data-period-pattern={periodPattern?.interval} to={stockFullChartPath(row.code)} state={stockDetailState(row)} {...stockSelectionHandlers(row)}>
      <strong>{CLASSIC_PATTERN_LABELS[match.kind]} · {periodStageLabel(match)}</strong>
      <span className="cell-subtle">{displayPatternDate(match.eventDate)}</span>
    </Link> : null;
  };
  const renderEventEvidence = (row: PublicSignalRow) => eventRules.length ? <div className="search-event-evidence">
    {eventRules.map((rule, index) => {
      const evaluation = eventEvaluations.get(row.code)?.[index], match = evaluation?.matches[0];
      return <div key={index} data-event-rule={eventRuleToken(rule)}>
        <small>{index + 1}. {eventRuleLabel(rule)}</small>
        <strong>{match ? `${displayPatternDate(match.date)} · 당시 ${eventValueLabel(rule, match.value)}` : "확인된 이벤트 없음"}</strong>
        <span>{evaluation ? `${eventCurrentLabel(rule, evaluation)} · ${eventValueLabel(rule, evaluation.currentValue)}` : "현재 미관측"}</span>
      </div>;
    })}
  </div> : null;
  const renderEventSummary = (row: PublicSignalRow, surface: "table" | "mobile") => {
    if (!eventRules.length) return null;
    const evidenceId = `scanner-event-${surface}-${row.code}`;
    const latestDate = (eventEvaluations.get(row.code) || []).flatMap(result => result.matches[0]?.date ? [result.matches[0].date] : []).sort().slice(-1)[0];
    return <PublicInfoHint label={`${row.name || row.code} 이벤트 근거`} detail={<div id={evidenceId}>{renderEventEvidence(row)}</div>} focusable={false}>
      <button type="button" className="scanner-event-summary" data-public-info-trigger="true" aria-describedby={evidenceId} aria-label={`${row.name || row.code} 이벤트 ${eventRules.length}개 근거 보기`}>
        이벤트 {eventRules.length} · {latestDate ? displayPatternDate(latestDate).slice(5) : "미관측"}<span aria-hidden="true">›</span>
      </button>
    </PublicInfoHint>;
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
    ...Object.fromEntries(resultMetricRules.map(rule => [metricSortKey(rule), resultMetricLabel(rule)])),
    total_score: currentPrimaryScoreLabel,
    user_score: currentPrimaryScoreLabel,
    rs_score: "선행·후행",
    quality_score: "거래 품질",
    chart_type_score: "차트 점수",
    trend_structure_score: "추세·가격 위치",
    anomaly_penalty: "공매도 감점",
  };
  const mobileSortKeyOptions = sortKeyOptions.filter((key) => (
    userScore.customActive ? key !== "total_score" : key !== "user_score"
  ));
  const primaryScoreHelp = "차트 점수, 추세·가격 위치, 선행·후행, 거래 품질을 가중 합산하고 공매도·대차 감점을 뺀 비교값입니다. 예: 감점 전 72.0점 - 감점 1.5점 = 70.5점.";
  const mobileSortControls = (
    <div className="mobile-list-toolbar"><div className="scanner-mobile-sort-controls" aria-label="검색 결과 정렬">
      <label>
        <span>정렬</span>
        <select
          value={sortBy}
          aria-label="종목검색 정렬 기준"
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
    </div><PublicInfoHint label={currentPrimaryScoreLabel} detail={primaryScoreHelp}>ⓘ</PublicInfoHint></div>
  );

  return (
    <div className="page-grid">
      <PageMeta
        title="한국 주식 종목검색 | K Stock"
        description="한국 주식 종목을 코드, 이름, 산업군, 차트 모양, 변동성 필터로 검색하고 공개 스냅샷 기준으로 비교합니다."
      />
      <Panel title="" hideHeader className="scanner-page-panel">
        <PublicControlShell
          className="scanner-public-control-shell"
          search={(
            <section className="scanner-command" aria-label="종목 검색">
              <div className="scanner-command-main">
                <div className="field-block scanner-search-field">
                  <div className="scanner-search-heading">
                    <label htmlFor="scanner-search-input">종목명·코드·키워드</label>
                  </div>
                  <div className="scanner-search-input-row scanner-settings-toolbar">
                    <input
                      id="scanner-search-input"
                      value={query}
                      onChange={(event) => setQuery(event.target.value)}
                      placeholder="예: 삼성전자, 005930, 조선"
                      aria-label="종목명·코드·테마 검색"
                      autoComplete="off"
                    />
                    <button
                      ref={conditionTriggerRef}
                      type="button"
                      className="scanner-condition-open"
                      aria-haspopup="dialog"
                      aria-expanded={conditionDialogOpen}
                      aria-keyshortcuts="Shift+F"
                      title="검색 설정 (Shift+F)"
                      onClick={() => setConditionDialogOpen(true)}
                    >
                      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
                        <path d="M4 5h16l-6 7v6l-4 2v-8L4 5Z" />
                      </svg>
                      <span>검색 설정</span>
                    </button>
                  </div>
                </div>
              </div>
            </section>
          )}
          meta={(
            <div className="scanner-toolbar-meta" aria-live="polite">
              <div className="scanner-result-summary-line">
              {showResultCounts ? (
                <SignalSnapshotStrip rows={filteredRows} snapshotMeta={snapshotMeta} />
              ) : null}
              </div>
              {!snapshotQuery.isLoading ? <PatternProgress scan={patternScan} updatedAt={snapshotMeta?.scanned_at} historyMissing={missingHistoryCount} /> : null}
              {periodUnavailable > 0 && <p className="cell-subtle" role="status">{PERIOD_NAMES[periodPattern!.interval]} 자료 부족·미확인 {periodUnavailable.toLocaleString()}종목은 제외했습니다.</p>}
            </div>
          )}
          notices={hasDataConnectionIssue && !hasModelDataIssue ? <p className="scanner-control-notice is-warning">공개 데이터를 확인 중입니다.</p> : null}
          headerChildren={(
            <>
              {activeChips.length ? (
                <section className="scanner-applied-filters" aria-label="적용 필터">
                  <div className="scanner-chip-row" aria-label="적용된 검색 조건">
                    {activeChips.map((chip) => (
                      <button
                        key={chip.key}
                        type="button"
                        data-tone={chip.tone}
                        aria-label={`${chip.sourceLabel} · ${chip.label} 해제`}
                        onClick={event => {
                          const next = event.currentTarget.nextElementSibling ?? event.currentTarget.previousElementSibling;
                          chip.clear();
                          if (activeChips.length === 1) conditionTriggerRef.current?.focus();
                          else (next instanceof HTMLButtonElement ? next : conditionTriggerRef.current)?.focus();
                        }}
                      >
                        <span className="scanner-chip-label">{chip.label}</span>
                        <span className="scanner-chip-remove" aria-hidden="true">×</span>
                      </button>
                    ))}
                  </div>
                </section>
              ) : null}

            </>
          )}
          mobileSort={mobileSortControls}
        >

        {conditionDialogOpen && <ConditionSearchDialog
          comparison={scoreBasis === "comparison"}
          initial={scannerSelection}
          themes={TOPIC_QUICK_SEARCHES}
          industries={groupCounts.map(item => ({ ...item, label: formatCategoryLabel(item.value) }))}
          presets={CHART_FILTER_PRESETS}
          quickConditions={chartConditionOptions.map(key => ({ key, label: formatChartSearchCondition(key), detail: CHART_CONDITION_HELP[key] || "차트 유형과 함께 확인하는 보조 조건입니다." }))}
          savedSearchQuery={(value, resetSort, savedQuery) => writeScannerRouteState({ ...value, savedCombinationId: undefined, periodPattern: value.periodPattern ?? null,
            conditionSources: value.conditionSources ?? {}, ...dialogSortState(resetSort, savedQuery), currentPage: 1 }).toString()}
          readSavedSearch={saved => readScannerRouteState(new URLSearchParams(saved))}
          hasCustomSort={hasCustomSort}
          onClose={() => setConditionDialogOpen(false)}
          onApply={(value, resetSort, savedQuery) => {
            applyConditionSelection(value);
            const sort = dialogSortState(resetSort, savedQuery);
            setSortBy(sort.sortBy); setSortDirection(sort.sortDirection);
            setCurrentPage(1); setConditionDialogOpen(false);
          }} />}
        </PublicControlShell>

        <ScannerPublicOverview
          rows={visibleRows}
          summaryRows={filteredRows}
          snapshotMeta={snapshotMeta}
          showStateColumn={false}
          showSnapshotStrip={false}
          labels={{ code: "코드", name: "종목", state: "상태", total: currentPrimaryScoreLabel, pattern: "차트 특징" }}
          tableClassName="data-table scanner-data-table"
          tableShellClassName="scanner-data-table-shell"
          enableColumnResize
          headerHelp={{
            code: "거래소 종목코드입니다. 종목명과 같은 상세 화면으로 연결됩니다.",
            name: "종목명과 공식 산업 분류를 함께 표시합니다.",
            total: TOTAL_SCORE_HELP,
            pattern: "패턴 구조 → 추세·위치 → 검색 조합 순으로 하나를 표시합니다. 항목을 누르면 모든 특징을 볼 수 있습니다. 이벤트 검색 중에는 선택한 이벤트 개수와 가장 최근 발생일을 함께 표시하며, 누르면 각 조건의 전체 날짜·당시 수치·현재 상태를 확인할 수 있습니다.",
          }}
          columnWidths={{ code: 60, name: 188, total: 80, pattern: 104 }}
          mobileVariant="decision"
          mobileRankOffset={pageStart}
          renderTotalHeader={renderSortHeader(userScore.customActive ? "user_score" : "total_score", currentPrimaryScoreLabel)}
          renderPatternHeader={<span>차트 특징</span>}
          renderCodeCell={(row) => <Link to={stockFullChartPath(row.code)} state={stockDetailState(row)} {...stockSelectionHandlers(row)}>{row.code}</Link>}
          renderNameCell={(row) => (
            <div className="scanner-watched-name"><WatchlistButton code={row.code} name={row.name || row.code} /><div className="cell-stack">
              <Link to={stockFullChartPath(row.code)} state={stockDetailState(row)} title={row.name || row.code} {...stockSelectionHandlers(row)}>{row.name || row.code}</Link>
              <span className="cell-subtle" title={formatRowCategoryLabel(row)}>{formatRowCategoryLabel(row)}</span>
            </div></div>
          )}
          renderTotalCell={(row) => {
            const finalScore = userScore.customActive
              ? derivedScoreByCode.get(row.code)
              : displayTotalScoreByCode.get(row.code);
            const appliedDeduction = anomalyPenalty(anomalyPenaltyByCode.get(row.code));
            const baseRecommendationScore = finalScore != null
              ? finalScore + appliedDeduction
              : null;
            const normalizedMainWeights = normalizeWeightMap(activeMainWeights);
            const rsScore = rsDisplayScoreByCode.get(row.code);
            const qualityScore = qualityScoreByCode.get(row.code);
            return (
              <ScannerHoverHint
                label={`${currentPrimaryScoreLabel} 상세`}
                detail={(
                  <ScannerScoreDetail
                    title={`${currentPrimaryScoreLabel} ${(formatNumber(finalScore, 1) || "미산출")}`}
                    rows={[
                      { label: "선행·후행", value: weightedScoreDetail(rsScore, normalizedMainWeights.lead_lag) },
                      { label: "차트 점수", value: weightedScoreDetail(chartTypeScoreByCode.get(row.code), normalizedMainWeights.chart_type) },
                      { label: "추세·가격 위치", value: weightedScoreDetail(trendScoreByCode.get(row.code), normalizedMainWeights.trend_structure) },
                      { label: "거래 품질", value: weightedScoreDetail(qualityScore, normalizedMainWeights.quality) },
                      { label: "공매도·대차", value: anomalyPenaltyByCode.get(row.code) == null ? "자료 부족 · 현재 차감 없음" : `−${formatNumber(appliedDeduction, 1)}점` },
                    ]}
                    footer={baseRecommendationScore != null
                      ? finalScoreDetail(baseRecommendationScore, appliedDeduction, finalScore)
                      : undefined}
                  />
                )}
              >
                <div className="cell-stack">
                  <strong className="table-emphasis">
                    {formatNumber(finalScore, 1) || "미산출"}
                  </strong>
                </div>
              </ScannerHoverHint>
            );
          }}
          renderPatternCell={(row) => {
            return <div className="scanner-chart-summary"><ChartCharacteristics analysis={patternScan.results.get(row.code)} facts={patternScan.publishedRows.get(row.code)?.facts} options={classicPattern} loading={patternScan.running} />{renderEventSummary(row, "table")}</div>;
          }}
          renderMobileSummary={(row) => {
            if (resultMetricRules.length) return <>{periodPattern?.kind ? renderPeriodPattern(row) : null}<span className="scanner-metric-summary">
              {resultMetricRules.map(rule => {
                const reading = metricReadingsByCode.get(row.code)?.get(numericRuleToken(rule));
                return <span key={numericRuleToken(rule)}><PublicInfoHint label={resultMetricLabel(rule)} detail={metricHelp(rule)}><button type="button" className="scanner-metric-help" data-public-info-trigger="true" aria-label={`${resultMetricLabel(rule)} 도움말`}>{resultMetricLabel(rule)} ⓘ</button></PublicInfoHint> {activeResultMetric === rule ? null : <strong>{reading?.value == null ? "자료 부족" : numericResultValueLabel(rule.field, reading.value)}</strong>}{reading?.date && (rule.recentDays || reading.date !== latestMetricDate) ? <small> · {rule.recentDays ? "충족 " : "자료 "}{displayPatternDate(reading.date)}</small> : null}</span>;
              })}
            </span></>;
            const sortMetric = sortBy === "rs_score" ? rsDisplayScoreByCode.get(row.code)
              : sortBy === "chart_type_score" ? chartTypeScoreByCode.get(row.code)
              : sortBy === "quality_score" ? qualityScoreByCode.get(row.code)
              : sortBy === "trend_structure_score" ? trendScoreByCode.get(row.code)
              : sortBy === "anomaly_penalty" ? anomalyPenaltyByCode.get(row.code) : undefined;
            return <>{periodPattern?.kind ? renderPeriodPattern(row) : null}{["total_score", "user_score"].includes(sortBy)
              ? <ChartCharacteristics compact analysis={patternScan.results.get(row.code)} facts={patternScan.publishedRows.get(row.code)?.facts} options={classicPattern} loading={patternScan.running} />
              : <span>{mobileSortLabels[sortBy] || formatSortLabel(sortBy)} {sortMetric == null ? "미관측" : `${formatNumber(sortMetric, 1)}점`}</span>}</>;
          }}
          renderMobileBadge={(row) => {
            const appliedDeduction = anomalyPenalty(anomalyPenaltyByCode.get(row.code));
            const penaltySource = anomalyPenaltyByCode.get(row.code);
            return (
              <>
                {penaltySource == null ? <StatusBadge tone="muted">공매도 미관측</StatusBadge> : null}
                {penaltySource != null && appliedDeduction > 0 ? (
                  <StatusBadge tone={anomalyPenaltyTone(penaltySource, anomalySettings.maxPenalty)}>
                    {`공매도 감점 -${formatNumber(appliedDeduction, 1)}점`}
                  </StatusBadge>
                ) : null}
              </>
            );
          }}
          renderMobilePrimaryMetric={(row) => {
            if (activeResultMetric) {
              const value = metricReadingsByCode.get(row.code)?.get(numericRuleToken(activeResultMetric))?.value;
              return value == null ? "자료 부족" : numericResultValueLabel(activeResultMetric.field, value);
            }
            return userScore.customActive
              ? (formatNumber(derivedScoreByCode.get(row.code), 1) || "미산출")
              : (formatNumber(displayTotalScoreByCode.get(row.code), 1) || "미산출");
          }}
          renderMobileSecondaryMetric={(row) =>
            formatMetricParts([
              { label: "선행·후행", value: rsDisplayScoreByCode.get(row.code) },
              { label: "차트 점수", value: chartTypeScoreByCode.get(row.code) },
              { label: "추세·가격 위치", value: trendScoreByCode.get(row.code) },
              { label: "거래 품질", value: qualityScoreByCode.get(row.code) },
            ])
          }
          renderMobileExplanation={(row) => {
            const finalScore = userScore.customActive
              ? derivedScoreByCode.get(row.code)
              : displayTotalScoreByCode.get(row.code);
            const appliedDeduction = anomalyPenalty(anomalyPenaltyByCode.get(row.code));
            const baseRecommendationScore = finalScore != null
              ? finalScore + appliedDeduction
              : null;
            const normalizedMainWeights = normalizeWeightMap(activeMainWeights);
            const rsScore = rsDisplayScoreByCode.get(row.code);
            const qualityScore = qualityScoreByCode.get(row.code);
            const chartConditions = chartConditionsForRow(row).slice(0, 3).map(formatChartSearchCondition).filter(Boolean).join(" · ");
            return (
              <>
                <div className="scanner-mobile-evidence"><ChartCharacteristics analysis={patternScan.results.get(row.code)} facts={patternScan.publishedRows.get(row.code)?.facts} options={classicPattern} loading={patternScan.running} />{renderEventSummary(row, "mobile")}</div>
                <p className="mobile-result-score-boundary">
                  현재 스냅샷의 비교·정렬값입니다. 매수 신호·상승확률·수익 예측이 아닙니다.
                </p>
                <ScannerScoreDetail
                  title="점수 구성"
                  rows={[
                    { label: "선행·후행", value: weightedScoreDetail(rsScore, normalizedMainWeights.lead_lag) },
                    { label: "차트 점수", value: weightedScoreDetail(chartTypeScoreByCode.get(row.code), normalizedMainWeights.chart_type) },
                    { label: "추세·가격 위치", value: weightedScoreDetail(trendScoreByCode.get(row.code), normalizedMainWeights.trend_structure) },
                    { label: "거래 품질", value: weightedScoreDetail(qualityScore, normalizedMainWeights.quality) },
                    { label: "공매도·대차", value: anomalyPenaltyByCode.get(row.code) == null ? "자료 부족 · 현재 차감 없음" : `−${formatNumber(appliedDeduction, 1)}점` },
                  ]}
                  footer={baseRecommendationScore != null
                    ? finalScoreDetail(baseRecommendationScore, appliedDeduction, finalScore)
                    : undefined}
                />
                <details className="mobile-research-subsection"><summary>구성 점수 근거</summary>
                <ScannerScoreDetail title="선행·후행" rows={leadLagExplanation(row)} />
                <ScannerScoreDetail title="공매도·대차 감점" rows={penaltyExplanation(row, { anomaly: anomalySettings })} />
                <ScannerScoreDetail title="차트 점수" rows={comparisonScoreRows(patternScan.publishedRows.get(row.code)?.comparison, "pattern")} />
                <ScannerScoreDetail title="추세·가격 위치" rows={comparisonScoreRows(patternScan.publishedRows.get(row.code)?.comparison, "trend")} />
                <ScannerScoreDetail
                  title={`거래 품질 ${formatNumber(qualityScore, 1)}`}
                  rows={qualityDetailRows(row, activeQualityWeights)}
                  footer={`가중 합산 ${formatNumber(qualityScore, 1)}점`}
                />
                </details>
              </>
            );
          }}
          mobilePrimaryLabel={activeResultMetric ? resultMetricLabel(activeResultMetric) : currentPrimaryScoreLabel}
          mobileSecondaryLabel="구성 점수"
          renderMobileDetailHref={(row) => stockFullChartPath(row.code)}
          renderMobileLeadingAction={row => <WatchlistButton code={row.code} name={row.name || row.code} />}
          renderMobileTitleLink={(href, row, _normalized, children) => (
            <Link className="mobile-result-title-link" to={href} state={stockDetailState(row)} {...stockSelectionHandlers(row)}>
              {children}
            </Link>
          )}
          renderMobileDetailLink={(href, row) => (
            <Link
              className="mobile-result-action"
              to={href}
              state={stockDetailState(row)}
              {...stockSelectionHandlers(row)}
            >
              상세
            </Link>
          )}
          trailingColumns={[
            ...(periodPattern?.kind ? [{
              key: "period-pattern", header: `${PERIOD_NAMES[periodPattern.interval]} 패턴`, dataLabel: `${PERIOD_NAMES[periodPattern.interval]} 패턴`,
              help: PERIOD_SEARCH_HELP, showHelpIndicator: true, initialWidth: 200, minWidth: 160,
              renderCell: (row: PublicSignalRow) => renderPeriodPattern(row),
            }] : []),
            ...resultMetricRules.map(rule => ({
              key: metricSortKey(rule),
              header: renderSortHeader(metricSortKey(rule), resultMetricLabel(rule)),
              dataLabel: resultMetricLabel(rule),
              alignment: "numeric" as const,
              help: metricHelp(rule),
              showHelpIndicator: true,
              initialWidth: 140,
              minWidth: 110,
              renderCell: (row: PublicSignalRow) => {
                const reading = metricReadingsByCode.get(row.code)?.get(numericRuleToken(rule));
                return <div className="cell-stack scanner-metric-value">
                  <strong>{reading?.value == null ? "자료 부족" : numericResultValueLabel(rule.field, reading.value)}</strong>
                  {reading?.date && (rule.recentDays || reading.date !== latestMetricDate) ? <span className="cell-subtle">{rule.recentDays ? "충족 " : "자료 "}{displayPatternDate(reading.date)}</span> : null}
                </div>;
              },
            })),
            {
              header: renderSortHeader("chart_type_score", "차트 점수"),
              dataLabel: "차트 점수",
              alignment: "numeric",
              help: <>{CHART_SCORE_HELP}<p>일봉 기준입니다. 주·월봉 패턴 검색으로 점수를 더하지 않습니다.</p></>,
              showHelpIndicator: true,
              initialWidth: 80,
              minWidth: 80,
              renderCell: (row) => (
                <ScannerHoverHint
                  label="차트 점수 근거"
                  detail={<ScannerScoreDetail rows={comparisonScoreRows(patternScan.publishedRows.get(row.code)?.comparison, "pattern")} />}
                >
                  <strong>{formatNumber(chartTypeScoreByCode.get(row.code), 1) || "—"}</strong>
                </ScannerHoverHint>
              ),
            },
            {
              header: renderSortHeader("trend_structure_score", "추세·가격 위치"),
              dataLabel: "추세·가격 위치",
              alignment: "numeric",
              help: TREND_SCORE_HELP,
              initialWidth: 112,
              renderCell: (row) => (
                <ScannerHoverHint label="추세·가격 위치 근거" detail={<ScannerScoreDetail rows={comparisonScoreRows(patternScan.publishedRows.get(row.code)?.comparison, "trend")} />}>
                  <strong>{(formatNumber(trendScoreByCode.get(row.code), 1) || "—")}</strong>
                </ScannerHoverHint>
              ),
            },
            {
              header: renderSortHeader("rs_score", "선행·후행"),
              dataLabel: "선행·후행",
              alignment: "numeric",
              help: LEAD_LAG_SCORE_HELP,
              initialWidth: 84,
              minWidth: 80,
              renderCell: (row) => (
                <ScannerHoverHint label="선행·후행 점수 근거" detail={<ScannerScoreDetail rows={leadLagExplanation(row)} />}>
                  <strong>{formatNumber(rsDisplayScoreByCode.get(row.code), 1)}</strong>
                </ScannerHoverHint>
              ),
            },
            {
              header: renderSortHeader("anomaly_penalty", "공매도·대차 감점"),
              dataLabel: "공매도·대차 감점",
              alignment: "numeric",
              help: SHORT_LOAN_PENALTY_HELP,
              initialWidth: 120,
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
                  <ScannerHoverHint label="공매도·대차 감점 근거" detail={<ScannerScoreDetail rows={penaltyExplanation(row, { anomaly: anomalySettings })} />}>
                    <strong>{penalty > 0 ? `-${formatNumber(penalty, 1)}점` : "0.0점"}</strong>
                  </ScannerHoverHint>
                );
              },
            },
            {
              header: renderSortHeader("quality_score", "거래 품질"),
              dataLabel: "거래 품질",
              alignment: "numeric",
              help: QUALITY_SCORE_HELP,
              initialWidth: 88,
              minWidth: 80,
              renderCell: (row) => {
                const qualityScore = qualityScoreByCode.get(row.code);
                return (
                  <ScannerHoverHint
                    label="거래 품질 구성"
                    detail={(
                      <ScannerScoreDetail
                        title={`거래 품질 ${formatNumber(qualityScore, 1)}`}
                        rows={qualityDetailRows(row, activeQualityWeights)}
                        footer={`가중 합산 ${formatNumber(qualityScore, 1)}점`}
                      />
                    )}
                  >
                    <div className="cell-stack">
                      {typeof qualityScore === "number" && Number.isFinite(qualityScore) ? <strong>{formatNumber(qualityScore, 1)}</strong> : null}
                    </div>
                  </ScannerHoverHint>
                );
              },
            },
            {
              header: "다음",
              dataLabel: "다음",
              alignment: "action",
              help: "종목 상세 차트와 공매도·대차, 산업군 정보를 여는 링크입니다. 주문은 실행하지 않습니다.",
              initialWidth: 64,
              minWidth: 64,
              renderCell: (row) => (
                <Link className="table-action-link" to={stockFullChartPath(row.code)} state={stockDetailState(row)}>
                  상세
                </Link>
              ),
            },
          ]}
          emptyTitle={snapshotQuery.isLoading ? "불러오는 중" : chartSelectionActive && patternScan.running ? "사전 분석 불러오는 중" : chartSelectionActive && !patternScan.ready ? "분석 자료 확인 필요" : hasModelDataIssue ? "새 분석 자료 필요" : hasDataConnectionIssue ? "연결 확인 필요" : "결과 없음"}
          emptyDescription={resolvedScannerEmptyDescription}
        />
        <PublicPagination pageIndex={safePage - 1} pageCount={filteredRows.length ? totalPages : 0}
          onSelect={(index) => setCurrentPage(index + 1)} label="종목검색 페이지 이동" />
      </Panel>
    </div>
  );
}
