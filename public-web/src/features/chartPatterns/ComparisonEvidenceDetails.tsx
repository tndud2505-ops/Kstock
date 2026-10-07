import type { ChartComparison, ComparisonEvidence } from "@shared/types/chartComparison";
import { comparisonSummary, evidenceReason, evidenceState } from "./comparisonPresentation";
import { displayPatternDate } from "./patternPresentation";
const num = (n: number | null) => n === null ? "—" : n.toFixed(1);
const componentLabels: Record<string, string> = {
  similarity: "두 극점 유사성", timeBalance: "좌우 기간 균형", priorEfficiency: "선행 움직임 일관성",
  shoulderSimilarity: "양 어깨 유사성", headProminence: "머리 돌출", boundaryFit: "경계 적합성",
  contacts: "양쪽 접점 수", contraction: "수렴 정도", horizontality: "수평성",
  poleEfficiency: "깃대 일관성", parallelism: "채널 평행성", rollback: "조정 깊이",
};
export function ComparisonEvidenceDetails({ comparison }: { comparison?: ChartComparison }) {
  if (!comparison) return <span className="comparison-unavailable">비교 자료 없음</span>;
  if (comparison.status !== "ok") return <span className="comparison-unavailable">미산출 · {comparison.reason}</span>;
  const items = [...comparison.evidence].sort((a, b) => Number(b.selected) - Number(a.selected) || b.signalDate.localeCompare(a.signalDate));
  const terminal = (e: ComparisonEvidence) => ["failed", "reached", "expired"].includes(e.phase);
  const ended = items.filter(terminal);
  const renderEvidence = (e: ComparisonEvidence) => <div className="comparison-evidence-row" key={e.id}>
    <strong>{e.label} · {evidenceState(e)}{e.selected ? " · 점수 반영" : e.contribution ? " · 더 강한 같은 방향 근거가 반영됨" : ""}</strong>
    <span>{evidenceReason(e)}</span>
    {e.bucket === "pattern" && <span>{Object.entries(e.components).map(([key, value]) => `${componentLabels[key] ?? key} ${num(value * 100)}%`).join(" · ")}</span>}
    <span>적합도 {e.quality === null ? "—" : `${num(e.quality * 100)}%`} · 단계 {e.stagePoints}{e.bucket === "pattern" ? ` · 거래량 보강 ${num(e.volumeBonus)}` : ""} · 최근성 {num(e.freshness * 100)}%</span>
    {e.bucket === "pattern" && e.breakoutDate && <span>돌파 {displayPatternDate(e.breakoutDate)} · 거래량 {e.volumeRatio === null ? "확인 불가 · 보강 0점" : `${e.volumeRatio.toFixed(2)}배`}</span>}
    <span>인식 {displayPatternDate(e.knownAt)}{e.raw.terminalAt ? ` · 종료 ${displayPatternDate(String(e.raw.terminalAt))}` : ""}</span>
    {e.target !== null && <span>고정 목표 {num(e.target)} · 실패 기준 {num(e.failureLevel)}</span>}
  </div>;
  return <details className="comparison-evidence">
    <summary>모양별 점수 근거</summary>
    <p><strong>차트 점수 {num(comparison.chartScore)}점</strong><br />{comparisonSummary(comparison, "pattern")}</p>
    <p><strong>추세·가격 위치 {num(comparison.trendScore)}점</strong><br />{comparisonSummary(comparison, "trend")}</p>
    <p>일봉 120봉 · {displayPatternDate(comparison.asOf)} 기준. 구조 적합도는 모양 조건의 적합도이며 성공확률이 아닙니다.</p>
    <p>기본 기여는 구조 적합도·진행 단계·거래량을 적용한 값입니다. 여기에 시간 경과 반영률을 적용하고, 상승·하락에서 가장 강한 근거 하나씩만 최종 점수에 반영합니다.</p>
    <p>시간 경과 반영률은 인식일과 돌파일 중 늦은 날부터 5거래일까지 100%, 이후 줄어 20거래일에 0%가 됩니다. 같은 모양도 경과 시간·구조 적합도·거래량·진행 상태에 따라 점수가 다릅니다. 고점·저점 상승과 하락은 추세·가격 위치 점수에 반영합니다.</p>
    {comparison.reason && <p>{comparison.reason}</p>}
    {items.filter(e => !terminal(e)).map(renderEvidence)}
    {ended.length > 0 && <details><summary>종료된 근거 {ended.length}건 · 기여 없음</summary>{ended.map(renderEvidence)}</details>}
  </details>;
}
