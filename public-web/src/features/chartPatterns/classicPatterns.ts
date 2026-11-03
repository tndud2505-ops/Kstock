import type { PublicStockCandle } from "@shared/types/publicStocks";
import type { ComparisonEvidence } from "@shared/types/chartComparison";

/** Read-only educational chart geometry, independent of trading and scoring. */
export const CLASSIC_PATTERN_VERSION = "daily-geometry-v1";

import { PATTERN_LABELS, PATTERN_GROUPS, isStructureKind, GEOMETRY_LIMITS } from "./evidenceRegistry.ts";
export { PATTERN_LABELS, PATTERN_GROUPS, isStructureKind };
export type PatternKind = keyof typeof PATTERN_LABELS;
export type PatternStage = "structure" | "forming" | "confirmed" | "invalidated" | "returned" | "failed" | "reached" | "expired";
export type PatternOptions = {
  kind: PatternKind | "";
  facts: PatternKind[];
  setups: string[];
  lookback: 60 | 120 | 240;
  recent: 5 | 10 | 20;
  stage: "active" | Exclude<PatternStage, "structure">;
  volume: boolean;
};
export const DEFAULT_PATTERN_OPTIONS: PatternOptions = {
  kind: "", facts: [], setups: [], lookback: 120, recent: 10, stage: "active", volume: false,
};
export const SETUP_LABELS: Record<string, string> = {
  TIGHT_BASE: "눌림목 기본 조건", BREAKOUT_READY: "20일 최고 종가 근접 · 추세·거래량",
  EARLY_TURN: "단기 흐름 회복 조건", UP_CHANNEL: "종가 상승 추세 조건",
};
export const hasChartSelection = (options: PatternOptions) => Boolean(options.kind || options.facts.length || options.setups.length);
export function readPatternOptions(params: URLSearchParams): PatternOptions {
  const raw = params.get("shape") || "";
  const kind = Object.prototype.hasOwnProperty.call(PATTERN_LABELS, raw) ? raw as PatternKind : "";
  const lookback = Number(params.get("shape_window"));
  const recent = Number(params.get("shape_recent"));
  const stage = params.get("shape_stage");
  return {
    kind, lookback: lookback === 60 || lookback === 240 ? lookback : 120,
    facts: [...new Set(params.getAll("chart_fact").filter((value) => isStructureKind(value as PatternKind)))] as PatternKind[],
    setups: [...new Set(params.getAll("setup").filter((value) => Object.prototype.hasOwnProperty.call(SETUP_LABELS, value)))],
    recent: recent === 5 || recent === 20 ? recent : 10,
    stage: ["confirmed", "forming", "invalidated", "returned", "failed", "reached", "expired"].includes(stage ?? "") ? stage as PatternOptions["stage"] : "active",
    volume: params.get("shape_volume") === "1",
  };
}

/** Touch only this feature's keys; keep all existing scanner conditions intact. */
export function writePatternOptions(params: URLSearchParams, options: PatternOptions) {
  ["shape", "shape_window", "shape_recent", "shape_stage", "shape_volume", "chart_fact", "setup"].forEach((key) => params.delete(key));
  if (!hasChartSelection(options)) return params;
  if (options.kind) params.set("shape", options.kind);
  options.facts.forEach((value) => params.append("chart_fact", value));
  options.setups.forEach((value) => params.append("setup", value));
  params.set("shape_window", String(options.lookback));
  params.set("shape_recent", String(options.recent));
  if (options.stage !== "active") params.set("shape_stage", options.stage);
  if (options.volume) params.set("shape_volume", "1");
  return params;
}

