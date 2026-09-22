import { INDICATOR_NAMES, indicatorPath, type IndicatorSettings, type IndicatorValues, type OscillatorKind } from "./chartIndicators";
import { formatNumber } from "../utils/formatters";
import { useEffect, useRef, useState } from "react";

export type IndicatorPoint = { date: string; x: number; values: IndicatorValues | undefined };
const PANE_SIZE_KEY = "kstock.chart.indicator-pane-ratio.v1";
function readPaneRatio(): number | null {
  try {
    const value = JSON.parse(window.localStorage.getItem(PANE_SIZE_KEY) || "null");
    return typeof value === "number" && Number.isFinite(value) && value > 0 && value < 1 ? value : null;
  } catch { return null; }
}
export function ChartIndicatorPane({ kinds, kind, onKindChange, points, settings, cursorDate, onSelect, plotWidth, plotLeft, plotRight }: {
  kinds: OscillatorKind[]; kind: OscillatorKind; onKindChange: (kind: OscillatorKind) => void;
  points: IndicatorPoint[]; settings: IndicatorSettings; cursorDate: string | null; onSelect: (date: string) => void;
  plotWidth: number; plotLeft: number; plotRight: number;
}) {
  const paneRef = useRef<HTMLDivElement>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const [width, setWidth] = useState(plotWidth);
  const [svgHeight, setSvgHeight] = useState(122);
  const [stageHeight, setStageHeight] = useState(0);
  const [paneRatio, setPaneRatio] = useState(readPaneRatio);
  const resize = useRef<{ pointerId: number; startY: number; height: number; ratio: number | null } | null>(null);
  const minHeight = 112;
  const maxHeight = stageHeight ? Math.max(minHeight, stageHeight - 240) : 160;
  const paneHeight = stageHeight ? Math.min(maxHeight, Math.max(minHeight, paneRatio === null ? (width <= 600 ? 136 : 160) : stageHeight * paneRatio)) : undefined;
  function changeHeight(value: number, persist = false) {
    if (!stageHeight) return;
    const ratio = Math.min(maxHeight, Math.max(minHeight, value)) / stageHeight;
    setPaneRatio(ratio);
    if (resize.current) resize.current.ratio = ratio;
    if (persist) {
      try { window.localStorage.setItem(PANE_SIZE_KEY, JSON.stringify(ratio)); } catch { /* Optional preference. */ }
    }
  }
  function finishResize() {
    if (resize.current?.ratio != null) {
      try { window.localStorage.setItem(PANE_SIZE_KEY, JSON.stringify(resize.current.ratio)); } catch { /* Optional preference. */ }
    }
    resize.current = null;
  }
  useEffect(() => {
    const element = paneRef.current;
    const svg = svgRef.current;
    const stage = element?.parentElement;
    if (!element || !svg || !stage) return;
    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) {
        if (entry.target === stage) setStageHeight(entry.contentRect.height);
        if (entry.target === svg) {
          setWidth(Math.max(1, entry.contentRect.width));
          setSvgHeight(Math.max(40, entry.contentRect.height));
        }
      }
    });
    observer.observe(stage);
    observer.observe(svg);
    return () => observer.disconnect();
  }, []);
  const x = (value: number) => value / plotWidth * width;
  const step = (plotWidth - plotLeft - plotRight) / points.length;
  const config = settings[kind];
  const fields = kind === "macd" ? ["macd", "signal", "histogram"] as const : [kind] as const;
  const numbers = points.flatMap((point) => fields.map((key) => point.values?.[key]).filter((value): value is number => value != null && Number.isFinite(value)));
  const min = kind === "rsi" ? 0 : Math.min(0, ...numbers), max = kind === "rsi" ? 100 : Math.max(...numbers, kind === "bbw" ? 1 : 0);
  const span = Math.max(max - min, 0.000001);
  const plotBottom = svgHeight - 25;
  const y = (value: number) => 15 + (max - value) / span * Math.max(1, plotBottom - 15);
  const cursor = points.find((point) => point.date === cursorDate);
  const focus = cursor ?? points[points.length - 1];
  const text = (value: number | null | undefined) => value == null ? "—" : formatNumber(value, 2);
  const path = (key: keyof IndicatorValues) => indicatorPath(points.map((point) => ({ x: x(point.x), value: point.values?.[key] })), y);
  return <div className="chart-indicator-pane" ref={paneRef} style={paneHeight === undefined ? undefined : { flexBasis: paneHeight }}>
    <div className="chart-pane-resizer" role="separator" tabIndex={0} aria-label="가격 차트와 보조 지표 높이 조절" aria-orientation="horizontal"
      aria-valuemin={minHeight} aria-valuemax={Math.round(maxHeight)} aria-valuenow={Math.round(paneHeight ?? 160)} aria-valuetext={`보조 지표 높이 ${Math.round(paneHeight ?? 160)}픽셀`}
      title="위아래로 끌어 높이 조절 · 두 번 눌러 초기화"
      onPointerDown={(event) => {
        if (event.button !== 0) return;
        event.preventDefault(); event.stopPropagation();
        event.currentTarget.focus();
        resize.current = { pointerId: event.pointerId, startY: event.clientY, height: paneRef.current?.getBoundingClientRect().height ?? 160, ratio: paneRatio };
        event.currentTarget.setPointerCapture(event.pointerId);
      }}
      onPointerMove={(event) => {
        event.stopPropagation();
        if (resize.current?.pointerId === event.pointerId) changeHeight(resize.current.height + resize.current.startY - event.clientY);
      }}
      onPointerUp={(event) => { event.stopPropagation(); finishResize(); if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId); }}
      onPointerCancel={(event) => { event.stopPropagation(); finishResize(); }}
      onLostPointerCapture={finishResize}
      onDoubleClick={(event) => {
        event.stopPropagation(); setPaneRatio(null);
        try { window.localStorage.removeItem(PANE_SIZE_KEY); } catch { /* Optional preference. */ }
      }}
      onKeyDown={(event) => {
        const next = event.key === "ArrowUp" ? (paneHeight ?? 160) + 20 : event.key === "ArrowDown" ? (paneHeight ?? 160) - 20 : event.key === "Home" ? minHeight : event.key === "End" ? maxHeight : null;
        if (next !== null) { event.preventDefault(); event.stopPropagation(); changeHeight(next, true); }
      }} />
    <div className="chart-indicator-pane-head" onPointerDown={(event) => event.stopPropagation()}>
      <select aria-label="보조 지표 선택" value={kind} onChange={(event) => onKindChange(event.target.value as OscillatorKind)}>
        {kinds.map((key) => <option key={key} value={key}>{INDICATOR_NAMES[key]}</option>)}
      </select>
      <span>{kind === "macd" ? `${config.fast}, ${config.slow}, ${config.signal}` : `${config.period}${kind === "bbw" ? `, ${config.deviation}` : ""}`}</span>
      <span className="chart-indicator-reading" aria-live="off">{focus?.date} · {text(focus?.values?.[kind])}{kind === "bbw" ? "%" : ""}{kind === "macd" ? ` / 신호 ${text(focus?.values?.signal)} / 차이 ${text(focus?.values?.histogram)}` : ""}</span>
    </div>
    <svg ref={svgRef} className="chart-indicator-svg" viewBox={`0 0 ${width} ${svgHeight}`} preserveAspectRatio="none" role="img" tabIndex={0} aria-label={`${INDICATOR_NAMES[kind]} 보조 차트. 좌우 방향키로 날짜 선택`} onKeyDown={(event) => {
      const current = Math.max(0, points.findIndex((point) => point.date === focus?.date));
      const index = event.key === "ArrowLeft" ? Math.max(0, current - 1) : event.key === "ArrowRight" ? Math.min(points.length - 1, current + 1) : event.key === "Home" ? 0 : event.key === "End" ? points.length - 1 : null;
      if (index !== null && points[index]) { event.preventDefault(); if (points[index].date !== cursorDate) onSelect(points[index].date); }
      else if ((event.key === "Enter" || event.key === " ") && focus) { event.preventDefault(); onSelect(focus.date); }
    }}>
      {(kind === "rsi" ? [30, 50, 70] : [0]).map((value) => <g key={value}><line className="chart-indicator-baseline" x1={x(plotLeft)} x2={x(plotWidth - plotRight)} y1={y(value)} y2={y(value)} /><text x={x(plotWidth - plotRight + 8)} y={y(value) + 4}>{value}</text></g>)}
      {kind !== "rsi" ? <text x="3" y="11">{text(max)}{kind === "bbw" ? "%" : ""}</text> : null}
      {kind === "macd" ? points.map((point) => {
        const value = point.values?.histogram;
        return value == null ? null : <rect key={point.date} className={value >= 0 ? "indicator-positive" : "indicator-negative"} x={x(point.x - step * 0.35)} y={Math.min(y(value), y(0))} width={x(step * 0.7)} height={Math.max(0.5, Math.abs(y(value) - y(0)))} />;
      }) : null}
      <path className="chart-indicator-line" stroke={config.color} d={path(kind)} />
      {kind === "macd" ? <path className="chart-indicator-line is-signal" stroke="#c07716" d={path("signal")} /> : null}
      {cursor ? <line className="chart-selection-guide" x1={x(cursor.x)} x2={x(cursor.x)} y1="8" y2={plotBottom + 5} /> : null}
      {numbers.length === 0 ? <text className="chart-indicator-empty" x={width / 2} y={svgHeight / 2} textAnchor="middle">계산할 과거 봉이 부족합니다</text> : null}
      {points.map((point) => <rect key={point.date} className="chart-indicator-hit" x={x(point.x - step / 2)} y="0" width={x(step)} height={plotBottom + 6} aria-hidden="true" />)}
      <text x={x(plotLeft)} y={svgHeight - 4}>{points[0]?.date}</text><text x={x(plotWidth - plotRight)} y={svgHeight - 4} textAnchor="end">{points[points.length - 1]?.date}</text>
    </svg>
  </div>;
}
