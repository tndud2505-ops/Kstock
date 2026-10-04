import { PanelDisplayOptions, usePanelDisplayOptions } from "./PanelDisplayOptions";
import { hasPriceGeometry, type SearchChartEvidence } from "./searchChartEvidence";
import { SearchEvidenceRow } from "./SearchEvidenceRow";
import "./searchResults.css";

export function SearchResultsPanel({ items, hidden, onChange, onFocusCondition, onSelectDate, asOf, saved, loading, error = false, onRetry, otherConditions = [] }: {
  items: SearchChartEvidence[]; hidden: Set<string>; onChange: (hidden: Set<string>) => void;
  onSelectDate: (id: string, date: string) => void; asOf: string; saved: boolean; loading: boolean;
  otherConditions?: string[];
  onFocusCondition?: (id: string, active: boolean) => void;
  error?: boolean; onRetry?: () => void;
}) {
  const display = usePanelDisplayOptions("results");
  const drawable = items.filter(hasPriceGeometry);
  const count = drawable.filter((item) => !hidden.has(item.id)).length;
  return <div className="search-results-panel">
    <PanelDisplayOptions options={[{ id: "general", label: "일반 조건" }, { id: "events", label: "이벤트 조건" }, { id: "scores", label: "점수 조건" }]} {...display} />
    <div className="search-results-actions">
      <button type="button" disabled={!drawable.length} onClick={() => onChange(new Set())}>전체 보기</button>
      <button type="button" disabled={!drawable.length} onClick={() => onChange(new Set(items.map((item) => item.id)))}>전체 숨김</button>
      {!loading && !error && <span>차트 표시 {count}/{drawable.length}개</span>}
    </div>
    <p className="search-results-basis">{saved ? "검색 당시 기준" : "현재 공개 자료 · 검색 당시 기록 없음"}{asOf ? ` · ${asOf}` : ""}</p>
    {loading && <p className="search-results-status" role="status">분석 자료 불러오는 중</p>}
    {!loading && error && <div className="search-results-status" role="status"><p>분석 자료를 확인할 수 없습니다.</p>{onRetry && <button type="button" onClick={onRetry}>다시 불러오기</button>}</div>}
    {!items.length && !otherConditions.length && !loading && <p className="search-results-status">전달된 검색 조건이 없습니다. 차트분석에서 해당 종목의 유형·패턴을 확인하세요.</p>}
    {([
      { key: "general", label: "일반" }, { key: "events", label: "이벤트" }, { key: "scores", label: "점수" },
    ] as const).map((group) => {
      const entries = items.filter((item) => (item.group || "general") === group.key);
      if (display.hidden.includes(group.key) || loading || error || (!entries.length && !(group.key === "general" && otherConditions.length))) return null;
      return <section key={group.key} className="search-results-group" data-result-group={group.key} aria-label={`${group.label} 검색결과`}>
        <h2>{group.key === "general" ? "적용한 검색 조건" : `${group.label} 조건`}<span>{entries.length + (group.key === "general" ? otherConditions.length : 0)}개</span></h2>
        {entries.map(item => <SearchEvidenceRow key={item.id} item={item} checked={!hidden.has(item.id)} asOf={asOf} onSelectDate={onSelectDate}
          onToggle={visible => { const next = new Set(hidden); if (visible) next.delete(item.id); else next.add(item.id); onChange(next); }}
          onFocus={active => onFocusCondition?.(item.id, active)}
          onOnly={drawable.length > 1 ? () => onChange(new Set(items.filter(other => other.id !== item.id).map(other => other.id))) : undefined} />)}
        {group.key === "general" && otherConditions.length > 0 && <ul className="search-result-list-filters">{otherConditions.map((condition, i) => <li key={i}>{condition}</li>)}</ul>}
      </section>;
    })}
  </div>;
}