export type PatternPoint = { date: string; price: number; label: string };
export type PatternGuide = { label: string; from: PatternPoint; to: PatternPoint };
export type PatternMatch = {
  comparisonEvidence?: ComparisonEvidence;
  comparisonState?: string;
  scoreContribution?: number;
  id: string; kind: PatternKind; stage: PatternStage; direction: "up" | "down" | "neutral";
  asOf: string; startDate: string; knownAt: string; eventDate: string;
  barsAgo: number; breakoutDate: string | null; volumeRatio: number | null;
  points: PatternPoint[]; trace: PatternPoint[]; guides: PatternGuide[]; breakout: PatternPoint | null;
  explanation: string;
};
export type PatternObservation = Pick<PatternMatch, "id" | "kind" | "stage" | "direction" | "asOf" | "startDate" | "knownAt" | "eventDate" | "barsAgo" | "breakoutDate" | "volumeRatio" | "comparisonState" | "scoreContribution">;
export type PatternAnalysis<T extends PatternObservation = PatternMatch> = {
  status: "ok" | "insufficient" | "invalid"; reason: string; bars: number;
  asOf: string | null; matches: T[];
};
export type Bar = { date: string; open: number; high: number; low: number; close: number; volume: number | null };
export type Pivot = { i: number; price: number; side: "high" | "low"; known: number };
export type Line = { a: number; b: number };
const at = (line: Line, i: number) => line.a + line.b * i;
const lineThrough = (a: Pivot, b: Pivot): Line => ({ b: (b.price - a.price) / (b.i - a.i), a: a.price - ((b.price - a.price) / (b.i - a.i)) * a.i });
const flat = (price: number): Line => ({ a: price, b: 0 });
const mean = (values: number[]) => values.reduce((sum, value) => sum + value, 0) / values.length;
const positive = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value) && value > 0;

export function candleDateKey(date: string): string {
  const text = String(date).slice(0, 10).replace(/-/g, "");
  if (!/^\d{8}$/.test(text)) return "";
  const iso = `${text.slice(0, 4)}-${text.slice(4, 6)}-${text.slice(6, 8)}`;
  const time = Date.parse(`${iso}T00:00:00Z`);
  return Number.isFinite(time) && new Date(time).toISOString().slice(0, 10) === iso ? text : "";
}
export const displayPatternDate = (date: string | null | undefined) => {
  const key = date ? candleDateKey(date) : "";
  return key ? `${key.slice(0, 4)}.${key.slice(4, 6)}.${key.slice(6, 8)}` : "날짜 없음";
};

/** Right-side bars must exist first. Skip outside bars with ambiguous intraday order. */
export function pivots(bars: Bar[], radius: number): Pivot[] {
  const result: Pivot[] = [];
  for (let i = radius; i < bars.length - radius; i += 1) {
    const left = bars.slice(i - radius, i), right = bars.slice(i + 1, i + radius + 1), bar = bars[i];
    const high = left.every((b) => bar.high >= b.high) && right.every((b) => bar.high > b.high);
    const low = left.every((b) => bar.low <= b.low) && right.every((b) => bar.low < b.low);
    if (high === low) continue;
    const next: Pivot = { i, price: high ? bar.high : bar.low, side: high ? "high" : "low", known: i + radius };
    const previous = result[result.length - 1];
    if (previous?.side === next.side) {
      if ((high && next.price >= previous.price) || (low && next.price <= previous.price)) result[result.length - 1] = next;
    } else result.push(next);
  }
  return result;
}

export function volumeAt(bars: Bar[], index: number): number | null {
  if (index < 20 || bars[index].volume === null) return null;
  const history = bars.slice(index - 20, index).map((bar) => bar.volume);
  if (history.some((v) => v === null)) return null;
  const average = mean(history as number[]);
  return average > 0 ? bars[index].volume! / average : null;
}

function priorTrend(bars: Bar[], first: Pivot, direction: 1 | -1, height: number) {
  if (first.i < 8) return false;
  const start = mean(bars.slice(first.i - 8, first.i - 5).map((bar) => bar.close));
  return (start - first.price) * direction >= Math.max(height * 0.6, first.price * 0.025);
}

