import { useEffect, useState } from "react";
import { normalizePublicLongTermBoard, normalizePublicLongTermTaxonomy } from "../adapters/publicReadModels";
import type { PublicLongTermBoard, PublicLongTermCandidate, PublicLongTermTaxonomy } from "../types/publicLongterm";
import type { PublicSignalRow } from "../types/publicSignals";
import { formatInteger, formatNumber } from "../utils/formatters";
import {
  LONG_TERM_INDUSTRY_STATE_ORDER,
  LONG_TERM_INDUSTRY_STATE_PROFILES,
  type LongTermIndustryStateLabel,
} from "../utils/longTermIndustryStates";
import { buildWeightedHorizonXPositions } from "../utils/industryReturnSpacing";
import { formatPublicIndustryLabel } from "../utils/publicLabels";
import { PublicPagination, PUBLIC_LIST_PAGE_SIZE } from "./PublicPagination";
import { Panel } from "./Panel";
import { ResizableTableHeader, useResizableTableColumns, type ResizableColumnSpec } from "./ResizableTableHeader";

const INDUSTRY_TABLE_COLUMNS: ResizableColumnSpec[] = [
  { key: "industry", initialWidth: 112, minWidth: 96, maxWidth: 400 },
  { key: "state", initialWidth: 76, minWidth: 68, maxWidth: 220 },
  { key: "turnaround", initialWidth: 70, minWidth: 60, maxWidth: 240 },
  { key: "return12m", initialWidth: 58, minWidth: 52, maxWidth: 170 },
  { key: "return6m", initialWidth: 58, minWidth: 52, maxWidth: 170 },
  { key: "return3m", initialWidth: 58, minWidth: 52, maxWidth: 170 },
  { key: "return1m", initialWidth: 58, minWidth: 52, maxWidth: 170 },
  { key: "return5d", initialWidth: 58, minWidth: 52, maxWidth: 170 },
  { key: "persistence", initialWidth: 82, minWidth: 72, maxWidth: 240 },
  { key: "leaderRatio", initialWidth: 64, minWidth: 60, maxWidth: 210 },
  { key: "leaderCount", initialWidth: 72, minWidth: 60, maxWidth: 220 },
  { key: "action", initialWidth: 76, minWidth: 68, maxWidth: 220 },
];

const INDUSTRY_TABLE_HELP: Record<string, string> = {
  industry: "공식 분류를 화면용 산업군으로 묶은 이름과 포함 종목 수입니다.",
  state: "장기 산업 흐름을 상승 추세, 회복, 혼조, 둔화, 약세 등으로 분류한 현재 연구 상태입니다.",
  turnaround: "장기 수익률 변화와 최근 회복 신호를 합친 산업 전환 비교점수입니다. 매수 확정 점수가 아닙니다.",
  return12m: "최근 12개월 산업 수익률에서 비교 기준 수익률을 뺀 값입니다. +5%면 기준보다 5%p 높았다는 뜻입니다.",
  return6m: "최근 6개월 산업 수익률에서 비교 기준 수익률을 뺀 값입니다.",
  return3m: "최근 3개월 산업 수익률에서 비교 기준 수익률을 뺀 값입니다.",
  return1m: "최근 1개월 산업 수익률에서 비교 기준 수익률을 뺀 값입니다.",
  return5d: "최근 5거래일 산업 수익률에서 비교 기준 수익률을 뺀 값입니다.",
  persistence: "3개월·6개월·12개월 수익률을 비교한 0~3점 상태입니다. 3개월 양수, 6개월 양수, 3개월이 12개월보다 높음에 각각 1점을 부여합니다. 연속 상승 일수는 아닙니다.",
  leaderRatio: "산업 내에서 선두 흐름으로 분류된 종목의 비율입니다. 예: 20종목 중 5종목이면 25%입니다.",
  leaderCount: "산업 내에서 선두 흐름으로 분류된 실제 종목 수입니다.",
  action: "선택한 산업의 종목 비교 화면을 엽니다. 주문이나 매매 실행은 없습니다.",
};

export type IndustryHelperRow = {
  groupKey: string;
  industry: string;
  candidateCount: number;
  rawIndustries: string[];
  rawSubIndustries: string[];
  industryTurnaroundScore: number | null;
  industryReturn5d: number | null;
  industryReturn1m: number | null;
  industryReturn3m: number | null;
  industryReturn6m: number | null;
  industryReturn12m: number | null;
  baselineReturn5d: number | null;
  baselineReturn1m: number | null;
  baselineReturn3m: number | null;
  baselineReturn6m: number | null;
  baselineReturn12m: number | null;
  excessReturn5d: number | null;
  excessReturn1m: number | null;
  excessReturn3m: number | null;
  excessReturn6m: number | null;
  excessReturn12m: number | null;
  persistenceScore: number | null;
  persistenceLabel: string;
  leaderRatio: number | null;
  leaderCount: number | null;
  trendLabel: string;
  trendTone: "positive" | "watch" | "mixed" | "weak";
  samples: PublicLongTermCandidate[];
};

const EMPTY_PERSISTENCE = "";
const INDUSTRY_TREND_FILTER_ORDER = LONG_TERM_INDUSTRY_STATE_ORDER;
const industryStateProfiles = LONG_TERM_INDUSTRY_STATE_PROFILES;
type IndustryTrendLabel = LongTermIndustryStateLabel;
const INDUSTRY_ROW_PAGE_SIZE = PUBLIC_LIST_PAGE_SIZE;
const MOBILE_INDUSTRY_FILTERS = LONG_TERM_INDUSTRY_STATE_ORDER.map((label) => ({ label, states: [label] as const }));
type MobileIndustryFilterLabel = LongTermIndustryStateLabel;
const SELECTED_INDUSTRY_FLOW_HORIZONS = [
  { label: "12M", gapKey: "excessReturn12m", industryKey: "industryReturn12m", marketKey: "baselineReturn12m" },
  { label: "6M", gapKey: "excessReturn6m", industryKey: "industryReturn6m", marketKey: "baselineReturn6m" },
  { label: "3M", gapKey: "excessReturn3m", industryKey: "industryReturn3m", marketKey: "baselineReturn3m" },
  { label: "1M", gapKey: "excessReturn1m", industryKey: "industryReturn1m", marketKey: "baselineReturn1m" },
  { label: "5D", gapKey: "excessReturn5d", industryKey: "industryReturn5d", marketKey: "baselineReturn5d" },
] as const;
type SelectedIndustryFlowPoint = {
  label: (typeof SELECTED_INDUSTRY_FLOW_HORIZONS)[number]["label"];
  gapValue: number | null;
  industryValue: number | null;
  marketValue: number | null;
};

function chunkItems<T>(items: T[], size: number) {
  if (size <= 0) return [items];
  return Array.from({ length: Math.ceil(items.length / size) }, (_, index) =>
    items.slice(index * size, index * size + size),
  ).filter((page) => page.length > 0);
}

