import type { PublicStockChart, PublicStockCandle } from "@shared/types/publicStocks";
import type { StockChartOverlay } from "@shared/components/StockPriceChart";
import { observedPatternOverlay, patternEvidence } from "./patternOverlay";
import { EXPLANATION_COLORS, EXPLAIN_PRIMARY, EXPLAIN_ACCENT, EXPLAIN_ALT, EXPLAIN_MUTED, PATTERN_LABELS, SETUP_LABELS, matchingPattern, patternStageLabel, displayPatternDate, candleDateKey,
  type PatternAnalysis, type PatternOptions } from "./patternPresentation";
import type { ChartFacts } from "./publishedAnalysis";
import { NUMERIC_FIELD_CONFIG, metricParameters, metricChipLabel, numericRuleValueLabel, comparisonChipLabel, COMPARISON_OPERATOR_HELP, HISTORICAL_PRICE_HELP, type NumericField, type RuleOperator, type ComparisonField, type ComparisonOperator } from "./searchConditionDefinitions";
import { evaluateHistory, tokenTiming, numericRuleToken, satisfies, type SearchHistory, type NumericSearchRule, type LineSearchRule, type RuleMatch } from "./searchRuleHistory";
import { buildEventEvidence, priceRangeBand } from "./searchEventEvidence";
import { PATTERN_EXPLANATIONS, SETUP_DETAILS } from "./patternExplanations";

export type SearchChartEvidence = { id: string; patternKind?: PatternOptions["kind"]; group?: "general" | "events" | "scores"; label: string; caution?: boolean; explanation: string; compactSummary?: string; details?: string; help?: string; presentation?: string; matchedDates?: RuleMatch[]; selectedDate?: string;
  observations?: { label: string; value: string }[]; comparisons?: { label: string; value: string; criterion: string }[]; representedLabels?: string[]; components?: SearchChartEvidence[]; overlay: StockChartOverlay | null };
export const hasPriceGeometry = (item: SearchChartEvidence) => Boolean(item.overlay && (item.overlay.paths.some((path) => path.points.length) || item.overlay.marks.length || item.overlay.measurements?.length || item.overlay.bands?.length));