function makeMatch(
  bars: Bar[], kind: PatternKind, points: Pivot[], upper: Line | null, lower: Line | null,
  expected: 1 | -1 | 0, description: string, structure = false, sink?: CandidateSink, poleStart?: number,
): PatternMatch | null {
  const first = points[0], last = points[points.length - 1], n = bars.length - 1;
  const known = Math.max(...points.map((p) => p.known));
  if (known > n) return null;
  if (!structure) sink?.({ kind, points, upper, lower, expected, poleStart });
  let stage: PatternStage = structure ? "structure" : "forming";
  let event = structure ? n : known;
  let breakoutIndex: number | null = null;
  let direction: 1 | -1 | 0 = structure ? expected : 0;
  // A close can cross before the right-side pivot is confirmed. Keep BOTH dates;
  // do not pretend the whole shape was recognisable on that earlier close.
  if (!structure) for (let i = last.i + 1; i <= n; i += 1) {
    if (stage === "forming" && upper && lower && at(upper, i) <= at(lower, i)) return null;
    const up = upper && bars[i].close > at(upper, i) * 1.005;
    const down = lower && bars[i].close < at(lower, i) * 0.995;
    if (stage === "forming" && (up || down)) {
      direction = up ? 1 : -1;
      breakoutIndex = i;
      event = Math.max(i, known);
      stage = expected !== 0 && direction !== expected ? "invalidated" : "confirmed";
    } else if (stage === "confirmed") {
      // Freeze the crossed level at the breakout date. Extending a triangle
      // past its apex would otherwise manufacture success or hide later failure.
      const crossedLine = direction === 1 ? upper : lower;
      const crossedLevel = crossedLine && breakoutIndex !== null ? at(crossedLine, breakoutIndex) : null;
      const returned = direction === 1
        ? crossedLevel !== null && bars[i].close < crossedLevel * 0.995
        : crossedLevel !== null && bars[i].close > crossedLevel * 1.005;
      if (returned) { stage = "invalidated"; event = Math.max(i, known); }
    }
  }
  const point = (i: number, price: number, label: string): PatternPoint => ({ date: bars[i].date, price, label });
  const guides: PatternGuide[] = [];
  const neckline = ["double_bottom", "double_top", "head_shoulders", "inverse_head_shoulders"].includes(kind);
  let lineEnd = n;
  if (upper && lower && upper.b < lower.b) lineEnd = Math.min(n, Math.floor((upper.a - lower.a) / (lower.b - upper.b)));
  for (const [line, label] of [[upper, neckline && expected === 1 ? "목선" : "저항선"], [lower, neckline && expected === -1 ? "목선" : "지지선"]] as const) {
    if (line && lineEnd >= first.i && at(line, lineEnd) > 0) guides.push({ label, from: point(first.i, at(line, first.i), label), to: point(lineEnd, at(line, lineEnd), label) });
  }
  const names = kind.includes("head_shoulders")
    ? ["왼쪽 어깨", "목선 1", "머리", "목선 2", "오른쪽 어깨"]
    : kind === "double_bottom" ? ["1차 바닥", "목선", "2차 바닥"]
      : kind === "double_top" ? ["1차 고점", "목선", "2차 고점"] : [];
  const observedPoints = points.map((p, i) => point(p.i, p.price, names[i] || (p.side === "high" ? "고점" : "저점")));
  const trace = [...observedPoints];
  // Include REAL outer legs, so W/H&S is not drawn as only its middle zigzag.
  if (neckline && first.i >= 8) trace.unshift(point(first.i - 8, bars[first.i - 8].close, "선행 종가"));
  const tail = breakoutIndex ?? n;
  if (!structure && tail > last.i) trace.push(point(tail, bars[tail].close, "관측 종가"));
  return {
    id: `${CLASSIC_PATTERN_VERSION}:${kind}:${bars[first.i].date}:${bars[last.i].date}:${stage}`,
    kind, stage, direction: direction === 1 ? "up" : direction === -1 ? "down" : "neutral",
    asOf: bars[n].date, startDate: bars[first.i].date, knownAt: bars[known].date,
    eventDate: bars[event].date, barsAgo: n - event,
    breakoutDate: breakoutIndex === null ? null : bars[breakoutIndex].date,
    volumeRatio: breakoutIndex === null ? null : volumeAt(bars, breakoutIndex),
    points: observedPoints, trace,
    guides,
    breakout: breakoutIndex === null ? null : point(breakoutIndex, bars[breakoutIndex].close, "종가 경계 통과"),
    explanation: description,
  };
}

