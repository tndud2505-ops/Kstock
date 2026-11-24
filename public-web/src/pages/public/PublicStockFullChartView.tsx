import { readPeriodPattern, matchingPeriodPattern, periodFilterLabel } from "../../features/chartPatterns/timeframeSearch";
import { WatchlistButton } from "../../features/savedResearch/WatchlistButton";
import { SplitChartPane } from "../../features/chartPatterns/SplitChartPane";
import { aggregateChart, dateInPeriod, INTERVAL_LABELS, type ChartInterval, type PeriodCandle } from "@shared/components/chartTimeframe";
import { analyzeTimeframePatterns } from "../../features/chartPatterns/timeframePatterns";
import { useQuery } from "@tanstack/react-query";
import { fetchScannerSnapshot, PUBLIC_SCAN_SNAPSHOT_QUERY_KEY } from "../../api/signalsApi";
import { factsMatchRow } from "../../features/chartPatterns/publishedAnalysis";
import { buildRecommendationEvidence, groupRecommendationSearchEvidence, combineRecommendationEvidence } from "../../features/chartPatterns/recommendationEvidence";
import { useEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent as ReactKeyboardEvent, type PointerEvent as ReactPointerEvent } from "react";
import { normalizePublicStockDetail, publicShortTradeValueRatio } from "@shared/adapters/publicReadModels";
import { StockPriceChart } from "@shared/components/StockPriceChart";
import { searchIndicatorField, type SearchIndicatorRequest, type SearchIndicatorField } from "@shared/components/chartIndicators";
import type { PublicAnomalySummary } from "@shared/types/publicAnomaly";
import type { PublicStockChart, PublicStockCandle, PublicStockDisclosurePayload, PublicStockDetail, PublicStockIndustryPerformance } from "@shared/types/publicStocks";
import { formatNumber } from "@shared/utils/formatters";
import { hasReadablePublicCandidateScoreModel } from "@shared/utils/dailyLeadLagScore";
import {
  computePublicAnomalyPenaltyMetrics,
} from "@shared/utils/anomalySimulationSettings";
import { PUBLIC_PARAMETER_SETTINGS_EVENT, effectivePublicScore, readPublicParameterSettings, type PublicParameterSettings } from "@shared/utils/publicParameterSettings";
import { disclosureDateKey } from "@shared/utils/publicDisclosures";
import { PublicInfoHint } from "@shared/components/PublicInfoHint";
import { StockInfoPanel } from "../../features/chartPatterns/StockInfoPanel";
import { HouseAdBanner } from "../../app/HouseAdBanner";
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


function readStoredInterval(key: string): ChartInterval | null {
  try {
    const value = window.sessionStorage.getItem(key);
    return value === "day" || value === "week" || value === "month" ? value : null;
  } catch { return null; }
}

