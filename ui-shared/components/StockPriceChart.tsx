import { measureChartRange, type ChartMeasurement } from "../utils/chartMeasurement";
import { PublicInfoHint } from "./PublicInfoHint";
import type { PeriodCandle } from "./chartTimeframe";
import { anchoredChartViewport } from "./chartViewport";
import { priceCaptionYRange } from "./chartCaptionLayout";
import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from "react";
import type { PublicStockCandle, PublicStockChart, PublicStockDisclosureItem } from "../types/publicStocks";
import { disclosureDateKey, formatDisclosureDate, officialDisclosureUrl } from "../utils/publicDisclosures";
import {
  readChartAnnotations,
  writeChartAnnotations,
  type ChartAnnotation,
  type ChartAnnotationAnchor,
  type ChartLineAnnotation,
} from "../utils/chartAnnotations";
import { formatNumber } from "../utils/formatters";
import { CHART_TYPES, CHART_TYPE_STORAGE_KEY, ChartTypeIcon, readChartType, StockChartSeries, type ChartType } from "./StockChartSeries";
import { ChartIndicatorControls } from "./ChartIndicatorControls";
import { ChartIndicatorPane } from "./ChartIndicatorPane";
import { calculateChartIndicators, indicatorPath, indicatorValueLabel, readIndicatorSettings, INDICATOR_KINDS, INDICATOR_NAMES, INDICATOR_STORAGE_KEY, withSearchIndicators, retainManualIndicatorChanges, SEARCH_INDICATORS, type SearchIndicatorRequest, type IndicatorSettings, type IndicatorValues, type OscillatorKind } from "./chartIndicators";
import "./StockPriceChart.css";

