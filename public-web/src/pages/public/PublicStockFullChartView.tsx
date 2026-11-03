import { readPeriodPattern, matchingPeriodPattern, periodFilterLabel } from "../../features/chartPatterns/timeframeSearch";
import { SplitChartPane } from "../../features/chartPatterns/SplitChartPane";
import { aggregateChart, dateInPeriod, INTERVAL_LABELS, type ChartInterval, type PeriodCandle } from "@shared/components/chartTimeframe";
import { analyzeTimeframePatterns } from "../../features/chartPatterns/timeframePatterns";
import { useMarketSession } from "../../features/chartPatterns/useMarketSession";
import { dailyFreshnessLabel } from "../../features/chartPatterns/marketSession";
import { PUBLIC_METRIC_HELP } from "@shared/utils/publicMetricHelp";
import { boxLevelText } from "@shared/utils/publicBoxObservation";
import { PublicScoreExplanation } from "@shared/components/PublicScoreExplanation";
import { totalExplanation, leadLagExplanation, qualityExplanation, penaltyExplanation, LEAD_LAG_FORMULA } from "@shared/utils/publicScoreExplanation";
import { normalizeWeightMap } from "@shared/utils/userScore";
import { ComparisonEvidenceDetails } from "../../features/chartPatterns/ComparisonEvidenceDetails";
import { comparisonStateLabel } from "../../features/chartPatterns/comparisonScoreView";
import { CHART_SCORE_HELP, TREND_SCORE_HELP, LEAD_LAG_SCORE_HELP, QUALITY_SCORE_HELP, SHORT_LOAN_PENALTY_HELP } from "@shared/utils/publicChartScoreHelp";
import { useQuery } from "@tanstack/react-query";
import { fetchScannerSnapshot, PUBLIC_SCAN_SNAPSHOT_QUERY_KEY } from "../../api/signalsApi";
import { factsMatchRow } from "../../features/chartPatterns/publishedAnalysis";
import { buildRecommendationEvidence, groupRecommendationSearchEvidence } from "../../features/chartPatterns/recommendationEvidence";
import { useEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent as ReactKeyboardEvent, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import { normalizePublicStockDetail } from "@shared/adapters/publicReadModels";
import { StockIndustryPerformance } from "@shared/components/StockIndustryPerformance";
import { StockPriceChart } from "@shared/components/StockPriceChart";
import { rsiReading, searchIndicatorField, type SearchIndicatorRequest, type SearchIndicatorField } from "@shared/components/chartIndicators";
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
import { DetailAdBanner } from "../../app/DetailAdBanner";
import type { ScannerMatchContext } from "./scannerMatchContext";
import { DEFAULT_PATTERN_OPTIONS, availablePatternMatches, readPatternOptions, displayPatternDate, candleDateKey, PATTERN_LABELS, patternStageLabel, type PatternOptions } from "../../features/chartPatterns/patternPresentation";
import { usePublishedPatternDetail } from "../../features/chartPatterns/usePublishedPatternDetail";
import { ChartAnalysisPanel } from "../../features/chartPatterns/ChartAnalysisPanel";
import { PATTERN_EXPLANATIONS } from "../../features/chartPatterns/patternExplanations";
import { observedPatternOverlay, patternEvidence } from "../../features/chartPatterns/patternOverlay";
import { ChartCharacteristics } from "../../features/chartPatterns/ChartCharacteristics";
import { buildSearchChartEvidence, groupCurrentPriceEvidence, hasPriceGeometry, type SearchChartEvidence } from "../../features/chartPatterns/searchChartEvidence";
import { SearchResultsPanel } from "../../features/chartPatterns/SearchResultsPanel";
import { remainingSearchConditions } from "../../features/chartPatterns/searchConditionSummary";
import { NUMERIC_FIELD_CONFIG } from "../../features/chartPatterns/searchConditionDefinitions";
import { analyzeAsOf, anchoredBy, canViewUntil, chartUntil, nextViewDate } from "../../features/chartPatterns/asOfView";
import { ChartReplayControls } from "../../features/chartPatterns/ChartReplayControls";

const MIN_RENDERABLE_CANDLES = 20;
const REPLAY_STEP_MS = 700;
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

const RAIL_HELP = {
  leader: LEAD_LAG_SCORE_HELP,
  stability: QUALITY_SCORE_HELP,
  shortLoanPenalty: SHORT_LOAN_PENALTY_HELP,
  gap20: NUMERIC_FIELD_CONFIG.gap20.detail,
  gap60: NUMERIC_FIELD_CONFIG.gap60.detail,
  atr14: NUMERIC_FIELD_CONFIG.atr.detail,
  volumeRatio: NUMERIC_FIELD_CONFIG.vol_ratio.detail,
  open: "선택된 최신 일봉의 시가입니다. 배당을 포함한 총수익률 값이 아닙니다.",
  highLow: "선택된 최신 일봉의 장중 고가와 저가입니다.",
  volume: "선택된 최신 일봉의 거래량입니다. 미관측 값은 0으로 바꾸지 않습니다.",
  foreignAverage: "외국인 기간 총매수대금 ÷ 기간 총매수수량입니다. 실제 보유 평단가가 아닙니다.",
  ...PUBLIC_METRIC_HELP,
} as const;

export function PublicStockFullChartView({
  code,
  searchQuery = "",
  patternOptions,
  scannerMatch,
  detailData,
  detailError,
  chart,
  displayChart, historySourceSha256,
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
  historySourceSha256?: string;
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
  const [periodSearch] = useState(() => readPeriodPattern(new URLSearchParams(searchQuery)));
  const [interval, setInterval] = useState<ChartInterval>(() => periodSearch?.interval ?? "day");
  const [splitChart, setSplitChart] = useState(false);
  const [originalSearch] = useState(() => new URLSearchParams(searchQuery));
  const [requestedIndicator, setRequestedIndicator] = useState<SearchIndicatorRequest | undefined>(() => {
    const fields = [...new Set([...originalSearch.getAll("rule"), ...originalSearch.getAll("event")].map(searchIndicatorField).filter((field): field is SearchIndicatorField => Boolean(field)))];
    return fields.length ? { fields, focus: fields[0] } : undefined;
  });
  const originalOptions = useMemo(() => readPatternOptions(originalSearch), [originalSearch]);
  const [overlayVisibility, setOverlayVisibility] = useState<Record<string, boolean>>({});
  const [focusedOverlay, setFocusedOverlay] = useState<{ key: string; interval: ChartInterval } | null>(null);
  const [evidenceLineColors, setEvidenceLineColors] = useState<Record<string, string>>({});
  const [parameterSettings, setParameterSettings] = useState(
    () => readPublicParameterSettings(defaultParameterSettings, profileFingerprint),
  );
  const publishedPattern = usePublishedPatternDetail(code, patternOptions, chart, parameterSettings.scoreBasis === "comparison", Boolean(periodSearch && !displayChart && !historyStatus));
  const expectedSession = useMarketSession(publishedPattern.marketCalendar);
  // Past-date view: every chart calculation below uses only closes up to asOf.
  const [asOf, setAsOf] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const [replaySpeed, setReplaySpeed] = useState(1);
  const [replayBars, setReplayBars] = useState(1);
  const fullSource = displayChart || chart;
  const viewSource = useMemo(() => chartUntil(fullSource, asOf), [fullSource, asOf]);
  const viewCandles = completeCandles(asOf ? viewSource : chart);
  const quoteCandle = viewCandles[viewCandles.length - 1];
  const asOfAnalysis = useMemo(() => asOf ? analyzeAsOf(viewSource, parameterSettings.scoreBasis === "comparison", patternOptions.lookback) : null,
    [asOf, viewSource, parameterSettings.scoreBasis, patternOptions.lookback]);
  const viewUntil = useMemo(() => ({
    allowed: (date: string) => candleDateKey(date) !== (asOf ? candleDateKey(asOf) : "") && canViewUntil(fullSource, date),
    open: (date: string) => { setFocusedOverlay(null); setAsOf(candleDateKey(date)); setPlaying(true); },
  }), [asOf, fullSource]);
  // Replay advances one bar of the viewed interval; reaching the latest close ends it.
  const stepReplay = () => setAsOf(current => current ? nextViewDate(fullSource, current, interval, publishedPattern.marketCalendar, replayBars) : null);
  useEffect(() => {
    if (!asOf) { setPlaying(false); return; }
    if (!playing) return;
    const timer = window.setTimeout(stepReplay, REPLAY_STEP_MS / replaySpeed);
    return () => window.clearTimeout(timer);
  }, [asOf, playing, interval, fullSource, publishedPattern.marketCalendar, replaySpeed, replayBars]);
  const intervalChart = useMemo(() => interval === "day" ? viewSource
    : aggregateChart(viewSource || {}, interval, publishedPattern.marketCalendar),
    [interval, viewSource, publishedPattern.marketCalendar]);
  const periodCandles = (intervalChart?.candles ?? []) as PeriodCandle[];
  const intervalPatterns = useMemo(() => interval === "day" ? null : analyzeTimeframePatterns(periodCandles, interval), [interval, intervalChart]);
  const intervalRequest = useMemo(() => !requestedIndicator || interval === "day" ? requestedIndicator
    : { ...requestedIndicator, date: requestedIndicator.date ? dateInPeriod(periodCandles, requestedIndicator.date) : undefined },
    [interval, intervalChart, requestedIndicator]);
  const intervalLast = periodCandles[periodCandles.length - 1];
  const intervalMovePct = closeMovePct(periodCandles);
  const quoteMovePct = interval === "day" ? closeMovePct(viewCandles) : intervalMovePct;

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
  const dayAnalysis = asOfAnalysis ?? patternAnalysis;
  const availableMatches = useMemo(() => availablePatternMatches(dayAnalysis, { ...DEFAULT_PATTERN_OPTIONS, lookback: patternOptions.lookback, recent: parameterSettings.scoreBasis === "comparison" ? 20 : 10 }), [dayAnalysis, patternOptions.lookback, parameterSettings.scoreBasis]);
  const candles = completeCandles(chart);
  const latest = candles[candles.length - 1];
  const dailyFreshness = dailyFreshnessLabel(latest?.date ? candleDateKey(latest.date) : null, expectedSession, publishedPattern.marketCalendar);
  const quoteClose = numberValue(quoteCandle?.close);
  const movePct = closeMovePct(candles);
  const foreignAverage = pickForeignAverage(chart);
  const atr = detail?.atr_definition === "wilder_true_range_14_v1" ? numberValue(detail.atr) : null;
  const chartReady = candles.length >= MIN_RENDERABLE_CANDLES;
  const disclosureRows = [...(disclosures?.disclosures || [])]
    .filter((item) => Boolean(String(item?.title || "").trim()))
    .sort((left, right) => disclosureDateKey(right.received_at).localeCompare(disclosureDateKey(left.received_at)))
    .slice(0, 8);
  const fromSearch = ["industry", "pattern", "quick_pattern", "condition", "rule", "compare", "event", "period_shape"].some((key) => originalSearch.has(key)) || Boolean(originalOptions.kind || originalOptions.facts.length || originalOptions.setups.length);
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
  const rsiDate = publishedPattern.searchHistory?.dates.slice(-1)[0];
  const latestRsi = publishedPattern.searchHistory?.columns.rsi14?.slice(-1)[0];
  const rawSearchEvidence = useMemo(() => buildSearchChartEvidence(chart, publishedPattern.facts, patternAnalysis, originalOptions, originalSearch, { values: { ...detailData, ...detail, quality_score: scores?.qualityScore ?? detail?.quality_score, total_score: scores ? scores.totalScore : null, chart_type_score: scores ? scores.chartTypeScore : null, trend_structure_score: scores ? scores.trendStructureScore : null, rs_score: scores?.leadLagScore ?? detail?.rs_score }, scannerValues: scannerMatch?.metricValues, history: searchHistory, currentHistory: publishedPattern.searchHistory, selectedDates: searchMatchDates }),
    [chart, publishedPattern.facts, searchHistory, publishedPattern.searchHistory, searchMatchDates, patternAnalysis, originalOptions, originalSearch, detailData, detail, scores?.qualityScore, scores?.totalScore, scores?.chartTypeScore, scores?.trendStructureScore, scores?.leadLagScore, scannerMatch?.metricValues]);
  const initialIndicatorMatch = rawSearchEvidence.items.find(item => searchIndicatorField(item.id) && item.selectedDate);
  const initialIndicatorDate = initialIndicatorMatch?.selectedDate;
  const initialIndicatorField = searchIndicatorField(initialIndicatorMatch?.id ?? "");
  useEffect(() => {
    if (initialIndicatorDate && initialIndicatorField) setRequestedIndicator(current => ({ fields: current?.fields ?? [initialIndicatorField], focus: initialIndicatorField, date: initialIndicatorDate }));
  }, [initialIndicatorDate, initialIndicatorField]);
  const searchEvidence = useMemo(() => ({ ...rawSearchEvidence, items: groupCurrentPriceEvidence(groupRecommendationSearchEvidence(rawSearchEvidence.items,
    chart, publishedPattern.facts, patternAnalysis,
    !scannerMatch || scannerMatch.snapshotAsOf === publishedPattern.scannerAsOf ? recommendationRow : undefined,
    originalOptions.lookback, originalSearch)) }),
    [rawSearchEvidence, chart, publishedPattern.facts, publishedPattern.scannerAsOf, patternAnalysis, recommendationRow, scannerMatch, originalOptions.lookback, originalSearch]);
  const otherConditions = remainingSearchConditions(originalOptions, originalSearch, searchEvidence.items, scannerMatch?.conditions,
    recommendationSnapshot.data?.rows.find(row => row.code === code));
  const dailyAnalysisItems = useMemo<SearchChartEvidence[]>(() => [...availableMatches.map((match) => {
    const id = `analysis:pattern:${match.id}`;
    const source = asOf ? viewSource : chart;
    const evidence = patternEvidence(match, source);
    return { id, patternKind: match.kind, label: PATTERN_LABELS[match.kind], help: PATTERN_EXPLANATIONS[match.kind], details: match.explanation, explanation: evidence.summary, compactSummary: evidence.compactSummary, observations: evidence.observations,
      overlay: observedPatternOverlay(match, source) };
  }), ...(asOf ? [] : buildRecommendationEvidence(chart, publishedPattern.facts, patternAnalysis, recommendationRow, patternOptions.lookback))],
    [availableMatches, asOf, viewSource, chart, publishedPattern.facts, patternAnalysis, recommendationRow, patternOptions.lookback]);
  const analysisItems = intervalPatterns?.items ?? dailyAnalysisItems;
  const visibleEvidenceItems = interval === "day" ? [...searchEvidence.items, ...analysisItems] : analysisItems;
  // Search and analysis share a saved event only when its actual identity matches.
  const overlayKey = (id: string) => [...searchEvidence.items, ...analysisItems, ...(searchedPeriodPatterns?.items ?? [])].find(item => item.id === id)?.overlay?.id || id;
  const searchedPeriodPatterns = useMemo(() => periodSearch ? analyzeTimeframePatterns(
    aggregateChart(displayChart || chart || {}, periodSearch.interval, publishedPattern.marketCalendar).candles as PeriodCandle[], periodSearch.interval) : null,
    [periodSearch, displayChart, chart, publishedPattern.marketCalendar]);
  const requestedPeriodMatch = searchedPeriodPatterns && periodSearch && historyStatus !== "loading" && historyStatus !== "failed"
    ? matchingPeriodPattern({ [periodSearch.interval]: searchedPeriodPatterns.analysis }, periodSearch) : undefined;
  const periodMatchVerified = Boolean(requestedPeriodMatch && (!originalSearch.get("period_match") || requestedPeriodMatch.id === originalSearch.get("period_match"))
    && (!originalSearch.get("period_asof") || requestedPeriodMatch.asOf === originalSearch.get("period_asof"))
    && (!originalSearch.get("period_source") || originalSearch.get("period_source") === (displayChart ? historySourceSha256 : publishedPattern.chartSha256)));
  const searchedPeriodItems = periodMatchVerified ? searchedPeriodPatterns?.items.filter(item => item.id === `analysis:pattern:${periodSearch?.interval}:${requestedPeriodMatch?.id}`) ?? [] : [];
  const defaultOverlayVisible = (id: string) => periodMatchVerified && id === `analysis:pattern:${periodSearch?.interval}:${requestedPeriodMatch?.id}`
    || searchEvidence.items.some((item) => overlayKey(item.id) === overlayKey(id) && item.overlay);
  const focusedOverlayKey = focusedOverlay?.interval === interval ? focusedOverlay.key : null;
  const isOverlayVisible = (id: string) => focusedOverlayKey ? overlayKey(id) === focusedOverlayKey : overlayVisibility[overlayKey(id)] ?? defaultOverlayVisible(id);
  const hiddenItems = (items: SearchChartEvidence[]) => new Set(items.filter((item) => !isOverlayVisible(item.id)).map((item) => item.id));
  const showConditions = (items: SearchChartEvidence[], hidden: Set<string>) => {
    // A checkbox changes only its own choice; temporary focus must not save other hidden rows.
    const changed = items.filter(item => !hidden.has(item.id) !== isOverlayVisible(item.id));
    setFocusedOverlay(null);
    setOverlayVisibility(previous => {
      const next = { ...previous };
      for (const item of changed) next[overlayKey(item.id)] = !hidden.has(item.id);
      return next;
    });
  };
  const overlayLegendItems = visibleEvidenceItems.filter((item, index, all) => all.findIndex(other => overlayKey(other.id) === overlayKey(item.id)) === index)
    // A past-date view omits drawings whose anchors were observed after that date.
    .flatMap((item) => item.overlay && hasPriceGeometry(item) && (!asOf || anchoredBy(item.overlay, asOf)) && (isOverlayVisible(item.id) || Object.prototype.hasOwnProperty.call(overlayVisibility, overlayKey(item.id)))
      ? [{ ...item.overlay, id: overlayKey(item.id), legendLabel: item.overlay.legendLabel || item.label, readouts: undefined, visible: isOverlayVisible(item.id) }] : []);
  const searchOverlays = overlayLegendItems.filter(item => item.visible);
  const toggleOverlay = (id: string) => {
    const visible = isOverlayVisible(id);
    setFocusedOverlay(null);
    setOverlayVisibility(previous => ({ ...previous, [overlayKey(id)]: !visible }));
  };
  const score = scores?.totalScore ?? null;
  const weights = normalizeWeightMap(parameterSettings.mainWeights);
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
      if (event.key === "Escape" && !event.defaultPrevented) { event.preventDefault(); closeRail(); return; }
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
      <DetailAdBanner stockCode={code} className="mobile-chart-bottom-ad" />
      <div
        className={`stock-full-chart-layout${splitChart ? " is-split" : ""}${infoOpen ? "" : " is-info-collapsed"}${isInfoRailResizing ? " is-info-rail-resizing" : ""}`}
        style={{ "--stock-full-chart-rail-width": `${infoRailWidth}px`, ...Object.fromEntries(Object.entries(evidenceLineColors).map(([key, value]) => [`--chart-${key}-color`, value])) } as CSSProperties}
      >
        <div className={`stock-chart-panes${splitChart ? " is-split" : ""}`}>
        <section className="stock-full-chart-canvas" aria-label="가격 차트">
          {chartReady ? (
            <>
              <StockPriceChart
                key={`${code}:${interval}`}
                candleLabel={INTERVAL_LABELS[interval]}
                requestedIndicator={intervalRequest}
                chart={interval === "day" && !asOf ? { ...intervalChart, box_upper: numberValue(detail?.box_upper), box_lower: numberValue(detail?.box_lower) } : intervalChart}
                disclosureDates={disclosureRows.filter((item) => !asOf || disclosureDateKey(item.received_at) <= asOf).map((item) => interval === "day" ? item.received_at : dateInPeriod(periodCandles, item.received_at) || "").filter(Boolean)}
                onViewUntil={viewUntil}
                stockCode={interval === "day" ? code : `${code}:${interval}`}
                annotationsEnabled
                activePeriod={interval === "day" ? activePeriod : 120}
                onPeriodChange={interval === "day" ? onPeriodChange : () => undefined}
                availableWindows={[60, 120, 240].filter((period) => !chart?.static_fallback || period <= (chart?.candles?.length || 0))}
                historyStatus={historyStatus}
                onHistoryRetry={onHistoryRetry}
                workspaceMode
                mobileMode={isMobileChart}
                searchOverlays={searchOverlays}
                overlayLegendItems={overlayLegendItems}
                onLineColorsChange={setEvidenceLineColors}
                onToggleOverlay={toggleOverlay}
                toolbarStart={<>
                  <button type="button" className="stock-full-chart-exit" onClick={onExit} aria-label="종목검색으로 돌아가기"><span aria-hidden="true">←</span> 종목검색</button>
                  <div className="chart-interval-controls">
                    <select aria-label="봉 간격" value={interval} onChange={event => { setFocusedOverlay(null); setInterval(event.target.value as ChartInterval); }}>
                      {(["day", "week", "month"] as ChartInterval[]).map(value => <option key={value} value={value}>{INTERVAL_LABELS[value]}</option>)}
                    </select>
                  </div>
                  <button type="button" className="chart-split-toggle" aria-pressed={splitChart} title="다른 종목이나 다른 봉을 옆에 띄워 비교" onClick={() => { setSplitChart(value => !value); if (!splitChart) setInfoOpen(false); }}>
                    <svg aria-hidden="true" viewBox="0 0 16 16" width="16" height="16"><rect x="1.5" y="2.5" width="13" height="11" rx="1.5" /><path d="M8 2.5v11" /></svg>비교
                  </button>
                </>}
                plotLegend={<>
                  <div className="chart-stock-heading"><strong>{detail?.name || chart?.name || code}</strong><span>{detail?.code || chart?.code || code} · {INTERVAL_LABELS[interval]}</span></div>
                  {interval !== "day" && intervalLast ? <span className="chart-period-help"><span className="chart-period-status" role="status">{displayPatternDate(intervalLast.periodStart)}~{displayPatternDate(intervalLast.periodEnd)} · {intervalLast.complete ? "마감" : "마감 전 · 수록 자료 기준"}</span><PublicInfoHint label="봉 간격" detail="주봉은 한 주, 월봉은 한 달의 첫 시가·최고가·최저가·마지막 종가와 거래량 합계입니다. 이동평균과 보조지표의 기간은 선택한 봉 수입니다. 패턴은 마감된 봉으로 다시 찾으며 진행 중인 봉은 제외합니다. 주·월봉 패턴도 검색할 수 있으며, 지표 검색·점수·매매 판단은 일봉 기준입니다. 자료가 짧으면 지표나 패턴이 나오지 않을 수 있습니다.">ⓘ</PublicInfoHint></span> : null}
                  <div className="stock-full-chart-quote" aria-label="최근 장 마감 가격">
                    <strong>{quoteClose === null ? "종가 미관측" : `${formatNumber(quoteClose, 0)}원`}</strong>
                    {quoteMovePct !== null ? <span title={interval === "day" ? "전일 종가 대비" : "이전 봉 종가 대비"} className={quoteMovePct >= 0 ? "is-positive" : "is-negative"}>{quoteMovePct > 0 ? "+" : ""}{formatNumber(quoteMovePct, 2)}%</span> : null}
                    <span className="chart-stock-date">{displayDate(quoteCandle?.date)} 종가</span>
                    {!asOf && !publishedPattern.loading && dailyFreshness ? <span className="chart-data-delay" role="status" title={expectedSession ? `최신 완료 거래일 ${displayPatternDate(expectedSession)}` : "거래일 달력을 확인할 수 없습니다"}>{dailyFreshness}</span> : null}
                  </div>
                  {asOf ? <ChartReplayControls playing={playing} speed={replaySpeed} bars={replayBars} onPlayingChange={setPlaying} onSpeedChange={setReplaySpeed} onBarsChange={setReplayBars}
                    onStep={() => { setPlaying(false); stepReplay(); }} onExit={() => setAsOf(null)} /> : null}
                </>}
                toolbarActions={isMobileChart ? <>
                  {fromSearch && <button type="button" className="chart-search-results-trigger" aria-expanded={infoOpen && infoTab === "results"} aria-controls="stock-full-chart-results-panel" onClick={() => openRail("results")}>검색결과</button>}
                  <button type="button" aria-expanded={infoOpen && infoTab === "analysis"} aria-controls="stock-full-chart-analysis-panel" onClick={() => openRail("analysis")}>차트분석</button>
                  <button type="button" aria-expanded={infoOpen && infoTab === "info"} aria-controls="stock-full-chart-info-panel" onClick={() => openRail("info")}>종목정보</button>
                </> : <button type="button" className="chart-panel-trigger" aria-label="정보 패널 열기" title="종목정보·차트분석·검색결과" aria-expanded={infoOpen} aria-controls="stock-full-chart-rail-body" onClick={() => openRail(infoTab)}><span aria-hidden="true">+</span></button>}
              />
            </>
          ) : (
            <div className="stock-full-chart-loading">
              <button type="button" className="stock-full-chart-exit" onClick={onExit}>← 종목검색</button>
              <strong>{chartError ? "일봉 차트 자료를 불러오지 못했습니다" : "분석 자료 불러오는 중"}</strong>
              {chartError ? <button type="button" onClick={onChartRetry}>다시 불러오기</button> : <span>장 마감 일봉</span>}
            </div>
          )}
        </section>
        {splitChart && <SplitChartPane primaryCode={code} primaryName={detail?.name || chart?.name || code} primaryChart={displayChart || chart} primaryHistoryStatus={historyStatus} onPrimaryRetry={onHistoryRetry} calendar={publishedPattern.marketCalendar} mobile={isMobileChart} asOf={asOf} onClose={() => setSplitChart(false)} />}
        </div>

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
              const tabs: ("results" | "analysis" | "info")[] = fromSearch ? ["results", "analysis", "info"] : ["analysis", "info"];
              const next = event.key === "Home" ? tabs[0] : event.key === "End" ? tabs[tabs.length - 1] : tabs[(tabs.indexOf(infoTab) + (event.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
              setInfoTab(next); setInfoOpen(true); event.currentTarget.querySelector<HTMLButtonElement>(`#stock-full-chart-${next}-tab`)?.focus();
            }}>
              {fromSearch && <button type="button" id="stock-full-chart-results-tab" role="tab" aria-selected={infoTab === "results"} aria-controls="stock-full-chart-results-panel" tabIndex={infoTab === "results" ? 0 : -1} onClick={() => { setInfoTab("results"); setInfoOpen(true); }}>검색결과</button>}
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
                  <SearchResultsPanel dailyRequested={Boolean(originalOptions.kind || originalOptions.facts.length || originalOptions.setups.length || ["pattern", "quick_pattern", "condition", "rule", "compare", "event"].some(key => originalSearch.has(key)))} interval={interval} onIntervalChange={value => { setFocusedOverlay(null); setInterval(value); }}
                    focusedId={focusedOverlayKey} onShowOnly={(id, target) => {
                      const key = overlayKey(id);
                      setInterval(target);
                      setFocusedOverlay(current => current?.key === key && current.interval === target ? null : { key, interval: target });
                    }}
                    period={periodSearch ? { interval: periodSearch.interval, items: searchedPeriodItems, hidden: hiddenItems(searchedPeriodItems), loading: historyStatus === "loading", verified: periodMatchVerified, label: periodFilterLabel(periodSearch), onChange: hidden => showConditions(searchedPeriodItems, hidden) } : undefined} items={searchEvidence.items} hidden={hiddenItems(searchEvidence.items)} onChange={(hidden) => { setInterval("day"); showConditions(searchEvidence.items, hidden); }}
                    onSelectDate={(id, date) => {
                      setInterval("day");
                      setSearchMatchDates(previous => ({ ...previous, [id]: date }));
                      if (asOf) setAsOf(canViewUntil(fullSource, date) ? candleDateKey(date) : null);
                      const field = searchIndicatorField(id);
                      if (field) setRequestedIndicator(current => ({ fields: [...new Set([...(current?.fields ?? []), field])], focus: field, date }));
                    }}
                    asOf={displayPatternDate(searchHistory?.dates[searchHistory.dates.length - 1] || latest?.date)} loading={evidenceLoading} error={chartError || patternAnalysis.status === "invalid"} onRetry={() => { if (chartError) onChartRetry(); else publishedPattern.retry(); }} otherConditions={otherConditions} />
                </div>
                <div id="stock-full-chart-analysis-panel" role="tabpanel" aria-labelledby="stock-full-chart-analysis-tab" hidden={infoTab !== "analysis"}>
                  {interval !== "day" ? <p className="search-results-status" data-timeframe-analysis={interval}>{INTERVAL_LABELS[interval]} 분석 · {displayPatternDate(intervalPatterns?.analysis.asOf)}까지 마감된 봉 · 점수 미반영{intervalLast && !intervalLast.complete ? " · 진행 중인 봉 제외" : ""}</p> : null}
                  <ChartAnalysisPanel recommendationStatus={interval !== "day" || asOf || evidenceLoading ? undefined : recommendationStatus} onRecommendationRetry={recommendationStatus && !asOf && !recommendationSnapshot.isPending ? () => { publishedPattern.retry(); void recommendationSnapshot.refetch(); } : undefined} analysis={intervalPatterns?.analysis ?? dayAnalysis} items={analysisItems} hidden={hiddenItems(analysisItems)} onChange={hidden => showConditions(analysisItems, hidden)} loading={interval === "day" ? !asOf && evidenceLoading : historyStatus === "loading"} onRetry={interval === "day" ? () => { publishedPattern.retry(); void recommendationSnapshot.refetch(); } : historyStatus === "failed" ? onHistoryRetry : undefined} />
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
                { key: "chart-type-score", label: helpLabel(`차트 점수 ${formatNumber(weights.chart_type, 0)}%`, CHART_SCORE_HELP), value: displayNumber(scores?.chartTypeScore, 1) },
                { key: "trend-structure-score", label: helpLabel(`추세·가격 위치 ${formatNumber(weights.trend_structure, 0)}%`, TREND_SCORE_HELP), value: displayNumber(scores?.trendStructureScore, 1) },
                { key: "stability", label: helpLabel(`거래 품질 ${formatNumber(weights.quality, 0)}%`, RAIL_HELP.stability), value: displayNumber(scores?.qualityScore, 1) },
                { key: "short-loan-penalty", label: helpLabel("공매도·대차 감점", RAIL_HELP.shortLoanPenalty), value: anomalyPenalty === null ? "미관측" : anomalyPenalty > 0 ? `-${formatNumber(anomalyPenalty, 1)}점` : "0.0점" },
              ]}
            />
            {scores && detail && <>
              <PublicScoreExplanation title="종합점수 계산" rows={totalExplanation(scores, parameterSettings)} />
              <PublicScoreExplanation title="선행·후행 점수 근거" rows={leadLagExplanation(detail)} detail={LEAD_LAG_FORMULA} />
              <PublicScoreExplanation title="거래 품질 점수 근거" rows={qualityExplanation(detail, parameterSettings.qualityWeights)} detail="ATR은 0%보다 크고 3%보다 작을 때 (1 − ATR ÷ 3) × 100점입니다. 거래량은 평소의 1.2배에서 100점이며 0.5~3배 밖은 0점입니다. 미관측 항목은 제외하고 관측된 항목에 비중을 재배분합니다." />
              <PublicScoreExplanation title="공매도·대차 감점 근거" rows={penaltyExplanation(detail, parameterSettings)} />
            </>}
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
                { key: "rsi14", label: helpLabel("최근 공개 RSI(14)", NUMERIC_FIELD_CONFIG.rsi14.detail), value: <span>
                  {latestRsi == null ? "자료 부족 · 검색 자료 갱신 필요" : `${formatNumber(latestRsi, 2)} · ${rsiReading(latestRsi)} · ${displayPatternDate(rsiDate ?? "")}`}
                </span> },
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
                { key: "open", label: "시가", value: displayPrice(latest?.open) },
                { key: "high-low", label: "고가 / 저가", value: `${displayPrice(latest?.high)} / ${displayPrice(latest?.low)}` },
                { key: "volume", label: "거래량", value: numberValue(latest?.volume) === null ? "미관측" : formatInteger(latest?.volume) },
                { key: "box-upper", label: helpLabel("40거래일 박스 상단", RAIL_HELP.boxUpper), value: boxLevelText(detail?.box_upper, detail?.box_status) },
                { key: "box-lower", label: helpLabel("40거래일 박스 하단", RAIL_HELP.boxLower), value: boxLevelText(detail?.box_lower, detail?.box_status) },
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
                <span>{disclosures === undefined ? "불러오는 중" : disclosures === null ? "자료 미제공" : `${disclosureRows.length}건`}</span>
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
              <p className="stock-full-chart-footnote">{disclosures === undefined ? "공시 자료 불러오는 중…" : disclosures === null ? "공시 자료를 제공하지 않습니다. DART에서 확인하세요." : "최근 공시 없음"}</p>
            )}
          </section>
          </div>
                </div>
              </div>
            </>
        </aside>
      </div>
    </div>
  );
}
