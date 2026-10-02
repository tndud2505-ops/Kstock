import type { ReactNode } from "react";
import { hasPriceGeometry, type SearchChartEvidence } from "./searchChartEvidence";
import { RuleHelp } from "./SearchConditionBuilders";
import { displayPatternDate, PATTERN_LABELS, isStructureKind, type PatternKind } from "./patternPresentation";
import { PatternSchematic } from "./PatternControls";

export function SearchEvidenceRow({ item, checked, onToggle, onOnly, onFocus, onSelectDate, asOf, help }: {
  item: SearchChartEvidence; checked: boolean; onToggle: (visible: boolean) => void;
  onOnly?: () => void; onSelectDate?: (id: string, date: string) => void; asOf: string; help?: ReactNode;
  onFocus?: (active: boolean) => void;
}) {
  const drawable = hasPriceGeometry(item);
  const patternId = item.id.replace(/^analysis:/, "").replace(/^pattern:/, "");
  const kind = (item.id.startsWith("pattern:") || item.id.startsWith("analysis:pattern:")) && patternId in PATTERN_LABELS ? patternId as PatternKind : undefined;
  const latest = item.id.startsWith("pattern:") || item.id.startsWith("analysis:pattern:") ? undefined : item.observations?.[item.observations.length - 1];
  const dateLabel = item.group === "events" ? "발생일" : "충족일";
  return <article className="search-result-row" data-condition-id={item.id} data-selected-date={item.selectedDate}>
    {drawable ? <input className="search-result-toggle" type="checkbox" aria-label={`${item.label} 차트 표시`} checked={checked} onChange={event => onToggle(event.target.checked)} /> : <span className="search-result-no-plot" aria-hidden="true">·</span>}
    <details className="search-result-disclosure" onToggle={event => { if (drawable) { if (event.currentTarget.open) onToggle(true); onFocus?.(event.currentTarget.open); } }}>
      <summary><span className="search-result-title">{drawable && <i className="search-condition-swatch" style={{ background: item.overlay?.color }} aria-hidden="true" />}{item.label.replace(/ · 최신 (일봉|자료) 기준$/, "")}</span>
        <span className="search-result-current">{item.caution ? "주의 · " : ""}{latest ? latest.value : item.explanation}</span><span className="search-result-chevron" aria-hidden="true">›</span>
      </summary>
      <div className="search-result-expanded">
        <div className="search-result-display-actions">
          <span className="search-result-numeric-only">{drawable ? "차트 근거" : "수치 근거"}</span>
          {item.help && <RuleHelp detail={kind ? <div className="pattern-condition-help"><p>{item.help}</p><figure>
            <PatternSchematic kind={kind} /><figcaption>{isStructureKind(kind) ? "개념도 · 회색: 가격 흐름 / 색상 실선: 근거 구간 / 색상 점선: 연장 구간" : "개념도 · 가격 흐름과 경계"}<br />실제 종목 데이터가 아닙니다.</figcaption>
          </figure></div> : item.help} label={`${item.label} 도움말`} />}
        </div>
        {item.matchedDates && item.matchedDates.length > 1 && <label className="search-result-date">{dateLabel}
          <select aria-label={`${item.label} ${dateLabel}`} value={item.selectedDate} onChange={event => onSelectDate?.(item.id, event.target.value)}>
            {item.matchedDates.map(match => <option key={match.date} value={match.date}>{displayPatternDate(match.date)}</option>)}
          </select>
        </label>}
        {latest && <p className="search-result-summary">{item.explanation}</p>}
        {item.observations?.length ? <dl className="search-result-observations">{item.observations.map((entry, i) => <div key={i}><dt>{entry.label}</dt><dd>{entry.value}</dd></div>)}</dl> : null}
        {item.overlay?.readouts?.filter(readout => readout.bars?.length).map((readout, i) => {
          const maximum = Math.max(1, ...readout.bars!.map(bar => bar.value)), unit = readout.barUnit || "주";
          return <figure className="search-result-bars" key={i} aria-label={`${readout.label} 비교 · ${item.selectedDate ? displayPatternDate(item.selectedDate) : asOf} 기준`}>
            <figcaption>{item.selectedDate ? displayPatternDate(item.selectedDate) : asOf} · 같은 {unit} 척도</figcaption>
            {readout.bars!.map(bar => <div className="search-result-bar" key={bar.label}>
              <span>{bar.label}</span><strong>{bar.value.toLocaleString("ko-KR", { maximumFractionDigits: 2 })}{unit}</strong>
              <span className="search-result-bar-track" aria-hidden="true"><i style={{ width: `${Math.max(0, bar.value) / maximum * 100}%` }} /></span>
            </div>)}
            {readout.context && <p>{readout.context}</p>}
          </figure>;
        })}
        {item.details && <p className="search-result-proof">{item.details}</p>}
        {help}
      </div>
    </details>
    {drawable && onOnly && <button className="search-result-only" type="button" aria-label={`${item.label}만 표시`} onClick={onOnly}>이 조건만 보기</button>}
  </article>;
}
