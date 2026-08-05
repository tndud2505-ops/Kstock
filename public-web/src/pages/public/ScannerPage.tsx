import { useDeferredValue, useEffect, useMemo, useRef, useState, type CSSProperties, type MouseEvent as ReactMouseEvent, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useQuery } from "@tanstack/react-query";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { PageMeta } from "../../app/PageMeta";
import { fetchScannerSnapshot } from "../../api/signalsApi";
import { loadStaticParameterDefaults } from "../../api/staticFallback";
import { Panel } from "@shared/components/Panel";
import { ScannerPublicOverview } from "@shared/components/ScannerPublicOverview";
import { StatusBadge } from "@shared/components/StatusBadge";
import type {
  PublicQualityDetailWeights,
  PublicSignalRow,
  PublicUserScorePreset,
  PublicUserScoreState,
  PublicUserScoreWeights,
} from "@shared/types/publicSignals";
import { formatInteger, formatNumber } from "@shared/utils/formatters";
import { formatPublicChartCondition, formatPublicIndustryLabel, formatPublicSignalReason } from "@shared/utils/publicLabels";
import {
  SCANNER_FILTER_HELP_MENU_LABEL,
  SCANNER_FILTER_HELP_TOPICS,
  type ScannerFilterHelpTopicId,
} from "@shared/utils/scannerFilterHelp";
import {
  DEFAULT_QUALITY_WEIGHTS,
  USER_SCORE_PRESETS,
  clampScore,
  computeUserQualityScore,
  computeUserScore,
  createDefaultUserScoreState,
  normalizeWeightMap,
  qualityScoreBreakdown,
  readSharedUserScoreState,
  writeSharedUserScoreState,
} from "@shared/utils/userScore";
import {
  DEFAULT_RS_SCORE_SETTINGS,
  buildRsDisplayScoreMap,
  clampRsWeight,
  normalizeRsScoreSettings,
  readSharedRsScoreSettings,
  writeSharedRsScoreSettings,
} from "@shared/utils/rsScoreSettings";
import type { PublicRsScoreSettings } from "@shared/utils/rsScoreSettings";
import {
  anomalySettingsFromScoreParameters,
  anomalySettingsProfileFingerprint,
  computePublicAnomalyRiskScore,
  normalizeAnomalySimulationSettings,
  readAnomalySimulationSettings,
  type PublicAnomalySimulationSettings,
  writeAnomalySimulationSettings,
} from "@shared/utils/anomalySimulationSettings";

const SCANNER_PAGE_SIZE = 20;
const PAGE_NUMBER_WINDOW = 5;
const INDUSTRY_COLLAPSED_LIMIT = 6;
const PRIMARY_SORT_KEYS = ["total_score", "rs_score", "quality_score", "pattern_score"] as const;
const SCANNER_PARAMETER_PROFILE_STORAGE_KEY = "kstock.public.scannerParameterProfile.v1";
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
type WorkbenchTab = "filters" | "score";

type NumericRule = {
  field: NumericField;
  operator: RuleOperator;
  value: number;
};

type SortKey = NumericField | "scanned_at" | "user_score" | "anomaly_risk_score";
type SortDirection = "asc" | "desc";
type ScannerHelpContextMenuState = {
  topicId: ScannerFilterHelpTopicId;
  x: number;
  y: number;
};
type ScannerRouteState = {
  query: string;
  groupKey: string;
  patternName: string;
  selectedChartConditions: string[];
  metricRules: NumericRule[];
  sortBy: SortKey;
  sortDirection: SortDirection;
  currentPage: number;
  activeWorkbenchTab: WorkbenchTab;
};

const NUMERIC_FIELD_OPTIONS: Array<{ value: NumericField; label: string }> = [
  { value: "total_score", label: "종합 필터값" },
  { value: "rs_score", label: "리더 추종 비교점수" },
  { value: "quality_score", label: "품질값" },
  { value: "pattern_score", label: "차트 유형 점수" },
  { value: "similarity", label: "리더 일간수익률 상관" },
  { value: "bullish_score", label: "상단 비교값" },
  { value: "bearish_score", label: "하단 비교값" },
  { value: "breakdown_score", label: "범위 밖 값" },
  { value: "gap20", label: "20일선 거리" },
  { value: "gap60", label: "60일선 거리" },
  { value: "ma120", label: "120일선" },
  { value: "pullback20", label: "눌림폭" },
  { value: "rebound20", label: "반등폭" },
  { value: "vol_ratio", label: "거래량 비율" },
  { value: "atr", label: "14일 ATR(%)" },
];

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
  BREAKOUT_READY: "저항대 근접",
  EARLY_TURN: "추세전환 시도",
  TIGHT_BASE: "눌림목",
  UP_CHANNEL: "상승 추세 채널",
  WEAK_MIXED: "박스권/횡보",
  EXTENDED: "이격도 확대",
  NONE: "차트 상태 미분류",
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
  total_score: "종합 필터값",
  bullish_score: "상단 비교값",
  bearish_score: "하단 비교값",
  breakdown_score: "범위 밖 값",
  rs_score: "리더 추종 비교점수",
  quality_score: "품질값",
  pattern_score: "차트 유형 점수",
  anomaly_risk_score: "공매도·대차 관찰점수",
  similarity: "리더 일간수익률 상관",
  gap20: "20일선 거리",
  gap60: "60일선 거리",
  ma120: "120일선",
  atr: "14일 ATR(%)",
  vol_ratio: "거래량 비율",
  pullback20: "눌림폭",
  rebound20: "반등폭",
};

