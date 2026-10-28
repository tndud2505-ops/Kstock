import type { PublicStockCandle } from "../types/publicStocks";

export type IndicatorKind = "volume" | "bb" | "rsi" | "macd" | "bbw" | "adx";
export type OscillatorKind = Exclude<IndicatorKind, "bb" | "volume">;
export const SEARCH_INDICATORS = { rsi14: "rsi", macd: "macd", macd_histogram: "macd", bbw20: "bbw" } as const;
export type SearchIndicatorField = keyof typeof SEARCH_INDICATORS;
export type SearchIndicatorRequest = { fields: SearchIndicatorField[]; focus: SearchIndicatorField; date?: string };
export function indicatorValueLabel(value: number) {
  return value.toLocaleString("ko-KR", Math.abs(value) > 0 && Math.abs(value) < .005
    ? { maximumSignificantDigits: 3 } : { maximumFractionDigits: 2 });
}
export function searchIndicatorField(token: string): SearchIndicatorField | undefined {
  const parts = token.replace(/^(metric|event):/, "").split(":");
  const field = parts[0] === "3" && parts[1] === "numeric" ? parts[3] : parts[0];
  return Object.prototype.hasOwnProperty.call(SEARCH_INDICATORS, field) ? field as SearchIndicatorField : undefined;
}
export type IndicatorConfig = { added: boolean; visible: boolean; period: number; deviation: number; fast: number; slow: number; signal: number; color: string };
export type IndicatorSettings = Record<Exclude<IndicatorKind, "volume">, IndicatorConfig> & { volume: Pick<IndicatorConfig, "added" | "visible"> };
export type IndicatorValues = { upper: number | null; middle: number | null; lower: number | null; bbw: number | null; rsi: number | null; macd: number | null; signal: number | null; histogram: number | null; adx: number | null; plusDi: number | null; minusDi: number | null };
export const INDICATOR_NAMES: Record<IndicatorKind, string> = { volume: "거래량", bb: "볼린저 밴드", rsi: "RSI", macd: "MACD", bbw: "밴드 폭(BBW)", adx: "ADX/DMI" };
export const INDICATOR_KINDS: IndicatorKind[] = ["volume", "bb", "rsi", "macd", "bbw", "adx"];
export const INDICATOR_STORAGE_KEY = "kstock.chart.indicators.v1";
export const rsiHelp = (period = 14) => `RSI는 종가의 상승폭과 하락폭을 비교한 0~100 지표입니다. ${period}거래일 Wilder 평균을 사용하며 첫 값에는 ${period + 1}개 종가가 필요합니다. 30 미만은 과매도, 70 초과는 과매수 참고 구간이며 추세가 강하면 오래 머물 수 있습니다. 매수·매도 지시나 상승확률이 아닙니다. 검색은 RSI(14)로 고정되며 차트에서 기간을 바꿔도 검색 조건은 바뀌지 않습니다. 거래가 없는 날(거래정지 등)은 값을 표시하지 않고 검색에서도 제외합니다.`;
export const RSI_HELP = rsiHelp();
export function rsiReading(value: number | null | undefined) {
  return value == null || !Number.isFinite(value) ? "자료 부족"
    : value < 30 ? "과매도 참고 구간" : value > 70 ? "과매수 참고 구간" : "30~70 사이";
}
export function defaultIndicatorSettings(): IndicatorSettings {
  const base = { added: false, visible: true, period: 20, deviation: 2, fast: 12, slow: 26, signal: 9 };
  return { volume: { added: true, visible: true }, bb: { ...base, color: "#6476ba" }, rsi: { ...base, period: 14, color: "#7c4bd1" }, macd: { ...base, color: "#286fd9" }, bbw: { ...base, color: "#16825f" }, adx: { ...base, period: 14, signal: 14, color: "#7756b5" } };
}
/** Search adds a temporary view; it must never become a saved preference. */
export function withSearchIndicators(manual: IndicatorSettings, fields: SearchIndicatorField[] = []): IndicatorSettings {
  const next = { ...manual }, defaults = defaultIndicatorSettings();
  for (const field of fields) {
    const kind = SEARCH_INDICATORS[field];
    next[kind] = { ...defaults[kind], color: manual[kind].color, added: true, visible: true };
  }
  return next;
}
/** A control sends the whole displayed config. Save only what the user edited. */
export function retainManualIndicatorChanges(manual: IndicatorSettings, displayed: IndicatorSettings, edited: IndicatorSettings): IndicatorSettings {
  const next = { ...manual };
  for (const kind of INDICATOR_KINDS) {
    if (JSON.stringify(displayed[kind]) !== JSON.stringify(edited[kind])) Object.assign(next, { [kind]: edited[kind] });
  }
  return next;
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
/** Wilder average seeded by a full arithmetic mean; missing inputs restart it. */
function wilder(period: number) {
  let count = 0, total = 0, average: number | null = null;
  return (value: number | null): number | null => {
    if (value === null) { count = 0; total = 0; average = null; return null; }
    if (average === null) { total += value; count++; if (count === period) average = total / period; }
    else average = (average * (period - 1) + value) / period;
    return average;
  };
}
function directionalMovement(period: number, smoothing: number) {
  const tr = wilder(period), plus = wilder(period), minus = wilder(period), adx = wilder(smoothing);
  let previous: { high: number; low: number; close: number } | null = null;
  return (bar: PublicStockCandle) => {
    const { high, low, close } = bar;
    const valid = typeof high === "number" && Number.isFinite(high) && typeof low === "number" && Number.isFinite(low)
      && typeof close === "number" && Number.isFinite(close) && close > 0 && low >= 0 && low <= close && high >= close;
    if (!valid || !previous) {
      tr(null); plus(null); minus(null); adx(null);
      previous = valid ? { high, low, close } : null;
      return { adx: null, plusDi: null, minusDi: null };
    }
    const up = high - previous.high, down = previous.low - low;
    const range = tr(Math.max(high - low, Math.abs(high - previous.close), Math.abs(low - previous.close)));
    const positive = plus(up > down && up > 0 ? up : 0), negative = minus(down > up && down > 0 ? down : 0);
    previous = { high, low, close };
    const plusDi = range === null || positive === null ? null : range === 0 ? 0 : 100 * positive / range;
    const minusDi = range === null || negative === null ? null : range === 0 ? 0 : 100 * negative / range;
    const dx = plusDi === null || minusDi === null ? null : plusDi + minusDi === 0 ? 0 : 100 * Math.abs(plusDi - minusDi) / (plusDi + minusDi);
    return { plusDi, minusDi, adx: adx(dx) };
  };
}
function bollinger(closes: number[], config: IndicatorConfig) {
  if (closes.length < config.period) return null;
  const window = closes.slice(-config.period);
  const middle = window.reduce((sum, value) => sum + value, 0) / window.length;
  const deviation = Math.sqrt(window.reduce((sum, value) => sum + (value - middle) ** 2, 0) / window.length) * config.deviation;
  return { middle, upper: middle + deviation, lower: middle - deviation, width: middle === 0 ? null : 2 * deviation / middle * 100 };
}

/** Indicator outputs hidden on a bar with no trade (explicit zero volume, unchanged close). */
const NO_TRADE_FIELDS = ["bbw", "rsi", "macd", "signal", "histogram", "adx", "plusDi", "minusDi"] as const;

/** Calculate on retained history, before viewport slicing. Gaps restart warmup.
 * A bar with explicit zero volume and an unchanged close (trading halt or no
 * trade that day) keeps the running averages but publishes no indicator value,
 * so a halted stock neither shows a frozen pre-halt reading nor matches a search. */
export function calculateChartIndicators(candles: PublicStockCandle[], settings: IndicatorSettings): Map<string, IndicatorValues> {
  const result = new Map<string, IndicatorValues>();
  const fast = ema(settings.macd.fast), slow = ema(settings.macd.slow), signal = ema(settings.macd.signal);
  const dmi = directionalMovement(settings.adx.period, settings.adx.signal);
  let closes: number[] = [], previous: number | null = null;
  let gains = 0, losses = 0, changes = 0, avgGain: number | null = null, avgLoss: number | null = null;
  for (const candle of candles) {
    const close = typeof candle.close === "number" && Number.isFinite(candle.close) && candle.close > 0 ? candle.close : null;
    const values: IndicatorValues = { upper: null, middle: null, lower: null, bbw: null, rsi: null, macd: null, signal: null, histogram: null, ...dmi(candle) };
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
    if (candle.volume === 0 && previous !== null && close === previous) {
      for (const field of NO_TRADE_FIELDS) values[field] = null;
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
