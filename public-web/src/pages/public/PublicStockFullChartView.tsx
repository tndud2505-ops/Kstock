import { ComparisonEvidenceDetails } from "../../features/chartPatterns/ComparisonEvidenceDetails";
import { comparisonStateLabel } from "../../features/chartPatterns/comparisonScoreView";
import { CHART_SCORE_HELP, TREND_SCORE_HELP, CHART_STAGE_HELP, CHART_DATA_HELP } from "@shared/utils/publicChartScoreHelp";
import { comparisonSummary } from "../../features/chartPatterns/comparisonPresentation";
import { useQuery } from "@tanstack/react-query";
import { fetchScannerSnapshot, PUBLIC_SCAN_SNAPSHOT_QUERY_KEY } from "../../api/signalsApi";
import { factsMatchRow } from "../../features/chartPatterns/publishedAnalysis";
import { buildRecommendationEvidence, groupRecommendationSearchEvidence } from "../../features/chartPatterns/recommendationEvidence";
import { useEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent as ReactKeyboardEvent, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import { normalizePublicStockDetail } from "@shared/adapters/publicReadModels";
import { StockIndustryPerformance } from "@shared/components/StockIndustryPerformance";
import { StockPriceChart } from "@shared/components/StockPriceChart";
import type { PublicAnomalySummary } from "@shared/types/publicAnomaly";
import type { PublicStockChart, PublicStockCandle, PublicStockDisclosurePayload, PublicStockDetail, PublicStockIndustryPerformance } from "@shared/types/publicStocks";
import { formatInteger, formatNumber } from "@shared/utils/formatters";
import { hasReadablePublicCandidateScoreModel } from "@shared/utils/dailyLeadLagScore";
import {
  computePublicAnomalyPenaltyMetrics,
} from "@shared/utils/anomalySimulationSettings";
import { PUBLIC_PARAMETER_SETTINGS_EVENT, effectivePublicScore, readPublicParameterSettings, type PublicParameterSettings } from "@shared/utils/publicParameterSettings";
import { DART_DISCLOSURE_SEARCH_URL, disclosureDateKey, formatDisclosureDate, officialDisclosureUrl } from "@shared/utils/publicDisclosures";
import { PublicInfoHint } from "@shared/components/PublicInfoHint";
import { PanelDisplayOptions, usePanelDisplayOptions } from "../../features/chartPatterns/PanelDisplayOptions";
import { KakaoAdFitChartBanner } from "../../app/KakaoAdFitChartBanner";
import type { ScannerMatchContext } from "./scannerMatchContext";
import { DEFAULT_PATTERN_OPTIONS, availablePatternMatches, readPatternOptions, displayPatternDate, PATTERN_LABELS, patternStageLabel, type PatternOptions } from "../../features/chartPatterns/patternPresentation";
import { usePublishedPatternDetail } from "../../features/chartPatterns/usePublishedPatternDetail";
import { ChartAnalysisPanel } from "../../features/chartPatterns/ChartAnalysisPanel";
import { PATTERN_EXPLANATIONS } from "../../features/chartPatterns/patternExplanations";
import { observedPatternOverlay, patternEvidence } from "../../features/chartPatterns/patternOverlay";
import { ChartCharacteristics } from "../../features/chartPatterns/ChartCharacteristics";
import { buildSearchChartEvidence, hasPriceGeometry, type SearchChartEvidence } from "../../features/chartPatterns/searchChartEvidence";
import { SearchResultsPanel } from "../../features/chartPatterns/SearchResultsPanel";
import { remainingSearchConditions } from "../../features/chartPatterns/searchConditionSummary";
import { NUMERIC_FIELD_CONFIG } from "../../features/chartPatterns/searchConditionDefinitions";

const MIN_RENDERABLE_CANDLES = 20;
const DEFAULT_INFO_RAIL_WIDTH = 384;
const MIN_INFO_RAIL_WIDTH = 320;
const MAX_INFO_RAIL_WIDTH = 576;
const INFO_RAIL_WIDTH_STEP = 16;

type InfoRailResizeSession = {
  pointerId: number;
  startX: number;
  startWidth: number;
};


function numberValue(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function displayNumber(value: unknown, digits = 1, suffix = "") {
  const numeric = numberValue(value);
  return numeric === null ? "미관측" : `${formatNumber(numeric, digits)}${suffix}`;
}

function displayPrice(value: unknown) {
  const numeric = numberValue(value);
  return numeric === null ? "미관측" : `${formatNumber(numeric, 0)}원`;
}

function displayWon(value: unknown) {
  const numeric = numberValue(value);
  return numeric === null ? "미관측" : `${formatInteger(numeric)}원`;
}

function displayMultiple(value: unknown) {
  const numeric = numberValue(value);
  return numeric === null ? "미관측" : `${formatNumber(numeric, 2)}배`;
}

function displayDate(value: string | null | undefined) {
  if (!value) return "기준일 미관측";
  if (/^\d{8}$/.test(value)) return `${value.slice(0, 4)}.${value.slice(4, 6)}.${value.slice(6, 8)}`;
  return value;
}

function displaySignedPercent(value: unknown) {
  const numeric = numberValue(value);
  if (numeric === null) return "미관측";
  return `${numeric > 0 ? "+" : ""}${formatNumber(numeric, 2)}%`;
}

function labelForSignalState(value: string | null | undefined) {
  const labels: Record<string, string> = {
    BULLISH_CANDIDATE: "상승 신호 우세",
    NEUTRAL: "관망",
    BEARISH_WATCH: "하락 주의",
    BREAKDOWN: "지지 이탈",
    READ_ONLY: "읽기 전용",
  };
  return value ? labels[value] || value.replace(/_/g, " ") : "상태 미분류";
}

function scoreTone(value: number | null) {
  if (value === null) return "is-muted";
  if (value >= 70) return "is-positive";
  if (value < 50) return "is-warning";
  return "is-neutral";
}

function completeCandles(chart: PublicStockChart | null | undefined) {
  return (chart?.candles || []).filter((candle) => numberValue(candle.close) !== null);
}

function closeMovePct(candles: PublicStockCandle[]) {
  const latest = candles[candles.length - 1];
  const previous = candles[candles.length - 2];
  const close = numberValue(latest?.close);
  const previousClose = numberValue(previous?.close);
  if (close === null || previousClose === null || previousClose === 0) return null;
  return ((close - previousClose) / previousClose) * 100;
}

function pickForeignAverage(chart: PublicStockChart | null | undefined) {
  if (chart?.foreign_avg_source !== "scan_snapshot" || chart?.foreign_avg_method !== "gross_foreign_buy_vwap_v1") return null;
  if (!chart.foreign_avg || typeof chart.foreign_avg !== "object" || Array.isArray(chart.foreign_avg)) return null;
  for (const key of ["20d", "40d", "5d", "60d", "120d"]) {
    const value = numberValue(chart.foreign_avg[key]);
    if (value !== null && value > 0) return { key, value };
  }
  return null;
}

function foreignAverageLabel(key: string) {
  const days = key.replace("d", "일");
  return `외국인 ${days} 매수 평균가`;
}

function RailRows({
  rows,
}: {
  rows: Array<{ key?: string; label: ReactNode; value: ReactNode; muted?: boolean }>;
}) {
  return (
    <dl className="stock-full-chart-rows">
      {rows.map((row, index) => (
        <div key={row.key || index}>
          <dt>{row.label}</dt>
          <dd className={row.muted ? "is-muted" : undefined}>{row.value}</dd>
        </div>
      ))}
    </dl>
  );
}

function helpLabel(label: string, detail: ReactNode) {
  return (
    <PublicInfoHint label={label} detail={detail} focusable={false}>
      <span className="stock-full-chart-help-label">
        <span>{label}</span>
        <button
          type="button"
          className="stock-full-chart-help-mark"
          data-public-info-trigger="true"
          aria-label={`${label} 도움말`}
        >?</button>
      </span>
    </PublicInfoHint>
  );
}

function metricHelp(meaning: string, formula: string, example: string, caution?: string) {
  return (
    <>
      <p><strong>뜻</strong>{` ${meaning}`}</p>
      <p><strong>계산식</strong>{` ${formula}`}</p>
      <p><strong>예시</strong>{` ${example}`}</p>
      {caution ? <p><strong>해석 제한</strong>{` ${caution}`}</p> : null}
    </>
  );
}

const RAIL_HELP = {
  leader: (
    <>
      <p><strong>뜻</strong> 같은 업종 안에서 먼저 움직인 종목과 뒤따라 반응한 종목의 일봉 관계를 0~100점으로 비교합니다.</p>
      <p><strong>계산식</strong> 업종조정 수익률 = 종목 일별 수익률 - 같은 업종의 일별 중간 수익률</p>
      <p>시차는 1~5거래일 중 양의 상관이 가장 큰 값이며 동률이면 더 짧은 시차를 선택합니다.</p>
      <p>선행점수 = 현재 강도 × 50% + 과거 선행관계 × 50%</p>
      <p>후행점수 = 과거 관계 × 70% + 현재 반응 × 30%</p>
      <p>관계점수 = 유효한 선행점수와 후행점수 중 큰 값</p>
      <p><strong>예시</strong> 선행 64점, 후행 82점이면 관계점수는 82점입니다.</p>
      <p><strong>해석 제한</strong> 두 점수를 더하지 않으며 실시간 신호나 상승 확률이 아닙니다.</p>
    </>
  ),
  stability: "14일 ATR과 5일/20일 평균 거래량 비율을 반영한 점수입니다. 거래량 비율은 1.2배에 가까울수록 높게 평가합니다.",
  shortLoanPenalty: "공매도 거래량·거래대금과 대차잔고 흐름을 KSTOCK 기준으로 환산한 방어적 감점입니다. 매도 신호가 아닙니다.",
  gap20: NUMERIC_FIELD_CONFIG.gap20.detail,
  gap60: NUMERIC_FIELD_CONFIG.gap60.detail,
  atr14: NUMERIC_FIELD_CONFIG.atr.detail,
  volumeRatio: NUMERIC_FIELD_CONFIG.vol_ratio.detail,
  open: "선택된 최신 일봉의 시가입니다. 배당을 포함한 총수익률 값이 아닙니다.",
  highLow: "선택된 최신 일봉의 장중 고가와 저가입니다.",
  volume: "선택된 최신 일봉의 거래량입니다. 미관측 값은 0으로 바꾸지 않습니다.",
  boxUpper: "검색에 사용한 최근 40거래일 고가의 82백분위 기준선입니다. 박스 성립 조건을 충족한 경우만 표시합니다.",
  boxLower: "검색에 사용한 최근 40거래일 저가의 18백분위 기준선입니다. 박스 성립 조건을 충족한 경우만 표시합니다.",
  foreignAverage: "외국인 기간 총매수대금 ÷ 기간 총매수수량입니다. 실제 보유 평단가가 아닙니다.",
  riskScore: metricHelp(
    "공매도 거래량·거래대금 흐름과 대차잔고 변화를 0~100으로 환산한 KSTOCK 내부 비교점수입니다.",
    "공매도 근거점수 × 85% + 대차 근거점수 × 15%",
    "공매도 근거 40점, 대차 근거 20점이면 40×0.85 + 20×0.15 = 37점입니다.",
    "하락 확률이나 매도 신호가 아니며 실제 주문에 적용하지 않습니다.",
  ),
  recommendationPenalty: metricHelp(
    "위험점수를 종합 비교점수에서 실제로 얼마나 차감할지 보여줍니다.",
    "위험점수 ÷ 100 × 설정된 최대 감점",
    "위험점수 67.2, 최대 감점 10점이면 67.2÷100×10 = 6.72점 감점입니다.",
    "최대 감점이 0점이면 위험점수는 계산해도 화면에는 0.0점으로 표시됩니다.",
  ),
  shortTradeRatio: metricHelp(
    "기준일 전체 체결수량 중 공매도로 체결된 수량의 비율입니다.",
    "기준일 공매도 체결수량 ÷ 기준일 전체 거래량 × 100",
    "전체 10,000주 중 공매도 5,000주면 5,000÷10,000×100 = 50%입니다.",
    "남아 있는 공매도 포지션 비율이 아닙니다.",
  ),
  shortTradeRatio5d: metricHelp(
    "최근 5개 관측일에서 매일 계산한 공매도 거래량 비중의 산술평균입니다.",
    "최근 5일의 일별 공매도 비중 합계 ÷ 5",
    "일별 비중 합계가 50%면 50÷5 = 10%입니다.",
    "5일 공매도 총수량 ÷ 5일 전체 거래량으로 계산한 통합비율과는 다릅니다.",
  ),
  shortTradeRatio20d: metricHelp(
    "최근 20개 관측일에서 매일 계산한 공매도 거래량 비중의 산술평균입니다.",
    "최근 20일의 일별 공매도 비중 합계 ÷ 20",
    "일별 비중 합계가 200%면 200÷20 = 10%입니다.",
    "20개 관측일이 부족하면 미관측으로 남깁니다.",
  ),
  shortTradeValue: metricHelp(
    "기준일 공매도로 체결된 모든 거래의 원화 금액 합계입니다.",
    "각 공매도 체결수량 × 체결가격의 합계",
    "10,000주가 모두 20,000원에 체결됐다면 10,000×20,000 = 2억원입니다.",
    "남아 있는 공매도 잔고 금액이 아닙니다.",
  ),
  shortTradeValueRatio: metricHelp(
    "기준일 전체 거래대금 중 공매도 거래대금이 차지한 비율입니다.",
    "기준일 공매도 거래대금 ÷ 기준일 전체 거래대금 × 100",
    "공매도 2억원, 전체 100억원이면 2÷100×100 = 2%입니다.",
    "거래량 비중은 주식 수, 거래대금 비중은 원화 금액 기준입니다.",
  ),
  shortTradeValue40d: metricHelp(
    "기준일 공매도 거래대금을 직전 40개 관측일의 평균 공매도 거래대금과 비교한 값입니다.",
    "기준일 공매도 거래대금 ÷ 직전 40관측일 평균 공매도 거래대금",
    "기준일 2억원, 직전 평균 1억원이면 2÷1 = 2배입니다.",
    "공식 KRX 과열 지정 수치가 아닌 KSTOCK 내부 비교값입니다.",
  ),
  shortAveragePrice: metricHelp(
    "기준일 공매도 체결 전체의 수량가중 평균가격입니다.",
    "기준일 공매도 거래대금 ÷ 기준일 공매도 체결수량",
    "거래대금 2억원, 체결수량 10,000주면 20,000원입니다.",
    "현재 남아 있는 공매도 포지션의 평단가가 아닙니다.",
  ),
  loanChange5d: metricHelp(
    "기준일 대차계약 잔량이 5개 관측일 전보다 얼마나 변했는지 보여줍니다.",
    "(기준일 대차잔고 - 5관측일 전 대차잔고) ÷ 5관측일 전 대차잔고 × 100",
    "100만주에서 120만주가 되면 (120-100)÷100×100 = +20%입니다.",
    "대차잔고는 실제 공매도 잔고나 앞으로 매도될 물량이 아닙니다.",
  ),
  loanBalance: metricHelp(
    "기준일에 관측된 대차계약 잔량입니다.",
    "수집된 기준일 대차잔고 수량",
    "529,423으로 표시되면 기준일 대차계약 잔량이 529,423주라는 뜻입니다.",
    "실제 공매도 잔고가 아니며 미관측 값은 0으로 바꾸지 않습니다.",
  ),
} as const;

export function PublicStockFullChartView({
  code,
  searchQuery = "",
  patternOptions,
  scannerMatch,
  detailData,
  detailError,
  chart,
  displayChart,
  historyStatus,
  onHistoryRetry,
  chartLoading,
  chartError,
  onChartRetry,
  disclosures,
  industryPerformance,
  anomalySummary,
  defaultParameterSettings,
  profileFingerprint,
  activePeriod,
  onPeriodChange,
  onExit,
}: {
  code: string;
  searchQuery?: string;
  patternOptions: PatternOptions;
  scannerMatch?: ScannerMatchContext | null;
  detailData: PublicStockDetail | null | undefined;
  detailError: boolean;
  chart: PublicStockChart | null | undefined;
  displayChart?: PublicStockChart;
  historyStatus?: "loading" | "ready" | "failed";
  onHistoryRetry?: () => void;
  chartLoading: boolean;
  chartError: boolean;
  onChartRetry: () => void;
  disclosures?: PublicStockDisclosurePayload | null;
  industryPerformance?: PublicStockIndustryPerformance | null;
  anomalySummary?: PublicAnomalySummary | null;
  defaultParameterSettings: PublicParameterSettings;
  profileFingerprint?: string;
  activePeriod: number;
  onPeriodChange: (period: number) => void;
  onExit: () => void;
}) {
  const detail = normalizePublicStockDetail(detailData);
  const [originalSearch] = useState(() => new URLSearchParams(searchQuery));
  const originalOptions = useMemo(() => readPatternOptions(originalSearch), [originalSearch]);
  const [overlayVisibility, setOverlayVisibility] = useState<Record<string, boolean>>({});
  const [focusedOverlayId, setFocusedOverlayId] = useState<string | null>(null);
  const [evidenceLineColors, setEvidenceLineColors] = useState<Record<string, string>>({});
  const [parameterSettings, setParameterSettings] = useState(
    () => readPublicParameterSettings(defaultParameterSettings, profileFingerprint),
  );
  const publishedPattern = usePublishedPatternDetail(code, patternOptions, chart, parameterSettings.scoreBasis === "comparison");
  const evidenceLoading = chartLoading || publishedPattern.loading;
  const patternAnalysis = publishedPattern.analysis;
  const recommendationSnapshot = useQuery({ queryKey: PUBLIC_SCAN_SNAPSHOT_QUERY_KEY, queryFn: fetchScannerSnapshot, enabled: Boolean(chart?.candles?.length), retry: false });
  const recommendationRow = useMemo(() => {
    const row = recommendationSnapshot.data?.rows.find(row => row.code === code);
    const epoch = recommendationSnapshot.data?.snapshot?.scanned_at;
    return row && publishedPattern.facts && typeof epoch === "string" && epoch.trim() && epoch === publishedPattern.scannerAsOf
      && factsMatchRow(publishedPattern.facts, row) ? row : undefined;
  }, [recommendationSnapshot.data, code, publishedPattern.facts, publishedPattern.scannerAsOf]);
  const recommendationStatus = publishedPattern.loading || patternAnalysis.status === "invalid" || recommendationRow ? undefined
    : recommendationSnapshot.isPending ? "추천 조합 자료 불러오는 중…" : "추천 조합을 확인할 수 없습니다. 검색 자료를 다시 불러오세요.";
  const availableMatches = useMemo(() => availablePatternMatches(patternAnalysis, { ...DEFAULT_PATTERN_OPTIONS, lookback: patternOptions.lookback, recent: parameterSettings.scoreBasis === "comparison" ? 20 : 10 }), [patternAnalysis, patternOptions.lookback, parameterSettings.scoreBasis]);
  const candles = completeCandles(chart);
  const latest = candles[candles.length - 1];
  const latestClose = numberValue(latest?.close);
  const movePct = closeMovePct(candles);
  const foreignAverage = pickForeignAverage(chart);
  const atr = detail?.atr_definition === "wilder_true_range_14_v1" ? numberValue(detail.atr) : null;
  const chartReady = candles.length >= MIN_RENDERABLE_CANDLES;
  const disclosureRows = [...(disclosures?.disclosures || [])]
    .filter((item) => Boolean(String(item?.title || "").trim()))
    .sort((left, right) => disclosureDateKey(right.received_at).localeCompare(disclosureDateKey(left.received_at)))
    .slice(0, 8);
  const fromSearch = ["q", "industry", "pattern", "quick_pattern", "condition", "rule", "compare", "event"].some((key) => originalSearch.has(key)) || Boolean(originalOptions.kind || originalOptions.facts.length || originalOptions.setups.length);
  const [isMobileChart, setIsMobileChart] = useState(() => window.matchMedia("(max-width: 900px)").matches);
  const [infoOpen, setInfoOpen] = useState(() => !window.matchMedia("(max-width: 900px)").matches);
  const [infoTab, setInfoTab] = useState<"info" | "analysis" | "results">(fromSearch ? "results" : "analysis");
  const railRef = useRef<HTMLElement>(null);
  const infoDisplay = usePanelDisplayOptions("info");
  const infoOptions = [
    { id: "score", label: "비교 점수" }, { id: "chart", label: "차트 상태" },
    { id: "market", label: "객관 지표" },
    ...(industryPerformance ? [{ id: "industry", label: "산업 비교" }] : []),
    { id: "risk", label: "공매도·대차" }, { id: "disclosures", label: "최근 공시" },
  ];
  const [infoRailWidth, setInfoRailWidth] = useState(DEFAULT_INFO_RAIL_WIDTH);
  const [isInfoRailResizing, setIsInfoRailResizing] = useState(false);
  const anomalySettings = parameterSettings.anomaly;
  const scores = detail && hasReadablePublicCandidateScoreModel(detail) ? effectivePublicScore(detail, parameterSettings, recommendationRow ? publishedPattern.comparison : undefined) : null;
  const [searchMatchDates, setSearchMatchDates] = useState<Record<string, string>>({});
  const searchHistory = scannerMatch?.history || publishedPattern.searchHistory;
  const rawSearchEvidence = useMemo(() => buildSearchChartEvidence(chart, publishedPattern.facts, patternAnalysis, originalOptions, originalSearch, { values: { ...detailData, ...detail, quality_score: scores?.qualityScore ?? detail?.quality_score, total_score: scores ? scores.totalScore : null, chart_type_score: scores ? scores.chartTypeScore : null, trend_structure_score: scores ? scores.trendStructureScore : null, rs_score: scores?.leadLagScore ?? detail?.rs_score }, scannerValues: scannerMatch?.metricValues, history: searchHistory, currentHistory: publishedPattern.searchHistory, selectedDates: searchMatchDates }),
    [chart, publishedPattern.facts, searchHistory, publishedPattern.searchHistory, searchMatchDates, patternAnalysis, originalOptions, originalSearch, detailData, detail, scores?.qualityScore, scores?.totalScore, scores?.chartTypeScore, scores?.trendStructureScore, scores?.leadLagScore, scannerMatch?.metricValues]);
  const searchEvidence = useMemo(() => ({ ...rawSearchEvidence, items: groupRecommendationSearchEvidence(rawSearchEvidence.items,
    chart, publishedPattern.facts, patternAnalysis,
    !scannerMatch || scannerMatch.snapshotAsOf === publishedPattern.scannerAsOf ? recommendationRow : undefined,
    originalOptions.lookback, originalSearch) }),
    [rawSearchEvidence, chart, publishedPattern.facts, publishedPattern.scannerAsOf, patternAnalysis, recommendationRow, scannerMatch, originalOptions.lookback, originalSearch]);
  const otherConditions = remainingSearchConditions(originalOptions, originalSearch, searchEvidence.items, scannerMatch?.conditions);
  const analysisItems = useMemo<SearchChartEvidence[]>(() => [...availableMatches.map((match) => {
    const id = `analysis:pattern:${match.kind}`;
    const evidence = patternEvidence(match, chart);
    return { id, label: PATTERN_LABELS[match.kind], help: PATTERN_EXPLANATIONS[match.kind], details: match.explanation, explanation: evidence.summary, compactSummary: evidence.compactSummary, observations: evidence.observations,
      overlay: { ...observedPatternOverlay(match, chart)!, id } };
  }), ...buildRecommendationEvidence(chart, publishedPattern.facts, patternAnalysis, recommendationRow, patternOptions.lookback)],
    [availableMatches, chart, publishedPattern.facts, patternAnalysis, recommendationRow, patternOptions.lookback]);
  const overlayKey = (id: string) => id.replace(/^analysis:pattern:/, "pattern:");
  const isOverlayVisible = (id: string) => overlayVisibility[overlayKey(id)] ?? (!isMobileChart && (searchEvidence.items.some((item) => overlayKey(item.id) === overlayKey(id) && item.overlay) || (!fromSearch && analysisItems.find(hasPriceGeometry)?.id === id)));
  const hiddenItems = (items: SearchChartEvidence[]) => new Set(items.filter((item) => !isOverlayVisible(item.id)).map((item) => item.id));
  const changeVisibility = (items: SearchChartEvidence[], hidden: Set<string>) => setOverlayVisibility((previous) => ({
    ...previous, ...Object.fromEntries(items.map((item) => [overlayKey(item.id), !hidden.has(item.id)])),
  }));
  const searchOverlays = [...searchEvidence.items, ...analysisItems.filter((item) => !searchEvidence.items.some((search) => overlayKey(search.id) === overlayKey(item.id)))]
    .flatMap((item) => item.overlay && hasPriceGeometry(item) && isOverlayVisible(item.id) ? [{ ...item.overlay, id: overlayKey(item.id), legendLabel: item.overlay.legendLabel || item.label, readouts: undefined }] : []);
  const visibleFocus = searchOverlays.some(overlay => overlay.id === focusedOverlayId) ? focusedOverlayId : null;
  const focusCondition = (id: string, active: boolean) => setFocusedOverlayId(previous => active ? overlayKey(id) : previous === overlayKey(id) ? null : previous);
  const showConditions = (items: SearchChartEvidence[], hidden: Set<string>) => {
    changeVisibility(items, hidden);
    setFocusedOverlayId(null);
  };
  const score = scores?.totalScore ?? null;
  const weights = parameterSettings.mainWeights;
  const infoRailResizeRef = useRef<InfoRailResizeSession | null>(null);
  const openRail = (tab: "info" | "analysis" | "results") => {
    document.querySelectorAll<HTMLDetailsElement>(".stock-full-chart-canvas details.chart-tools-menu[open]").forEach((menu) => { menu.open = false; });
    setInfoTab(tab); setInfoOpen(true);
    requestAnimationFrame(() => {
      railRef.current?.querySelector<HTMLButtonElement>(`#stock-full-chart-${tab}-tab`)?.focus({ preventScroll: true });
    });
  };

  const closeRail = () => {
    setInfoOpen(false);
    requestAnimationFrame(() => document.querySelector<HTMLButtonElement>(isMobileChart ? `.chart-workspace-actions [aria-controls="stock-full-chart-${infoTab}-panel"]` : '.chart-workspace-actions [aria-controls="stock-full-chart-rail-body"]')?.focus({ preventScroll: true }));
  };
  useEffect(() => {
    railRef.current?.scrollTo({ top: 0 });
    railRef.current?.querySelector(".stock-full-chart-rail-body")?.scrollTo({ top: 0 });
  }, [infoTab]);
  useEffect(() => {
    const media = window.matchMedia("(max-width: 900px)");
    const change = () => { setIsMobileChart(media.matches); if (media.matches) setInfoOpen(false); };
    media.addEventListener("change", change);
    return () => media.removeEventListener("change", change);
  }, []);
  useEffect(() => {
    if (!isMobileChart || !infoOpen) return;
    const view = railRef.current?.closest(".stock-full-chart-view");
    const background = view?.querySelectorAll<HTMLElement>(".stock-full-chart-header, .stock-full-chart-canvas, .mobile-chart-bottom-ad");
    background?.forEach(element => element.setAttribute("inert", ""));
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") { event.preventDefault(); closeRail(); return; }
      if (event.key !== "Tab") return;
      const focusable = Array.from(railRef.current?.querySelectorAll<HTMLElement>('button:not([disabled]), a[href], input:not([disabled]), select, summary, [tabindex="0"]') ?? [])
        .filter(element => element.tabIndex >= 0 && element.getClientRects().length > 0);
      const first = focusable[0], last = focusable[focusable.length - 1];
      if (event.shiftKey && (document.activeElement === first || !railRef.current?.contains(document.activeElement))) { event.preventDefault(); last?.focus(); }
      else if (!event.shiftKey && (document.activeElement === last || !railRef.current?.contains(document.activeElement))) { event.preventDefault(); first?.focus(); }
    };
    document.addEventListener("keydown", onKey);
    return () => { background?.forEach(element => element.removeAttribute("inert")); document.removeEventListener("keydown", onKey); };
  }, [isMobileChart, infoOpen, infoTab]);

  const clampInfoRailWidth = (value: number) => Math.min(MAX_INFO_RAIL_WIDTH, Math.max(MIN_INFO_RAIL_WIDTH, Math.round(value)));
  const handleInfoRailPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (window.innerWidth <= 900) return;
    event.preventDefault();
    infoRailResizeRef.current = { pointerId: event.pointerId, startX: event.clientX, startWidth: infoRailWidth };
    setIsInfoRailResizing(true);
    event.currentTarget.setPointerCapture(event.pointerId);
  };
  const handleInfoRailPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const session = infoRailResizeRef.current;
    if (!session || session.pointerId !== event.pointerId) return;
    setInfoRailWidth(clampInfoRailWidth(session.startWidth + session.startX - event.clientX));
  };
  const finishInfoRailResize = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (infoRailResizeRef.current?.pointerId !== event.pointerId) return;
    infoRailResizeRef.current = null;
    setIsInfoRailResizing(false);
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
  };
  const handleInfoRailResizeKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    let nextWidth: number | null = null;
    if (event.key === "ArrowLeft") nextWidth = infoRailWidth + INFO_RAIL_WIDTH_STEP;
    if (event.key === "ArrowRight") nextWidth = infoRailWidth - INFO_RAIL_WIDTH_STEP;
    if (event.key === "Home") nextWidth = MIN_INFO_RAIL_WIDTH;
    if (event.key === "End") nextWidth = MAX_INFO_RAIL_WIDTH;
    if (nextWidth === null) return;
    event.preventDefault();
    setInfoRailWidth(clampInfoRailWidth(nextWidth));
  };
  const riskRow = (anomalySummary?.risk_pressure || []).find((row) => row.code === code);
  const shortRow = (anomalySummary?.short_pressure || []).find((row) => row.code === code);
  const loanRow = (anomalySummary?.loan_pressure || []).find((row) => row.code === code);
  const storedAnomalyRiskScore = riskRow?.anomaly_risk_score ?? detail?.anomaly_risk_score;
  const shortTradeRatio = shortRow?.short_trade_ratio ?? riskRow?.short_trade_ratio ?? detail?.short_trade_ratio;
  const shortTradeRatio5d = shortRow?.short_trade_ratio_5d ?? riskRow?.short_trade_ratio_5d ?? detail?.short_trade_ratio_5d;
  const shortTradeRatio20d = shortRow?.short_trade_ratio_20d ?? riskRow?.short_trade_ratio_20d ?? detail?.short_trade_ratio_20d;
  const shortTradeValue = shortRow?.short_trade_value_krw ?? riskRow?.short_trade_value_krw ?? detail?.short_trade_value_krw;
  const shortTradeValueRatio = shortRow?.short_trade_value_ratio ?? riskRow?.short_trade_value_ratio ?? detail?.short_trade_value_ratio;
  const shortTradeValue40dMultiple = shortRow?.short_trade_value_40d_multiple ?? riskRow?.short_trade_value_40d_multiple ?? detail?.short_trade_value_40d_multiple;
  const shortAveragePrice = shortRow?.short_avg_price_krw ?? riskRow?.short_avg_price_krw ?? detail?.short_avg_price_krw;
  const loanChange = loanRow?.loan_change_5d_pct ?? riskRow?.loan_change_5d_pct ?? detail?.loan_change_5d_pct;
  const loanBalance = loanRow?.loan_balance ?? riskRow?.loan_balance ?? detail?.loan_balance;
  const anomalyAsOfDate = anomalySummary?.snapshot?.as_of_date || detail?.anomaly_as_of_date;
  const configuredAnomalyMetrics = computePublicAnomalyPenaltyMetrics({
    short_trade_ratio: shortTradeRatio,
    short_trade_ratio_5d: shortTradeRatio5d,
    short_trade_ratio_20d: shortTradeRatio20d,
    short_trade_value_ratio: shortTradeValueRatio,
    short_trade_value_40d_multiple: shortTradeValue40dMultiple,
    loan_change_5d_pct: loanChange,
    risk_policy_version: riskRow?.risk_policy_version ?? shortRow?.risk_policy_version,
    anomaly_risk_scoring_version: detail?.anomaly_risk_scoring_version,
  }, anomalySettings);
  const anomalyRiskScore = configuredAnomalyMetrics.riskScore ?? storedAnomalyRiskScore;
  const anomalyPenalty = scores?.anomalyPenalty ?? null;

  useEffect(() => {
    const syncAnomalySettings = () => {
      setParameterSettings(readPublicParameterSettings(defaultParameterSettings, profileFingerprint));
    };
    syncAnomalySettings();
    window.addEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncAnomalySettings);
    window.addEventListener("storage", syncAnomalySettings);
    return () => {
      window.removeEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncAnomalySettings);
      window.removeEventListener("storage", syncAnomalySettings);
    };
  }, [defaultParameterSettings, profileFingerprint]);

  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previousOverflow;
    };
  }, []);

  return (
    <div
      className="stock-full-chart-view"
      role="region"
      aria-label={`${detail?.name || code} 풀차트 분석`}
      aria-busy={!detail && !detailError}
      data-detail-error={detailError ? "true" : undefined}
    >
      {isMobileChart ? <KakaoAdFitChartBanner stockCode={code} className="mobile-chart-bottom-ad" /> : null}
      <header className="stock-full-chart-header">
        <div className="stock-full-chart-identity">
          <span className="stock-full-chart-brand"><span className="stock-full-chart-mark" aria-hidden="true">K</span><b>KSTOCK</b></span>
          <button type="button" className="stock-full-chart-exit" onClick={onExit} aria-label="종목검색으로 돌아가기">
            <span aria-hidden="true">←</span>
            <span className="stock-full-chart-exit-label">목록</span>
          </button>
          <div className="stock-full-chart-meta">
            <strong>{detail?.name || chart?.name || code}</strong>
            <span>{detail?.code || chart?.code || code}</span>
          </div>
          <div className="stock-full-chart-quote" aria-label={`${displayPatternDate(latest?.date)} 장 마감 가격`} title={`${displayPatternDate(latest?.date)} 종가`}>
            <strong>{latestClose === null ? "종가 미관측" : `${formatNumber(latestClose, 0)}원`}</strong>
            {movePct !== null ? (
              <span className={movePct >= 0 ? "is-positive" : "is-negative"}>
                {movePct > 0 ? "+" : ""}{formatNumber(movePct, 2)}%
              </span>
            ) : null}
          </div>
        </div>
      </header>

      <div
        className={`stock-full-chart-layout${infoOpen ? "" : " is-info-collapsed"}${isInfoRailResizing ? " is-info-rail-resizing" : ""}`}
        style={{ "--stock-full-chart-rail-width": `${infoRailWidth}px`, ...Object.fromEntries(Object.entries(evidenceLineColors).map(([key, value]) => [`--chart-${key}-color`, value])) } as CSSProperties}
      >
        <section className="stock-full-chart-canvas" aria-label="가격 차트">
          {chartReady ? (
            <>
              <StockPriceChart
                chart={{ ...(displayChart || chart), box_upper: numberValue(detail?.box_upper), box_lower: numberValue(detail?.box_lower) }}
                disclosureDates={disclosureRows.map((item) => item.received_at)}
                stockCode={code}
                annotationsEnabled
                activePeriod={activePeriod}
                onPeriodChange={onPeriodChange}
                availableWindows={[60, 120, 240].filter((period) => !chart?.static_fallback || period <= (chart?.candles?.length || 0))}
                historyStatus={historyStatus}
                onHistoryRetry={onHistoryRetry}
                workspaceMode
                mobileMode={isMobileChart}
                searchOverlays={searchOverlays}
                focusedOverlayId={visibleFocus}
                onLineColorsChange={setEvidenceLineColors}
                onFocusOverlay={setFocusedOverlayId}
                toolbarActions={isMobileChart ? <>
                  <button type="button" className="chart-search-results-trigger" aria-expanded={infoOpen && infoTab === "results"} aria-controls="stock-full-chart-results-panel" onClick={() => openRail("results")}>검색결과 · {searchEvidence.items.length + otherConditions.length}</button>
                  <button type="button" aria-expanded={infoOpen && infoTab === "analysis"} aria-controls="stock-full-chart-analysis-panel" onClick={() => openRail("analysis")}>차트분석</button>
                  <button type="button" aria-expanded={infoOpen && infoTab === "info"} aria-controls="stock-full-chart-info-panel" onClick={() => openRail("info")}>종목정보</button>
                </> : <button type="button" className="chart-panel-trigger" aria-label="정보 패널 열기" title="종목정보·차트분석·검색결과" aria-expanded={infoOpen} aria-controls="stock-full-chart-rail-body" onClick={() => openRail(infoTab)}><span aria-hidden="true">+</span></button>}
              />
            </>
          ) : (
            <div className="stock-full-chart-loading">
              <strong>{chartError ? "일봉 차트 자료를 불러오지 못했습니다" : "분석 자료 불러오는 중"}</strong>
              {chartError ? <button type="button" onClick={onChartRetry}>다시 불러오기</button> : <span>장 마감 일봉</span>}
            </div>
          )}
        </section>

        {infoOpen ? (
          <div
            className={`stock-full-chart-resize-handle${isInfoRailResizing ? " is-resizing" : ""}`}
            role="separator"
            aria-label="정보창 너비 조절"
            aria-orientation="vertical"
            aria-valuemin={MIN_INFO_RAIL_WIDTH}
            aria-valuemax={MAX_INFO_RAIL_WIDTH}
            aria-valuenow={infoRailWidth}
            aria-valuetext={`${infoRailWidth}px`}
            tabIndex={0}
            title="드래그·방향키"
            onPointerDown={handleInfoRailPointerDown}
            onPointerMove={handleInfoRailPointerMove}
            onPointerUp={finishInfoRailResize}
            onPointerCancel={finishInfoRailResize}
            onKeyDown={handleInfoRailResizeKeyDown}
          >
            <span aria-hidden="true" />
          </div>
        ) : null}

        {isMobileChart && infoOpen ? <div className="stock-full-chart-backdrop" aria-hidden="true" onClick={closeRail} /> : null}
        <aside ref={railRef} className={`stock-full-chart-rail${infoOpen ? "" : " is-collapsed"}`} role={isMobileChart && infoOpen ? "dialog" : undefined} aria-modal={isMobileChart && infoOpen ? true : undefined} aria-label="종목정보와 차트분석 및 검색결과">
          <div className="stock-full-chart-rail-header">
            <div className="stock-full-chart-rail-tabs" role="tablist" aria-label="종목 상세 패널" onKeyDown={(event) => {
              if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
              event.preventDefault();
              const tabs = ["results", "analysis", "info"] as const;
              const next = event.key === "Home" ? tabs[0] : event.key === "End" ? tabs[2] : tabs[(tabs.indexOf(infoTab) + (event.key === "ArrowRight" ? 1 : 2)) % tabs.length];
              setInfoTab(next); setInfoOpen(true); event.currentTarget.querySelector<HTMLButtonElement>(`#stock-full-chart-${next}-tab`)?.focus();
            }}>
              <button type="button" id="stock-full-chart-results-tab" role="tab" aria-selected={infoTab === "results"} aria-controls="stock-full-chart-results-panel" tabIndex={infoTab === "results" ? 0 : -1} onClick={() => { setInfoTab("results"); setInfoOpen(true); }}>검색결과</button>
              <button type="button" id="stock-full-chart-analysis-tab" role="tab" aria-selected={infoTab === "analysis"} aria-controls="stock-full-chart-analysis-panel" tabIndex={infoTab === "analysis" ? 0 : -1} onClick={() => { setInfoTab("analysis"); setInfoOpen(true); }}>차트분석</button>
              <button type="button" id="stock-full-chart-info-tab" role="tab" aria-selected={infoTab === "info"} aria-controls="stock-full-chart-info-panel" tabIndex={infoTab === "info" ? 0 : -1} onClick={() => { setInfoTab("info"); setInfoOpen(true); }}>종목정보</button>
            </div>
            <button
              type="button"
              className="stock-full-chart-rail-toggle"
              aria-expanded={infoOpen}
              aria-controls="stock-full-chart-rail-body"
              title={infoOpen ? "정보 패널 접기" : "정보 패널 펼치기"}
              aria-label={infoOpen ? "정보 패널 접기" : "정보 패널 펼치기"}
              onClick={closeRail}
            >
              <span aria-hidden="true">{infoOpen ? "×" : "+"}</span>
            </button>
          </div>

            <>
              <div id="stock-full-chart-rail-body" className="stock-full-chart-rail-body">
                <div id="stock-full-chart-results-panel" role="tabpanel" aria-labelledby="stock-full-chart-results-tab" hidden={infoTab !== "results"}>
                  <SearchResultsPanel items={searchEvidence.items} hidden={hiddenItems(searchEvidence.items)} onChange={(hidden) => showConditions(searchEvidence.items, hidden)} onFocusCondition={focusCondition}
                    onSelectDate={(id, date) => setSearchMatchDates((previous) => ({ ...previous, [id]: date }))}
                    asOf={displayPatternDate(searchHistory?.dates[searchHistory.dates.length - 1] || latest?.date)} saved={Boolean(scannerMatch)} loading={evidenceLoading} error={chartError || patternAnalysis.status === "invalid"} onRetry={() => { if (chartError) onChartRetry(); else publishedPattern.retry(); }} otherConditions={otherConditions} />
                </div>
                <div id="stock-full-chart-analysis-panel" role="tabpanel" aria-labelledby="stock-full-chart-analysis-tab" hidden={infoTab !== "analysis"}>
                  <ChartAnalysisPanel recommendationStatus={evidenceLoading ? undefined : recommendationStatus} onRecommendationRetry={recommendationStatus && !recommendationSnapshot.isPending ? () => { publishedPattern.retry(); void recommendationSnapshot.refetch(); } : undefined} analysis={patternAnalysis} items={analysisItems} hidden={hiddenItems(analysisItems)} onChange={hidden => showConditions(analysisItems, hidden)} onFocusCondition={focusCondition} loading={evidenceLoading} onRetry={() => { publishedPattern.retry(); void recommendationSnapshot.refetch(); }} />
                </div>
                <div id="stock-full-chart-info-panel" role="tabpanel" aria-labelledby="stock-full-chart-info-tab" hidden={infoTab !== "info"}>
          <PanelDisplayOptions options={infoOptions} {...infoDisplay} />
          {isMobileChart ? <div className="stock-mobile-info-source"><strong>{detail?.name || code}</strong><span>{code} · {displayPatternDate(latest?.date)} 종가</span></div> : null}
          <section hidden={infoDisplay.hidden.includes("score")} className="stock-full-chart-score stock-full-chart-section stock-full-chart-section-score">
            <div className="stock-full-chart-section-head">
              <div>
                <span>KSTOCK</span>
                <h2>{parameterSettings.customActive.score || parameterSettings.customActive.anomaly ? "사용자 비교점수" : "현재 비교 점수"}</h2>
              </div>
              <span className={`stock-full-chart-score-value ${scoreTone(score)}`}>
                {score === null ? "—" : formatNumber(score, 1)}
              </span>
            </div>
            <RailRows
              rows={[
                { key: "leader", label: helpLabel(`선행·후행 ${formatNumber(weights.lead_lag, 0)}%`, RAIL_HELP.leader), value: displayNumber(scores?.leadLagScore, 1) },
                { key: "chart-type-score", label: helpLabel(`차트 점수 ${formatNumber(weights.chart_type, 0)}%`, <><p>{CHART_SCORE_HELP}</p><p>{CHART_STAGE_HELP}</p><p>{CHART_DATA_HELP}</p><p>{publishedPattern.comparison ? comparisonSummary(publishedPattern.comparison, "pattern") : "점수 자료 없음"}</p><p>아래 ‘모양별 점수 근거’에서 이 종목의 계산을 확인할 수 있습니다.</p></>), value: displayNumber(scores?.chartTypeScore, 1) },
                { key: "trend-structure-score", label: helpLabel(`추세·가격 위치 ${formatNumber(weights.trend_structure, 0)}%`, <><p>{TREND_SCORE_HELP}</p><p>{publishedPattern.comparison ? comparisonSummary(publishedPattern.comparison, "trend") : "점수 자료 없음"}</p><p>이동평균선 거리와 기존 보조 신호는 이 점수의 구성 요소가 아닙니다.</p></>), value: displayNumber(scores?.trendStructureScore, 1) },
                { key: "stability", label: helpLabel(`거래 품질 ${formatNumber(weights.quality, 0)}%`, RAIL_HELP.stability), value: displayNumber(scores?.qualityScore, 1) },
                { key: "short-loan-penalty", label: helpLabel("공매도·대차 감점", RAIL_HELP.shortLoanPenalty), value: anomalyPenalty === null ? "미관측" : anomalyPenalty > 0 ? `-${formatNumber(anomalyPenalty, 1)}점` : "0.0점" },
              ]}
            />
            {parameterSettings.scoreBasis === "comparison" && <ComparisonEvidenceDetails comparison={recommendationRow ? publishedPattern.comparison : undefined} />}
          </section>

          <div hidden={infoDisplay.hidden.includes("chart")} className="stock-info-section"><section className="stock-full-chart-section stock-full-chart-section-chart">
            <div className="stock-full-chart-section-head">
              <div>
                <span>CHART</span>
                <h2>차트 상태</h2>
              </div>
              <span className="stock-full-chart-state">{comparisonStateLabel(publishedPattern.comparison)}</span>
            </div>
            <RailRows
              rows={[
                { key: "pattern", label: "차트 특징", value: <ChartCharacteristics analysis={patternAnalysis} facts={publishedPattern.facts} options={originalOptions} loading={publishedPattern.loading} /> },
                { key: "snapshot-state", label: helpLabel("기존 보조 신호", "공개 스냅샷에 저장된 기존 신호입니다. 모양·진행 상태에 따른 차트 점수 및 위 차트 상태와 별개이며, 점수 근거로 다시 더하지 않습니다."), value: labelForSignalState(detail?.signal_state) },
                { key: "gap20", label: helpLabel(NUMERIC_FIELD_CONFIG.gap20.label, RAIL_HELP.gap20), value: `${(detail?.gap20 ?? 0) > 0 ? "+" : ""}${displayNumber(detail?.gap20, 2, "%")}` },
                { key: "gap60", label: helpLabel(NUMERIC_FIELD_CONFIG.gap60.label, RAIL_HELP.gap60), value: `${(detail?.gap60 ?? 0) > 0 ? "+" : ""}${displayNumber(detail?.gap60, 2, "%")}` },
                ...(atr === null ? [] : [{ key: "atr14", label: helpLabel(NUMERIC_FIELD_CONFIG.atr.label, RAIL_HELP.atr14), value: `${formatNumber(atr, 2)}%` }]),
                { key: "volume-ratio", label: helpLabel(NUMERIC_FIELD_CONFIG.vol_ratio.label, RAIL_HELP.volumeRatio), value: numberValue(detail?.vol_ratio) === null ? "미관측" : `${formatNumber(detail?.vol_ratio, 2)}배` },
              ]}
            />
          </section>

          </div>
          <div hidden={infoDisplay.hidden.includes("market")} className="stock-info-section"><section className="stock-full-chart-section stock-full-chart-section-market">
            <div className="stock-full-chart-section-head">
              <div>
                <span>MARKET DATA</span>
                <h2>객관 지표</h2>
              </div>
              <span>{formatInteger(candles.length)}개 일봉</span>
            </div>
            <RailRows
              rows={[
                { key: "open", label: helpLabel("시가", RAIL_HELP.open), value: displayPrice(latest?.open) },
                { key: "high-low", label: helpLabel("고가 / 저가", RAIL_HELP.highLow), value: `${displayPrice(latest?.high)} / ${displayPrice(latest?.low)}` },
                { key: "volume", label: helpLabel("거래량", RAIL_HELP.volume), value: numberValue(latest?.volume) === null ? "미관측" : formatInteger(latest?.volume) },
                { key: "box-upper", label: helpLabel("40거래일 박스 상단", RAIL_HELP.boxUpper), value: displayPrice(detail?.box_upper) },
                { key: "box-lower", label: helpLabel("40거래일 박스 하단", RAIL_HELP.boxLower), value: displayPrice(detail?.box_lower) },
                ...(foreignAverage ? [{ key: "foreign-average", label: helpLabel(foreignAverageLabel(foreignAverage.key), RAIL_HELP.foreignAverage), value: displayPrice(foreignAverage.value) }] : []),
              ]}
            />
          </section>

          </div>
          {industryPerformance ? <div hidden={infoDisplay.hidden.includes("industry")} className="stock-info-section"><StockIndustryPerformance performance={industryPerformance} /></div> : null}

          <div hidden={infoDisplay.hidden.includes("risk")} className="stock-info-section"><section className="stock-full-chart-section stock-full-chart-section-risk">
            <div className="stock-full-chart-section-head">
              <div>
                <span>RISK</span>
                <h2>공매도·대차 관측</h2>
              </div>
              <span>{displayDate(anomalyAsOfDate)}</span>
            </div>
            <RailRows
              rows={[
                { key: "risk-score", label: helpLabel("KSTOCK 위험점수", RAIL_HELP.riskScore), value: displayNumber(anomalyRiskScore, 1), muted: numberValue(anomalyRiskScore) === null },
                { key: "recommendation-penalty", label: helpLabel("추천 감점", RAIL_HELP.recommendationPenalty), value: anomalyPenalty === null ? "미관측" : anomalyPenalty > 0 ? `-${formatNumber(anomalyPenalty, 1)}점` : "0.0점", muted: anomalyPenalty === null },
                { key: "short-trade-ratio", label: helpLabel("기준일 공매도 거래량 비중", RAIL_HELP.shortTradeRatio), value: displayNumber(shortTradeRatio, 2, "%"), muted: numberValue(shortTradeRatio) === null },
                { key: "short-trade-ratio-5d", label: helpLabel("5일 평균 거래량 비중", RAIL_HELP.shortTradeRatio5d), value: displayNumber(shortTradeRatio5d, 2, "%"), muted: numberValue(shortTradeRatio5d) === null },
                { key: "short-trade-ratio-20d", label: helpLabel("20일 평균 거래량 비중", RAIL_HELP.shortTradeRatio20d), value: displayNumber(shortTradeRatio20d, 2, "%"), muted: numberValue(shortTradeRatio20d) === null },
                { key: "short-trade-value", label: helpLabel("기준일 공매도 거래대금", RAIL_HELP.shortTradeValue), value: displayWon(shortTradeValue), muted: numberValue(shortTradeValue) === null },
                { key: "short-trade-value-ratio", label: helpLabel("기준일 공매도 거래대금 비중", RAIL_HELP.shortTradeValueRatio), value: displayNumber(shortTradeValueRatio, 2, "%"), muted: numberValue(shortTradeValueRatio) === null },
                { key: "short-trade-value-40d", label: helpLabel("직전 40관측일 대비", RAIL_HELP.shortTradeValue40d), value: displayMultiple(shortTradeValue40dMultiple), muted: numberValue(shortTradeValue40dMultiple) === null },
                { key: "short-average-price", label: helpLabel("기준일 공매도 평균 체결가", RAIL_HELP.shortAveragePrice), value: displayPrice(shortAveragePrice), muted: numberValue(shortAveragePrice) === null },
                { key: "loan-change-5d", label: helpLabel("대차잔고 5일 변화", RAIL_HELP.loanChange5d), value: displaySignedPercent(loanChange), muted: numberValue(loanChange) === null },
                { key: "loan-balance", label: helpLabel("기준일 대차잔고", RAIL_HELP.loanBalance), value: numberValue(loanBalance) === null ? "미관측" : formatInteger(numberValue(loanBalance) as number), muted: numberValue(loanBalance) === null },
              ]}
            />
          </section>

          </div>
          <div hidden={infoDisplay.hidden.includes("disclosures")} className="stock-info-section"><section className="stock-full-chart-disclosures stock-full-chart-section stock-full-chart-section-disclosures" aria-label="최근 공시">
            <div className="stock-full-chart-section-head">
              <div>
                <span>DISCLOSURES</span>
                <h2>최근 공시</h2>
              </div>
              <div className="stock-full-chart-disclosure-meta">
                <span>{disclosureRows.length ? `${disclosureRows.length}건` : "0건"}</span>
                <a href={DART_DISCLOSURE_SEARCH_URL} target="_blank" rel="noreferrer">DART 검색</a>
              </div>
            </div>
            {disclosureRows.length ? (
              <ul className="stock-full-chart-disclosure-list">
                {disclosureRows.map((item, index) => {
                  const sourceUrl = officialDisclosureUrl(item.source_url);
                  return (
                    <li key={item.receipt_no || `${item.received_at}-${item.title}-${index}`}>
                      <span>{formatDisclosureDate(item.received_at)}</span>
                      <div className="stock-full-chart-disclosure-copy">
                        <span className="stock-full-chart-disclosure-category">{item.category || "공시"}</span>
                        {sourceUrl ? (
                          <a href={sourceUrl} target="_blank" rel="noreferrer" title={item.title || "공시 원문"} aria-label={`${item.title || "공시 원문"} DART 원문 열기`}>
                            {item.title || "공시 원문"}
                          </a>
                        ) : (
                          <strong title={item.title || "공시"}>{item.title || "공시"}</strong>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="stock-full-chart-footnote">최근 공시 없음</p>
            )}
          </section>
          </div>
                </div>
              </div>
            </>
          {!isMobileChart ? <KakaoAdFitChartBanner stockCode={code} /> : null}
        </aside>
      </div>
    </div>
  );
}
