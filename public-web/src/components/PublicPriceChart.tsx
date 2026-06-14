import { useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent, type WheelEvent as ReactWheelEvent } from "react";
import type { PublicStockCandle, PublicStockChart } from "@shared/types/publicStocks";
import { formatNumber } from "@shared/utils/formatters";

type MaKey = "ma5" | "ma20" | "ma60" | "ma120";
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
const MIN_VISIBLE = 18;
const DEFAULT_VISIBLE = 54;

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

function buildChartView(candles: PublicStockCandle[], chart: PublicStockChart | null | undefined, visibleCount: number, offsetFromEnd: number) {
  const complete = completeCandles(candles);
  if (!complete.length) return null;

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

  const priceValues = shownCandles.flatMap((candle) => {
    const high = numberOrNull(candle.high) ?? numberOrNull(candle.close);
    const low = numberOrNull(candle.low) ?? numberOrNull(candle.close);
    const maValues = maKeys.map((key) => numberOrNull(candle[key])).filter((value): value is number => value !== null);
    return [high, low, ...maValues].filter((value): value is number => value !== null);
  });
  const boxUpper = numberOrNull(chart?.box_upper);
  const boxLower = numberOrNull(chart?.box_lower);
  const maxPrice = Math.max(...priceValues, boxUpper ?? Number.NEGATIVE_INFINITY);
  const minPrice = Math.min(...priceValues, boxLower ?? Number.POSITIVE_INFINITY);
  const priceRange = Math.max(maxPrice - minPrice, 1);
  const maxVolume = Math.max(...shownCandles.map((candle) => numberOrNull(candle.volume) ?? 0), 1);

  const priceY = (value: number | null | undefined) => {
    const number = numberOrNull(value);
    if (number === null) return null;
    return PADDING.top + ((maxPrice - number) / priceRange) * priceHeight;
  };
  const volumeY = (value: number | null | undefined) => {
    const number = numberOrNull(value) ?? 0;
    return volumeBottom - (number / maxVolume) * VOLUME_HEIGHT;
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
    boxUpperY: priceY(boxUpper),
    boxLowerY: priceY(boxLower),
    maPath: (key: MaKey) => buildPath(plotted.map((candle) => ({ x: candle.x, y: candle.maY[key] }))),
  };
}

