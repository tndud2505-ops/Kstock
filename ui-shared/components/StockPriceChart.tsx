import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
} from "react";
import type { PublicStockCandle, PublicStockChart } from "../types/publicStocks";
import {
  readChartAnnotations,
  writeChartAnnotations,
  type ChartAnnotation,
  type ChartAnnotationAnchor,
  type ChartLineAnnotation,
} from "../utils/chartAnnotations";
import { formatNumber } from "../utils/formatters";
import { ChartIndicatorControls } from "./ChartIndicatorControls";
import { ChartIndicatorPane } from "./ChartIndicatorPane";
import { calculateChartIndicators, indicatorPath, readIndicatorSettings, INDICATOR_STORAGE_KEY, type IndicatorSettings, type IndicatorValues, type OscillatorKind } from "./chartIndicators";

type MaKey = "ma5" | "ma20" | "ma60" | "ma120";
/** Optional public display geometry. This chart does not detect or score patterns. */
export type StockChartOverlay = {
  id: string;
  label: string;
  paths: { points: { date: string; price: number }[]; boundary?: boolean; label?: string }[];
  marks: { date: string; price: number; label: string }[];
};
type IndicatorToggleKey = MaKey | "foreignAvg" | "boxUpper" | "boxLower";
type ChartColorTargetKey = IndicatorToggleKey | "drawing";
type AnnotationTool = "navigate" | "line" | "point";
type PlottedCandle = PublicStockCandle & {
  x: number;
  openY: number;
  highY: number;
  lowY: number;
  closeY: number;
  volumeY: number;
  previousClose: number | null;
  maY: Record<MaKey, number | null>;
};

const WIDTH = 860;
const HEIGHT = 390;
const PADDING = { top: 18, right: 28, bottom: 34, left: 34 };
const VOLUME_HEIGHT = 78;
const MIN_RENDERABLE_CANDLES = 20;
const MIN_VISIBLE = 18;
const DEFAULT_VISIBLE = 54;
const DRAG_THRESHOLD_PX = 4;
const DEFAULT_AVAILABLE_WINDOWS = [60, 120, 240];
const DEFAULT_INDICATOR_TOGGLES: Record<IndicatorToggleKey, boolean> = {
  ma5: true,
  ma20: true,
  ma60: true,
  ma120: true,
  foreignAvg: true,
  boxUpper: true,
  boxLower: true,
};
const CHART_LINE_COLORS_STORAGE_KEY = "kstock.chart.line-colors.v1";
const DEFAULT_LINE_COLORS: Record<ChartColorTargetKey, string> = {
  ma5: "#286fd9",
  ma20: "#16825f",
  ma60: "#c07716",
  ma120: "#7c4bd1",
  foreignAvg: "#0f766e",
  boxUpper: "#1857c7",
  boxLower: "#b94f55",
  drawing: "#286fd9",
};
const MAX_CHART_ANNOTATIONS = 120;

