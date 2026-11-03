import type { PublicStockChart } from "@shared/types/publicStocks";
import { aggregateChart, type ChartInterval } from "@shared/components/chartTimeframe";
import { analyzeClassicPatterns, candleDateKey, type PatternAnalysis } from "./classicPatterns";
import { computeChartComparison } from "./comparisonScoring";
import { comparisonAnalysis } from "./comparisonPresentation";

/** At least this many daily closes must precede a past-date view. */
export const AS_OF_MIN_BARS = 20;

type Calendar = Parameters<typeof aggregateChart>[2];
const complete = (chart: PublicStockChart | null | undefined) => (chart?.candles ?? []).filter(bar => typeof bar.close === "number" && Number.isFinite(bar.close));

/**
 * Every price, indicator and period bar is rebuilt only from sessions closed on
 * or before the selected date. Values observed later (current foreign average,
 * current box levels) are removed rather than shown on an earlier chart.
 */
export function chartUntil<T extends PublicStockChart>(chart: T | null | undefined, date: string | null | undefined): T | null | undefined {
  if (!chart || !date) return chart;
  const cutoff = candleDateKey(date);
  const within = <B extends { date: string }>(bars?: B[]) => bars?.filter(bar => candleDateKey(bar.date) <= cutoff);
  return { ...chart, candles: within(chart.candles), indicator_history: within(chart.indicator_history),
    foreign_avg: undefined, foreign_avg_source: undefined, box_upper: undefined, box_lower: undefined };
}

/** Daily closes that may start a past-date view; the latest close is the normal view. */
export function canViewUntil(chart: PublicStockChart | null | undefined, date: string) {
  const days = complete(chart).map(bar => candleDateKey(bar.date));
  const index = days.indexOf(candleDateKey(date));
  return index >= AS_OF_MIN_BARS - 1 && index < days.length - 1;
}

/** `count` bars of the viewed interval later. Returns null when that reaches the latest close. */
export function nextViewDate(chart: PublicStockChart | null | undefined, asOf: string, interval: ChartInterval, calendar?: Calendar, count = 1): string | null {
  const cutoff = candleDateKey(asOf);
  const days = complete(chart).map(bar => candleDateKey(bar.date));
  const bars = interval === "day" ? days : aggregateChart(chart || {}, interval, calendar).candles.map(bar => candleDateKey(bar.date));
  const start = bars.findIndex(date => date > cutoff);
  const next = start < 0 ? undefined : bars[Math.min(bars.length - 1, start + Math.max(1, Math.floor(count)) - 1)];
  return !next || next >= days[days.length - 1] ? null : next;
}

/** True when every dated anchor of a drawing is known on the viewed date. */
export function anchoredBy(value: unknown, asOf: string): boolean {
  const cutoff = candleDateKey(asOf);
  const visit = (node: unknown): boolean => {
    if (Array.isArray(node)) return node.every(visit);
    if (!node || typeof node !== "object") return true;
    return Object.entries(node).every(([key, item]) => key === "date" && typeof item === "string"
      ? !candleDateKey(item) || candleDateKey(item) <= cutoff : visit(item));
  };
  return visit(value);
}

/** Same detector/scorer as the published precompute, applied only to the earlier closes. */
export function analyzeAsOf(chart: PublicStockChart | null | undefined, comparison: boolean, lookback: number): PatternAnalysis {
  const candles = complete(chart);
  if (!comparison) return analyzeClassicPatterns(candles, lookback);
  const result = computeChartComparison(candles);
  return result.evidence.some(e => !e.geometry) ? { status: "invalid", reason: "비교 도형 자료 없음", bars: 0, asOf: result.asOf, matches: [] } : comparisonAnalysis(result);
}