function numberValue(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function roundValue(value: number | null | undefined, digits = 1) {
  const numeric = numberValue(value);
  if (numeric === null) return null;
  return Number(numeric.toFixed(digits));
}

function average(values: Array<number | null | undefined>) {
  const numbers = values.map(numberValue).filter((value): value is number => value !== null);
  if (!numbers.length) return null;
  return numbers.reduce((sum, value) => sum + value, 0) / numbers.length;
}

function addReturns(left: number | null | undefined, right: number | null | undefined) {
  const a = numberValue(left);
  const b = numberValue(right);
  return a === null || b === null ? null : a + b;
}

function diffReturns(left: number | null | undefined, right: number | null | undefined) {
  const a = numberValue(left);
  const b = numberValue(right);
  return a === null || b === null ? null : a - b;
}

export function normalizeIndustryGroupKey(value: string | null | undefined) {
  const text = String(value || "").trim();
  if (!text) return "other";
  const key = text.replace(/[\s\/-]+/g, "_").toLowerCase();
  return /^unclassified_\d{6}$/.test(key) ? "other" : key;
}

function uniqueNonEmpty(values: Array<string | null | undefined>) {
  return Array.from(
    new Set(
      values
        .map((value) => String(value || "").trim())
        .filter(Boolean),
    ),
  );
}

function buildPersistenceProfile(return3m: number | null | undefined, return6m: number | null | undefined, return12m: number | null | undefined) {
  const r3 = numberValue(return3m);
  const r6 = numberValue(return6m);
  const r12 = numberValue(return12m);
  if (r3 === null && r6 === null && r12 === null) {
    return { score: null, label: EMPTY_PERSISTENCE };
  }

  let score = 0;
  if (r3 !== null && r3 > 0) score += 1;
  if (r6 !== null && r6 > 0) score += 1;
  if (r3 !== null && r12 !== null && r3 > r12) score += 1;

  if (score >= 3) return { score: 3, label: "강함" };
  if (score === 2) return { score: 2, label: "유지" };
  if (score === 1) return { score: 1, label: "확인" };
  return { score: 0, label: "약함" };
}

function formatPercent(value: number | null | undefined) {
  const numeric = numberValue(value);
  return numeric === null ? null : `${formatNumber(numeric, 1)}%`;
}

function formatSignedIndustryReturn(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null) return null;
  return `${numeric > 0 ? "+" : ""}${formatNumber(numeric, 1)}%`;
}

function formatSignedPercentagePoint(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null) return null;
  return `${numeric > 0 ? "+" : ""}${formatNumber(numeric, 1)}%p`;
}

function formatLabeledPercent(label: string, value: number | null | undefined) {
  const formatted = formatPercent(value);
  return formatted ? `${label} ${formatted}` : null;
}

function mobileIndustryFilterForState(state: string) {
  return MOBILE_INDUSTRY_FILTERS.find((filter) => filter.states.includes(state as never))?.label || state;
}

function renderMobileIndustryReturn(row: IndustryHelperRow) {
  const value = numberValue(row.industryReturn3m);
  return (
    <span className={`longterm-mobile-industry-return is-${value === null ? "empty" : signedTone(value)}`} aria-label={`${row.industry} 3개월 산업 평균수익률`}>
      <small>업종 3개월 수익률</small>
      <strong>{value === null ? "미관측" : formatSignedIndustryReturn(value)}</strong>
    </span>
  );
}

function IndustryMobileBars({ row, compact = false }: { row: IndustryHelperRow; compact?: boolean }) {
  const values = SELECTED_INDUSTRY_FLOW_HORIZONS.map((horizon) => ({
    ...horizon,
    industryValue: numberValue(row[horizon.industryKey]),
    marketValue: numberValue(row[horizon.marketKey]),
    gapValue: numberValue(row[horizon.gapKey]),
  }));
  const metric = compact ? "산업 평균 수익률(%)" : "산업군과 시장 평균 수익률(%)";
  const observed = values.flatMap((point) => compact
    ? (point.industryValue === null ? [] : [point.industryValue])
    : [point.industryValue, point.marketValue].filter((value): value is number => value !== null));
  const upper = Math.max(0, ...observed);
  const lower = Math.min(0, ...observed);
  const range = upper - lower || 1;
  const width = compact ? 110 : 340;
  const top = compact ? 3 : 22;
  const bottom = compact ? 35 : 92;
  const y = (value: number) => bottom - (value - lower) / range * (bottom - top);
  const zero = y(0);
  const description = values.map((point) => compact
    ? `${point.label} ${point.industryValue === null ? "미관측" : formatSignedIndustryReturn(point.industryValue)}`
    : `${point.label} 산업군 ${formatSignedIndustryReturn(point.industryValue) ?? "미관측"}, 시장 ${formatSignedIndustryReturn(point.marketValue) ?? "미관측"}`,
  ).join(", ");
  return <svg className={compact ? "industry-mobile-bars is-mini" : "industry-mobile-bars is-detail"} viewBox={`0 0 ${width} ${compact ? 40 : 126}`} role="img" aria-label={`${row.industry} ${metric}. ${description}`}>
    <title>{`${row.industry} ${metric}: ${description}`}</title>
    <line x1="0" x2={width} y1={zero} y2={zero} stroke="#c7cdd4" strokeWidth="1" />
    {values.map((point, index) => {
      const center = width / 5 * (index + .5);
      const industryY = point.industryValue === null ? zero : y(point.industryValue);
      const marketY = point.marketValue === null ? zero : y(point.marketValue);
      const barWidth = compact ? 12 : 12;
      return <g key={point.label}>
        {point.industryValue !== null && point.industryValue !== 0 ? <rect x={compact ? center - barWidth / 2 : center - barWidth - 1} y={Math.min(zero, industryY)} width={barWidth} height={Math.abs(zero - industryY)} fill={compact ? (point.industryValue > 0 ? "#169b8a" : "#ec687c") : "#176b63"} /> : null}
        {!compact && point.marketValue !== null && point.marketValue !== 0 ? <rect x={center + 1} y={Math.min(zero, marketY)} width={barWidth} height={Math.abs(zero - marketY)} fill="#8b95a1" /> : null}
        {!compact ? <><text x={center} y="108" textAnchor="middle" fill="#6b7684" fontSize="9" fontWeight="650">{formatSignedPercentagePoint(point.gapValue) ?? "미관측"}</text><text x={center} y="122" textAnchor="middle" fill="#6b7684" fontSize="11">{point.label}</text></> : null}
      </g>;
    })}
  </svg>;
}

function signedTone(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null) return "empty";
  if (numeric > 0) return "positive";
  if (numeric < 0) return "negative";
  return "flat";
}

function selectedIndustryFlowTone(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null) return "empty";
  if (numeric >= 3) return "positive";
  if (numeric <= -3) return "weak";
  return "flat";
}

function niceSelectedIndustryTickStep(rawStep: number) {
  const magnitude = 10 ** Math.floor(Math.log10(Math.abs(rawStep) || 1));
  const normalized = rawStep / magnitude;
  const niceNormalized = normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 2.5 ? 2.5 : normalized <= 5 ? 5 : 10;
  return niceNormalized * magnitude;
}

function buildSelectedIndustryFlowScale(
  values: Array<number | null>,
  { chartTop = 18, chartBottom = 62, includeTicks = false } = {},
) {
  const numericValues = values.filter((value): value is number => value !== null);

  if (!numericValues.length) {
    const middle = (chartTop + chartBottom) / 2;
    return {
      zeroY: middle,
      valueToY: () => middle,
      ticks: [] as number[],
    };
  }

  let maxValue = Math.max(0, ...numericValues);
  let minValue = Math.min(0, ...numericValues);
  let ticks: number[] = [];

  if (includeTicks) {
    if (maxValue === minValue) {
      maxValue = 1;
      minValue = -1;
    }
    const step = niceSelectedIndustryTickStep((maxValue - minValue) / 4);
    minValue = Math.floor(minValue / step) * step;
    maxValue = Math.ceil(maxValue / step) * step;
    ticks = Array.from(
      { length: Math.round((maxValue - minValue) / step) + 1 },
      (_, index) => Number((minValue + (index * step)).toFixed(10)),
    );
  }

  const range = maxValue - minValue || 1;
  const valueToY = (value: number | null) => {
    if (value === null) return chartBottom;
    return chartBottom - (((value - minValue) / range) * (chartBottom - chartTop));
  };

  return {
    zeroY: valueToY(0),
    valueToY,
    ticks,
  };
}

function formatSelectedIndustryAxisValue(value: number) {
  const digits = Math.abs(value) > 0 && Math.abs(value) < 1 ? 1 : 0;
  return formatNumber(value, digits);
}

function selectedIndustryLinePath(
  points: Array<SelectedIndustryFlowPoint & { x: number; industryY: number | null; marketY: number | null }>,
  field: "industryY" | "marketY",
) {
  const segments: string[] = [];
  let segment: string[] = [];
  points.forEach((point) => {
    const y = point[field];
    if (y === null) {
      if (segment.length) segments.push(segment.join(" "));
      segment = [];
      return;
    }
    segment.push(`${segment.length ? "L" : "M"}${point.x} ${y}`);
  });
  if (segment.length) segments.push(segment.join(" "));
  return segments.join(" ");
}

