// Browser entrypoint: presentation and saved-result filtering, never detection.
import { matchingPattern, type PatternAnalysis, type PatternOptions } from "./classicPatterns";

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
