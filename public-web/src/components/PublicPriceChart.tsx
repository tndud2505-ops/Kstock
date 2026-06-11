import type { PublicStockChart } from "@shared/types/publicStocks";
import { formatNumber } from "@shared/utils/formatters";

function buildLinePoints(values: number[], width: number, height: number, padding: number) {
  if (!values.length) return "";
  const min = Math.min(...values);
  const max = Math.max(...values);
  const range = max - min || 1;
  return values
    .map((value, index) => {
      const x = padding + (index / Math.max(1, values.length - 1)) * (width - padding * 2);
      const y = height - padding - ((value - min) / range) * (height - padding * 2);
      return `${x},${y}`;
    })
    .join(" ");
}

function buildAreaPoints(values: number[], width: number, height: number, padding: number) {
  const line = buildLinePoints(values, width, height, padding);
  if (!line) return "";
  const baseline = height - padding;
  const firstX = padding;
  const lastX = width - padding;
  return `${firstX},${baseline} ${line} ${lastX},${baseline}`;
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
  const closes = candles.flatMap((candle) => (typeof candle.close === "number" ? [candle.close] : []));
  const latestClose = closes.length ? closes[closes.length - 1] : null;
  const minClose = closes.length ? Math.min(...closes) : null;
  const maxClose = closes.length ? Math.max(...closes) : null;
  const linePoints = buildLinePoints(closes, 720, 280, 24);
  const areaPoints = buildAreaPoints(closes, 720, 280, 24);

  return (
    <section className="chart-shell">
      <div className="chart-toolbar">
        <div className="chart-summary">
          <strong>{chart?.name || chart?.code || "Price chart"}</strong>
          <span>{`Range ${candles.length} candles`}</span>
          {latestClose !== null ? <span>{`Close ${formatNumber(latestClose, 0)}`}</span> : null}
        </div>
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
      </div>
      <div className="chart-stage">
        {closes.length ? (
          <svg viewBox="0 0 720 280" className="chart-svg" role="img" aria-label={`${chart?.code || "stock"} close-price chart`}>
            <defs>
              <linearGradient id="public-chart-fill" x1="0" x2="0" y1="0" y2="1">
                <stop offset="0%" stopColor="rgba(24,87,199,0.28)" />
                <stop offset="100%" stopColor="rgba(24,87,199,0.04)" />
              </linearGradient>
            </defs>
            <polyline className="chart-area" points={areaPoints} />
            <polyline className="chart-line" points={linePoints} />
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
    </section>
  );
}
