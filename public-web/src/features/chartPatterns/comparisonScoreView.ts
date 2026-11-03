import type { ChartComparison } from "@shared/types/chartComparison";
import { formatNumber } from "@shared/utils/formatters";
import { comparisonSummary, evidenceState, evidenceContributionSteps, trendContributionSteps } from "./comparisonPresentation";

export function comparisonStateLabel(c?: ChartComparison): string {
  if (!c || c.status !== "ok" || c.chartScore === null) return "차트 자료 부족 · 미산출";
  const selected = c.evidence.filter(e => e.bucket === "pattern" && e.selected && e.contribution);
  if (selected.some(e => e.direction > 0) && selected.some(e => e.direction < 0)) return "상승·하락 근거 함께 관측";
  const strongest = [...selected].sort((a, b) => Math.abs(b.contribution!) - Math.abs(a.contribution!))[0];
  if (strongest) return evidenceState(strongest);
  const pending = c.evidence.find(e => e.bucket === "pattern" && e.phase === "forming" && e.direction === 0);
  if (pending) return "돌파 전 · 방향 미정";
  return "현재 유효한 기여 없음 · 중립";
}

export function comparisonScoreRows(c: ChartComparison | undefined, bucket: "pattern" | "trend") {
  const label = bucket === "pattern" ? "차트 점수" : "추세·가격 위치 점수";
  const score = bucket === "pattern" ? c?.chartScore : c?.trendScore;
  if (!c || c.status !== "ok" || score == null) return [{ label, value: "미산출" }, { label: "자료", value: c?.reason || "점수 자료 없음" }];
  const items = c.evidence.filter(e => (bucket === "pattern" ? e.bucket === "pattern" : e.bucket !== "pattern") && e.selected && e.contribution);
  const overlapping = c.evidence.filter(e => e.bucket === "pattern" && !e.selected && e.contribution);
  return [{ label, value: `${formatNumber(score, 1)}점` }, { label: "계산 근거", value: comparisonSummary(c, bucket) },
    ...items.map(e => ({ label: `${e.direction > 0 ? "상승" : "하락"} 근거 · ${e.label}`, value: bucket === "pattern"
      ? [evidenceState(e), ...evidenceContributionSteps(e).map(row => `${row.label === "현재 기여" ? "현재 반영" : row.label}  ${row.value}`)].join("\n")
      : [evidenceState(e), ...trendContributionSteps(e).map(row => `${row.label === "현재 기여" ? "현재 반영" : row.label}  ${row.value}`)].join("\n") })),
    ...(bucket === "pattern" && items.length ? [{ label: "반영 기준", value: "상승·하락에서 가장 강한 근거 하나씩 반영합니다." }] : []),
    ...(bucket === "pattern" && overlapping.length ? [{ label: "추가 반영 없음", value: `${overlapping.length}건 · 같은 방향의 더 강한 근거를 반영했습니다. 종목정보에서 확인할 수 있습니다.` }] : [])];
}
