import type { ChartAnnotationAnchor } from "./chartAnnotations";

export type ChartMeasurement = {
  id: string;
  type: "measure";
  start: ChartAnnotationAnchor;
  end: ChartAnnotationAnchor;
};

const dateKey = (value: string) => value.slice(0, 10).replace(/-/g, "");
function dateNumber(value: string) {
  const key = dateKey(value);
  if (!/^\d{8}$/.test(key)) return NaN;
  const date = new Date(`${key.slice(0, 4)}-${key.slice(4, 6)}-${key.slice(6)}T00:00:00Z`);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10).replace(/-/g, "") === key ? date.getTime() : NaN;
}

/** Selection order determines the return; elapsed bars/days are non-negative. */
export function measureChartRange(
  start: ChartAnnotationAnchor,
  end: ChartAnnotationAnchor,
  candles: readonly { date: string; complete?: boolean }[],
) {
  if (![start.price, end.price].every(value => Number.isFinite(value) && value > 0)) return null;
  const from = candles.findIndex(bar => dateKey(bar.date) === dateKey(start.date));
  const to = candles.findIndex(bar => dateKey(bar.date) === dateKey(end.date));
  const days = Math.abs(dateNumber(end.date) - dateNumber(start.date)) / 86400000;
  if (from < 0 || to < 0 || !Number.isFinite(days)) return null;
  const priceChange = end.price - start.price;
  return {
    priceChange,
    percentChange: priceChange / start.price * 100,
    barIntervals: Math.abs(to - from),
    calendarDays: days,
    includesIncomplete: candles.slice(Math.min(from, to), Math.max(from, to) + 1).some(bar => bar.complete === false),
  };
}
