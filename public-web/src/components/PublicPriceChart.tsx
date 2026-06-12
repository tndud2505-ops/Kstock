import { useMemo, useState } from "react";
import type { PublicStockCandle, PublicStockChart } from "@shared/types/publicStocks";
import { formatNumber } from "@shared/utils/formatters";

type ChartMode = "structure" | "close";
type ZoomWindow = 40 | 80 | "all";
type MaKey = "ma5" | "ma20" | "ma60" | "ma120";
type PlottedCandle = PublicStockCandle & {
  x: number;
  openY: number;
  highY: number;
  lowY: number;
  closeY: number;
  volumeY: number;
  ma5Y: number | null;
  ma20Y: number | null;
  ma60Y: number | null;
  ma120Y: number | null;
};

const WIDTH = 760;
const HEIGHT = 340;
const PADDING = { top: 18, right: 22, bottom: 34, left: 24 };
const VOLUME_HEIGHT = 72;

function numberOrNull(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function visibleCandles(candles: PublicStockCandle[], zoomWindow: ZoomWindow) {
  const completeCandles = candles.filter((candle) => numberOrNull(candle.close) !== null);
  return zoomWindow === "all" ? completeCandles : completeCandles.slice(-zoomWindow);
}

function closeMovePct(candle: PublicStockCandle) {
  const open = numberOrNull(candle.open);
  const close = numberOrNull(candle.close);
  if (open === null || close === null || open === 0) return null;
  return ((close - open) / open) * 100;
}

function buildChartView(candles: PublicStockCandle[], chart: PublicStockChart | null | undefined, zoomWindow: ZoomWindow) {
  const shownCandles = visibleCandles(candles, zoomWindow);
  if (!shownCandles.length) return null;

  const priceHeight = HEIGHT - PADDING.top - PADDING.bottom - VOLUME_HEIGHT - 18;
  const volumeTop = PADDING.top + priceHeight + 18;
  const volumeBottom = volumeTop + VOLUME_HEIGHT;
  const plotWidth = WIDTH - PADDING.left - PADDING.right;
  const step = plotWidth / Math.max(shownCandles.length, 1);
  const candleBodyWidth = Math.max(4, Math.min(14, step * 0.58));

  const priceValues = shownCandles.flatMap((candle) => {
    const high = numberOrNull(candle.high) ?? numberOrNull(candle.close);
    const low = numberOrNull(candle.low) ?? numberOrNull(candle.close);
    const maValues = [numberOrNull(candle.ma5), numberOrNull(candle.ma20), numberOrNull(candle.ma60), numberOrNull(candle.ma120)].filter(
      (value): value is number => value !== null,
    );
    return [high, low, ...maValues].filter((value): value is number => value !== null);
  });
  const maxPrice = Math.max(...priceValues, numberOrNull(chart?.box_upper) ?? Number.NEGATIVE_INFINITY);
  const minPrice = Math.min(...priceValues, numberOrNull(chart?.box_lower) ?? Number.POSITIVE_INFINITY);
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
      ma5Y: priceY(candle.ma5),
      ma20Y: priceY(candle.ma20),
      ma60Y: priceY(candle.ma60),
      ma120Y: priceY(candle.ma120),
    };
  });

  const maPath = (key: `${MaKey}Y`) => {
    let started = false;
    return plotted
      .map((candle) => {
        const y = candle[key];
        if (y == null) return "";
        const command = started ? "L" : "M";
        started = true;
        return `${command} ${candle.x.toFixed(2)} ${y.toFixed(2)}`;
      })
      .filter(Boolean)
      .join(" ");
  };

  const closeLinePoints = plotted.map((candle) => `${candle.x.toFixed(2)},${candle.closeY.toFixed(2)}`).join(" ");
  const closeAreaPoints = `${PADDING.left},${volumeTop - 10} ${closeLinePoints} ${WIDTH - PADDING.right},${volumeTop - 10}`;

  return {
    candleBodyWidth,
    closeAreaPoints,
    closeLinePoints,
    firstDate: plotted[0]?.date ?? "",
    lastDate: plotted[plotted.length - 1]?.date ?? "",
    maxPrice,
    minPrice,
    plotted,
    volumeBottom,
    volumeTop,
    boxUpperY: priceY(chart?.box_upper),
    boxLowerY: priceY(chart?.box_lower),
    maPath,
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
  const [chartMode, setChartMode] = useState<ChartMode>("structure");
  const [zoomWindow, setZoomWindow] = useState<ZoomWindow>(40);
  const candles = chart?.candles || [];
  const chartView = useMemo(() => buildChartView(candles, chart, zoomWindow), [candles, chart, zoomWindow]);
  const closes = candles.flatMap((candle) => {
    const close = numberOrNull(candle.close);
    return close === null ? [] : [close];
  });
  const latestClose = closes.length ? closes[closes.length - 1] : null;
  const minClose = chartView?.minPrice ?? (closes.length ? Math.min(...closes) : null);
  const maxClose = chartView?.maxPrice ?? (closes.length ? Math.max(...closes) : null);
  const shownCount = chartView?.plotted.length ?? 0;
  const hasStructure = Boolean(chartView?.plotted.length);
  const recentBars = useMemo(() => visibleCandles(candles, "all").slice(-5).reverse(), [candles]);

  return (
    <section className="chart-shell">
      <div className="chart-toolbar">
        <div className="chart-summary">
          <strong>{chart?.name || chart?.code || "Price chart"}</strong>
          <span>{`Showing ${shownCount} / ${candles.length} candles`}</span>
          {latestClose !== null ? <span>{`Close ${formatNumber(latestClose, 0)}`}</span> : null}
        </div>
        <div className="chart-controls">
          <div className="segmented-control" role="tablist" aria-label="Chart range">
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
          <div className="segmented-control segmented-control-tight" role="tablist" aria-label="Chart view">
            {[
              { value: "structure", label: "Structure" },
              { value: "close", label: "Close" },
            ].map((option) => (
              <button
                key={option.value}
                type="button"
                className={chartMode === option.value ? "is-active" : ""}
                onClick={() => setChartMode(option.value as ChartMode)}
              >
                {option.label}
              </button>
            ))}
          </div>
          <div className="segmented-control segmented-control-tight" role="tablist" aria-label="Chart zoom">
            {[
              { value: 40, label: "40 bars" },
              { value: 80, label: "80 bars" },
              { value: "all", label: "All" },
            ].map((option) => (
              <button
                key={option.value}
                type="button"
                className={zoomWindow === option.value ? "is-active" : ""}
                onClick={() => setZoomWindow(option.value as ZoomWindow)}
              >
                {option.label}
              </button>
            ))}
          </div>
        </div>
      </div>
      <div className="chart-legend" aria-label="Chart legend">
        <span><i className="legend-swatch is-candle" /> Candles</span>
        <span><i className="legend-swatch ma5" /> MA5</span>
        <span><i className="legend-swatch ma20" /> MA20</span>
        <span><i className="legend-swatch ma60" /> MA60</span>
        <span><i className="legend-swatch is-box-upper" /> Box</span>
      </div>
      <div className="chart-stage rich-chart is-price-focused">
        {hasStructure && chartView ? (
          <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} className="chart-svg" role="img" aria-label={`${chart?.code || "stock"} public structure chart`}>
            <defs>
              <linearGradient id="public-chart-fill" x1="0" x2="0" y1="0" y2="1">
                <stop offset="0%" stopColor="rgba(24,87,199,0.22)" />
                <stop offset="100%" stopColor="rgba(24,87,199,0.03)" />
              </linearGradient>
            </defs>
            <line className="volume-separator" x1="0" y1={chartView.volumeTop - 8} x2={WIDTH} y2={chartView.volumeTop - 8} />
            {chartView.boxUpperY != null ? <line className="chart-box-upper" x1="0" y1={chartView.boxUpperY} x2={WIDTH} y2={chartView.boxUpperY} /> : null}
            {chartView.boxLowerY != null ? <line className="chart-box-lower" x1="0" y1={chartView.boxLowerY} x2={WIDTH} y2={chartView.boxLowerY} /> : null}
            {chartMode === "close" ? (
              <>
                <polyline className="chart-area" points={chartView.closeAreaPoints} />
                <polyline className="chart-line" points={chartView.closeLinePoints} />
              </>
            ) : (
              chartView.plotted.map((candle) => {
                const open = numberOrNull(candle.open) ?? numberOrNull(candle.close) ?? 0;
                const close = numberOrNull(candle.close) ?? open;
                const rising = close >= open;
                const bodyTop = Math.min(candle.openY, candle.closeY);
                const bodyHeight = Math.max(Math.abs(candle.closeY - candle.openY), 1.5);
                return (
                  <g key={candle.date}>
                    <line className={`candle-wick ${rising ? "candle-up" : "candle-down"}`} x1={candle.x} y1={candle.highY} x2={candle.x} y2={candle.lowY} />
                    <rect className={`candle-body ${rising ? "candle-up" : "candle-down"}`} x={candle.x - chartView.candleBodyWidth / 2} y={bodyTop} width={chartView.candleBodyWidth} height={bodyHeight} rx="1.5" />
                    <rect className={`volume-bar ${rising ? "candle-up" : "candle-down"}`} x={candle.x - chartView.candleBodyWidth / 2} y={candle.volumeY} width={chartView.candleBodyWidth} height={chartView.volumeBottom - candle.volumeY} rx="1.2" />
                  </g>
                );
              })
            )}
            {chartView.maPath("ma5Y") ? <path className="ma-line ma5" d={chartView.maPath("ma5Y")} /> : null}
            {chartView.maPath("ma20Y") ? <path className="ma-line ma20" d={chartView.maPath("ma20Y")} /> : null}
            {chartView.maPath("ma60Y") ? <path className="ma-line ma60" d={chartView.maPath("ma60Y")} /> : null}
            <text className="chart-axis-label" x="8" y="18">{formatNumber(chartView.maxPrice, 0)}</text>
            <text className="chart-axis-label" x="8" y={chartView.volumeTop - 14}>{formatNumber(chartView.minPrice, 0)}</text>
            <text className="chart-axis-label" x="8" y={chartView.volumeBottom + 16}>Volume</text>
            <text className="chart-axis-label" x={WIDTH - 112} y={HEIGHT - 10}>{chartView.lastDate}</text>
          </svg>
        ) : (
          <div className="chart-empty">No public chart cache yet.</div>
        )}
      </div>
      <div className="chart-stats">
        <div>
          <span>High</span>
          <strong>{formatNumber(maxClose, 0)}</strong>
        </div>
        <div>
          <span>Low</span>
          <strong>{formatNumber(minClose, 0)}</strong>
        </div>
        <div>
          <span>Box upper</span>
          <strong>{formatNumber(chart?.box_upper ?? null, 0)}</strong>
        </div>
        <div>
          <span>Box lower</span>
          <strong>{formatNumber(chart?.box_lower ?? null, 0)}</strong>
        </div>
      </div>
      <div className="recent-bars" aria-label="Recent bars">
        <div className="recent-bars-header">
          <strong>Recent bars</strong>
          <span>{recentBars.length ? `${recentBars.length} latest sessions` : "No candle rows"}</span>
        </div>
        {recentBars.length ? (
          <div className="table-shell recent-bars-table">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Close</th>
                  <th>Move</th>
                  <th>Volume</th>
                </tr>
              </thead>
              <tbody>
                {recentBars.map((candle) => (
                  <tr key={candle.date}>
                    <td>{candle.date}</td>
                    <td>{formatNumber(candle.close, 0)}</td>
                    <td>{formatNumber(closeMovePct(candle), 2)}%</td>
                    <td>{formatNumber(candle.volume, 0)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="chart-empty chart-empty-compact">No recent bars in the public chart cache.</div>
        )}
      </div>
    </section>
  );
}
