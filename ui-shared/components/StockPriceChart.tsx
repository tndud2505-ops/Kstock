import { useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import type { PublicStockCandle, PublicStockChart } from "../types/publicStocks";
import { formatNumber } from "../utils/formatters";

type MaKey = "ma5" | "ma20" | "ma60" | "ma120";
type IndicatorToggleKey = MaKey | "foreignAvg" | "boxUpper" | "boxLower";
type PlottedCandle = PublicStockCandle & {
  x: number;
  openY: number;
  highY: number;
  lowY: number;
  closeY: number;
  volumeY: number;
  maY: Record<MaKey, number | null>;
};

const WIDTH = 860;
const HEIGHT = 390;
const PADDING = { top: 18, right: 28, bottom: 34, left: 34 };
const VOLUME_HEIGHT = 78;
const MIN_RENDERABLE_CANDLES = 20;
const MIN_VISIBLE = 18;
const DEFAULT_VISIBLE = 54;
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

function numberOrNull(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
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

function buildChartView(candles: PublicStockCandle[], chart: PublicStockChart | null | undefined, visibleCount: number, offsetFromEnd: number) {
  const complete = completeCandles(candles);
  if (complete.length < MIN_RENDERABLE_CANDLES) return null;

  const count = clamp(visibleCount, MIN_VISIBLE, complete.length);
  const maxOffset = Math.max(0, complete.length - count);
  const offset = clamp(offsetFromEnd, 0, maxOffset);
  const end = complete.length - offset;
  const start = Math.max(0, end - count);
  const shownCandles = complete.slice(start, end);
  const priceHeight = HEIGHT - PADDING.top - PADDING.bottom - VOLUME_HEIGHT - 20;
  const volumeTop = PADDING.top + priceHeight + 20;
  const volumeBottom = volumeTop + VOLUME_HEIGHT;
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
    return [high, low, ...maValues].filter((value): value is number => value !== null);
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
    firstDate: shownCandles[0]?.date ?? "",
    lastDate: shownCandles[shownCandles.length - 1]?.date ?? "",
    maxOffset,
    maxPrice,
    minPrice,
    plotted,
    shownCount: shownCandles.length,
    totalCount: complete.length,
    volumeBottom,
    volumeTop,
    priceY,
    boxUpperY: priceY(boxUpper),
    boxLowerY: priceY(boxLower),
    maPath: (key: MaKey) => buildPath(plotted.map((candle) => ({ x: candle.x, y: candle.maY[key] }))),
  };
}

export function StockPriceChart({
  chart,
  activePeriod,
  onPeriodChange,
  availableWindows = DEFAULT_AVAILABLE_WINDOWS,
}: {
  chart: PublicStockChart | null | undefined;
  activePeriod: number;
  onPeriodChange: (period: number) => void;
  availableWindows?: number[];
}) {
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
  const [selectedCandleDate, setSelectedCandleDate] = useState<string | null>(null);
  const chartContainerRef = useRef<HTMLDivElement | null>(null);
  const chartSvgRef = useRef<SVGSVGElement | null>(null);
  const dragStartRef = useRef<{ x: number; y: number; offset: number; moved: boolean } | null>(null);
  const chartView = useMemo(() => buildChartView(candles, chart, visibleCount, offsetFromEnd), [candles, chart, offsetFromEnd, visibleCount]);
  const latestCandle = chartView?.plotted[chartView.plotted.length - 1] ?? null;
  const selectedCandle = chartView?.plotted.find((candle) => candle.date === selectedCandleDate) ?? null;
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
  const allIndicatorsHidden = Object.values(indicatorToggles).every((value) => !value);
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
  }, [activePeriod, totalCandles]);

  useEffect(() => {
    if (!chartDataReady || !chart?.static_fallback || supportedWindows.includes(activePeriod)) return;
    const largestSupportedWindow = supportedWindows[supportedWindows.length - 1];
    if (largestSupportedWindow) onPeriodChange(largestSupportedWindow);
  }, [activePeriod, chart?.static_fallback, chartDataReady, onPeriodChange, supportedWindows]);

  useEffect(() => {
    if (!selectedCandleDate) return;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setSelectedCandleDate(null);
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [selectedCandleDate]);

  useEffect(() => {
    if (selectedCandleDate && chartView && !selectedCandle) setSelectedCandleDate(null);
  }, [chartView, selectedCandle, selectedCandleDate]);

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

  const handlePointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!chartView) return;
    dragStartRef.current = { x: event.clientX, y: event.clientY, offset: offsetFromEnd, moved: false };
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const handlePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const dragStart = dragStartRef.current;
    if (!dragStart || !chartView) return;
    if (Math.hypot(event.clientX - dragStart.x, event.clientY - dragStart.y) > 6) dragStart.moved = true;
    const bars = Math.round((dragStart.x - event.clientX) / Math.max(8, (WIDTH - PADDING.left - PADDING.right) / Math.max(1, chartView.shownCount)));
    setOffsetFromEnd(clamp(dragStart.offset + bars, 0, chartView.maxOffset));
  };

  const handlePointerUp = (event: ReactPointerEvent<HTMLDivElement>) => {
    const dragStart = dragStartRef.current;
    dragStartRef.current = null;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
    if (!dragStart || !chartView) return;

    const dragged = dragStart.moved || Math.hypot(event.clientX - dragStart.x, event.clientY - dragStart.y) > 6;
    if (dragged) return;

    const svg = chartSvgRef.current;
    if (!svg) return;
    const rect = svg.getBoundingClientRect();
    const chartX = ((event.clientX - rect.left) / rect.width) * WIDTH;
    const chartY = ((event.clientY - rect.top) / rect.height) * HEIGHT;
    const insidePlot = chartX >= PADDING.left
      && chartX <= WIDTH - PADDING.right
      && chartY >= PADDING.top
      && chartY <= chartView.volumeBottom;

    if (!insidePlot) {
      setSelectedCandleDate(null);
      return;
    }

    const plotWidth = WIDTH - PADDING.left - PADDING.right;
    const targetIndex = clamp(Math.floor(((chartX - PADDING.left) / plotWidth) * chartView.shownCount), 0, chartView.shownCount - 1);
    const target = chartView.plotted[targetIndex];
    const priceHit = target
      ? chartY >= target.highY - 10 && chartY <= target.lowY + 10
      : false;
    const volumeHit = target
      ? chartY >= target.volumeY - 6 && chartY <= chartView.volumeBottom
      : false;
    if (!target || (!priceHit && !volumeHit)) {
      setSelectedCandleDate(null);
      return;
    }
    setSelectedCandleDate((prev) => prev === target.date ? null : target.date);
  };

  const stopDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    dragStartRef.current = null;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
  };

  const toggleIndicator = (key: IndicatorToggleKey) => {
    setIndicatorToggles((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const zoomStep = Math.max(6, Math.round(maxVisible / 8));
  const zoomChart = (direction: "in" | "out") => {
    const nextCount = direction === "in" ? visibleCount - zoomStep : visibleCount + zoomStep;
    setVisibleCount(clamp(nextCount, MIN_VISIBLE, maxVisible));
  };

  const toggleCandleOnly = () => {
    setIndicatorToggles(
      allIndicatorsHidden
        ? DEFAULT_INDICATOR_TOGGLES
        : {
            ma5: false,
            ma20: false,
            ma60: false,
            ma120: false,
            foreignAvg: false,
            boxUpper: false,
            boxLower: false,
          },
    );
  };

  const legendItems: Array<{
    key: IndicatorToggleKey;
    label: string;
    swatchClassName: string;
    active: boolean;
    available: boolean;
  }> = [
    {
      key: "ma5",
      label: "MA5",
      swatchClassName: "legend-swatch ma5",
      active: indicatorToggles.ma5,
      available: Boolean(maPaths.ma5),
    },
    {
      key: "ma20",
      label: "MA20",
      swatchClassName: "legend-swatch ma20",
      active: indicatorToggles.ma20,
      available: Boolean(maPaths.ma20),
    },
    {
      key: "ma60",
      label: "MA60",
      swatchClassName: "legend-swatch ma60",
      active: indicatorToggles.ma60,
      available: Boolean(maPaths.ma60),
    },
    {
      key: "ma120",
      label: "MA120",
      swatchClassName: "legend-swatch ma120",
      active: indicatorToggles.ma120,
      available: Boolean(maPaths.ma120),
    },
    {
      key: "foreignAvg",
      label: primaryForeignAvg ? foreignAvgLabel(primaryForeignAvg.key) : "외국인 기간 매수평균가",
      swatchClassName: "legend-swatch foreign-avg",
      active: indicatorToggles.foreignAvg,
      available: primaryForeignAvg != null,
    },
    {
      key: "boxUpper",
      label: "박스 상단",
      swatchClassName: "legend-swatch is-box-upper",
      active: indicatorToggles.boxUpper,
      available: chartView?.boxUpperY != null,
    },
    {
      key: "boxLower",
      label: "박스 하단",
      swatchClassName: "legend-swatch is-box-lower",
      active: indicatorToggles.boxLower,
      available: chartView?.boxLowerY != null,
    },
  ];

  return (
    <section className="chart-shell">
      <div className="chart-toolbar">
        <div className="chart-summary">
          <strong>{chart?.name || chart?.code || "가격 흐름"}</strong>
          {chartView ? <span>{`${dateLabel(chartView.firstDate)} - ${dateLabel(chartView.lastDate)}`}</span> : null}
          {latestClose !== null ? <span>{`종가 ${formatNumber(latestClose, 0)}`}</span> : null}
          {latestMovePct !== null ? <span>{`당일 ${formatNumber(latestMovePct, 2)}%`}</span> : null}
          {chartView ? <span>{`${formatNumber(chartView.shownCount, 0)} / ${formatNumber(chartView.totalCount, 0)}봉`}</span> : null}
        </div>
        <div className="chart-controls">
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
            <div className="chart-quick-actions" aria-label="모바일 차트 빠른 조절">
              <button type="button" className="chart-reset-button" onClick={() => zoomChart("in")} disabled={visibleCount <= MIN_VISIBLE}>
                확대
              </button>
              <button type="button" className="chart-reset-button" onClick={() => zoomChart("out")} disabled={visibleCount >= maxVisible}>
                축소
              </button>
              <button type="button" className="chart-reset-button" onClick={toggleCandleOnly}>
                {allIndicatorsHidden ? "기본선" : "봉만"}
              </button>
            </div>
          ) : null}
          {chartView && (visibleCount < maxVisible || offsetFromEnd > 0) ? (
            <button
              type="button"
              className="chart-reset-button"
              onClick={() => {
                setVisibleCount(maxVisible);
                setOffsetFromEnd(0);
              }}
            >
              전체
            </button>
          ) : null}
        </div>
      </div>

      {chartDataReady ? (
        <div className="chart-legend" aria-label="차트 표시값">
          <span>
            <i className="legend-swatch is-candle" /> 캔들
          </span>
          {legendItems
            .filter((item) => item.available)
            .map((item) => (
              <button
                key={item.key}
                type="button"
                className={`chart-legend-button${item.active ? " is-active" : ""}`}
                onClick={() => toggleIndicator(item.key)}
                aria-pressed={item.active}
              >
                <i className={item.swatchClassName} />
                <span>{item.label}</span>
              </button>
            ))}
        </div>
      ) : null}

      <div
        ref={chartContainerRef}
        className="chart-stage rich-chart"
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerCancel={stopDrag}
        aria-label="캔들 차트. 마우스휠로 확대 축소, 드래그로 좌우 이동할 수 있습니다."
      >
        {chartView ? (
          <svg ref={chartSvgRef} viewBox={`0 0 ${WIDTH} ${HEIGHT}`} className="chart-svg" role="img" aria-label={`${chart?.code || "종목"} 캔들 차트`}>
            <line className="volume-separator" x1="0" y1={chartView.volumeTop - 8} x2={WIDTH} y2={chartView.volumeTop - 8} />
            {indicatorToggles.boxUpper && chartView.boxUpperY != null ? <line className="chart-box-upper" x1="0" y1={chartView.boxUpperY} x2={WIDTH} y2={chartView.boxUpperY} /> : null}
            {indicatorToggles.boxLower && chartView.boxLowerY != null ? <line className="chart-box-lower" x1="0" y1={chartView.boxLowerY} x2={WIDTH} y2={chartView.boxLowerY} /> : null}
            {showForeignAvgLine && chartForeignAvgY != null ? <line className="chart-foreign-avg" x1="0" y1={chartForeignAvgY} x2={WIDTH} y2={chartForeignAvgY} /> : null}
            {chartView.plotted.map((candle) => {
              const open = numberOrNull(candle.open) ?? numberOrNull(candle.close) ?? 0;
              const close = numberOrNull(candle.close) ?? open;
              const rising = close >= open;
              const bodyTop = Math.min(candle.openY, candle.closeY);
              const bodyHeight = Math.max(Math.abs(candle.closeY - candle.openY), 1.5);
              return (
                <g key={candle.date} data-candle-date={candle.date}>
                  <line className={`candle-wick ${rising ? "candle-up" : "candle-down"}`} x1={candle.x} y1={candle.highY} x2={candle.x} y2={candle.lowY} />
                  <rect className={`candle-body ${rising ? "candle-up" : "candle-down"}`} x={candle.x - chartView.candleBodyWidth / 2} y={bodyTop} width={chartView.candleBodyWidth} height={bodyHeight} rx="1.4" />
                  <rect className={`volume-bar ${rising ? "candle-up" : "candle-down"}`} x={candle.x - chartView.candleBodyWidth / 2} y={candle.volumeY} width={chartView.candleBodyWidth} height={chartView.volumeBottom - candle.volumeY} rx="1.2" />
                </g>
              );
            })}
            {indicatorToggles.ma5 && maPaths.ma5 ? <path className="ma-line ma5" d={maPaths.ma5} /> : null}
            {indicatorToggles.ma20 && maPaths.ma20 ? <path className="ma-line ma20" d={maPaths.ma20} /> : null}
            {indicatorToggles.ma60 && maPaths.ma60 ? <path className="ma-line ma60" d={maPaths.ma60} /> : null}
            {indicatorToggles.ma120 && maPaths.ma120 ? <path className="ma-line ma120" d={maPaths.ma120} /> : null}
            {selectedCandle ? <line className="selected-candle-guide" x1={selectedCandle.x} y1={PADDING.top} x2={selectedCandle.x} y2={chartView.volumeBottom} /> : null}
            <text className="chart-axis-label" x="8" y="18">
              {formatNumber(chartView.maxPrice, 0)}
            </text>
            <text className="chart-axis-label" x="8" y={chartView.volumeTop - 14}>
              {formatNumber(chartView.minPrice, 0)}
            </text>
            <text className="chart-axis-label" x={WIDTH - 88} y={HEIGHT - 10}>
              {dateLabel(chartView.lastDate)}
            </text>
          </svg>
        ) : null}
        {selectedCandle ? (
          <div
            className={`candle-detail-popover ${selectedCandle.x > WIDTH / 2 ? "is-left" : "is-right"}`}
            role="dialog"
            aria-label={`${dateLabel(selectedCandle.date)} 일봉 정보`}
            onPointerDown={(event) => event.stopPropagation()}
            onPointerUp={(event) => event.stopPropagation()}
          >
            <div className="candle-detail-head">
              <div>
                <strong>{dateLabel(selectedCandle.date)}</strong>
                <span>선택한 봉</span>
              </div>
              <button type="button" aria-label="선택한 봉 닫기" onClick={() => setSelectedCandleDate(null)}>×</button>
            </div>
            <dl className="candle-detail-grid">
              <div><dt>시가</dt><dd>{formatNumber(selectedCandle.open, 0)}</dd></div>
              <div><dt>종가</dt><dd>{formatNumber(selectedCandle.close, 0)}</dd></div>
              <div><dt>고가</dt><dd>{formatNumber(selectedCandle.high, 0)}</dd></div>
              <div><dt>저가</dt><dd>{formatNumber(selectedCandle.low, 0)}</dd></div>
              <div><dt>거래량</dt><dd>{formatNumber(selectedCandle.volume, 0)}</dd></div>
            </dl>
          </div>
        ) : null}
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
