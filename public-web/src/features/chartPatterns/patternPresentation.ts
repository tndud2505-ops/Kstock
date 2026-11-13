// Browser entrypoint: presentation and saved-result filtering, never detection.
import { matchingPattern, DEFAULT_PATTERN_OPTIONS, PATTERN_LABELS, type PatternAnalysis, type PatternOptions, type PatternKind, type PatternObservation } from "./classicPatterns";

/** Scored events remain visible independently of the user's recent-search window. */
export function characteristicMatches(analysis: PatternAnalysis<PatternObservation> | undefined, options: PatternOptions) {
  if (analysis?.status !== "ok") return [];
  const matches = new Map<string, { match: PatternObservation; selected: boolean }>();
  for (const match of analysis.matches) {
    if (match.scoreContribution) matches.set(match.id, { match, selected: false });
  }
  for (const kind of new Set(analysis.matches.map(m => m.kind))) {
    const selected = options.kind === kind || options.facts.includes(kind);
    const match = matchingPattern(analysis, { ...DEFAULT_PATTERN_OPTIONS, lookback: options.lookback, recent: options.recent,
      ...(selected ? options : {}), kind, volume: selected ? options.volume : false });
    if (match) matches.set(match.id, { match, selected });
  }
  return [...matches.values()].sort((a, b) => Math.abs(b.match.scoreContribution ?? 0) - Math.abs(a.match.scoreContribution ?? 0));
}

export function patternChipLabel(kind: PatternKind, options: PatternOptions, shape = false) {
  return shape
    ? `모양: ${PATTERN_LABELS[kind]} · ${options.lookback}봉 / 최근 ${options.recent}봉${options.volume ? " · 거래량 1.5배" : ""}`
    : `${PATTERN_LABELS[kind]} · ${options.lookback}봉`;
}

/** Explanation geometry avoids the price line, candle, moving-average and box-line palettes. */
export const EXPLANATION_COLORS = ["#343a40", "#d6336c", "#5c940d", "#868e96"] as const;
export const [EXPLAIN_PRIMARY, EXPLAIN_ACCENT, EXPLAIN_ALT, EXPLAIN_MUTED] = EXPLANATION_COLORS;

export function patternColor(kind: PatternKind) {
  return EXPLANATION_COLORS[Object.keys(PATTERN_LABELS).indexOf(kind) % EXPLANATION_COLORS.length];
}

/** Only choices supported by the verified window and the current scanner conditions. */
export function availablePatternMatches(analysis: PatternAnalysis, options: PatternOptions) {
  const kinds = [...new Set(analysis.matches.map((match) => match.kind))];
  return kinds.flatMap((kind) => {
    const match = matchingPattern(analysis, { ...options, kind });
    return match ? [match] : [];
  });
}

export {
  CLASSIC_PATTERN_VERSION, PATTERN_LABELS, PATTERN_GROUPS, DEFAULT_PATTERN_OPTIONS,
  isStructureKind, readPatternOptions, writePatternOptions, candleDateKey,
  displayPatternDate, matchingPattern, patternStageLabel, SETUP_LABELS, hasChartSelection,
} from "./classicPatterns";
export type {
  PatternKind, PatternStage, PatternOptions, PatternPoint, PatternGuide,
  PatternMatch, PatternObservation, PatternAnalysis,
} from "./classicPatterns";
