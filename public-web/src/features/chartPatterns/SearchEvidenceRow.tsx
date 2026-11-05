import { useId, useState, type ReactNode } from "react";
import { searchIndicatorField } from "@shared/components/chartIndicators";
import { hasPriceGeometry, type SearchChartEvidence } from "./searchChartEvidence";
import { displayPatternDate, PATTERN_LABELS, type PatternKind } from "./patternPresentation";
import { PatternSchematic } from "./PatternControls";
import { DetailComparisons, DetailValues } from "./DetailPanelPrimitives";

/** Keep parent AND/OR explanations as well as every constituent's evidence. */
function EvidenceDetails({ item, shownSummary = "", nested = false }: { item: SearchChartEvidence; shownSummary?: string; nested?: boolean }) {
  const prose = [...new Set([item.explanation, item.details, item.help, ...(item.overlay?.readouts || []).filter(row => nested || !row.bars?.length).map(row => row.context)].filter((text): text is string => Boolean(text && text !== shownSummary && text !== "조건 충족")))];
  return <div className={nested ? "detail-evidence-component" : "detail-evidence-proof"}>
    {nested && <h4>{item.label}</h4>}
    <DetailComparisons rows={item.comparisons || []} title={item.label} />
    {item.observations?.length ? <DetailValues items={item.observations.map(row => ({ ...row, wide: true, text: true }))} /> : null}
    {prose.map((text, index) => <p key={index}>{text}</p>)}
    {item.components?.map(part => <EvidenceDetails key={part.id} item={part} nested />)}
  </div>;
}

export function SearchEvidenceRow({ item, checked, onToggle, onSelectDate, onShowOnly, focused = false, asOf, help, onActivate }: {
  onActivate?: () => void;
  onShowOnly?: () => void; focused?: boolean;
  item: SearchChartEvidence; checked: boolean; onToggle: (visible: boolean) => void;
  onSelectDate?: (id: string, date: string) => void; asOf: string; help?: ReactNode;
}) {
  const toggleId = useId();
  const contentId = useId();
  const [expanded, setExpanded] = useState(false);
  const drawable = hasPriceGeometry(item);
  const patternId = item.id.replace(/^analysis:/, "").replace(/^pattern:/, "");
  const kind = item.patternKind || ((item.id.startsWith("pattern:") || item.id.startsWith("analysis:pattern:")) && patternId in PATTERN_LABELS ? patternId as PatternKind : undefined);
  const roleReversal = (kind === "support" || kind === "resistance") && Boolean(item.overlay?.marks.some(mark => mark.label.includes(kind === "support" ? "고점" : "저점")));
  const label = item.label.replace(/ · 최신 (일봉|자료) 기준$/, "");
  const latest = item.id.startsWith("pattern:") || item.id.startsWith("analysis:") ? undefined : item.observations?.[item.observations.length - 1];
  const candidate = item.compactSummary || latest?.value || item.explanation;
  const fullSummary = candidate || "";
  const summary = ![label, "조건 충족", "검색·관측 조건"].includes(fullSummary) && fullSummary.length <= 140 && !fullSummary.includes("÷") ? fullSummary : "";
  const headerSummary = kind ? summary.replace(/\s*·\s*\d{4}\.\d{2}\.\d{2}\s*(?:확인|기준)$/, "") : summary;
  const summaryDateLink = Boolean(searchIndicatorField(item.id) && item.selectedDate && onSelectDate);
  const barReadouts = item.overlay?.readouts?.filter(readout => readout.bars?.length) || [];
  const swatch = item.overlay?.colorLineKey ? `var(--chart-${item.overlay.colorLineKey}-color, ${item.overlay.color})` : item.overlay?.color;
  return <article className="search-result-row detail-evidence-row" data-condition-id={item.id} data-selected-date={item.selectedDate}>
    <header className="detail-evidence-heading">
      {drawable && <input id={toggleId} className="search-result-toggle" type="checkbox" aria-label={`${label} 차트 표시`} checked={checked} onChange={event => { onActivate?.(); onToggle(event.target.checked); }} />}
      {drawable && <i className="search-condition-swatch" style={{ background: swatch }} aria-hidden="true" />}
      <h3><button className="detail-evidence-toggle" type="button" aria-expanded={expanded} aria-controls={contentId} onClick={() => setExpanded(value => !value)}>
        <span>{label}</span>{headerSummary && <span className="detail-evidence-state"> · {headerSummary}</span>}<span aria-hidden="true">{expanded ? "⌃" : "⌄"}</span>
      </button></h3>{item.caution && <span className="search-result-caution">주의</span>}
    </header>
    <div className="detail-evidence-content" id={contentId} hidden={!expanded}>
      <h4 className="detail-panel-summary">{item.label}</h4>
      {fullSummary && <p className="detail-panel-summary">{summaryDateLink
        ? <button className="search-result-value-link" type="button" aria-label={`${label} 충족일 값으로 이동`} onClick={() => onSelectDate?.(item.id, item.selectedDate!)}>{fullSummary}</button> : fullSummary}</p>}
      {barReadouts.map((readout, i) => {
        const maximum = Math.max(1, ...readout.bars!.map(bar => bar.value)), unit = readout.barUnit || "주";
        return <figure className="search-result-bars detail-panel-bars" key={i} aria-label={`${readout.label} 비교 · ${item.selectedDate ? displayPatternDate(item.selectedDate) : asOf} 기준`}>
          <figcaption>{item.selectedDate ? displayPatternDate(item.selectedDate) : asOf} 기준 · 같은 척도({unit})</figcaption>
          {readout.bars!.map(bar => <div className="search-result-bar" key={bar.label}><span>{bar.label}</span><strong>{bar.value.toLocaleString("ko-KR", { maximumFractionDigits: 2 })}{unit}</strong><span className="search-result-bar-track" aria-hidden="true"><i style={{ width: `${Math.max(0, bar.value) / maximum * 100}%` }} /></span></div>)}
          {readout.context && <p className="detail-panel-summary">{readout.context}</p>}
        </figure>;
      })}
      {item.matchedDates && item.matchedDates.length > 1 && <label className="search-result-date">{item.group === "events" ? "발생일" : "충족일"}
        <select aria-label={`${label} 충족일`} value={item.selectedDate} onChange={event => onSelectDate?.(item.id, event.target.value)}>{item.matchedDates.map(match => <option key={match.date} value={match.date}>{displayPatternDate(match.date)}</option>)}</select>
      </label>}
      <EvidenceDetails item={item} shownSummary={fullSummary} />
      {kind && <figure className="search-result-schematic"><PatternSchematic kind={kind} roleReversal={roleReversal} /><figcaption>개념도 · 실제 종목의 현재 단계를 뜻하지 않습니다.</figcaption></figure>}
      {help}
      {drawable && onShowOnly && <div className="search-result-display-actions"><button type="button" aria-pressed={focused} onClick={onShowOnly}>{focused ? "이전 표시로" : "이 조건만 보기"}</button></div>}
    </div>
  </article>;
}
