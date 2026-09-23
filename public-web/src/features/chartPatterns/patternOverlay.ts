import type { StockChartOverlay } from "@shared/components/StockPriceChart";
import { PATTERN_LABELS, displayPatternDate, patternStageLabel, type PatternMatch } from "./patternPresentation";

export function observedPatternOverlay(match: PatternMatch | null): StockChartOverlay | null {
  if (!match) return null;
  return {
    id: match.id,
    color: ["#2563eb", "#a16207", "#7c3aed", "#0f766e", "#be185d", "#475569"][Object.keys(PATTERN_LABELS).indexOf(match.kind) % 6],
    label: `${PATTERN_LABELS[match.kind]} · ${patternStageLabel(match)} · ${displayPatternDate(match.asOf)} 기준`,
    paths: [
      { points: match.trace, label: "실제 극점과 관측 종가 연결" },
      ...match.guides.map((guide) => ({ points: [guide.from, guide.to], boundary: true, label: guide.label })),
    ],
    marks: [...match.points, ...(match.breakout ? [{ ...match.breakout, label: match.direction === "up" ? "상방 통과" : "하방 통과" }] : [])],
  };
}
