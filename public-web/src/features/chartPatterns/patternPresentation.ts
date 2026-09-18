// Browser entrypoint: presentation and saved-result filtering, never detection.
export {
  CLASSIC_PATTERN_VERSION, PATTERN_LABELS, PATTERN_GROUPS, DEFAULT_PATTERN_OPTIONS,
  isStructureKind, readPatternOptions, writePatternOptions, candleDateKey,
  displayPatternDate, matchingPattern, patternStageLabel, SETUP_LABELS, hasChartSelection,
} from "./classicPatterns";
export type {
  PatternKind, PatternStage, PatternOptions, PatternPoint, PatternGuide,
  PatternMatch, PatternObservation, PatternAnalysis,
} from "./classicPatterns";