function numberOrNull(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function isHexColor(value: unknown): value is string {
  return typeof value === "string" && /^#[0-9a-f]{6}$/i.test(value);
}

function readChartLineColors() {
  const defaults = { ...DEFAULT_LINE_COLORS };
  if (typeof window === "undefined") return defaults;
  try {
    const raw = window.localStorage.getItem(CHART_LINE_COLORS_STORAGE_KEY);
    if (!raw) return defaults;
    const parsed = JSON.parse(raw) as unknown;
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return defaults;
    const stored = parsed as Record<string, unknown>;
    (Object.keys(defaults) as ChartColorTargetKey[]).forEach((key) => {
      if (isHexColor(stored[key])) defaults[key] = stored[key].toLowerCase();
    });
  } catch {
    return defaults;
  }
  return defaults;
}

function clamp(value: number, min: number, max: number) {
  return Math.min(max, Math.max(min, value));
}

function completeCandles(candles: PublicStockCandle[]) {
  return candles.filter((candle) => numberOrNull(candle.close) !== null);
}

function closeMovePct(candle: PublicStockCandle | null | undefined) {
  const open = numberOrNull(candle?.open);
  const close = numberOrNull(candle?.close);
  if (open === null || close === null || open === 0) return null;
  return ((close - open) / open) * 100;
}

function previousCloseMovePct(candle: PlottedCandle | null | undefined) {
  const previousClose = numberOrNull(candle?.previousClose);
  const close = numberOrNull(candle?.close);
  if (previousClose === null || close === null || previousClose === 0) return null;
  return ((close - previousClose) / previousClose) * 100;
}

function signedPct(value: number | null) {
  if (value === null) return "-";
  return `${value > 0 ? "+" : ""}${formatNumber(value, 2)}%`;
}

function displayPrice(value: number | null | undefined) {
  return formatNumber(value, 0) || "-";
}

function dateLabel(value: string | null | undefined) {
  if (!value) return "-";
  if (/^\d{8}$/.test(value)) return `${value.slice(2, 4)}.${value.slice(4, 6)}.${value.slice(6, 8)}`;
  return value;
}

function disclosureDateKey(value: string | null | undefined) {
  const digits = String(value || "").replace(/\D/g, "");
  return digits.length >= 8 ? digits.slice(0, 8) : "";
}

function buildPath(points: Array<{ x: number; y: number | null }>) {
  let started = false;
  return points
    .map((point) => {
      if (point.y == null) return "";
      const command = started ? "L" : "M";
      started = true;
      return `${command} ${point.x.toFixed(2)} ${point.y.toFixed(2)}`;
    })
    .filter(Boolean)
    .join(" ");
}

function normalizeForeignAvgLevels(value: PublicStockChart["foreign_avg"]) {
  if (value && typeof value === "object" && !Array.isArray(value)) {
    return Object.entries(value).reduce<Record<string, number | null>>((result, [key, raw]) => {
      result[key] = numberOrNull(raw);
      return result;
    }, {});
  }
  return {};
}

function pickPrimaryForeignAvg(levels: Record<string, number | null>) {
  const priority = ["20d", "40d", "5d", "60d", "120d"];
  for (const key of priority) {
    const value = numberOrNull(levels[key]);
    if (value !== null) return { key, value };
  }
  return null;
}

function foreignAvgLabel(key: string | null | undefined) {
  if (key === "5d") return "외국인 5일 매수평균가";
  if (key === "20d") return "외국인 20일 매수평균가";
  if (key === "40d") return "외국인 40일 매수평균가";
  if (key === "60d") return "외국인 60일 매수평균가";
  if (key === "120d") return "외국인 120일 매수평균가";
  return "외국인 기간 매수평균가";
}

function buildChartView(candles: PublicStockCandle[], chart: PublicStockChart | null | undefined, visibleCount: number, offsetFromEnd: number, showVolume: boolean, bands?: Map<string, IndicatorValues>) {
  const complete = completeCandles(candles);
  if (complete.length < MIN_RENDERABLE_CANDLES) return null;

  const count = clamp(visibleCount, MIN_VISIBLE, complete.length);
  const maxOffset = Math.max(0, complete.length - count);
  const offset = clamp(offsetFromEnd, 0, maxOffset);
  const end = complete.length - offset;
  const start = Math.max(0, end - count);
  const shownCandles = complete.slice(start, end);
  const priceHeight = HEIGHT - PADDING.top - PADDING.bottom - (showVolume ? VOLUME_HEIGHT + 20 : 0);
  const volumeTop = PADDING.top + priceHeight + (showVolume ? 20 : 0);
  const volumeBottom = volumeTop + (showVolume ? VOLUME_HEIGHT : 0);
  const plotWidth = WIDTH - PADDING.left - PADDING.right;
  const step = plotWidth / Math.max(shownCandles.length, 1);
  const candleBodyWidth = Math.max(4, Math.min(13, step * 0.58));
  const maKeys: MaKey[] = ["ma5", "ma20", "ma60", "ma120"];
  const foreignAvgValues =
    chart?.foreign_avg_source === "scan_snapshot" && chart?.foreign_avg_method === "gross_foreign_buy_vwap_v1"
      ? Object.values(normalizeForeignAvgLevels(chart?.foreign_avg)).filter((value): value is number => value !== null)
      : [];

  const priceValues = shownCandles.flatMap((candle) => {
    const high = numberOrNull(candle.high) ?? numberOrNull(candle.close);
    const low = numberOrNull(candle.low) ?? numberOrNull(candle.close);
    const maValues = maKeys.map((key) => numberOrNull(candle[key])).filter((value): value is number => value !== null);
    const band = bands?.get(candle.date);
    return [high, low, ...maValues, band?.upper ?? null, band?.lower ?? null].filter((value): value is number => value !== null);
  });
  const boxUpper = numberOrNull(chart?.box_upper);
  const boxLower = numberOrNull(chart?.box_lower);
  const maxPrice = Math.max(...priceValues, ...foreignAvgValues, boxUpper ?? Number.NEGATIVE_INFINITY);
  const minPrice = Math.min(...priceValues, ...foreignAvgValues, boxLower ?? Number.POSITIVE_INFINITY);
  const priceRange = Math.max(maxPrice - minPrice, 1);
  const maxVolume = Math.max(...shownCandles.map((candle) => numberOrNull(candle.volume) ?? 0), 1);

  const priceY = (value: number | null | undefined) => {
    const numeric = numberOrNull(value);
    if (numeric === null) return null;
    return PADDING.top + ((maxPrice - numeric) / priceRange) * priceHeight;
  };
  const volumeY = (value: number | null | undefined) => {
    const numeric = numberOrNull(value) ?? 0;
    return volumeBottom - (numeric / maxVolume) * VOLUME_HEIGHT;
  };

  const plotted = shownCandles.map((candle, index): PlottedCandle => {
    const x = PADDING.left + step * index + step / 2;
    const close = numberOrNull(candle.close) ?? 0;
    return {
      ...candle,
      x,
      openY: priceY(candle.open) ?? priceY(close) ?? PADDING.top,
      highY: priceY(candle.high) ?? priceY(close) ?? PADDING.top,
      lowY: priceY(candle.low) ?? priceY(close) ?? PADDING.top + priceHeight,
      closeY: priceY(close) ?? PADDING.top,
      volumeY: volumeY(candle.volume),
      previousClose: numberOrNull(complete[start + index - 1]?.close),
      maY: {
        ma5: priceY(candle.ma5),
        ma20: priceY(candle.ma20),
        ma60: priceY(candle.ma60),
        ma120: priceY(candle.ma120),
      },
    };
  });

  return {
    candleBodyWidth,
    candleHitWidth: step,
    firstDate: shownCandles[0]?.date ?? "",
    lastDate: shownCandles[shownCandles.length - 1]?.date ?? "",
    maxOffset,
    maxPrice,
    minPrice,
    plotted,
    shownCount: shownCandles.length,
    totalCount: complete.length,
    priceBottom: PADDING.top + priceHeight,
    volumeBottom,
    volumeTop,
    priceY,
    priceFromY: (rawY: number) => {
      const y = clamp(rawY, PADDING.top, PADDING.top + priceHeight);
      return maxPrice - ((y - PADDING.top) / priceHeight) * priceRange;
    },
    boxUpperY: priceY(boxUpper),
    boxLowerY: priceY(boxLower),
    maPath: (key: MaKey) => buildPath(plotted.map((candle) => ({ x: candle.x, y: candle.maY[key] }))),
  };
}

export function StockPriceChart({
  chart,
  disclosureDates = [],
  stockCode,
  annotationsEnabled = false,
  activePeriod,
  onPeriodChange,
  availableWindows = DEFAULT_AVAILABLE_WINDOWS,
  workspaceMode = false,
  patternOverlay = null,
}: {
  chart: PublicStockChart | null | undefined;
  disclosureDates?: string[];
  stockCode?: string;
  annotationsEnabled?: boolean;
  activePeriod: number;
  onPeriodChange: (period: number) => void;
  availableWindows?: number[];
  workspaceMode?: boolean;
  patternOverlay?: StockChartOverlay | null;
}) {
  const overlayClipId = `pattern-clip-${useId().replace(/:/g, "")}`;
  const candles = chart?.candles || [];
  const totalCandles = completeCandles(candles).length;
  const chartDataReady = totalCandles >= MIN_RENDERABLE_CANDLES;
  const supportedWindows = useMemo(
    () => Array.from(new Set(availableWindows.filter((period) => (
      Number.isFinite(period) && period > 0 && (!chart?.static_fallback || period <= totalCandles)
    )))),
    [availableWindows, chart?.static_fallback, totalCandles],
  );
  const [visibleCount, setVisibleCount] = useState(DEFAULT_VISIBLE);
  const [offsetFromEnd, setOffsetFromEnd] = useState(0);
  const [indicatorToggles, setIndicatorToggles] = useState(DEFAULT_INDICATOR_TOGGLES);
  const [technicalSettings, setTechnicalSettings] = useState(readIndicatorSettings);
  const [activeOscillator, setActiveOscillator] = useState<OscillatorKind>("rsi");
  const [hoverDate, setHoverDate] = useState<string | null>(null);
  const technicalValues = useMemo(() => calculateChartIndicators(candles, technicalSettings), [candles, technicalSettings]);
  const showBands = technicalSettings.bb.added && technicalSettings.bb.visible;
  const showVolume = technicalSettings.volume.added && technicalSettings.volume.visible;
  const oscillatorKinds = (["rsi", "macd", "bbw"] as OscillatorKind[]).filter((kind) => technicalSettings[kind].added && technicalSettings[kind].visible);
  const shownOscillator = oscillatorKinds.includes(activeOscillator) ? activeOscillator : oscillatorKinds[0];
  const [lineColors, setLineColors] = useState<Record<ChartColorTargetKey, string>>(
    () => (workspaceMode ? readChartLineColors() : { ...DEFAULT_LINE_COLORS }),
  );
  const [colorPopoverOpen, setColorPopoverOpen] = useState(false);
  const [colorTarget, setColorTarget] = useState<ChartColorTargetKey>("ma5");
  const [selectedCandleDate, setSelectedCandleDate] = useState<string | null>(null);
  const [annotationTool, setAnnotationTool] = useState<AnnotationTool>("navigate");
  const [annotations, setAnnotations] = useState<ChartAnnotation[]>(() => (
    annotationsEnabled && stockCode ? readChartAnnotations(stockCode) : []
  ));
  const [draftLine, setDraftLine] = useState<ChartLineAnnotation | null>(null);
  const chartContainerRef = useRef<HTMLDivElement | null>(null);
  const chartSvgRef = useRef<SVGSVGElement | null>(null);
  const dragStartRef = useRef<{ x: number; offset: number } | null>(null);
  const pointerCandleDateRef = useRef<string | null>(null);
  const dragMovedRef = useRef(false);
  const chartView = useMemo(() => buildChartView(candles, chart, visibleCount, offsetFromEnd, showVolume, showBands ? technicalValues : undefined), [candles, chart, offsetFromEnd, visibleCount, showVolume, showBands, technicalValues]);
  const indicatorPoints = useMemo(() => (chartView?.plotted || []).map((bar) => ({ date: bar.date, x: bar.x, values: technicalValues.get(bar.date) })), [chartView, technicalValues]);
  const cursorDate = selectedCandleDate ?? hoverDate;
  const cursorCandle = chartView?.plotted.find((bar) => bar.date === cursorDate);
  const indicatorFocus = indicatorPoints.find((point) => point.date === cursorDate) ?? indicatorPoints[indicatorPoints.length - 1];
  const bandPaths = useMemo(() => {
    if (!chartView || !showBands) return null;
    const y = (value: number) => chartView.priceY(value)!;
    const path = (key: "upper" | "middle" | "lower") => indicatorPath(indicatorPoints.map((point) => ({ x: point.x, value: point.values?.[key] })), y);
    const groups: typeof indicatorPoints[] = [];
    let group: typeof indicatorPoints = [];
    for (const point of indicatorPoints) {
      if (point.values?.upper == null || point.values?.lower == null) { if (group.length) groups.push(group); group = []; }
      else group.push(point);
    }
    if (group.length) groups.push(group);
    const area = groups.map((items) => `${indicatorPath(items.map((point) => ({ x: point.x, value: point.values!.upper })), y)} ${items.slice().reverse().map((point) => `L${point.x.toFixed(2)},${y(point.values!.lower!).toFixed(2)}`).join(" ")} Z`).join(" ");
    return { upper: path("upper"), middle: path("middle"), lower: path("lower"), area };
  }, [chartView, indicatorPoints, showBands]);
  const observedOverlay = useMemo(() => {
    if (!patternOverlay || !chartView) return null;
    const allDates = new Map(completeCandles(candles).map((bar, index) => [disclosureDateKey(bar.date), index]));
    const start = allDates.get(disclosureDateKey(chartView.firstDate));
    if (start === undefined) return null;
    const project = (point: { date: string; price: number }) => {
      const index = allDates.get(disclosureDateKey(point.date));
      const y = chartView.priceY(point.price);
      if (index === undefined || y === null) return null;
      return { x: chartView.plotted[0].x + (index - start) * chartView.candleHitWidth, y };
    };
    // Keep offscreen endpoints and clip paths, so zoom/pan never invent new anchors.
    return {
      paths: patternOverlay.paths.map((path) => ({ ...path, d: buildPath(path.points.map(project).filter((point): point is { x: number; y: number } => point !== null)) })),
      marks: patternOverlay.marks.map((mark) => ({ ...mark, point: project(mark) })).filter((mark) => mark.point !== null),
    };
  }, [candles, chartView, patternOverlay]);
  const disclosureDateKeys = useMemo(
    () => new Set(disclosureDates.map(disclosureDateKey).filter(Boolean)),
    [disclosureDates],
  );
  const visibleDisclosureMarkers = (chartView?.plotted || [])
    .filter((candle) => disclosureDateKeys.has(disclosureDateKey(candle.date)))
    .reduce<Array<{ x: number; dates: string[] }>>((markers, candle) => {
      const previous = markers[markers.length - 1];
      if (previous && candle.x - previous.x <= 18) {
        const dates = [...previous.dates, candle.date];
        const x = ((previous.x * previous.dates.length) + candle.x) / dates.length;
        return [...markers.slice(0, -1), { x, dates }];
      }
      return [...markers, { x: candle.x, dates: [candle.date] }];
    }, []);
  const selectedCandle = chartView?.plotted.find((candle) => candle.date === selectedCandleDate) ?? null;
  const selectedMovePct = closeMovePct(selectedCandle);
  const selectedPreviousCloseMovePct = previousCloseMovePct(selectedCandle);
  const latestCandle = chartView?.plotted[chartView.plotted.length - 1] ?? null;
  const latestClose = numberOrNull(latestCandle?.close);
  const latestMovePct = closeMovePct(latestCandle);
  const maxVisible = Math.max(MIN_VISIBLE, Math.min(totalCandles || DEFAULT_VISIBLE, activePeriod || DEFAULT_VISIBLE));
  const foreignAvgLevels = useMemo(
    () => (
      chart?.foreign_avg_source === "scan_snapshot" && chart?.foreign_avg_method === "gross_foreign_buy_vwap_v1"
        ? normalizeForeignAvgLevels(chart?.foreign_avg)
        : {}
    ),
    [chart?.foreign_avg, chart?.foreign_avg_method, chart?.foreign_avg_source],
  );
  const primaryForeignAvg = useMemo(() => pickPrimaryForeignAvg(foreignAvgLevels), [foreignAvgLevels]);
  const chartForeignAvgY = chartView && primaryForeignAvg ? chartView.priceY(primaryForeignAvg.value) : null;
  const showForeignAvgLine = Boolean(chartView && indicatorToggles.foreignAvg && primaryForeignAvg && chartForeignAvgY != null);
  const chartInteractionLabel = annotationsEnabled
    ? `캔들 차트. 마우스휠로 확대 축소하거나 드래그로 좌우 이동할 수 있습니다. 선과 점은 차트 표시값 옆 도구로 표시할 수 있습니다.${disclosureDateKeys.size ? " 공시일은 D로 표시됩니다." : ""}`
    : `캔들 차트. 캔들을 눌러 날짜별 상세정보를 확인하고, 마우스휠로 확대 축소하거나 드래그로 좌우 이동할 수 있습니다.${disclosureDateKeys.size ? " 공시일은 D로 표시됩니다." : ""}`;
  const maPaths = useMemo(
    () => ({
      ma5: chartView?.maPath("ma5") ?? "",
      ma20: chartView?.maPath("ma20") ?? "",
      ma60: chartView?.maPath("ma60") ?? "",
      ma120: chartView?.maPath("ma120") ?? "",
    }),
    [chartView],
  );

  useEffect(() => {
    setVisibleCount(Math.max(MIN_VISIBLE, Math.min(totalCandles || DEFAULT_VISIBLE, activePeriod || DEFAULT_VISIBLE)));
    setOffsetFromEnd(0);
    setDraftLine(null);
  }, [activePeriod, totalCandles]);

  useEffect(() => {
    setAnnotationTool("navigate");
    setDraftLine(null);
    setColorPopoverOpen(false);
    setAnnotations(annotationsEnabled && stockCode ? readChartAnnotations(stockCode) : []);
  }, [annotationsEnabled, stockCode]);

  useEffect(() => {
    if (!annotationsEnabled || !stockCode) return;
    writeChartAnnotations(stockCode, annotations);
  }, [annotations, annotationsEnabled, stockCode]);

  useEffect(() => {
    if (!workspaceMode) return;
    try {
      window.localStorage.setItem(CHART_LINE_COLORS_STORAGE_KEY, JSON.stringify(lineColors));
    } catch {
      // 색상 저장소를 사용할 수 없어도 차트 표시 자체는 계속 동작한다.
    }
  }, [lineColors, workspaceMode]);

  const changeTechnicalSettings = (next: IndicatorSettings) => {
    const added = oscillatorKinds.length === 0 ? null : activeOscillator;
    const newlyVisible = (["rsi", "macd", "bbw"] as OscillatorKind[]).find((key) => next[key].added && next[key].visible && (!technicalSettings[key].added || !technicalSettings[key].visible));
    if (newlyVisible) setActiveOscillator(newlyVisible);
    else if (added) setActiveOscillator(added);
    setTechnicalSettings(next);
    try { window.localStorage.setItem(INDICATOR_STORAGE_KEY, JSON.stringify(next)); } catch { /* Optional browser preference. */ }
  };

  useEffect(() => {
    setSelectedCandleDate((current) => {
      if (current && chartView?.plotted.some((candle) => candle.date === current)) return current;
      return null;
    });
  }, [chartView]);

  useEffect(() => {
    if (!selectedCandleDate) return;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      setSelectedCandleDate(null);
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [selectedCandleDate]);

  useEffect(() => {
    if (!chartDataReady || !chart?.static_fallback || supportedWindows.includes(activePeriod)) return;
    const largestSupportedWindow = supportedWindows[supportedWindows.length - 1];
    if (largestSupportedWindow) onPeriodChange(largestSupportedWindow);
  }, [activePeriod, chart?.static_fallback, chartDataReady, onPeriodChange, supportedWindows]);

  useEffect(() => {
    const element = chartContainerRef.current;
    if (!element || !chartDataReady) return;

    const handleNativeWheel = (event: WheelEvent) => {
      event.preventDefault();
      event.stopPropagation();
      if (Math.abs(event.deltaX) > Math.abs(event.deltaY)) {
        const bars = Math.trunc(event.deltaX / 18);
        if (!bars) return;
        setOffsetFromEnd((value) => clamp(value + bars, 0, Math.max(0, totalCandles - visibleCount)));
        return;
      }
      const nextCount = event.deltaY < 0 ? Math.round(visibleCount * 0.86) : Math.round(visibleCount * 1.16);
      setVisibleCount(clamp(nextCount, MIN_VISIBLE, maxVisible));
    };

    element.addEventListener("wheel", handleNativeWheel, { passive: false });
    return () => element.removeEventListener("wheel", handleNativeWheel);
  }, [chartDataReady, maxVisible, totalCandles, visibleCount]);

  const annotationAnchorFromPointer = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!annotationsEnabled || !chartView || !chartSvgRef.current) return null;
    const rect = chartSvgRef.current.getBoundingClientRect();
    if (!rect.width || !rect.height) return null;
    const x = ((event.clientX - rect.left) / rect.width) * WIDTH;
    const y = ((event.clientY - rect.top) / rect.height) * HEIGHT;
    if (y < PADDING.top || y > chartView.priceBottom) return null;
    const clampedX = clamp(x, PADDING.left, WIDTH - PADDING.right);
    const candle = chartView.plotted.reduce<PlottedCandle | null>((nearest, candidate) => {
      if (!nearest) return candidate;
      return Math.abs(candidate.x - clampedX) < Math.abs(nearest.x - clampedX) ? candidate : nearest;
    }, null);
    if (!candle) return null;
    return { date: candle.date, price: chartView.priceFromY(y) } satisfies ChartAnnotationAnchor;
  };

  const annotationPoint = (anchor: ChartAnnotationAnchor | null | undefined) => {
    if (!anchor || !chartView) return null;
    const candle = chartView.plotted.find((item) => item.date === anchor.date);
    const y = chartView.priceY(anchor.price);
    if (!candle || y === null || y < PADDING.top || y > chartView.priceBottom) return null;
    return { x: candle.x, y };
  };

  const appendAnnotation = (annotation: ChartAnnotation) => {
    setAnnotations((current) => [...current, annotation].slice(-MAX_CHART_ANNOTATIONS));
  };

  const annotationId = () => `chart-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;

  const handlePointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!chartView) return;
    if (annotationTool === "navigate" && (event.target as Element).closest(".chart-indicator-svg")) {
      pointerCandleDateRef.current = nearestDateFromPointer(event.clientX);
    }
    if (annotationsEnabled && annotationTool !== "navigate") {
      const anchor = annotationAnchorFromPointer(event);
      dragStartRef.current = null;
      if (!anchor) return;
      event.preventDefault();
      if (annotationTool === "point") {
        appendAnnotation({ id: annotationId(), type: "point", point: anchor, ...(workspaceMode ? { color: lineColors.drawing } : {}) });
        return;
      }
      setDraftLine({ id: annotationId(), type: "line", start: anchor, end: anchor, ...(workspaceMode ? { color: lineColors.drawing } : {}) });
      event.currentTarget.setPointerCapture(event.pointerId);
      return;
    }
    dragStartRef.current = { x: event.clientX, offset: offsetFromEnd };
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const nearestDateFromPointer = (clientX: number) => {
    const rect = chartSvgRef.current?.getBoundingClientRect();
    if (!chartView || !rect?.width) return null;
    const x = (clientX - rect.left) / rect.width * WIDTH;
    return chartView.plotted.reduce<PlottedCandle | null>((nearest, bar) => !nearest || Math.abs(bar.x - x) < Math.abs(nearest.x - x) ? bar : nearest, null)?.date ?? null;
  };

  const handlePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (annotationTool === "navigate") setHoverDate(nearestDateFromPointer(event.clientX));
    if (draftLine) {
      const anchor = annotationAnchorFromPointer(event);
      if (anchor) setDraftLine((current) => current ? { ...current, end: anchor } : null);
      return;
    }
    const dragStart = dragStartRef.current;
    if (!dragStart || !chartView) return;
    if (Math.abs(dragStart.x - event.clientX) > DRAG_THRESHOLD_PX) dragMovedRef.current = true;
    const renderedWidth = chartSvgRef.current?.getBoundingClientRect().width || WIDTH;
    const bars = Math.round((dragStart.x - event.clientX) / Math.max(1, renderedWidth * (WIDTH - PADDING.left - PADDING.right) / WIDTH / Math.max(1, chartView.shownCount)));
    setOffsetFromEnd(clamp(dragStart.offset + bars, 0, chartView.maxOffset));
  };

  const toggleSelectedCandle = (date: string) => {
    setSelectedCandleDate((current) => current === date ? null : date);
  };

  const stopDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (draftLine) {
      const end = annotationAnchorFromPointer(event) || draftLine.end;
      const startPoint = annotationPoint(draftLine.start);
      const endPoint = annotationPoint(end);
      if (startPoint && endPoint && Math.hypot(endPoint.x - startPoint.x, endPoint.y - startPoint.y) >= 4) {
        appendAnnotation({ ...draftLine, end });
      }
      setDraftLine(null);
      return;
    }
    if (!dragMovedRef.current) {
      if (pointerCandleDateRef.current) toggleSelectedCandle(pointerCandleDateRef.current);
      else setSelectedCandleDate(null);
    }
    pointerCandleDateRef.current = null;
    dragMovedRef.current = false;
    dragStartRef.current = null;
  };

  const cancelDrag = () => {
    pointerCandleDateRef.current = null;
    dragMovedRef.current = false;
    dragStartRef.current = null;
    setDraftLine(null);
  };

  const toggleAnnotationTool = (tool: Exclude<AnnotationTool, "navigate">) => {
    setAnnotationTool((current) => current === tool ? "navigate" : tool);
    setDraftLine(null);
  };

  const undoAnnotation = () => {
    setDraftLine(null);
    setAnnotations((current) => current.slice(0, -1));
  };

  const clearAnnotations = () => {
    setDraftLine(null);
    setAnnotations([]);
  };

  const handleCandleKeyDown = (event: ReactKeyboardEvent<SVGGElement>, candle: PlottedCandle) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    if (!annotationsEnabled || annotationTool === "navigate") {
      toggleSelectedCandle(candle.date);
      return;
    }
    const price = numberOrNull(candle.close);
    if (price === null) return;
    const anchor = { date: candle.date, price } satisfies ChartAnnotationAnchor;
    if (annotationTool === "point") {
      appendAnnotation({ id: annotationId(), type: "point", point: anchor, ...(workspaceMode ? { color: lineColors.drawing } : {}) });
      return;
    }
    if (!draftLine) {
      setDraftLine({ id: annotationId(), type: "line", start: anchor, end: anchor, ...(workspaceMode ? { color: lineColors.drawing } : {}) });
      return;
    }
    const startPoint = annotationPoint(draftLine.start);
    const endPoint = annotationPoint(anchor);
    if (startPoint && endPoint && Math.hypot(endPoint.x - startPoint.x, endPoint.y - startPoint.y) >= 4) {
      appendAnnotation({ ...draftLine, end: anchor });
    }
    setDraftLine(null);
  };

  const toggleIndicator = (key: IndicatorToggleKey) => {
    setIndicatorToggles((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const updateLineColor = (key: ChartColorTargetKey, value: string) => {
    if (!workspaceMode || !isHexColor(value)) return;
    setLineColors((prev) => ({ ...prev, [key]: value.toLowerCase() }));
  };

  const zoomStep = Math.max(6, Math.round(maxVisible / 8));
  const zoomChart = (direction: "in" | "out") => {
    const nextCount = direction === "in" ? visibleCount - zoomStep : visibleCount + zoomStep;
    setVisibleCount(clamp(nextCount, MIN_VISIBLE, maxVisible));
  };

  const legendItems: Array<{
    key: IndicatorToggleKey;
    label: string;
    swatchClassName: string;
    active: boolean;
    available: boolean;
  }> = [
    { key: "ma5", label: "MA5", swatchClassName: "legend-swatch ma5", active: indicatorToggles.ma5, available: Boolean(maPaths.ma5) },
    { key: "ma20", label: "MA20", swatchClassName: "legend-swatch ma20", active: indicatorToggles.ma20, available: Boolean(maPaths.ma20) },
    { key: "ma60", label: "MA60", swatchClassName: "legend-swatch ma60", active: indicatorToggles.ma60, available: Boolean(maPaths.ma60) },
    { key: "ma120", label: "MA120", swatchClassName: "legend-swatch ma120", active: indicatorToggles.ma120, available: Boolean(maPaths.ma120) },
    {
      key: "foreignAvg",
      label: primaryForeignAvg ? foreignAvgLabel(primaryForeignAvg.key) : "외국인 기간 매수평균가",
      swatchClassName: "legend-swatch foreign-avg",
      active: indicatorToggles.foreignAvg,
      available: primaryForeignAvg != null,
    },
    { key: "boxUpper", label: "박스 상단", swatchClassName: "legend-swatch is-box-upper", active: indicatorToggles.boxUpper, available: chartView?.boxUpperY != null },
    { key: "boxLower", label: "박스 하단", swatchClassName: "legend-swatch is-box-lower", active: indicatorToggles.boxLower, available: chartView?.boxLowerY != null },
  ];
  const availableLegendItems = legendItems.filter((item) => item.available);
  const colorTargetOptions: Array<{ value: ChartColorTargetKey; label: string }> = [
    { value: "ma5", label: "MA5" },
    { value: "ma20", label: "MA20" },
    { value: "ma60", label: "MA60" },
    { value: "ma120", label: "MA120" },
    { value: "foreignAvg", label: "외국인 평균선" },
    { value: "boxUpper", label: "박스 상단" },
    { value: "boxLower", label: "박스 하단" },
    { value: "drawing", label: "그리기 도형" },
  ];

  return (
    <section className={`chart-shell${workspaceMode ? " stock-price-chart-workspace" : ""}`}>
      <div className="chart-toolbar">
        <div className="chart-summary">
          <strong>{chart?.name || chart?.code || "가격 흐름"}</strong>
          {chartView ? <span>{`${dateLabel(chartView.firstDate)} - ${dateLabel(chartView.lastDate)}`}</span> : null}
          {latestClose !== null || latestMovePct !== null ? (
            <span className="chart-summary-quote" aria-label="최근 종가와 당일 등락률">
              {latestClose !== null ? <strong>{`${formatNumber(latestClose, 0)}원`}</strong> : null}
              {latestMovePct !== null ? (
                <span className={latestMovePct >= 0 ? "is-positive" : "is-negative"}>
                  {latestMovePct > 0 ? "+" : ""}{formatNumber(latestMovePct, 2)}%
                </span>
              ) : null}
            </span>
          ) : null}
          {chartView ? <span>{`${formatNumber(chartView.shownCount, 0)} / ${formatNumber(chartView.totalCount, 0)}봉`}</span> : null}
        </div>
        <div className="chart-controls">
          {chartDataReady ? <ChartIndicatorControls settings={technicalSettings} onChange={changeTechnicalSettings} /> : null}
          <div className="segmented-control" role="tablist" aria-label="차트 구간">
            {supportedWindows.map((period) => (
              <button
                key={period}
                type="button"
                role="tab"
                aria-selected={period === activePeriod}
                className={period === activePeriod ? "is-active" : ""}
                onClick={() => onPeriodChange(period)}
              >
                {period}d
              </button>
            ))}
          </div>
          {chartView ? (
            <div className="chart-quick-actions" aria-label="차트 확대 축소">
              <button type="button" className="chart-reset-button chart-zoom-button" onClick={() => zoomChart("in")} disabled={visibleCount <= MIN_VISIBLE} aria-label="차트 확대" title="확대">
                +
              </button>
              <button type="button" className="chart-reset-button chart-zoom-button" onClick={() => zoomChart("out")} disabled={visibleCount >= maxVisible} aria-label="차트 축소" title="축소">
                −
              </button>
            </div>
          ) : null}
          {chartDataReady ? availableLegendItems.map((item) => (
            <button
              key={item.key}
              type="button"
              className={`chart-legend-button${item.active ? " is-active" : ""}`}
              onClick={() => toggleIndicator(item.key)}
              aria-pressed={item.active}
            >
              <i className={item.swatchClassName} style={workspaceMode ? { color: lineColors[item.key] } : undefined} />
              <span>{item.label}</span>
            </button>
          )) : null}
          {chartDataReady && disclosureDateKeys.size ? (
            <span className="chart-disclosure-legend"><i>D</i> 공시</span>
          ) : null}
          {workspaceMode ? (
            <button
              type="button"
              className="chart-color-picker-trigger"
              aria-expanded={colorPopoverOpen}
              aria-controls="chart-color-popover"
              onClick={() => setColorPopoverOpen((current) => !current)}
            >
              색상
            </button>
          ) : null}
          {annotationsEnabled ? (
            <div
              className="chart-annotation-toolbar"
              role="toolbar"
              aria-label="차트 그리기 도구"
              onPointerDown={(event) => event.stopPropagation()}
              onPointerMove={(event) => event.stopPropagation()}
              onPointerUp={(event) => event.stopPropagation()}
            >
              <button type="button" className={annotationTool === "line" ? "is-active" : ""} aria-label="직선 그리기" aria-pressed={annotationTool === "line"} title="직선 그리기" onClick={() => toggleAnnotationTool("line")}>
                <svg className="chart-annotation-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 18 19 6" /><path d="M14 6h5v5" /></svg>
              </button>
              <button type="button" className={annotationTool === "point" ? "is-active" : ""} aria-label="점 찍기" aria-pressed={annotationTool === "point"} title="점 찍기" onClick={() => toggleAnnotationTool("point")}>
                <svg className="chart-annotation-icon" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="5" /></svg>
              </button>
              <button type="button" aria-label="그리기 되돌리기" title="되돌리기" onClick={undoAnnotation} disabled={!annotations.length}>
                <svg className="chart-annotation-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 7 5 11l4 4" /><path d="M6 11h7a5 5 0 0 1 5 5" /></svg>
              </button>
              <button type="button" aria-label="그리기 전체 지우기" title="전체 지우기" onClick={clearAnnotations} disabled={!annotations.length}>
                <svg className="chart-annotation-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 8h10l-1 11H8L7 8Z" /><path d="M9 8V5h6v3M5 8h14" /></svg>
              </button>
            </div>
          ) : null}
        </div>
      </div>
      {workspaceMode && colorPopoverOpen ? (
        <div
          id="chart-color-popover"
          className="chart-color-popover"
          role="dialog"
          aria-label="차트 색상 설정"
          onPointerDown={(event) => event.stopPropagation()}
          onKeyDown={(event) => {
            if (event.key === "Escape") setColorPopoverOpen(false);
          }}
        >
          <label>
            <span>대상</span>
            <select value={colorTarget} onChange={(event) => setColorTarget(event.target.value as ChartColorTargetKey)}>
              {colorTargetOptions.map((option) => (
                <option key={option.value} value={option.value}>{option.label}</option>
              ))}
            </select>
          </label>
          <label>
            <span>색상</span>
            <input
              type="color"
              value={lineColors[colorTarget]}
              aria-label={`${colorTargetOptions.find((option) => option.value === colorTarget)?.label || "차트"} 색상 선택`}
              onChange={(event) => updateLineColor(colorTarget, event.target.value)}
            />
          </label>
          <button type="button" className="chart-color-popover-close" onClick={() => setColorPopoverOpen(false)}>닫기</button>
        </div>
      ) : null}

      <div
        ref={chartContainerRef}
        className={`chart-stage rich-chart${annotationsEnabled ? " has-chart-annotations" : ""}${annotationTool !== "navigate" ? " is-drawing" : ""}`}
        onPointerDownCapture={() => {
          pointerCandleDateRef.current = null;
          dragMovedRef.current = false;
        }}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerLeave={() => setHoverDate(null)}
        onPointerUp={stopDrag}
        onPointerCancel={cancelDrag}
        onKeyDown={(event) => {
          if (event.key === "Escape" && annotationsEnabled) {
            event.preventDefault();
            setAnnotationTool("navigate");
            setDraftLine(null);
          }
        }}
        aria-label={chartInteractionLabel}
      >
        <div className="chart-price-surface">
        {showBands ? <div className="chart-band-reading" aria-live="off" style={{ color: technicalSettings.bb.color }}>
          <strong>BB {technicalSettings.bb.period}, {technicalSettings.bb.deviation}</strong>
          <span>{indicatorFocus?.date} · {indicatorFocus?.values?.upper == null ? "계산할 과거 봉이 부족합니다" : `상 ${formatNumber(indicatorFocus.values.upper, 0)} / 중 ${formatNumber(indicatorFocus.values.middle, 0)} / 하 ${formatNumber(indicatorFocus.values.lower, 0)}`}</span>
        </div> : null}
        {selectedCandle ? (
          <section
            className={`chart-selected-candle ${selectedCandle.x >= WIDTH / 2 ? "is-left" : "is-right"}`}
            aria-live="polite"
            aria-label="선택한 캔들 상세정보"
          >
            <div className="chart-selected-candle-heading">
              <strong>{dateLabel(selectedCandle.date)}</strong>
              <button
                type="button"
                className="chart-selected-candle-close"
                aria-label="일봉 정보 닫기"
                title="닫기"
                onPointerDown={(event) => event.stopPropagation()}
                onClick={() => setSelectedCandleDate(null)}
              >
                ×
              </button>
            </div>
            <div className="chart-selected-candle-grid">
              <div><span>시가</span><strong>{displayPrice(selectedCandle.open)}</strong></div>
              <div><span>종가</span><strong>{displayPrice(selectedCandle.close)}</strong></div>
              <div><span>고가</span><strong>{displayPrice(selectedCandle.high)}</strong></div>
              <div><span>저가</span><strong>{displayPrice(selectedCandle.low)}</strong></div>
              <div><span>전일 종가</span><strong>{displayPrice(selectedCandle.previousClose)}</strong></div>
              <div><span>전일 대비</span><strong className={selectedPreviousCloseMovePct === null ? "" : selectedPreviousCloseMovePct >= 0 ? "is-positive" : "is-negative"}>{signedPct(selectedPreviousCloseMovePct)}</strong></div>
              <div><span>시가 대비</span><strong className={selectedMovePct === null ? "" : selectedMovePct >= 0 ? "is-positive" : "is-negative"}>{signedPct(selectedMovePct)}</strong></div>
              {numberOrNull(selectedCandle.volume) !== null ? <div><span>거래량</span><strong>{displayPrice(selectedCandle.volume)}</strong></div> : null}
            </div>
          </section>
        ) : null}

        {chartView ? (
          <svg className="chart-svg" role="img"
            ref={chartSvgRef}
            viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
            preserveAspectRatio={workspaceMode ? "none" : undefined}
            aria-label={`${chart?.code || "종목"} 캔들 차트${patternOverlay ? ` · ${patternOverlay.label}` : ""}`}
          >
            {bandPaths ? <g className="chart-bollinger" pointerEvents="none" stroke={technicalSettings.bb.color}>
              <path d={bandPaths.area} fill={technicalSettings.bb.color} fillOpacity="0.08" stroke="none" />
              <path d={bandPaths.upper} className="chart-indicator-line" />
              <path d={bandPaths.middle} className="chart-indicator-line is-signal" />
              <path d={bandPaths.lower} className="chart-indicator-line" />
            </g> : null}
            {showVolume ? <g>
            <rect
              className="chart-volume-surface"
              x="0"
              y={chartView.volumeTop - 8}
              width={WIDTH}
              height={chartView.volumeBottom - chartView.volumeTop + 8}
              aria-hidden="true"
            />
            <line className="volume-separator" x1="0" y1={chartView.volumeTop - 8} x2={WIDTH} y2={chartView.volumeTop - 8} />
            <line className="chart-volume-baseline" x1={PADDING.left} y1={chartView.volumeBottom} x2={WIDTH - PADDING.right} y2={chartView.volumeBottom} aria-hidden="true" />
            <text className="chart-volume-label" x="8" y={chartView.volumeTop + 11} aria-hidden="true">거래량</text>
            </g> : null}
            {indicatorToggles.boxUpper && chartView.boxUpperY != null ? <line className="chart-box-upper" style={workspaceMode ? { stroke: lineColors.boxUpper } : undefined} x1="0" y1={chartView.boxUpperY} x2={WIDTH} y2={chartView.boxUpperY} /> : null}
            {indicatorToggles.boxLower && chartView.boxLowerY != null ? <line className="chart-box-lower" style={workspaceMode ? { stroke: lineColors.boxLower } : undefined} x1="0" y1={chartView.boxLowerY} x2={WIDTH} y2={chartView.boxLowerY} /> : null}
            {showForeignAvgLine && chartForeignAvgY != null ? <line className="chart-foreign-avg" style={workspaceMode ? { stroke: lineColors.foreignAvg } : undefined} x1="0" y1={chartForeignAvgY} x2={WIDTH} y2={chartForeignAvgY} /> : null}
            {cursorCandle ? <line className="chart-selection-guide" x1={cursorCandle.x} y1={PADDING.top} x2={cursorCandle.x} y2={chartView.volumeBottom} /> : null}
            {visibleDisclosureMarkers.map((marker) => {
              const markerLabel = marker.dates.length === 1
                ? `${dateLabel(marker.dates[0])} 공시`
                : `${dateLabel(marker.dates[0])} - ${dateLabel(marker.dates[marker.dates.length - 1])} 공시 ${marker.dates.length}일`;
              return (
                <g key={`disclosure-${marker.dates.join("-")}`} className="chart-disclosure-marker" aria-label={markerLabel}>
                  <title>{markerLabel}</title>
                  <line x1={marker.x} y1={PADDING.top + 19} x2={marker.x} y2={chartView.priceY(chartView.minPrice) ?? chartView.volumeTop} />
                  <rect x={marker.x - 8} y={PADDING.top + 1} width="16" height="16" rx="3" />
                  <text x={marker.x} y={PADDING.top + 13}>D</text>
                </g>
              );
            })}
            {chartView.plotted.map((candle) => {
              const open = numberOrNull(candle.open) ?? numberOrNull(candle.close) ?? 0;
              const close = numberOrNull(candle.close) ?? open;
              const rising = close >= open;
              const bodyTop = Math.min(candle.openY, candle.closeY);
              const bodyHeight = Math.max(Math.abs(candle.closeY - candle.openY), 1.5);
              return (
                <g
                  key={candle.date}
                  className={`candle-selectable${candle.date === selectedCandle?.date ? " is-selected" : ""}`}
                  role="button"
                  tabIndex={0}
                  aria-label={`${dateLabel(candle.date)} 캔들 선택`}
                  onPointerDown={() => {
                    if (annotationTool === "navigate") pointerCandleDateRef.current = candle.date;
                  }}
                  onKeyDown={(event) => handleCandleKeyDown(event, candle)}
                >
                  <rect className="candle-hit-area" x={candle.x - chartView.candleHitWidth / 2} y={PADDING.top} width={chartView.candleHitWidth} height={chartView.volumeBottom - PADDING.top} />
                  <line className={`candle-wick ${rising ? "candle-up" : "candle-down"}`} x1={candle.x} y1={candle.highY} x2={candle.x} y2={candle.lowY} />
                  <rect className={`candle-body ${rising ? "candle-up" : "candle-down"}`} x={candle.x - chartView.candleBodyWidth / 2} y={bodyTop} width={chartView.candleBodyWidth} height={bodyHeight} rx="1.4" />
                  {showVolume ? <rect className={`volume-bar ${rising ? "candle-up" : "candle-down"}`} x={candle.x - chartView.candleBodyWidth / 2} y={candle.volumeY} width={chartView.candleBodyWidth} height={chartView.volumeBottom - candle.volumeY} rx="1.2" /> : null}
                </g>
              );
            })}
            {indicatorToggles.ma5 && maPaths.ma5 ? <path className="ma-line ma5" style={workspaceMode ? { stroke: lineColors.ma5 } : undefined} d={maPaths.ma5} /> : null}
            {indicatorToggles.ma20 && maPaths.ma20 ? <path className="ma-line ma20" style={workspaceMode ? { stroke: lineColors.ma20 } : undefined} d={maPaths.ma20} /> : null}
            {indicatorToggles.ma60 && maPaths.ma60 ? <path className="ma-line ma60" style={workspaceMode ? { stroke: lineColors.ma60 } : undefined} d={maPaths.ma60} /> : null}
            {indicatorToggles.ma120 && maPaths.ma120 ? <path className="ma-line ma120" style={workspaceMode ? { stroke: lineColors.ma120 } : undefined} d={maPaths.ma120} /> : null}
            {observedOverlay && patternOverlay ? (
              <g className="chart-pattern-overlay" data-pattern-id={patternOverlay.id} pointerEvents="none" clipPath={`url(#${overlayClipId})`}>
                <title>{patternOverlay.label} · 실제 일봉의 날짜와 가격에 맞춘 보조선</title>
                <defs><clipPath id={overlayClipId}><rect x={PADDING.left} y={PADDING.top} width={WIDTH - PADDING.left - PADDING.right} height={chartView.priceBottom - PADDING.top} /></clipPath></defs>
                {observedOverlay.paths.map((path, index) => <path key={index} className={path.boundary ? "pattern-observed-boundary" : "pattern-observed-path"} d={path.d}><title>{path.label || "실제 극점 연결"}</title></path>)}
                {observedOverlay.marks.map((mark, index) => mark.point ? <g key={`${mark.date}-${index}`} data-date={mark.date} data-price={mark.price}>
                  <circle cx={mark.point.x} cy={mark.point.y} r="3.5"><title>{`${mark.label} · ${dateLabel(mark.date)} · ${formatNumber(mark.price, 0)}`}</title></circle>
                  <text x={mark.point.x} y={Math.max(PADDING.top + 11, Math.min(chartView.priceBottom - 4, mark.point.y - 8))} textAnchor="middle">{mark.label}</text>
                </g> : null)}
              </g>
            ) : null}
            {annotations.map((annotation) => {
              if (annotation.type === "point") {
                const point = annotationPoint(annotation.point);
                return point ? <circle key={annotation.id} className="chart-annotation-point" style={annotation.color ? { fill: annotation.color } : undefined} cx={point.x} cy={point.y} r="5" /> : null;
              }
              const start = annotationPoint(annotation.start);
              const end = annotationPoint(annotation.end);
              return start && end ? (
                <line key={annotation.id} className="chart-annotation-line" style={annotation.color ? { stroke: annotation.color } : undefined} x1={start.x} y1={start.y} x2={end.x} y2={end.y} />
              ) : null;
            })}
            {draftLine ? (() => {
              const start = annotationPoint(draftLine.start);
              const end = annotationPoint(draftLine.end);
              return start && end ? <line className="chart-annotation-line is-draft" style={draftLine.color ? { stroke: draftLine.color } : undefined} x1={start.x} y1={start.y} x2={end.x} y2={end.y} /> : null;
            })() : null}
            <text className="chart-axis-label" x="8" y="18">
              {formatNumber(chartView.maxPrice, 0)}
            </text>
            <text className="chart-axis-label" x="8" y={chartView.priceBottom + 6}>
              {formatNumber(chartView.minPrice, 0)}
            </text>
            <text className="chart-axis-label" x={WIDTH - 88} y={HEIGHT - 10}>
              {dateLabel(chartView.lastDate)}
            </text>
          </svg>
        ) : null}
        </div>
        {chartView && shownOscillator ? <ChartIndicatorPane kinds={oscillatorKinds} kind={shownOscillator} onKindChange={setActiveOscillator} points={indicatorPoints} settings={technicalSettings} cursorDate={cursorDate} onSelect={toggleSelectedCandle} /> : null}
      </div>

      {chartView ? (
        <div className="chart-stats chart-stats-wide">
          <div>
            <span>고가</span>
            <strong>{formatNumber(chartView.maxPrice, 0)}</strong>
          </div>
          <div>
            <span>저가</span>
            <strong>{formatNumber(chartView.minPrice, 0)}</strong>
          </div>
          {numberOrNull(latestCandle?.volume) !== null ? (
            <div>
              <span>거래량</span>
              <strong>{formatNumber(latestCandle?.volume, 0)}</strong>
            </div>
          ) : null}
          {numberOrNull(latestCandle?.ma20) !== null ? (
            <div>
              <span>MA20</span>
              <strong>{formatNumber(latestCandle?.ma20, 0)}</strong>
            </div>
          ) : null}
          {numberOrNull(latestCandle?.ma60) !== null ? (
            <div>
              <span>MA60</span>
              <strong>{formatNumber(latestCandle?.ma60, 0)}</strong>
            </div>
          ) : null}
          {numberOrNull(latestCandle?.ma120) !== null ? (
            <div>
              <span>MA120</span>
              <strong>{formatNumber(latestCandle?.ma120, 0)}</strong>
            </div>
          ) : null}
          {primaryForeignAvg ? (
            <div>
              <span>{foreignAvgLabel(primaryForeignAvg.key)}</span>
              <strong>{formatNumber(primaryForeignAvg.value, 0)}</strong>
            </div>
          ) : null}
          {numberOrNull(chart?.box_upper) !== null ? (
            <div>
              <span>박스 상단</span>
              <strong>{formatNumber(chart?.box_upper, 0)}</strong>
            </div>
          ) : null}
          {numberOrNull(chart?.box_lower) !== null ? (
            <div>
              <span>박스 하단</span>
              <strong>{formatNumber(chart?.box_lower, 0)}</strong>
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
