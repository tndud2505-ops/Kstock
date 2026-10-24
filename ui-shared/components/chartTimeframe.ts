import type { PublicStockCandle, PublicStockChart } from "../types/publicStocks";

export type ChartInterval = "day" | "week" | "month";
export const INTERVAL_LABELS = { day: "일봉", week: "주봉", month: "월봉" };
type Calendar = { valid_from: string; valid_to: string; closed_dates: string[] };
export type PeriodCandle = PublicStockCandle & { periodStart: string; periodEnd: string; complete: boolean; partialStart: boolean };
const key = (date: Date) => date.toISOString().slice(0, 10).replace(/-/g, "");
const dateOf = (value: string) => new Date(`${value.slice(0, 4)}-${value.slice(4, 6)}-${value.slice(6, 8)}T00:00:00Z`);
const dateKey = (value: string) => value.slice(0, 10).replace(/-/g, "");
const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
export function periodBounds(value: string, interval: ChartInterval): [string, string] {
  const date = dateOf(dateKey(value)), end = new Date(date);
  if (interval === "week") {
    date.setUTCDate(date.getUTCDate() - (date.getUTCDay() + 6) % 7);
    end.setTime(date.getTime()); end.setUTCDate(end.getUTCDate() + 6);
  } else if (interval === "month") {
    date.setUTCDate(1); end.setUTCMonth(end.getUTCMonth() + 1, 0);
  }
  return [key(date), key(end)];
}
function finalSession(start: string, end: string, calendar?: Calendar | null) {
  if (!calendar || start < calendar.valid_from || end > calendar.valid_to) return null;
  const date = dateOf(end);
  while (key(date) >= start) {
    if (![0, 6].includes(date.getUTCDay()) && !calendar.closed_dates.includes(key(date))) return key(date);
    date.setUTCDate(date.getUTCDate() - 1);
  }
  return null;
}
/** Read-only presentation aggregation. Daily source values and trading inputs never change. */
export function aggregateChart(chart: PublicStockChart, interval: Exclude<ChartInterval, "day">, calendar?: Calendar | null): PublicStockChart & { candles: PeriodCandle[] } {
  const input = [...new Map([...(chart.indicator_history ?? []), ...(chart.candles ?? [])].map(bar => [dateKey(bar.date), bar])).values()]
    .sort((a, b) => dateKey(a.date).localeCompare(dateKey(b.date)));
  const groups = new Map<string, PublicStockCandle[]>();
  for (const bar of input) {
    const [start] = periodBounds(bar.date, interval);
    groups.set(start, [...(groups.get(start) ?? []), bar]);
  }
  const latest = input.length ? dateKey(input[input.length - 1].date) : "";
  const candles: PeriodCandle[] = [...groups].map(([start, bars], index) => {
    const end = periodBounds(start, interval)[1], last = bars[bars.length - 1];
    const all = (field: "open" | "high" | "low" | "close" | "volume") => bars.every(bar => finite(bar[field]));
    const final = finalSession(start, end, calendar);
    return {
      // Use the actual last observation, so all chart anchors refer to an observed date.
      date: dateKey(last.date), periodStart: start, periodEnd: end,
      complete: end < latest || Boolean(final && final <= latest && dateKey(last.date) >= final),
      // A retained history can begin halfway through a week/month. Never seed indicators with it.
      partialStart: index === 0 && dateKey(bars[0].date) > start,
      open: all("open") ? bars[0].open : null,
      high: all("high") ? Math.max(...bars.map(bar => bar.high!)) : null,
      low: all("low") ? Math.min(...bars.map(bar => bar.low!)) : null,
      close: all("close") ? last.close : null,
      volume: all("volume") ? bars.reduce((sum, bar) => sum + bar.volume!, 0) : null,
    };
  }).filter(bar => !bar.partialStart);
  for (let i = 0; i < candles.length; i++) for (const period of [5, 20, 60, 120] as const) {
    const window = candles.slice(Math.max(0, i - period + 1), i + 1);
    candles[i][`ma${period}`] = window.length === period && window.every(bar => finite(bar.close))
      ? window.reduce((sum, bar) => sum + bar.close!, 0) / period : null;
  }
  return { code: chart.code, name: chart.name, static_fallback: true, candles, indicator_history: [] };
}
export function dateInPeriod(candles: PublicStockCandle[], value: string) {
  const day = dateKey(value);
  return candles.find(bar => "periodStart" in bar && (bar as PeriodCandle).periodStart <= day && (bar as PeriodCandle).periodEnd >= day)?.date;
}