function selectedIndustryFlowSummary(trendLabel: string) {
  const summaryByTrend: Record<string, string> = {
    "상승 추세": "중장기 우위, 최근 둔화 없음",
    "전환 초입": "단기 반응 먼저 확인",
    "회복 진행": "회복 동참 종목 선별",
    "혼조 구간": "상대 강약만 가볍게 비교",
    "과열 후 둔화": "추격보다 둔화 여부 확인",
    "약세 지속": "회복 신호만 선별 확인",
  };
  return summaryByTrend[trendLabel] || "기간별 흐름부터 확인";
}

export function renderSelectedIndustryFlow(
  row: IndustryHelperRow | null | undefined,
  options?: {
    showLabel?: boolean;
    showSummary?: boolean;
    mobileValues?: boolean;
    expanded?: boolean;
  },
) {
  if (!row) return null;
  const showLabel = options?.showLabel ?? true;
  const showSummary = options?.showSummary ?? false;
  const values = SELECTED_INDUSTRY_FLOW_HORIZONS.map((horizon) => ({
    label: horizon.label,
    gapValue: numberValue(row[horizon.gapKey]),
    industryValue: numberValue(row[horizon.industryKey]),
    marketValue: numberValue(row[horizon.marketKey]),
  } satisfies SelectedIndustryFlowPoint)).filter((item) => item.industryValue !== null || item.marketValue !== null);
  if (!values.length) return null;
  const expanded = options?.expanded ?? false;
  const frame = expanded
    ? { width: 1000, height: 190, left: 52, right: 976, top: 24, bottom: 126, tickBottom: 136, labelY: 158, valueY: 178 }
    : { width: 300, height: 122, left: 24, right: 276, top: 18, bottom: 62, tickBottom: 77, labelY: 94, valueY: 109 };
  const scale = buildSelectedIndustryFlowScale(values.flatMap((item) => [item.industryValue, item.marketValue]), {
    chartTop: frame.top,
    chartBottom: frame.bottom,
    includeTicks: expanded,
  });
  const points = buildWeightedHorizonXPositions(values, { left: frame.left, right: frame.right }).map((item) => ({
    ...item,
    industryY: item.industryValue === null ? null : scale.valueToY(item.industryValue),
    marketY: item.marketValue === null ? null : scale.valueToY(item.marketValue),
  }));
  const axisPoints = points.map((point, index) => {
    const previousGap = index > 0 ? point.x - points[index - 1].x : null;
    const nextGap = index < points.length - 1 ? points[index + 1].x - point.x : null;

    const compactGap = expanded ? 72 : 30;
    if (nextGap !== null && nextGap < compactGap) {
      return { ...point, labelX: point.x - (expanded ? 10 : 4), textAnchor: "end" as const };
    }
    if (previousGap !== null && previousGap < compactGap) {
      return { ...point, labelX: point.x + (expanded ? 10 : 4), textAnchor: "start" as const };
    }
    return { ...point, labelX: point.x, textAnchor: "middle" as const };
  });
  const industryPath = selectedIndustryLinePath(points, "industryY");
  const marketPath = selectedIndustryLinePath(points, "marketY");
  const zeroY = scale.zeroY;
  const chartDescription = values.map((point) => `${point.label} 산업군 ${formatSignedIndustryReturn(point.industryValue) ?? "미관측"}, 시장 평균(전체 후보) ${formatSignedIndustryReturn(point.marketValue) ?? "미관측"}, 차이 ${formatSignedPercentagePoint(point.gapValue) ?? "미관측"}`).join(", ");

  return (
    <div
      className={`longterm-selected-industry-flow is-in-analysis${showLabel ? "" : " is-compact"}${showSummary ? " has-summary" : ""}${options?.mobileValues ? " has-mobile-values" : ""}${expanded ? " is-expanded" : ""}`}
      aria-label={row.industry}
    >
      {showSummary ? (
        <div className="longterm-selected-flow-copy-block">
          <div className="longterm-selected-flow-heading">
            {expanded ? <h2>{row.industry}</h2> : <strong>{row.industry}</strong>}
            <span className={`longterm-selected-flow-trend is-${row.trendTone}`}>{row.trendLabel}</span>
          </div>
          <p>{selectedIndustryFlowSummary(row.trendLabel)}</p>
        </div>
      ) : showLabel ? (
        <div className="longterm-selected-flow-copy">
          <strong>{row.industry}</strong>
        </div>
      ) : null}
      <div className="longterm-selected-flow-body">
        <div className="longterm-selected-flow-legend" aria-label="수익률 그래프 범례">
          <span><i className="is-industry" />산업군 평균</span>
          <span title="장기 연구 대상 전체 후보 평균이며 KOSPI·KOSDAQ 지수 수익률은 아닙니다."><i className="is-market" />시장 평균(전체 후보)</span>
        </div>
        {options?.mobileValues ? <div className="longterm-selected-flow-mobile-bars"><span>수익률 · %</span><IndustryMobileBars row={row} /></div> : null}
        <svg className="longterm-selected-flow-chart" viewBox={`0 0 ${frame.width} ${frame.height}`} role="img" aria-label={`${row.industry} 산업군과 시장 평균 기간별 수익률: ${chartDescription}`}>
          {expanded ? <text className="longterm-selected-flow-unit" x={frame.left} y="12">수익률 · %</text> : null}
          {expanded ? scale.ticks.map((tick) => {
            const y = scale.valueToY(tick);
            return (
              <g key={`y-${tick}`}>
                <line className={tick === 0 ? "longterm-selected-flow-zero" : "longterm-selected-flow-grid"} x1={frame.left} y1={y} x2={frame.right} y2={y} />
                <text className="longterm-selected-flow-y-label" x={frame.left - 12} y={y + 4} textAnchor="end">{formatSelectedIndustryAxisValue(tick)}</text>
              </g>
            );
          }) : <line className="longterm-selected-flow-zero" x1={frame.left - 6} y1={zeroY} x2={frame.right + 10} y2={zeroY} />}
          <path className="longterm-selected-flow-market-line" d={marketPath} />
          <path className="longterm-selected-flow-industry-line" d={industryPath} />
          {points.map((point) => (
            <g key={point.label}>
              {point.marketY !== null ? <circle className="longterm-selected-flow-market-dot" cx={point.x} cy={point.marketY} r={expanded ? 5.2 : 4.2} /> : null}
              {point.industryY !== null ? <circle className="longterm-selected-flow-industry-dot" cx={point.x} cy={point.industryY} r={expanded ? 6.2 : 4.8} /> : null}
            </g>
          ))}
          {axisPoints.map((point) => (
            <g key={`${point.label}-axis`} className={`is-${selectedIndustryFlowTone(point.gapValue)}`}>
              <line className="longterm-selected-flow-tick" x1={point.x} y1={frame.bottom + 3} x2={point.x} y2={frame.tickBottom} />
              <text className="longterm-selected-flow-axis-label" x={point.labelX} y={frame.labelY} textAnchor={point.textAnchor}>
                {point.label}
              </text>
              <text className="longterm-selected-flow-axis-value" x={point.labelX} y={frame.valueY} textAnchor={point.textAnchor}>
                {formatSignedPercentagePoint(point.gapValue) ?? "미관측"}
              </text>
            </g>
          ))}
        </svg>
      </div>
    </div>
  );
}

function describeStrength(values: Array<number | null | undefined>, positiveLabel: string, weakLabel: string, mixedLabel: string) {
  const numbers = values.map(numberValue).filter((value): value is number => value !== null);
  if (!numbers.length) return "데이터 부족";
  const positives = numbers.filter((value) => value > 0).length;
  const negatives = numbers.filter((value) => value < 0).length;
  if (positives === numbers.length) return positiveLabel;
  if (negatives === numbers.length) return weakLabel;
  return mixedLabel;
}

