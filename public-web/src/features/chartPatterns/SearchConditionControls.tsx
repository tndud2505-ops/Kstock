import type { ReactNode } from "react";
import type { SearchChartEvidence } from "./searchChartEvidence";

export function SearchConditionControls({ items, hidden, onChange, loading, asOf, analysis = false, empty, renderHelp, onSelectDate, inline = false }: {
  items: SearchChartEvidence[]; hidden: Set<string>; onChange: (hidden: Set<string>) => void; loading: boolean; asOf: string;
  analysis?: boolean; empty?: ReactNode; renderHelp?: (id: string) => ReactNode;
  onSelectDate?: (id: string, date: string) => void;
  inline?: boolean;
}) {
  const available = items.filter((item) => item.overlay);
  const count = available.filter((item) => !hidden.has(item.id)).length;
  if (!items.length && !analysis) return null;
  const content = <section className="chart-tools-menu-body search-condition-controls" aria-label={analysis ? "실제 차트 패턴" : "검색 조건 표시"}>
      <div className="search-condition-actions">
        <button type="button" disabled={!available.length} onClick={() => onChange(new Set())}>전체 켜기</button>
        <button type="button" disabled={!available.length} onClick={() => onChange(new Set(items.map((item) => item.id)))}>전체 끄기</button>
        <span className="search-visible-count">표시 {count}/{items.length}</span>
      </div>
      <p className="search-condition-date">{asOf} 일봉 기준 · 차트 표시만 변경</p>
      {loading ? <p role="status">차트 근거 불러오는 중…</p> : !items.length ? empty : items.map((item) => <div key={item.id} className="search-condition-row">
        <label>
          <input type="checkbox" checked={Boolean(item.overlay) && !hidden.has(item.id)} disabled={!item.overlay} onChange={(event) => {
            const next = new Set(hidden); if (event.target.checked) next.delete(item.id); else next.add(item.id); onChange(next);
          }} />
          <span className="search-condition-copy"><strong style={{ color: item.overlay?.color }}>{item.label}</strong>{item.presentation ? <span className="search-evidence-kind">{item.presentation}</span> : null}<small>{item.explanation}</small></span>
        </label>
        {item.matchedDates && item.matchedDates.length > 1 && <label className="search-match-date">충족일 <select aria-label={`${item.label} 충족일`} value={item.selectedDate} onChange={(e) => onSelectDate?.(item.id, e.target.value)}>
          {item.matchedDates.map((match) => <option key={match.date} value={match.date}>{`${match.date.slice(0, 4)}.${match.date.slice(4, 6)}.${match.date.slice(6, 8)}`}</option>)}
        </select></label>}
        {item.overlay && available.length > 1 && <button className="search-condition-only" type="button" aria-label={`${item.label}만 표시`} onClick={() => onChange(new Set(items.filter((other) => other.id !== item.id).map((other) => other.id)))}>이 조건만</button>}
        {item.details ? <details className="search-condition-details"><summary>수치와 기준</summary><p>{item.details}</p></details> : null}
        {item.help ? <details className="search-condition-help"><summary>조건 설명</summary><p>{item.help}</p></details> : null}
        {renderHelp?.(item.id)}
      </div>)}
    </section>;
  return inline ? <div className="chart-pattern-inline">{content}</div> : <details className={`chart-tools-menu ${analysis ? "chart-analysis-menu" : "chart-search-menu"}`} onKeyDown={(event) => {
    if (event.key === "Escape") { event.currentTarget.open = false; event.currentTarget.querySelector("summary")?.focus(); }
  }}><summary>{analysis ? "차트 패턴" : "검색 조건"}{items.length ? ` · ${items.length}` : ""}</summary>{content}</details>;
}