function reversalMatches(bars: Bar[], ps: Pivot[], sink?: CandidateSink): PatternMatch[] {
  const found: PatternMatch[] = [];
  for (let end = 2; end < ps.length; end += 1) {
    const triple = ps.slice(end - 2, end + 1), [a, b, c] = triple;
    const span = c.i - a.i, side = a.side === "low" ? 1 : -1;
    const height = (b.price - mean([a.price, c.price])) * side;
    if (span >= 10 && span <= 90 && Math.min(b.i - a.i, c.i - b.i) >= 3
      && Math.max(b.i - a.i, c.i - b.i) / Math.min(b.i - a.i, c.i - b.i) <= 3
      && height >= a.price * 0.03 && Math.abs(a.price - c.price) <= GEOMETRY_LIMITS.doubleTolerance(a.price, height)
      && priorTrend(bars, a, side, height)) {
      const neck = flat(b.price), opposite = flat(side === 1 ? Math.min(a.price, c.price) : Math.max(a.price, c.price));
      const match = makeMatch(bars, side === 1 ? "double_bottom" : "double_top", triple,
        side === 1 ? neck : opposite, side === 1 ? opposite : neck, side,
        "선행 추세 뒤 비슷한 두 극점과 가운데 목선을 확인합니다. W/M 모양만으로 돌파를 확정하지 않습니다.", false, sink);
      if (match) found.push(match);
    }
    if (end < 4) continue;
    const five = ps.slice(end - 4, end + 1), [s1, n1, head, n2, s2] = five;
    const sign = s1.side === "low" ? 1 : -1, neck = lineThrough(n1, n2);
    const headHeight = (at(neck, head.i) - head.price) * sign;
    const shoulderDepth = Math.min((at(neck, s1.i) - s1.price) * sign, (at(neck, s2.i) - s2.price) * sign);
    if (s2.i - s1.i < 16 || s2.i - s1.i > 100 || headHeight < head.price * 0.04
      || shoulderDepth < headHeight * GEOMETRY_LIMITS.prominenceMin || shoulderDepth > headHeight * 0.85
      || Math.abs(s1.price - s2.price) > GEOMETRY_LIMITS.shoulderTolerance(head.price, headHeight)
      || Math.min((s1.price - head.price) * sign, (s2.price - head.price) * sign) < headHeight * GEOMETRY_LIMITS.prominenceMin
      || Math.abs(n1.price - n2.price) > headHeight * 0.4
      || Math.max(head.i - s1.i, s2.i - head.i) / Math.min(head.i - s1.i, s2.i - head.i) > 3
      || !priorTrend(bars, s1, sign, headHeight)) continue;
    const opposite = flat(sign === 1 ? Math.min(s1.price, s2.price) : Math.max(s1.price, s2.price));
    const match = makeMatch(bars, sign === 1 ? "inverse_head_shoulders" : "head_shoulders", five,
      sign === 1 ? neck : opposite, sign === 1 ? opposite : neck, sign,
      "양 어깨보다 뚜렷한 머리, 두 중간 극점을 이은 목선, 선행 추세를 함께 확인합니다.", false, sink);
    if (match) found.push(match);
  }
  return found;
}