function buildHorizonPerformance(row: IndustryHelperRow | null | undefined, fallback: (typeof industryStateProfiles)[IndustryTrendLabel]) {
  const values = row
    ? [
        { label: "12M", value: row.excessReturn12m, industryValue: row.industryReturn12m, baselineValue: row.baselineReturn12m, group: "중장기 체력" },
        { label: "6M", value: row.excessReturn6m, industryValue: row.industryReturn6m, baselineValue: row.baselineReturn6m, group: "중장기 체력" },
        { label: "3M", value: row.excessReturn3m, industryValue: row.industryReturn3m, baselineValue: row.baselineReturn3m, group: "중장기 체력" },
        { label: "1M", value: row.excessReturn1m, industryValue: row.industryReturn1m, baselineValue: row.baselineReturn1m, group: "최근 온도" },
        { label: "5D", value: row.excessReturn5d, industryValue: row.industryReturn5d, baselineValue: row.baselineReturn5d, group: "최근 온도" },
      ]
    : [
        { label: "12M", value: fallback.exampleReturns[2], industryValue: fallback.exampleReturns[2], baselineValue: 0, group: "중장기 체력" },
        { label: "6M", value: fallback.exampleReturns[1], industryValue: fallback.exampleReturns[1], baselineValue: 0, group: "중장기 체력" },
        { label: "3M", value: fallback.exampleReturns[0], industryValue: fallback.exampleReturns[0], baselineValue: 0, group: "중장기 체력" },
        { label: "1M", value: fallback.exampleReturns[3], industryValue: fallback.exampleReturns[3], baselineValue: 0, group: "최근 온도" },
        { label: "5D", value: fallback.exampleReturns[4], industryValue: fallback.exampleReturns[4], baselineValue: 0, group: "최근 온도" },
      ];
  const domain = Math.max(8, ...values.flatMap((item) => [item.value, item.industryValue, item.baselineValue]).map((value) => Math.abs(numberValue(value) ?? 0)));
  return values.map((item) => ({
    ...item,
    tone: signedTone(item.value),
    industryY: 74 - (((numberValue(item.industryValue) ?? 0) / domain) * 28),
    baselineY: 74 - (((numberValue(item.baselineValue) ?? 0) / domain) * 28),
  }));
}

function IndustryReturnFlowChart({
  metrics,
  title,
}: {
  metrics: ReturnType<typeof buildHorizonPerformance>;
  title: string;
}) {
  const availableMetrics = metrics.filter(
    (item) => numberValue(item.value) !== null && numberValue(item.industryValue) !== null && numberValue(item.baselineValue) !== null,
  );
  if (!availableMetrics.length) return null;
  const points = buildWeightedHorizonXPositions(availableMetrics, { left: 24, right: 228 });
  const industryPath = points.map((point, index) => `${index === 0 ? "M" : "L"}${point.x} ${point.industryY}`).join(" ");
  const baselinePath = points.map((point, index) => `${index === 0 ? "M" : "L"}${point.x} ${point.baselineY}`).join(" ");
  const sortedByGap = [...points].sort((left, right) => (numberValue(right.value) ?? Number.NEGATIVE_INFINITY) - (numberValue(left.value) ?? Number.NEGATIVE_INFINITY));
  const strongest = sortedByGap[0];
  const weakest = sortedByGap[sortedByGap.length - 1];

  return (
    <div className="industry-return-flow" aria-label={`${title} 기간별 전체 후보 평균과 산업군 평균 차이`}>
      <div className="industry-return-legend" aria-label="수익률 기준">
        <span><i className="is-baseline" />전체 후보 평균</span>
        <span><i className="is-industry" />산업군 평균</span>
        <span><i className="is-gap" />차이</span>
      </div>
      <svg className="industry-return-flow-svg" viewBox="0 0 266 132" role="img" aria-label={`${title} 전체 후보 평균 산업군 평균 차이`}>
        <line className="industry-return-zero-line" x1="20" y1="74" x2="246" y2="74" />
        <path className="industry-return-baseline-line" d={baselinePath} />
        <path className="industry-return-industry-line" d={industryPath} />
        {points.map((point) => (
          <g key={point.label} className={`industry-return-flow-point is-${point.tone}`}>
            <line className="industry-return-gap-line" x1={point.x} y1={point.baselineY} x2={point.x} y2={point.industryY} />
            <circle className="industry-return-baseline-dot" cx={point.x} cy={point.baselineY} r="3.5" />
            <circle className="industry-return-industry-dot" cx={point.x} cy={point.industryY} r="5" />
            <text className="industry-return-horizon-label" x={point.x} y="122" textAnchor="middle">{point.label}</text>
            <text className="industry-return-gap-label" x={point.x} y={Math.min(point.baselineY, point.industryY) - 7} textAnchor="middle">
              {formatSignedIndustryReturn(point.value)}
            </text>
          </g>
        ))}
      </svg>
      <div className="industry-return-delta-row">
        <div className="industry-return-summary-row">
          <strong>{`강한 구간 ${strongest.label} ${formatSignedIndustryReturn(strongest.value)}`}</strong>
          <span>{`약한 구간 ${weakest.label} ${formatSignedIndustryReturn(weakest.value)}`}</span>
        </div>
        {points.map((point) => (
          <div key={point.label} className={`is-${point.tone}`}>
            <strong>{point.label}</strong>
            <span>{`기준 ${formatSignedIndustryReturn(point.baselineValue)}`}</span>
            <span>{`산업 ${formatSignedIndustryReturn(point.industryValue)}`}</span>
            <b>{`차이 ${formatSignedIndustryReturn(point.value)}`}</b>
          </div>
        ))}
      </div>
    </div>
  );
}

function compareRows(left: IndustryHelperRow, right: IndustryHelperRow) {
  const turnaroundDelta = (right.industryTurnaroundScore ?? Number.NEGATIVE_INFINITY) - (left.industryTurnaroundScore ?? Number.NEGATIVE_INFINITY);
  if (turnaroundDelta !== 0) return turnaroundDelta;
  const persistenceDelta = (right.persistenceScore ?? Number.NEGATIVE_INFINITY) - (left.persistenceScore ?? Number.NEGATIVE_INFINITY);
  if (persistenceDelta !== 0) return persistenceDelta;
  const leaderDelta = (right.leaderRatio ?? Number.NEGATIVE_INFINITY) - (left.leaderRatio ?? Number.NEGATIVE_INFINITY);
  if (leaderDelta !== 0) return leaderDelta;
  return right.candidateCount - left.candidateCount;
}

