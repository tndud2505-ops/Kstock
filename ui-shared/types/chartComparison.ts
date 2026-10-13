export type ComparisonPhase = "forming" | "confirmed" | "returned" | "failed" | "reached" | "expired" | "unavailable" | "maintained" | "near" | "reacted";
export type ComparisonPoint = { date: string; price: number; label: string };
export type ComparisonGeometry = {
  points: ComparisonPoint[]; trace: ComparisonPoint[];
  guides: { label: string; from: ComparisonPoint; to: ComparisonPoint }[];
  breakout: ComparisonPoint | null;
};
export type ComparisonEvidence = {
  geometry?: ComparisonGeometry;
  id: string; kind: string; label: string; source: string; bucket: "pattern" | "direction" | "reaction";
  direction: number; phase: ComparisonPhase; knownAt: string; signalDate: string; breakoutDate: string | null;
  quality: number | null; components: Record<string, number>; raw: Record<string, number | string | null>;
  freshness: number; stagePoints: number; volumeBonus: number; volumeRatio: number | null;
  contribution: number | null; score: number | null; selected: boolean;
  breakoutLevel: number | null; failureLevel: number | null; target: number | null;
};
export type ChartComparison = {
  policy: string; score_effect: "public_comparison_only"; window: 120; asOf: string | null;
  status: "ok" | "insufficient" | "invalid"; reason: string;
  chartScore: number | null; trendScore: number | null; evidence: ComparisonEvidence[];
};