type MaKey = "ma5" | "ma20" | "ma60" | "ma120";
type RegressionSlope = { period: number; mean: number; perDay: number; percent: number; color: string; from: { date: string; price: number }; to: { date: string; price: number } };
/** Optional public display geometry. This chart does not detect or score patterns. */
export type StockChartOverlay = {
  id: string;
  label: string;
  color?: string;
  colorLineKey?: MaKey;
  search?: boolean;
  legendLabel?: string;
  compactMarks?: boolean;
  scalePrices?: number[];
  slope?: RegressionSlope;
  paths: { points: { date: string; price: number }[]; boundary?: boolean; extension?: boolean; label?: string; color?: string; endLabel?: string; labelMark?: { date: string; price: number }; lineKey?: MaKey }[];
  bands?: { points: { date: string; lower: number; upper: number }[]; label: string; color: string }[];
  marks: { date: string; price: number; label: string; detailLabel?: string; color?: string; barOffset?: number; kind?: "crossing" }[];
  measurements?: { from: { date: string; price: number }; to: { date: string; price: number }; label: string; caption?: string; color: string; lineKey?: MaKey; labelAtMark?: boolean; hoverOnly?: boolean }[];
  readouts?: { label: string; value: string; context?: string; barUnit?: string; bars?: { label: string; value: number }[] }[];
};
type IndicatorToggleKey = MaKey | "foreignAvg" | "boxUpper" | "boxLower";
const regressionPercent = (value: number) => `${value > 0 ? "+" : ""}${value.toLocaleString("ko-KR", Math.abs(value) > 0 && Math.abs(value) < .005 ? { maximumSignificantDigits: 3 } : { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
function RegressionSlopeDialog({ slope, steps, onClose }: { slope: RegressionSlope; steps: number; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => { const dialog = ref.current; dialog?.showModal(); return () => { dialog?.close(); }; }, []);
  const signed = (value: number) => `${value > 0 ? "+" : ""}${formatNumber(value, 2)}`;
  const startY = slope.perDay < 0 ? 42 : 130, endY = slope.perDay === 0 ? startY : 172 - startY;
  return <dialog ref={ref} className="chart-slope-dialog" aria-labelledby={titleId} onClose={(event) => { if (!event.currentTarget.open) onClose(); }} onClick={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <header><strong id={titleId}>{slope.period}일 종가 회귀선 기울기</strong><button type="button" aria-label="기울기 설명 닫기" onClick={onClose}>×</button></header>
    <p>최근 {slope.period}거래일 종가 전체에 가장 잘 맞는 직선입니다.</p>
    <svg viewBox="0 0 380 210" role="img" aria-label={`${steps}거래일 동안 회귀선 변화 ${signed(slope.perDay * steps)}원`} style={{ color: slope.color }}>
      <path d={`M40,${startY} H265 V${endY}`} fill="none" stroke="currentColor" strokeWidth="2" />
      <path d={`M40,${startY} L265,${endY}`} fill="none" stroke="currentColor" strokeWidth="4" />
      {slope.perDay !== 0 ? <path d={`M257,${startY} v${endY < startY ? -8 : 8} h8`} fill="none" stroke="currentColor" /> : null}
      <text x="152" y={startY + (slope.perDay < 0 ? -15 : 25)} textAnchor="middle">{steps}거래일</text>
      <text x="275" y={(startY + endY) / 2 + 5}>{signed(slope.perDay * steps)}원</text>
      <text x="190" y="194" textAnchor="middle" className="slope-diagram-caption">이해를 위한 확대 · 화면 각도와 무관</text>
    </svg>
    <dl><div><dt>회귀선 하루 변화</dt><dd>{signed(slope.perDay)}원/일</dd></div><div><dt>{slope.period}일 평균 종가</dt><dd>{formatNumber(slope.mean, 2)}원</dd></div></dl>
    <p className="slope-equation">{signed(slope.perDay)} ÷ {formatNumber(slope.mean, 2)} × 100 = <strong>{regressionPercent(slope.percent)}%/일</strong></p>
    <p className="slope-explanation">가로는 거래일 간격, 세로는 그 구간의 회귀선 변화액입니다. 실제 하루 등락률이나 {slope.period}일 전체 수익률을 뜻하지 않습니다.</p>
  </dialog>;
}

function ChartDisclosureDialog({ items, onClose }: { items: PublicStockDisclosureItem[]; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => { const dialog = ref.current; dialog?.showModal(); return () => { dialog?.close(); }; }, []);
  const groups = new Map<string, PublicStockDisclosureItem[]>();
  for (const item of items) {
    const date = disclosureDateKey(item.received_at);
    const group = groups.get(date) || [];
    group.push(item);
    groups.set(date, group);
  }
  return <dialog ref={ref} className="chart-disclosure-dialog" aria-labelledby={titleId}
    onClose={(event) => { if (!event.currentTarget.open) onClose(); }}
    onClick={(event) => { event.stopPropagation(); if (event.target === event.currentTarget) onClose(); }}
    onPointerDown={event => event.stopPropagation()} onPointerMove={event => event.stopPropagation()}
    onPointerUp={event => event.stopPropagation()} onPointerCancel={event => event.stopPropagation()}
    onKeyDown={event => event.stopPropagation()}>
    <header><strong id={titleId}>공시 {items.length}건</strong><button type="button" aria-label="공시 목록 닫기" onClick={onClose}>×</button></header>
    {[...groups].sort(([left], [right]) => right.localeCompare(left)).map(([date, disclosures]) => (
      <section key={date} aria-label={formatDisclosureDate(date)}>
        <h3><time dateTime={`${date.slice(0, 4)}-${date.slice(4, 6)}-${date.slice(6, 8)}`}>{formatDisclosureDate(date)}</time></h3>
        <ul>{disclosures.map((item, index) => {
          const url = officialDisclosureUrl(item.source_url);
          return <li key={`${item.receipt_no}-${index}`}>{url
            ? <a href={url} target="_blank" rel="noopener noreferrer">{item.title}</a>
            : <span>{item.title}</span>}</li>;
        })}</ul>
      </section>
    ))}
  </dialog>;
}
type ChartColorTargetKey = IndicatorToggleKey | "drawing";
type AnnotationTool = "navigate" | "line" | "point" | "measure";
type PlottedCandle = PublicStockCandle & Partial<PeriodCandle> & {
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
const DEFAULT_PADDING = { top: 32, right: 82, bottom: 32, left: 16 };
const MIN_RENDERABLE_CANDLES = 20;
const MIN_VISIBLE = 18;
const DEFAULT_VISIBLE = 54;
const DRAG_THRESHOLD_PX = 4;
const DEFAULT_AVAILABLE_WINDOWS = [60, 120, 240];
const DEFAULT_INDICATOR_TOGGLES: Record<IndicatorToggleKey, boolean> = {
  ma5: false,
  ma20: true,
  ma60: false,
  ma120: false,
  foreignAvg: false,
  boxUpper: false,
  boxLower: false,
};
const CHART_LINE_COLORS_STORAGE_KEY = "kstock.chart.line-colors.v1";
const DEFAULT_LINE_COLORS: Record<ChartColorTargetKey, string> = {
  ma5: "#286fd9",
  ma20: "#329c98",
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

function buildChartView(candles: PublicStockCandle[], chart: PublicStockChart | null | undefined, visibleCount: number, offsetFromEnd: number, width: number, height: number, indicators: Record<IndicatorToggleKey, boolean>, showVolume: boolean, bands?: Map<string, IndicatorValues>, mobileMode = false, padding = DEFAULT_PADDING, workspaceMode = false, minimumBars = MIN_RENDERABLE_CANDLES, scalePrices: number[] = []) {
  const complete = completeCandles(candles);
  if (complete.length < minimumBars) return null;

  const count = clamp(visibleCount, Math.min(complete.length, mobileMode ? 6 : MIN_VISIBLE), complete.length);
  const maxOffset = Math.max(0, complete.length - count);
  const offset = clamp(offsetFromEnd, 0, maxOffset);
  const end = complete.length - offset;
  const start = Math.max(0, end - count);
  const shownCandles = complete.slice(start, end);
  const volumeHeight = showVolume ? Math.min(110, Math.max(44, height * 0.17)) : 0;
  const priceHeight = height - padding.top - padding.bottom - volumeHeight - (showVolume ? 24 : 4);
  const volumeTop = padding.top + priceHeight + (showVolume ? 20 : 0);
  const volumeBottom = volumeTop + volumeHeight;
  const plotWidth = width - padding.left - padding.right;
  const dataWidth = plotWidth - (workspaceMode ? Math.min(40, plotWidth * 0.04) : 0);
  const step = dataWidth / Math.max(shownCandles.length, 1);
  const candleBodyWidth = Math.max(1, Math.min(mobileMode ? 32 : 12, step * 0.62));
  const maKeys: MaKey[] = ["ma5", "ma20", "ma60", "ma120"];
  const foreignAvgValues =
    indicators.foreignAvg && chart?.foreign_avg_source === "scan_snapshot" && chart?.foreign_avg_method === "gross_foreign_buy_vwap_v1"
      ? [pickPrimaryForeignAvg(normalizeForeignAvgLevels(chart?.foreign_avg))?.value].filter((value): value is number => typeof value === "number")
      : [];

  const priceValues = shownCandles.flatMap((candle) => {
    const high = numberOrNull(candle.high) ?? numberOrNull(candle.close);
    const low = numberOrNull(candle.low) ?? numberOrNull(candle.close);
    const maValues = maKeys.filter((key) => indicators[key]).map((key) => numberOrNull(candle[key])).filter((value): value is number => value !== null);
    const band = bands?.get(candle.date);
    return [high, low, ...maValues, band?.upper ?? null, band?.lower ?? null].filter((value): value is number => value !== null);
  });
  const boxUpper = numberOrNull(chart?.box_upper);
  const boxLower = numberOrNull(chart?.box_lower);
  const referencePrices = scalePrices.filter(value => Number.isFinite(value) && value > 0);
  const maxPrice = Math.max(...priceValues, ...referencePrices, ...foreignAvgValues, indicators.boxUpper ? boxUpper ?? -Infinity : -Infinity);
  const minPrice = Math.min(...priceValues, ...referencePrices, ...foreignAvgValues, indicators.boxLower ? boxLower ?? Infinity : Infinity);
  const priceMargin = Math.max((maxPrice - minPrice) * (workspaceMode ? 0.14 : 0.07), maxPrice * 0.005, 1);
  const scaleMax = maxPrice + priceMargin;
  const scaleMin = Math.max(0, minPrice - priceMargin);
  const priceRange = Math.max(scaleMax - scaleMin, 1);
  const maxVolume = Math.max(...shownCandles.map((candle) => numberOrNull(candle.volume) ?? 0), 1);

  const priceY = (value: number | null | undefined) => {
    const numeric = numberOrNull(value);
    if (numeric === null) return null;
    return padding.top + ((scaleMax - numeric) / priceRange) * priceHeight;
  };
  const volumeY = (value: number | null | undefined) => {
    const numeric = numberOrNull(value) ?? 0;
    return volumeBottom - (numeric / maxVolume) * volumeHeight;
  };

  const plotted = shownCandles.map((candle, index): PlottedCandle => {
    const x = padding.left + step * index + step / 2;
    const close = numberOrNull(candle.close) ?? 0;
    return {
      ...candle,
      x,
      openY: priceY(candle.open) ?? priceY(close) ?? padding.top,
      highY: priceY(candle.high) ?? priceY(close) ?? padding.top,
      lowY: priceY(candle.low) ?? priceY(close) ?? padding.top + priceHeight,
      closeY: priceY(close) ?? padding.top,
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

  const rawTickStep = priceRange / Math.max(2, Math.floor(priceHeight / 68));
  const magnitude = 10 ** Math.floor(Math.log10(rawTickStep));
  const tickStep = ([1, 2, 2.5, 5, 10].find((value) => value * magnitude >= rawTickStep) ?? 10) * magnitude;
  const priceTicks: { value: number; y: number }[] = [];
  for (let value = Math.ceil(scaleMin / tickStep) * tickStep; value <= scaleMax; value += tickStep) {
    priceTicks.push({ value, y: priceY(value)! });
  }
  const dateStride = Math.max(1, Math.ceil(shownCandles.length / Math.max(2, Math.floor(plotWidth / 125))));
  const dateTicks = plotted.filter((_, index) => index % dateStride === 0);
  const lastTick = plotted[plotted.length - 1];
  if (dateTicks[dateTicks.length - 1].date !== lastTick.date) {
    if (lastTick.x - dateTicks[dateTicks.length - 1].x < 85 && dateTicks.length > 1) dateTicks.pop();
    dateTicks.push(lastTick);
  }
  return {
    dataWidth,
    priceTicks,
    dateTicks,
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
    priceBottom: padding.top + priceHeight,
    volumeBottom,
    volumeTop,
    priceY,
    priceFromY: (rawY: number) => {
      const y = clamp(rawY, padding.top, padding.top + priceHeight);
      return scaleMax - ((y - padding.top) / priceHeight) * priceRange;
    },
    boxUpperY: priceY(boxUpper),
    boxLowerY: priceY(boxLower),
    maPath: (key: MaKey) => buildPath(plotted.map((candle) => ({ x: candle.x, y: candle.maY[key] }))),
  };
}

export function StockPriceChart({
  chart,
  candleLabel = "일봉",
  disclosures = [],
  stockCode,
  annotationsEnabled = false,
  activePeriod,
  onPeriodChange,
  availableWindows = DEFAULT_AVAILABLE_WINDOWS,
  historyStatus,
  onHistoryRetry,
  workspaceMode = false,
  mobileMode = false,
  patternOverlay = null,
  searchOverlays = [],
  focusedOverlayId = null,
  onLineColorsChange,
  overlayLegendItems = searchOverlays.map(overlay => ({ ...overlay, visible: true })),
  onToggleOverlay,
  toolbarActions,
  toolbarStart,
  plotLegend,
  requestedIndicator,
  persistPreferences = true,
  onViewUntil,
}: {
  candleLabel?: string;
  chart: PublicStockChart | null | undefined;
  /** chartDate routes a filing to a period bar without changing its actual filing date. */
  disclosures?: Array<PublicStockDisclosureItem & { chartDate?: string }>;
  stockCode?: string;
  annotationsEnabled?: boolean;
  activePeriod: number;
  onPeriodChange: (period: number) => void;
  availableWindows?: number[];
  historyStatus?: "loading" | "ready" | "failed";
  onHistoryRetry?: () => void;
  workspaceMode?: boolean;
  mobileMode?: boolean;
  patternOverlay?: StockChartOverlay | null;
  searchOverlays?: StockChartOverlay[];
  focusedOverlayId?: string | null;
  onLineColorsChange?: (colors: Record<string, string>) => void;
  overlayLegendItems?: Array<StockChartOverlay & { visible: boolean }>;
  onToggleOverlay?: (id: string) => void;
  toolbarActions?: ReactNode;
  toolbarStart?: ReactNode;
  plotLegend?: ReactNode;
  requestedIndicator?: SearchIndicatorRequest;
  persistPreferences?: boolean;
  /** Offers a past-date view from the selected bar's card when the date is eligible. */
  onViewUntil?: { allowed: (date: string) => boolean; open: (date: string) => void };
}) {
  const overlayClipId = `pattern-clip-${useId().replace(/:/g, "")}`;
  const [hoveredMark, setHoveredMark] = useState<string | null>(null);
  const [slopeDetail, setSlopeDetail] = useState<{ id: string; slope: RegressionSlope; steps: number } | null>(null);
  const [selectedDisclosureDates, setSelectedDisclosureDates] = useState<string[]>([]);
  useEffect(() => { if (slopeDetail && !searchOverlays.some((item) => item.id === slopeDetail.id)) setSlopeDetail(null); }, [searchOverlays, slopeDetail]);
  const candles = chart?.candles || [];
  const lastDataCandle = completeCandles(candles).slice(-1)[0];
  const totalCandles = completeCandles(candles).length;
  const minimumBars = candleLabel === "일봉" ? MIN_RENDERABLE_CANDLES : 2;
  const chartDataReady = totalCandles >= minimumBars;
  const supportedWindows = useMemo(
    () => Array.from(new Set(availableWindows.filter((period) => (
      Number.isFinite(period) && period > 0 && (period === 1827 || !chart?.static_fallback || period <= totalCandles)
    )))),
    [availableWindows, chart?.static_fallback, totalCandles],
  );
  const minVisible = Math.min(totalCandles || MIN_VISIBLE, mobileMode ? 6 : MIN_VISIBLE);
  const [visibleCount, setVisibleCount] = useState(DEFAULT_VISIBLE);
  const [offsetFromEnd, setOffsetFromEnd] = useState(0);
  const [indicatorToggles, setIndicatorToggles] = useState(DEFAULT_INDICATOR_TOGGLES);
  const [selectedIndicators, setSelectedIndicators] = useState(DEFAULT_INDICATOR_TOGGLES);
  const [chartType, setChartType] = useState<ChartType>(() => workspaceMode ? readChartType() : "candles");
  const [baselinePercent, setBaselinePercent] = useState(50);
  const [showRangeLabels, setShowRangeLabels] = useState(true);
  const chartTypeMenuRef = useRef<HTMLDetailsElement | null>(null);
  const chartControlsRef = useRef<HTMLDivElement | null>(null);
  const chartTypeLabel = CHART_TYPES.find((item) => item.id === chartType)!.label;
  const [technicalSettings, setTechnicalSettings] = useState(readIndicatorSettings);
  const manualTechnicalSettings = useRef(technicalSettings);
  const withRequestedIndicators = (manual: IndicatorSettings, fields = requestedIndicator?.fields) => {
    const next = withSearchIndicators(manual, fields);
    if (workspaceMode) for (const field of fields || []) {
      const kind = SEARCH_INDICATORS[field];
      if (manual[kind].added) next[kind] = { ...next[kind], visible: manual[kind].visible };
    }
    return next;
  };
  const [activeOscillator, setActiveOscillator] = useState<OscillatorKind>("rsi");
  const [hoverDate, setHoverDate] = useState<string | null>(null);
  const [hoverY, setHoverY] = useState<number | null>(null);
  const technicalValues = useMemo(() => calculateChartIndicators([
    ...(chart?.indicator_history || []).filter((bar) => candles[0] && bar.date < candles[0].date), ...candles,
  ], technicalSettings), [chart?.indicator_history, candles, technicalSettings]);
  const showBands = technicalSettings.bb.added && technicalSettings.bb.visible;
  const showVolume = technicalSettings.volume.added && technicalSettings.volume.visible;
  const oscillatorKinds = (["rsi", "macd", "bbw", "adx"] as OscillatorKind[]).filter((kind) => technicalSettings[kind].added && technicalSettings[kind].visible);
  const shownOscillator = oscillatorKinds.includes(activeOscillator) ? activeOscillator : oscillatorKinds[0];
  const [lineColors, setLineColors] = useState<Record<ChartColorTargetKey, string>>(
    () => (workspaceMode ? readChartLineColors() : { ...DEFAULT_LINE_COLORS }),
  );
  useEffect(() => { onLineColorsChange?.(lineColors); }, [lineColors, onLineColorsChange]);
  const [selectedCandleDate, setSelectedCandleDate] = useState<string | null>(null);
  useEffect(() => {
    setTechnicalSettings(withRequestedIndicators(manualTechnicalSettings.current));
    if (requestedIndicator) setActiveOscillator(SEARCH_INDICATORS[requestedIndicator.focus]);
  }, [requestedIndicator]);
  const [annotationTool, setAnnotationTool] = useState<AnnotationTool>("navigate");
  const [annotations, setAnnotations] = useState<ChartAnnotation[]>(() => (
    annotationsEnabled && stockCode ? readChartAnnotations(stockCode) : []
  ));
  const [draftLine, setDraftLine] = useState<ChartLineAnnotation | ChartMeasurement | null>(null);
  const [measurement, setMeasurement] = useState<ChartMeasurement | null>(null);
  const measurementPointerRef = useRef<{ x: number; y: number; finishing: boolean; pointerId: number } | null>(null);
  const chartContainerRef = useRef<HTMLDivElement | null>(null);
  const [dimensions, setDimensions] = useState({ width: WIDTH, height: HEIGHT });
  const { width, height } = dimensions;
  const padding = useMemo(() => {
    // Workspace legends occupy their own flow row; do not reserve that space twice.
    const base = workspaceMode ? { ...DEFAULT_PADDING, top: 8 } : DEFAULT_PADDING;
    if (!mobileMode) return base;
    const values = candles.flatMap((bar) => [bar.high, bar.ma5, bar.ma20, bar.ma60, bar.ma120]);
    const maxPrice = Math.max(0, ...values.filter((value): value is number => typeof value === "number" && Number.isFinite(value)), chart?.box_upper || 0);
    // Full KRW labels remain readable, including million-won stocks.
    const right = Math.max(52, formatNumber(maxPrice * 1.1, 0).length * 6 + 10);
    return { ...base, left: 10, right };
  }, [candles, chart?.box_upper, mobileMode, workspaceMode]);
  const chartSvgRef = useRef<SVGSVGElement | null>(null);
  const dragStartRef = useRef<{ x: number; offset: number } | null>(null);
  const touchPointersRef = useRef(new Map<number, { x: number; y: number }>());
  const pinchRef = useRef<{ distance: number; count: number; anchorIndex: number } | null>(null);
  const pointerCandleDateRef = useRef<string | null>(null);
  const dragMovedRef = useRef(false);
  const overlayScalePrices = useMemo(() => searchOverlays.flatMap(overlay => overlay.scalePrices || []), [searchOverlays]);
  const chartView = useMemo(() => buildChartView(candles, chart, visibleCount, offsetFromEnd, width, height, indicatorToggles, showVolume, showBands ? technicalValues : undefined, mobileMode, padding, workspaceMode, minimumBars, overlayScalePrices), [candles, chart, offsetFromEnd, visibleCount, width, height, indicatorToggles, showVolume, showBands, technicalValues, mobileMode, padding, workspaceMode, minimumBars, overlayScalePrices]);
  useEffect(() => {
    if (!workspaceMode || !persistPreferences) return;
    try { window.localStorage.setItem(CHART_TYPE_STORAGE_KEY, chartType); } catch { /* Browser storage is optional. */ }
  }, [chartType, workspaceMode, persistPreferences]);
  useEffect(() => {
    const controls = chartControlsRef.current;
    const closeOtherMenus = (event: Event) => {
      const opened = event.target;
      if (!(opened instanceof HTMLDetailsElement) || !opened.open || !opened.matches(".chart-tools-menu")) return;
      for (const menu of controls?.querySelectorAll<HTMLDetailsElement>("details.chart-tools-menu") ?? []) {
        if (menu !== opened) menu.open = false;
      }
    };
    const closeOutside = (event: PointerEvent) => {
      for (const menu of chartControlsRef.current?.querySelectorAll<HTMLDetailsElement>("details.chart-tools-menu") ?? []) {
        if (menu?.open && event.target instanceof Node && !menu.contains(event.target)) menu.open = false;
      }
    };
    document.addEventListener("pointerdown", closeOutside);
    controls?.addEventListener("toggle", closeOtherMenus, true);
    return () => {
      document.removeEventListener("pointerdown", closeOutside);
      controls?.removeEventListener("toggle", closeOtherMenus, true);
    };
  }, []);
  useEffect(() => {
    const element = chartSvgRef.current;
    if (!element || !workspaceMode) return;
    const observer = new ResizeObserver(([entry]) => {
      const next = { width: Math.max(240, Math.round(entry.contentRect.width)), height: Math.max(220, Math.round(entry.contentRect.height)) };
      setDimensions((current) => current.width === next.width && current.height === next.height ? current : next);
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [workspaceMode]);
  const indicatorPoints = useMemo(() => (chartView?.plotted || []).map((bar) => ({ date: bar.date, x: bar.x, values: technicalValues.get(bar.date), noTrade: bar.volume === 0 && (bar.previousClose == null || bar.previousClose === numberOrNull(bar.close)) })), [chartView, technicalValues]);
  const cursorDate = hoverDate ?? selectedCandleDate;
  const cursorCandle = chartView?.plotted.find((bar) => bar.date === cursorDate);
  const cursorY = hoverDate ? hoverY : cursorCandle?.closeY ?? null;
  const indicatorFocus = indicatorPoints.find((point) => point.date === cursorDate) ?? indicatorPoints[indicatorPoints.length - 1];
  const selectableCandles = useMemo(() => completeCandles(candles), [candles]);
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
  const observedOverlays = useMemo(() => {
    if (!chartView) return [];
    const allDates = new Map(completeCandles(candles).map((bar, index) => [disclosureDateKey(bar.date), index]));
    const start = allDates.get(disclosureDateKey(chartView.firstDate));
    if (start === undefined) return [];
    const project = (point: { date: string; price: number; barOffset?: number }) => {
      const index = allDates.get(disclosureDateKey(point.date));
      const y = chartView.priceY(point.price);
      if (index === undefined || y === null) return null;
      return { x: chartView.plotted[0].x + (index - start + (point.barOffset || 0)) * chartView.candleHitWidth, y };
    };
    // Keep offscreen endpoints and clip paths, so zoom/pan never invent new anchors.
    const seenLabels = new Set<string>(), seenPaths = new Set<string>(), seenMeasurements = new Set<string>();
    let measurementSlot = 0;
    const ink: { x: number; y: number }[] = chartView.plotted.flatMap((bar) => [{ x: bar.x, y: bar.highY }, { x: bar.x, y: bar.lowY }, { x: bar.x, y: bar.closeY }]);
    const activeOverlays = [...(patternOverlay ? [patternOverlay] : []), ...searchOverlays];
    const overlays = activeOverlays.sort((a, b) => Number(b.id === focusedOverlayId) - Number(a.id === focusedOverlayId)).map((overlay) => {
      const labels: { label: string; detailLabel?: string; color?: string; kind?: "crossing"; point: { x: number; y: number }; labelX: number; labelY: number; lines: string[]; labelWidth: number; labelHeight: number; circle: boolean; date: string; price: number; slopeButton?: boolean; showLabel: boolean; markKey: string; priceCaption: boolean }[] = [];
      const addLabel = (mark: StockChartOverlay["marks"][number], circle: boolean, anchor = project(mark), slopeButton = false, priceCaption = false) => {
        const key = `${mark.date}:${mark.price}:${mark.label}:${mark.detailLabel || ""}`;
        if (!anchor || anchor.x < padding.left || anchor.x > width - padding.right || anchor.y < padding.top || anchor.y > chartView.priceBottom || seenLabels.has(key)) return;
        seenLabels.add(key);
        const markKey = `${overlay.id}:${mark.date}:${mark.price}`;
        const focused = overlay.id === focusedOverlayId;
        const detailed = hoveredMark === markKey || focused;
        const name = overlay.compactMarks ? mark.label.replace("고점", "고가").replace("저점", "저가") : mark.label;
        const label = mark.detailLabel && hoveredMark === markKey ? mark.detailLabel
          : overlay.compactMarks && detailed && circle ? `${name} · ${dateLabel(mark.date)} · ${formatNumber(mark.price, 0)}원` : name;
        // A compact event may leave a context dot uncaptioned; its full evidence stays interactive.
        const showLabel = Boolean(label);
        labels.push({ ...mark, label, showLabel, markKey, color: mark.color || overlay.color, point: anchor, labelX: anchor.x, labelY: anchor.y - 9, circle, lines: [], labelWidth: 0, labelHeight: 0, slopeButton, priceCaption });
      };
      const paths = overlay.paths.flatMap((path) => {
        path = { ...path, color: path.lineKey ? lineColors[path.lineKey] : path.color };
        const key = JSON.stringify([path.points, path.color || overlay.color, path.boundary, path.extension]);
        if (seenPaths.has(key)) return [];
        seenPaths.add(key);
        const projected = path.points.map(project).filter((point): point is { x: number; y: number } => point !== null);
        for (let i = 1; i < projected.length; i++) {
          const a = projected[i - 1], b = projected[i], steps = Math.max(1, Math.ceil(Math.abs(b.x - a.x) / 24));
          for (let j = 0; j <= steps; j++) ink.push({ x: a.x + (b.x - a.x) * j / steps, y: a.y + (b.y - a.y) * j / steps });
        }
        const visible = projected.filter((p) => p.x >= padding.left && p.x <= width - padding.right);
        const end = path.points[path.points.length - 1];
        const captionMark = path.labelMark && project(path.labelMark);
        const captionVisible = captionMark && captionMark.x >= padding.left && captionMark.x <= width - padding.right
          && captionMark.y >= padding.top && captionMark.y <= chartView.priceBottom;
        if (end && path.endLabel && visible.length && !captionVisible) {
          if (path.lineKey) {
            // Name an MA at its own visible endpoint, including its price.
            // Floating mid-curve labels can look attached to a nearby MA.
            const anchorMark = [...path.points].reverse().find(mark => {
              const point = project(mark);
              return point && point.x >= padding.left && point.x <= width - padding.right
                && point.y >= padding.top && point.y <= chartView.priceBottom;
            });
            if (anchorMark) {
              const captions = (overlay.measurements || []).filter(measurement => measurement.caption && !measurement.hoverOnly
                && measurement.lineKey === path.lineKey && measurement.from.price === anchorMark.price
                && disclosureDateKey(measurement.from.date) === disclosureDateKey(anchorMark.date))
                .map(measurement => measurement.caption!);
              addLabel({ ...anchorMark, label: [`${path.endLabel} ${formatNumber(anchorMark.price, 0)}원`, ...new Set(captions)].join("\n"), color: path.color }, true, project(anchorMark), false, true);
            }
          } else {
            // Tie boundary captions to the visible line end, rather than a
            // floating position shared with several nearby price lines.
            addLabel({ ...end, label: path.endLabel, color: path.color }, false, project(end), false, true);
          }
        }
        return [{ ...path, d: buildPath(projected) }];
      });
      const bands = (overlay.bands || []).flatMap((band) => {
        const lower = band.points.map((p) => project({ date: p.date, price: p.lower }));
        const upper = band.points.map((p) => project({ date: p.date, price: p.upper }));
        if (lower.some((p) => !p) || upper.some((p) => !p)) return [];
        return [{ ...band, d: `${buildPath([...lower, ...upper.reverse()] as { x: number; y: number }[])} Z` }];
      });
      overlay.marks.forEach((mark) => {
        const measurements = overlay.measurements?.filter((measurement) => measurement.labelAtMark
          && !measurement.hoverOnly && disclosureDateKey(measurement.to.date) === disclosureDateKey(mark.date) && measurement.to.price === mark.price) || [];
        const priceCaption = overlay.paths.some(path => path.labelMark
          && path.labelMark.price === mark.price && disclosureDateKey(path.labelMark.date) === disclosureDateKey(mark.date));
        addLabel({ ...mark, label: [mark.label, ...measurements.map((measurement) => measurement.label)].join("\n") }, true, project(mark), false, priceCaption);
      });
      const measurements = (overlay.measurements || []).flatMap((measurement) => {
        if (measurement.hoverOnly && hoveredMark !== `${overlay.id}:${measurement.to.date}:${measurement.to.price}`) return [];
        measurement = { ...measurement, color: measurement.lineKey ? lineColors[measurement.lineKey] : measurement.color };
        const key = JSON.stringify(measurement);
        const from = project(measurement.from), to = project(measurement.to);
        if (!from || !to || to.x < padding.left || to.x > width - padding.right || seenMeasurements.has(key)) return [];
        seenMeasurements.add(key);
        const x = Math.max(padding.left + 16, to.x - 18 - measurementSlot++ * 32);
        const captionAtMark = measurement.labelAtMark && labels.some((mark) => mark.circle
          && disclosureDateKey(mark.date) === disclosureDateKey(measurement.to.date) && mark.price === measurement.to.price)
          || measurement.caption && labels.some(mark => mark.circle && mark.price === measurement.from.price
            && disclosureDateKey(mark.date) === disclosureDateKey(measurement.from.date) && mark.label.split("\n").includes(measurement.caption!));
        if (!captionAtMark) addLabel({ ...measurement.to, label: measurement.label, color: measurement.color }, false, { x, y: (from.y + to.y) / 2 });
        return [{ ...measurement, from: { ...from, price: measurement.from.price }, to: { ...to, price: measurement.to.price }, x }];
      });
      let slopeTriangle: { from: { x: number; y: number }; to: { x: number; y: number }; steps: number } | null = null;
      if (overlay.slope) {
        const slope = overlay.slope, first = project(slope.from), last = project(slope.to);
        if (first && last && last.x > first.x) {
          const left = Math.max(padding.left + 8, first.x), right = Math.min(width - padding.right - 8, last.x);
          const available = Math.floor((right - left) / chartView.candleHitWidth);
          if (available >= 1) {
            const steps = Math.min(available, slope.period === 20 ? 5 : 10);
            const run = steps * chartView.candleHitWidth;
            const x = left + Math.max(0, right - left - run) * (slope.period === 20 ? .72 : .25);
            const y = (x: number) => first.y + (last.y - first.y) * (x - first.x) / (last.x - first.x);
            slopeTriangle = { from: { x, y: y(x) }, to: { x: x + run, y: y(x + run) }, steps };
            const a = slopeTriangle.from, b = slopeTriangle.to;
            addLabel({ ...slope.to, label: `${slope.period}일 종가 회귀선 기울기 ${regressionPercent(slope.percent)}%/일 ⓘ`, color: slope.color }, false, { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }, true);
            addLabel({ ...slope.from, label: `${steps}거래일`, color: slope.color }, false, { x: (a.x + b.x) / 2, y: a.y + (b.y <= a.y ? 18 : -18) });
            addLabel({ ...slope.to, label: `${slope.perDay > 0 ? "+" : ""}${formatNumber(slope.perDay * steps, 2)}원`, color: slope.color }, false, { x: b.x + 8, y: (a.y + b.y) / 2 });
          }
        }
      }
      return { ...overlay, paths, bands, labels, measurements, slopeTriangle };
    });
    // Place explanations in two dimensions; leaders preserve the real price anchors.
    const occupied: { x: number; y: number; w: number; h: number; anchor: { x: number; y: number } }[] = [];
    const maxWidth = Math.min(285, (width - padding.left - padding.right) * .8);
    const textWidth = (text: string) => [...text].reduce((sum, c) => sum + (/[^\x00-\x7F]/.test(c) ? 11 : 6.2), 0);
    // Leaders run from the price anchor to the nearest box edge, as rendered below.
    const leaderEnd = (anchor: { x: number; y: number }, box: { x: number; y: number; w: number; h: number }) =>
      ({ x: Math.max(box.x, Math.min(box.x + box.w, anchor.x)), y: Math.max(box.y, Math.min(box.y + box.h, anchor.y)) });
    const turn = (p: { x: number; y: number }, q: { x: number; y: number }, r: { x: number; y: number }) => Math.sign((q.x - p.x) * (r.y - p.y) - (q.y - p.y) * (r.x - p.x));
    const crosses = (a: { x: number; y: number }, b: { x: number; y: number }, c: { x: number; y: number }, d: { x: number; y: number }) =>
      turn(a, b, c) * turn(a, b, d) < 0 && turn(c, d, a) * turn(c, d, b) < 0;
    const visibleLabels = overlays.flatMap((overlay) => overlay.labels).filter(label => label.showLabel);
    for (const label of visibleLabels) {
      let line = "";
      for (const c of label.label) {
        if (c === "\n") { if (line) label.lines.push(line.trimEnd()); line = ""; continue; }
        if (line && textWidth(line + c) > maxWidth) {
          const boundary = line.lastIndexOf(" ");
          label.lines.push(boundary > 0 ? line.slice(0, boundary) : line);
          line = boundary > 0 ? line.slice(boundary + 1) : "";
        }
        line += c;
      }
      if (line) label.lines.push(line);
      label.labelWidth = Math.max(...label.lines.map(textWidth)) + 8;
      label.labelHeight = label.lines.length * 15 + 4;
    }
    // Place level captions before pivot/date notes. Price order is a constraint,
    // not an overlap penalty that another placement preference can outweigh.
    const priceCaptions = visibleLabels.filter(label => label.priceCaption).sort((a, b) => b.price - a.price);
    const captionHeights = priceCaptions.map(label => label.labelHeight);
    let previousCaptionBottom: number | undefined;
    for (const label of [...priceCaptions, ...visibleLabels.filter(label => !label.priceCaption)]) {
      const w = label.labelWidth, h = label.labelHeight;
      const range = label.priceCaption
        ? priceCaptionYRange(captionHeights, priceCaptions.indexOf(label), padding.top + 2, chartView.priceBottom - 2, previousCaptionBottom)
        : { min: padding.top + 2, max: chartView.priceBottom - h - 2 };
      let best = { x: 0, y: 0, score: Infinity };
      for (const dy of [-24, 24, -52, 52, -84, 84, -120, 120, -160, 160]) for (const dx of [0, -90, 90, -180, 180, -280, 280]) {
        const x = Math.max(padding.left + 2, Math.min(width - padding.right - w - 2, label.point.x - w / 2 + dx));
        const y = Math.max(range.min, Math.min(range.max, label.point.y + dy - h / 2));
        const overlap = occupied.reduce((sum, box) => sum + Math.max(0, Math.min(x + w + 5, box.x + box.w) - Math.max(x - 5, box.x)) * Math.max(0, Math.min(y + h + 4, box.y + box.h) - Math.max(y - 4, box.y)), 0);
        const crossed = ink.filter((p) => p.x >= x && p.x <= x + w && p.y >= y && p.y <= y + h).length;
        // When zoom compresses nearby price levels, keep captions in the same vertical
        // order as their anchors so a resistance caption never sits under a support one.
        const end = leaderEnd(label.point, { x, y, w, h });
        const tangled = occupied.filter((box) => {
          const sameColumn = Math.min(x + w, box.x + box.w) > Math.max(x, box.x);
          const rise = label.point.y - box.anchor.y;
          const inverted = sameColumn && Math.abs(rise) > 3 && rise * (y + h / 2 - box.y - box.h / 2) < 0;
          return inverted || crosses(label.point, end, box.anchor, leaderEnd(box.anchor, box));
        }).length;
        const score = overlap * 1000 + tangled * 20000 + crossed * 28 + Math.hypot(x + w / 2 - label.point.x, y + h / 2 - label.point.y);
        if (score < best.score) best = { x, y, score };
      }
      label.labelX = best.x; label.labelY = best.y; label.labelWidth = w; label.labelHeight = h;
      if (label.priceCaption) previousCaptionBottom = best.y + h;
      occupied.push({ x: best.x, y: best.y, w, h, anchor: label.point });
    }
    return overlays;
  }, [candles, chartView, patternOverlay, searchOverlays, lineColors, focusedOverlayId, hoveredMark, workspaceMode]);
  const disclosuresByChartDate = useMemo(() => {
    const groups = new Map<string, PublicStockDisclosureItem[]>();
    for (const item of disclosures) {
      const date = disclosureDateKey(item.chartDate ?? item.received_at);
      if (!date || !disclosureDateKey(item.received_at) || !item.title.trim()) continue;
      const group = groups.get(date) || [];
      group.push(item);
      groups.set(date, group);
    }
    return groups;
  }, [disclosures]);
  const selectedDisclosures = selectedDisclosureDates.flatMap(date => disclosuresByChartDate.get(date) || []);
  const disclosureHitSize = mobileMode ? 32 : 28;
  const visibleDisclosureMarkers = (chartView?.plotted || [])
    .filter((candle) => disclosuresByChartDate.has(disclosureDateKey(candle.date)))
    .reduce<Array<{ x: number; dates: string[] }>>((markers, candle) => {
      const previous = markers[markers.length - 1];
      const date = disclosureDateKey(candle.date);
      if (previous && candle.x - previous.x <= disclosureHitSize) {
        const dates = [...previous.dates, date];
        const x = ((previous.x * previous.dates.length) + candle.x) / dates.length;
        return [...markers.slice(0, -1), { x, dates }];
      }
      return [...markers, { x: candle.x, dates: [date] }];
    }, []);
  const selectedCandle = chartView?.plotted.find((candle) => candle.date === selectedCandleDate) ?? null;
  const selectedMovePct = closeMovePct(selectedCandle);
  const selectedPreviousCloseMovePct = previousCloseMovePct(selectedCandle);
  // Values of the indicators already shown on the chart for the selected bar, read from
  // the same calculation the chart and indicator panes use (display only).
  const selectedIndicatorRows: Array<{ label: string; value: string }> = [];
  if (selectedCandle) {
    const values = technicalValues.get(selectedCandle.date);
    const price = (label: string, value: number | null | undefined) => { if (numberOrNull(value) !== null) selectedIndicatorRows.push({ label, value: displayPrice(value) }); };
    const reading = (label: string, value: number | null | undefined, unit = "") => { if (typeof value === "number" && Number.isFinite(value)) selectedIndicatorRows.push({ label, value: `${indicatorValueLabel(value)}${unit}` }); };
    for (const key of ["ma5", "ma20", "ma60", "ma120"] as MaKey[]) if ((indicatorToggles as Record<string, boolean>)[key]) price(key.toUpperCase(), selectedCandle[key]);
    if (showBands) { price("볼린저 상단", values?.upper); price("볼린저 하단", values?.lower); }
    for (const kind of oscillatorKinds) {
      if (kind === "rsi") reading(`RSI(${technicalSettings.rsi.period})`, values?.rsi);
      if (kind === "macd") { reading("MACD", values?.macd); reading("MACD 신호", values?.signal); reading("MACD 막대", values?.histogram); }
      if (kind === "bbw") reading("밴드 폭(BBW)", values?.bbw, "%");
      if (kind === "adx") { reading("ADX", values?.adx); reading("+DI", values?.plusDi); reading("−DI", values?.minusDi); }
    }
  }
  const latestCandle = chartView?.plotted[chartView.plotted.length - 1] ?? null;
  const latestClose = numberOrNull(latestCandle?.close);
  const latestMovePct = closeMovePct(latestCandle);
  const maxVisible = Math.max(minVisible, workspaceMode || mobileMode ? totalCandles || DEFAULT_VISIBLE : Math.min(totalCandles || DEFAULT_VISIBLE, activePeriod || DEFAULT_VISIBLE));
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
  const chartInteractionLabel = mobileMode
    ? `${chartTypeLabel} 차트. 두 손가락으로 확대·축소하고 한 손가락으로 좌우 이동합니다. 방향키로 이동하고 +·- 키로 확대·축소할 수 있습니다.`
    : annotationsEnabled
    ? `${chartTypeLabel} 차트. 마우스휠로 확대 축소하거나 드래그로 좌우 이동할 수 있습니다. 선과 점은 그리기 도구로 표시할 수 있습니다.${disclosuresByChartDate.size ? " D 버튼으로 공시 목록을 열 수 있습니다." : ""}`
    : `${chartTypeLabel} 차트. 차트를 눌러 날짜별 상세정보를 확인하고, 마우스휠로 확대 축소하거나 드래그로 좌우 이동할 수 있습니다.${disclosuresByChartDate.size ? " D 버튼으로 공시 목록을 열 수 있습니다." : ""}`;
  const maPaths = useMemo(
    () => ({
      ma5: chartView?.maPath("ma5") ?? "",
      ma20: chartView?.maPath("ma20") ?? "",
      ma60: chartView?.maPath("ma60") ?? "",
      ma120: chartView?.maPath("ma120") ?? "",
    }),
    [chartView],
  );

  const viewportDataRef = useRef({ identity: "", count: 0 });
  const handledIndicatorRequest = useRef<typeof requestedIndicator>();
  const seenIntervalOverlays = useRef(new Set<string>());
  useEffect(() => {
    if (candleLabel === "일봉") return;
    const added = searchOverlays.filter(item => !seenIntervalOverlays.current.has(item.id));
    seenIntervalOverlays.current = new Set(searchOverlays.map(item => item.id));
    if (!added.length) return;
    const dates = new Set(added.flatMap(item => item.paths.flatMap(path => path.points.map(point => point.date))));
    const indices = candles.flatMap((bar, i) => dates.has(bar.date) ? [i] : []);
    if (!indices.length) return;
    const start = Math.max(0, Math.min(...indices) - 4), end = Math.min(candles.length, Math.max(...indices) + 5);
    setVisibleCount(Math.max(minVisible, end - start));
    setOffsetFromEnd(candles.length - end);
  }, [searchOverlays, candleLabel, candles, minVisible]);

  useEffect(() => {
    const identity = `${stockCode}:${activePeriod}:${mobileMode}`;
    const previous = viewportDataRef.current;
    if (previous.identity !== identity || previous.count === 0 || !workspaceMode) {
      setVisibleCount(Math.max(minVisible, Math.min(totalCandles || DEFAULT_VISIBLE, mobileMode ? DEFAULT_VISIBLE : activePeriod || DEFAULT_VISIBLE)));
      setOffsetFromEnd(0);
      setDraftLine(null);
    } else if (totalCandles > previous.count && pinchRef.current) {
      // Prepending history preserves both the visible dates and an active pinch anchor.
      pinchRef.current.anchorIndex += totalCandles - previous.count;
    }
    viewportDataRef.current = { identity, count: totalCandles };
  }, [activePeriod, totalCandles, mobileMode, minVisible, stockCode, workspaceMode]);

  // A past-date view ends earlier: show its final bar at the right edge.
  const lastCandleDate = candles.length ? disclosureDateKey(candles[candles.length - 1].date) : "";
  const lastCandleDateRef = useRef(lastCandleDate);
  useEffect(() => {
    if (lastCandleDate && lastCandleDateRef.current && lastCandleDate < lastCandleDateRef.current) setOffsetFromEnd(0);
    lastCandleDateRef.current = lastCandleDate;
  }, [lastCandleDate]);

  useEffect(() => {
    if (!requestedIndicator?.date || handledIndicatorRequest.current === requestedIndicator) return;
    const day = disclosureDateKey(requestedIndicator.date);
    const index = selectableCandles.findIndex(bar => disclosureDateKey(bar.date) === day);
    if (index < 0) return;
    handledIndicatorRequest.current = requestedIndicator;
    setOffsetFromEnd(anchoredChartViewport(selectableCandles.length, visibleCount, index, .5).offset);
    setHoverDate(null);
    setHoverY(null);
    setSelectedCandleDate(selectableCandles[index].date);
  }, [requestedIndicator, selectableCandles, historyStatus]);

  useEffect(() => {
    setAnnotationTool("navigate");
    setDraftLine(null);
    setAnnotations(annotationsEnabled && stockCode ? readChartAnnotations(stockCode) : []);
    setMeasurement(null); measurementPointerRef.current = null;
  }, [annotationsEnabled, stockCode, candleLabel]);

  useEffect(() => {
    if (!annotationsEnabled || !stockCode) return;
    writeChartAnnotations(stockCode, annotations);
  }, [annotations, annotationsEnabled, stockCode]);

  useEffect(() => {
    if (!workspaceMode || !persistPreferences) return;
    try {
      window.localStorage.setItem(CHART_LINE_COLORS_STORAGE_KEY, JSON.stringify(lineColors));
    } catch {
      // 색상 저장소를 사용할 수 없어도 차트 표시 자체는 계속 동작한다.
    }
  }, [lineColors, workspaceMode, persistPreferences]);

  const changeTechnicalSettings = (next: IndicatorSettings) => {
    const added = oscillatorKinds.length === 0 ? null : activeOscillator;
    const newlyVisible = (["rsi", "macd", "bbw", "adx"] as OscillatorKind[]).find((key) => next[key].added && next[key].visible && (!technicalSettings[key].added || !technicalSettings[key].visible));
    if (newlyVisible) setActiveOscillator(newlyVisible);
    else if (added) setActiveOscillator(added);
    setTechnicalSettings(next);
    manualTechnicalSettings.current = retainManualIndicatorChanges(manualTechnicalSettings.current, technicalSettings, next);
    try { if (persistPreferences) window.localStorage.setItem(INDICATOR_STORAGE_KEY, JSON.stringify(manualTechnicalSettings.current)); } catch { /* Optional browser preference. */ }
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
      setVisibleCount(clamp(nextCount, minVisible, maxVisible));
    };

    element.addEventListener("wheel", handleNativeWheel, { passive: false });
    return () => element.removeEventListener("wheel", handleNativeWheel);
  }, [chartDataReady, maxVisible, totalCandles, visibleCount, minVisible]);

  const annotationAnchorFromPointer = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!annotationsEnabled || !chartView || !chartSvgRef.current) return null;
    const rect = chartSvgRef.current.getBoundingClientRect();
    if (!rect.width || !rect.height) return null;
    const x = ((event.clientX - rect.left) / rect.width) * width;
    const y = ((event.clientY - rect.top) / rect.height) * height;
    if (y < padding.top || y > chartView.priceBottom) return null;
    if (x < padding.left || x > width - padding.right) return null;
    const clampedX = clamp(x, padding.left, width - padding.right);
    const candle = chartView.plotted.reduce<PlottedCandle | null>((nearest, candidate) => {
      if (!nearest) return candidate;
      return Math.abs(candidate.x - clampedX) < Math.abs(nearest.x - clampedX) ? candidate : nearest;
    }, null);
    if (!candle) return null;
    return { date: candle.date, price: annotationTool === "measure" ? Math.max(1, Math.round(chartView.priceFromY(y))) : chartView.priceFromY(y) } satisfies ChartAnnotationAnchor;
  };

  const annotationPoint = (anchor: ChartAnnotationAnchor | null | undefined) => {
    if (!anchor || !chartView) return null;
    const candle = chartView.plotted.find((item) => item.date === anchor.date);
    const y = chartView.priceY(anchor.price);
    if (!candle || y === null || y < padding.top || y > chartView.priceBottom) return null;
    return { x: candle.x, y };
  };

  const appendAnnotation = (annotation: ChartAnnotation | ChartMeasurement) => {
    if (annotation.type === "measure") {
      setMeasurement(annotation); setAnnotationTool("navigate"); return;
    }
    setAnnotations((current) => [...current, annotation].slice(-MAX_CHART_ANNOTATIONS));
  };

  const annotationId = () => `chart-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;

  const plotFraction = (clientX: number) => {
    const rect = chartSvgRef.current?.getBoundingClientRect();
    if (!rect?.width) return 0.5;
    const x = (clientX - rect.left) / rect.width * width;
    return clamp((x - padding.left) / (chartView?.dataWidth ?? width - padding.left - padding.right), 0, 1);
  };

  const handlePointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!chartView) return;
    if (annotationTool === "measure" && (!event.isPrimary || measurementPointerRef.current && measurementPointerRef.current.pointerId !== event.pointerId)) return;
    if (annotationTool === "navigate" && (event.target as Element).closest(".chart-indicator-svg")) {
      pointerCandleDateRef.current = nearestDateFromPointer(event.clientX);
    }
    if (workspaceMode && event.pointerType === "touch" && annotationTool === "navigate") {
      touchPointersRef.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
      const points = [...touchPointersRef.current.values()];
      if (points.length === 2) {
        const fraction = plotFraction((points[0].x + points[1].x) / 2);
        pinchRef.current = {
          distance: Math.max(1, Math.hypot(points[0].x - points[1].x, points[0].y - points[1].y)), count: chartView.shownCount,
          anchorIndex: totalCandles - chartView.shownCount - offsetFromEnd + fraction * chartView.shownCount - 0.5,
        };
        dragStartRef.current = null;
        dragMovedRef.current = true;
        touchPointersRef.current.forEach((_point, pointerId) => event.currentTarget.setPointerCapture(pointerId));
        return;
      }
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
      if (annotationTool === "measure") {
        const finishing = draftLine?.type === "measure";
        measurementPointerRef.current = { x: event.clientX, y: event.clientY, finishing, pointerId: event.pointerId };
        event.currentTarget.focus({ preventScroll: true });
        setDraftLine(finishing ? { ...draftLine, end: anchor } : { id: annotationId(), type: "measure", start: anchor, end: anchor });
      } else {
        setDraftLine({ id: annotationId(), type: "line", start: anchor, end: anchor, ...(workspaceMode ? { color: lineColors.drawing } : {}) });
      }
      event.currentTarget.setPointerCapture(event.pointerId);
      return;
    }
    dragStartRef.current = { x: event.clientX, offset: offsetFromEnd };
    // Evidence stays tappable; a second finger or a drag takes ownership of the gesture.
    const touchEvidence = event.pointerType === "touch" && (event.target as Element).closest('.chart-evidence-label[role="button"], .chart-pattern-overlay circle');
    if (!touchEvidence) event.currentTarget.setPointerCapture(event.pointerId);
  };

  const nearestDateFromPointer = (clientX: number) => {
    const rect = chartSvgRef.current?.getBoundingClientRect();
    if (!chartView || !rect?.width) return null;
    const x = (clientX - rect.left) / rect.width * width;
    return chartView.plotted.reduce<PlottedCandle | null>((nearest, bar) => !nearest || Math.abs(bar.x - x) < Math.abs(nearest.x - x) ? bar : nearest, null)?.date ?? null;
  };

  const handlePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (touchPointersRef.current.has(event.pointerId)) {
      touchPointersRef.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
      const points = [...touchPointersRef.current.values()];
      if (pinchRef.current && points.length >= 2) {
        const distance = Math.max(1, Math.hypot(points[0].x - points[1].x, points[0].y - points[1].y));
        const count = clamp(Math.round(pinchRef.current.count * pinchRef.current.distance / distance), minVisible, maxVisible);
        const next = anchoredChartViewport(totalCandles, count, pinchRef.current.anchorIndex, plotFraction((points[0].x + points[1].x) / 2));
        setVisibleCount(next.count);
        setOffsetFromEnd(next.offset);
        return;
      }
    }
    if (chartView && chartSvgRef.current) {
      const rect = chartSvgRef.current.getBoundingClientRect();
      const x = (event.clientX - rect.left) / rect.width * width;
      const y = (event.clientY - rect.top) / rect.height * height;
      const inPlot = x >= padding.left && x <= width - padding.right && y >= padding.top && y <= chartView.volumeBottom;
      const inIndicator = Boolean((event.target as Element).closest(".chart-indicator-svg"));
      setHoverDate(inPlot || inIndicator ? nearestDateFromPointer(event.clientX) : null);
      setHoverY(inPlot && y <= chartView.priceBottom ? y : null);
    }
    if (draftLine) {
      if (draftLine.type === "measure" && (!event.isPrimary || measurementPointerRef.current && measurementPointerRef.current.pointerId !== event.pointerId)) return;
      const anchor = annotationAnchorFromPointer(event);
      if (anchor) setDraftLine((current) => current ? { ...current, end: anchor } : null);
      return;
    }
    const dragStart = dragStartRef.current;
    if (!dragStart || !chartView) return;
    if (Math.abs(dragStart.x - event.clientX) > DRAG_THRESHOLD_PX) {
      dragMovedRef.current = true;
      if (event.pointerType === "touch") event.currentTarget.setPointerCapture(event.pointerId);
    }
    const svgScale = (chartSvgRef.current?.getBoundingClientRect().width ?? width) / width;
    const bars = Math.round((event.clientX - dragStart.x) / (chartView.candleHitWidth * svgScale));
    setOffsetFromEnd(clamp(dragStart.offset + bars, 0, chartView.maxOffset));
  };

  const toggleSelectedCandle = (date: string) => {
    setSelectedCandleDate((current) => current === date ? null : date);
  };

  const stopDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    touchPointersRef.current.delete(event.pointerId);
    if (pinchRef.current) {
      if (!touchPointersRef.current.size) pinchRef.current = null;
      pointerCandleDateRef.current = null;
      dragStartRef.current = null;
      return;
    }
    if (draftLine) {
      const end = annotationAnchorFromPointer(event) || draftLine.end;
      if (draftLine.type === "measure") {
        const gesture = measurementPointerRef.current;
        if (!gesture || gesture.pointerId !== event.pointerId) return;
        measurementPointerRef.current = null;
        if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
        if (gesture && (gesture.finishing || Math.hypot(event.clientX - gesture.x, event.clientY - gesture.y) >= 4)) {
          appendAnnotation({ ...draftLine, end }); setDraftLine(null);
        } else { setDraftLine({ ...draftLine, end }); }
        return;
      }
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
    measurementPointerRef.current = null;
    touchPointersRef.current.clear();
    pinchRef.current = null;
    pointerCandleDateRef.current = null;
    dragMovedRef.current = false;
    dragStartRef.current = null;
    setDraftLine(null);
  };

  const toggleAnnotationTool = (tool: Exclude<AnnotationTool, "navigate">) => {
    measurementPointerRef.current = null;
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
      setDraftLine(annotationTool === "measure" ? { id: annotationId(), type: "measure", start: anchor, end: anchor }
        : { id: annotationId(), type: "line", start: anchor, end: anchor, ...(workspaceMode ? { color: lineColors.drawing } : {}) });
      return;
    }
    if (draftLine.type === "measure") {
      appendAnnotation({ ...draftLine, end: anchor }); setDraftLine(null); return;
    }
    const startPoint = annotationPoint(draftLine.start);
    const endPoint = annotationPoint(anchor);
    if (startPoint && endPoint && Math.hypot(endPoint.x - startPoint.x, endPoint.y - startPoint.y) >= 4) {
      appendAnnotation({ ...draftLine, end: anchor });
    }
    setDraftLine(null);
  };

  const toggleIndicator = (key: IndicatorToggleKey) => {
    setSelectedIndicators((prev) => ({ ...prev, [key]: true }));
    setIndicatorToggles((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const selectLegacyIndicator = (key: IndicatorToggleKey, selected: boolean) => {
    setSelectedIndicators(previous => ({ ...previous, [key]: selected }));
    setIndicatorToggles(previous => ({ ...previous, [key]: selected }));
  };
  const selectTechnicalIndicator = (kind: typeof INDICATOR_KINDS[number], selected: boolean) => {
    manualTechnicalSettings.current = { ...manualTechnicalSettings.current, [kind]: { ...technicalSettings[kind], added: selected, visible: selected } };
    setTechnicalSettings(withRequestedIndicators(manualTechnicalSettings.current));
    try { if (persistPreferences) window.localStorage.setItem(INDICATOR_STORAGE_KEY, JSON.stringify(manualTechnicalSettings.current)); } catch { /* Optional preference. */ }
  };
  const catalogSettings = Object.fromEntries(INDICATOR_KINDS.map(kind => [kind, { ...technicalSettings[kind], added: manualTechnicalSettings.current[kind].added, visible: manualTechnicalSettings.current[kind].added }])) as IndicatorSettings;
  const changeCatalogSettings = (next: IndicatorSettings) => {
    const changed = INDICATOR_KINDS.find(kind => next[kind].visible !== catalogSettings[kind].visible || next[kind].added !== catalogSettings[kind].added);
    if (changed) { selectTechnicalIndicator(changed, next[changed].added && next[changed].visible); return; }
    // Settings updates preserve a selected-but-hidden indicator's visibility.
    const configs = Object.fromEntries(INDICATOR_KINDS.map(kind => [kind, { ...next[kind], added: manualTechnicalSettings.current[kind].added, visible: manualTechnicalSettings.current[kind].visible }])) as IndicatorSettings;
    changeTechnicalSettings(withRequestedIndicators(configs));
  };

  const updateLineColor = (key: ChartColorTargetKey, value: string) => {
    if (!workspaceMode || !isHexColor(value)) return;
    setLineColors((prev) => ({ ...prev, [key]: value.toLowerCase() }));
  };

  const zoomStep = Math.max(6, Math.round(maxVisible / 8));
  const zoomChart = (direction: "in" | "out") => {
    const nextCount = direction === "in" ? visibleCount - zoomStep : visibleCount + zoomStep;
    setVisibleCount(clamp(nextCount, minVisible, maxVisible));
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


  return (
    <section className={`chart-shell${workspaceMode ? " stock-price-chart-workspace" : ""}${mobileMode ? " is-mobile-chart" : ""}`}>
      <div className="chart-toolbar">
        {!workspaceMode || !plotLegend ? <div className="chart-summary stock-price-chart-summary">
          <strong>{chart?.name || chart?.code || "가격 흐름"}</strong>
          {chart?.code || stockCode ? <span className="chart-summary-code" aria-label="종목 코드">{chart?.code || stockCode}</span> : null}
          {latestClose !== null || latestMovePct !== null ? (
            <span className="chart-summary-quote" aria-label="표시 구간 마지막 봉 가격과 시가 대비 등락률">
              {latestClose !== null ? <strong>{`${formatNumber(latestClose, 0)}원`}</strong> : null}
              {latestMovePct !== null ? (
                <span className={latestMovePct >= 0 ? "is-positive" : "is-negative"}>
                  {latestMovePct > 0 ? "+" : ""}{formatNumber(latestMovePct, 2)}%
                </span>
              ) : null}
            </span>
          ) : null}
          {latestCandle ? <span className="chart-summary-date" title="표시 구간 마지막 봉의 수록 자료 기준">
            {dateLabel(latestCandle.date)} {latestCandle.complete === false ? "마감 전" : "종가"} · 수록 자료 기준
          </span> : null}
        </div> : null}
        <div className="chart-controls" ref={chartControlsRef}>
          {toolbarStart}
          {mobileMode && toolbarActions ? <div className="chart-workspace-actions">{toolbarActions}</div> : null}
          <div className="chart-main-tools">
          {workspaceMode && annotationsEnabled ? <button type="button" className="chart-select-tool" aria-label="차트 선택·이동" aria-pressed={annotationTool === "navigate"} onClick={() => { setAnnotationTool("navigate"); setDraftLine(null); }}>선택</button> : null}
          <details ref={chartTypeMenuRef} className="chart-tools-menu chart-type-menu" onKeyDown={(event) => {
            if (event.key === "Escape") { event.currentTarget.open = false; event.currentTarget.querySelector("summary")?.focus(); }
          }}>
            <summary aria-label={`차트 유형: ${chartTypeLabel}`}><ChartTypeIcon type={chartType} /><span>{chartTypeLabel}</span></summary>
            <div className="chart-tools-menu-body chart-type-menu-body">
              <div role="group" aria-label="차트 유형">
                {CHART_TYPES.map((item, index) => <button key={item.id} type="button" aria-pressed={chartType === item.id}
                  className={`chart-type-option${chartType === item.id ? " is-active" : ""}${index && CHART_TYPES[index - 1].group !== item.group ? " starts-group" : ""}`}
                  onClick={() => {
                    setChartType(item.id);
                    if (chartTypeMenuRef.current) { chartTypeMenuRef.current.open = false; chartTypeMenuRef.current.querySelector("summary")?.focus(); }
                  }}><ChartTypeIcon type={item.id} /><span>{item.label}</span>{chartType === item.id ? <span className="chart-type-check" aria-hidden="true">✓</span> : null}</button>)}
              </div>
              {chartType === "baseline" ? <label className="chart-type-setting">기준선 높이 <output>{baselinePercent}%</output><input type="range" min="0" max="100" value={baselinePercent} aria-label="베이스라인 기준선 높이" onChange={(event) => setBaselinePercent(Number(event.currentTarget.value))} /></label> : null}
              {chartType === "highLow" ? <label className="chart-type-setting"><input type="checkbox" checked={showRangeLabels} onChange={(event) => setShowRangeLabels(event.currentTarget.checked)} />고가·저가 표시</label> : null}
            </div>
          </details>
          </div>
          {!workspaceMode ? <div className="chart-range-controls">
          <div className="segmented-control" role="tablist" aria-label="차트 구간">
            {supportedWindows.map((period) => (
              <button
                key={period}
                type="button"
                role={workspaceMode ? undefined : "tab"}
                aria-selected={workspaceMode ? undefined : period === activePeriod}
                aria-pressed={workspaceMode ? period === activePeriod : undefined}
                className={period === activePeriod ? "is-active" : ""}
                onClick={() => onPeriodChange(period)}
              >
                {period === 1827 ? "5년" : `${period}${workspaceMode ? "봉" : "일"}`}
              </button>
            ))}
          </div>
          </div> : null}
          <div className="chart-secondary-tools">
          <details className="chart-tools-menu chart-indicators-menu" onKeyDown={(event) => { if (event.key === "Escape") { event.currentTarget.open = false; event.currentTarget.querySelector("summary")?.focus(); } }}>
            <summary>지표</summary>
            <div className="chart-tools-menu-body">
          {chartDataReady ? <ChartIndicatorControls candleLabel={candleLabel} settings={catalogSettings} onChange={changeCatalogSettings}
            legacyItems={availableLegendItems.map((item) => ({ ...item, active: selectedIndicators[item.key],
              color: workspaceMode ? lineColors[item.key] : undefined,
              onToggle: () => selectLegacyIndicator(item.key, !selectedIndicators[item.key]),
              onColorChange: workspaceMode ? (value: string) => updateLineColor(item.key, value) : undefined,
            }))} /> : null}
            </div>
          </details>
          {annotationsEnabled ? (
            <details className="chart-tools-menu chart-drawing-menu" onKeyDown={(event) => { if (event.key === "Escape") { event.currentTarget.open = false; event.currentTarget.querySelector("summary")?.focus(); } }}>
              <summary>{annotationTool === "measure" ? "측정 중" : annotationTool === "line" ? "직선 그리는 중" : annotationTool === "point" ? "점 찍는 중" : "그리기"}</summary>
              <div className="chart-tools-menu-body">
            <div
              className="chart-annotation-toolbar"
              role="toolbar"
              aria-label="차트 그리기 도구"
              onClick={(event) => {
                const target = event.target as Element;
                if (target.closest("button") && !target.closest("[data-public-info-trigger='true']")) event.currentTarget.closest("details")!.open = false;
              }}
              onPointerDown={(event) => event.stopPropagation()}
              onPointerMove={(event) => event.stopPropagation()}
              onPointerUp={(event) => event.stopPropagation()}
            >
              <button type="button" aria-label="차트 이동" aria-pressed={annotationTool === "navigate"} title="이동" onClick={() => { setAnnotationTool("navigate"); setDraftLine(null); }}><span aria-hidden="true">↔</span> 이동</button>
              <button type="button" className={annotationTool === "line" ? "is-active" : ""} aria-label="직선 그리기" aria-pressed={annotationTool === "line"} title="직선 그리기" onClick={() => toggleAnnotationTool("line")}>
                <svg className="chart-annotation-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 18 19 6" /><path d="M14 6h5v5" /></svg><span>직선</span>
              </button>
              {workspaceMode && <span className="chart-measure-tool" role="group" aria-label="구간 측정">
                <button type="button" aria-label="차트 구간 측정" aria-pressed={annotationTool === "measure"} onClick={() => { toggleAnnotationTool("measure"); setSelectedCandleDate(null); }}>
                  <svg className="chart-annotation-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 17 17 4l4 4L8 21ZM8 13l3 3M11 10l2 2M14 7l3 3" /></svg><span>구간 측정</span>
                </button>
                <PublicInfoHint focusable={false} label="구간 측정" detail={<><p>두 지점을 누르거나 드래그하세요. 선택한 높이의 가격으로 계산하며 종가에 자동으로 맞추지 않습니다. 키보드에서는 봉에 초점을 두고 Enter를 두 번 눌러 종가 사이를 측정합니다.</p><p>등락률은 첫 가격 대비 두 번째 가격의 변화입니다. 봉 간격은 두 봉 사이의 칸 수(같은 봉은 0), 기간은 표시 날짜 사이의 주말·휴일 포함 일수입니다. 주·월봉 날짜는 각 봉에 수록된 마지막 거래일입니다.</p><p>진행 중인 봉은 갱신될 수 있습니다. 배당·수수료를 반영한 투자 수익률이 아니며, 측정은 새로고침하거나 종목·봉 간격을 바꾸면 사라집니다. Esc는 측정을 취소하고 ×는 결과를 지웁니다.</p></>}>
                  <button type="button" className="chart-measure-help-button" data-public-info-trigger="true" aria-label="구간 측정 도움말"><span aria-hidden="true">ⓘ</span></button>
                </PublicInfoHint>
              </span>}
              <button type="button" className={annotationTool === "point" ? "is-active" : ""} aria-label="점 찍기" aria-pressed={annotationTool === "point"} title="점 찍기" onClick={() => toggleAnnotationTool("point")}>
                <svg className="chart-annotation-icon" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="5" /></svg><span>점</span>
              </button>
              <button type="button" aria-label="그리기 되돌리기" title="되돌리기" onClick={undoAnnotation} disabled={!annotations.length}>
                <svg className="chart-annotation-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 7 5 11l4 4" /><path d="M6 11h7a5 5 0 0 1 5 5" /></svg><span>되돌리기</span>
              </button>
              <button type="button" aria-label="그리기 전체 지우기" title="전체 지우기" onClick={clearAnnotations} disabled={!annotations.length}>
                <svg className="chart-annotation-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 8h10l-1 11H8L7 8Z" /><path d="M9 8V5h6v3M5 8h14" /></svg><span>전체 지우기</span>
              </button>
            </div>
                {workspaceMode ? <label className="chart-drawing-color">그리기 색상<input type="color" className="chart-inline-color" value={lineColors.drawing} aria-label="그리기 색상 선택" onInput={(event) => updateLineColor("drawing", event.currentTarget.value)} /></label> : null}
              </div>
            </details>
          ) : null}
          </div>
          {!mobileMode && toolbarActions ? <div className="chart-workspace-actions">{toolbarActions}</div> : null}
        </div>
      </div>

      {searchOverlays.some((overlay) => overlay.readouts?.length) ? <div className="chart-evidence-readings" aria-label="검색 조건 수치 근거">
        {searchOverlays.flatMap((overlay) => (overlay.readouts || []).map((reading, index) => <div key={`${overlay.id}-${index}`} className="chart-evidence-reading" data-condition-readout={overlay.id}>
          <div><strong>{reading.label} <b>{reading.value}</b></strong>{!reading.bars && reading.context ? <small>{reading.context}</small> : null}</div>
          {reading.bars ? <div className="chart-volume-comparison" aria-label={reading.context}>
            {reading.bars.map((bar, barIndex) => <div key={bar.label}><span>{bar.label}</span><span className="volume-comparison-track"><i style={{ width: `${bar.value / Math.max(...reading.bars!.map((item) => item.value), 1) * 100}%`, background: barIndex ? "#64748b" : "#2563eb" }} /></span><span>{formatNumber(bar.value, 0)}{reading.barUnit || "주"}</span></div>)}
          </div> : null}
        </div>))}
      </div> : null}

      <div
        ref={chartContainerRef}
        tabIndex={workspaceMode ? 0 : undefined}
        className={`chart-stage rich-chart${annotationsEnabled ? " has-chart-annotations" : ""}${annotationTool !== "navigate" ? " is-drawing" : ""}`}
        onPointerDownCapture={() => {
          pointerCandleDateRef.current = null;
          dragMovedRef.current = false;
        }}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerLeave={() => { setHoverDate(null); setHoverY(null); }}
        onPointerUp={stopDrag}
        onPointerCancel={cancelDrag}
        onKeyDown={(event) => {
          if (workspaceMode && (event.key === "+" || event.key === "=" || event.key === "-")) {
            event.preventDefault(); zoomChart(event.key === "-" ? "out" : "in");
          }
          if (event.key === "Escape" && annotationsEnabled) {
            event.preventDefault();
            measurementPointerRef.current = null;
            setAnnotationTool("navigate");
            setDraftLine(null);
          }
        }}
        aria-label={chartInteractionLabel}
      >
        <div className="chart-price-surface">
        {plotLegend ? <div className="chart-stock-legend">{plotLegend}</div> : null}
        {workspaceMode ? <div className="chart-active-legend chart-indicator-active-legend" aria-label="선택한 지표 표시" onPointerDown={event => event.stopPropagation()} onPointerMove={event => event.stopPropagation()} onPointerUp={event => event.stopPropagation()}>
          {availableLegendItems.filter((item) => selectedIndicators[item.key]).map((item) => <button key={item.key} type="button" aria-label={`${item.label} 차트 표시`} aria-pressed={item.active} title={item.active ? "차트에서 숨기기" : "차트에 표시하기"} onClick={() => toggleIndicator(item.key)}>
            <i style={{ background: lineColors[item.key] }} />{item.label}
          </button>)}
          {INDICATOR_KINDS.filter(kind => manualTechnicalSettings.current[kind].added).map(kind => <button key={kind} type="button" aria-label={`${INDICATOR_NAMES[kind]} 차트 표시`} aria-pressed={technicalSettings[kind].visible} title={technicalSettings[kind].visible ? "차트에서 숨기기" : "차트에 표시하기"}
            onClick={() => changeTechnicalSettings({ ...technicalSettings, [kind]: { ...technicalSettings[kind], visible: !technicalSettings[kind].visible } })}>
            <i style={{ background: kind === "volume" ? "#64748b" : technicalSettings[kind].color }} />{INDICATOR_NAMES[kind]}
          </button>)}
          {overlayLegendItems.filter(overlay => overlay.legendLabel).map(overlay => <button key={overlay.id} type="button" aria-label={`${overlay.label} 차트 표시`} title={overlay.visible ? "차트에서 숨기기" : "차트에 표시하기"} aria-pressed={overlay.visible}
            onPointerDown={event => event.stopPropagation()} onClick={() => onToggleOverlay?.(overlay.id)}>
            <i style={{ background: overlay.colorLineKey ? lineColors[overlay.colorLineKey] : overlay.color }} />{overlay.legendLabel}
          </button>)}
          {historyStatus === "loading" || historyStatus === "failed" ? <span className="chart-history-status" role="status">
            {historyStatus === "loading" ? "과거 자료 불러오는 중" : <>과거 자료를 불러오지 못했습니다. <button type="button" onPointerDown={(event) => event.stopPropagation()} onClick={onHistoryRetry}>재시도</button></>}
          </span> : null}
        </div> : null}
        {showBands ? <div className="chart-band-reading" aria-live="off" style={{ color: technicalSettings.bb.color }}>
          <strong>BB {technicalSettings.bb.period}, {technicalSettings.bb.deviation}</strong>
          <span>{indicatorFocus?.date} · {indicatorFocus?.values?.upper == null ? "계산할 과거 봉이 부족합니다" : `상 ${formatNumber(indicatorFocus.values.upper, 0)} / 중 ${formatNumber(indicatorFocus.values.middle, 0)} / 하 ${formatNumber(indicatorFocus.values.lower, 0)}`}</span>
        </div> : null}
        {selectedCandle ? (
          <section
            className={`chart-selected-candle ${selectedCandle.x >= width / 2 ? "is-left" : "is-right"}`}
            aria-live="polite"
            aria-label="선택한 캔들 상세정보"
          >
            <div className="chart-selected-candle-heading">
              <strong>{candleLabel} · {dateLabel(selectedCandle.date)}</strong>
              <button
                type="button"
                className="chart-selected-candle-close"
                aria-label={`${candleLabel} 정보 닫기`}
                title="닫기"
                onPointerDown={(event) => event.stopPropagation()}
                onClick={() => setSelectedCandleDate(null)}
              >
                ×
              </button>
            </div>
            {candleLabel !== "일봉" ? <p>{dateLabel((selectedCandle as PeriodCandle).periodStart)}~{dateLabel((selectedCandle as PeriodCandle).periodEnd)} · {(selectedCandle as PeriodCandle).complete ? "마감" : "마감 전"}</p> : null}
            <div className="chart-selected-candle-grid">
              <div><span>시가</span><strong>{displayPrice(selectedCandle.open)}</strong></div>
              <div><span>종가</span><strong>{displayPrice(selectedCandle.close)}</strong></div>
              <div><span>고가</span><strong>{displayPrice(selectedCandle.high)}</strong></div>
              <div><span>저가</span><strong>{displayPrice(selectedCandle.low)}</strong></div>
              <div><span>{candleLabel === "일봉" ? "전일 종가" : "이전 봉 종가"}</span><strong>{displayPrice(selectedCandle.previousClose)}</strong></div>
              <div><span>{candleLabel === "일봉" ? "전일 대비" : "이전 봉 대비"}</span><strong className={selectedPreviousCloseMovePct === null ? "" : selectedPreviousCloseMovePct >= 0 ? "is-positive" : "is-negative"}>{signedPct(selectedPreviousCloseMovePct)}</strong></div>
              <div><span>시가 대비</span><strong className={selectedMovePct === null ? "" : selectedMovePct >= 0 ? "is-positive" : "is-negative"}>{signedPct(selectedMovePct)}</strong></div>
              {numberOrNull(selectedCandle.volume) !== null ? <div><span>거래량</span><strong>{displayPrice(selectedCandle.volume)}</strong></div> : null}
            </div>
            {selectedIndicatorRows.length ? <div className="chart-selected-candle-grid chart-selected-candle-indicators" role="group" aria-label="선택한 봉의 지표 값">
              {selectedIndicatorRows.map(row => <div key={row.label}><span>{row.label}</span><strong>{row.value}</strong></div>)}
            </div> : null}
            {onViewUntil?.allowed(selectedCandle.date) ? <button type="button" className="chart-view-until" onPointerDown={(event) => event.stopPropagation()} onPointerUp={(event) => event.stopPropagation()}
              onClick={() => { onViewUntil.open(selectedCandle.date); setSelectedCandleDate(null); }}>▶ 여기서 재생</button> : null}
          </section>
        ) : null}

        {!chartView && historyStatus !== "loading" ? <p role="status">{candleLabel} 가격을 표시할 자료가 부족합니다.</p> : null}
        {chartView ? (
          <svg className="chart-svg" role={visibleDisclosureMarkers.length || searchOverlays.some((overlay) => overlay.slope) ? "group" : "img"}
            ref={chartSvgRef}
            viewBox={`0 0 ${width} ${height}`}
            preserveAspectRatio={workspaceMode ? "none" : undefined}
            aria-label={`${chart?.code || "종목"} ${chartTypeLabel} 차트${patternOverlay ? ` · ${patternOverlay.label}` : ""}`}
          >
            {bandPaths ? <g className="chart-bollinger" pointerEvents="none" stroke={technicalSettings.bb.color}>
              <path d={bandPaths.area} fill={technicalSettings.bb.color} fillOpacity="0.08" stroke="none" />
              <path d={bandPaths.upper} className="chart-indicator-line" />
              <path d={bandPaths.middle} className="chart-indicator-line is-signal" />
              <path d={bandPaths.lower} className="chart-indicator-line" />
            </g> : null}
            {showVolume ? <rect className="chart-volume-surface" x={padding.left} y={chartView.volumeTop - 20} width={width - padding.left - padding.right} height={chartView.volumeBottom - chartView.volumeTop + 20} aria-hidden="true" /> : null}
            <g className="chart-grid" aria-hidden="true">
              {chartView.priceTicks.map((tick) => <line key={tick.value} x1={padding.left} x2={width - padding.right} y1={tick.y} y2={tick.y} />)}
              {chartView.dateTicks.map((tick) => <line key={tick.date} x1={tick.x} x2={tick.x} y1={padding.top} y2={chartView.volumeBottom} />)}
            </g>
            {showVolume ? <>
              <line className="chart-volume-baseline" x1={padding.left} y1={chartView.volumeBottom} x2={width - padding.right} y2={chartView.volumeBottom} aria-hidden="true" />
              <text className="chart-volume-label" x={padding.left} y={chartView.volumeTop - 6} aria-hidden="true">거래량</text>
            </> : null}
            {indicatorToggles.boxUpper && chartView.boxUpperY != null ? <line className="chart-box-upper" style={workspaceMode ? { stroke: lineColors.boxUpper } : undefined} x1={padding.left} y1={chartView.boxUpperY} x2={width - padding.right} y2={chartView.boxUpperY} /> : null}
            {indicatorToggles.boxLower && chartView.boxLowerY != null ? <line className="chart-box-lower" style={workspaceMode ? { stroke: lineColors.boxLower } : undefined} x1={padding.left} y1={chartView.boxLowerY} x2={width - padding.right} y2={chartView.boxLowerY} /> : null}
            {showForeignAvgLine && chartForeignAvgY != null ? <line className="chart-foreign-avg" style={workspaceMode ? { stroke: lineColors.foreignAvg } : undefined} x1={padding.left} y1={chartForeignAvgY} x2={width - padding.right} y2={chartForeignAvgY} /> : null}
            <StockChartSeries bars={chartView.plotted} type={chartType} bodyWidth={chartView.candleBodyWidth}
              top={padding.top} bottom={chartView.priceBottom} left={padding.left} right={width - padding.right}
              id={`${overlayClipId}-series`} baselinePercent={baselinePercent} showRangeLabels={showRangeLabels} />
            {chartView.plotted.map((candle) => {
              const open = numberOrNull(candle.open) ?? numberOrNull(candle.close) ?? 0;
              const close = numberOrNull(candle.close) ?? open;
              const rising = close >= open;
              return (
                <g
                  key={candle.date}
                  className={`candle-selectable${candle.date === selectedCandle?.date ? " is-selected" : ""}`}
                  role="button"
                  tabIndex={0}
                  aria-label={`${dateLabel(candle.date)} 가격 선택`}
                  onPointerDown={() => {
                    if (annotationTool === "navigate") pointerCandleDateRef.current = candle.date;
                  }}
                  onKeyDown={(event) => handleCandleKeyDown(event, candle)}
                >
                  <rect className="candle-hit-area" x={candle.x - chartView.candleHitWidth / 2} y={padding.top} width={chartView.candleHitWidth} height={chartView.volumeBottom - padding.top} />
                  {showVolume ? <rect className={`volume-bar ${rising ? "candle-up" : "candle-down"}`} x={candle.x - chartView.candleBodyWidth / 2} y={candle.volumeY} width={chartView.candleBodyWidth} height={chartView.volumeBottom - candle.volumeY} /> : null}
                </g>
              );
            })}
            {indicatorToggles.ma5 && maPaths.ma5 ? <path className="ma-line ma5" style={workspaceMode ? { stroke: lineColors.ma5 } : undefined} d={maPaths.ma5} /> : null}
            {indicatorToggles.ma20 && maPaths.ma20 ? <path className="ma-line ma20" style={workspaceMode ? { stroke: lineColors.ma20 } : undefined} d={maPaths.ma20} /> : null}
            {indicatorToggles.ma60 && maPaths.ma60 ? <path className="ma-line ma60" style={workspaceMode ? { stroke: lineColors.ma60 } : undefined} d={maPaths.ma60} /> : null}
            {indicatorToggles.ma120 && maPaths.ma120 ? <path className="ma-line ma120" style={workspaceMode ? { stroke: lineColors.ma120 } : undefined} d={maPaths.ma120} /> : null}
            <defs><clipPath id={overlayClipId}><rect x={padding.left} y={padding.top} width={width - padding.left - padding.right} height={chartView.priceBottom - padding.top} /></clipPath></defs>
            {observedOverlays.map((observedOverlay) => (
              <g key={observedOverlay.id} className="chart-pattern-overlay" data-pattern-id={observedOverlay.id} data-search-condition={observedOverlay.search ? observedOverlay.id : undefined} opacity={focusedOverlayId && focusedOverlayId !== observedOverlay.id ? .22 : 1} pointerEvents="none" clipPath={`url(#${overlayClipId})`}>
                <title>{observedOverlay.label}{observedOverlay.paths.length || observedOverlay.measurements.length ? " · 선택 봉의 날짜와 가격에 맞춘 보조선" : ""}</title>
                {observedOverlay.bands.map((band, index) => <path key={`band-${index}`} className="chart-search-range-band" d={band.d} fill={band.color} fillOpacity={0.09} stroke="none"><title>{band.label}</title></path>)}
                {observedOverlay.paths.map((path, index) => <path key={index} style={{ stroke: path.color || observedOverlay.color, strokeDasharray: path.extension ? "5 4" : undefined, strokeWidth: focusedOverlayId === observedOverlay.id ? 2.5 : 1.5 }} className={path.boundary ? "pattern-observed-boundary" : "pattern-observed-path"} d={path.d}><title>{path.label || observedOverlay.label}</title></path>)}
                {observedOverlay.measurements.map((measurement, index) => <g key={index} className="chart-price-measurement" style={{ color: measurement.color }}>
                  <title>{measurement.label} · {formatNumber(measurement.from.price, 0)} → {formatNumber(measurement.to.price, 0)}</title>
                  <path className="measurement-guide" d={`M${measurement.from.x},${measurement.from.y} H${measurement.x} M${measurement.to.x},${measurement.to.y} H${measurement.x}`} />
                  <path className="measurement-bracket" d={(() => {
                    const top = Math.min(measurement.from.y, measurement.to.y), bottom = Math.max(measurement.from.y, measurement.to.y);
                    if (measurement.caption) return `M${measurement.x},${top} V${bottom} M${measurement.x - 4},${top} h8 M${measurement.x - 4},${bottom} h8`;
                    const head = Math.min(6, (bottom - top) / 3);
                    return `M${measurement.x},${top} V${bottom} M${measurement.x - head / 1.5},${top + head} L${measurement.x},${top} L${measurement.x + head / 1.5},${top + head} M${measurement.x - head / 1.5},${bottom - head} L${measurement.x},${bottom} L${measurement.x + head / 1.5},${bottom - head}`;
                  })()} />
                </g>)}
                {observedOverlay.slopeTriangle && observedOverlay.slope ? <g className="chart-slope-triangle" style={{ color: observedOverlay.slope.color }}>
                  <path d={`M${observedOverlay.slopeTriangle.from.x},${observedOverlay.slopeTriangle.from.y} H${observedOverlay.slopeTriangle.to.x} V${observedOverlay.slopeTriangle.to.y} Z`} />
                  {Math.abs(observedOverlay.slopeTriangle.to.y - observedOverlay.slopeTriangle.from.y) >= 8 ? <path className="slope-right-angle" d={`M${observedOverlay.slopeTriangle.to.x - 6},${observedOverlay.slopeTriangle.from.y} v${observedOverlay.slopeTriangle.to.y < observedOverlay.slopeTriangle.from.y ? -6 : 6} h6`} /> : null}
                </g> : null}
                {observedOverlay.labels.map((mark, index) => <g key={`${mark.date}-${index}`} data-date={mark.date} data-price={mark.price}>
                  {mark.circle ? <circle style={{ fill: mark.kind === "crossing" ? "white" : mark.color, stroke: mark.detailLabel ? "transparent" : mark.color, strokeWidth: mark.detailLabel ? 14 : mark.kind === "crossing" ? 2.5 : undefined }} cx={mark.point.x} cy={mark.point.y} r={mark.kind === "crossing" ? 6 : 3}
                    pointerEvents={workspaceMode ? "all" : undefined} tabIndex={workspaceMode ? 0 : undefined}
                    aria-label={workspaceMode ? mark.detailLabel || `${mark.label} · ${dateLabel(mark.date)} · ${formatNumber(mark.price, 0)}원` : undefined}
                    onPointerDown={mark.detailLabel ? (event) => { if (event.pointerType !== "touch") event.stopPropagation(); event.currentTarget.focus(); } : undefined}
                    onPointerEnter={() => setHoveredMark(mark.markKey)} onPointerLeave={(event) => { if (!mark.detailLabel || event.currentTarget !== document.activeElement) setHoveredMark(null); }}
                    onFocus={() => setHoveredMark(mark.markKey)} onBlur={() => setHoveredMark(null)}><title>{mark.detailLabel || (mark.kind === "crossing" ? `${mark.label} · 봉 사이 선 교차 위치` : `${mark.label} · ${dateLabel(mark.date)} · ${formatNumber(mark.price, 0)}원`)}</title></circle> : null}
                  {mark.showLabel ? <>
                  {!mark.circle && !mark.slopeButton ? <circle cx={mark.point.x} cy={mark.point.y} r="2.5" style={{ fill: mark.color, stroke: mark.color, strokeWidth: 1 }} pointerEvents="none" /> : null}
                  <path className="measurement-leader" style={{ stroke: mark.color }} d={`M${mark.point.x},${mark.point.y} L${Math.max(mark.labelX, Math.min(mark.labelX + mark.labelWidth, mark.point.x))},${Math.max(mark.labelY, Math.min(mark.labelY + mark.labelHeight, mark.point.y))}`} />
                  <g className={`chart-evidence-label${mark.slopeButton ? " is-action" : ""}`} role={mark.slopeButton ? "button" : undefined} tabIndex={mark.slopeButton ? 0 : undefined}
                    aria-label={mark.slopeButton ? `${observedOverlay.slope?.period}일 회귀선 기울기 확대 설명` : undefined}
                    pointerEvents={mark.slopeButton ? "all" : "none"}
                    onPointerDown={mark.slopeButton ? (event) => { if (event.pointerType !== "touch") event.stopPropagation(); } : undefined}
                    onClick={mark.slopeButton ? (event) => { event.stopPropagation(); if (observedOverlay.slope && observedOverlay.slopeTriangle) setSlopeDetail({ id: observedOverlay.id, slope: observedOverlay.slope, steps: observedOverlay.slopeTriangle.steps }); } : undefined}
                    onKeyDown={mark.slopeButton ? (event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); event.stopPropagation(); if (observedOverlay.slope && observedOverlay.slopeTriangle) setSlopeDetail({ id: observedOverlay.id, slope: observedOverlay.slope, steps: observedOverlay.slopeTriangle.steps }); } } : undefined}>
                    <rect x={mark.labelX} y={mark.labelY} width={mark.labelWidth} height={mark.labelHeight} />
                    <line x1={mark.labelX} x2={mark.labelX} y1={mark.labelY + 2} y2={mark.labelY + mark.labelHeight - 2} style={{ stroke: mark.color, strokeWidth: 2 }} />
                    <text style={{ fill: mark.color }} x={mark.labelX + 4} y={mark.labelY + 12} textAnchor="start">{mark.lines.map((line, i) => <tspan key={i} x={mark.labelX + 4} dy={i ? 15 : 0}>{line}</tspan>)}</text>
                  </g>
                  </> : null}
                </g>)}
              </g>
            ))}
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
            {draftLine?.type === "line" ? (() => {
              const start = annotationPoint(draftLine.start);
              const end = annotationPoint(draftLine.end);
              return start && end ? <line className="chart-annotation-line is-draft" style={draftLine.color ? { stroke: draftLine.color } : undefined} x1={start.x} y1={start.y} x2={end.x} y2={end.y} /> : null;
            })() : null}
            {(() => {
              const current = draftLine?.type === "measure" ? draftLine : measurement;
              if (!current) return null;
              const start = annotationPoint(current.start), end = annotationPoint(current.end);
              const values = measureChartRange(current.start, current.end, completeCandles(candles));
              if (!start || !end || !values) return null;
              const boxWidth = Math.min(228, width - padding.left - padding.right);
              const boxHeight = values.includesIncomplete ? 82 : 67;
              const boxX = clamp((start.x + end.x) / 2 - boxWidth / 2, padding.left, width - padding.right - boxWidth);
              const above = Math.min(start.y, end.y) - boxHeight - 8;
              const boxY = above >= padding.top ? above : clamp(Math.max(start.y, end.y) + 8, padding.top, chartView.priceBottom - boxHeight);
              const signed = (value: number, digits: number) => `${value > 0 ? "+" : ""}${formatNumber(value, digits)}`;
              const priceText = `${signed(values.priceChange, 0)}원 (${signed(values.percentChange, 2)}%)`;
              const durationText = `${candleLabel} ${values.barIntervals}봉 간격 · ${values.calendarDays}일`;
              const dates = `${dateLabel(current.start.date)} → ${dateLabel(current.end.date)}`;
              return <g className={`chart-range-measure ${values.priceChange < 0 ? "is-down" : "is-up"}`} role="group" aria-label={`구간 측정 ${priceText}, ${durationText}, ${dates}`}>
                <rect className="chart-measure-area" x={Math.min(start.x, end.x)} y={Math.min(start.y, end.y)} width={Math.max(1, Math.abs(end.x - start.x))} height={Math.max(1, Math.abs(end.y - start.y))} />
                <path className="chart-measure-diagonal" d={`M${start.x} ${start.y}L${end.x} ${end.y}`} />
                <circle cx={start.x} cy={start.y} r="3" /><circle cx={end.x} cy={end.y} r="3" />
                <g className="chart-measure-label" transform={`translate(${boxX} ${boxY})`}>
                  <rect width={boxWidth} height={boxHeight} rx="3" />
                  <text x="8" y="18" className="chart-measure-value">{priceText}</text>
                  <text x="8" y="36">{durationText}</text>
                  <text x="8" y="54" className="chart-measure-dates">{dates}</text>
                  {values.includesIncomplete && <text x="8" y="72">진행 중인 봉 포함</text>}
                  {!draftLine && <g role="button" tabIndex={0} aria-label="측정 지우기" className="chart-measure-close"
                    onPointerDown={event => event.stopPropagation()} onPointerUp={event => event.stopPropagation()}
                    onClick={event => { event.stopPropagation(); setMeasurement(null); }}
                    onKeyDown={event => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); event.stopPropagation(); setMeasurement(null); } }}>
                    <rect x={boxWidth - 30} y="0" width="30" height="30" fill="transparent" /><text x={boxWidth - 15} y="19" textAnchor="middle">×</text>
                  </g>}
                </g>
              </g>;
            })()}
            <g className="chart-axis" aria-hidden="true">
              {chartView.priceTicks.map((tick) => <text key={tick.value} className="chart-axis-label" x={width - padding.right + (mobileMode ? 5 : 10)} y={tick.y + 4}>{formatNumber(tick.value, 0)}</text>)}
              {chartView.dateTicks.map((tick) => <text key={tick.date} className="chart-axis-label" textAnchor="middle" x={Math.max(32, tick.x)} y={height - 10}>{disclosureDateKey(chartView.firstDate).slice(0, 4) !== disclosureDateKey(chartView.lastDate).slice(0, 4) ? `${disclosureDateKey(tick.date).slice(0, 4)}.${disclosureDateKey(tick.date).slice(4, 6)}` : `${disclosureDateKey(tick.date).slice(4, 6)}.${disclosureDateKey(tick.date).slice(6, 8)}`}</text>)}
            </g>
            {latestCandle && latestCandle.date === lastDataCandle?.date ? <g className={`chart-last-price ${(previousCloseMovePct(latestCandle) ?? 0) >= 0 ? "is-up" : "is-down"}`} pointerEvents="none">
              <title>{`최근 종가 · ${dateLabel(latestCandle.date)} · ${displayPrice(latestCandle.close)}원`}</title>
              <line x1={padding.left} x2={width - padding.right} y1={latestCandle.closeY} y2={latestCandle.closeY} />
              <rect visibility={cursorY !== null && Math.abs(cursorY - latestCandle.closeY) < 24 ? "hidden" : undefined} x={width - padding.right + 3} y={latestCandle.closeY - (mobileMode ? 9 : 11)} width={padding.right - 6} height={mobileMode ? 18 : 22} />
              <text visibility={cursorY !== null && Math.abs(cursorY - latestCandle.closeY) < 24 ? "hidden" : undefined} x={width - padding.right / 2} y={latestCandle.closeY + 4} textAnchor="middle">{displayPrice(latestCandle.close)}</text>
            </g> : null}
            {cursorCandle ? <g className="chart-crosshair" pointerEvents="none" aria-label="차트 커서 날짜와 가격">
              <line className="chart-selection-guide" x1={cursorCandle.x} x2={cursorCandle.x} y1={padding.top} y2={chartView.volumeBottom} />
              {cursorY !== null ? <>
                <line className="chart-selection-guide" x1={padding.left} x2={width - padding.right} y1={cursorY} y2={cursorY} />
                <rect x={width - padding.right + 3} y={cursorY - 11} width={padding.right - 6} height="22" />
                <text x={width - padding.right / 2} y={cursorY + 4} textAnchor="middle">{formatNumber(chartView.priceFromY(cursorY), 0)}</text>
              </> : null}
              <rect x={clamp(cursorCandle.x - 48, padding.left, width - padding.right - 96)} y={height - 27} width="96" height="24" />
              <text x={clamp(cursorCandle.x - 48, padding.left, width - padding.right - 96) + 48} y={height - 11} textAnchor="middle">{disclosureDateKey(cursorCandle.date).replace(/^(\d{4})(\d{2})(\d{2})$/, "$1.$2.$3")}</text>
            </g> : null}
            {visibleDisclosureMarkers.map((marker) => {
              const items = marker.dates.flatMap(date => disclosuresByChartDate.get(date) || []);
              const dates = [...new Set(items.map(item => disclosureDateKey(item.received_at)))].sort();
              const markerLabel = `${formatDisclosureDate(dates[0])}${dates.length > 1 ? ` – ${formatDisclosureDate(dates[dates.length - 1])}` : ""} 공시 ${items.length}건 보기`;
              const markerY = padding.top + disclosureHitSize / 2;
              return <g key={`disclosure-${marker.dates.join("-")}`} className="chart-disclosure-marker">
                <line x1={marker.x} y1={markerY + 10} x2={marker.x} y2={chartView.priceY(chartView.minPrice) ?? chartView.volumeTop} aria-hidden="true" />
                <g className="chart-disclosure-button" role="button" tabIndex={0} aria-label={markerLabel} aria-haspopup="dialog"
                  onPointerDown={event => { event.stopPropagation(); event.currentTarget.focus({ preventScroll: true }); }}
                  onPointerMove={event => event.stopPropagation()} onPointerUp={event => event.stopPropagation()}
                  onPointerCancel={event => event.stopPropagation()}
                  onClick={event => { event.stopPropagation(); setSelectedDisclosureDates(marker.dates); }}
                  onKeyDown={event => {
                    event.stopPropagation();
                    if (event.key === "Enter" || event.key === " ") { event.preventDefault(); setSelectedDisclosureDates(marker.dates); }
                  }}>
                  <title>{markerLabel}</title>
                  <rect className="chart-disclosure-hit" x={marker.x - disclosureHitSize / 2} y={padding.top} width={disclosureHitSize} height={disclosureHitSize} rx="4" />
                  <rect className="chart-disclosure-badge" x={marker.x - 9} y={markerY - 9} width="18" height="18" rx="3" aria-hidden="true" />
                  <text x={marker.x} y={markerY + 3.5} aria-hidden="true">D</text>
                </g>
              </g>;
            })}
          </svg>
        ) : null}
        </div>
        {chartView ? (workspaceMode ? oscillatorKinds : shownOscillator ? [shownOscillator] : []).map(kind => <ChartIndicatorPane key={kind} persistPreferences={persistPreferences} kinds={workspaceMode ? [kind] : oscillatorKinds} kind={kind} readoutField={kind === "macd" && requestedIndicator?.focus === "macd_histogram" ? "histogram" : undefined} paneCount={workspaceMode ? oscillatorKinds.length : 1} plotWidth={width} plotLeft={padding.left} plotRight={padding.right} onKindChange={setActiveOscillator} points={indicatorPoints} settings={technicalSettings} cursorDate={cursorDate} onSelect={date => { setHoverDate(null); setHoverY(null); setSelectedCandleDate(date); }} />) : null}
      </div>
      {slopeDetail ? <RegressionSlopeDialog slope={slopeDetail.slope} steps={slopeDetail.steps} onClose={() => setSlopeDetail(null)} /> : null}
      {selectedDisclosures.length ? <ChartDisclosureDialog items={selectedDisclosures} onClose={() => setSelectedDisclosureDates([])} /> : null}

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