function boundedMatches(bars: Bar[], ps: Pivot[], short: boolean, sink?: CandidateSink): PatternMatch[] {
  const found: PatternMatch[] = [];
  for (let end = 3; end < ps.length; end += 1) for (const size of [4, 5, 6]) {
    if (end + 1 < size) continue;
    const points = ps.slice(end + 1 - size, end + 1), first = points[0], last = points[points.length - 1];
    const span = last.i - first.i;
    if (span < (short ? 6 : 12) || span > (short ? 20 : 70)) continue;
    const highs = points.filter((p) => p.side === "high"), lows = points.filter((p) => p.side === "low");
    const upper = lineThrough(highs[0], highs[highs.length - 1]), lower = lineThrough(lows[0], lows[lows.length - 1]);
    const width = at(upper, first.i) - at(lower, first.i), endWidth = at(upper, last.i) - at(lower, last.i);
    const reference = bars[first.i].close;
    if (width < reference * 0.03 || endWidth <= 0) continue;
    const tol = GEOMETRY_LIMITS.boundaryTolerance(reference, width);
    if (points.some((p) => Math.abs(p.price - at(p.side === "high" ? upper : lower, p.i)) > tol)) continue;
    // Lines through four points alone are insufficient: inspect all intervening bars.
    if (bars.slice(first.i, last.i + 1).some((bar, j) => bar.high > at(upper, first.i + j) + tol || bar.low < at(lower, first.i + j) - tol)) continue;
    const upperMove = upper.b * span, lowerMove = lower.b * span;
    const flatLimit = GEOMETRY_LIMITS.boundaryTolerance(reference, width);
    const upperFlat = Math.abs(upperMove) <= flatLimit, lowerFlat = Math.abs(lowerMove) <= flatLimit;
    const contraction = endWidth / width;
    const symmetrical = upperMove < -flatLimit && lowerMove > flatLimit && contraction <= 0.8 && contraction >= 0.2;
    let kind: PatternKind | null = null, expected: 1 | -1 | 0 = 0;
    if (!short) {
      if (symmetrical) kind = "symmetrical_triangle";
      else if (upperFlat && lowerMove > flatLimit && contraction <= 0.8 && contraction >= 0.2) kind = "ascending_triangle";
      else if (lowerFlat && upperMove < -flatLimit && contraction <= 0.8 && contraction >= 0.2) kind = "descending_triangle";
      else if (upperFlat && lowerFlat && contraction >= 0.7 && contraction <= 1.3) kind = "range";
    } else {
      expected = first.side === "high" ? 1 : -1;
      if (first.i < 8) continue;
      const start = Math.max(0, first.i - 15);
      const previous = bars.slice(start, first.i - 4);
      let poleStart = start;
      for (let i = 1; i < previous.length; i += 1) {
        if ((previous[i].close - bars[poleStart].close) * expected < 0) poleStart = start + i;
      }
      const impulse = (first.price - bars[poleStart].close) * expected;
      const net = (bars[first.i].close - bars[poleStart].close) * expected;
      const travel = bars.slice(poleStart + 1, first.i + 1).reduce((sum, bar, i) => sum + Math.abs(bar.close - bars[poleStart + i].close), 0);
      const retracement = expected === 1
        ? first.price - Math.min(...bars.slice(first.i, last.i + 1).map((bar) => bar.low))
        : Math.max(...bars.slice(first.i, last.i + 1).map((bar) => bar.high)) - first.price;
      if (net < bars[poleStart].close * 0.08 || travel <= 0 || net / travel < 0.6 || retracement > impulse * GEOMETRY_LIMITS.rollbackFraction) continue;
      const parallel = Math.abs(upperMove - lowerMove) <= width * GEOMETRY_LIMITS.parallelFraction && contraction >= 0.65 && contraction <= 1.35;
      const counterTrend = upperMove * expected <= flatLimit && lowerMove * expected <= flatLimit;
      if (symmetrical) kind = expected === 1 ? "bull_pennant" : "bear_pennant";
      else if (parallel && counterTrend) kind = expected === 1 ? "bull_flag" : "bear_flag";
      if (kind) {
        const match = makeMatch(bars, kind, points, upper, lower, expected,
          "직전 5~15봉의 8% 이상 급변 뒤 6~20봉 조정입니다. 깃발은 평행 경계, 페넌트는 수렴 경계와 조정폭을 함께 검사합니다.", false, sink, poleStart);
        if (match) {
          match.points.unshift({ date: bars[poleStart].date, price: bars[poleStart].close, label: "깃대 시작" });
          match.trace.unshift({ date: bars[poleStart].date, price: bars[poleStart].close, label: "깃대 시작" });
          match.startDate = bars[poleStart].date;
          found.push(match);
        }
      }
      continue;
    }
    if (kind) {
      const match = makeMatch(bars, kind, points, upper, lower, expected,
        kind === "range" ? "반복된 고점·저점과 거의 수평인 두 경계입니다. 관측점을 이은 경계는 허용폭 안에서 약간 기울 수 있으며 기존 분위수 박스 지표와는 별개입니다."
          : "각 경계를 두 번 이상 접촉하고 변동폭이 줄어드는지 검사합니다. 돌파 방향은 미리 고정하지 않습니다.", false, sink);
      if (match) found.push(match);
    }
  }
  return found;
}

