import type { PublicStockCandle } from "@shared/types/publicStocks";
import type { ChartComparison, ComparisonEvidence, ComparisonPhase, ComparisonGeometry } from "@shared/types/chartComparison";
import { analyzeClassicPatterns, candleDateKey, collectGeometryCandidates, pivots, volumeAt,
  type Bar, type GeometryCandidate, type Line, type Pivot } from "./classicPatterns.ts";
import { COMPARISON_POLICY, EVIDENCE_REGISTRY, GEOMETRY_LIMITS as limits, type EvidenceDefinition } from "./evidenceRegistry.ts";

const clamp = (x: number, max = 1) => Math.max(0, Math.min(max, x));
const mean = (xs: number[]) => xs.reduce((a, b) => a + b, 0) / xs.length;
const at = (line: Line, i: number) => line.a + line.b * i;
const definition = (id: string): EvidenceDefinition | undefined => (EVIDENCE_REGISTRY as Record<string, EvidenceDefinition>)[id];
export const freshness = (age: number) => clamp((20 - age) / 15);
const efficiency = (bars: Bar[], start: number, end: number) => {
  const travel = bars.slice(start + 1, end + 1).reduce((sum, b, j) => sum + Math.abs(b.close - bars[start + j].close), 0);
  return Math.abs(bars[end].close - bars[start].close) / travel;
};
export function wilderATR(bars: Bar[]): number[] {
  let average = 0;
  return bars.map((bar, i) => {
    const tr = Math.max(bar.high - bar.low, i ? Math.abs(bar.high - bars[i - 1].close) : 0, i ? Math.abs(bar.low - bars[i - 1].close) : 0);
    if (i < 14) average += tr / 14;
    else average = (average * 13 + tr) / 14;
    return i < 13 ? NaN : average;
  });
}
const eventId = (bars: Bar[], c: GeometryCandidate) => [c.kind,
  ...c.points.map(p => `${bars[p.i].date}:${p.side}:${p.price}`),
  ...(c.poleStart === undefined ? [] : [`pole:${bars[c.poleStart].date}:${bars[c.poleStart].close}`])].join("|");

function geometry(bars: Bar[], ps: Pivot[], upper: Line | null, lower: Line | null, breakout: number | null = null, poleStart?: number, kind = ""): ComparisonGeometry {
  const first = ps[0], last = ps[ps.length - 1], point = (i: number, price: number, label: string) => ({ date: bars[i].date, price, label });
  const names = kind.includes("head_shoulders") ? ["왼쪽 어깨", "목선 1", "머리", "목선 2", "오른쪽 어깨"]
    : kind === "double_bottom" ? ["1차 바닥", "목선", "2차 바닥"] : kind === "double_top" ? ["1차 고점", "목선", "2차 고점"] : [];
  const points = ps.map((p, i) => point(p.i, p.price, names[i] || (p.side === "high" ? "고점" : "저점")));
  const trace = [...points];
  if (names.length && first.i >= 8) trace.unshift(point(first.i - 8, bars[first.i - 8].close, "선행 종가"));
  if (poleStart !== undefined) trace.unshift(point(poleStart, bars[poleStart].close, "깃대 시작"));
  if (breakout !== null && breakout > last.i) trace.push(point(breakout, bars[breakout].close, "종가 경계 통과"));
  let end = bars.length - 1;
  if (upper && lower && upper.b < lower.b) end = Math.min(end, Math.floor((upper.a - lower.a) / (lower.b - upper.b)));
  const guides = ([ [upper, "저항선"], [lower, "지지선"] ] as const).flatMap(([line, label]) =>
    line && end >= first.i && at(line, end) > 0 ? [{ label, from: point(first.i, at(line, first.i), label), to: point(end, at(line, end), label) }] : []);
  return { points, trace, guides, breakout: breakout === null ? null : point(breakout, bars[breakout].close, "종가 경계 통과") };
}

