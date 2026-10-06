import type { ChartComparison } from "@shared/types/chartComparison";
import { comparisonSummary, evidenceState } from "./comparisonPresentation";
import { displayPatternDate } from "./patternPresentation";

export function comparisonStateLabel(c?: ChartComparison): string {
  if (!c || c.status !== "ok" || c.chartScore === null || c.trendScore === null) return "자료 부족 · 미산출";
  const selected = c.evidence.filter(e => e.selected && e.contribution);
  if (selected.some(e => e.direction > 0) && selected.some(e => e.direction < 0)) return "상승·하락 근거 함께 관측";
  const strongest = [...selected].sort((a, b) => Math.abs(b.contribution!) - Math.abs(a.contribution!))[0];
  if (strongest) return evidenceState(strongest);
  const pending = c.evidence.find(e => e.phase === "forming" && e.direction === 0);
  if (pending) return "돌파 전 · 방향 미정";
  return "현재 유효한 기여 없음 · 중립";
}

export function comparisonScoreRows(c: ChartComparison | undefined, bucket: "pattern" | "trend") {
  const label = bucket === "pattern" ? "차트 점수" : "추세·가격 위치 점수";
  const score = bucket === "pattern" ? c?.chartScore : c?.trendScore;
  if (!c || c.status !== "ok" || score == null) return [{ label, value: "미산출" }, { label: "자료", value: c?.reason || "점수 자료 없음" }];
  const items = c.evidence.filter(e => (bucket === "pattern" ? e.bucket === "pattern" : e.bucket !== "pattern") && e.selected && e.contribution);
  return [{ label, value: `${score.toFixed(1)}점` }, { label: "계산 근거", value: comparisonSummary(c, bucket) },
    ...items.map(e => ({ label: e.label, value: `${evidenceState(e)} · ${displayPatternDate(e.breakoutDate ?? e.signalDate)}${e.breakoutDate ? " 돌파" : " 확인"}${e.breakoutDate && e.knownAt > e.breakoutDate ? ` · ${displayPatternDate(e.knownAt)} 인식` : ""}` }))];
}