function structuralMatches(bars: Bar[], ps: Pivot[]): PatternMatch[] {
  const found: PatternMatch[] = [], n = bars.length - 1;
  for (const side of ["high", "low"] as const) {
    const points = ps.filter((p) => p.side === side);
    for (let j = points.length - 1; j >= 1; j -= 1) {
      const b = points[j];
      for (let i = j - 1; i >= 0; i -= 1) {
        const a = points[i], level = mean([a.price, b.price]);
        if (b.i - a.i < 5 || n - b.known > 20 || Math.abs(a.price - b.price) / level > 0.015) continue;
        const distance = side === "low" ? (bars[n].close - level) / level : (level - bars[n].close) / level;
        if (distance < 0 || distance > 0.02) continue;
        if (bars.slice(a.i).some((bar) => side === "low" ? bar.close < level * 0.98 : bar.close > level * 1.02)) continue;
        const match = makeMatch(bars, side === "low" ? "support" : "resistance", [a, b],
          side === "high" ? flat(level) : null, side === "low" ? flat(level) : null, 0,
          "5봉 이상 떨어진 두 접점이 1.5% 이내이고 최근 종가가 해당 가격대의 안쪽 2% 이내입니다. 지지·저항의 보장은 아닙니다.", true);
        if (match) found.push(match);
        break;
      }
      if (found.some((m) => m.kind === (side === "low" ? "support" : "resistance"))) break;
    }
  }
  const highs = ps.filter((p) => p.side === "high").slice(-3), lows = ps.filter((p) => p.side === "low").slice(-3);
  if (highs.length === 3 && lows.length === 3) for (const sign of [1, -1] as const) {
    const progressing = (points: Pivot[]) => points.slice(1).every((p, i) => (p.price - points[i].price) * sign >= points[i].price * GEOMETRY_LIMITS.trendStep);
    if (!progressing(highs) || !progressing(lows)) continue;
    if (sign === 1 ? bars[n].close < lows[2].price : bars[n].close > highs[2].price) continue;
    const points = [...highs, ...lows].sort((a, b) => a.i - b.i);
    if (n - points[points.length - 1].known > 20) continue;
    const match = makeMatch(bars, sign === 1 ? "uptrend" : "downtrend", points,
      lineThrough(highs[1], highs[2]), lineThrough(lows[1], lows[2]), sign,
      "최근 확정 고점 3개와 저점 3개가 각각 같은 방향으로 이동합니다. 회귀 기울기만으로 판정한 채널 지표와는 다릅니다.", true);
    if (match) {
      // A trend line is supported by its own two anchors, not the first pivot
      // of the other side. Do not back-project steep lines into negative prices.
      match.guides = match.guides.flatMap((guide) => {
        const anchors = guide.label === "저항선" ? highs : lows;
        const start = anchors[1];
        if (bars.findIndex((bar) => bar.date === guide.to.date) < start.i) return [];
        return [{ ...guide, from: { date: bars[start.i].date, price: start.price, label: guide.label } }];
      });
      found.push(match);
    }
  }
  return found;
}

/** Prefix-safe: no candle after asOf participates, including right-side confirmation. */
export function analyzeClassicPatterns(raw: PublicStockCandle[] | undefined, lookback: number = 120, asOf?: string): PatternAnalysis {
  if (![60, 120, 240].includes(lookback)) return { status: "invalid", reason: "지원하지 않는 분석 기간", bars: 0, asOf: null, matches: [] };
  return analyzeGeometryWindow(raw, lookback, asOf);
}

