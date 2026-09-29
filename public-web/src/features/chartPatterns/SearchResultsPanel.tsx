import { hasPriceGeometry, type SearchChartEvidence } from "./searchChartEvidence";
import { SearchEvidenceRow } from "./SearchEvidenceRow";
import "./searchResults.css";

export function SearchResultsPanel({ items, hidden, onChange, onSelectDate, asOf, saved, loading, otherConditions = [] }: {
  items: SearchChartEvidence[]; hidden: Set<string>; onChange: (hidden: Set<string>) => void;
  onSelectDate: (id: string, date: string) => void; asOf: string; saved: boolean; loading: boolean;
  otherConditions?: string[];
}) {
  const drawable = items.filter(hasPriceGeometry);
  const count = drawable.filter((item) => !hidden.has(item.id)).length;
  return <div className="search-results-panel">
    <div className="search-results-actions">
      <button type="button" disabled={!drawable.length} onClick={() => onChange(new Set())}>전체 표시</button>
      <button type="button" disabled={!drawable.length} onClick={() => onChange(new Set(items.map((item) => item.id)))}>전체 숨김</button>
      <span>차트 {count}/{drawable.length}</span>
    </div>
    <p className="search-results-basis">{saved ? "검색 당시 기준" : "현재 공개 자료 · 검색 당시 기록 없음"}{asOf ? ` · ${asOf}` : ""}</p>
    {loading && <p className="search-results-status" role="status">일봉 근거 확인 중…</p>}
    {!items.length && !otherConditions.length && !loading && <p className="search-results-status">전달된 검색 조건이 없습니다. 차트분석에서 해당 종목의 유형·패턴을 확인하세요.</p>}
    {([
      { key: "general", label: "일반" }, { key: "events", label: "이벤트" }, { key: "scores", label: "점수" },
    ] as const).map((group) => {
      const entries = items.filter((item) => (item.group || "general") === group.key);
      if (!entries.length && !(group.key === "general" && otherConditions.length)) return null;
      return <section key={group.key} className="search-results-group" data-result-group={group.key} aria-label={`${group.label} 검색결과`}>
        <h2>{group.label}<span>{entries.length + (group.key === "general" ? otherConditions.length : 0)}</span></h2>
        {entries.map(item => <SearchEvidenceRow key={item.id} item={item} checked={!hidden.has(item.id)} asOf={asOf} onSelectDate={onSelectDate}
          onToggle={visible => { const next = new Set(hidden); if (visible) next.delete(item.id); else next.add(item.id); onChange(next); }}
          onOnly={drawable.length > 1 ? () => onChange(new Set(items.filter(other => other.id !== item.id).map(other => other.id))) : undefined} />)}
        {group.key === "general" && otherConditions.length > 0 && <ul className="search-result-list-filters">{otherConditions.map((condition, i) => <li key={i}>{condition}</li>)}</ul>}
      </section>;
    })}
  </div>;
}
