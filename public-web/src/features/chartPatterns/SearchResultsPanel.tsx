import type { ChartInterval } from "@shared/components/chartTimeframe";
import { INTERVAL_LABELS } from "@shared/components/chartTimeframe";
import type { SearchChartEvidence } from "./searchChartEvidence";
import { SearchEvidenceRow } from "./SearchEvidenceRow";
import "./searchResults.css";

export function SearchResultsPanel({ items, hidden, onChange, onSelectDate, onShowOnly, focusedId, allowFocus = false, asOf, loading, error = false, onRetry, otherConditions = [], interval, onIntervalChange, period, dailyRequested }: {
  items: SearchChartEvidence[]; hidden: Set<string>; onChange: (hidden: Set<string>) => void;
  onSelectDate: (id: string, date: string) => void; asOf: string; loading: boolean;
  otherConditions?: string[]; error?: boolean; onRetry?: () => void;
  dailyRequested: boolean;
  onShowOnly: (id: string, interval: ChartInterval) => void; focusedId?: string | null; allowFocus?: boolean;
  interval: ChartInterval; onIntervalChange: (interval: ChartInterval) => void;
  period?: { interval: "week" | "month"; items: SearchChartEvidence[]; hidden: Set<string>; loading: boolean; verified: boolean; label: string; onChange: (hidden: Set<string>) => void };
}) {
  const patterns = items.filter(item => Boolean(item.patternKind) || item.id.startsWith("pattern:"));
  const general = items.filter(item => !patterns.includes(item));
  const groups = [
    ...(patterns.length ? [{ interval: "day" as ChartInterval, items: patterns, hidden, onChange }] : []),
    ...(period ? [period] : []),
  ];
  const selected = groups.find(group => group.interval === interval) ?? groups[0];
  const renderRows = (entries: SearchChartEvidence[], hiddenRows: Set<string>, change: (hidden: Set<string>) => void, target: ChartInterval) => entries.map(item =>
    <SearchEvidenceRow key={item.id} item={item} checked={!hiddenRows.has(item.id)} asOf={asOf} onSelectDate={onSelectDate} onActivate={() => onIntervalChange(target)}
      focused={focusedId === (item.overlay?.id || item.id)} onShowOnly={allowFocus || focusedId === (item.overlay?.id || item.id) ? () => onShowOnly(item.id, target) : undefined}
      onToggle={visible => { onIntervalChange(target); const next = new Set(hiddenRows); if (visible) next.delete(item.id); else next.add(item.id); change(next); }} />);
  return <div className="search-results-panel">
    {selected && <section className="search-results-group" aria-label="검색한 차트 패턴" data-period-search-status={period ? period.loading ? "loading" : period.verified ? "matched" : "unavailable" : undefined}>
      {groups.length > 1 ? <div className="search-pattern-tabs" role="tablist" aria-label="패턴 검색결과 봉 기준" onKeyDown={event => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
        const buttons = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('button'));
        const current = buttons.indexOf(document.activeElement as HTMLButtonElement);
        const next = event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1 : (current + (event.key === "ArrowRight" ? 1 : buttons.length - 1)) % buttons.length;
        event.preventDefault(); buttons[next].click(); buttons[next].focus();
      }}>{groups.map(group => <button type="button" role="tab" key={group.interval} id={`search-pattern-tab-${group.interval}`} aria-controls="search-pattern-panel" aria-selected={selected.interval === group.interval} tabIndex={selected.interval === group.interval ? 0 : -1} onClick={() => onIntervalChange(group.interval)}>{INTERVAL_LABELS[group.interval]} 결과</button>)}</div>
        : <h2>{INTERVAL_LABELS[selected.interval]} 패턴</h2>}
      <div id="search-pattern-panel" role={groups.length > 1 ? "tabpanel" : undefined} aria-labelledby={groups.length > 1 ? `search-pattern-tab-${selected.interval}` : undefined}>
        {period && selected.interval === period.interval && (period.loading ? <p role="status">패턴 불러오는 중</p> : !period.verified ? <p role="status">{period.label} · 검색했던 패턴을 현재 자료에서 확인할 수 없습니다.</p> : null)}
        {(selected.interval !== "day" || (!loading && !error)) && renderRows(selected.items, selected.hidden, selected.onChange, selected.interval)}
      </div>
    </section>}
    {loading && dailyRequested && <p className="search-results-status" role="status">분석 자료 불러오는 중</p>}
    {!loading && error && dailyRequested && <div className="search-results-status" role="status"><p>일봉 조건 자료를 확인할 수 없습니다.</p>{onRetry && <button type="button" onClick={onRetry}>다시 불러오기</button>}</div>}
    {!loading && !error && (general.length > 0 || otherConditions.length > 0) && <section className="search-results-group" aria-label="일반 검색조건">
      <h2>검색 조건</h2>
      {renderRows(general, hidden, onChange, "day")}
      {otherConditions.length > 0 && <ul className="search-result-list-filters">{otherConditions.map((condition, i) => <li key={i}>{condition}</li>)}</ul>}
    </section>}
  </div>;
}
