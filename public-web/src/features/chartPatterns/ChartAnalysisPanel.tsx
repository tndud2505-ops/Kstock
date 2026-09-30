import { PatternSchematic } from "./PatternControls";
import { displayPatternDate, type PatternAnalysis, type PatternKind } from "./patternPresentation";
import { hasPriceGeometry, type SearchChartEvidence } from "./searchChartEvidence";
import { SearchEvidenceRow } from "./SearchEvidenceRow";

export function ChartAnalysisPanel({ analysis, items, hidden, onChange, loading, onRetry, recommendationStatus, onRecommendationRetry }: {
  analysis: PatternAnalysis; items: SearchChartEvidence[]; hidden: Set<string>;
  onChange: (hidden: Set<string>) => void; loading: boolean; onRetry: () => void; recommendationStatus?: string; onRecommendationRetry?: () => void;
}) {
  const drawable = items.filter(hasPriceGeometry);
  const groups = [
    { label: "추천 조합", entries: items.filter(item => item.id.startsWith("analysis:recommendation:")) },
    { label: "차트 모양", entries: items.filter(item => item.id.startsWith("analysis:pattern:")) },
  ];
  return <div className="search-results-panel chart-analysis-panel">
    <div className="search-results-actions">
      <button type="button" disabled={!drawable.length} onClick={() => onChange(new Set())}>전체 표시</button>
      <button type="button" disabled={!drawable.length} onClick={() => onChange(new Set(items.map(item => item.id)))}>전체 숨김</button>
      <span>차트 {drawable.filter(item => !hidden.has(item.id)).length}/{drawable.length}</span>
    </div>
    <p className="search-results-basis">{displayPatternDate(analysis.asOf)} 일봉 · 차트 모양은 최근 10봉 내 확인</p>
    {recommendationStatus && <div className="search-results-status" role="status"><p>{recommendationStatus}</p>{onRecommendationRetry && <button type="button" onClick={onRecommendationRetry}>다시 불러오기</button>}</div>}
    {loading ? <p className="search-results-status" role="status">차트 분석 불러오는 중…</p>
      : analysis.status !== "ok" ? <div className="search-results-status" role="status"><p>{analysis.status === "insufficient" ? "차트 모양을 분석할 봉 수가 부족합니다." : "분석 자료를 확인할 수 없습니다."}</p><button type="button" onClick={onRetry}>다시 불러오기</button></div>
      : !items.length ? <p className="search-results-status" role="status">현재 기준에 해당하는 유형·패턴이 없습니다.</p> : null}
    {!loading && groups.filter(group => group.entries.length).map(group => <section className="search-results-group" key={group.label} aria-label={group.label}>
      <h2>{group.label}<span>{group.entries.length}</span></h2>
      {group.entries.map(item => <SearchEvidenceRow key={item.id} item={item} asOf={displayPatternDate(analysis.asOf)} checked={!hidden.has(item.id)}
        onToggle={visible => { const next = new Set(hidden); if (visible) next.delete(item.id); else next.add(item.id); onChange(next); }}
        onOnly={drawable.length > 1 ? () => onChange(new Set(items.filter(other => other.id !== item.id).map(other => other.id))) : undefined}
        help={item.id.startsWith("analysis:pattern:") ? <figure className="analysis-pattern-example"><PatternSchematic kind={item.id.slice(17) as PatternKind} /><figcaption>모양 예시</figcaption></figure> : undefined} />)}
    </section>)}
  </div>;
}
