import { INDICATOR_NAMES, indicatorPath, indicatorValueLabel, type IndicatorSettings, type IndicatorValues, type OscillatorKind } from "./chartIndicators";
import { useEffect, useId, useRef, useState } from "react";

export type IndicatorPoint = { date: string; x: number; values: IndicatorValues | undefined; noTrade?: boolean };
const PANE_SIZE_KEY = "kstock.chart.indicator-pane-ratio.v1";
function readPaneRatio(): number | null {
  try {
    const value = JSON.parse(window.localStorage.getItem(PANE_SIZE_KEY) || "null");
    return typeof value === "number" && Number.isFinite(value) && value > 0 && value < 1 ? value : null;
  } catch { return null; }
}
export function ChartIndicatorPane({ kinds, kind, onKindChange, points, settings, cursorDate, onSelect, plotWidth, plotLeft, plotRight, paneCount = 1, readoutField, persistPreferences = true }: {
  persistPreferences?: boolean;
  readoutField?: "histogram";
  kinds: OscillatorKind[]; kind: OscillatorKind; onKindChange: (kind: OscillatorKind) => void;
  points: IndicatorPoint[]; settings: IndicatorSettings; cursorDate: string | null; onSelect: (date: string) => void;
  plotWidth: number; plotLeft: number; plotRight: number; paneCount?: number;
}) {
  const paneRef = useRef<HTMLDivElement>(null);
  const readoutId = useId();
  const svgRef = useRef<SVGSVGElement>(null);
  const [width, setWidth] = useState(plotWidth);
  const [svgHeight, setSvgHeight] = useState(122);
  const [stageHeight, setStageHeight] = useState(0);
  const [paneRatio, setPaneRatio] = useState(readPaneRatio);
  const [dmiField, setDmiField] = useState<"adx" | "plusDi" | "minusDi">("adx");
  const resize = useRef<{ pointerId: number; startY: number; height: number; ratio: number | null } | null>(null);
  const defaultHeight = width <= 600 ? 120 : 144;
  const minHeight = paneCount > 1 ? 84 : 112;
  const priceReserve = paneCount > 1 ? Math.max(180, stageHeight * .4) : 240;
  const maxHeight = stageHeight ? Math.max(minHeight, (stageHeight - priceReserve) / paneCount) : defaultHeight;
  const paneHeight = stageHeight ? Math.min(maxHeight, Math.max(minHeight, paneRatio === null ? defaultHeight : stageHeight * paneRatio)) : undefined;
  function changeHeight(value: number, persist = false) {
    if (!stageHeight) return;
    const ratio = Math.min(maxHeight, Math.max(minHeight, value)) / stageHeight;
    setPaneRatio(ratio);
    if (resize.current) resize.current.ratio = ratio;
    if (persist && persistPreferences) {
      try { window.localStorage.setItem(PANE_SIZE_KEY, JSON.stringify(ratio)); } catch { /* Optional preference. */ }
    }
  }
  function finishResize() {
    if (persistPreferences && resize.current?.ratio != null) {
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
  const step = points.length > 1 ? points[1].x - points[0].x : plotWidth - plotLeft - plotRight;
  const config = settings[kind];
  const fields = kind === "macd" ? ["macd", "signal", "histogram"] as const : kind === "adx" ? ["adx", "plusDi", "minusDi"] as const : [kind] as const;
  const numbers = points.flatMap((point) => fields.map((key) => point.values?.[key]).filter((value): value is number => value != null && Number.isFinite(value)));
  const min = kind === "rsi" || kind === "adx" ? 0 : Math.min(0, ...numbers), max = kind === "rsi" || kind === "adx" ? 100 : Math.max(...numbers, kind === "bbw" ? 1 : 0);
  const span = Math.max(max - min, 0.000001);
  const plotBottom = svgHeight - 8;
  const y = (value: number) => 15 + (max - value) / span * Math.max(1, plotBottom - 15);
  const cursor = points.find((point) => point.date === cursorDate);
  const focus = cursor ?? points[points.length - 1];
  const text = (value: number | null | undefined) => value == null ? "—" : indicatorValueLabel(value);
  const axisText = (value: number) => `${indicatorValueLabel(value)}${kind === "bbw" ? "%" : ""}`;
  const focusValue = focus?.values?.[kind === "adx" ? dmiField : readoutField ?? kind];
  const dmiNames = { adx: "ADX", plusDi: "+DI", minusDi: "-DI" };
  const dmiColors = { adx: config.color, plusDi: "#16825f", minusDi: "#d54b45" };
  const readoutName = kind === "adx" ? dmiNames[dmiField] : readoutField === "histogram" ? "MACD 막대" : INDICATOR_NAMES[kind];
  const readoutColor = kind === "adx" ? dmiColors[dmiField] : config.color;
  const focusY = focusValue == null || !Number.isFinite(focusValue) ? null : y(focusValue);
  const axisX = x(plotWidth - plotRight);
  const ticks = [...new Set(kind === "rsi" ? [100, 70, 50, 30, 0] : kind === "adx" ? [100, 50, 25, 20, 0] : kind === "bbw" ? [max, max / 2, 0] : [max, 0, min])];
  const labelTicks: number[] = [];
  for (const value of ticks) {
    if ((focusY === null || Math.abs(y(value) - focusY) >= 16) && labelTicks.every((tick) => Math.abs(y(tick) - y(value)) >= 14)) labelTicks.push(value);
  }
  const path = (key: keyof IndicatorValues) => indicatorPath(points.map((point) => ({ x: x(point.x), value: point.values?.[key] })), y);
  return <div className="chart-indicator-pane" ref={paneRef} style={paneHeight === undefined ? undefined : { flexBasis: paneHeight }}>
    <div className="chart-pane-resizer" role="separator" tabIndex={0} aria-label="가격 차트와 보조 지표 높이 조절" aria-orientation="horizontal"
      aria-valuemin={minHeight} aria-valuemax={Math.round(maxHeight)} aria-valuenow={Math.round(paneHeight ?? defaultHeight)} aria-valuetext={`보조 지표 높이 ${Math.round(paneHeight ?? defaultHeight)}픽셀`}
      title="위아래로 끌어 높이 조절 · 두 번 눌러 초기화"
      onPointerDown={(event) => {
        if (event.button !== 0) return;
        event.preventDefault(); event.stopPropagation();
        event.currentTarget.focus();
        resize.current = { pointerId: event.pointerId, startY: event.clientY, height: paneRef.current?.getBoundingClientRect().height ?? defaultHeight, ratio: paneRatio };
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
        try { if (persistPreferences) window.localStorage.removeItem(PANE_SIZE_KEY); } catch { /* Optional preference. */ }
      }}
      onKeyDown={(event) => {
        const next = event.key === "ArrowUp" ? (paneHeight ?? defaultHeight) + 20 : event.key === "ArrowDown" ? (paneHeight ?? defaultHeight) - 20 : event.key === "Home" ? minHeight : event.key === "End" ? maxHeight : null;
        if (next !== null) { event.preventDefault(); event.stopPropagation(); changeHeight(next, true); }
      }} />
    <div className="chart-indicator-pane-head" onPointerDown={(event) => event.stopPropagation()} onPointerMove={(event) => event.stopPropagation()} onPointerUp={(event) => event.stopPropagation()}>
      {kinds.length > 1 ? <select aria-label="보조 지표 선택" value={kind} onChange={(event) => onKindChange(event.target.value as OscillatorKind)}>
        {kinds.map((key) => <option key={key} value={key}>{INDICATOR_NAMES[key]}</option>)}
      </select> : kind !== "adx" ? <span>{readoutName}</span> : null}
      {kind === "adx" ? <div className="chart-dmi-readout" role="group" aria-label="ADX 표시값" aria-description={focus?.date} title={focus?.date}>
        {(["adx", "plusDi", "minusDi"] as const).map(field => {
          const value = focus?.values?.[field];
          const reading = value == null || !Number.isFinite(value) ? "—" : value !== 0 && Math.abs(value) < .1 ? indicatorValueLabel(value) : value.toFixed(1);
          return <button key={field} type="button" aria-label={`${dmiNames[field]} 오른쪽 축에 표시`} aria-describedby={`${readoutId}-${field}`} aria-pressed={dmiField === field} style={{ color: dmiColors[field] }} onClick={() => setDmiField(field)}>
            {dmiNames[field]} <output id={`${readoutId}-${field}`} aria-label={`${dmiNames[field]} 값`} aria-live="off">{reading}</output>
          </button>;
        })}
      </div> : null}
    </div>
    <svg ref={svgRef} className="chart-indicator-svg" viewBox={`0 0 ${width} ${svgHeight}`} preserveAspectRatio="none" role="img" tabIndex={0} aria-label={`${INDICATOR_NAMES[kind]} 보조 차트. 좌우 방향키로 날짜 선택`} onKeyDown={(event) => {
      const current = Math.max(0, points.findIndex((point) => point.date === focus?.date));
      const index = event.key === "ArrowLeft" ? Math.max(0, current - 1) : event.key === "ArrowRight" ? Math.min(points.length - 1, current + 1) : event.key === "Home" ? 0 : event.key === "End" ? points.length - 1 : null;
      if (index !== null && points[index]) { event.preventDefault(); if (points[index].date !== cursorDate) onSelect(points[index].date); }
      else if ((event.key === "Enter" || event.key === " ") && focus) { event.preventDefault(); onSelect(focus.date); }
    }}>
      {kind === "rsi" ? <rect className="chart-rsi-reference-zone" x={x(plotLeft)} y={y(70)} width={axisX - x(plotLeft)} height={y(30) - y(70)} /> : null}
      {ticks.map((value) => <line key={value} className={`chart-indicator-baseline${value === 0 && kind === "macd" ? " is-zero" : ""}`} x1={x(plotLeft)} x2={axisX} y1={y(value)} y2={y(value)} />)}
      <line className="chart-indicator-axis" x1={axisX} x2={axisX} y1="15" y2={plotBottom} />
      {labelTicks.map((value) => <text key={value} className="chart-indicator-axis-label" x={axisX + 8} y={y(value) + 4}>{axisText(value)}</text>)}
      {kind === "rsi" ? [30, 70].filter((value) => !labelTicks.includes(value)).map((value) => <text key={value} className="chart-rsi-level-label" x={axisX - 6} y={y(value) + 4} textAnchor="end">{value}</text>) : null}
      {kind === "macd" ? points.map((point) => {
        const value = point.values?.histogram;
        return value == null ? null : <rect key={point.date} className={value >= 0 ? "indicator-positive" : "indicator-negative"} x={x(point.x - step * 0.35)} y={Math.min(y(value), y(0))} width={x(step * 0.7)} height={Math.max(0.5, Math.abs(y(value) - y(0)))} />;
      }) : null}
      <path className="chart-indicator-line" stroke={config.color} d={path(kind)} />
      {kind === "macd" ? <path className="chart-indicator-line is-signal" stroke="#c07716" d={path("signal")} /> : null}
      {kind === "adx" ? <><path className="chart-indicator-line" stroke={dmiColors.plusDi} d={path("plusDi")} /><path className="chart-indicator-line" stroke={dmiColors.minusDi} d={path("minusDi")} /></> : null}
      {focusY !== null && focusValue != null ? <g className="chart-indicator-current" pointerEvents="none">
        <title>{`${focus.date} · ${readoutName} ${text(focusValue)}${kind === "bbw" ? "%" : ""}`}</title>
        <line className="chart-indicator-current-guide" stroke={readoutColor} x1={x(plotLeft)} x2={axisX} y1={focusY} y2={focusY} />
        <circle cx={x(focus.x)} cy={focusY} r="2.5" fill={readoutColor} />
        <rect x={axisX + 3} y={focusY - 10} width={Math.max(1, width - axisX - 6)} height="20" rx="2" />
        <text x={axisX + (width - axisX) / 2} y={focusY + 4} textAnchor="middle">{axisText(focusValue)}</text>
      </g> : null}
      {cursor ? <line className="chart-selection-guide" x1={x(cursor.x)} x2={x(cursor.x)} y1="8" y2={plotBottom + 5} /> : null}
      {numbers.length === 0 ? <text className="chart-indicator-empty" x={width / 2} y={svgHeight / 2} textAnchor="middle">{points.length && points.every(point => point.noTrade) ? "거래가 없는 기간(거래정지 등)이라 표시하지 않습니다" : "계산할 과거 봉이 부족합니다"}</text> : null}
      {points.map((point) => <rect key={point.date} className="chart-indicator-hit" x={x(point.x - step / 2)} y="0" width={x(step)} height={plotBottom + 6} aria-hidden="true" />)}
    </svg>
  </div>;
}