const OPERATOR_LABELS: Record<RuleOperator, string> = {
  ">=": ">=",
  ">": ">",
  "<=": "<=",
  "<": "<",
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
  "anomaly_risk_score",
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
  const routeTab = searchParams.get("tab");
  return {
    query: searchParams.get("q") || "",
    groupKey: searchParams.get("industry") || "",
    patternName: searchParams.get("pattern") || "",
    selectedChartConditions: uniqueValues(searchParams.getAll("condition")),
    metricRules: searchParams.getAll("rule").map(parseRouteRule).filter((rule): rule is NumericRule => Boolean(rule)),
    sortBy: routeSort && ROUTE_SORT_KEYS.has(routeSort) ? routeSort : "total_score",
    sortDirection: searchParams.get("order") === "asc" ? "asc" : "desc",
    currentPage: Number.isInteger(routePage) && routePage > 0 ? routePage : 1,
    activeWorkbenchTab: routeTab === "score" ? "score" : "filters",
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
  if (state.activeWorkbenchTab !== "filters") nextParams.set("tab", state.activeWorkbenchTab);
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
  if (label === "상승 추세 채널") return "상승 채널";
  if (label === "추세전환 시도") return "추세전환";
  return label;
}

function mobileSignalLabel(value: string | null | undefined) {
  const labels: Record<string, string> = {
    BULLISH_CANDIDATE: "상승 후보",
    NEUTRAL: "관망",
    BEARISH_WATCH: "하락 주의",
    BREAKDOWN: "이탈 주의",
  };
  return value ? labels[value] || value : "관망";
}

function primaryChartState(row: PublicSignalRow) {
  return row.primary_chart_state || row.pattern_name || "NONE";
}

function chartConditionsForRow(row: PublicSignalRow) {
  const conditions = new Set<string>((row.chart_conditions || []).filter(Boolean));
  if ((row.gap20 ?? 0) > 10 || (row.gap60 ?? 0) > 18) conditions.add("EXTENDED");
  if ((row.vol_ratio ?? 0) >= 1.5) conditions.add("VOLUME_EXPANSION");
  if ((row.atr ?? 0) >= 3.5) conditions.add("VOLATILITY_EXPANSION");
  if ((row.pullback20 ?? 99) <= 3 && (row.gap20 ?? -99) >= -1) conditions.add("BOX_TOP_NEAR");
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

type DisplayScoreContext = {
  rsScoreByCode?: Map<string, number>;
  totalScoreByCode?: Map<string, number>;
};

function weightedCompositeScore(
  row: PublicSignalRow,
  rsScore: number | null | undefined,
  weights: PublicUserScoreWeights,
  anomalySettings: PublicAnomalySimulationSettings,
) {
  const rsWeight = Math.max(0, weights.rs);
  const chartWeight = Math.max(0, weights.chart);
  const qualityWeight = Math.max(0, weights.quality);
  const totalWeight = rsWeight + chartWeight + qualityWeight;
  if (totalWeight <= 0) return row.total_score ?? 0;
  const score =
    (rsScore ?? 0) * rsWeight +
    (row.pattern_score ?? 0) * chartWeight +
    (row.quality_score ?? 0) * qualityWeight;
  const integratedRiskScore = displayAnomalyRiskScore(row, anomalySettings);
  const appliedRiskPenalty = anomalyRiskPenalty(integratedRiskScore, anomalySettings);
  return Math.round(Math.max(0, score / totalWeight - appliedRiskPenalty) * 10) / 10;
}

function displayAnomalyRiskScore(row: PublicSignalRow, settings: PublicAnomalySimulationSettings) {
  return computePublicAnomalyRiskScore(row, settings);
}

function anomalyRiskPenalty(score: number | null | undefined, settings: PublicAnomalySimulationSettings) {
  return score == null ? 0 : Math.max(0, score / 100 * settings.maxPenalty);
}

function anomalyRiskTone(score: number | null | undefined): "danger" | "warning" | "muted" {
  if (score == null) return "muted";
  if (score >= 70) return "danger";
  if (score >= 40) return "warning";
  return "muted";
}

function numericValue(row: PublicSignalRow, field: NumericField, displayScores?: DisplayScoreContext) {
  if (field === "rs_score") {
    const value = displayScores?.rsScoreByCode?.get(row.code) ?? row.rs_score;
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

function qualityDetailRows(row: PublicSignalRow, weights: PublicQualityDetailWeights): ScannerScoreDetailRow[] {
  const labels: Record<keyof PublicQualityDetailWeights, string> = {
    atr: "14일 ATR(%)",
    gap20: "20일선 거리",
    gap60: "60일선 거리",
    vol_ratio: "거래량",
  };
  return qualityScoreBreakdown(row, weights).items.map((item) => ({
    label: labels[item.key],
    value: item.rawValue === null || item.componentScore === null || item.contribution === null
      ? "미관측"
      : `${qualityRawValueLabel(item.key, item.rawValue)} → ${formatNumber(item.componentScore, 1)}점 × ${formatNumber(item.weight, 0)}% = ${formatNumber(item.contribution, 1)}점`,
  }));
}

function weightedScoreDetail(score: number | null | undefined, weight: number) {
  if (typeof score !== "number" || !Number.isFinite(score)) return "미관측";
  return `${formatNumber(score, 1)} × ${formatNumber(weight, 0)}% = ${formatNumber(score * weight / 100, 1)}점`;
}

function ScannerHoverHint({ label, detail, children }: { label: string; detail: ReactNode; children: ReactNode }) {
  const [point, setPoint] = useState<{ x: number; y: number } | null>(null);
  const updatePoint = (event: ReactMouseEvent<HTMLDivElement>) => setPoint({ x: event.clientX, y: event.clientY });
  const showForKeyboard = (element: HTMLDivElement) => {
    const rect = element.getBoundingClientRect();
    setPoint({ x: rect.left + Math.min(rect.width / 2, 120), y: rect.bottom });
  };
  const tooltip = point && typeof document !== "undefined"
    ? createPortal(
        <div
          className="scanner-tooltip"
          role="tooltip"
          style={{
            left: `${Math.min(point.x + 14, Math.max(12, window.innerWidth - 388))}px`,
            ...(point.y > window.innerHeight * 0.56
              ? { bottom: `${Math.max(12, window.innerHeight - point.y + 14)}px` }
              : { top: `${point.y + 16}px` }),
          }}
        >
          {detail}
        </div>,
        document.body,
      )
    : null;

  return (
    <>
      <div
        className="scanner-hover-target"
        aria-label={label}
        tabIndex={0}
        onMouseEnter={updatePoint}
        onMouseMove={updatePoint}
        onMouseLeave={() => setPoint(null)}
        onFocus={(event) => showForKeyboard(event.currentTarget)}
        onBlur={() => setPoint(null)}
      >
        {children}
      </div>
      {tooltip}
    </>
  );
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
  return `${numericFieldLabel(rule.field)} ${rule.operator} ${formatNumber(rule.value, 2)}`;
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
  const [activeWorkbenchTab, setActiveWorkbenchTab] = useState<WorkbenchTab>(initialRouteState.activeWorkbenchTab);
  const [isQuickExploreOpen, setIsQuickExploreOpen] = useState(Boolean(initialRouteState.groupKey));
  const [showAllIndustries, setShowAllIndustries] = useState(Boolean(initialRouteState.groupKey));
  const [nameColumnWidth, setNameColumnWidth] = useState(14);
  const [currentPage, setCurrentPage] = useState(initialRouteState.currentPage);
  const [metricDraft, setMetricDraft] = useState<NumericRule>({ field: "rs_score", operator: ">=", value: 60 });
  const [metricRules, setMetricRules] = useState<NumericRule[]>(initialRouteState.metricRules);
  const [helpMenu, setHelpMenu] = useState<ScannerHelpContextMenuState | null>(null);
  const [activeHelpTopic, setActiveHelpTopic] = useState<ScannerFilterHelpTopicId | null>(null);
  const [userScore, setUserScore] = useState<PublicUserScoreState>(() => readSharedUserScoreState());
  const [rsSettings, setRsSettings] = useState<PublicRsScoreSettings>(() => readSharedRsScoreSettings());
  const [anomalySettings, setAnomalySettings] = useState<PublicAnomalySimulationSettings>(
    () => readAnomalySimulationSettings(),
  );
  const anomalyMaxPenalty = anomalySettings.maxPenalty;
  const [parameterProfileVersion, setParameterProfileVersion] = useState<string | null>(null);
  const deferredQuery = useDeferredValue(query.trim().toLowerCase());
  const compactQuery = useMemo(() => normalizeSearchToken(deferredQuery), [deferredQuery]);
  const queryVariants = useMemo(() => buildSearchQueries(deferredQuery), [deferredQuery]);

  const snapshotQuery = useQuery({
    queryKey: ["public", "scanner", "snapshot"],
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
    }),
    [
      parameterDefaults?.shortterm.score.rs?.gap_weight,
      parameterDefaults?.shortterm.score.rs?.similarity_weight,
    ],
  );
  const baselineAnomalySettings = useMemo<PublicAnomalySimulationSettings>(
    () => anomalySettingsFromScoreParameters(
      parameterDefaults?.anomaly.score_parameters,
      parameterDefaults?.anomaly.max_penalty ?? DEFAULT_ANOMALY_MAX_PENALTY,
    ),
    [parameterDefaults?.anomaly.max_penalty, parameterDefaults?.anomaly.score_parameters],
  );
  const anomalyProfileFingerprint = anomalySettingsProfileFingerprint(
    parameterDefaults?.selection.effective_profile_id ?? parameterDefaults?.profile_id,
    parameterDefaults?.config_fingerprint,
  );
  const rsDisplayScoreByCode = useMemo(() => buildRsDisplayScoreMap(rows, rsSettings), [rows, rsSettings]);
  const anomalyRiskScoreByCode = useMemo(
    () => new Map(rows.map((row) => [row.code, displayAnomalyRiskScore(row, anomalySettings)])),
    [anomalySettings, rows],
  );
  const displayTotalScoreByCode = useMemo(
    () =>
      new Map(
        rows.map((row) => [
          row.code,
          weightedCompositeScore(
            row,
            rsDisplayScoreByCode.get(row.code) ?? row.rs_score,
            baselineWeights,
            anomalySettings,
          ),
        ]),
      ),
    [anomalySettings, baselineWeights, rows, rsDisplayScoreByCode],
  );
  const derivedScoreByCode = useMemo(() => {
    if (!userScore.customActive) return new Map<string, number>();
    return new Map(
      rows.map((row) => [
        row.code,
        Math.round(
          Math.max(
            0,
            computeUserScore(
              {
                ...row,
                rs_score: rsDisplayScoreByCode.get(row.code) ?? row.rs_score,
              },
              userScore,
            ) - (
              anomalyRiskPenalty(displayAnomalyRiskScore(row, anomalySettings), anomalySettings)
            ),
          ) * 10,
        ) / 10,
      ]),
    );
  }, [anomalySettings, rows, rsDisplayScoreByCode, userScore]);
  const currentPrimaryScoreLabel = userScore.customActive ? "사용자 기준 점수" : "화면 종합";
  const currentSortDisplayLabel = sortBy === "user_score" ? "사용자 기준 점수" : formatSortLabel(sortBy);
  const activeMainWeights = userScore.customActive ? userScore.mainWeights : baselineWeights;
  const activeQualityWeights = userScore.customActive ? userScore.qualityWeights : baselineQualityWeights;
  const includeUserScore = userScore.customActive;
  const sortKeyOptions = useMemo(() => [...PRIMARY_SORT_KEYS, ...(includeUserScore ? ["user_score"] : []), "anomaly_risk_score"] as SortKey[], [includeUserScore]);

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
    setActiveWorkbenchTab(routeState.activeWorkbenchTab);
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
      activeWorkbenchTab,
    });
    const nextSearch = nextParams.toString();
    if (nextSearch === searchParams.toString()) {
      lastSyncedSearchRef.current = nextSearch;
      return;
    }
    lastSyncedSearchRef.current = nextSearch;
    setSearchParams(nextParams, { replace: true });
  }, [
    activeWorkbenchTab,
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
    writeSharedUserScoreState(userScore);
  }, [userScore]);

  useEffect(() => {
    writeSharedRsScoreSettings(rsSettings);
  }, [rsSettings]);

  useEffect(() => {
    if (!parameterDefaults || typeof window === "undefined") return;
    const nextProfileVersion = [
      parameterDefaults.profile_id,
      parameterDefaults.config_fingerprint,
      parameterDefaults.selection.effective_profile_id,
      parameterDefaults.selection.status,
    ].join(":");
    if (parameterProfileVersion === nextProfileVersion) return;

    const storedProfileVersion = window.localStorage.getItem(SCANNER_PARAMETER_PROFILE_STORAGE_KEY);
    if (storedProfileVersion !== nextProfileVersion) {
      setUserScore((previous) => ({
        ...createDefaultUserScoreState(baselineWeights, baselineQualityWeights),
        panelOpen: previous.panelOpen,
      }));
      setAnomalySettings(readAnomalySimulationSettings(baselineAnomalySettings, anomalyProfileFingerprint));
      setRsSettings((previous) => ({
        ...baselineRsSettings,
        panelOpen: previous.panelOpen,
      }));
    } else {
      setAnomalySettings(readAnomalySimulationSettings(baselineAnomalySettings, anomalyProfileFingerprint));
    }
    window.localStorage.setItem(SCANNER_PARAMETER_PROFILE_STORAGE_KEY, nextProfileVersion);
    setParameterProfileVersion(nextProfileVersion);
  }, [
    anomalyProfileFingerprint,
    baselineAnomalySettings,
    baselineQualityWeights,
    baselineRsSettings,
    baselineWeights,
    parameterDefaults,
    parameterProfileVersion,
  ]);

  useEffect(() => {
    if (typeof window === "undefined" || !parameterProfileVersion) return;
    writeAnomalySimulationSettings(anomalySettings, anomalyProfileFingerprint);
  }, [anomalyProfileFingerprint, anomalySettings, parameterProfileVersion]);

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
        if (!metricRules.every((rule) => evaluateNumericRule(row, rule, { rsScoreByCode: rsDisplayScoreByCode, totalScoreByCode: displayTotalScoreByCode }))) return false;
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
        if (sortBy === "anomaly_risk_score") {
          const leftRisk = anomalyRiskScoreByCode.get(left.code);
          const rightRisk = anomalyRiskScoreByCode.get(right.code);
          if (leftRisk == null && rightRisk == null) return left.code.localeCompare(right.code);
          if (leftRisk == null) return 1;
          if (rightRisk == null) return -1;
          const delta = rightRisk - leftRisk;
          const directedDelta = sortDirection === "asc" ? -delta : delta;
          return directedDelta || left.code.localeCompare(right.code);
        }
        const rightValue =
          sortBy === "rs_score"
            ? rsDisplayScoreByCode.get(right.code) ?? SORT_ACCESSORS.rs_score(right)
            : sortBy === "total_score"
              ? displayTotalScoreByCode.get(right.code) ?? SORT_ACCESSORS.total_score(right)
              : (SORT_ACCESSORS[sortBy] ?? SORT_ACCESSORS.total_score)(right);
        const leftValue =
          sortBy === "rs_score"
            ? rsDisplayScoreByCode.get(left.code) ?? SORT_ACCESSORS.rs_score(left)
            : sortBy === "total_score"
              ? displayTotalScoreByCode.get(left.code) ?? SORT_ACCESSORS.total_score(left)
              : (SORT_ACCESSORS[sortBy] ?? SORT_ACCESSORS.total_score)(left);
        const delta = rightValue - leftValue;
        const directedDelta = sortDirection === "asc" ? -delta : delta;
        if (Number.isFinite(directedDelta) && directedDelta !== 0) return directedDelta;
        return left.code.localeCompare(right.code);
      });
  }, [anomalyRiskScoreByCode, compactQuery, deferredQuery, derivedScoreByCode, displayTotalScoreByCode, groupKey, metricRules, patternName, queryVariants, rows, rsDisplayScoreByCode, selectedChartConditions, sortBy, sortDirection]);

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
        rsSettings,
        userScore: userScore.customActive
          ? {
              preset: userScore.preset,
              mainWeights: userScore.mainWeights,
              qualityWeights: userScore.qualityWeights,
            }
          : "default",
      }),
    [deferredQuery, groupKey, metricRules, patternName, rsSettings, selectedChartConditions, sortBy, sortDirection, userScore.customActive, userScore.mainWeights, userScore.preset, userScore.qualityWeights],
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
  const activeHelpEntry = activeHelpTopic ? SCANNER_FILTER_HELP_TOPICS[activeHelpTopic] : null;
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
  const helpMenuStyle = helpMenu
    ? ({
        left: `${Math.max(12, Math.min(helpMenu.x, (typeof window !== "undefined" ? window.innerWidth : helpMenu.x) - 196))}px`,
        top: `${Math.max(12, Math.min(helpMenu.y, (typeof window !== "undefined" ? window.innerHeight : helpMenu.y) - 68))}px`,
      } as CSSProperties)
    : undefined;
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

  const resetUserScore = () => {
    setUserScore((prev) => ({ ...createDefaultUserScoreState(baselineWeights, baselineQualityWeights), panelOpen: prev.panelOpen }));
    setAnomalySettings(normalizeAnomalySimulationSettings(baselineAnomalySettings));
    setSortBy("total_score");
    setSortDirection("desc");
  };

  const resetRsSettings = () => {
    setRsSettings((prev) => ({ ...baselineRsSettings, panelOpen: prev.panelOpen }));
    setSortBy("total_score");
    setSortDirection("desc");
  };

  const updateRsSetting = (key: "gapWeight" | "similarityWeight", value: number) => {
    setRsSettings((prev) => ({
      ...prev,
      [key]: clampRsWeight(value),
    }));
    setSortBy("total_score");
    setSortDirection("desc");
  };

  const activatePreset = (preset: PublicUserScorePreset) => {
    if (preset === "default") {
      resetUserScore();
      return;
    }
    const presetConfig = USER_SCORE_PRESETS.find((item) => item.value === preset);
    setUserScore((prev) => ({
      ...prev,
      preset,
      customActive: true,
      mainWeights: presetConfig?.weights ?? prev.mainWeights,
    }));
    setSortBy("user_score");
    setSortDirection("desc");
  };

  const updateMainWeight = (key: keyof PublicUserScoreWeights, value: number) => {
    setUserScore((prev) => ({
      ...prev,
      preset: "custom",
      customActive: true,
      mainWeights: { ...(prev.customActive ? prev.mainWeights : activeMainWeights), [key]: clampScore(value) },
    }));
    setSortBy("user_score");
    setSortDirection("desc");
  };

  const updateQualityWeight = (key: keyof PublicQualityDetailWeights, value: number) => {
    setUserScore((prev) => ({
      ...prev,
      preset: "custom",
      customActive: true,
      qualityWeights: { ...(prev.customActive ? prev.qualityWeights : activeQualityWeights), [key]: clampScore(value) },
    }));
    setSortBy("user_score");
    setSortDirection("desc");
  };

  const openHelpContextMenu = (event: ReactMouseEvent<HTMLElement>, topicId: ScannerFilterHelpTopicId) => {
    event.preventDefault();
    setHelpMenu({ topicId, x: event.clientX, y: event.clientY });
  };

  const openHelpTopic = (topicId: ScannerFilterHelpTopicId) => {
    setActiveHelpTopic(topicId);
    setHelpMenu(null);
  };

  useEffect(() => {
    if (!helpMenu && !activeHelpTopic) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setHelpMenu(null);
      setActiveHelpTopic(null);
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [activeHelpTopic, helpMenu]);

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

  return (
    <div className="page-grid">
      <PageMeta
        title="종목검색 | K Stock"
        description="한국 주식 종목을 코드, 이름, 산업군, 차트 유형, 변동성 필터로 검색하고 공개 스냅샷 기준으로 비교합니다."
      />
      <Panel title="검색 결과" className="scanner-page-panel">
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
            <div className="inline-actions scan-route-shortcuts">
              <Link to="/simulation" className="soft-button">
                시뮬레이션
              </Link>
            </div>
          </div>
        </section>

        <details
          className={`scanner-topic-map${showAllIndustries ? " is-expanded" : ""}`}
          open={isQuickExploreOpen}
          onToggle={(event) => setIsQuickExploreOpen(event.currentTarget.open)}
        >
          <summary className="scanner-topic-heading">
            <strong>빠른 탐색</strong>
            <span className="scanner-topic-disclosure">{isQuickExploreOpen ? "접기" : "펼치기"}</span>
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
          <div className="scanner-workbench-tabs" role="tablist" aria-label="필터와 점수 기준">
            <button type="button" role="tab" aria-selected={activeWorkbenchTab === "filters"} className={activeWorkbenchTab === "filters" ? "is-active" : ""} onClick={() => setActiveWorkbenchTab("filters")}>
              필터
            </button>
            <button type="button" role="tab" aria-selected={activeWorkbenchTab === "score"} className={activeWorkbenchTab === "score" ? "is-active" : ""} onClick={() => setActiveWorkbenchTab("score")}>
              점수
            </button>
          </div>

          {activeWorkbenchTab === "filters" ? (
            <div className="scanner-workbench-panel">
              <section className="scanner-condition-filter" aria-label="차트 유형">
                <div className="scanner-help-target scanner-condition-filter-head" onContextMenu={(event) => openHelpContextMenu(event, "pattern")}>
                  <strong>차트 유형</strong>
                </div>
                <div className="scanner-condition-buttons">
                  <button type="button" className={!patternName ? "is-active" : ""} onClick={() => setPatternName("")}>
                    전체
                  </button>
                  {chartTypeOptions.map((pattern) => {
                    const active = patternName === pattern;
                    return (
                      <button key={pattern} type="button" className={active ? "is-active" : ""} onClick={() => setPatternName((prev) => (prev === pattern ? "" : pattern))}>
                        {formatPatternLabel(pattern)}
                      </button>
                    );
                  })}
                </div>
              </section>

              <section className="scanner-condition-filter" aria-label="보조 조건">
                <div className="scanner-help-target scanner-condition-filter-head" onContextMenu={(event) => openHelpContextMenu(event, "condition")}>
                  <strong>보조 조건</strong>
                </div>
                <div className="scanner-condition-buttons">
                  {chartConditionOptions.map((condition) => {
                    const active = selectedChartConditions.includes(condition);
                    return (
                      <button
                        key={condition}
                        type="button"
                        className={active ? "is-active" : ""}
                        onClick={() =>
                          setSelectedChartConditions((prev) =>
                            prev.includes(condition) ? prev.filter((item) => item !== condition) : [...prev, condition],
                          )
                        }
                      >
                        {formatPublicChartCondition(condition)}
                      </button>
                    );
                  })}
                </div>
              </section>

              <section className="scanner-condition-filter" aria-label="수치 조건">
                <div className="scanner-help-target scanner-condition-filter-head" onContextMenu={(event) => openHelpContextMenu(event, "metric")}>
                  <strong>수치 조건</strong>
                </div>
                <div className="scanner-rule-builder">
                  <label className="field-block">
                    <span>항목</span>
                    <select value={metricDraft.field} onChange={(event) => setMetricDraft((prev) => ({ ...prev, field: event.target.value as NumericField }))}>
                      {NUMERIC_FIELD_OPTIONS.map((item) => (
                        <option key={item.value} value={item.value}>
                          {item.label}
                        </option>
                      ))}
                    </select>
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
                    <span>값</span>
                    <input type="number" step="0.1" value={metricDraft.value} onChange={(event) => setMetricDraft((prev) => ({ ...prev, value: Number(event.target.value || 0) }))} />
                  </label>
                  <button type="button" className="scanner-rule-apply" onClick={() => setMetricRules((prev) => [...prev, metricDraft])}>
                    추가
                  </button>
                </div>
              </section>
            </div>
          ) : (
            <div className="scanner-workbench-panel scanner-score-panel">
              <section className="scanner-user-score-panel">
                <div className="scanner-user-score-body">
                  <div className="scanner-score-header">
                    <strong>리더 추종 산식</strong>
                    <span>{`리더 격차 ${Math.round(rsSettings.gapWeight)} / 일간수익률 상관 ${Math.round(rsSettings.similarityWeight)}`}</span>
                  </div>
                  <div className="scanner-user-score-copy">
                    <p>시장 대비 강도가 아니라 리더 대비 20일 수익률 격차와 일간수익률 상관을 사용합니다.</p>
                    <span>이 설정은 /rs 화면과 공유됩니다.</span>
                  </div>
                  <div className="scanner-slider-group">
                    {([
                      ["gapWeight", "갭", rsSettings.gapWeight, 0, 100, 1],
                      ["similarityWeight", "리더 일간수익률 상관", rsSettings.similarityWeight, 0, 100, 1],
                    ] as Array<["gapWeight" | "similarityWeight", string, number, number, number, number]>).map(([key, label, value, min, max, step]) => (
                      <label key={key} className="scanner-slider-row">
                        <div>
                          <strong>{label}</strong>
                          <span>{`${Math.round(value)}%`}</span>
                        </div>
                        <input type="range" min={min} max={max} step={step} value={value} onChange={(event) => updateRsSetting(key, Number(event.target.value || 0))} />
                      </label>
                    ))}
                  </div>
                  <div className="scanner-user-score-actions">
                    <button type="button" className="scanner-user-score-reset" onClick={resetRsSettings}>
                      초기화
                    </button>
                    <span>{`${parameterProfileLabel}: 리더 격차 ${Math.round(baselineRsSettings.gapWeight)}%, 일간수익률 상관 ${Math.round(baselineRsSettings.similarityWeight)}%`}</span>
                  </div>
                </div>
              </section>
              <section className="scanner-user-score-panel">
                <div className="scanner-user-score-body">
                  <div className="scanner-help-target scanner-score-header" onContextMenu={(event) => openHelpContextMenu(event, "score")}>
                    <strong>점수 기준</strong>
                    <span>{`${currentSortDisplayLabel} · ${sortDirection === "desc" ? "높은 순" : "낮은 순"}`}</span>
                  </div>
                  <div className="scanner-user-score-copy">
                    <p>{userScore.customActive ? "사용자 기준 점수 순서로 다시 보고 있습니다." : "기본 점수 순서를 그대로 보고 있습니다."}</p>
                    <span>{`${parameterProfileLabel} · 현재 기준: ${currentPrimaryScoreLabel}`}</span>
                  </div>
                  <div className="scanner-preset-row" aria-label="사용자 기준 프리셋">
                    {USER_SCORE_PRESETS.map((preset) => {
                      const active = userScore.customActive ? userScore.preset === preset.value : preset.value === "default";
                      return (
                        <button key={preset.value} type="button" className={active ? "is-active" : ""} onClick={() => activatePreset(preset.value)}>
                          {preset.label}
                        </button>
                      );
                    })}
                  </div>
                  <div className="scanner-slider-group">
                    {([
                      ["rs", "RS", activeMainWeights.rs],
                      ["chart", "차트", activeMainWeights.chart],
                      ["quality", "품질", activeMainWeights.quality],
                    ] as Array<[keyof PublicUserScoreWeights, string, number]>).map(([key, label, value]) => (
                      <label key={key} className="scanner-slider-row">
                        <div>
                          <strong>{label}</strong>
                          <span>{`${Math.round(value)}%`}</span>
                        </div>
                        <input type="range" min="0" max="100" step="1" value={Math.round(value)} onChange={(event) => updateMainWeight(key, Number(event.target.value || 0))} />
                      </label>
                    ))}
                  </div>
                  <div className="scanner-slider-group">
                    <label className="scanner-slider-row">
                      <div>
                        <strong>공매도·대차 최대 감점</strong>
                        <span>{`${formatNumber(anomalyMaxPenalty, 1)}점`}</span>
                      </div>
                      <input
                        type="range"
                        min="0"
                        max="10"
                        step="1"
                        value={anomalyMaxPenalty}
                        aria-label="공매도·대차 최대 감점"
                        aria-valuetext={`${formatNumber(anomalyMaxPenalty, 1)}점`}
                        onChange={(event) => setAnomalySettings((previous) => normalizeAnomalySimulationSettings({
                          ...previous,
                          maxPenalty: Number(event.target.value || 0),
                        }))}
                      />
                    </label>
                  </div>
                  <p className="scanner-user-score-copy">연구 화면 계산에만 적용되며 실매매 설정은 바뀌지 않습니다.</p>
                  <details className="scanner-quality-detail" open={userScore.qualityDetailOpen} onToggle={(event) => setUserScore((prev) => ({ ...prev, qualityDetailOpen: (event.currentTarget as HTMLDetailsElement).open }))}>
                    <summary>품질 세부 기준</summary>
                    <div className="scanner-slider-group is-compact">
                      {([
                        ["atr", "14일 ATR(종가 대비, %)", activeQualityWeights.atr],
                        ["gap20", "20일선 이격", activeQualityWeights.gap20],
                        ["gap60", "60일선 이격", activeQualityWeights.gap60],
                        ["vol_ratio", "거래량 비율", activeQualityWeights.vol_ratio],
                      ] as Array<[keyof PublicQualityDetailWeights, string, number]>).map(([key, label, value]) => (
                        <label key={key} className="scanner-slider-row">
                          <div>
                            <strong>{label}</strong>
                            <span>{`${Math.round(value)}%`}</span>
                          </div>
                          <input type="range" min="0" max="100" step="1" value={Math.round(value)} onChange={(event) => updateQualityWeight(key, Number(event.target.value || 0))} />
                        </label>
                      ))}
                    </div>
                  </details>
                  <div className="scanner-user-score-actions">
                    <button type="button" className="scanner-user-score-reset" onClick={resetUserScore}>
                      초기화
                    </button>
                    <span>이 비중은 종목검색 화면의 사용자 기준 점수에만 적용됩니다.</span>
                  </div>
                </div>
              </section>
            </div>
          )}
        </details>

        {helpMenu ? (
          <div className="scanner-help-context-shell">
            <button type="button" className="scanner-help-context-backdrop" aria-label="도움말 메뉴 닫기" onClick={() => setHelpMenu(null)} />
            <div className="scanner-help-context-menu" style={helpMenuStyle}>
              <button type="button" onClick={() => openHelpTopic(helpMenu.topicId)}>
                {SCANNER_FILTER_HELP_MENU_LABEL}
              </button>
            </div>
          </div>
        ) : null}

        {activeHelpEntry ? (
          <div className="scanner-help-dialog-shell" role="presentation">
            <button type="button" className="scanner-help-dialog-backdrop" aria-label="도움말 닫기" onClick={() => setActiveHelpTopic(null)} />
            <div className="scanner-help-dialog" role="dialog" aria-modal="true" aria-labelledby={`scanner-help-title-${activeHelpEntry.id}`}>
              <div className="scanner-help-dialog-head">
                <div>
                  <span>도움말</span>
                  <h3 id={`scanner-help-title-${activeHelpEntry.id}`}>{activeHelpEntry.title}</h3>
                </div>
                <button type="button" className="scanner-user-score-reset" onClick={() => setActiveHelpTopic(null)}>
                  닫기
                </button>
              </div>
              <div className="scanner-help-dialog-body">
                <p>{activeHelpEntry.summary}</p>
                <div>
                  <strong>이렇게 씁니다</strong>
                  <ul>
                    {activeHelpEntry.quickTips.map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                </div>
                <div>
                  <strong>주의할 점</strong>
                  <ul>
                    {activeHelpEntry.watchouts.map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                </div>
              </div>
              <div className="scanner-help-dialog-foot">
                <Link to={`/methodology?filter=${activeHelpEntry.methodologyFilter}`} onClick={() => setActiveHelpTopic(null)}>
                  매뉴얼에서 이어보기
                </Link>
              </div>
            </div>
          </div>
        ) : null}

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

        <ScannerPublicOverview
          rows={visibleRows}
          snapshotMeta={snapshotMeta}
          showStateColumn={false}
          contextLabel={snapshotQuery.isLoading ? "불러오는 중" : "검색 자료"}
          showSnapshotStrip
          tableClassName="data-table scanner-data-table"
          tableShellClassName="scanner-data-table-shell"
          tableStyle={scannerTableStyle}
          onNameColumnResizeStart={handleNameColumnResizeStart}
          renderTotalHeader={renderSortHeader(userScore.customActive ? "user_score" : "total_score", userScore.customActive ? "사용자" : "종합")}
          renderPatternHeader={renderSortHeader("pattern_score", "차트")}
          renderCodeCell={(row) => <Link to={`/stocks/${row.code}`} state={{ from: stockDetailReturnLocation }}>{row.code}</Link>}
          renderNameCell={(row) => (
            <div className="cell-stack">
              <Link to={`/stocks/${row.code}`} state={{ from: stockDetailReturnLocation }}>{row.name || row.code}</Link>
              <span className="cell-subtle">{formatRowCategoryLabel(row)}</span>
            </div>
          )}
          renderTotalCell={(row) => {
            const finalScore = userScore.customActive
              ? derivedScoreByCode.get(row.code)
              : displayTotalScoreByCode.get(row.code);
            const riskScore = anomalyRiskScoreByCode.get(row.code);
            const appliedDeduction = anomalyRiskPenalty(riskScore, anomalySettings);
            const baseRecommendationScore = finalScore != null
              ? finalScore + appliedDeduction
              : null;
            const normalizedMainWeights = normalizeWeightMap(activeMainWeights);
            const rsScore = rsDisplayScoreByCode.get(row.code);
            const qualityScore = userScore.customActive
              ? computeUserQualityScore(row, activeQualityWeights)
              : row.quality_score;
            const secondaryMetrics = userScore.customActive
              ? formatMetricParts([
                  { label: "화면 종합", value: displayTotalScoreByCode.get(row.code) },
                  { label: "RS", value: rsDisplayScoreByCode.get(row.code) },
                ])
              : formatMetricParts([
                  { label: "RS", value: rsDisplayScoreByCode.get(row.code) },
                  { label: "안정성", value: row.quality_score },
                ]);
            return (
              <ScannerHoverHint
                label={`${currentPrimaryScoreLabel} 점수 상세`}
                detail={(
                  <ScannerScoreDetail
                    title={`${currentPrimaryScoreLabel} ${formatNumber(finalScore, 1)}`}
                    rows={[
                      { label: "RS", value: weightedScoreDetail(rsScore, normalizedMainWeights.rs) },
                      { label: "차트", value: weightedScoreDetail(row.pattern_score, normalizedMainWeights.chart) },
                      { label: "안정성", value: weightedScoreDetail(qualityScore, normalizedMainWeights.quality) },
                      { label: "공매도·대차", value: `-${formatNumber(appliedDeduction, 1)}점` },
                    ]}
                    footer={baseRecommendationScore != null
                      ? `기본 ${formatNumber(baseRecommendationScore, 1)} - 감점 ${formatNumber(appliedDeduction, 1)} = 최종 ${formatNumber(finalScore, 1)}`
                      : undefined}
                  />
                )}
              >
                <div className="cell-stack">
                  <strong className="table-emphasis">
                    {userScore.customActive
                      ? `사용자 기준 ${formatNumber(finalScore, 1)}`
                      : `${currentPrimaryScoreLabel} ${formatNumber(finalScore, 1)}`}
                  </strong>
                {secondaryMetrics ? <span className="cell-subtle scanner-single-line">{secondaryMetrics}</span> : null}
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
                label="차트 점수 상세"
                detail={(
                  <ScannerScoreDetail
                    title={formatPatternLabel(primaryChartState(row))}
                    rows={[
                      { label: "유형점수", value: `${formatNumber(row.pattern_score, 1)}점` },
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
                <span>{formatRowCategoryLabel(row)}</span>
                <strong>{formatPatternLabel(primaryChartState(row))}</strong>
                {primaryReason ? <small>{primaryReason}</small> : null}
              </>
            );
          }}
          renderMobileBadge={(row) => {
            const riskScore = anomalyRiskScoreByCode.get(row.code);
            const appliedDeduction = anomalyRiskPenalty(riskScore, anomalySettings);
            return (
              <>
                <StatusBadge tone="info">{mobileSignalLabel(row.signal_state)}</StatusBadge>
                <StatusBadge tone={anomalyRiskTone(riskScore)}>
                  {riskScore == null
                    ? "공매도 — · 미관측"
                    : `공매도 ${formatNumber(riskScore, 1)}/100 · -${formatNumber(appliedDeduction, 1)}점`}
                </StatusBadge>
              </>
            );
          }}
          renderMobilePrimaryMetric={(row) =>
            userScore.customActive
              ? `사용자 ${formatNumber(derivedScoreByCode.get(row.code), 1)}`
              : `종합 ${formatNumber(displayTotalScoreByCode.get(row.code), 1)}`
          }
          renderMobileSecondaryMetric={(row) =>
            formatMetricParts([
              { label: "RS", value: rsDisplayScoreByCode.get(row.code) },
              { label: "안정성", value: userScore.customActive ? computeUserQualityScore(row, activeQualityWeights) : row.quality_score },
            ])
          }
          renderMobileExplanation={(row) => {
            const finalScore = userScore.customActive
              ? derivedScoreByCode.get(row.code)
              : displayTotalScoreByCode.get(row.code);
            const riskScore = anomalyRiskScoreByCode.get(row.code);
            const appliedDeduction = anomalyRiskPenalty(riskScore, anomalySettings);
            const baseRecommendationScore = finalScore != null
              ? finalScore + appliedDeduction
              : null;
            const normalizedMainWeights = normalizeWeightMap(activeMainWeights);
            const rsScore = rsDisplayScoreByCode.get(row.code);
            const qualityScore = userScore.customActive
              ? computeUserQualityScore(row, activeQualityWeights)
              : row.quality_score;
            const chartConditions = chartConditionsForRow(row).slice(0, 3).map(formatPublicChartCondition).filter(Boolean).join(" · ");
            return (
              <>
                <ScannerScoreDetail
                  title={`종합 ${formatNumber(finalScore, 1)}`}
                  rows={[
                    { label: "RS", value: weightedScoreDetail(rsScore, normalizedMainWeights.rs) },
                    { label: "차트", value: weightedScoreDetail(row.pattern_score, normalizedMainWeights.chart) },
                    { label: "안정성", value: weightedScoreDetail(qualityScore, normalizedMainWeights.quality) },
                    { label: "공매도·대차", value: `-${formatNumber(appliedDeduction, 1)}점` },
                  ]}
                  footer={baseRecommendationScore != null
                    ? `기본 ${formatNumber(baseRecommendationScore, 1)} - 감점 ${formatNumber(appliedDeduction, 1)} = 최종 ${formatNumber(finalScore, 1)}`
                    : undefined}
                />
                <ScannerScoreDetail
                  title={formatPatternLabel(primaryChartState(row))}
                  rows={[
                    { label: "유형점수", value: `${formatNumber(row.pattern_score, 1)}점` },
                    { label: "20일선 거리", value: typeof row.gap20 === "number" && Number.isFinite(row.gap20) ? `${formatNumber(row.gap20, 2)}%` : "미관측" },
                    { label: "조건", value: chartConditions || "해당 없음" },
                  ]}
                />
                <ScannerScoreDetail
                  title={`안정성 ${formatNumber(qualityScore, 1)}`}
                  rows={qualityDetailRows(row, activeQualityWeights)}
                  footer={`가중 합산 ${formatNumber(qualityScore, 1)}점`}
                />
              </>
            );
          }}
          mobilePrimaryLabel={userScore.customActive ? "사용자 점수" : "종합"}
          renderMobileDetailHref={(row) => `/stocks/${row.code}`}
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
              header: renderSortHeader("rs_score", "리더 추종"),
              dataLabel: "리더 추종",
              renderCell: (row) => (
                <div className="cell-stack">
                  <strong>{formatNumber(rsDisplayScoreByCode.get(row.code), 1)}</strong>
                  <span className="cell-subtle">20일 격차+일간 상관</span>
                </div>
              ),
            },
            {
              header: renderSortHeader("anomaly_risk_score", "수급 관찰"),
              dataLabel: "공매도·대차 관찰점수",
              renderCell: (row) => {
                const riskScore = anomalyRiskScoreByCode.get(row.code);
                if (riskScore == null) {
                  return (
                    <div className="cell-stack">
                      <strong>—</strong>
                      <span className="cell-subtle">미관측</span>
                    </div>
                  );
                }
                return (
                  <div className="cell-stack">
                    <strong>{`${formatNumber(riskScore, 1)}/100`}</strong>
                    <span className="cell-subtle">{`-${formatNumber(anomalyRiskPenalty(riskScore, anomalySettings), 1)}점`}</span>
                  </div>
                );
              },
            },
            {
              header: renderSortHeader("quality_score", "안정성/과열"),
              dataLabel: "안정성/과열",
              renderCell: (row) => {
                const qualityScore = userScore.customActive
                  ? computeUserQualityScore(row, activeQualityWeights)
                  : row.quality_score;
                const stabilityMetrics = formatMetricParts([
                  { label: "14일 ATR(%)", value: row.atr, digits: 2 },
                  { label: "거래량", value: row.vol_ratio, digits: 2 },
                ]);
                return (
                  <ScannerHoverHint
                    label="안정성 점수 상세"
                    detail={(
                      <ScannerScoreDetail
                        title={`안정성 ${formatNumber(qualityScore, 1)}`}
                        rows={qualityDetailRows(row, activeQualityWeights)}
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
