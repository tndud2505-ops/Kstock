import { displayPatternDate, type PatternAnalysis } from "./patternPresentation";
import { type SearchChartEvidence } from "./searchChartEvidence";
import { SearchEvidenceRow } from "./SearchEvidenceRow";

export function ChartAnalysisPanel({ analysis, items, hidden, onChange, loading, onRetry, recommendationStatus, onRecommendationRetry, indicatorTargetRef, onShowOnly, focusedId, allowFocus = false }: {
  onShowOnly?: (id: string) => void; focusedId?: string | null; allowFocus?: boolean;
  indicatorTargetRef?: (element: HTMLDivElement | null) => void;
  analysis: PatternAnalysis; items: SearchChartEvidence[]; hidden: Set<string>;
  onChange: (hidden: Set<string>) => void; loading: boolean; onRetry?: () => void; recommendationStatus?: string; onRecommendationRetry?: () => void;
}) {
  const groups = [
    { id: "recommendations", label: "추천 조합", entries: items.filter(item => item.id.startsWith("analysis:recommendation:") && !item.caution && !item.id.endsWith(":VOLUME_EXPANSION")) },
    { id: "supplementary", label: "거래량", entries: items.filter(item => item.id.endsWith(":VOLUME_EXPANSION")) },
    { id: "cautions", label: "주의 상태", entries: items.filter(item => item.caution) },
    { id: "patterns", label: "차트 모양", entries: items.filter(item => item.id.startsWith("analysis:pattern:")) },
  ];
  return <div className="search-results-panel chart-analysis-panel">
    {recommendationStatus && <div className="search-results-status" role="status"><p>{recommendationStatus}</p>{onRecommendationRetry && <button type="button" onClick={onRecommendationRetry}>다시 불러오기</button>}</div>}
    {loading ? <p className="search-results-status" role="status">분석 자료 불러오는 중</p>
      : analysis.status !== "ok" ? <div className="search-results-status" role="status"><p>{analysis.status === "insufficient" ? `차트 모양을 분석할 봉 수가 부족합니다. ${analysis.reason}` : `분석 자료를 확인할 수 없습니다. ${analysis.reason}`}</p>{onRetry && <button type="button" onClick={onRetry}>다시 불러오기</button>}</div>
      : !items.length ? <p className="search-results-status" role="status">현재 기준에 해당하는 유형·패턴이 없습니다.</p> : null}
    {!loading && groups.filter(group => group.entries.length).map(group => <section className="search-results-group" key={group.label} aria-label={group.label}>
      <h2>{group.label}<span>{group.entries.length}</span></h2>
      {group.entries.map(item => <SearchEvidenceRow key={item.id} item={item} asOf={displayPatternDate(analysis.asOf)} checked={!hidden.has(item.id)}
        focused={focusedId === (item.overlay?.id || item.id)} onShowOnly={onShowOnly && (allowFocus || focusedId === (item.overlay?.id || item.id)) ? () => onShowOnly(item.id) : undefined}
        onToggle={visible => { const next = new Set(hidden); if (visible) next.delete(item.id); else next.add(item.id); onChange(next); }}
        />)}
    </section>)}
    <section className="search-results-group" aria-label="지표"><h2>지표</h2><div ref={indicatorTargetRef} /></section>
  </div>;
}