/** Present two verified latest-price bounds together without changing either search rule. */
export function groupCurrentPriceEvidence(items: SearchChartEvidence[]): SearchChartEvidence[] {
  const bounds = items.flatMap(item => {
    if (!item.id.startsWith("metric:current_price:")) return [];
    const tokens = item.id.slice("metric:".length).split(":"), timing = tokenTiming(tokens, true);
    if (timing.recentDays || timing.requireCurrent || ![">=", "<="].includes(tokens[1]) || !hasPriceGeometry(item)) return [];
    return [{ item, operator: tokens[1], value: Number(tokens[2]) }];
  });
  const lower = bounds.filter(bound => bound.operator === ">="), upper = bounds.filter(bound => bound.operator === "<=");
  if (lower.length !== 1 || upper.length !== 1) return items;
  const a = lower[0], b = upper[0];
  const firstMark = a.item.overlay?.marks[0], secondMark = b.item.overlay?.marks[0];
  if (!Number.isFinite(a.value) || !Number.isFinite(b.value) || a.value > b.value
    || a.item.selectedDate !== b.item.selectedDate || !firstMark || !secondMark
    || !firstMark.date || firstMark.date !== secondMark.date || firstMark.price !== secondMark.price
    || !Number.isFinite(firstMark.price) || firstMark.price <= 0 || firstMark.price < a.value || firstMark.price > b.value) return items;
  const label = `현재가 ${a.value.toLocaleString("ko-KR")}~${b.value.toLocaleString("ko-KR")}원`;
  const id = `price-range:${a.item.id}|${b.item.id}`;
  const explanation = `${displayPatternDate(firstMark.date)} · 종가 ${firstMark.price.toLocaleString("ko-KR")}원 · 범위 충족`;
  const grouped: SearchChartEvidence = { ...a.item, id, label, matchedDates: undefined,
    representedLabels: [a.item.label, b.item.label], explanation, compactSummary: explanation,
    comparisons: numericComparisons({ field: "current_price", operator: "between", value: a.value, upper: b.value }, firstMark.price),
    observations: undefined, details: `${a.item.label}\n${b.item.label}`,
    overlay: { ...a.item.overlay!, id, label, legendLabel: label } };
  const first = Math.min(items.indexOf(a.item), items.indexOf(b.item));
  return items.flatMap((item, index) => index === first ? [grouped] : item === a.item || item === b.item ? [] : [item]);
}
const number = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
const positive = (value: unknown): value is number => number(value) && value > 0;
const price = (value: number) => value.toLocaleString("ko-KR", { maximumFractionDigits: 2 });
const pct = (value: number) => `${value.toFixed(2)}%`;
const maLabels: Record<string, string> = { current_price: "종가", ma5: "5일선", ma20: "20일선", ma60: "60일선", ma120: "120일선" };
const operators: Record<string, string> = { ">=": "이상", ">": "초과", "<=": "이하", "<": "미만", between: "사이" };
// Retain tiny nonzero observations (including signed slopes) instead of rounding
// them into an apparent zero. Criteria come from rule values, never parsed prose.
function evidenceValue(field: NumericField, value: unknown, significantDigits?: number): string {
  if (!number(value)) return "미관측";
  const config = NUMERIC_FIELD_CONFIG[field], scaled = value * (config.inputScale ?? 1);
  if (significantDigits) return `${(scaled === 0 ? 0 : scaled).toLocaleString("ko-KR", { maximumSignificantDigits: significantDigits })}${config.unit}`;
  return scaled !== 0 && Math.abs(scaled) < .0001
    ? `${scaled.toLocaleString("ko-KR", { maximumSignificantDigits: 4 })}${config.unit}`
    : numericRuleValueLabel(field, value);
}
function numericComparisons(rule: NumericSearchRule, observed: unknown): NonNullable<SearchChartEvidence["comparisons"]> {
  const value = (n: number) => evidenceValue(rule.field, n, 15);
  const bounds = rule.operator === "between" && number(rule.upper) ? [rule.value, rule.upper] : [rule.value];
  const distance = number(observed) ? Math.min(...bounds.map(bound => Math.abs(observed - bound))) : Infinity;
  // A value just above/below a limit must not round into apparent equality.
  const digits = number(observed) && distance < Math.max(.0001, Math.abs(observed) * 1e-8)
    ? distance === 0 ? 15 : Math.min(15, Math.max(6, Math.ceil(Math.log10(Math.abs(observed) / distance)) + 2)) : undefined;
  return [{ label: NUMERIC_FIELD_CONFIG[rule.field].label, value: evidenceValue(rule.field, observed, digits),
    criterion: rule.operator === "between" ? `${value(rule.value)}~${number(rule.upper) ? value(rule.upper) : "미관측"} (양끝 포함)`
      : `${value(rule.value)} ${operators[rule.operator]}` }];
}
const colors = EXPLANATION_COLORS;
const lineColors: Record<string, string> = { current_price: "#334155", ma5: "#b45309", ma20: "#047857", ma60: "#7c3aed", ma120: "#be185d" };
const signedPct = (value: number) => `${value > 0 ? "+" : ""}${pct(value)}`;
function metricLegend(field: NumericField) {
  const p = metricParameters(field);
  if (p.family === "gap") return `${p.period}일선 거리`;
  if (p.family === "spread") return `${p.period}·${p.second}일선 간격`;
  if (p.family === "extreme") return `${p.period}일 ${p.extreme === "pullback" ? "최고" : "최저"} 종가`;
  if (p.family === "regression") return `${p.period}일 회귀선`;
  if (p.family === "range") return `${p.period}일 종가 범위`;
  if (p.family === "maChange") return `${p.period}일선 변화`;
  return NUMERIC_FIELD_CONFIG[field].label;
}
const crossingFields: Record<string, string> = {
  "ma5:cross_up:ma20": "days_since_ma5_cross_ma20",
  "ma20:cross_up:ma60": "days_since_ma20_cross_ma60",
  "current_price:cross_up:ma5": "days_since_price_cross_above_ma5",
  "current_price:cross_up:ma20": "days_since_price_cross_above_ma20",
  "ma5:cross_down:ma20": "days_since_ma5_cross_down_ma20",
  "ma20:cross_down:ma60": "days_since_ma20_cross_down_ma60",
  "current_price:cross_down:ma5": "days_since_price_cross_below_ma5",
  "current_price:cross_down:ma20": "days_since_price_cross_below_ma20",
};
type Geometry = { actual: number; explanation: string; observations?: SearchChartEvidence["observations"]; scalePrices?: number[]; paths: StockChartOverlay["paths"]; marks: StockChartOverlay["marks"]; measurements?: StockChartOverlay["measurements"]; readouts?: StockChartOverlay["readouts"]; slope?: StockChartOverlay["slope"] };
export type SearchEvidenceContext = { values?: Record<string, unknown>; scannerValues?: Record<string, number | null>; history?: SearchHistory; currentHistory?: SearchHistory; selectedDates?: Record<string, string>; resolvedDate?: boolean; crossingAge?: number };