/** Display-only interval analysis; the daily scanner keeps its original windows. */
export function analyzeGeometryWindow(raw: PublicStockCandle[] | undefined, lookback: number, asOf?: string): PatternAnalysis {
  const fail = (status: PatternAnalysis["status"], reason: string, bars = 0, date: string | null = null): PatternAnalysis => ({ status, reason, bars, asOf: date, matches: [] });
  if (!Number.isInteger(lookback) || lookback < 40 || lookback > 240) return fail("invalid", "지원하지 않는 분석 기간");
  if (!Array.isArray(raw)) return fail("insufficient", "공개 일봉 없음");
  const cutoff = asOf ? candleDateKey(asOf) : "";
  if (asOf && !cutoff) return fail("invalid", "기준일 형식 오류");
  const input = cutoff ? raw.filter((bar) => candleDateKey(bar.date) <= cutoff) : raw;
  const available = input.length, lastDate = input[input.length - 1]?.date ?? null;
  if (available < lookback) return fail("insufficient", `${lookback}봉 필요 · ${available}봉 보유`, available, lastDate);
  const window = input.slice(-lookback), bars: Bar[] = [];
  let previousDate = "";
  for (const bar of window) {
    const date = candleDateKey(bar.date);
    if (!date || date <= previousDate) return fail("invalid", "일봉 날짜 중복·정렬·형식 오류", available, lastDate);
    previousDate = date;
    if (![bar.open, bar.high, bar.low, bar.close].every(positive)) return fail("invalid", "시가·고가·저가·종가 누락 또는 비정상", available, lastDate);
    const { open, high, low, close } = bar as Bar;
    if (high < Math.max(open, close, low) || low > Math.min(open, close, high)) return fail("invalid", "일봉 고가·저가 관계 오류", available, lastDate);
    bars.push({ date: bar.date, open, high, low, close,
      volume: typeof bar.volume === "number" && Number.isFinite(bar.volume) && bar.volume >= 0 ? bar.volume : null });
  }
  const ps = pivots(bars, 3);
  const matches = [...structuralMatches(bars, ps), ...reversalMatches(bars, ps),
    ...boundedMatches(bars, ps, false), ...boundedMatches(bars, pivots(bars, 2), true)];
  const unique = new Map(matches.map((match) => [match.id, match]));
  return { status: "ok", reason: "", bars: available, asOf: lastDate,
    matches: [...unique.values()].sort((a, b) => a.barsAgo - b.barsAgo || b.startDate.localeCompare(a.startDate) || a.id.localeCompare(b.id)) };
}

export function matchingPattern<T extends PatternObservation>(analysis: PatternAnalysis<T> | null | undefined, options: PatternOptions): T | null {
  if (!options.kind || analysis?.status !== "ok") return null;
  return analysis.matches.find((match) => match.kind === options.kind
    && match.barsAgo < options.recent
    && (isStructureKind(options.kind) ? !["failed", "expired"].includes(match.stage) : (options.stage === "active" ? !["invalidated", "failed", "reached", "expired"].includes(match.stage) : match.stage === options.stage))
    && (isStructureKind(options.kind) || !options.volume || (match.stage === "confirmed" && match.volumeRatio !== null && match.volumeRatio >= 1.5))) ?? null;
}

export function patternStageLabel(match: Pick<PatternObservation, "stage" | "direction" | "comparisonState">): string {
  if (match.comparisonState) return match.comparisonState;
  if (match.stage === "structure") return "형태 관찰";
  if (match.stage === "forming") return "돌파 전 후보";
  if (match.stage === "invalidated") return "이탈·되돌림으로 무효";
  return match.direction === "up" ? "상방 종가 돌파 확인" : "하방 종가 이탈 확인";
}

/** Raw eligible geometry, before the legacy lifecycle/filtering can discard it. */
export type GeometryCandidate = { kind: PatternKind; points: Pivot[]; upper: Line | null; lower: Line | null; expected: -1 | 0 | 1; poleStart?: number };
type CandidateSink = (candidate: GeometryCandidate) => void;
export function collectGeometryCandidates(bars: Bar[], sink: CandidateSink) {
  const ps = pivots(bars, 3);
  reversalMatches(bars, ps, sink);
  boundedMatches(bars, ps, false, sink);
  boundedMatches(bars, pivots(bars, 2), true, sink);
}
