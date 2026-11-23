import { DetailHelp } from "./DetailHelp";
import {
  PATTERN_GROUPS, PATTERN_LABELS, SETUP_LABELS, characteristicMatches,
  displayPatternDate, isStructureKind, patternStageLabel,
  type PatternAnalysis, type PatternKind, type PatternObservation, type PatternOptions,
} from "./patternPresentation";
import type { ChartFacts } from "./publishedAnalysis";

export function chartCharacteristics(analysis: PatternAnalysis<PatternObservation> | undefined, facts: ChartFacts | undefined, options: PatternOptions) {
  const matches = characteristicMatches(analysis, options);
  const groups = [
    { label: "패턴 구조", kinds: PATTERN_GROUPS.flatMap((group) => group.kinds).filter((kind) => !isStructureKind(kind)) },
    { label: "추세·위치", kinds: ["uptrend", "downtrend", "support", "resistance"] as PatternKind[] },
  ].map((group) => ({ label: group.label, items: matches.filter(({ match }) => group.kinds.includes(match.kind)).map(({ match, selected }) => ({
    key: match.id, label: PATTERN_LABELS[match.kind] as string, selected,
    stage: patternStageLabel(match),
    detail: `${patternStageLabel(match)} · ${displayPatternDate(match.knownAt)} 인식${match.breakoutDate ? ` · ${displayPatternDate(match.breakoutDate)} 돌파` : ""}${match.scoreContribution ? " · 점수 반영" : ""}`,
  })) }));
  groups.push({ label: "검색 조합", items: Object.entries(SETUP_LABELS).flatMap(([key, label]) =>
    facts?.status === "ok" && facts.setups.includes(key)
      ? [{ key, label, selected: options.setups.includes(key), stage: "", detail: "조합의 모든 수치 조건 충족" }] : []) });
  return groups;
}

export function ChartCharacteristics({ analysis, facts, options, loading = false, compact = false, showStage = false }: {
  analysis?: PatternAnalysis<PatternObservation>; facts?: ChartFacts; options: PatternOptions; loading?: boolean; compact?: boolean; showStage?: boolean;
}) {
  const groups = chartCharacteristics(analysis, facts, options);
  const representative = groups.flatMap((group) => group.items)[0];
  const unavailable = !analysis || analysis.status !== "ok";
  if (compact) {
    const items = groups.flatMap(group => group.items);
    return <span className="scanner-mobile-characteristic">{representative?.label || (loading ? "불러오는 중" : unavailable ? "분석 자료 확인 필요" : "")}{items.length > 1 ? <small> +{items.length - 1}</small> : null}</span>;
  }
  return <span className="chart-characteristics-value">
    <strong>{representative?.label || (loading ? "불러오는 중" : unavailable ? "분석 자료 확인 필요" : "해당 없음")}{showStage && representative?.stage ? ` · ${representative.stage}` : ""}</strong>
    <DetailHelp title="차트 특징"><div className="chart-characteristics-help">
    {groups.map((group) => <section key={group.label}>
      <strong>{group.label}</strong>
      {group.items.length ? <ul>{group.items.map((item) => <li key={item.key}>
        <span>{item.label}{item.selected && <b className="chart-search-match"> · 이번 검색</b>}</span>
        <small>{item.detail}</small>
      </li>)}</ul> : <p>{group.label !== "검색 조합" && unavailable ? "분석 자료 확인 필요" : "해당 없음"}</p>}
    </section>)}
    {analysis?.asOf && <small>일봉 {displayPatternDate(analysis.asOf)} 기준 · 점수 반영 근거와 최근 {options.recent}봉 검색 근거</small>}
    <p>정의: 패턴 구조·추세와 가격 위치·검색 조합의 관측 상태입니다. 출처: 키움증권 일봉과 KSTOCK 차트 분석.</p>
    <p>계산·단위: 각 유형의 수치 조건 충족 여부와 단계·인식일·돌파일입니다. 점수 반영 표시는 실제 기여가 있는 근거에만 붙습니다.</p>
    <p>해석 주의: 최근 검색 조건과 점수 계산 기간은 다릅니다. 후보·확인·종료를 구분하며 표시된 모양이 미래 가격을 보장하지 않습니다.</p>
  </div></DetailHelp></span>;
}
