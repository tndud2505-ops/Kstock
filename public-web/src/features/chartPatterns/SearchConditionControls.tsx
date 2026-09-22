import type { SearchChartEvidence } from "./searchChartEvidence";

export function SearchConditionControls({ items, hidden, onChange, loading, asOf }: {
  items: SearchChartEvidence[]; hidden: Set<string>; onChange: (hidden: Set<string>) => void; loading: boolean; asOf: string;
}) {
  const available = items.filter((item) => item.overlay);
  const count = available.filter((item) => !hidden.has(item.id)).length;
  if (!items.length) return null;
  return <details className="chart-tools-menu chart-search-menu" onKeyDown={(event) => {
    if (event.key === "Escape") { event.currentTarget.open = false; event.currentTarget.querySelector("summary")?.focus(); }
  }}>
    <summary>검색 조건{count ? ` · ${count}` : ""}</summary>
    <section className="chart-tools-menu-body search-condition-controls" aria-label="검색 조건 표시">
      <div className="search-condition-actions">
        <button type="button" disabled={!available.length} onClick={() => onChange(new Set())}>전체 켜기</button>
        <button type="button" disabled={!available.length} onClick={() => onChange(new Set(items.map((item) => item.id)))}>전체 끄기</button>
      </div>
      <p className="search-condition-date">{asOf} 일봉 기준 · 차트 표시만 변경</p>
      {loading ? <p role="status">검색 근거 불러오는 중…</p> : items.map((item) => <div key={item.id} className="search-condition-row">
        <label>
          <input type="checkbox" checked={Boolean(item.overlay) && !hidden.has(item.id)} disabled={!item.overlay} onChange={(event) => {
            const next = new Set(hidden); if (event.target.checked) next.delete(item.id); else next.add(item.id); onChange(next);
          }} />
          <span className="search-condition-copy"><strong style={{ color: item.overlay?.color }}>{item.label}</strong><small>{item.explanation}</small></span>
        </label>
        {item.overlay && <button className="search-condition-only" type="button" aria-label={`${item.label}만 표시`} onClick={() => onChange(new Set(items.filter((other) => other.id !== item.id).map((other) => other.id)))}>이 조건만</button>}
      </div>)}
    </section>
  </details>;
}
