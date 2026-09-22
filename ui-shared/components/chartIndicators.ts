import type { PublicStockCandle } from "../types/publicStocks";

export type IndicatorKind = "volume" | "bb" | "rsi" | "macd" | "bbw";
export type OscillatorKind = Exclude<IndicatorKind, "bb" | "volume">;
export type IndicatorConfig = { added: boolean; visible: boolean; period: number; deviation: number; fast: number; slow: number; signal: number; color: string };
export type IndicatorSettings = Record<Exclude<IndicatorKind, "volume">, IndicatorConfig> & { volume: Pick<IndicatorConfig, "added" | "visible"> };
export type IndicatorValues = { upper: number | null; middle: number | null; lower: number | null; bbw: number | null; rsi: number | null; macd: number | null; signal: number | null; histogram: number | null };
export const INDICATOR_NAMES: Record<IndicatorKind, string> = { volume: "거래량", bb: "볼린저 밴드", rsi: "RSI", macd: "MACD", bbw: "밴드 폭(BBW)" };
export const INDICATOR_KINDS: IndicatorKind[] = ["volume", "bb", "rsi", "macd", "bbw"];
export const INDICATOR_STORAGE_KEY = "kstock.chart.indicators.v1";
export function defaultIndicatorSettings(): IndicatorSettings {
  const base = { added: false, visible: true, period: 20, deviation: 2, fast: 12, slow: 26, signal: 9 };
  return { volume: { added: true, visible: true }, bb: { ...base, color: "#6476ba" }, rsi: { ...base, period: 14, color: "#7c4bd1" }, macd: { ...base, color: "#286fd9" }, bbw: { ...base, color: "#16825f" } };
}
export function validIndicatorConfig(value: IndicatorConfig) {
  return Number.isInteger(value.period) && value.period >= 2 && value.period <= 200
    && Number.isFinite(value.deviation) && value.deviation >= 0.1 && value.deviation <= 5
    && Number.isInteger(value.fast) && value.fast >= 2 && value.fast < value.slow
    && Number.isInteger(value.slow) && value.slow <= 200
    && Number.isInteger(value.signal) && value.signal >= 1 && value.signal <= 100
    && /^#[0-9a-f]{6}$/i.test(value.color);
}
export function readIndicatorSettings(): IndicatorSettings {
  const result = defaultIndicatorSettings();
  try {
    const parsed = JSON.parse(window.localStorage.getItem(INDICATOR_STORAGE_KEY) || "null");
    for (const key of INDICATOR_KINDS) {
      const item = parsed?.[key];
      if (!item || typeof item.added !== "boolean" || typeof item.visible !== "boolean") continue;
      if (key === "volume") result.volume = { added: item.added, visible: item.visible };
      else if (validIndicatorConfig(item)) result[key] = item;
    }
  } catch { /* Storage is optional for chart display. */ }
  return result;
}

function ema(period: number) {
  let seed: number[] = [], average: number | null = null;
  return (value: number | null): number | null => {
    if (value === null) { seed = []; average = null; return null; }
    if (average === null) {
      seed.push(value);
      if (seed.length < period) return null;
      average = seed.reduce((sum, item) => sum + item, 0) / period;
      seed = [];
    } else average += (2 / (period + 1)) * (value - average);
    return average;
  };
}
function bollinger(closes: number[], config: IndicatorConfig) {
  if (closes.length < config.period) return null;
  const window = closes.slice(-config.period);
  const middle = window.reduce((sum, value) => sum + value, 0) / window.length;
  const deviation = Math.sqrt(window.reduce((sum, value) => sum + (value - middle) ** 2, 0) / window.length) * config.deviation;
  return { middle, upper: middle + deviation, lower: middle - deviation, width: middle === 0 ? null : 2 * deviation / middle * 100 };
}

/** Calculate on retained history, before viewport slicing. Gaps restart warmup. */
export function calculateChartIndicators(candles: PublicStockCandle[], settings: IndicatorSettings): Map<string, IndicatorValues> {
  const result = new Map<string, IndicatorValues>();
  const fast = ema(settings.macd.fast), slow = ema(settings.macd.slow), signal = ema(settings.macd.signal);
  let closes: number[] = [], previous: number | null = null;
  let gains = 0, losses = 0, changes = 0, avgGain: number | null = null, avgLoss: number | null = null;
  for (const candle of candles) {
    const close = typeof candle.close === "number" && Number.isFinite(candle.close) && candle.close > 0 ? candle.close : null;
    const values: IndicatorValues = { upper: null, middle: null, lower: null, bbw: null, rsi: null, macd: null, signal: null, histogram: null };
    const fastValue = fast(close), slowValue = slow(close);
    values.macd = fastValue === null || slowValue === null ? null : fastValue - slowValue;
    values.signal = signal(values.macd);
    values.histogram = values.macd === null || values.signal === null ? null : values.macd - values.signal;
    if (close === null) {
      closes = []; previous = null; gains = 0; losses = 0; changes = 0; avgGain = null; avgLoss = null;
      result.set(candle.date, values);
      continue;
    }
    closes.push(close);
    if (closes.length > Math.max(settings.bb.period, settings.bbw.period)) closes.shift();
    const band = bollinger(closes, settings.bb), width = bollinger(closes, settings.bbw);
    if (band) { values.upper = band.upper; values.middle = band.middle; values.lower = band.lower; }
    values.bbw = width?.width ?? null;
    if (previous !== null) {
      const gain = Math.max(close - previous, 0), loss = Math.max(previous - close, 0), period = settings.rsi.period;
      if (avgGain === null || avgLoss === null) {
        gains += gain; losses += loss; changes++;
        if (changes === period) { avgGain = gains / period; avgLoss = losses / period; }
      } else { avgGain = (avgGain * (period - 1) + gain) / period; avgLoss = (avgLoss * (period - 1) + loss) / period; }
      if (avgGain !== null && avgLoss !== null) values.rsi = avgGain === 0 && avgLoss === 0 ? 50 : avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss);
    }
    previous = close;
    result.set(candle.date, values);
  }
  return result;
}

export function indicatorPath(points: { x: number; value: number | null | undefined }[], y: (value: number) => number) {
  let started = false;
  return points.map((point) => {
    if (point.value == null || !Number.isFinite(point.value)) { started = false; return ""; }
    const segment = `${started ? "L" : "M"}${point.x.toFixed(2)},${y(point.value).toFixed(2)}`;
    started = true;
    return segment;
  }).filter(Boolean).join(" ");
}
