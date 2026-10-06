/** Public research policy only. New entries remain display-only unless explicitly enabled. */
export const COMPARISON_POLICY = "chart-comparison-v2";
export type EvidenceDefinition = {
  label: string; group: string; score: "trend" | "pattern";
  evaluator: "trend" | "reaction" | "double" | "shoulders" | "triangle" | "flag" | "pennant" | "range";
  expected: -1 | 0 | 1; source: string; enabledForScore?: boolean;
  policy: string; observations: string; confirmation: string; failure: string; target: string;
};
const tv = "https://www.tradingview.com/support/solutions/";
const define = (label: string, group: string, score: EvidenceDefinition["score"], evaluator: EvidenceDefinition["evaluator"],
  expected: -1 | 0 | 1, source: string, observations: string, failure: string, enabledForScore = false): EvidenceDefinition => ({
  label, group, score, evaluator, expected, source, observations, failure, enabledForScore,
  policy: COMPARISON_POLICY,
  confirmation: score === "pattern" ? "completed-close-boundary-cross" : evaluator === "trend" ? "confirmed-pivots-and-last-extreme-held" : "touch-then-later-close-reaction",
  target: score === "pattern" ? "frozen-breakout-boundary-plus-direction-times-height" : "none",
});
export const EVIDENCE_REGISTRY = {
  support: define("지지대 근처", "지지·저항", "trend", "reaction", 1, "https://www.fidelity.com/learning-center/trading-investing/technical-analysis/support-and-resistance", "two-confirmed-level-pivots,ATR,touch,reaction", "opposite-zone-close-or-expiry", true),
  resistance: define("저항대 근처", "지지·저항", "trend", "reaction", -1, "https://www.fidelity.com/learning-center/trading-investing/technical-analysis/support-and-resistance", "two-confirmed-level-pivots,ATR,touch,reaction", "opposite-zone-close-or-expiry", true),
  range: define("박스권", "지지·저항", "pattern", "range", 0, tv + "43000653216-chart-pattern-rectangle/", "boundary-fit,horizontality,contacts", "last-opposite-pivot", true),
  uptrend: define("고점·저점 상승", "추세", "trend", "trend", 1, "https://www.fidelity.com/learning-center/trading-investing/technical-analysis/basic-concepts-trend", "three-highs,three-lows,ATR", "last-low-close-break", true),
  downtrend: define("고점·저점 하락", "추세", "trend", "trend", -1, "https://www.fidelity.com/learning-center/trading-investing/technical-analysis/basic-concepts-trend", "three-highs,three-lows,ATR", "last-high-close-break", true),
  double_bottom: define("쌍바닥 W", "쌍바닥·쌍봉", "pattern", "double", 1, tv + "43000690659-chart-pattern-double-bottom/", "similarity,time-balance,prior-efficiency", "second-bottom", true),
  double_top: define("쌍봉 M", "쌍바닥·쌍봉", "pattern", "double", -1, tv + "43000653211-chart-pattern-double-top/", "similarity,time-balance,prior-efficiency", "second-top", true),
  head_shoulders: define("헤드앤숄더", "머리어깨", "pattern", "shoulders", -1, tv + "43000653213-chart-pattern-head-and-shoulders/", "shoulder-similarity,head-prominence,time-balance", "right-shoulder", true),
  inverse_head_shoulders: define("역헤드앤숄더", "머리어깨", "pattern", "shoulders", 1, tv + "43000690666/", "shoulder-similarity,head-prominence,time-balance", "right-shoulder", true),
  ascending_triangle: define("상승삼각형", "삼각수렴", "pattern", "triangle", 0, tv + "43000653217-chart-pattern-triangle/", "boundary-fit,contacts,contraction", "last-opposite-pivot", true),
  descending_triangle: define("하락삼각형", "삼각수렴", "pattern", "triangle", 0, tv + "43000653217-chart-pattern-triangle/", "boundary-fit,contacts,contraction", "last-opposite-pivot", true),
  symmetrical_triangle: define("대칭삼각형", "삼각수렴", "pattern", "triangle", 0, tv + "43000653217-chart-pattern-triangle/", "boundary-fit,contacts,contraction", "last-opposite-pivot", true),
  bull_flag: define("상승 후 깃발", "깃발·페넌트", "pattern", "flag", 1, tv + "43000653209-chart-pattern-bullish-flag/", "pole-efficiency,parallelism,rollback", "channel-extreme-or-opposite-boundary-or-max-rollback", true),
  bear_flag: define("하락 후 깃발", "깃발·페넌트", "pattern", "flag", -1, tv + "43000697936-chart-pattern-bearish-flag/", "pole-efficiency,parallelism,rollback", "channel-extreme-or-opposite-boundary-or-max-rollback", true),
  bull_pennant: define("상승 후 페넌트", "깃발·페넌트", "pattern", "pennant", 1, tv + "43000653215-chart-pattern-bullish-pennant/", "pole-efficiency,boundary-fit,contraction", "last-opposite-pivot-or-wrong-first-break", true),
  bear_pennant: define("하락 후 페넌트", "깃발·페넌트", "pattern", "pennant", -1, tv + "43000697937-chart-pattern-bearish-pennant/", "pole-efficiency,boundary-fit,contraction", "last-opposite-pivot-or-wrong-first-break", true),
} satisfies Record<string, EvidenceDefinition>;
export type EvidenceKind = keyof typeof EVIDENCE_REGISTRY;
export const PATTERN_LABELS = Object.fromEntries(Object.entries(EVIDENCE_REGISTRY).map(([id, entry]) => [id, entry.label])) as Record<EvidenceKind, string>;
export const PATTERN_GROUPS = [...new Set(Object.values(EVIDENCE_REGISTRY).map((entry) => entry.group))].map((label) => ({
  label, kinds: (Object.keys(EVIDENCE_REGISTRY) as EvidenceKind[]).filter((id) => EVIDENCE_REGISTRY[id].group === label),
}));
export const isStructureKind = (kind: string) => (EVIDENCE_REGISTRY as Record<string, EvidenceDefinition>)[kind]?.score === "trend";

/** Eligibility and fit use the same tolerances, never separately copied cutoffs. */
export const GEOMETRY_LIMITS = {
  doubleTolerance: (price: number, height: number) => Math.min(price * 0.03, height * 0.3),
  shoulderTolerance: (price: number, height: number) => Math.min(price * 0.04, height * 0.35),
  boundaryTolerance: (price: number, width: number) => Math.min(price * 0.015, width * 0.2),
  prominenceMin: 0.2, prominenceMax: 0.8, parallelFraction: 0.25, rollbackFraction: 0.5,
  trendStep: 0.005, levelTolerance: 0.015, levelSeparation: 5,
};