export function buildTrendState({
  return5d,
  return1m,
  return3m,
  return6m,
  return12m,
  persistenceScore,
  industryTurnaroundScore,
  leaderRatio,
  leaderCount,
}: {
  return5d?: number | null | undefined;
  return1m?: number | null | undefined;
  return3m: number | null | undefined;
  return6m: number | null | undefined;
  return12m: number | null | undefined;
  persistenceScore: number | null | undefined;
  industryTurnaroundScore?: number | null | undefined;
  leaderRatio?: number | null | undefined;
  leaderCount?: number | null | undefined;
}) {
  const r5 = numberValue(return5d);
  const r1 = numberValue(return1m);
  const r3 = numberValue(return3m);
  const r6 = numberValue(return6m);
  const r12 = numberValue(return12m);
  const persistence = numberValue(persistenceScore);
  const turnaround = numberValue(industryTurnaroundScore);
  const leaders = numberValue(leaderCount);
  const breadth = numberValue(leaderRatio);
  const hasLeaderConfirmation = (leaders ?? 0) >= 3 || (breadth ?? 0) >= 20;
  const hasTurnaroundConfirmation = (turnaround ?? 0) >= 40;
  const hasRecoveryConfirmation = (persistence ?? 0) >= 1 || hasLeaderConfirmation;
  const hasShortWeakness = (r1 !== null && r1 < 0) || (r5 !== null && r5 < 0);

  if (r3 === null && r6 === null && r12 === null) {
    return { label: "판정 보류", tone: "mixed" as const };
  }
  if ((r3 ?? -1) > 0 && (r6 ?? -1) > 0 && (r12 ?? -1) > 0 && hasShortWeakness) {
    return { label: "과열 후 둔화", tone: "mixed" as const };
  }
  if ((r3 ?? -1) > 0 && (r6 ?? -1) > 0 && (r12 ?? -1) > 0) {
    return { label: "상승 추세", tone: "positive" as const };
  }
  if ((r3 ?? -1) > 0 && ((r6 ?? 0) <= 0) && ((r12 ?? 0) <= 0) && (hasTurnaroundConfirmation || hasLeaderConfirmation)) {
    return { label: "전환 초입", tone: "watch" as const };
  }
  if ((r3 ?? 0) <= 0 && ((r6 ?? 0) <= 0) && ((r12 ?? 0) <= 18) && (r1 ?? 0) > 0 && (r5 ?? 0) > 0 && (hasTurnaroundConfirmation || hasLeaderConfirmation)) {
    return { label: "전환 초입", tone: "watch" as const };
  }
  if ((r3 ?? 0) < 0 && (r6 ?? -1) > 0 && (r12 ?? -1) > 0) {
    return { label: "과열 후 둔화", tone: "mixed" as const };
  }
  if ((r3 ?? 1) < 0 && (r6 ?? 1) < 0 && (r12 ?? 1) < 0) {
    return { label: "약세 지속", tone: "weak" as const };
  }
  if ((r3 ?? -1) > 0 && (r6 ?? -1) > 0 && ((r12 ?? 0) <= 0) && hasRecoveryConfirmation) {
    return { label: "회복 진행", tone: "positive" as const };
  }
  return { label: "혼조 구간", tone: "mixed" as const };
}

function trendProfile(value: string): (typeof industryStateProfiles)[IndustryTrendLabel] {
  return industryStateProfiles[value as IndustryTrendLabel] || industryStateProfiles["혼조 구간"];
}

export function IndustryStateVisual({ label, row }: { label: string; row?: IndustryHelperRow | null }) {
  const profile = trendProfile(label);
  const horizonMetrics = buildHorizonPerformance(row, profile);
  const longTermLabel = describeStrength(
    row ? [row.excessReturn12m, row.excessReturn6m, row.excessReturn3m] : [profile.exampleReturns[2], profile.exampleReturns[1], profile.exampleReturns[0]],
    "강세",
    "약세",
    "혼조",
  );
  const shortTermLabel = row
    ? describeStrength([row.excessReturn1m, row.excessReturn5d], "개선", "약화", "혼조")
    : "확인";
  const sourceLabel = row ? "실제 스냅샷" : "설명용 예시";
  const sourceDetail = row ? `${row.industry} 기준` : `${profile.title} 예시`;

  return (
    <div className={`industry-state-visual ${profile.className}`} aria-label={`${profile.title} 흐름 그림`}>
      <div className="industry-state-source" aria-label="그래프 기준">
        <strong>{sourceLabel}</strong>
        <span>{sourceDetail}</span>
      </div>
      {/* legacy source guard tokens kept intentionally: industry-state-readout / 중장기 체력 / 최근 온도 */}
      <p className="industry-return-note">
        <strong>상대 흐름</strong>
        <span>산업군 내 종목 평균 수익률 - 전체 후보 평균 수익률(%p). 플러스는 같은 기간 전체 후보보다 앞섰다는 뜻입니다.</span>
      </p>
      <IndustryReturnFlowChart metrics={horizonMetrics} title={row ? `${row.industry} ${profile.title}` : profile.title} />
      <div className="industry-state-caption">
        <strong>{profile.title}</strong>
        <span>{profile.summary}</span>
      </div>
    </div>
  );
}

