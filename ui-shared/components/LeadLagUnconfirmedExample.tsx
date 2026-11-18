import { useState, type ReactNode } from "react";
import type { PublicSignalRow } from "../types/publicSignals";
import { DAILY_LEAD_LAG_SCORE_VERSION } from "../utils/dailyLeadLagScore";
import { correlationForRow, LeadLagExampleChart } from "./LeadLagExampleChart";
import { LEAD_LAG_MINIMUM_R, LeadLagCriterionDiagram, type LeadLagCriterion } from "./LeadLagCriterionDiagram";

const criteria: { id: LeadLagCriterion; label: string; explanation: string }[] = [
  { id: "correlation", label: "시차 상관", explanation: "선택한 시차의 R이 최소 기준에 못 미치는 경우입니다." },
  { id: "direction", label: "방향 차이", explanation: "선행 후보가 앞서는 쪽의 R과 역방향의 최대 R 차이가 기준에 못 미치는 경우입니다." },
  { id: "mean_reaction", label: "평균 반응", explanation: "선행주 급등 뒤 3거래일간 후행주의 업종조정 누적 등락률이 평균 0% 이하인 경우입니다." },
  { id: "positive_ratio", label: "상승 반응 비율", explanation: "선행주 급등 사례 중 후행주의 3거래일 반응이 양수였던 비율이 기준에 못 미치는 경우입니다." },
];

export function LeadLagUnconfirmedExample({ row, legend }: { row: PublicSignalRow; legend: ReactNode }) {
  const observedR = correlationForRow(row);
  // This public model version uses the default R threshold. Use the raw value
  // because a value just below the threshold may round to 0.20 in the title.
  const failedR = row.rs_scoring_version === DAILY_LEAD_LAG_SCORE_VERSION
    && observedR !== null && observedR < LEAD_LAG_MINIMUM_R ? observedR : null;
  const [selection, setSelection] = useState<LeadLagCriterion | "flow">(
    failedR === null && observedR !== null ? "direction" : "correlation",
  );
  const selectedCriterion = criteria.find(criterion => criterion.id === selection);
  const measured = selectedCriterion?.id === "correlation" && failedR !== null;

  return <div className="lead-lag-criteria">
    <div className="lead-lag-criteria-options" role="group" aria-label="관계 미확인 기준별 예시">
      {criteria.map(({ id, label }) => <button key={id} type="button" aria-pressed={selection === id} onClick={() => setSelection(id)}>{label}</button>)}
      <button type="button" aria-pressed={selection === "flow"} onClick={() => setSelection("flow")}>R별 흐름</button>
    </div>
    {selectedCriterion ? <figure className="lead-lag-criterion">
      <figcaption>
        <strong>{measured ? "확인된 미달 기준" : "가상 예시"}</strong>{" "}
        {measured ? "관측 R이 최소 기준에 미달했습니다." : selectedCriterion.explanation}
        {!measured && failedR === null && <small>종목별 미달 항목은 공개 자료에서 미제공</small>}
      </figcaption>
      <LeadLagCriterionDiagram criterion={selectedCriterion.id} observedR={measured ? failedR : null} />
    </figure> : <>
      {legend}
      <LeadLagExampleChart row={row} />
    </>}
  </div>;
}
