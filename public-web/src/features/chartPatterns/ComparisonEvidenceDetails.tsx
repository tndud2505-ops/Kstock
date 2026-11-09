import type { ChartComparison, ComparisonEvidence } from "@shared/types/chartComparison";
import { comparisonSummary, evidenceReason, evidenceState, evidenceContributionSteps, trendContributionSteps, levelRoleHistory } from "./comparisonPresentation";
import { displayPatternDate } from "./patternPresentation";
import { evidenceLifecycle } from "./evidenceLifecycle";
import { DetailHelp } from "./DetailHelp";
const num = (n: number | null) => n === null ? "—" : n.toFixed(1);
const componentLabels: Record<string, string> = {
  similarity: "두 극점 유사성", timeBalance: "좌우 기간 균형", priorEfficiency: "선행 움직임 일관성",
  shoulderSimilarity: "양 어깨 유사성", headProminence: "머리 돌출", boundaryFit: "경계 적합성",
  contacts: "양쪽 접점 수", contraction: "수렴 정도", horizontality: "수평성",
  poleEfficiency: "깃대 일관성", parallelism: "채널 평행성", rollback: "조정 깊이",
};
export function ComparisonEvidenceDetails({ comparison, bucket }: { comparison?: ChartComparison; bucket?: "pattern" | "trend" }) {
  const title = bucket === "trend" ? "추세·가격 위치 점수 근거" : "차트 점수 근거";
  if (!comparison || comparison.status !== "ok") return <details className="comparison-evidence"><summary>{title}</summary><p className="comparison-unavailable">미산출 · {comparison?.reason || "비교 자료 없음"}</p></details>;
  const items = comparison.evidence.filter(e => !bucket || (bucket === "pattern" ? e.bucket === "pattern" : e.bucket !== "pattern")).sort((a, b) => Number(b.selected) - Number(a.selected) || b.signalDate.localeCompare(a.signalDate));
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
      <DetailHelp title={`${e.label} 계산 기준`}>
        {steps.length ? <dl className="comparison-contribution-steps">
          {steps.map(row => <div key={row.label}><dt>{row.label}</dt><dd>{row.value}</dd></div>)}
        </dl> : <p>{evidenceReason(e)}</p>}
        {e.bucket === "pattern" && <>
          <p>시간 감소 전 기여 = 방향 × 구조 적합도 × (현재 단계 배점 + 거래량 보강).</p>
          <p>{Object.entries(e.components).map(([key, value]) => `${componentLabels[key] ?? key} ${num(value * 100)}%`).join(" · ")}</p>
        </>}
        <p>구조 적합도 {e.quality === null ? "—" : `${num(e.quality * 100)}%`} · 단계 {e.stagePoints}{e.bucket === "pattern" ? ` · 거래량 보강 ${num(e.volumeBonus)}` : ""}</p>
        {e.bucket === "reaction" && <><p>{levelRoleHistory(e)}</p><p>반응 확인 배점 × 현재 가격의 거리 강도입니다. 반응이 확인되어도 기준선에서 3ATR 이상 멀어지면 0점입니다.</p></>}
        {e.bucket === "pattern" && e.breakoutDate && <p>돌파 거래량 {e.volumeRatio === null ? "미관측 · 보강 0점" : `${e.volumeRatio.toFixed(2)}배`}</p>}
      </DetailHelp>
    </div>;
  };
  return <div className="stock-info-score-evidence"><details className="comparison-evidence">
    <summary>{title}</summary>
    {bucket !== "trend" && <p><strong>차트 점수 {num(comparison.chartScore)}점</strong><br />{comparisonSummary(comparison, "pattern")}</p>}
    {selected.filter(e => e.bucket === "pattern").map(renderEvidence)}
    {bucket !== "pattern" && <p><strong>추세·가격 위치 {num(comparison.trendScore)}점</strong><br />{comparisonSummary(comparison, "trend")}</p>}
    {selected.filter(e => e.bucket !== "pattern").map(renderEvidence)}
    {comparison.reason && <p>{comparison.reason}</p>}
    {other.length > 0 && <details><summary>추가 반영하지 않은 근거 {other.length}건</summary>{other.map(renderEvidence)}</details>}
    {ended.length > 0 && <details><summary>종료된 근거 {ended.length}건 · 기여 없음</summary>{ended.map(renderEvidence)}</details>}
  </details>
    <DetailHelp title={title}>
      <p>완료된 일봉 120봉 · {displayPatternDate(comparison.asOf)} 기준.</p>
      {bucket !== "trend" && <><p>중립 50점 + 상승 패턴의 가장 큰 기여 − 하락 패턴의 가장 큰 기여. 구조 적합도는 모양 조건의 충족 정도입니다.</p><p>최근성은 인식일·돌파일 중 늦은 날부터 셉니다. 5거래일까지 기여를 유지하고 이후 줄여 20거래일에 0점으로 만듭니다.</p></>}
      {bucket !== "pattern" && <p>추세와 지지·저항 반응에서 각각 상승·하락의 가장 강한 근거를 반영합니다.</p>}
    </DetailHelp>
  </div>;
}
