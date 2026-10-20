import { calculateChartIndicators, defaultIndicatorSettings } from "./chartIndicators.ts";
import type { PublicStockChart } from "../types/publicStocks";

/** The search export and chart use identical retained candles and Wilder seed. */
export function rsiSearchColumn(chart: Pick<PublicStockChart, "candles" | "indicator_history">, dates: string[], completed: string | null) {
  const key = (date: string) => date.replace(/-/g, "").slice(0, 8);
  const candles = chart.candles ?? [];
  const bars = [...(chart.indicator_history ?? []).filter(bar => candles[0] && bar.date < candles[0].date), ...candles];
  const values = calculateChartIndicators(bars, defaultIndicatorSettings());
  const byDate = new Map([...values].map(([date, value]) => [key(date), value.rsi]));
  return dates.map(date => {
    const value = completed && key(date) <= completed ? byDate.get(key(date)) : null;
    return value == null || !Number.isFinite(value) ? null : Number(value.toFixed(2));
  });
}