function numberValue(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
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

function lastTradedCandle(candles: PublicStockCandle[]) {
  for (let index = candles.length - 1; index >= 0; index -= 1) {
    if ((numberValue(candles[index]?.volume) ?? 0) > 0) return candles[index];
  }
  return undefined;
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

export function PublicStockFullChartView({
  code,
  embedded = false,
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
  industryPerformance, industryState,
  anomalySummary,
  defaultParameterSettings,
  profileFingerprint,
  activePeriod,
  onPeriodChange,
  onExit,
  exitLabel = "종목검색",
}: {
  code: string;
  embedded?: boolean;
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
  industryState?: string;
  anomalySummary?: PublicAnomalySummary | null;
  defaultParameterSettings: PublicParameterSettings;
  profileFingerprint?: string;
  activePeriod: number;
  onPeriodChange: (period: number) => void;
  onExit: () => void;
  exitLabel?: string;
}) {
  const detail = normalizePublicStockDetail(detailData);
  const [periodSearch] = useState(() => readPeriodPattern(new URLSearchParams(searchQuery)));
  // Without a search context, keep the interval this tab last chose for this stock across refresh/back.
  const intervalKey = `kstock-chart-interval:${code}`;
  const [interval, setInterval] = useState<ChartInterval>(() => periodSearch?.interval ?? (searchQuery.replace(/^\?/, "") ? null : readStoredInterval(intervalKey)) ?? "day");
  useEffect(() => {
    try { window.sessionStorage.setItem(intervalKey, interval); } catch { /* Storage is optional. */ }
  }, [intervalKey, interval]);
  const [splitChart, setSplitChart] = useState(false);
  const [originalSearch] = useState(() => new URLSearchParams(searchQuery));
  const [requestedIndicator, setRequestedIndicator] = useState<SearchIndicatorRequest | undefined>(() => {
    const fields = [...new Set([...originalSearch.getAll("rule"), ...originalSearch.getAll("event")].map(searchIndicatorField).filter((field): field is SearchIndicatorField => Boolean(field)))];
    return fields.length ? { fields, focus: fields[0] } : undefined;
  });
  const originalOptions = useMemo(() => readPatternOptions(originalSearch), [originalSearch]);
  const [overlaySelection, setOverlaySelection] = useState<Record<string, boolean>>({});
  const [overlayVisibility, setOverlayVisibility] = useState<Record<string, boolean>>({});
  const [focusedOverlay, setFocusedOverlay] = useState<{ key: string; interval: ChartInterval } | null>(null);
  const [evidenceLineColors, setEvidenceLineColors] = useState<Record<string, string>>({});
  const [parameterSettings, setParameterSettings] = useState(
    () => readPublicParameterSettings(defaultParameterSettings, profileFingerprint),
  );
  const publishedPattern = usePublishedPatternDetail(code, patternOptions, chart, parameterSettings.scoreBasis === "comparison", Boolean(periodSearch && !displayChart && !historyStatus));
  // Past-date view: every chart calculation below uses only closes up to asOf.
  const [asOf, setAsOf] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const [replaySpeed, setReplaySpeed] = useState(1);
  const [replayBars, setReplayBars] = useState(1);
  const fullSource = displayChart || chart;
  const viewSource = useMemo(() => chartUntil(fullSource, asOf), [fullSource, asOf]);
  const viewCandles = completeCandles(asOf ? viewSource : chart);
  const quoteCandle = viewCandles[viewCandles.length - 1];
  // A zero-volume bar repeats the exchange reference price, e.g. during a trading halt.
  const quoteNoTrade = numberValue(quoteCandle?.volume) === 0;
  const lastTraded = quoteNoTrade ? lastTradedCandle(completeCandles(viewSource)) : undefined;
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
  const quoteClose = numberValue(quoteCandle?.close);
  const movePct = closeMovePct(candles);
  const foreignAverage = pickForeignAverage(chart);
  const chartReady = candles.length >= MIN_RENDERABLE_CANDLES;
  const disclosureRows = [...(disclosures?.disclosures || [])]
    .filter((item) => Boolean(String(item?.title || "").trim()))
    .sort((left, right) => disclosureDateKey(right.received_at).localeCompare(disclosureDateKey(left.received_at)));
  const fromSearch = ["industry", "pattern", "quick_pattern", "condition", "rule", "compare", "event", "period_shape"].some((key) => originalSearch.has(key)) || Boolean(originalOptions.kind || originalOptions.facts.length || originalOptions.setups.length);
  const [isMobileChart, setIsMobileChart] = useState(() => window.matchMedia("(max-width: 900px)").matches);
  const [infoOpen, setInfoOpen] = useState(() => !window.matchMedia("(max-width: 900px)").matches);
  const [infoTab, setInfoTab] = useState<"info" | "analysis" | "results">(fromSearch ? "results" : "analysis");
  const railRef = useRef<HTMLElement>(null);
  const [infoRailWidth, setInfoRailWidth] = useState(DEFAULT_INFO_RAIL_WIDTH);
  const [isInfoRailResizing, setIsInfoRailResizing] = useState(false);
  const anomalySettings = parameterSettings.anomaly;
  const scores = detail && hasReadablePublicCandidateScoreModel(detail) ? effectivePublicScore(detail, parameterSettings, recommendationRow ? publishedPattern.comparison : undefined) : null;
  const [searchMatchDates, setSearchMatchDates] = useState<Record<string, string>>({});
  const searchHistory = scannerMatch?.history || publishedPattern.searchHistory;
  const rsiDate = publishedPattern.searchHistory?.dates.slice(-1)[0];
  const latestRsi = publishedPattern.searchHistory?.columns.rsi14?.slice(-1)[0];
  const rawSearchEvidence = useMemo(() => buildSearchChartEvidence(fullSource, publishedPattern.facts, patternAnalysis, originalOptions, originalSearch, { values: { ...detailData, ...detail, quality_score: scores?.qualityScore ?? detail?.quality_score, total_score: scores ? scores.totalScore : null, chart_type_score: scores ? scores.chartTypeScore : null, trend_structure_score: scores ? scores.trendStructureScore : null, rs_score: scores?.leadLagScore ?? detail?.rs_score }, scannerValues: scannerMatch?.metricValues, history: searchHistory, currentHistory: publishedPattern.searchHistory, selectedDates: searchMatchDates }),
    [fullSource, publishedPattern.facts, searchHistory, publishedPattern.searchHistory, searchMatchDates, patternAnalysis, originalOptions, originalSearch, detailData, detail, scores?.qualityScore, scores?.totalScore, scores?.chartTypeScore, scores?.trendStructureScore, scores?.leadLagScore, scannerMatch?.metricValues]);
  const initialIndicatorMatch = rawSearchEvidence.items.find(item => searchIndicatorField(item.id) && item.selectedDate);
  const initialIndicatorDate = initialIndicatorMatch?.selectedDate;
  const initialIndicatorField = searchIndicatorField(initialIndicatorMatch?.id ?? "");
  useEffect(() => {
    if (initialIndicatorDate && initialIndicatorField) setRequestedIndicator(current => ({ fields: current?.fields ?? [initialIndicatorField], focus: initialIndicatorField, date: initialIndicatorDate }));
  }, [initialIndicatorDate, initialIndicatorField]);
  const searchEvidence = useMemo(() => ({ ...rawSearchEvidence, items: combineRecommendationEvidence(groupCurrentPriceEvidence(groupRecommendationSearchEvidence(rawSearchEvidence.items,
    chart, publishedPattern.facts, patternAnalysis,
    !scannerMatch || scannerMatch.snapshotAsOf === publishedPattern.scannerAsOf ? recommendationRow : undefined,
    originalOptions.lookback, originalSearch))) }),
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
  const analysisItems = intervalPatterns?.items ?? combineRecommendationEvidence(dailyAnalysisItems).map(item => item.components ? searchEvidence.items.find(searched => searched.id === item.id) ?? item : item);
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
  const defaultOverlaySelected = (id: string) => periodMatchVerified && id === `analysis:pattern:${periodSearch?.interval}:${requestedPeriodMatch?.id}`
    || searchEvidence.items.some(item => overlayKey(item.id) === overlayKey(id));
  const isOverlaySelected = (id: string) => overlaySelection[overlayKey(id)] ?? defaultOverlaySelected(id);
  const focusedOverlayKey = focusedOverlay?.interval === interval ? focusedOverlay.key : null;
  const isOverlayVisible = (id: string) => isOverlaySelected(id) && (focusedOverlayKey ? overlayKey(id) === focusedOverlayKey : overlayVisibility[overlayKey(id)] ?? true);
  const hiddenItems = (items: SearchChartEvidence[]) => new Set(items.filter(item => !isOverlayVisible(item.id)).map(item => item.id));
  const visibilityAfterFocus = (previous: Record<string, boolean>) => focusedOverlayKey
    ? { ...previous, ...Object.fromEntries(visibleEvidenceItems.map(item => [overlayKey(item.id), isOverlayVisible(item.id)])) }
    : previous;
  const showConditions = (items: SearchChartEvidence[], hidden: Set<string>) => {
    const changed = items.filter(item => !hidden.has(item.id) !== isOverlayVisible(item.id));
    setFocusedOverlay(null);
    setOverlaySelection(previous => {
      const next = { ...previous };
      for (const item of changed) next[overlayKey(item.id)] = !hidden.has(item.id);
      return next;
    });
    setOverlayVisibility(previous => {
      const next = { ...visibilityAfterFocus(previous) };
      for (const item of changed) next[overlayKey(item.id)] = !hidden.has(item.id);
      return next;
    });
  };
  const overlayLegendItems = visibleEvidenceItems.filter((item, index, all) => all.findIndex(other => overlayKey(other.id) === overlayKey(item.id)) === index)
    .flatMap(item => (hasPriceGeometry(item) || Boolean(searchIndicatorField(item.id))) && isOverlaySelected(item.id) && (!asOf || !item.overlay || anchoredBy(item.overlay, asOf))
      ? [{ paths: [], marks: [], color: "#3567cc", ...item.overlay, id: overlayKey(item.id), label: item.label, legendLabel: item.label.replace(/ · 최근.*$/, ""), readouts: hasPriceGeometry(item) || searchIndicatorField(item.id) ? undefined : item.overlay?.readouts, visible: isOverlayVisible(item.id) }] : []);
  const searchOverlays = overlayLegendItems.filter(item => item.visible);
  const toggleOverlay = (id: string) => {
    const visible = isOverlayVisible(id);
    setFocusedOverlay(null);
    setOverlayVisibility(previous => ({ ...visibilityAfterFocus(previous), [overlayKey(id)]: !visible }));
  };
  const infoRailResizeRef = useRef<InfoRailResizeSession | null>(null);
  const openRail = (tab: "info" | "analysis" | "results") => {
    document.querySelectorAll<HTMLDetailsElement>(".stock-full-chart-canvas details.chart-tools-menu[open]").forEach((menu) => { menu.open = false; });
    setInfoTab(tab); setInfoOpen(true);
    requestAnimationFrame(() => {
      railRef.current?.querySelector<HTMLButtonElement>(`#stock-full-chart-${tab}-tab`)?.focus({ preventScroll: true });
      if (isMobileChart) railRef.current?.scrollIntoView({ block: "start", behavior: "instant" });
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
    const change = () => { setIsMobileChart(media.matches); };
    media.addEventListener("change", change);
    return () => media.removeEventListener("change", change);
  }, []);
  useEffect(() => {
    if (!isMobileChart || !infoOpen) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !event.defaultPrevented) { event.preventDefault(); closeRail(); return; }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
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
  const displayedShortTradeValueRatio = publicShortTradeValueRatio(shortRow, riskRow, detail);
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
    if (embedded) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previousOverflow;
    };
  }, [embedded]);

  const focusCondition = (id: string, target: ChartInterval) => {
    const key = overlayKey(id);
    if (!isOverlaySelected(id)) setOverlaySelection(previous => ({ ...previous, [key]: true }));
    setInterval(target);
    setFocusedOverlay(current => current?.key === key && current.interval === target ? null : { key, interval: target });
  };
  const allowConditionFocus = overlayLegendItems.filter(item => item.visible).length > 1;
  const searchPanel = <SearchResultsPanel dailyRequested={Boolean(originalOptions.kind || originalOptions.facts.length || originalOptions.setups.length || ["pattern", "quick_pattern", "condition", "rule", "compare", "event"].some(key => originalSearch.has(key)))} interval={interval} onIntervalChange={value => { setFocusedOverlay(null); setInterval(value); }}
                    focusedId={focusedOverlayKey} allowFocus={allowConditionFocus} onShowOnly={focusCondition}
                    period={periodSearch ? { interval: periodSearch.interval, items: searchedPeriodItems, hidden: hiddenItems(searchedPeriodItems), loading: historyStatus === "loading", verified: periodMatchVerified, label: periodFilterLabel(periodSearch), onChange: hidden => showConditions(searchedPeriodItems, hidden) } : undefined} items={searchEvidence.items} hidden={hiddenItems(searchEvidence.items)} onChange={(hidden) => { setInterval("day"); showConditions(searchEvidence.items, hidden); }}
                    onSelectDate={(id, date) => {
                      setInterval("day");
                      setSearchMatchDates(previous => ({ ...previous, [id]: date }));
                      if (asOf) setAsOf(canViewUntil(fullSource, date) ? candleDateKey(date) : null);
                      const field = searchIndicatorField(id);
                      if (field) setRequestedIndicator(current => ({ fields: [...new Set([...(current?.fields ?? []), field])], focus: field, date }));
                    }}
                    asOf={displayPatternDate(searchHistory?.dates[searchHistory.dates.length - 1] || latest?.date)} loading={evidenceLoading} error={chartError || patternAnalysis.status === "invalid"} onRetry={() => { if (chartError) onChartRetry(); else publishedPattern.retry(); }} otherConditions={otherConditions} />;

  return (
    <div
      className="stock-full-chart-view"
      role="region"
      aria-label={`${detail?.name || code} 풀차트 분석`}
      aria-busy={!detail && !detailError}
      data-detail-error={detailError ? "true" : undefined}
    >
      <HouseAdBanner key={code} slot="detail" className="mobile-chart-bottom-ad" />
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
                requestedIndicator={intervalRequest ? { ...intervalRequest, fields: intervalRequest.fields.filter(field => searchEvidence.items.some(item => searchIndicatorField(item.id) === field && isOverlaySelected(item.id) && (overlayVisibility[overlayKey(item.id)] ?? true))) } : undefined}
                chart={interval === "day" && !asOf ? { ...intervalChart, box_upper: numberValue(detail?.box_upper), box_lower: numberValue(detail?.box_lower) } : intervalChart}
                disclosures={disclosureRows.filter((item) => !asOf || disclosureDateKey(item.received_at) <= asOf).map((item) => ({
                  ...item,
                  chartDate: interval === "day" ? item.received_at : dateInPeriod(periodCandles, item.received_at) || "",
                })).filter(item => item.chartDate)}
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
                  <button type="button" className="stock-full-chart-exit" onClick={onExit} aria-label={`${exitLabel}(으)로 돌아가기`}><span aria-hidden="true">←</span> {exitLabel}</button>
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
                  <div className="chart-stock-heading"><WatchlistButton code={code} name={detail?.name || chart?.name || code} /><strong>{detail?.name || chart?.name || code}</strong><span aria-label="종목 코드">{detail?.code || chart?.code || code}</span></div>
                  {interval !== "day" && intervalLast ? <span className="chart-period-help"><span className="chart-period-status" role="status">{displayPatternDate(intervalLast.periodStart)}~{displayPatternDate(intervalLast.periodEnd)} · {intervalLast.complete ? "마감" : "마감 전 · 수록 자료 기준"}</span><PublicInfoHint label="봉 간격" detail="주봉은 한 주, 월봉은 한 달의 첫 시가·최고가·최저가·마지막 종가와 거래량 합계입니다. 이동평균과 보조지표의 기간은 선택한 봉 수입니다. 패턴은 마감된 봉으로 다시 찾으며 진행 중인 봉은 제외합니다. 주·월봉 패턴도 검색할 수 있으며, 지표 검색·점수·매매 판단은 일봉 기준입니다. 자료가 짧으면 지표나 패턴이 나오지 않을 수 있습니다.">ⓘ</PublicInfoHint></span> : null}
                  <div className="stock-full-chart-quote" aria-label="최근 장 마감 가격">
                    <strong>{quoteClose === null ? "종가 미관측" : `${formatNumber(quoteClose, 0)}원`}</strong>
                    {quoteNoTrade ? <span className="chart-stock-date">{displayPatternDate(quoteCandle?.date)} 기준가 · {lastTraded ? `마지막 체결 ${displayPatternDate(lastTraded.date)}` : "거래 없음"}</span> : <>
                      {quoteMovePct !== null ? <span title={interval === "day" ? "전일 종가 대비" : "이전 봉 종가 대비"} className={quoteMovePct >= 0 ? "is-positive" : "is-negative"}>{quoteMovePct > 0 ? "+" : ""}{formatNumber(quoteMovePct, 2)}%</span> : null}
                      <span className="chart-stock-date">{displayPatternDate(quoteCandle?.date)} 종가</span>
                    </>}
                  </div>
                  {asOf ? <ChartReplayControls playing={playing} speed={replaySpeed} bars={replayBars} onPlayingChange={setPlaying} onSpeedChange={setReplaySpeed} onBarsChange={setReplayBars}
                    onExit={() => setAsOf(null)} /> : null}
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
              <button type="button" className="stock-full-chart-exit" onClick={onExit}>← {exitLabel}</button>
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

        <aside ref={railRef} className={`stock-full-chart-rail${infoOpen ? "" : " is-collapsed"}`} role={isMobileChart && infoOpen ? "dialog" : undefined} aria-modal={undefined} aria-label="종목정보와 차트분석 및 검색결과">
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
                  {infoTab === "results" && searchPanel}
                </div>
                <div id="stock-full-chart-analysis-panel" role="tabpanel" aria-labelledby="stock-full-chart-analysis-tab" hidden={infoTab !== "analysis"}>
                  {interval !== "day" ? <p className="search-results-status" data-timeframe-analysis={interval}>{INTERVAL_LABELS[interval]} 분석 · {displayPatternDate(intervalPatterns?.analysis.asOf)}까지 마감된 봉 · 점수 미반영{intervalLast && !intervalLast.complete ? " · 진행 중인 봉 제외" : ""}</p> : null}
                  <ChartAnalysisPanel focusedId={focusedOverlayKey} allowFocus={allowConditionFocus} onShowOnly={id => focusCondition(id, interval)} recommendationStatus={interval !== "day" || asOf || evidenceLoading ? undefined : recommendationStatus} onRecommendationRetry={recommendationStatus && !asOf && !recommendationSnapshot.isPending ? () => { publishedPattern.retry(); void recommendationSnapshot.refetch(); } : undefined} analysis={intervalPatterns?.analysis ?? dayAnalysis} items={analysisItems} hidden={hiddenItems(analysisItems)} onChange={hidden => showConditions(analysisItems, hidden)} loading={interval === "day" ? !asOf && evidenceLoading : historyStatus === "loading"} onRetry={interval === "day" ? () => { publishedPattern.retry(); void recommendationSnapshot.refetch(); } : historyStatus === "failed" ? onHistoryRetry : undefined} />
                </div>
                <div id="stock-full-chart-info-panel" role="tabpanel" aria-labelledby="stock-full-chart-info-tab" hidden={infoTab !== "info"}>
                  <StockInfoPanel code={code} name={detail?.name || code} detail={detail} scores={scores}
                    parameterSettings={parameterSettings} comparison={recommendationRow ? publishedPattern.comparison : undefined}
                    characteristics={<ChartCharacteristics analysis={patternAnalysis} facts={publishedPattern.facts} options={originalOptions} loading={publishedPattern.loading} showStage />}
                    latest={latest} latestRsi={latestRsi} rsiDate={rsiDate} industry={industryPerformance} industryState={industryState} foreignAverage={foreignAverage}
                    risk={{ score: anomalyRiskScore, penalty: anomalyPenalty, ratio: shortTradeRatio, ratio5: shortTradeRatio5d, ratio20: shortTradeRatio20d, value: shortTradeValue, valueRatio: displayedShortTradeValueRatio, value40: shortTradeValue40dMultiple, average: shortAveragePrice, loanChange, loanBalance, date: anomalyAsOfDate }}
                    disclosures={disclosures} mobile={isMobileChart} />
                </div>
              </div>
            </>
        </aside>
      </div>
    </div>
  );
}