/** Quantities from the eligible geometry, before any subsequent price action. */
export function candidateFit(bars: Bar[], c: GeometryCandidate) {
  const spec = definition(c.kind), p = c.points, first = p[0], last = p[p.length - 1];
  const sign = c.expected, raw: Record<string, number | string | null> = {};
  let height = NaN, components: Record<string, number> = {};
  if (spec?.evaluator === "double") {
    height = Math.abs(p[1].price - mean([first.price, last.price]));
    const tolerance = limits.doubleTolerance(first.price, height);
    raw.tolerance = tolerance; raw.height = height;
    raw.priceDifference = Math.abs(first.price - last.price);
    components = { similarity: 1 - Number(raw.priceDifference) / tolerance,
      timeBalance: Math.min(p[1].i - first.i, last.i - p[1].i) / Math.max(p[1].i - first.i, last.i - p[1].i),
      priorEfficiency: efficiency(bars, first.i - 8, first.i) };
  } else if (spec?.evaluator === "shoulders") {
    const neck = sign === 1 ? c.upper! : c.lower!;
    height = Math.abs(at(neck, p[2].i) - p[2].price);
    const tolerance = limits.shoulderTolerance(p[2].price, height);
    const prominence = Math.min((first.price - p[2].price) * sign, (last.price - p[2].price) * sign) / height;
    raw.tolerance = tolerance; raw.height = height; raw.prominence = prominence;
    components = { shoulderSimilarity: 1 - Math.abs(first.price - last.price) / tolerance,
      headProminence: (prominence - limits.prominenceMin) / (limits.prominenceMax - limits.prominenceMin),
      timeBalance: Math.min(p[2].i - first.i, last.i - p[2].i) / Math.max(p[2].i - first.i, last.i - p[2].i) };
  } else if (c.upper && c.lower) {
    const width = at(c.upper, first.i) - at(c.lower, first.i), endWidth = at(c.upper, last.i) - at(c.lower, last.i);
    const tolerance = limits.boundaryTolerance(bars[first.i].close, width), span = last.i - first.i;
    const upperMove = c.upper.b * span, lowerMove = c.lower.b * span;
    const error = mean(p.map(pivot => Math.abs(pivot.price - at(pivot.side === "high" ? c.upper! : c.lower!, pivot.i))));
    const fit = 1 - error / tolerance;
    const contacts = Math.min(p.filter(p => p.side === "high").length, p.filter(p => p.side === "low").length);
    const contraction = (1 - endWidth / width) / 0.8;
    raw.width = width; raw.endWidth = endWidth; raw.tolerance = tolerance; raw.boundaryError = error;
    raw.contacts = contacts; raw.upperMove = upperMove; raw.lowerMove = lowerMove;
    height = width;
    if (spec?.evaluator === "flag" || spec?.evaluator === "pennant") {
      const start = c.poleStart!;
      height = (first.price - bars[start]?.close) * sign;
      const correction = bars.slice(first.i, last.i + 1);
      const retracement = sign === 1 ? first.price - Math.min(...correction.map(b => b.low)) : Math.max(...correction.map(b => b.high)) - first.price;
      raw.poleHeight = height; raw.poleStart = bars[start]?.date ?? null; raw.retracement = retracement;
      components = spec.evaluator === "flag" ? {
        poleEfficiency: efficiency(bars, start, first.i), parallelism: 1 - Math.abs(upperMove - lowerMove) / (width * limits.parallelFraction),
        rollback: 1 - retracement / (height * limits.rollbackFraction),
      } : { poleEfficiency: efficiency(bars, start, first.i), boundaryFit: fit, contraction };
    } else components = spec?.evaluator === "range"
      ? { boundaryFit: fit, horizontality: 1 - Math.max(Math.abs(upperMove), Math.abs(lowerMove)) / tolerance, contacts: (contacts - 1) / 2 }
      : { boundaryFit: fit, contacts: (contacts - 1) / 2, contraction };
  }
  const values = Object.values(components);
  const valid = values.length > 0 && values.every(Number.isFinite) && Number.isFinite(height) && height > 0;
  components = Object.fromEntries(Object.entries(components).map(([key, value]) => [key, Number.isFinite(value) ? clamp(value) : 0]));
  return { quality: valid ? mean(Object.values(components)) : null, components, raw, height };
}

