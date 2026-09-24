import { hasPriceGeometry, type SearchChartEvidence } from "./searchChartEvidence";
import { RuleHelp } from "./SearchConditionBuilders";
import { displayPatternDate } from "./patternPresentation";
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
    {!items.length && !otherConditions.length && !loading && <p className="search-results-status">전달된 검색 조건이 없습니다. 종목정보에서 기존 지표와 차트 패턴을 확인할 수 있습니다.</p>}
    {([
      { key: "general", label: "일반" }, { key: "events", label: "이벤트" }, { key: "scores", label: "점수" },
    ] as const).map((group) => {
      const entries = items.filter((item) => (item.group || "general") === group.key);
      if (!entries.length && !(group.key === "general" && otherConditions.length)) return null;
      return <section key={group.key} className="search-results-group" data-result-group={group.key} aria-label={`${group.label} 검색결과`}>
        <h2>{group.label}<span>{entries.length + (group.key === "general" ? otherConditions.length : 0)}</span></h2>
        {entries.map((item) => {
          const drawableItem = hasPriceGeometry(item), legacy = !item.id.startsWith("event:") && Boolean(item.matchedDates && item.matchedDates.length > 1);
          const dateLabel = group.key === "events" ? "발생일" : "충족일";
          return <article key={item.id} className="search-result-card" data-condition-id={item.id} data-selected-date={item.selectedDate}>
            <div className="search-result-card-heading"><h3>{item.label}</h3>{item.help && <RuleHelp detail={item.help} label={`${item.label} 도움말`} />}</div>
            <div className="search-result-display-actions">
              {drawableItem ? <label><input type="checkbox" aria-label={`${item.label} 차트 표시`} checked={!hidden.has(item.id)} onChange={(event) => {
                const next = new Set(hidden); if (event.target.checked) next.delete(item.id); else next.add(item.id); onChange(next);
              }} />차트 표시</label> : <span className="search-result-numeric-only">수치 근거</span>}
              {drawableItem && drawable.length > 1 && <button type="button" aria-label={`${item.label}만 표시`} onClick={() => onChange(new Set(items.filter((other) => other.id !== item.id).map((other) => other.id)))}>이 조건만</button>}
            </div>
            {item.matchedDates && item.matchedDates.length > 1 ? <label className="search-result-date">{dateLabel}{legacy ? " (기존 조건)" : ""}
              <select aria-label={`${item.label} ${dateLabel}`} value={item.selectedDate} onChange={(event) => onSelectDate(item.id, event.target.value)}>
                {item.matchedDates.map((match) => <option key={match.date} value={match.date}>{displayPatternDate(match.date)}</option>)}
              </select>
            </label> : null}
            <p className="search-result-summary">{item.explanation}</p>
            {item.observations?.length ? <dl className="search-result-observations">{item.observations.map((entry, i) => <div key={i}><dt>{entry.label}</dt><dd>{entry.value}</dd></div>)}</dl> : null}
            {item.overlay?.readouts?.filter((readout) => readout.bars?.length).map((readout, i) => {
              const maximum = Math.max(1, ...readout.bars!.map((bar) => bar.value)), unit = readout.barUnit || "주";
              return <figure className="search-result-bars" key={i} aria-label={`${readout.label} 비교 · ${item.selectedDate ? displayPatternDate(item.selectedDate) : asOf} 기준`}>
                <figcaption>{item.selectedDate ? displayPatternDate(item.selectedDate) : asOf} · 같은 {unit} 척도</figcaption>
                {readout.bars!.map((bar) => <div className="search-result-bar" key={bar.label}>
                  <span>{bar.label}</span><strong>{bar.value.toLocaleString("ko-KR", { maximumFractionDigits: 2 })}{unit}</strong>
                  <span className="search-result-bar-track" aria-hidden="true"><i style={{ width: `${Math.max(0, bar.value) / maximum * 100}%` }} /></span>
                </div>)}
                {readout.context && <p>{readout.context}</p>}
              </figure>;
            })}
            {item.details && <details className="search-result-details"><summary>수치와 차트 근거</summary><p>{item.details}</p></details>}
          </article>;
        })}
        {group.key === "general" && otherConditions.length > 0 && <article className="search-result-card search-result-list-filters"><h3>목록 검색 조건</h3>{otherConditions.map((condition, i) => <p key={i}>{condition}</p>)}</article>}
      </section>;
    })}
  </div>;
}
