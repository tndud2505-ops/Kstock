import { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  REPRESENTATIVE_RULE, STATE_LABEL, findingWasSelected,
  type AnalysisFindings, type AnalysisFinding,
} from "./analysisFindings";
import { candleDateKey, displayPatternDate, patternStageLabel, type PatternOptions } from "./patternPresentation";
import { AnalysisBasisHelp, AnalysisItemHelp } from "./PatternControls";
import type { ChartFacts } from "./publishedAnalysis";

const scopeStage = { active: "후보 + 돌파 확인", forming: "돌파 전 후보", confirmed: "종가 돌파·이탈 확인", invalidated: "무효 사례" };
function oldDate(value: string | null): boolean {
  const key = value && candleDateKey(value);
  return Boolean(key && Date.now() - Date.parse(`${key.slice(0, 4)}-${key.slice(4, 6)}-${key.slice(6, 8)}T15:30:00+09:00`) > 10 * 86400000);
}
export function AnalysisMetadata({ result }: { result: AnalysisFindings }) {
  const scope = result.scope;
  const differentDates = result.asOf && result.scannerAsOf && candleDateKey(result.asOf) !== candleDateKey(result.scannerAsOf);
  return <div className="analysis-metadata">
    <dl>
      <div><dt>패턴·추세 일봉</dt><dd>{scope.lookback}봉 · {displayPatternDate(result.asOf)} 기준</dd></div>
      <div><dt>패턴 구조 상태</dt><dd>최근 {scope.recent}봉 · {scopeStage[scope.stage]}{scope.volume ? " · 돌파일 거래량 ≥ 1.5배" : ""}</dd></div>
      <div><dt>검색 조합 지표</dt><dd>20·60일 등 저장 지표 · {displayPatternDate(result.scannerAsOf)} 스냅샷</dd></div>
    </dl>
    {differentDates && <p className="chart-analysis-caution">일봉과 수치 조합의 기준일이 다릅니다. 동일 시점의 결과로 합쳐 해석하지 마세요.</p>}
    {(oldDate(result.asOf) || oldDate(result.scannerAsOf)) && <p className="chart-analysis-caution">10일 넘은 과거 자료가 포함되어 있습니다. 현재 시장 신호가 아닙니다.</p>}
    <details className="analysis-rule"><summary>분석 기준·대표 선정</summary><p>{result.algorithm} · 실시간 아님</p><p>{REPRESENTATIVE_RULE}</p></details>
  </div>;
}

export function FindingCases({ item }: { item: AnalysisFinding }) {
  return item.observations.length ? <div className="analysis-cases" aria-label="관측 사례">
    {item.observations.map((match, i) => <div key={`${match.id}:${match.stage}:${match.eventDate}:${i}`}>
      <strong>{patternStageLabel(match)}</strong>
      <small>인식 {displayPatternDate(match.knownAt)} · 상태 확인 {displayPatternDate(match.eventDate)}{match.breakoutDate ? ` · 경계 통과 ${displayPatternDate(match.breakoutDate)}` : ""}</small>
    </div>)}
  </div> : null;
}

export function FindingsList({ result, search, facts }: { result: AnalysisFindings; search: PatternOptions; facts?: ChartFacts }) {
  return <div className="analysis-findings-list">
    {result.groups.map((group) => <section className="analysis-result-group" key={group.key} aria-label={group.label} data-category={group.key} data-state={group.state}>
      <header><h3>{group.label}</h3><span>{group.items.length ? `${group.items.length}개 항목` : STATE_LABEL[group.state]}</span></header>
      <details className="analysis-category-definition"><summary>범주 뜻</summary><p>{group.description}</p></details>
      {!group.items.length && <p className="analysis-group-status" role={group.state === "error" ? "alert" : "status"}>{group.reason || "이 분석 범위·상태에 해당하는 항목이 없습니다."}</p>}
      {group.items.map((item) => <details className="analysis-finding" key={item.key} data-finding-key={item.key}>
        <summary><span><strong>{item.label}</strong><small>{item.observations.length ? `${patternStageLabel(item.observations[0])}${item.observations.length > 1 ? ` · 관측 ${item.observations.length}건` : ""}` : "수치 조건 AND"}</small></span>
          {findingWasSelected(item, search) && <mark className="analysis-search-tag">검색 선택</mark>}
        </summary>
        <AnalysisItemHelp kind={item.kind} setup={item.setup} facts={facts} />
        <FindingCases item={item} />
      </details>)}
    </section>)}
    {result.cautions.length > 0 && <p className="chart-analysis-caution">관측 참고: {result.cautions.map((value) => ({ EXTENDED: "이평선 이격 큼", VOLUME_EXPANSION: "거래량 확대", VOLATILITY_EXPANSION: "변동성 큼" }[value] || value)).join(" · ")}</p>}
  </div>;
}

function FindingsDialog({ name, result, search, facts, onClose, onRetry }: {
  name: string; result: AnalysisFindings; search: PatternOptions; facts?: ChartFacts; onClose: () => void; onRetry: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useId();
  useEffect(() => { dialog.current?.showModal(); }, []);
  return createPortal(<dialog ref={dialog} className="analysis-results-dialog" aria-labelledby={heading}
    onClose={onClose} onClick={(event) => { if (event.target === event.currentTarget) dialog.current?.close(); }}>
    <div className="analysis-dialog-content">
      <header><h2 id={heading}>{name} · 차트 분석</h2><button type="button" onClick={() => dialog.current?.close()} aria-label="전체 분석 닫기" autoFocus>닫기 ×</button></header>
      <AnalysisMetadata result={result} />
      <FindingsList result={result} search={search} facts={facts} />
      {result.state === "error" && <button type="button" onClick={onRetry}>분석 자료 다시 불러오기</button>}
      <AnalysisBasisHelp />
    </div>
  </dialog>, document.body);
}

/** Same compact contract before/after filtering; full results never fetch candles. */
export function ChartAnalysisCell({ name, result, search, facts, onRetry }: {
  name: string; result: AnalysisFindings; search: PatternOptions; facts?: ChartFacts; onRetry: () => void;
}) {
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  return <div className="chart-analysis-cell" data-state={result.state} data-representative={result.representative?.key || ""}>
    <strong className="analysis-representative">{result.representative?.label || STATE_LABEL[result.state]}</strong>
    <button type="button" ref={trigger} className="analysis-open-results" aria-haspopup="dialog" aria-label={`${name} 전체 차트 분석 ${result.items.length}개 보기`}
      disabled={result.state === "loading"} onClick={() => setOpen(true)}>
      {result.items.length ? `전체 ${result.items.length}개` : "상태 확인"}{result.partial && result.items.length ? " · 일부 확인 필요" : ""} <span aria-hidden="true">↗</span>
    </button>
    {open && <FindingsDialog name={name} result={result} search={search} facts={facts} onRetry={onRetry}
      onClose={() => { setOpen(false); trigger.current?.focus(); }} />}
  </div>;
}