/** Completed-close lifecycle. Targets/failure landmarks freeze at the first break. */
export function evaluateCandidate(bars: Bar[], c: GeometryCandidate): ComparisonEvidence {
  const spec = definition(c.kind), p = c.points, last = p[p.length - 1], n = bars.length - 1;
  const known = Math.max(...p.map(p => p.known)), fit = candidateFit(bars, c);
  let phase: ComparisonPhase = "forming", direction: number = c.expected;
  let breakoutIndex: number | null = null, breakoutLevel: number | null = null, target: number | null = null, failureLevel: number | null = null;
  let frozenOpposite: number | null = null, terminalAt: string | null = null;
  const evaluator = spec?.evaluator;
  const terminal = () => phase === "failed" || phase === "reached" || phase === "expired";
  for (let i = last.i + 1; i <= n; i += 1) {
    const close = bars[i].close;
    // Expiry is an event, not just today's faded weight. Once ended, a later
    // breakout of these same anchors must not resurrect the observation.
    if (i >= known && freshness(i - Math.max(known, breakoutIndex ?? known)) === 0) {
      phase = "expired"; terminalAt = bars[i].date; break;
    }
    if (breakoutIndex === null) {
      if ((evaluator === "triangle" || evaluator === "pennant") && c.upper && c.lower && at(c.upper, i) <= at(c.lower, i)) phase = "expired";
      if (evaluator === "flag") {
        // Only earlier candles define the correction extremum. Including today's
        // low/high would make a completed-close breach impossible to observe.
        const correction = bars.slice(p[0].i, i);
        const extreme = c.expected === 1 ? Math.min(...correction.map(b => b.low)) : Math.max(...correction.map(b => b.high));
        if ((close - extreme) * c.expected < 0
          || (p[0].price - close) * c.expected > fit.height * limits.rollbackFraction) {
          failureLevel = extreme; phase = "failed";
        }
      }
      // Reversal failure is the second extremum / right shoulder, not the old outer boundary.
      if ((evaluator === "double" || evaluator === "shoulders") && (close - last.price) * c.expected < 0) phase = "failed";
      if (!terminal()) {
        const up = c.upper && close > at(c.upper, i), down = c.lower && close < at(c.lower, i);
        if (up || down) {
          direction = up ? 1 : -1;
          breakoutIndex = i; breakoutLevel = at(direction === 1 ? c.upper! : c.lower!, i);
          const opposite = direction === 1 ? c.lower : c.upper;
          frozenOpposite = opposite ? at(opposite, i) : null;
          target = breakoutLevel + direction * fit.height;
          if (evaluator === "double" || evaluator === "shoulders") failureLevel = last.price;
          else if (evaluator === "flag") failureLevel = direction === 1
            ? Math.min(...bars.slice(p[0].i, i).map(b => b.low))
            : Math.max(...bars.slice(p[0].i, i).map(b => b.high));
          else failureLevel = [...p].reverse().find(p => p.side === (direction === 1 ? "low" : "high"))?.price ?? null;
          phase = c.expected !== 0 && direction !== c.expected ? "failed" : "confirmed";
        }
      }
    }
    if (!terminal() && breakoutIndex !== null) {
      const landmarkBroken = failureLevel !== null && (close - failureLevel) * direction < 0;
      const flagBroken = evaluator === "flag" && ((frozenOpposite !== null && (close - frozenOpposite) * direction < 0)
        || (p[0].price - close) * direction > fit.height * limits.rollbackFraction);
      if (landmarkBroken || flagBroken) phase = "failed";
      else if (target !== null && (close - target) * direction >= 0) phase = "reached";
      else phase = (close - breakoutLevel!) * direction > 0 ? "confirmed" : "returned";
    }
    if (terminal()) { terminalAt = bars[i].date; break; }
  }
  const signal = Math.max(known, breakoutIndex ?? known), fresh = freshness(n - signal);
  if (!terminal() && fresh === 0) phase = "expired";
  if (fit.quality === null || !spec?.enabledForScore) phase = "unavailable";
  const ratio = breakoutIndex === null ? null : volumeAt(bars, breakoutIndex);
  const volumeBonus = phase === "confirmed" && ratio !== null ? 10 * clamp(ratio - 1) : 0;
  const stagePoints = phase === "forming" ? 20 : phase === "confirmed" ? 40 : phase === "returned" ? 25 : 0;
  const contribution = phase === "unavailable" ? null : direction * fresh * fit.quality! * (stagePoints + volumeBonus);
  return { id: eventId(bars, c), kind: c.kind, label: spec?.label ?? c.kind, source: spec?.source ?? "", bucket: "pattern",
    direction, phase, knownAt: bars[known].date, signalDate: bars[signal].date, breakoutDate: breakoutIndex === null ? null : bars[breakoutIndex].date,
    quality: fit.quality, components: fit.components, raw: { ...fit.raw, terminalAt, signalAge: n - signal,
      eventAge: n - Math.max(known, terminalAt ? bars.findIndex(b => b.date === terminalAt) : signal), volumeStatus: ratio === null ? "unavailable" : "observed" },
    freshness: fresh, stagePoints, volumeBonus, volumeRatio: ratio, contribution, score: contribution === null ? null : 50 + contribution,
    selected: false, breakoutLevel, failureLevel, target, geometry: geometry(bars, p, c.upper, c.lower, breakoutIndex, c.poleStart, c.kind) };
}