export function buildIndustryRows(board: PublicLongTermBoard, taxonomy: PublicLongTermTaxonomy, officialIndustryComparison = false) {
  const taxonomyByGroupKey = new Map(
    (taxonomy.industries || []).map((item) => [normalizeIndustryGroupKey(item.group_key || item.industry), item] as const),
  );
  const rowsByGroupKey = new Map<string, IndustryHelperRow>();
  const universeBaseline = {
    return5d: roundValue(average((board.candidates || []).map((candidate) => candidate.return_5d_pct))),
    return1m: roundValue(average((board.candidates || []).map((candidate) => candidate.return_1m_pct))),
    return3m: roundValue(average((board.candidates || []).map((candidate) => candidate.return_3m_pct))),
    return6m: roundValue(average((board.candidates || []).map((candidate) => candidate.return_6m_pct))),
    return12m: roundValue(average((board.candidates || []).map((candidate) => candidate.return_12m_pct))),
  };

  (board.candidates || []).forEach((candidate) => {
    const groupKey = normalizeIndustryGroupKey(candidate.group_key || candidate.industry);
    const current =
      rowsByGroupKey.get(groupKey) || {
        groupKey,
        industry: formatPublicIndustryLabel(groupKey),
        candidateCount: 0,
        rawIndustries: [],
        rawSubIndustries: [],
        industryTurnaroundScore: null,
        industryReturn5d: null,
        industryReturn1m: null,
        industryReturn3m: null,
        industryReturn6m: null,
        industryReturn12m: null,
        baselineReturn5d: null,
        baselineReturn1m: null,
        baselineReturn3m: null,
        baselineReturn6m: null,
        baselineReturn12m: null,
        excessReturn5d: null,
        excessReturn1m: null,
        excessReturn3m: null,
        excessReturn6m: null,
        excessReturn12m: null,
        persistenceScore: null,
        persistenceLabel: EMPTY_PERSISTENCE,
        leaderRatio: null,
        leaderCount: null,
        trendLabel: "데이터 보류",
        trendTone: "mixed",
        samples: [],
      };
    current.candidateCount += 1;
    current.samples.push(candidate);
    current.rawIndustries = uniqueNonEmpty([...current.rawIndustries, candidate.industry]);
    current.rawSubIndustries = uniqueNonEmpty([...current.rawSubIndustries, candidate.sub_industry, candidate.recommendation_group]);
    rowsByGroupKey.set(groupKey, current);
  });

  for (const [groupKey, row] of rowsByGroupKey) {
    const taxonomyRow = taxonomyByGroupKey.get(groupKey);
    const computedLeaderCount = row.samples.filter((candidate) => (candidate.stock_recovery_score ?? 0) >= 60).length;
    row.industry = formatPublicIndustryLabel(taxonomyRow?.industry || groupKey);
    row.industryTurnaroundScore = roundValue(average(row.samples.map((candidate) => candidate.industry_turnaround_score)));
    row.baselineReturn5d = roundValue(numberValue(taxonomyRow?.baseline_return_5d_pct) ?? universeBaseline.return5d);
    row.baselineReturn1m = roundValue(numberValue(taxonomyRow?.baseline_return_1m_pct) ?? universeBaseline.return1m);
    row.baselineReturn3m = roundValue(numberValue(taxonomyRow?.baseline_return_3m_pct) ?? universeBaseline.return3m);
    row.baselineReturn6m = roundValue(numberValue(taxonomyRow?.baseline_return_6m_pct) ?? universeBaseline.return6m);
    row.baselineReturn12m = roundValue(numberValue(taxonomyRow?.baseline_return_12m_pct) ?? universeBaseline.return12m);
    row.industryReturn5d = roundValue(numberValue(taxonomyRow?.avg_return_5d_pct) ?? average(row.samples.map((candidate) => candidate.return_5d_pct)) ?? addReturns(row.baselineReturn5d, taxonomyRow?.excess_return_5d_pct));
    row.industryReturn1m = roundValue(numberValue(taxonomyRow?.avg_return_1m_pct) ?? average(row.samples.map((candidate) => candidate.return_1m_pct)) ?? addReturns(row.baselineReturn1m, taxonomyRow?.excess_return_1m_pct));
    row.industryReturn3m = roundValue(numberValue(taxonomyRow?.avg_return_3m_pct) ?? average(row.samples.map((candidate) => candidate.return_3m_pct)) ?? addReturns(row.baselineReturn3m, taxonomyRow?.excess_return_3m_pct));
    row.industryReturn6m = roundValue(numberValue(taxonomyRow?.avg_return_6m_pct) ?? average(row.samples.map((candidate) => candidate.return_6m_pct)) ?? addReturns(row.baselineReturn6m, taxonomyRow?.excess_return_6m_pct));
    row.industryReturn12m = roundValue(numberValue(taxonomyRow?.avg_return_12m_pct) ?? average(row.samples.map((candidate) => candidate.return_12m_pct)) ?? addReturns(row.baselineReturn12m, taxonomyRow?.excess_return_12m_pct));
    row.excessReturn5d = roundValue(numberValue(taxonomyRow?.excess_return_5d_pct) ?? diffReturns(row.industryReturn5d, row.baselineReturn5d) ?? average(row.samples.map((candidate) => candidate.industry_excess_return_5d_pct)));
    row.excessReturn1m = roundValue(numberValue(taxonomyRow?.excess_return_1m_pct) ?? diffReturns(row.industryReturn1m, row.baselineReturn1m) ?? average(row.samples.map((candidate) => candidate.industry_excess_return_1m_pct)));
    row.excessReturn3m = roundValue(numberValue(taxonomyRow?.excess_return_3m_pct) ?? diffReturns(row.industryReturn3m, row.baselineReturn3m) ?? average(row.samples.map((candidate) => candidate.industry_excess_return_3m_pct)));
    row.excessReturn6m = roundValue(numberValue(taxonomyRow?.excess_return_6m_pct) ?? diffReturns(row.industryReturn6m, row.baselineReturn6m) ?? average(row.samples.map((candidate) => candidate.industry_excess_return_6m_pct)));
    row.excessReturn12m = roundValue(numberValue(taxonomyRow?.excess_return_12m_pct) ?? diffReturns(row.industryReturn12m, row.baselineReturn12m) ?? average(row.samples.map((candidate) => candidate.industry_excess_return_12m_pct)));
    row.rawIndustries = uniqueNonEmpty([...(taxonomyRow?.raw_industries || []), ...row.rawIndustries]);
    row.rawSubIndustries = uniqueNonEmpty([...(taxonomyRow?.raw_sub_industries || []), ...(taxonomyRow?.sub_industries || []), ...row.rawSubIndustries]);
    const persistence = buildPersistenceProfile(row.excessReturn3m, row.excessReturn6m, row.excessReturn12m);
    row.persistenceScore = numberValue(taxonomyRow?.persistence_3m_score) ?? persistence.score;
    row.persistenceLabel = taxonomyRow?.persistence_3m_label || persistence.label;
    row.leaderCount = numberValue(taxonomyRow?.leader_count) ?? computedLeaderCount;
    row.leaderRatio = numberValue(taxonomyRow?.leader_ratio) ?? roundValue(row.candidateCount ? (computedLeaderCount / row.candidateCount) * 100 : null);
    const trend = buildTrendState({
      return5d: row.excessReturn5d,
      return1m: row.excessReturn1m,
      return3m: row.excessReturn3m,
      return6m: row.excessReturn6m,
      return12m: row.excessReturn12m,
      persistenceScore: row.persistenceScore,
      industryTurnaroundScore: row.industryTurnaroundScore,
      leaderRatio: row.leaderRatio,
      leaderCount: row.leaderCount,
    });
    row.trendLabel = trend.label;
    row.trendTone = trend.tone;
    if (officialIndustryComparison && groupKey === "other") {
      row.industryReturn5d = row.industryReturn1m = row.industryReturn3m = row.industryReturn6m = row.industryReturn12m = null;
      row.excessReturn5d = row.excessReturn1m = row.excessReturn3m = row.excessReturn6m = row.excessReturn12m = null;
      row.persistenceScore = row.leaderCount = row.leaderRatio = null;
      row.persistenceLabel = "데이터 부족";
      row.trendLabel = "데이터 보류";
      row.trendTone = "mixed";
    }
  }

  for (const taxonomyRow of taxonomy.industries || []) {
    const groupKey = normalizeIndustryGroupKey(taxonomyRow.group_key || taxonomyRow.industry);
    if (rowsByGroupKey.has(groupKey)) continue;
    const baselineReturn5d = numberValue(taxonomyRow.baseline_return_5d_pct);
    const baselineReturn1m = numberValue(taxonomyRow.baseline_return_1m_pct);
    const baselineReturn3m = numberValue(taxonomyRow.baseline_return_3m_pct);
    const baselineReturn6m = numberValue(taxonomyRow.baseline_return_6m_pct);
    const baselineReturn12m = numberValue(taxonomyRow.baseline_return_12m_pct);
    const persistence = buildPersistenceProfile(
      taxonomyRow.excess_return_3m_pct,
      taxonomyRow.excess_return_6m_pct,
      taxonomyRow.excess_return_12m_pct,
    );
    const persistenceScore = numberValue(taxonomyRow.persistence_3m_score) ?? persistence.score;
    const trend = buildTrendState({
      return5d: taxonomyRow.excess_return_5d_pct,
      return1m: taxonomyRow.excess_return_1m_pct,
      return3m: taxonomyRow.excess_return_3m_pct,
      return6m: taxonomyRow.excess_return_6m_pct,
      return12m: taxonomyRow.excess_return_12m_pct,
      persistenceScore,
      industryTurnaroundScore: taxonomyRow.industry_turnaround_score,
      leaderRatio: taxonomyRow.leader_ratio,
      leaderCount: taxonomyRow.leader_count,
    });
    rowsByGroupKey.set(groupKey, {
      groupKey,
      industry: formatPublicIndustryLabel(taxonomyRow.industry || groupKey),
      candidateCount: Number(taxonomyRow.candidate_count ?? 0),
      rawIndustries: uniqueNonEmpty(taxonomyRow.raw_industries || []),
      rawSubIndustries: uniqueNonEmpty([...(taxonomyRow.raw_sub_industries || []), ...(taxonomyRow.sub_industries || [])]),
      industryTurnaroundScore: numberValue(taxonomyRow.industry_turnaround_score),
      industryReturn5d: numberValue(taxonomyRow.avg_return_5d_pct) ?? addReturns(baselineReturn5d, taxonomyRow.excess_return_5d_pct),
      industryReturn1m: numberValue(taxonomyRow.avg_return_1m_pct) ?? addReturns(baselineReturn1m, taxonomyRow.excess_return_1m_pct),
      industryReturn3m: numberValue(taxonomyRow.avg_return_3m_pct) ?? addReturns(baselineReturn3m, taxonomyRow.excess_return_3m_pct),
      industryReturn6m: numberValue(taxonomyRow.avg_return_6m_pct) ?? addReturns(baselineReturn6m, taxonomyRow.excess_return_6m_pct),
      industryReturn12m: numberValue(taxonomyRow.avg_return_12m_pct) ?? addReturns(baselineReturn12m, taxonomyRow.excess_return_12m_pct),
      baselineReturn5d,
      baselineReturn1m,
      baselineReturn3m,
      baselineReturn6m,
      baselineReturn12m,
      excessReturn5d: numberValue(taxonomyRow.excess_return_5d_pct) ?? diffReturns(taxonomyRow.avg_return_5d_pct, taxonomyRow.baseline_return_5d_pct),
      excessReturn1m: numberValue(taxonomyRow.excess_return_1m_pct) ?? diffReturns(taxonomyRow.avg_return_1m_pct, taxonomyRow.baseline_return_1m_pct),
      excessReturn3m: numberValue(taxonomyRow.excess_return_3m_pct) ?? diffReturns(taxonomyRow.avg_return_3m_pct, taxonomyRow.baseline_return_3m_pct),
      excessReturn6m: numberValue(taxonomyRow.excess_return_6m_pct) ?? diffReturns(taxonomyRow.avg_return_6m_pct, taxonomyRow.baseline_return_6m_pct),
      excessReturn12m: numberValue(taxonomyRow.excess_return_12m_pct) ?? diffReturns(taxonomyRow.avg_return_12m_pct, taxonomyRow.baseline_return_12m_pct),
      persistenceScore,
      persistenceLabel: taxonomyRow.persistence_3m_label || persistence.label,
      leaderRatio: numberValue(taxonomyRow.leader_ratio),
      leaderCount: numberValue(taxonomyRow.leader_count),
      trendLabel: trend.label,
      trendTone: trend.tone,
      samples: [],
    });
  }

  return [...rowsByGroupKey.values()].sort(compareRows);
}

