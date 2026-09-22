import type { PublicStockChart, PublicStockCandle } from "@shared/types/publicStocks";
import type { StockChartOverlay } from "@shared/components/StockPriceChart";
import { observedPatternOverlay } from "./patternOverlay";
import { PATTERN_LABELS, SETUP_LABELS, matchingPattern, patternStageLabel, displayPatternDate, candleDateKey,
  type PatternAnalysis, type PatternOptions } from "./patternPresentation";
import type { ChartFacts } from "./publishedAnalysis";

export type SearchChartEvidence = { id: string; label: string; explanation: string; overlay: StockChartOverlay | null };
const number = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
const positive = (value: unknown): value is number => number(value) && value > 0;
const price = (value: number) => value.toLocaleString("ko-KR", { maximumFractionDigits: 2 });
const pct = (value: number) => `${value.toFixed(2)}%`;
const maLabels: Record<string, string> = { current_price: "종가", ma5: "5일선", ma20: "20일선", ma60: "60일선", ma120: "120일선" };
const metricLabels: Record<string, string> = { current_price: "현재가", gap5: "5일선 거리", gap20: "20일선 거리", gap60: "60일선 거리",
  pullback20: "20거래일 최고 종가 대비 조정폭", rebound20: "20거래일 최저 종가 대비 반등폭",
  ma20_ma60_gap_pct: "20·60일선 간격", breakout_proximity_pct: "40일 박스 상단까지 거리", box_width_pct: "40일 박스 폭" };
const operators: Record<string, string> = { ">=": "이상", ">": "초과", "<=": "이하", "<": "미만" };
const colors = ["#2563eb", "#a16207", "#7c3aed", "#0f766e", "#be185d", "#475569"];
type Geometry = { actual: number; explanation: string; paths: StockChartOverlay["paths"]; marks: StockChartOverlay["marks"] };

