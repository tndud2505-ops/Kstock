import { useId, type ReactNode } from "react";
import { searchIndicatorField } from "@shared/components/chartIndicators";
import { hasPriceGeometry, type SearchChartEvidence } from "./searchChartEvidence";
import { displayPatternDate, PATTERN_LABELS, type PatternKind } from "./patternPresentation";
import { PatternSchematic } from "./PatternControls";
import { DetailComparisons, DetailDisclosure, DetailValues, type DetailComparison } from "./DetailPanelPrimitives";

function comparisonsOf(item: SearchChartEvidence): DetailComparison[] {
  const rows = item.comparisons?.length ? item.comparisons : (item.components || []).flatMap(comparisonsOf);
  return [...new Map(rows.map(row => [JSON.stringify(row), row])).values()];
}

function coreComparisons(rows: DetailComparison[], label: string): DetailComparison[] {
  if (rows.length <= 4) return rows;
  const named = rows.filter(row => (/거래량/.test(label) && /거래량/.test(row.label))
    || (/눌림|변동|ATR/i.test(label) && /ATR|변동폭/i.test(row.label)));
  if (!named.length) return rows.slice(0, 3);
  const trend = rows.find(row => /기울기|정배열/.test(row.label));
  return [...new Set([rows[0], ...(trend ? [trend] : rows.slice(1, 2)), ...named])];
}

/** Keep parent AND/OR explanations as well as every constituent's evidence. */
function EvidenceDetails({ item, shownSummary = "", nested = false }: { item: SearchChartEvidence; shownSummary?: string; nested?: boolean }) {
  const prose = [...new Set([item.explanation, item.details, item.help, ...(item.overlay?.readouts || []).map(row => row.context)].filter((text): text is string => Boolean(text && text !== shownSummary && text !== "조건 충족")))];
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
  const drawable = hasPriceGeometry(item);
  const patternId = item.id.replace(/^analysis:/, "").replace(/^pattern:/, "");
  const kind = item.patternKind || ((item.id.startsWith("pattern:") || item.id.startsWith("analysis:pattern:")) && patternId in PATTERN_LABELS ? patternId as PatternKind : undefined);
  const roleReversal = (kind === "support" || kind === "resistance") && Boolean(item.overlay?.marks.some(mark => mark.label.includes(kind === "support" ? "고점" : "저점")));
  const label = item.label.replace(/ · 최신 (일봉|자료) 기준$/, "");
  const rows = comparisonsOf(item);
  const showObservations = item.id.startsWith("analysis:recommendation:") && Boolean(item.observations?.length);
  const coreObservations = kind
    ? item.observations?.filter(row => /실패 조건|돌파 확인 조건|돌파 당시 기준선|구조상 목표|현재 점수 반영|반응 확인 조건|종료 사유|인식 시점 주의/.test(row.label))
    : item.observations?.slice(0, 3);
  const latest = item.id.startsWith("pattern:") || item.id.startsWith("analysis:") ? undefined : item.observations?.[item.observations.length - 1];
  const candidate = item.compactSummary || latest?.value || item.explanation;
  const summary = candidate && ![label, "조건 충족", "검색·관측 조건"].includes(candidate) && candidate.length <= 140 && !candidate.includes("÷") ? candidate : "";
  const barReadouts = item.overlay?.readouts?.filter(readout => readout.bars?.length) || [];
  const swatch = item.overlay?.colorLineKey ? `var(--chart-${item.overlay.colorLineKey}-color, ${item.overlay.color})` : item.overlay?.color;
  return <article className="search-result-row detail-evidence-row" data-condition-id={item.id} data-selected-date={item.selectedDate}>
    <header className="detail-evidence-heading">
      {drawable && <input id={toggleId} className="search-result-toggle" type="checkbox" aria-label={`${label} 차트 표시`} checked={checked} onChange={event => { onActivate?.(); onToggle(event.target.checked); }} />}
      {drawable && <i className="search-condition-swatch" style={{ background: swatch }} aria-hidden="true" />}
      <h3>{drawable ? <label htmlFor={toggleId}>{label}</label> : label}</h3>{item.caution && <span className="search-result-caution">주의</span>}
    </header>
    {summary && <p className="detail-panel-summary">{searchIndicatorField(item.id) && item.selectedDate && onSelectDate
      ? <button className="search-result-value-link" type="button" aria-label={`${label} 충족일 값으로 이동`} onClick={() => onSelectDate(item.id, item.selectedDate!)}>{summary}</button> : summary}</p>}
    {!showObservations && <DetailComparisons rows={coreComparisons(rows, label)} title={label} />}
    {(showObservations || !rows.length) && coreObservations?.length ? <DetailValues items={coreObservations.map(row => ({ ...row, wide: true, text: true }))} /> : null}
    {barReadouts.map((readout, i) => {
      const maximum = Math.max(1, ...readout.bars!.map(bar => bar.value)), unit = readout.barUnit || "주";
      return <figure className="search-result-bars detail-panel-bars" key={i} aria-label={`${readout.label} 비교 · ${item.selectedDate ? displayPatternDate(item.selectedDate) : asOf} 기준`}>
        <figcaption>{item.selectedDate ? displayPatternDate(item.selectedDate) : asOf} 기준 · 같은 척도({unit})</figcaption>
        {readout.bars!.map(bar => <div className="search-result-bar" key={bar.label}><span>{bar.label}</span><strong>{bar.value.toLocaleString("ko-KR", { maximumFractionDigits: 2 })}{unit}</strong><span className="search-result-bar-track" aria-hidden="true"><i style={{ width: `${Math.max(0, bar.value) / maximum * 100}%` }} /></span></div>)}
        {readout.context && <p className="detail-panel-summary">{readout.context}</p>}
      </figure>;
    })}
    <DetailDisclosure title={label}>
      {item.matchedDates && item.matchedDates.length > 1 && <label className="search-result-date">{item.group === "events" ? "발생일" : "충족일"}
        <select aria-label={`${label} 충족일`} value={item.selectedDate} onChange={event => onSelectDate?.(item.id, event.target.value)}>{item.matchedDates.map(match => <option key={match.date} value={match.date}>{displayPatternDate(match.date)}</option>)}</select>
      </label>}
      <EvidenceDetails item={item} shownSummary={summary} />
      {kind && <figure className="search-result-schematic"><PatternSchematic kind={kind} roleReversal={roleReversal} /><figcaption>개념도 · 실제 종목의 현재 단계를 뜻하지 않습니다.</figcaption></figure>}
      {help}
    </DetailDisclosure>
    {drawable && onShowOnly && <div className="search-result-display-actions"><button type="button" aria-pressed={focused} onClick={onShowOnly}>{focused ? "이전 표시로" : "이 조건만 보기"}</button></div>}
  </article>;
}
