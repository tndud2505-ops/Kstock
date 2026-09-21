import type { PublicStockCandle } from "../types/publicStocks";
import "../styles/chartSeries.css";

export const CHART_TYPES = [
  { id: "bars", label: "바", group: 0 },
  { id: "candles", label: "캔들", group: 0 },
  { id: "hollow", label: "할로우캔들", group: 0 },
  { id: "line", label: "라인", group: 1 },
  { id: "markers", label: "마커가 있는 라인", group: 1 },
  { id: "step", label: "스텝 라인", group: 1 },
  { id: "area", label: "영역", group: 2 },
  { id: "hlc", label: "HLC 영역", group: 2 },
  { id: "baseline", label: "베이스라인", group: 2 },
  { id: "columns", label: "컬럼", group: 3 },
  { id: "highLow", label: "하이-로우", group: 3 },
] as const;

export type ChartType = typeof CHART_TYPES[number]["id"];
export const CHART_TYPE_STORAGE_KEY = "kstock.chart.display-type.v1";
export function isChartType(value: unknown): value is ChartType {
  return CHART_TYPES.some((item) => item.id === value);
}
export function readChartType(): ChartType {
  try {
    const value = window.localStorage.getItem(CHART_TYPE_STORAGE_KEY);
    return isChartType(value) ? value : "candles";
  } catch { return "candles"; }
}

export type SeriesCandle = PublicStockCandle & {
  x: number; openY: number; highY: number; lowY: number; closeY: number;
  previousClose: number | null;
};
const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
const UP_COLOR = "var(--chart-up-color, #089981)";
const DOWN_COLOR = "var(--chart-down-color, #f23645)";
const validRange = (bar: SeriesCandle) => finite(bar.high) && finite(bar.low) && finite(bar.close)
  && bar.high >= bar.low && bar.close >= bar.low && bar.close <= bar.high;

export function seriesPath(bars: SeriesCandle[], key: "closeY" | "highY" | "lowY", step = false) {
  return bars.map((bar, index) => `${index ? step ? "H" : "L" : "M"} ${bar.x.toFixed(2)}${index && step ? " V" : ""} ${bar[key].toFixed(2)}`).join(" ");
}
function bandPath(bars: SeriesCandle[], top: "highY" | "closeY", bottom: "closeY" | "lowY") {
  return `${seriesPath(bars, top)} ${[...bars].reverse().map((bar) => `L ${bar.x} ${bar[bottom]}`).join(" ")} Z`;
}
export function hollowStyle(bar: Pick<SeriesCandle, "open" | "close" | "previousClose">) {
  const close = bar.close ?? 0;
  return { hollow: close >= (bar.open ?? close), up: close >= (bar.previousClose ?? bar.open ?? close) };
}

export function ChartTypeIcon({ type }: { type: ChartType }) {
  return <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.4" aria-hidden="true">
    {type === "candles" || type === "hollow" ? <><path d="M7 3v18M17 2v19" /><rect x="4" y="7" width="6" height="9" fill={type === "candles" ? "currentColor" : "var(--surface, white)"} /><rect x="14" y="5" width="6" height="8" fill="var(--surface, white)" /></> :
      type === "bars" ? <path d="M7 3v18M3 8h4m0 8h4M17 2v19m-4-9h4m0-5h4" /> :
      type === "columns" || type === "highLow" ? <><rect x="3" y={type === "columns" ? "12" : "8"} width="4" height="9" /><rect x="10" y="3" width="4" height="15" /><rect x="17" y="8" width="4" height="13" /></> :
      type === "step" ? <path d="M2 19h6v-7h6V5h8" /> :
      type === "hlc" ? <><path d="m2 12 5-5 5 2 5-6 5 2M2 17l5-5 5 2 5-6 5 2M2 22l5-5 5 2 5-6 5 2" /></> :
      <><path d="m2 18 6-7 5 4 9-11" />{type === "area" ? <path d="m2 18 6-7 5 4 9-11v18H2Z" fill="currentColor" opacity=".18" /> : null}{type === "markers" ? <><circle cx="8" cy="11" r="2" fill="var(--surface, white)" /><circle cx="13" cy="15" r="2" fill="var(--surface, white)" /></> : null}{type === "baseline" ? <path d="M2 12h20" strokeDasharray="2 2" /> : null}</>}
  </svg>;
}

