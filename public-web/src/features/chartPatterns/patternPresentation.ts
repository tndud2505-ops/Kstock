// Browser entrypoint: presentation and saved-result filtering, never detection.
import { matchingPattern, PATTERN_LABELS, type PatternAnalysis, type PatternOptions, type PatternKind } from "./classicPatterns";

export function patternChipLabel(kind: PatternKind, options: PatternOptions, shape = false) {
  return shape
    ? `모양: ${PATTERN_LABELS[kind]} · ${options.lookback}봉 / 최근 ${options.recent}봉${options.volume ? " · 거래량 1.5배" : ""}`
    : `${PATTERN_LABELS[kind]} · ${options.lookback}봉`;
}

export function patternColor(kind: PatternKind) {
  return ["#2563eb", "#a16207", "#7c3aed", "#0f766e", "#be185d", "#475569"][Object.keys(PATTERN_LABELS).indexOf(kind) % 6];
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
