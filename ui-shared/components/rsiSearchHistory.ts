import { calculateChartIndicators, defaultIndicatorSettings } from "./chartIndicators.ts";
import type { PublicStockChart } from "../types/publicStocks";

/** The search export and chart use identical retained candles and Wilder seed. */
export function rsiSearchColumn(chart: Pick<PublicStockChart, "candles" | "indicator_history">, dates: string[], completed: string | null) {
  return indicatorSearchColumns(chart, dates, completed).rsi14;
}

/** Fixed public search settings share the chart seed, retained history and gaps. */
export function indicatorSearchColumns(chart: Pick<PublicStockChart, "candles" | "indicator_history">, dates: string[], completed: string | null) {
  const key = (date: string) => date.replace(/-/g, "").slice(0, 8);
  const candles = chart.candles ?? [];
  const bars = [...(chart.indicator_history ?? []).filter(bar => candles[0] && bar.date < candles[0].date), ...candles];
  const values = calculateChartIndicators(bars, defaultIndicatorSettings());
  const byDate = new Map([...values].map(([date, value]) => [key(date), value]));
  const column = (field: "rsi" | "macd" | "histogram" | "bbw") => dates.map(date => {
    const value = completed && key(date) <= key(completed) ? byDate.get(key(date))?.[field] : null;
    return value == null || !Number.isFinite(value) ? null : field === "rsi" ? Number(value.toFixed(2)) : value;
  });
  return { rsi14: column("rsi"), macd: column("macd"), macd_histogram: column("histogram"), bbw20: column("bbw") };
}