export function PublicPriceChart({
  chart,
  activePeriod,
  onPeriodChange,
}: {
  chart: PublicStockChart | null | undefined;
  activePeriod: number;
  onPeriodChange: (period: number) => void;
}) {
  const candles = chart?.candles || [];
  const totalCandles = completeCandles(candles).length;
  const [visibleCount, setVisibleCount] = useState(DEFAULT_VISIBLE);
  const [offsetFromEnd, setOffsetFromEnd] = useState(0);
  const dragStartRef = useRef<{ x: number; offset: number } | null>(null);
  const chartView = useMemo(() => buildChartView(candles, chart, visibleCount, offsetFromEnd), [candles, chart, offsetFromEnd, visibleCount]);
  const latestCandle = chartView?.plotted[chartView.plotted.length - 1] ?? null;
  const latestClose = numberOrNull(latestCandle?.close);
  const latestMovePct = closeMovePct(latestCandle);
  const maxVisible = Math.max(MIN_VISIBLE, totalCandles);

  useEffect(() => {
    setVisibleCount((value) => clamp(value, MIN_VISIBLE, Math.max(MIN_VISIBLE, totalCandles || DEFAULT_VISIBLE)));
    setOffsetFromEnd(0);
  }, [activePeriod, totalCandles]);

  const panByBars = (bars: number) => {
    setOffsetFromEnd((value) => clamp(value + bars, 0, Math.max(0, totalCandles - visibleCount)));
  };

  const handleWheel = (event: ReactWheelEvent<HTMLDivElement>) => {
    if (!totalCandles) return;
    event.preventDefault();
    if (Math.abs(event.deltaX) > Math.abs(event.deltaY)) {
      panByBars(Math.trunc(event.deltaX / 18));
      return;
    }
    const nextCount = event.deltaY < 0 ? Math.round(visibleCount * 0.86) : Math.round(visibleCount * 1.16);
    setVisibleCount(clamp(nextCount, MIN_VISIBLE, maxVisible));
  };

  const handlePointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    dragStartRef.current = { x: event.clientX, offset: offsetFromEnd };
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const handlePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const dragStart = dragStartRef.current;
    if (!dragStart || !chartView) return;
    const bars = Math.round((dragStart.x - event.clientX) / Math.max(8, (WIDTH - PADDING.left - PADDING.right) / Math.max(1, chartView.shownCount)));
    setOffsetFromEnd(clamp(dragStart.offset + bars, 0, chartView.maxOffset));
  };

  const stopDrag = () => {
    dragStartRef.current = null;
  };

  return (
    <section className="chart-shell">
      <div className="chart-toolbar">
        <div className="chart-summary">
          <strong>{chart?.name || chart?.code || "가격 흐름"}</strong>
          {chartView ? <span>{`${dateLabel(chartView.firstDate)} - ${dateLabel(chartView.lastDate)}`}</span> : <span>가격 차트 준비 중</span>}
          {latestClose !== null ? <span>{`종가 ${formatNumber(latestClose, 0)}`}</span> : null}
          {latestMovePct !== null ? <span>{`당일 ${formatNumber(latestMovePct, 2)}%`}</span> : null}
          {chartView ? <span>{`${formatNumber(chartView.shownCount, 0)} / ${formatNumber(chartView.totalCount, 0)}봉`}</span> : null}
        </div>
        <div className="chart-controls">
          <div className="segmented-control" role="tablist" aria-label="차트 구간">
            {[60, 120, 240, 480].map((period) => (
              <button
                key={period}
                type="button"
                className={period === activePeriod ? "is-active" : ""}
                onClick={() => onPeriodChange(period)}
              >
                {period}d
              </button>
            ))}
          </div>
          <div className="segmented-control segmented-control-tight" role="tablist" aria-label="확대 범위">
            {[
              { value: 32, label: "32봉" },
              { value: 64, label: "64봉" },
              { value: totalCandles || DEFAULT_VISIBLE, label: "전체" },
            ].map((option) => (
              <button
                key={`${option.value}-${option.label}`}
                type="button"
                className={visibleCount === option.value ? "is-active" : ""}
                onClick={() => setVisibleCount(clamp(option.value, MIN_VISIBLE, maxVisible))}
              >
                {option.label}
              </button>
            ))}
          </div>
        </div>
      </div>
      <div className="chart-legend" aria-label="차트 지표">
        <span>
          <i className="legend-swatch is-candle" /> 캔들
        </span>
        <span>
          <i className="legend-swatch ma5" /> MA5
        </span>
        <span>
          <i className="legend-swatch ma20" /> MA20
        </span>
        <span>
          <i className="legend-swatch ma60" /> MA60
        </span>
        <span>
          <i className="legend-swatch ma120" /> MA120
        </span>
        <span>
          <i className="legend-swatch is-box-upper" /> 박스
        </span>
      </div>
      <div
        className="chart-stage rich-chart"
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={stopDrag}
        onPointerCancel={stopDrag}
        onWheel={handleWheel}
        role="application"
        aria-label="캔들 차트. 마우스 휠은 확대 축소, 가로 스크롤 또는 드래그는 좌우 이동입니다."
      >
        {chartView ? (
          <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} className="chart-svg" role="img" aria-label={`${chart?.code || "종목"} 캔들 차트`}>
            <line className="volume-separator" x1="0" y1={chartView.volumeTop - 8} x2={WIDTH} y2={chartView.volumeTop - 8} />
            {chartView.boxUpperY != null ? <line className="chart-box-upper" x1="0" y1={chartView.boxUpperY} x2={WIDTH} y2={chartView.boxUpperY} /> : null}
            {chartView.boxLowerY != null ? <line className="chart-box-lower" x1="0" y1={chartView.boxLowerY} x2={WIDTH} y2={chartView.boxLowerY} /> : null}
            {chartView.plotted.map((candle) => {
              const open = numberOrNull(candle.open) ?? numberOrNull(candle.close) ?? 0;
              const close = numberOrNull(candle.close) ?? open;
              const rising = close >= open;
              const bodyTop = Math.min(candle.openY, candle.closeY);
              const bodyHeight = Math.max(Math.abs(candle.closeY - candle.openY), 1.5);
              return (
                <g key={candle.date}>
                  <line className={`candle-wick ${rising ? "candle-up" : "candle-down"}`} x1={candle.x} y1={candle.highY} x2={candle.x} y2={candle.lowY} />
                  <rect className={`candle-body ${rising ? "candle-up" : "candle-down"}`} x={candle.x - chartView.candleBodyWidth / 2} y={bodyTop} width={chartView.candleBodyWidth} height={bodyHeight} rx="1.4" />
                  <rect className={`volume-bar ${rising ? "candle-up" : "candle-down"}`} x={candle.x - chartView.candleBodyWidth / 2} y={candle.volumeY} width={chartView.candleBodyWidth} height={chartView.volumeBottom - candle.volumeY} rx="1.2" />
                </g>
              );
            })}
            {chartView.maPath("ma5") ? <path className="ma-line ma5" d={chartView.maPath("ma5")} /> : null}
            {chartView.maPath("ma20") ? <path className="ma-line ma20" d={chartView.maPath("ma20")} /> : null}
            {chartView.maPath("ma60") ? <path className="ma-line ma60" d={chartView.maPath("ma60")} /> : null}
            {chartView.maPath("ma120") ? <path className="ma-line ma120" d={chartView.maPath("ma120")} /> : null}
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
        ) : (
          <div className="chart-empty">
            <strong>가격 차트는 아직 준비되지 않았습니다.</strong>
            <span>현재는 종목 검색 스냅샷의 점수와 분류 정보만 볼 수 있습니다.</span>
          </div>
        )}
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
          <div>
            <span>거래량</span>
            <strong>{formatNumber(latestCandle?.volume, 0)}</strong>
          </div>
          <div>
            <span>MA20</span>
            <strong>{formatNumber(latestCandle?.ma20, 0)}</strong>
          </div>
          <div>
            <span>MA60</span>
            <strong>{formatNumber(latestCandle?.ma60, 0)}</strong>
          </div>
          <div>
            <span>MA120</span>
            <strong>{formatNumber(latestCandle?.ma120, 0)}</strong>
          </div>
          <div>
            <span>박스 상단</span>
            <strong>{formatNumber(chart?.box_upper ?? null, 0)}</strong>
          </div>
          <div>
            <span>박스 하단</span>
            <strong>{formatNumber(chart?.box_lower ?? null, 0)}</strong>
          </div>
        </div>
      ) : null}
    </section>
  );
}