/** Display evidence from saved observations and actual candles, never classify or rescore. */
export function buildSearchChartEvidence(chart: PublicStockChart | null | undefined, facts: ChartFacts | undefined,
  analysis: PatternAnalysis, options: PatternOptions, params: URLSearchParams) {
  const items: SearchChartEvidence[] = [], deferred: string[] = [];
  const candles = chart?.candles || [], last = candles[candles.length - 1];
  const source = facts?.source || {};
  const date = last?.date || "";
  const close = last?.close;
  const point = (bar: PublicStockCandle, value: number, label: string) => ({ date: bar.date, price: value, label });
  const current = (value: number, label: string) => ({ date, price: value, label });
  const fieldValue = (field: string, bar: PublicStockCandle | undefined) => field === "current_price" ? bar?.close : bar?.[field as keyof PublicStockCandle];
  const line = (field: string, bars = candles.slice(-60)) => ({ label: maLabels[field], points: bars.flatMap((bar) => {
    const value = fieldValue(field, bar); return positive(value) ? [{ date: bar.date, price: value }] : [];
  }) });
  const aligned = positive(close) && positive(source.current_price) && Math.abs(close - source.current_price) < 0.011
    && candleDateKey(analysis.asOf || "") === candleDateKey(date)
    && ["ma5", "ma20", "ma60", "ma120"].every((field) => !number(source[field])
      || number(fieldValue(field, last)) && Math.abs((fieldValue(field, last) as number) - (source[field] as number)) < 0.011);
  const geometry = (field: string): Geometry | null => {
    if (!last || !positive(close) || !aligned) return null;
    let actual: number, explanation: string;
    let paths: StockChartOverlay["paths"] = [], marks: StockChartOverlay["marks"] = [];
    if (field === "current_price") {
      actual = close; explanation = `종가 ${price(close)}원`;
      marks = [current(close, explanation)];
    } else if (["gap5", "gap20", "gap60", "ma20_ma60_gap_pct"].includes(field)) {
      const left = field === "ma20_ma60_gap_pct" ? "ma20" : "current_price";
      const right = field === "ma20_ma60_gap_pct" ? "ma60" : `ma${field.slice(3)}`;
      const a = fieldValue(left, last), b = fieldValue(right, last);
      if (!positive(a) || !positive(b)) return null;
      actual = (a - b) / b * 100;
      explanation = `${maLabels[left]} ${price(a)}원 · ${maLabels[right]} ${price(b)}원 · (${price(a)} − ${price(b)}) ÷ ${price(b)} = ${pct(actual)}`;
      paths = [line(right), ...(left !== "current_price" ? [line(left)] : []), { points: [current(a, ""), current(b, "")], boundary: true }];
      marks = [current(a, `${metricLabels[field]} ${pct(actual)}`)];
    } else if (field === "pullback20" || field === "rebound20") {
      const bars = candles.slice(-20);
      if (bars.length < 20 || bars.some((bar) => !positive(bar.close))) return null;
      const high = field === "pullback20";
      const extreme = bars.reduce((best, bar) => (high ? bar.close! >= best.close! : bar.close! <= best.close!) ? bar : best);
      actual = (high ? extreme.close! - close : close - extreme.close!) / extreme.close! * 100;
      explanation = `${displayPatternDate(bars[0].date)}~${displayPatternDate(date)} · ${high ? "최고" : "최저"} 종가 ${price(extreme.close!)}원 → 종가 ${price(close)}원 · ${high ? "조정" : "반등"} ${pct(actual)} (${high ? "최고" : "최저"} 종가 기준)`;
      paths = [line("current_price", bars), { points: [point(extreme, extreme.close!, ""), current(close, "")], boundary: true }];
      marks = [point(extreme, extreme.close!, high ? "20일 최고 종가" : "20일 최저 종가"), current(close, `${high ? "조정" : "반등"} ${pct(actual)}`)];
    } else if (field === "breakout_proximity_pct" || field === "box_width_pct") {
      const upper = source.box_upper, lower = source.box_lower;
      if (!positive(upper) || !positive(lower)) return null;
      actual = field === "box_width_pct" ? (upper - lower) / lower * 100 : (upper - close) / upper * 100;
      explanation = `박스 상단 ${price(upper)}원 · 하단 ${price(lower)}원 · ${metricLabels[field]} ${pct(actual)} (${field === "box_width_pct" ? "하단" : "상단"} 기준)`;
      paths = [upper, ...(field === "box_width_pct" ? [lower] : [])].map((level) => ({ boundary: true, points: [point(candles[Math.max(0, candles.length - 40)], level, ""), current(level, "")] }));
      marks = [current(field === "box_width_pct" ? upper : close, `${metricLabels[field]} ${pct(actual)}`)];
    } else return null;
    const expected = source[field];
    if (number(expected) && Math.abs(actual - expected) > 0.025) return null;
    return { actual, explanation, paths, marks };
  };
  const addGeometry = (id: string, label: string, value: Geometry | null) => items.push({ id, label,
    explanation: value?.explanation || "검색 기준과 일봉이 일치하는 자료가 필요합니다.",
    overlay: value ? { id, label, paths: value.paths, marks: value.marks } : null });

  for (const kind of [...new Set([options.kind, ...options.facts])].filter(Boolean) as Array<Exclude<PatternOptions["kind"], "">>) {
    const match = matchingPattern(analysis, { ...options, kind });
    const label = PATTERN_LABELS[kind], overlay = observedPatternOverlay(match);
    items.push({ id: `pattern:${kind}`, label, overlay,
      explanation: match ? `${patternStageLabel(match)} · ${displayPatternDate(match.eventDate)} 확인${match.volumeRatio !== null ? ` · 돌파일 거래량 ${match.volumeRatio.toFixed(2)}배` : ""}`
        : "검색에 해당한 패턴 좌표를 확인할 수 없습니다." });
  }
  const setupFields: Record<string, string[]> = { TIGHT_BASE: ["gap20", "pullback20"], BREAKOUT_READY: ["pullback20", "gap20"], EARLY_TURN: ["gap20", "gap60", "rebound20"], UP_CHANNEL: ["gap20"] };
  const setupProof: Record<string, Array<[string, string, string]>> = {
    TIGHT_BASE: [["gap20", "20일선 거리", "−2~+3%"], ["pullback20", "고점 대비 조정", "3~12%"], ["slope20", "20일 종가 기울기", ">0.02%"], ["slope60", "60일 종가 기울기", "≥0%"], ["atr", "ATR", "<1.8%"]],
    BREAKOUT_READY: [["pullback20", "고점 대비 조정", "0~4%"], ["gap20", "20일선 거리", "≥−1%"], ["slope20", "20일 종가 기울기", "≥0%"], ["slope60", "60일 종가 기울기", "≥0%"], ["vol_ratio", "5일/20일 평균 거래량", "≥0.9배"]],
    EARLY_TURN: [["gap20", "20일선 거리", "−2.5~+4%"], ["gap60", "60일선 거리", "≥−3%"], ["rebound20", "저점 대비 반등", "≥5%"], ["slope20", "20일 종가 기울기", ">0.03%"], ["slope60", "60일 종가 기울기", "≥0%"], ["atr", "ATR", "<3%"]],
    UP_CHANNEL: [["gap20", "20일선 거리", "−1.5~+8%"], ["slope20", "20일 종가 기울기", ">0.03%"], ["slope60", "60일 종가 기울기", ">0.01%"], ["atr", "ATR", "<3.8%"]],
  };
  for (const setup of options.setups) {
    const components = (setupFields[setup] || []).map(geometry);
    const available = facts?.status === "ok" && facts.setups.includes(setup) && components.length && components.every(Boolean);
    const label = SETUP_LABELS[setup], id = `setup:${setup}`;
    const proof = (setupProof[setup] || []).map(([field, name, criterion]) => `${name} ${number(source[field]) ? source[field].toFixed(4).replace(/0+$/, "").replace(/\.$/, "") : "미관측"}${field === "vol_ratio" ? "배" : "%"} (${criterion})`).join(" · ");
    items.push({ id, label, explanation: available ? `${setup === "EARLY_TURN" ? "이평선 혼조 · " : ""}${proof}\n차트: 이동평균선과 가격 위치` : "검색 기준과 일봉이 일치하는 자료가 필요합니다.",
      overlay: available ? { id, label, paths: components.flatMap((item) => item!.paths), marks: components.flatMap((item) => item!.marks) } : null });
  }
  for (const raw of [...new Set(params.getAll("rule"))]) {
    const [field, operator, threshold] = raw.split(":");
    if (!(field in metricLabels) || !(operator in operators) || !Number.isFinite(Number(threshold))) { deferred.push(raw); continue; }
    const unit = field === "current_price" ? "원" : "%";
    const label = `${metricLabels[field]} ${threshold}${unit} ${operators[operator]}`;
    const value = geometry(field);
    const criterionValue = number(source[field]) ? source[field] : value?.actual;
    const matches = value && number(criterionValue) && ({ ">=": criterionValue >= Number(threshold), ">": criterionValue > Number(threshold), "<=": criterionValue <= Number(threshold), "<": criterionValue < Number(threshold) }[operator]);
    addGeometry(`metric:${raw}`, label, matches ? value : null);
  }
  for (const raw of [...new Set(params.getAll("compare"))]) {
    const [left, operator, right] = raw.split(":");
    if (!(left in maLabels) || !(right in maLabels) || ![">", "<"].includes(operator)) { deferred.push(raw); continue; }
    const a = fieldValue(left, last), b = fieldValue(right, last);
    const label = `${maLabels[left]} ${operator === ">" ? "＞" : "＜"} ${maLabels[right]}`;
    const valid = aligned && positive(a) && positive(b) && (operator === ">" ? a > b : a < b);
    addGeometry(`compare:${raw}`, label, valid ? { actual: a! - b!, explanation: `${maLabels[left]} ${price(a as number)}원 · ${maLabels[right]} ${price(b as number)}원`,
      paths: [line(left), line(right)], marks: [current(a as number, label)] } : null);
  }
  return { items: items.map((item, index) => ({ ...item, overlay: item.overlay ? { ...item.overlay, id: item.id, color: colors[index % colors.length], search: true } : null })), deferred };
}
