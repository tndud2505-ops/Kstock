import { PatternSchematic } from "./PatternControls";
import { PATTERN_EXPLANATIONS, patternStateExplanation } from "./patternExplanations";
import { PATTERN_LABELS, displayPatternDate, type PatternAnalysis, type PatternMatch } from "./patternPresentation";
import { SearchConditionControls } from "./SearchConditionControls";
import type { SearchChartEvidence } from "./searchChartEvidence";

export function PatternInspector({ analysis, matches, items, hidden, onChange, loading, onRetry, inline = false }: {
  analysis: PatternAnalysis; matches: PatternMatch[]; items: SearchChartEvidence[];
  hidden: Set<string>; onChange: (hidden: Set<string>) => void; loading: boolean; onRetry: () => void;
  inline?: boolean;
}) {
  return <SearchConditionControls analysis inline={inline} items={items} hidden={hidden} onChange={onChange} loading={loading}
    asOf={displayPatternDate(analysis.asOf)}
    empty={analysis.status === "ok" ? <p role="status">해당 분석 없음</p>
      : analysis.status === "insufficient" ? <p role="status">분석할 봉 수가 부족합니다.</p>
      : <div role="status"><p>분석 자료를 확인할 수 없습니다.</p><button type="button" onClick={onRetry}>다시 불러오기</button></div>}
    renderHelp={(id) => {
      const match = matches.find((item) => `pattern:${item.kind}` === id);
      if (!match) return null;
      return <details className="pattern-menu-explanation">
        <summary>{PATTERN_LABELS[match.kind]} 설명 보기</summary>
        <div>
          <figure className="pattern-menu-example"><PatternSchematic kind={match.kind} /><figcaption>모양 예시 · 실선: 가격 흐름 · 점선: 경계</figcaption></figure>
          <p>{PATTERN_EXPLANATIONS[match.kind]}</p><p>{patternStateExplanation(match)}</p>
        </div>
      </details>;
    }} />;
}
