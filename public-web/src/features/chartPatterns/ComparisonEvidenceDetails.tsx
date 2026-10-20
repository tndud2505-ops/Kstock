import type { ChartComparison, ComparisonEvidence } from "@shared/types/chartComparison";
import { comparisonSummary, evidenceReason, evidenceState, evidenceContributionSteps, evidenceTiming, trendContributionSteps, levelRoleHistory, oppositeBreakoutFailure } from "./comparisonPresentation";
import { displayPatternDate } from "./patternPresentation";
import { evidenceLifecycle } from "./evidenceLifecycle";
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
  const selected = items.filter(e => e.selected && e.contribution && !terminal(e));
  const other = items.filter(e => !selected.includes(e) && !terminal(e));
  const renderEvidence = (e: ComparisonEvidence) => {
    const steps = e.bucket === "pattern" ? evidenceContributionSteps(e) : trendContributionSteps(e);
    return <div className="comparison-evidence-row" key={e.id}>
      <strong>{e.label} · {evidenceState(e)}</strong>
      <dl className="comparison-contribution-steps">{evidenceLifecycle(e, comparison.asOf ?? "").map(row =>
        <div key={row.label}><dt>{row.label}</dt><dd>{row.value}</dd></div>)}</dl>
      <details className="comparison-evidence-calculation">
        <summary>계산 기준·관측일</summary>
        {steps.length ? <dl className="comparison-contribution-steps">
          {steps.map(row => <div key={row.label}><dt>{row.label}</dt><dd>{row.value}</dd></div>)}
        </dl> : <p>{evidenceReason(e)}</p>}
        {e.bucket === "pattern" && <>
          <p>시간 감소 전 기여 = 방향 × 구조 적합도 × (단계 배점 + 거래량 보강). 최초 돌파 당시 점수가 아니라 현재 단계에서 시간 감소만 제외한 값입니다.</p>
          <p>{Object.entries(e.components).map(([key, value]) => `${componentLabels[key] ?? key} ${num(value * 100)}%`).join(" · ")}</p>
        </>}
        <p>적합도 {e.quality === null ? "—" : `${num(e.quality * 100)}%`} · 단계 {e.stagePoints}{e.bucket === "pattern" ? ` · 거래량 보강 ${num(e.volumeBonus)}` : ""}</p>
        {e.bucket === "reaction" && <><p>{levelRoleHistory(e)}</p><p>반응 확인 배점 × 현재 가격의 거리 강도입니다. 반응이 확인되어도 기준선에서 3ATR 이상 멀어지면 0점입니다.</p></>}
        {evidenceTiming(e) && <p>{evidenceTiming(e)}</p>}
        {e.bucket === "pattern" && e.breakoutDate && <p>돌파 {displayPatternDate(e.breakoutDate)} · 거래량 {e.volumeRatio === null ? "확인 불가 · 보강 0점" : `${e.volumeRatio.toFixed(2)}배`}</p>}
        <p>인식 {displayPatternDate(e.knownAt)}{e.raw.terminalAt ? ` · 종료 ${displayPatternDate(String(e.raw.terminalAt))}` : ""}</p>
        {e.target !== null && !oppositeBreakoutFailure(e) && <p>고정 목표 {num(e.target)} · 실패 기준 {num(e.failureLevel)}</p>}
      </details>
    </div>;
  };
  return <details className="comparison-evidence">
    <summary>모양별 점수 근거</summary>
    <p><strong>차트 점수 {num(comparison.chartScore)}점</strong><br />{comparisonSummary(comparison, "pattern")}</p>
    <p>상승·하락에서 가장 강한 패턴 하나씩 반영합니다.</p>
    {selected.filter(e => e.bucket === "pattern").map(renderEvidence)}
    <p><strong>추세·가격 위치 {num(comparison.trendScore)}점</strong><br />{comparisonSummary(comparison, "trend")}</p>
    {selected.filter(e => e.bucket !== "pattern").map(renderEvidence)}
    {comparison.reason && <p>{comparison.reason}</p>}
    {other.length > 0 && <details><summary>추가 반영하지 않은 근거 {other.length}건</summary>{other.map(renderEvidence)}</details>}
    {ended.length > 0 && <details><summary>종료된 근거 {ended.length}건 · 기여 없음</summary>{ended.map(renderEvidence)}</details>}
    <details><summary>공통 계산 기준</summary>
      <p>일봉 120봉 · {displayPatternDate(comparison.asOf)} 기준. 구조 적합도는 모양 조건의 적합도이며 성공확률이 아닙니다.</p>
      <p>차트 점수는 중립 50점에 상승 패턴의 가장 큰 기여를 더하고 하락 패턴의 가장 큰 기여를 뺍니다. 차트에서 그림을 켜거나 꺼도 점수는 바뀌지 않습니다.</p>
      <p>추세·가격 위치 점수는 추세와 지지·저항 반응을 나눠, 각각 상승·하락의 가장 강한 근거를 반영합니다.</p>
      <p>패턴의 시간 경과는 인식일과 돌파일 중 늦은 날부터 셉니다. 5거래일까지 감소 없이 유지하고 이후 줄어 20거래일에 0점이 됩니다. 하락 근거도 시간이 지나면 감점의 크기가 줄어듭니다.</p>
      <p>각 값은 소수 첫째 자리까지 반올림해 표시합니다.</p>
    </details>
  </details>;
}