export function StockChartSeries({ bars, type, bodyWidth, top, bottom, left, right, id, baselinePercent, showRangeLabels }: {
  bars: SeriesCandle[]; type: ChartType; bodyWidth: number; top: number; bottom: number;
  left: number; right: number; id: string; baselinePercent: number; showRangeLabels: boolean;
}) {
  if (!bars.length) return null;
  const line = seriesPath(bars, "closeY", type === "step");
  const baseY = bottom - (bottom - top) * baselinePercent / 100;
  const area = (base: number) => `${line} L ${bars[bars.length - 1].x} ${base} L ${bars[0].x} ${base} Z`;
  const lineType = ["line", "markers", "step", "area", "baseline"].includes(type);
  const rangeSegments: SeriesCandle[][] = [];
  let rangeSegment: SeriesCandle[] = [];
  for (const bar of bars) {
    if (validRange(bar)) rangeSegment.push(bar);
    else if (rangeSegment.length) { rangeSegments.push(rangeSegment); rangeSegment = []; }
  }
  if (rangeSegment.length) rangeSegments.push(rangeSegment);
  return <g className={`chart-price-series chart-series-${type}`} data-chart-type={type} pointerEvents="none" clipPath={`url(#${id}-plot)`}>
    <defs>
      <clipPath id={`${id}-plot`}><rect x={left} y={top} width={right - left} height={bottom - top} /></clipPath>
      <clipPath id={`${id}-above`}><rect x={left} y={top} width={right - left} height={baseY - top} /></clipPath>
      <clipPath id={`${id}-below`}><rect x={left} y={baseY} width={right - left} height={bottom - baseY} /></clipPath>
      <linearGradient id={`${id}-area`} x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#2962ff" stopOpacity=".28" /><stop offset="100%" stopColor="#2962ff" stopOpacity=".02" /></linearGradient>
    </defs>
    {type === "area" ? <path d={area(bottom)} fill={`url(#${id}-area)`} /> : null}
    {type === "baseline" ? <>
      <g clipPath={`url(#${id}-above)`}><path d={area(baseY)} fill="#089981" fillOpacity=".16" /><path d={line} className="series-line" stroke="#089981" /></g>
      <g clipPath={`url(#${id}-below)`}><path d={area(baseY)} fill="#f23645" fillOpacity=".16" /><path d={line} className="series-line" stroke="#f23645" /></g>
      <line x1={left} x2={right} y1={baseY} y2={baseY} stroke="#8c929e" strokeDasharray="4 4" />
    </> : lineType ? <path d={line} className="series-line" stroke="#2962ff" /> : null}
    {type === "hlc" ? rangeSegments.map((segment) => <g key={segment[0].date}>
      <path d={bandPath(segment, "highY", "closeY")} fill="#089981" fillOpacity=".22" />
      <path d={bandPath(segment, "closeY", "lowY")} fill="#f23645" fillOpacity=".22" />
      <path d={seriesPath(segment, "highY")} className="series-line" stroke="#089981" />
      <path d={seriesPath(segment, "closeY")} className="series-line" stroke="#787b86" />
      <path d={seriesPath(segment, "lowY")} className="series-line" stroke="#f23645" />
    </g>) : null}
    {bars.map((bar) => {
      const hasRange = validRange(bar);
      const hasOhlc = hasRange && finite(bar.open) && bar.open >= bar.low! && bar.open <= bar.high!;
      const up = (bar.close ?? 0) >= (bar.open ?? bar.close ?? 0);
      const hollow = hollowStyle(bar);
      const color = (type === "hollow" ? hollow.up : type === "columns" ? (bar.close ?? 0) >= (bar.previousClose ?? bar.close ?? 0) : up) ? UP_COLOR : DOWN_COLOR;
      const bodyTop = Math.min(bar.openY, bar.closeY);
      const bodyHeight = Math.max(Math.abs(bar.closeY - bar.openY), 1);
      if (type === "markers") return <circle key={bar.date} cx={bar.x} cy={bar.closeY} r="2.5" stroke="#2962ff" fill="var(--surface, white)" />;
      if (type === "columns") return <rect key={bar.date} x={bar.x - bodyWidth / 2} y={bar.closeY} width={bodyWidth} height={Math.max(0, bottom - bar.closeY)} fill={color} />;
      if ((type === "highLow" ? !hasRange : !hasOhlc) || lineType || type === "hlc") return null;
      if (type === "bars") return <path key={bar.date} d={`M ${bar.x} ${bar.highY} V ${bar.lowY} M ${bar.x - bodyWidth / 2} ${bar.openY} H ${bar.x} M ${bar.x} ${bar.closeY} H ${bar.x + bodyWidth / 2}`} stroke={color} fill="none" />;
      if (type === "highLow") return <g key={bar.date}>
        <rect x={bar.x - bodyWidth / 2} y={bar.highY} width={bodyWidth} height={Math.max(1, bar.lowY - bar.highY)} fill="#2962ff" />
        {showRangeLabels && (bars.length < 2 || bars[1].x - bars[0].x >= 40) ? <g className="series-range-label"><text x={bar.x} y={bar.highY - 5}>{bar.high?.toLocaleString("ko-KR")}</text><text x={bar.x} y={bar.lowY + 13}>{bar.low?.toLocaleString("ko-KR")}</text></g> : null}
      </g>;
      return <g key={bar.date}>
        <line className="candle-wick" x1={bar.x} y1={bar.highY} x2={bar.x} y2={bar.lowY} stroke={color} />
        <rect className={`candle-body${type === "candles" ? up ? " candle-up" : " candle-down" : ""}`} x={bar.x - bodyWidth / 2} y={bodyTop} width={bodyWidth} height={bodyHeight} stroke={color} fill={type === "hollow" && hollow.hollow ? "var(--surface, white)" : color} />
      </g>;
    })}
  </g>;
}
