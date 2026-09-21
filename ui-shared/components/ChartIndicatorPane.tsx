import { INDICATOR_NAMES, indicatorPath, type IndicatorSettings, type IndicatorValues, type OscillatorKind } from "./chartIndicators";
import { formatNumber } from "../utils/formatters";
import { useEffect, useRef, useState } from "react";

export type IndicatorPoint = { date: string; x: number; values: IndicatorValues | undefined };
export function ChartIndicatorPane({ kinds, kind, onKindChange, points, settings, cursorDate, onSelect, plotWidth, plotLeft, plotRight }: {
  kinds: OscillatorKind[]; kind: OscillatorKind; onKindChange: (kind: OscillatorKind) => void;
  points: IndicatorPoint[]; settings: IndicatorSettings; cursorDate: string | null; onSelect: (date: string) => void;
  plotWidth: number; plotLeft: number; plotRight: number;
}) {
  const paneRef = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(plotWidth);
  useEffect(() => {
    const element = paneRef.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(1, entry.contentRect.width)));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  const x = (value: number) => value / plotWidth * width;
  const step = (plotWidth - plotLeft - plotRight) / points.length;
  const config = settings[kind];
  const fields = kind === "macd" ? ["macd", "signal", "histogram"] as const : [kind] as const;
  const numbers = points.flatMap((point) => fields.map((key) => point.values?.[key]).filter((value): value is number => value != null && Number.isFinite(value)));
  const min = kind === "rsi" ? 0 : Math.min(0, ...numbers), max = kind === "rsi" ? 100 : Math.max(...numbers, kind === "bbw" ? 1 : 0);
  const span = Math.max(max - min, 0.000001);
  const y = (value: number) => 15 + (max - value) / span * 82;
  const cursor = points.find((point) => point.date === cursorDate);
  const focus = cursor ?? points[points.length - 1];
  const text = (value: number | null | undefined) => value == null ? "—" : formatNumber(value, 2);
  const path = (key: keyof IndicatorValues) => indicatorPath(points.map((point) => ({ x: x(point.x), value: point.values?.[key] })), y);
  return <div className="chart-indicator-pane" ref={paneRef}>
    <div className="chart-indicator-pane-head" onPointerDown={(event) => event.stopPropagation()}>
      <select aria-label="보조 지표 선택" value={kind} onChange={(event) => onKindChange(event.target.value as OscillatorKind)}>
        {kinds.map((key) => <option key={key} value={key}>{INDICATOR_NAMES[key]}</option>)}
      </select>
      <span>{kind === "macd" ? `${config.fast}, ${config.slow}, ${config.signal}` : `${config.period}${kind === "bbw" ? `, ${config.deviation}` : ""}`}</span>
      <span className="chart-indicator-reading" aria-live="off">{focus?.date} · {text(focus?.values?.[kind])}{kind === "bbw" ? "%" : ""}{kind === "macd" ? ` / 신호 ${text(focus?.values?.signal)} / 차이 ${text(focus?.values?.histogram)}` : ""}</span>
    </div>
    <svg className="chart-indicator-svg" viewBox={`0 0 ${width} 122`} preserveAspectRatio="none" role="img" tabIndex={0} aria-label={`${INDICATOR_NAMES[kind]} 보조 차트. 좌우 방향키로 날짜 선택`} onKeyDown={(event) => {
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
      {cursor ? <line className="chart-selection-guide" x1={x(cursor.x)} x2={x(cursor.x)} y1="8" y2="102" /> : null}
      {numbers.length === 0 ? <text className="chart-indicator-empty" x={width / 2} y="58" textAnchor="middle">계산할 과거 봉이 부족합니다</text> : null}
      {points.map((point) => <rect key={point.date} className="chart-indicator-hit" x={x(point.x - step / 2)} y="0" width={x(step)} height="103" aria-hidden="true" />)}
      <text x={x(plotLeft)} y="118">{points[0]?.date}</text><text x={x(plotWidth - plotRight)} y="118" textAnchor="end">{points[points.length - 1]?.date}</text>
    </svg>
  </div>;
}
