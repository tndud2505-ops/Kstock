import { PublicInfoHint } from "@shared/components/PublicInfoHint";
import {
  DEFAULT_PATTERN_OPTIONS, PATTERN_GROUPS, PATTERN_LABELS, SETUP_LABELS,
  displayPatternDate, isStructureKind, matchingPattern, patternStageLabel,
  type PatternAnalysis, type PatternKind, type PatternObservation, type PatternOptions,
} from "./patternPresentation";
import type { ChartFacts } from "./publishedAnalysis";

export function chartCharacteristics(analysis: PatternAnalysis<PatternObservation> | undefined, facts: ChartFacts | undefined, options: PatternOptions) {
  const groups = [
    { label: "패턴 구조", kinds: PATTERN_GROUPS.flatMap((group) => group.kinds).filter((kind) => !isStructureKind(kind)) },
    { label: "추세·위치", kinds: ["uptrend", "downtrend", "support", "resistance"] as PatternKind[] },
  ].map((group) => ({ label: group.label, items: group.kinds.flatMap((kind) => {
    const selected = options.kind === kind || options.facts.includes(kind);
    const match = matchingPattern(analysis, { ...DEFAULT_PATTERN_OPTIONS, lookback: options.lookback, recent: options.recent,
      ...(selected ? options : {}), kind, volume: selected ? options.volume : false });
    return match ? [{ key: kind as string, label: PATTERN_LABELS[kind] as string, selected,
      detail: `${patternStageLabel(match)} · ${displayPatternDate(match.eventDate)} 확인` }] : [];
  }) }));
  groups.push({ label: "검색 조합", items: Object.entries(SETUP_LABELS).flatMap(([key, label]) =>
    facts?.status === "ok" && facts.setups.includes(key)
      ? [{ key, label, selected: options.setups.includes(key), detail: "조합의 모든 수치 조건 충족" }] : []) });
  return groups;
}

export function ChartCharacteristics({ analysis, facts, options, loading = false, compact = false }: {
  analysis?: PatternAnalysis<PatternObservation>; facts?: ChartFacts; options: PatternOptions; loading?: boolean; compact?: boolean;
}) {
  const groups = chartCharacteristics(analysis, facts, options);
  const representative = groups.flatMap((group) => group.items)[0];
  const unavailable = !analysis || analysis.status !== "ok";
  if (compact) {
    const items = groups.flatMap(group => group.items);
    return <span className="scanner-mobile-characteristic">{representative?.label || (loading ? "불러오는 중" : unavailable ? "분석 자료 확인 필요" : "")}{items.length > 1 ? <small> +{items.length - 1}</small> : null}</span>;
  }
  return <PublicInfoHint label="차트 특징" detail={<div className="chart-characteristics-help">
    {groups.map((group) => <section key={group.label}>
      <strong>{group.label}</strong>
      {group.items.length ? <ul>{group.items.map((item) => <li key={item.key}>
        <span>{item.label}{item.selected && <b className="chart-search-match"> · 이번 검색</b>}</span>
        <small>{item.detail}</small>
      </li>)}</ul> : <p>{group.label !== "검색 조합" && unavailable ? "분석 자료 확인 필요" : "해당 없음"}</p>}
    </section>)}
    {analysis?.asOf && <small>일봉 {displayPatternDate(analysis.asOf)} 기준 · 최근 {options.recent}봉 내 확인</small>}
  </div>}>
    <strong className="scanner-single-line">{representative?.label || (loading ? "불러오는 중" : unavailable ? "분석 자료 확인 필요" : "해당 없음")}</strong>
  </PublicInfoHint>;
}