const baseEvidence = (kind: string, id: string, knownAt: string, bucket: ComparisonEvidence["bucket"]): ComparisonEvidence => ({
  id, kind, label: definition(kind)?.label ?? kind, source: definition(kind)?.source ?? "", bucket, direction: 0,
  phase: "near", knownAt, signalDate: knownAt, breakoutDate: null, quality: 0, components: {}, raw: {},
  freshness: 1, stagePoints: 0, volumeBonus: 0, volumeRatio: null, contribution: 0, score: 50, selected: false,
  breakoutLevel: null, failureLevel: null, target: null,
});
type Level = { first: Pivot; second: Pivot; sign: -1 | 1 };
export function evaluateLevel(bars: Bar[], level: Level, atr = wilderATR(bars)): ComparisonEvidence {
  const n = bars.length - 1, known = Math.max(level.first.known, level.second.known);
  const price = mean([level.first.price, level.second.price]);
  let sign = level.sign, roleAt = known, touch: number | null = null, reaction: number | null = null, flipped = false;
  for (let i = known + 1; i <= n; i += 1) {
    const width = Math.max(price * 0.005, atr[i] * 0.25);
    if ((bars[i].close - price) * sign < -width) {
      sign = sign === 1 ? -1 : 1; roleAt = i; flipped = true; touch = null; reaction = null;
      continue;
    }
    if (touch !== null && reaction === null && i - touch > 5) touch = null;
    if (touch !== null && i > touch && reaction === null && (bars[i].close - price) * sign > width
      && (bars[i].close - bars[touch].close) * sign >= atr[i] * 0.5) reaction = i;
    if (touch === null && i > roleAt && bars[i].low <= price + width && bars[i].high >= price - width) touch = i;
  }
  const kind = sign === 1 ? "support" : "resistance";
  const e = baseEvidence(kind, `${kind}|${bars[level.first.i].date}:${level.first.price}|${bars[level.second.i].date}:${level.second.price}|origin:${level.sign}`, bars[known].date, "reaction");
  const distance = (bars[n].close - price) * sign, a = atr[n];
  const strength = clamp(Math.min(distance / a, (3 * a - distance) / (2 * a)));
  e.direction = sign; e.phase = n - known > 20 ? "expired" : reaction === null ? "near" : "reacted";
  e.quality = Number.isFinite(strength) ? strength : null;
  e.stagePoints = e.phase === "reacted" ? 20 : 0;
  e.contribution = e.quality === null ? null : sign * strength * e.stagePoints;
  e.score = e.contribution === null ? null : 50 + e.contribution;
  e.signalDate = bars[reaction ?? known].date;
  e.geometry = geometry(bars, [level.first, level.second], sign === -1 ? { a: price, b: 0 } : null, sign === 1 ? { a: price, b: 0 } : null);
  e.raw = { level: price, atr: a, distance, signalAge: n - (reaction ?? known), eventAge: n - (reaction ?? known), roleChanged: Number(flipped), roleAt: bars[roleAt].date,
    touchDate: touch === null ? null : bars[touch].date, reactionDate: reaction === null ? null : bars[reaction].date };
  return e;
}
function evaluateTrend(bars: Bar[], ps: Pivot[], a: number): ComparisonEvidence[] {
  const n = bars.length - 1, highs = ps.filter(p => p.side === "high").slice(-3), lows = ps.filter(p => p.side === "low").slice(-3);
  if (highs.length < 3 || lows.length < 3) return [];
  return ([1, -1] as const).flatMap(sign => {
    const progresses = [highs, lows].every(points => points.slice(1).every((p, j) => (p.price - points[j].price) * sign >= points[j].price * limits.trendStep));
    if (!progresses) return [];
    const known = Math.max(...highs.concat(lows).map(p => p.known)), extreme = sign === 1 ? lows[2].price : highs[2].price;
    const broken = bars.slice(known).some(b => (b.close - extreme) * sign < 0);
    const kind = sign === 1 ? "uptrend" : "downtrend";
    const e = baseEvidence(kind, `${kind}|${highs.concat(lows).map(p => `${bars[p.i].date}:${p.price}`).join("|")}`, bars[known].date, "direction");
    const changes = [highs, lows].flatMap(points => points.slice(1).map((p, j) => (p.price - points[j].price) * sign / a));
    e.quality = changes.every(Number.isFinite) ? mean(changes.map(x => clamp(x))) : null;
    e.components = Object.fromEntries(changes.map((x, i) => [`move${i + 1}`, Number.isFinite(x) ? clamp(x) : 0]));
    e.direction = sign; e.freshness = freshness(n - known); e.stagePoints = broken ? 0 : 30;
    e.phase = broken ? "failed" : e.freshness === 0 ? "expired" : "maintained";
    e.contribution = e.quality === null ? null : sign * e.freshness * e.quality * e.stagePoints;
    e.score = e.contribution === null ? null : 50 + e.contribution; e.failureLevel = extreme; e.raw = { atr: a, signalAge: n - known, eventAge: n - known };
    e.geometry = geometry(bars, highs.concat(lows).sort((a, b) => a.i - b.i), null, null);
    return [e];
  });
}