export function LongTermIndustryExplorer({
  board,
  taxonomy,
  scannerRows: _scannerRows = [],
  scannerSnapshotAt: _scannerSnapshotAt = null,
  candidateHrefBuilder: _candidateHrefBuilder,
  selectedIndustry,
  onSelectIndustry,
  autoSelectFirst = true,
  publicMobileView = false,
  officialIndustryComparison = false,
}: {
  board: Partial<PublicLongTermBoard> | null | undefined;
  taxonomy?: Partial<PublicLongTermTaxonomy> | null | undefined;
  scannerRows?: PublicSignalRow[];
  scannerSnapshotAt?: string | null;
  candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string;
  selectedIndustry?: string | null;
  onSelectIndustry?: (industry: string | null) => void;
  autoSelectFirst?: boolean;
  publicMobileView?: boolean;
  officialIndustryComparison?: boolean;
}) {
  const [trendFilter, setTrendFilter] = useState<IndustryTrendLabel | null>(null);
  const [mobileTrendFilter, setMobileTrendFilter] = useState<MobileIndustryFilterLabel | null>(null);
  const resizable = useResizableTableColumns(INDUSTRY_TABLE_COLUMNS);
  const normalizedBoard = normalizePublicLongTermBoard(board);
  if (officialIndustryComparison) normalizedBoard.candidates?.forEach(candidate => { candidate.industry_turnaround_score = null; });
  const normalizedTaxonomy = normalizePublicLongTermTaxonomy(taxonomy);
  const allRows = buildIndustryRows(normalizedBoard, normalizedTaxonomy, officialIndustryComparison);
  const availableTrendFilters = INDUSTRY_TREND_FILTER_ORDER;
  const trendCounts = new Map(availableTrendFilters.map((label) => [label, 0]));
  allRows.forEach((row) => {
    if (!row.samples.length) return;
    if (!availableTrendFilters.includes(row.trendLabel as IndustryTrendLabel)) return;
    trendCounts.set(row.trendLabel as IndustryTrendLabel, (trendCounts.get(row.trendLabel as IndustryTrendLabel) || 0) + 1);
  });
  const selectedIndustryRow = selectedIndustry ? allRows.find((row) => row.groupKey === selectedIndustry) : null;
  const selectedIndustryTrendFilter =
    selectedIndustryRow && availableTrendFilters.includes(selectedIndustryRow.trendLabel as IndustryTrendLabel)
      ? (selectedIndustryRow.trendLabel as IndustryTrendLabel)
      : null;
  const firstPopulatedTrendFilter = availableTrendFilters.find((label) => (trendCounts.get(label) || 0) > 0) || "상승 추세";
  const requestedTrendFilter =
    trendFilter && availableTrendFilters.includes(trendFilter)
      ? trendFilter
      : selectedIndustryTrendFilter || firstPopulatedTrendFilter;
  const activeTrendFilter =
    trendFilter && availableTrendFilters.includes(trendFilter)
      ? requestedTrendFilter
      : selectedIndustryTrendFilter || firstPopulatedTrendFilter;
  const rows = allRows.filter((row) => row.trendLabel === activeTrendFilter && row.samples.length > 0);
  const activeMobileTrendFilter = MOBILE_INDUSTRY_FILTERS.some((filter) => filter.label === mobileTrendFilter)
    ? mobileTrendFilter
    : null;
  const mobileRows = allRows.filter((row) => (
    row.samples.length > 0
    && MOBILE_INDUSTRY_FILTERS.find((filter) => filter.label === activeMobileTrendFilter)?.states.includes(row.trendLabel as never)
  ));
  const mobileOverviewRows = allRows.filter((row) => row.samples.length > 0);
  const mobileResultRows = activeMobileTrendFilter ? mobileRows : mobileOverviewRows;
  const [mobilePageIndex, setMobilePageIndex] = useState(0);
  const mobilePageCount = Math.ceil(mobileResultRows.length / INDUSTRY_ROW_PAGE_SIZE);
  const safeMobilePage = Math.max(0, Math.min(mobilePageIndex, mobilePageCount - 1));
  const visibleMobileRows = mobileResultRows.slice(safeMobilePage * INDUSTRY_ROW_PAGE_SIZE, (safeMobilePage + 1) * INDUSTRY_ROW_PAGE_SIZE);
  const [industryPageIndex, setIndustryPageIndex] = useState(0);
  const activeSelectedIndustryRow = selectedIndustry ? rows.find((row) => row.groupKey === selectedIndustry) : null;
  const effectiveSelectedIndustryRow = activeSelectedIndustryRow || (autoSelectFirst ? rows[0] : null) || null;
  const effectiveSelectedIndustry = effectiveSelectedIndustryRow?.groupKey || null;
  const industryPages = chunkItems(rows, INDUSTRY_ROW_PAGE_SIZE);
  const selectedRowIndex = selectedIndustry ? rows.findIndex((row) => row.groupKey === selectedIndustry) : -1;
  const selectedRowPageIndex = selectedRowIndex >= 0 ? Math.floor(selectedRowIndex / INDUSTRY_ROW_PAGE_SIZE) : -1;
  const visibleRows = industryPages[industryPageIndex] || [];

  useEffect(() => {
    setIndustryPageIndex(0);
  }, [activeTrendFilter]);

  useEffect(() => {
    if (selectedRowPageIndex < 0) return;
    setIndustryPageIndex((prev) => (prev === selectedRowPageIndex ? prev : selectedRowPageIndex));
  }, [selectedRowPageIndex]);

  useEffect(() => {
    setIndustryPageIndex((prev) => Math.min(prev, Math.max(industryPages.length - 1, 0)));
  }, [industryPages.length]);

  useEffect(() => {
    if (!autoSelectFirst) return;
    if (!onSelectIndustry || !effectiveSelectedIndustry) return;
    if (selectedIndustry === effectiveSelectedIndustry) return;
    onSelectIndustry(effectiveSelectedIndustry);
  }, [autoSelectFirst, effectiveSelectedIndustry, onSelectIndustry, selectedIndustry]);

  const renderIndustryHeader = (key: string, label: string) => {
    const spec = INDUSTRY_TABLE_COLUMNS.find((column) => column.key === key);
    return (
      <ResizableTableHeader
        columnKey={key}
        label={label}
        help={INDUSTRY_TABLE_HELP[key]}
        className={key === "turnaround" || key.startsWith("return") || key === "leaderRatio" || key === "leaderCount" ? "is-numeric" : undefined}
        width={resizable.widthFor(key)}
        minWidth={spec?.minWidth}
        maxWidth={spec?.maxWidth}
        onResizeStart={(event) => resizable.startResize(key, event)}
        onResizeKeyDown={(event) => resizable.handleResizeKeyDown(key, event)}
        onResetWidth={() => resizable.resetWidth(key)}
      />
    );
  };

  const renderMobileRows = () =>
    visibleRows.map((row) => {
      const isSelected = effectiveSelectedIndustry === row.groupKey;
      const rowStateClass = isSelected ? " is-active" : "";
      return (
        <button
          key={row.groupKey}
          type="button"
          className={`industry-helper-row${rowStateClass}`}
          onClick={() => onSelectIndustry?.(row.groupKey)}
        >
          <span className="industry-helper-row-main">
            <span className="industry-helper-copy">
              <strong>{row.industry}</strong>
              <small>{`${formatInteger(row.candidateCount)}개 종목`}</small>
            </span>
            <span className="industry-turnaround-summary">
              <b>{formatNumber(row.industryTurnaroundScore, 1)}</b>
              <small>산업 전환</small>
            </span>
            <span className={`industry-helper-trend is-${row.trendTone}`}>
              <strong>{row.trendLabel}</strong>
              <small>흐름 구간</small>
            </span>
          </span>
          <span className="industry-helper-row-meta">
            <span className="industry-mini-horizons">
              {formatLabeledPercent("12M", row.excessReturn12m) ? <small>{formatLabeledPercent("12M", row.excessReturn12m)}</small> : null}
              {formatLabeledPercent("6M", row.excessReturn6m) ? <small>{formatLabeledPercent("6M", row.excessReturn6m)}</small> : null}
              {formatLabeledPercent("3M", row.excessReturn3m) ? <small>{formatLabeledPercent("3M", row.excessReturn3m)}</small> : null}
              {formatLabeledPercent("1M", row.excessReturn1m) ? <small>{formatLabeledPercent("1M", row.excessReturn1m)}</small> : null}
              {formatLabeledPercent("5D", row.excessReturn5d) ? <small>{formatLabeledPercent("5D", row.excessReturn5d)}</small> : null}
            </span>
            <span className="industry-helper-proof">
              {row.persistenceLabel ? <small>{`최근 지속성 ${row.persistenceLabel}`}</small> : null}
              {formatLabeledPercent("선두 비율", row.leaderRatio) ? <small>{formatLabeledPercent("선두 비율", row.leaderRatio)}</small> : null}
              {numberValue(row.leaderCount) !== null ? <small>{`선두 종목 ${formatInteger(row.leaderCount)}`}</small> : null}
            </span>
          </span>
          <span className="industry-helper-action">{isSelected ? "선택됨" : "보기"}</span>
          <span className="industry-helper-row-compact">
            {numberValue(row.industryTurnaroundScore) !== null ? <small>{`산업 전환 ${formatNumber(row.industryTurnaroundScore, 1)}`}</small> : null}
            {formatLabeledPercent("선두 비율", row.leaderRatio) ? <small>{formatLabeledPercent("선두 비율", row.leaderRatio)}</small> : null}
            {row.persistenceLabel ? <small>{`지속성 ${row.persistenceLabel}`}</small> : null}
          </span>
        </button>
      );
    });

  const renderTargetMobileIndustryRows = () => visibleMobileRows.map((row) => {
    const isSelected = effectiveSelectedIndustry === row.groupKey;
    return (
      <button
        key={`target-mobile-${row.groupKey}`}
        type="button"
        className={`longterm-mobile-industry-row${isSelected ? " is-selected" : ""}`}
        aria-pressed={isSelected}
        onClick={() => onSelectIndustry?.(row.groupKey)}
      >
        <span className="longterm-mobile-industry-name"><strong>{row.industry}</strong></span>
        <span className={`longterm-mobile-industry-state is-${row.trendTone}`}>{mobileIndustryFilterForState(row.trendLabel)}</span>
        <IndustryMobileBars row={row} compact />
        {renderMobileIndustryReturn(row)}
        <span className="longterm-mobile-industry-arrow" aria-hidden="true">›</span>
      </button>
    );
  });

  return (
    <section className="shared-industry-explorer">
      <Panel title="산업군 분석">
        {publicMobileView ? <div className="longterm-mobile-industry-view">
          <label className="longterm-mobile-industry-filter">흐름
            <select aria-label="산업군 흐름 필터" value={activeMobileTrendFilter || ""} onChange={(event) => {
              const filter = MOBILE_INDUSTRY_FILTERS.find(item => item.label === event.target.value);
              setMobileTrendFilter(filter?.label ?? null);
              setMobilePageIndex(0);
              setIndustryPageIndex(0);
            }}>
              <option value="">전체</option>
              {MOBILE_INDUSTRY_FILTERS.map(filter => <option key={filter.label} value={filter.label}>{filter.label}</option>)}
            </select>
          </label>
          <div className="longterm-mobile-industry-list" role="group" aria-label="산업군 선택 목록">
            {renderTargetMobileIndustryRows()}
          </div>
          {!visibleMobileRows.length ? <p className="longterm-mobile-industry-empty">현재 흐름에 해당하는 산업군이 없습니다.</p> : null}
          <PublicPagination pageIndex={safeMobilePage} pageCount={mobilePageCount} onSelect={setMobilePageIndex} label="산업군 목록 목차" />
        </div> : null}
        <div className="industry-trend-tabs" role="tablist" aria-label="산업군 추세 필터">
          {availableTrendFilters.map((label) => (
            <button
              key={label}
              type="button"
              role="tab"
              aria-selected={activeTrendFilter === label}
              className={activeTrendFilter === label ? "is-active" : ""}
              onClick={() => {
                setTrendFilter(label);
                setIndustryPageIndex(0);
              }}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="industry-helper-grid industry-selection-grid">
          {rows.length ? (
            <div className="table-shell industry-selection-shell">
              <table className="data-table industry-selection-table is-resizable-data-table" style={resizable.tableStyle}>
                <colgroup>
                  {INDUSTRY_TABLE_COLUMNS.map((column) => <col key={column.key} style={{ width: resizable.widthFor(column.key) }} />)}
                </colgroup>
                <thead>
                  <tr>
                    {renderIndustryHeader("industry", "산업군")}
                    {renderIndustryHeader("state", "상태")}
                    {renderIndustryHeader("turnaround", "산업 전환")}
                    {renderIndustryHeader("return12m", "12M")}
                    {renderIndustryHeader("return6m", "6M")}
                    {renderIndustryHeader("return3m", "3M")}
                    {renderIndustryHeader("return1m", "1M")}
                    {renderIndustryHeader("return5d", "5D")}
                    {renderIndustryHeader("persistence", "최근 지속성")}
                    {renderIndustryHeader("leaderRatio", "선두 비율")}
                    {renderIndustryHeader("leaderCount", "선두 종목 수")}
                    {renderIndustryHeader("action", "보기")}
                  </tr>
                </thead>
                <tbody>
                  {visibleRows.map((row) => {
                    const isSelected = effectiveSelectedIndustry === row.groupKey;
                    return (
                      <tr key={row.groupKey} className={isSelected ? "is-selected" : undefined}>
                        <td data-label="산업군">
                          <div className="industry-selection-name">
                            <strong>{row.industry}</strong>
                            <small>{`${formatInteger(row.candidateCount)}개 종목`}</small>
                          </div>
                        </td>
                        <td data-label="상태">
                          <span className={`industry-selection-state is-${row.trendTone}`}>{row.trendLabel}</span>
                        </td>
                        <td data-label="산업 전환">{numberValue(row.industryTurnaroundScore) !== null ? formatNumber(row.industryTurnaroundScore, 1) : null}</td>
                        <td data-label="12M">{formatPercent(row.excessReturn12m)}</td>
                        <td data-label="6M">{formatPercent(row.excessReturn6m)}</td>
                        <td data-label="3M">{formatPercent(row.excessReturn3m)}</td>
                        <td data-label="1M">{formatPercent(row.excessReturn1m)}</td>
                        <td data-label="5D">{formatPercent(row.excessReturn5d)}</td>
                        <td data-label="최근 지속성">{row.persistenceLabel || null}</td>
                        <td data-label="선두 비율">{formatPercent(row.leaderRatio)}</td>
                        <td data-label="선두 종목 수">{numberValue(row.leaderCount) !== null ? formatInteger(row.leaderCount) : null}</td>
                        <td data-label="보기">
                          <button
                            type="button"
                            className="industry-helper-action industry-selection-action"
                            aria-label={`${row.industry} 산업 보기`}
                            onClick={() => onSelectIndustry?.(row.groupKey)}
                          >
                            {isSelected ? "선택됨" : "보기"}
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <div className="industry-helper-list">{renderMobileRows()}</div>
              <PublicPagination pageIndex={industryPageIndex} pageCount={industryPages.length}
                onSelect={setIndustryPageIndex} label="산업군 목록 목차" />
            </div>
          ) : (
            <div className="industry-empty">{`${activeTrendFilter} 산업 데이터가 아직 없습니다.`}</div>
          )}
        </div>
      </Panel>
    </section>
  );
}