/** Display evidence from saved observations and actual candles, never classify or rescore. */
export function buildSearchChartEvidence(chart: PublicStockChart | null | undefined, facts: ChartFacts | undefined,
  analysis: PatternAnalysis, options: PatternOptions, params: URLSearchParams, context: SearchEvidenceContext = {}): { items: SearchChartEvidence[]; deferred: string[] } {
  const items: SearchChartEvidence[] = [], deferred: string[] = [];
  const candles = chart?.candles || [], last = candles[candles.length - 1];
  const source = facts?.source || {};
  const date = last?.date || "";
  const close = last?.close;
  const point = (bar: PublicStockCandle, value: number, label: string) => ({ date: bar.date, price: value, label });
  const current = (value: number, label: string) => ({ date, price: value, label });
  const fieldValue = (field: string, bar: PublicStockCandle | undefined) => field === "current_price" ? bar?.close : bar?.[field as keyof PublicStockCandle];
  const maKey = (field: string) => ["ma5", "ma20", "ma60", "ma120"].includes(field) ? field as "ma5" | "ma20" | "ma60" | "ma120" : undefined;
  const line = (field: string, bars = candles.slice(-60)) => ({ label: maLabels[field], endLabel: maLabels[field], color: lineColors[field], lineKey: maKey(field), points: bars.flatMap((bar) => {
    const value = fieldValue(field, bar); return positive(value) ? [{ date: bar.date, price: value }] : [];
  }) });
  const aligned = positive(close) && positive(source.current_price) && Math.abs(close - source.current_price) < 0.011
    && candleDateKey(analysis.asOf || "") === candleDateKey(date)
    && ["ma5", "ma20", "ma60", "ma120"].every((field) => !number(source[field])
      || number(fieldValue(field, last)) && Math.abs((fieldValue(field, last) as number) - (source[field] as number)) < 0.011);
  const geometry = (field: string): Geometry | null => {
    if (!last || !positive(close) || !aligned) return null;
    let actual: number, explanation: string;
    let observations: SearchChartEvidence["observations"];
    let scalePrices: number[] | undefined;
    let slopeGraphic: StockChartOverlay["slope"];
    let paths: StockChartOverlay["paths"] = [], marks: StockChartOverlay["marks"] = [], measurements: StockChartOverlay["measurements"] = [];
    const parameters = metricParameters(field as NumericField);
    if (field === "current_price") {
      actual = close; explanation = `종가 ${price(close)}원`;
      marks = [current(close, explanation)];
    } else if (parameters.family === "gap" || parameters.family === "spread") {
      const left = parameters.family === "spread" ? `ma${parameters.period}` : "current_price";
      const right = `ma${parameters.family === "spread" ? parameters.second : parameters.period}`;
      const a = fieldValue(left, last), b = fieldValue(right, last);
      if (!positive(a) || !positive(b)) return null;
      actual = (a - b) / b * 100;
      explanation = `${maLabels[left]} ${price(a)}원 · ${maLabels[right]} ${price(b)}원 · (${price(a)} − ${price(b)}) ÷ ${price(b)} = ${pct(actual)}`;
      paths = [line(right), ...(left !== "current_price" ? [line(left)] : [])];
      measurements = [{ from: current(b, ""), to: current(a, ""), label: `${left === "current_price" ? "현재가" : maLabels[left]} ↔ ${maLabels[right]} ${signedPct(actual)}`, caption: `${maLabels[left]} ${signedPct(actual)}`, color: lineColors[right], lineKey: maKey(right) }];
    } else if (parameters.family === "extreme") {
      const period = parameters.period, bars = candles.slice(-period);
      if (bars.length < period || bars.some((bar) => !positive(bar.close))) return null;
      const high = parameters.extreme === "pullback";
      const extreme = bars.reduce((best, bar) => (high ? bar.close! >= best.close! : bar.close! <= best.close!) ? bar : best);
      actual = (high ? extreme.close! - close : close - extreme.close!) / extreme.close! * 100;
      explanation = `${displayPatternDate(bars[0].date)}~${displayPatternDate(date)} · ${displayPatternDate(extreme.date)} ${high ? "최고" : "최저"} 종가 ${price(extreme.close!)}원 → 종가 ${price(close)}원 · ${high ? "조정" : "반등"} ${pct(actual)} (${high ? "최고" : "최저"} 종가 기준)`;
      const color = high ? EXPLAIN_ACCENT : EXPLAIN_PRIMARY;
      const reference = `${period}일 ${high ? "최고" : "최저"} 종가`;
      const referenceLabel = `${reference} ${price(extreme.close!)}원`;
      paths = [{ label: reference, endLabel: referenceLabel, labelMark: { date: extreme.date, price: extreme.close! }, color, boundary: true, points: [point(bars[0], extreme.close!, ""), current(extreme.close!, "")] }];
      marks = [{ ...point(extreme, extreme.close!, `${displayPatternDate(extreme.date)} ${referenceLabel}`), color }];
      observations = [{ label: reference, value: `${displayPatternDate(extreme.date)} · ${price(extreme.close!)}원` }];
      scalePrices = [extreme.close!];
      measurements = [{ from: point(extreme, extreme.close!, ""), to: current(close, ""), label: `현재가 ↔ ${period}일 ${high ? "최고" : "최저"} 종가 ${signedPct(high ? -actual : actual)}`, color }];
    } else if (parameters.family === "boxDistance" || parameters.family === "boxWidth") {
      const upper = source[`box${parameters.period}_upper`] ?? (parameters.period === 40 ? source.box_upper : null), lower = source[`box${parameters.period}_lower`] ?? (parameters.period === 40 ? source.box_lower : null);
      if (!positive(upper) || !positive(lower)) return null;
      const width = parameters.family === "boxWidth";
      actual = width ? (upper - lower) / lower * 100 : (upper - close) / upper * 100;
      const boxLabel = `${parameters.period}일 박스`;
      explanation = `${boxLabel} 상단 ${price(upper)}원 · 하단 ${price(lower)}원 · ${NUMERIC_FIELD_CONFIG[field as NumericField].label} ${pct(actual)} (${width ? "하단" : "상단"} 기준)`;
      paths = [upper, ...(width ? [lower] : [])].map((level) => ({ boundary: true, color: "#a16207", endLabel: `${boxLabel} ${level === upper ? "상단" : "하단"}`, points: [point(candles[Math.max(0, candles.length - parameters.period)], level, ""), current(level, "")] }));
      measurements = [{ from: current(width ? lower : close, ""), to: current(upper, ""), label: width ? `${boxLabel} 폭 ${pct(actual)}` : `현재가: ${boxLabel} 상단보다 ${pct(Math.abs(actual))} ${actual < 0 ? "위" : "아래"}`, color: "#a16207" }];
    } else if (parameters.family === "range") {
      const period = parameters.period, bars = candles.slice(-period);
      if (bars.length < period || bars.some((bar) => !positive(bar.close))) return null;
      const highest = bars.reduce((best, bar) => bar.close! >= best.close! ? bar : best);
      const lowest = bars.reduce((best, bar) => bar.close! <= best.close! ? bar : best);
      actual = (highest.close! - lowest.close!) / highest.close! * 100;
      explanation = `${period}거래일 최고 종가 ${price(highest.close!)}원 · 최저 종가 ${price(lowest.close!)}원 · 차이 ${pct(actual)} (최고 종가 기준)`;
      paths = ([{ bar: highest, name: "최고", color: EXPLAIN_ACCENT }, { bar: lowest, name: "최저", color: EXPLAIN_PRIMARY }]).map(({bar, name, color}) => ({
        label: `${period}일 ${name} 종가`, endLabel: `${period}일 ${name} 종가`, labelMark: { date: bar.date, price: bar.close! }, color,
        points: [point(bars[0], bar.close!, ""), current(bar.close!, "")],
      }));
      marks = [
        { ...point(highest, highest.close!, `${displayPatternDate(highest.date)} ${period}일 최고 종가 ${price(highest.close!)}원`), color: EXPLAIN_ACCENT },
        { ...point(lowest, lowest.close!, `${displayPatternDate(lowest.date)} ${period}일 최저 종가 ${price(lowest.close!)}원`), color: EXPLAIN_PRIMARY },
      ];
      measurements = [{ from: current(lowest.close!, ""), to: current(highest.close!, ""), label: `${period}일 최고·최저 종가 차이 ${pct(actual)} (최고 종가 기준)`, color: EXPLAIN_MUTED }];
    } else if (field === "atr") {
      const observed = source.atr ?? context.values?.atr;
      if (!number(observed) || observed < 0 || (source.atr_definition ?? context.values?.atr_definition) !== "wilder_true_range_14_v1") return null;
      const previous = candles[candles.length - 2];
      if (!positive(previous?.close) || !positive(last.high) || !positive(last.low) || last.high < last.low) return null;
      actual = observed;
      const high = Math.max(last.high, previous.close), low = Math.min(last.low, previous.close);
      const tr = high - low, atrPrice = close * actual / 100;
      explanation = `14일 ATR ${price(atrPrice)}원 ÷ 기준 종가 ${price(close)}원 = ${pct(actual)} · 기준일 TR ${price(tr)}원`;
      return { actual, explanation,
        paths: [], marks: [], measurements: [],
        readouts: [{ label: NUMERIC_FIELD_CONFIG.atr.label, value: evidenceValue("atr", actual),
          barUnit: "원", bars: [{ label: "14일 ATR", value: atrPrice }, { label: "기준일 TR", value: tr }] }] };
    } else if (parameters.family === "regression") {
      const period = Number(field.slice(5)), bars = candles.slice(-period);
      if (bars.length < period || bars.some((bar) => !positive(bar.close))) return null;
      const xMean = (period - 1) / 2, yMean = bars.reduce((sum, bar) => sum + bar.close!, 0) / period;
      const slope = bars.reduce((sum, bar, index) => sum + (index - xMean) * (bar.close! - yMean), 0)
        / bars.reduce((sum, _, index) => sum + (index - xMean) ** 2, 0);
      actual = slope / Math.abs(yMean) * 100;
      const start = yMean - slope * xMean, end = yMean + slope * xMean;
      const slopePercent = `${actual > 0 ? "+" : ""}${actual.toLocaleString("ko-KR", Math.abs(actual) > 0 && Math.abs(actual) < .005 ? { maximumSignificantDigits: 3 } : { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%/일`;
      const label = `${period}일 종가 회귀선 기울기 ${slopePercent}`, color = period === 20 ? EXPLAIN_ALT : EXPLAIN_PRIMARY;
      paths = [{ points: [point(bars[0], start, ""), current(end, "")], color, label }];
      slopeGraphic = { period, mean: yMean, perDay: slope, percent: actual, color, from: point(bars[0], start, ""), to: current(end, "") };
      marks = [];
      explanation = `${displayPatternDate(bars[0].date)}~${displayPatternDate(date)} · 하루 ${price(slope)}원 ÷ 평균 종가 ${price(yMean)}원 = ${slopePercent}`;
    } else if (parameters.family === "maChange") {
      const key = `ma${parameters.period}`, previous = candles[candles.length - 1 - parameters.lag];
      const before = fieldValue(key, previous), after = fieldValue(key, last);
      if (!previous || !positive(before) || !positive(after)) return null;
      actual = (after / before - 1) * 100;
      paths = [line(key)];
      marks = [{ ...point(previous, before, `${parameters.lag}거래일 전 ${maLabels[key]}`), color: lineColors[key] }];
      measurements = [{ from: point(previous, before, ""), to: current(after, ""), label: `${maLabels[key]} ${parameters.lag}거래일 전 대비 ${signedPct(actual)}`, color: lineColors[key], lineKey: maKey(key) }];
      explanation = `${displayPatternDate(previous.date)} ${price(before)}원 → ${displayPatternDate(date)} ${price(after)}원 · ${signedPct(actual)}`;
    } else if (parameters.family === "volume") {
      const bars = candles.slice(-parameters.second);
      if (bars.length < parameters.second || bars.some((bar) => !number(bar.volume) || bar.volume! < 0)) return null;
      const longMean = bars.reduce((sum, bar) => sum + bar.volume!, 0) / parameters.second;
      const shortMean = bars.slice(-parameters.period).reduce((sum, bar) => sum + bar.volume!, 0) / parameters.period;
      if (!positive(longMean)) return null;
      actual = shortMean / longMean;
      if (number(source[field]) && Math.abs(actual - source[field]) > 0.005) return null;
      explanation = `${parameters.period}일 평균 ${price(shortMean)}주 ÷ ${parameters.second}일 평균 ${price(longMean)}주 = ${actual.toFixed(2)}배`;
      return { actual, explanation, paths: [], marks: [], readouts: [{ label: NUMERIC_FIELD_CONFIG[field as NumericField].label, value: `${actual.toFixed(2)}배`, context: explanation,
        bars: [{ label: `${parameters.period}일 평균`, value: shortMean }, { label: `${parameters.second}일 평균`, value: longMean }] }] };
    } else return null;
    const expected = source[field] ?? context.values?.[field];
    const tolerance = field.startsWith("slope") ? 0.0002 : field.endsWith("_slope") ? 0.001 : 0.025;
    if (number(expected) && Math.abs(actual - expected) > tolerance) return null;
    return { actual, explanation, observations, scalePrices, paths, marks, measurements, slope: slopeGraphic };
  };
  const addGeometry = (id: string, label: string, value: Geometry | null) => items.push({ id, label,
    explanation: value?.explanation || "검색 기준과 일봉이 일치하는 자료가 필요합니다.",
    observations: value?.observations,
    overlay: value ? { id, label, paths: value.paths, marks: value.marks, measurements: value.measurements, readouts: value.readouts, slope: value.slope, scalePrices: value.scalePrices } : null });

  const addDated = (raw: string, rule: NumericSearchRule | LineSearchRule) => {
    const numeric = "field" in rule, id = `${numeric ? "metric" : "compare"}:${raw}`;
    const label = numeric ? metricChipLabel(rule) : comparisonChipLabel(rule);
    const evaluation = evaluateHistory(context.history, rule);
    const selected = evaluation.matches.find((m) => m.date === context.selectedDates?.[id]) ?? evaluation.matches[0];
    const timingHelp = rule.recentDays || !numeric && rule.operator.startsWith("cross_") ? HISTORICAL_PRICE_HELP : "최신 확정 일봉 기준입니다.";
    const help = `${numeric ? NUMERIC_FIELD_CONFIG[rule.field].detail : COMPARISON_OPERATOR_HELP[rule.operator]} ${timingHelp}${numeric && rule.operator === "between" ? " 범위는 하한과 상한을 모두 포함합니다." : ""}`;
    if (!selected || !context.history || !chart) {
      items.push({ id, label, help, comparisons: numeric ? numericComparisons(rule, selected?.value) : undefined,
        explanation: evaluation.insufficient ? "자료 부족 · 선택한 기간의 계산 자료가 없습니다." : "선택한 기간에 충족한 날짜가 없습니다.", overlay: null });
      return;
    }
    const index = context.history.dates.indexOf(selected.date);
    const historicalSource = Object.fromEntries(Object.entries(context.history.columns).map(([k, v]) => [k, v[index]]));
    const selectedCandles = candles.filter((bar) => candleDateKey(bar.date) <= selected.date);
    const single = new URLSearchParams(); single.append(numeric ? "rule" : "compare", raw);
    const resolved = buildSearchChartEvidence({ ...chart, candles: selectedCandles },
      { ...facts!, source: { ...historicalSource, atr_definition: source.atr_definition } }, { ...analysis, asOf: selected.date },
      { ...options, kind: "", facts: [], setups: [] }, single,
      { values: historicalSource, resolvedDate: true, crossingAge: 0 });
    const item = resolved.items[0];
    const valueText = numeric ? evidenceValue(rule.field, selected.value) : `${maLabels[rule.left]} ${price(selected.value)}원 · ${maLabels[rule.right]} ${price(selected.right!)}원`;
    items.push({ ...(item || { overlay: null }), id, label, help, matchedDates: evaluation.matches, selectedDate: selected.date,
      // The heading follows the same dated observation as the list and proof,
      // rather than inheriting a value recalculated from chart coordinates.
      compactSummary: numeric ? valueText : item?.compactSummary,
      comparisons: numeric ? numericComparisons(rule, selected.value) : item?.comparisons,
      explanation: `${displayPatternDate(selected.date)} 기준${rule.requireCurrent ? ` · 현재 ${evaluation.current ? "충족" : "미충족"}` : ""}${evaluation.insufficient ? " · 일부 날짜 자료 부족" : ""}`,
      observations: [...(item?.observations || []), { label: rule.recentDays || !numeric && rule.operator.startsWith("cross_") ? "충족 당시 수치" : "최신 수치", value: valueText }],
      details: [item?.explanation, item?.details].filter(Boolean).join("\n") || undefined,
      overlay: item?.overlay ? { ...item.overlay, id, label, ...(numeric && rule.operator === "between" ? { bands: priceRangeBand(chart, rule.field, rule.value, rule.upper!, selected.date) } : {}) } : { id, label, paths: [], marks: [], readouts: [{ label, value: valueText, context: `${displayPatternDate(selected.date)} 충족` }] },
    });
  };

  for (const kind of [...new Set([options.kind, ...options.facts])].filter(Boolean) as Array<Exclude<PatternOptions["kind"], "">>) {
    const match = matchingPattern(analysis, { ...options, kind });
    const label = PATTERN_LABELS[kind], overlay = observedPatternOverlay(match, chart);
    items.push({ id: `pattern:${kind}`, patternKind: kind, label, overlay, help: PATTERN_EXPLANATIONS[kind],
      compactSummary: match ? patternEvidence(match, chart).compactSummary : undefined,
      observations: match ? patternEvidence(match, chart).observations : undefined,
      explanation: match ? patternEvidence(match, chart).summary
        : "검색에 해당한 패턴 좌표를 확인할 수 없습니다." });
  }
  const setupFields: Record<string, string[]> = { TIGHT_BASE: ["gap20", "pullback20"], BREAKOUT_READY: ["pullback20", "gap20"], EARLY_TURN: ["gap20", "gap60", "rebound20"], UP_CHANNEL: ["gap20"] };
  // Presentation of the published setup contract only; never evaluated here.
  const setupProof: Record<string, NumericSearchRule[]> = {
    TIGHT_BASE: [{ field: "gap20", operator: "between", value: -2, upper: 3 }, { field: "pullback20", operator: "between", value: 3, upper: 12 },
      { field: "slope20", operator: ">", value: .02 }, { field: "slope60", operator: ">=", value: 0 }, { field: "atr", operator: "<", value: 1.8 }],
    BREAKOUT_READY: [{ field: "pullback20", operator: "between", value: 0, upper: 4 }, { field: "gap20", operator: ">=", value: -1 },
      { field: "slope20", operator: ">=", value: 0 }, { field: "slope60", operator: ">=", value: 0 }, { field: "vol_ratio", operator: ">=", value: .9 }],
    EARLY_TURN: [{ field: "gap20", operator: "between", value: -2.5, upper: 4 }, { field: "gap60", operator: ">=", value: -3 },
      { field: "rebound20", operator: ">=", value: 5 }, { field: "slope20", operator: ">", value: .03 }, { field: "slope60", operator: ">=", value: 0 }, { field: "atr", operator: "<", value: 3 }],
    UP_CHANNEL: [{ field: "gap20", operator: "between", value: -1.5, upper: 8 }, { field: "slope20", operator: ">", value: .03 },
      { field: "slope60", operator: ">", value: .01 }, { field: "atr", operator: "<", value: 3.8 }],
  };
  for (const setup of options.setups) {
    const components = (setupFields[setup] || []).map(geometry);
    const available = facts?.status === "ok" && facts.setups.includes(setup) && components.length && components.every(Boolean);
    const label = SETUP_LABELS[setup], id = `setup:${setup}`;
    const comparisons = (setupProof[setup] || []).flatMap(rule => numericComparisons(rule, source[rule.field]));
    if (setup === "EARLY_TURN") comparisons.unshift({ label: "이동평균 배열", value: source.ma_status === "MIXED" ? "혼조" : source.ma_status === "BULLISH" ? "정배열" : "미관측", criterion: "혼조 · 5 > 20 > 60 > 120 정배열 제외" });
    // Lead with this setup's own thresholds; name each generic, threshold-free field definition.
    const fieldHelp = new Map<string, string[]>();
    for (const rule of setupProof[setup] || []) {
      const { detail, label: fieldLabel } = NUMERIC_FIELD_CONFIG[rule.field];
      fieldHelp.set(detail, [...(fieldHelp.get(detail) || []), fieldLabel]);
    }
    const help = [SETUP_DETAILS[setup], ...[...fieldHelp].map(([detail, labels]) => `${labels.join(" · ")}: ${detail}`)].filter(Boolean).join("\n");
    items.push({ id, label, explanation: available ? components.flatMap((item) => item!.measurements?.map((measurement) => measurement.label) || []).join("\n") : "검색 기준과 일봉이 일치하는 자료가 필요합니다.",
      help, comparisons,
      overlay: available ? { id, label, paths: components.flatMap((item) => item!.paths), marks: components.flatMap((item) => item!.marks), measurements: components.flatMap((item) => item!.measurements || []) } : null });
  }
  for (const raw of [...new Set(params.getAll("rule"))]) {
    const [field, operator, threshold] = raw.split(":");
    const definition = NUMERIC_FIELD_CONFIG[field as NumericField];
    if (!definition || !(operator in operators) || !Number.isFinite(Number(threshold))) { deferred.push(raw); items.push({ id: `metric:${raw}`, label: `${field} ${threshold} ${operators[operator] || operator}`, explanation: "조건 자료 확인 필요", presentation: "자료 확인", overlay: null }); continue; }
    const rule: NumericSearchRule = { ...tokenTiming(raw.split(":"), true), ...(["rsi14", "macd", "macd_histogram", "bbw20"].includes(field) ? { version: 2 as const } : {}), field: field as NumericField, operator: operator as RuleOperator, value: Number(threshold) };
    if (!context.resolvedDate && definition.unit !== "점" && (rule.version === 2 || rule.recentDays)) { addDated(raw, rule); continue; }
    const label = metricChipLabel(rule);
    const hasScannerValue = Object.prototype.hasOwnProperty.call(context.scannerValues || {}, field);
    const scannerValue = context.scannerValues?.[field];
    const value = geometry(field);
    const criterionValue = number(source[field]) ? source[field] : value?.actual;
    const matches = (!hasScannerValue || number(scannerValue)) && value && satisfies(criterionValue, rule);
    if (matches) {
      addGeometry(`metric:${raw}`, label, value);
      items[items.length - 1].overlay!.legendLabel = metricLegend(field as NumericField);
      // Search compares the published, rounded value. When the redrawn chart value
      // alone would read as failing (e.g. -0.0041% for "0% 이상"), name that basis.
      const compared = hasScannerValue ? scannerValue : criterionValue, shown = evidenceValue(rule.field, value.actual);
      const roundedBasis = number(compared) && !satisfies(value.actual, rule) ? evidenceValue(rule.field, compared) : "";
      Object.assign(items[items.length - 1], { comparisons: numericComparisons(rule, compared),
        compactSummary: evidenceValue(rule.field, compared),
        ...(roundedBasis ? { observations: [...(value.observations || []), { label: "비교 기준", value: `반올림 저장값 ${roundedBasis}로 판정 · 차트 재계산 ${shown}` }] } : {}),
        help: definition.detail, presentation: field === "vol_ratio" ? "거래량 비교" : field === "atr" ? "변동폭 비교" : "가격 차트" });
    } else {
      const observed = hasScannerValue ? scannerValue : source[field] ?? context.values?.[field];
      const basis = hasScannerValue ? "검색 당시" : definition.unit === "점" ? "현재 값 · 검색 당시 값 없음" : "공개 자료";
      const valueText = number(observed) ? evidenceValue(rule.field, observed) : hasScannerValue ? "미관측" : "자료 확인 필요";
      const id = `metric:${raw}`;
      const note = definition.unit === "점" ? "점수는 가격 좌표가 아닌 수치로 표시합니다." : "가격선 대신 공개 수치를 표시합니다.";
      const fulfills = satisfies(observed, rule);
      const comparisons = numericComparisons(rule, observed);
      items.push({ id, label, comparisons, help: definition.detail, explanation: `${basis} ${valueText}${number(observed) && !fulfills ? " · 기준 불충족" : ""}`, details: note, presentation: number(observed) ? "수치" : "자료 확인",
        overlay: number(observed) ? { id, label, paths: [], marks: [], readouts: [{ label: definition.label, value: valueText, context: `${basis} · 기준 ${comparisons[0].criterion}` }] } : null });
    }
  }
  for (const raw of [...new Set(params.getAll("compare"))]) {
    const [left, operator, right] = raw.split(":");
    if (!(left in maLabels) || !(right in maLabels) || !(operator in COMPARISON_OPERATOR_HELP)) { deferred.push(raw); continue; }
    const a = fieldValue(left, last), b = fieldValue(right, last);
    const within = raw.split(":")[3];
    const rule: LineSearchRule = { ...tokenTiming(raw.split(":"), false), left: left as ComparisonField, operator: operator as ComparisonOperator, right: right as LineSearchRule["right"], withinDays: within ? Number(within) : null };
    if (!context.resolvedDate && (rule.version === 2 || rule.recentDays)) { addDated(raw, rule); continue; }
    const label = comparisonChipLabel(rule);
    if (operator.startsWith("cross_")) {
      const up = operator.startsWith("cross_up"), direction = up ? "상향 돌파" : "하향 이탈";
      const eventField = crossingFields[`${left}:${up ? "cross_up" : "cross_down"}:${right}`];
      const age = context.crossingAge ?? context.values?.[eventField];
      let reason = "공개 자료에 교차일 정보가 없습니다.";
      let value: Geometry | null = null;
      if (aligned && number(age) && Number.isInteger(age) && age >= 0) {
        const index = candles.length - 1 - age, event = candles[index], previous = candles[index - 1];
        const a0 = fieldValue(left, previous), b0 = fieldValue(right, previous);
        const a1 = fieldValue(left, event), b1 = fieldValue(right, event);
        const inWindow = !within || Number.isFinite(Number(within)) && age <= Number(within);
        const currentSide = operator === "cross_up_above" ? positive(a) && positive(b) && a > b
          : operator === "cross_down_below" ? positive(a) && positive(b) && a < b : true;
        reason = !inWindow ? "교차일이 선택한 기간 밖에 있습니다."
          : !currentSide ? "교차 이후 현재 위치가 검색 조건과 다릅니다."
          : !previous ? "교차일 이전 일봉이 필요합니다. 차트 기간을 늘려 주세요."
          : "공개 교차일과 이평선 자료를 함께 확인할 수 없습니다.";
        if (inWindow && currentSide && previous && event && positive(a0) && positive(b0) && positive(a1) && positive(b1)
          && (up ? a0 <= b0 && a1 > b1 : a0 >= b0 && a1 < b1)) {
          // Project the published event only; never search history for a substitute event.
          const fraction = (b0 - a0) / ((a1 - a0) - (b1 - b0));
          const crossingPrice = a0 + (a1 - a0) * fraction;
          const eventLabel = `${displayPatternDate(event.date)} ${direction} · ${age === 0 ? "기준일" : `${age}거래일 전`}`;
          const currentLabel = positive(a) && positive(b) ? `현재 ${maLabels[left]} ${a > b ? ">" : a < b ? "<" : "="} ${maLabels[right]}` : "";
          value = { actual: age, explanation: `${eventLabel}${currentLabel ? ` · ${currentLabel}` : ""}`,
            paths: [line(left, candles.slice(Math.max(0, Math.min(index - 5, candles.length - 60)))), line(right, candles.slice(Math.max(0, Math.min(index - 5, candles.length - 60))))],
            marks: [{ date: event.date, price: crossingPrice, barOffset: fraction - 1, label: eventLabel, kind: "crossing", color: up ? EXPLAIN_ACCENT : EXPLAIN_PRIMARY }],
            measurements: positive(a) && positive(b) && a !== b ? [{ from: current(b, ""), to: current(a, ""), label: currentLabel, color: lineColors[left], lineKey: maKey(left) }] : [] };
        }
      } else if (!aligned) reason = "검색 기준과 일봉이 일치하는 자료가 필요합니다.";
      addGeometry(`compare:${raw}`, label, value);
      Object.assign(items[items.length - 1], { comparisons: [{ label: `${maLabels[left]} · ${maLabels[right]} 교차`,
        value: number(age) ? `${age}거래일 전${positive(a) && positive(b) ? ` · 현재 ${maLabels[left]} ${a > b ? ">" : a < b ? "<" : "="} ${maLabels[right]}` : ""}` : "미관측",
        criterion: `${direction}${rule.withinDays != null ? ` · 0~${rule.withinDays}거래일 전` : ""}${operator.endsWith("_above") ? " · 현재 위" : operator.endsWith("_below") ? " · 현재 아래" : ""}` }],
        explanation: value?.explanation || reason, help: COMPARISON_OPERATOR_HELP[operator as ComparisonOperator], presentation: value ? "교차 지점" : "자료 확인" });
      if (!value) deferred.push(raw);
      continue;
    }
    const valid = [">", "<"].includes(operator) && aligned && positive(a) && positive(b) && (operator === ">" ? a > b : a < b);
    addGeometry(`compare:${raw}`, label, valid ? { actual: a! - b!, explanation: `${maLabels[left]} ${price(a as number)}원 · ${maLabels[right]} ${price(b as number)}원`,
      paths: [left, right].filter((field) => field !== "current_price").map((field) => line(field)), marks: [],
      measurements: [{ from: current(b as number, ""), to: current(a as number, ""), label: `${maLabels[left]} ${operator} ${maLabels[right]}`, color: lineColors[right], lineKey: maKey(right) }] } : null);
    const observedLeft = aligned ? a : source[left] ?? context.values?.[left];
    const observedRight = aligned ? b : source[right] ?? context.values?.[right];
    Object.assign(items[items.length - 1], { comparisons: [{ label: `${maLabels[left]} · ${maLabels[right]}`,
      value: `${number(observedLeft) ? `${price(observedLeft)}원` : "미관측"} / ${number(observedRight) ? `${price(observedRight)}원` : "미관측"}`,
      criterion: `${maLabels[left]} ${operator} ${maLabels[right]}` }],
      help: COMPARISON_OPERATOR_HELP[operator as ComparisonOperator], presentation: valid ? "가격 차트" : "자료 확인" });
  }
  if (!context.resolvedDate) items.push(...buildEventEvidence(chart, params, context, (field, selectedDate, observed) => {
    if (!chart || !context.history) return null;
    const index = context.history.dates.indexOf(selectedDate);
    if (index < 0) return null;
    const atrDefinition = source.atr_definition ?? context.values?.atr_definition;
    const historicalSource = { ...Object.fromEntries(Object.entries(context.history.columns).map(([k, v]) => [k, v[index]])), atr_definition: typeof atrDefinition === "string" ? atrDefinition : null };
    const single = new URLSearchParams({ rule: numericRuleToken({ field, operator: ">=", value: observed }) });
    return buildSearchChartEvidence({ ...chart, candles: candles.filter((bar) => candleDateKey(bar.date) <= selectedDate) },
      { ...facts!, source: historicalSource }, { ...analysis, asOf: selectedDate }, { ...options, kind: "", facts: [], setups: [] }, single,
      { values: historicalSource, resolvedDate: true }).items[0] || null;
  }));
  return { items: items.map((item, index) => ({ ...item,
    group: item.group || (item.id.startsWith("metric:") && NUMERIC_FIELD_CONFIG[item.id.split(":")[1] as NumericField]?.unit === "점" ? "scores" : item.id.startsWith("compare:") && item.id.includes(":cross_") ? "events" : "general"),
    // A searched shape keeps its saved event id, so the detail page draws one
    // legend entry when chart analysis lists the same event.
    overlay: item.overlay ? { ...item.overlay, id: item.patternKind && item.overlay.id ? item.overlay.id : item.id,
      color: item.overlay.color || item.overlay.measurements?.[0]?.color || item.overlay.slope?.color || item.overlay.paths[0]?.color || colors[index % colors.length],
      colorLineKey: item.overlay.measurements?.[0]?.lineKey || item.overlay.paths[0]?.lineKey,
      search: true } : null })), deferred };
}