/** Strongest per direction/budget, independent of catalog size and duplicate names. */
export function aggregateEvidence(evidence: ComparisonEvidence[], buckets: ComparisonEvidence["bucket"][]): number {
  let score = 50;
  for (const bucket of buckets) for (const sign of [1, -1]) {
    const eligible = evidence.filter(e => e.bucket === bucket && definition(e.kind)?.enabledForScore && e.contribution !== null && e.contribution * sign > 0);
    eligible.sort((a, b) => Math.abs(b.contribution!) - Math.abs(a.contribution!) || a.id.localeCompare(b.id));
    if (eligible[0]) { eligible[0].selected = true; score += eligible[0].contribution!; }
  }
  return clamp(score, 100);
}

export function computeChartFactors(raw: PublicStockCandle[] | undefined, asOf?: string): Omit<ChartComparison, "score_effect"> {
  const check = analyzeClassicPatterns(raw, 120, asOf);
  const result: Omit<ChartComparison, "score_effect"> = { policy: COMPARISON_POLICY, window: 120,
    asOf: check.asOf, status: check.status, reason: check.reason, chartScore: null, trendScore: null, evidence: [] };
  if (check.status !== "ok") return result;
  if (asOf && candleDateKey(check.asOf!) !== candleDateKey(asOf)) return { ...result, status: "invalid", reason: "비교 기준일과 마지막 일봉 불일치" };
  const cutoff = asOf ? candleDateKey(asOf) : "";
  const bars = raw!.filter(b => !cutoff || candleDateKey(b.date) <= cutoff).slice(-120).map(b => ({ ...b,
    volume: typeof b.volume === "number" && Number.isFinite(b.volume) && b.volume >= 0 ? b.volume : null })) as Bar[];
  const candidates = new Map<string, GeometryCandidate>(), levels = new Map<string, Level>();
  // Preserve earlier confirmed pivots that a later same-side extremum replaces.
  // This prevents a completed/failed event from being erased or backdated.
  for (let end = 20; end <= bars.length; end += 1) {
    const prefix = bars.slice(0, end);
    collectGeometryCandidates(prefix, c => { const id = eventId(bars, c); if (!candidates.has(id)) candidates.set(id, c); });
    const ps = pivots(prefix, 3);
    for (const side of ["low", "high"] as const) {
      const points = ps.filter(p => p.side === side);
      for (let j = 1; j < points.length; j += 1) for (let i = 0; i < j; i += 1) {
        const first = points[i], second = points[j], price = mean([first.price, second.price]);
        if (second.i - first.i < limits.levelSeparation || Math.abs(first.price - second.price) / price > limits.levelTolerance) continue;
        if (bars.length - 1 - second.known > 20) continue;
        if (prefix.slice(first.i, second.known + 1).some(b => side === "low" ? b.close < price * 0.98 : b.close > price * 1.02)) continue;
        const key = `${side}:${first.i}:${second.i}`;
        if (!levels.has(key)) levels.set(key, { first, second, sign: side === "low" ? 1 : -1 });
      }
    }
  }
  const atr = wilderATR(bars);
  result.evidence = [...candidates.values()].map(c => evaluateCandidate(bars, c));
  const patternUnavailable = result.evidence.some(e => definition(e.kind)?.enabledForScore && e.phase === "unavailable");
  result.chartScore = patternUnavailable ? null : aggregateEvidence(result.evidence, ["pattern"]);
  result.evidence.push(...evaluateTrend(bars, pivots(bars, 3), atr[119]), ...[...levels.values()].map(l => evaluateLevel(bars, l, atr)));
  result.trendScore = atr[119] > 0 && !result.evidence.some(e => definition(e.kind)?.enabledForScore && e.bucket !== "pattern" && e.contribution === null)
    ? aggregateEvidence(result.evidence, ["direction", "reaction"]) : null;
  if (result.chartScore === null || result.trendScore === null) result.reason = "필수 관측값 또는 ATR 계산 불가";
  return result;
}

/** Authority belongs to the consumer, never to the mathematics. */
export function computeChartComparison(raw: PublicStockCandle[] | undefined, asOf?: string): ChartComparison {
  return { ...computeChartFactors(raw, asOf), score_effect: "public_comparison_only" };
}
