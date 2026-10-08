import type { ReactNode } from "react";
import { hasPriceGeometry, type SearchChartEvidence } from "./searchChartEvidence";
import { displayPatternDate, PATTERN_LABELS, type PatternKind } from "./patternPresentation";
import { PatternSchematic } from "./PatternControls";

export function SearchEvidenceRow({ item, checked, onToggle, onOnly, onSelectDate, asOf, help }: {
  item: SearchChartEvidence; checked: boolean; onToggle: (visible: boolean) => void;
  onOnly?: () => void; onSelectDate?: (id: string, date: string) => void; asOf: string; help?: ReactNode;
}) {
  const drawable = hasPriceGeometry(item);
  const patternId = item.id.replace(/^analysis:/, "").replace(/^pattern:/, "");
  const kind = (item.id.startsWith("pattern:") || item.id.startsWith("analysis:pattern:")) && patternId in PATTERN_LABELS ? patternId as PatternKind : undefined;
  const level = kind === "support" || kind === "resistance";
  const roleReversal = level && Boolean(item.overlay?.marks.some(mark => mark.label.includes(kind === "support" ? "고점" : "저점")));
  const latest = item.id.startsWith("pattern:") || item.id.startsWith("analysis:") ? undefined : item.observations?.[item.observations.length - 1];
  const dateLabel = item.group === "events" ? "발생일" : "충족일";
  const summary = latest?.value || item.compactSummary || item.explanation;
  const barReadouts = item.overlay?.readouts?.filter(readout => readout.bars?.length) || [];
  const swatch = item.overlay?.colorLineKey ? `var(--chart-${item.overlay.colorLineKey}-color, ${item.overlay.color})` : item.overlay?.color;
  return <article className="search-result-row" data-condition-id={item.id} data-selected-date={item.selectedDate}>
    {drawable ? <input className="search-result-toggle" type="checkbox" aria-label={`${item.label} 차트 표시`} checked={checked} onChange={event => onToggle(event.target.checked)} /> : <span className="search-result-no-plot" aria-hidden="true">·</span>}
    <details className="search-result-disclosure">
      <summary><span className="search-result-title">{drawable && <i className="search-condition-swatch" style={{ background: swatch }} aria-hidden="true" />}{item.label.replace(/ · 최신 (일봉|자료) 기준$/, "")}</span>
        <span className="search-result-current">{item.caution ? "주의 · " : ""}{summary}</span><span className="search-result-chevron" aria-hidden="true">›</span>
      </summary>
      <div className="search-result-expanded">
        {item.matchedDates && item.matchedDates.length > 1 && <label className="search-result-date">{dateLabel}
          <select aria-label={`${item.label} ${dateLabel}`} value={item.selectedDate} onChange={event => onSelectDate?.(item.id, event.target.value)}>
            {item.matchedDates.map(match => <option key={match.date} value={match.date}>{displayPatternDate(match.date)}</option>)}
          </select>
        </label>}
        {!kind && summary !== item.explanation && <p className="search-result-summary">{item.explanation}</p>}
        {item.observations?.length ? <dl className="search-result-observations">{item.observations.map((entry, i) => <div key={i}><dt>{entry.label}</dt><dd>{entry.value}</dd></div>)}</dl> : null}
        {barReadouts.map((readout, i) => {
          const maximum = Math.max(1, ...readout.bars!.map(bar => bar.value)), unit = readout.barUnit || "주";
          return <figure className="search-result-bars" key={i} aria-label={`${readout.label} 비교 · ${item.selectedDate ? displayPatternDate(item.selectedDate) : asOf} 기준`}>
            <figcaption>{item.selectedDate ? displayPatternDate(item.selectedDate) : asOf} · 같은 {unit} 척도</figcaption>
            {readout.bars!.map(bar => <div className="search-result-bar" key={bar.label}>
              <span>{bar.label}</span><strong>{bar.value.toLocaleString("ko-KR", { maximumFractionDigits: 2 })}{unit}</strong>
              <span className="search-result-bar-track" aria-hidden="true"><i style={{ width: `${Math.max(0, bar.value) / maximum * 100}%` }} /></span>
            </div>)}
            {readout.context && readout.context !== item.explanation && <p>{readout.context}</p>}
          </figure>;
        })}
        {item.details && (!kind || level) && item.details !== item.explanation && !barReadouts.some(readout => readout.context === item.details) && <p className="search-result-proof">{item.details}</p>}
        {item.help && <details className="search-result-help">
          <summary>{kind ? "설명·그림" : "조건 설명"}</summary>
          {kind && <figure className="search-result-schematic"><PatternSchematic kind={kind} roleReversal={roleReversal} />
            <figcaption>{roleReversal ? "돌파·이탈 뒤 재접촉과 반응을 확인하는 예시" : "회색: 가격 · 색상 실선: 근거 · 점선: 연장"}<br />개념도이며 실제 종목의 현재 단계를 뜻하지 않습니다.</figcaption></figure>}
          <div className="search-result-help-copy">{item.help.split(/(?<=\.)\s+/).map((sentence, index) => <p key={index}>{sentence}</p>)}</div>
        </details>}
        {help}
      </div>
    </details>
    {drawable && onOnly && <button className="search-result-only" type="button" aria-label={`${item.label}만 표시`} onClick={onOnly}>이 조건만 보기</button>}
  </article>;
}
