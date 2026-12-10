import type { StockChartOverlay } from "@shared/components/StockPriceChart";
import {
  PATTERN_LABELS, displayPatternDate, patternStageLabel, type PatternMatch, type PatternOptions,
} from "./patternPresentation";
import { AnalysisBasisHelp, AnalysisItemHelp } from "./PatternControls";
import { AnalysisMetadata } from "./AnalysisResultView";
import { STATE_LABEL, displayedFinding, findingWasSelected, observationKey, type AnalysisFindings, type ChartDisplayState } from "./analysisFindings";
import type { ChartFacts } from "./publishedAnalysis";

export function observedPatternOverlay(match: PatternMatch | null): StockChartOverlay | null {
  if (!match) return null;
  return {
    id: match.id,
    label: `${PATTERN_LABELS[match.kind]} · ${patternStageLabel(match)} · ${displayPatternDate(match.asOf)} 기준`,
    paths: [
      { points: match.trace, label: "실제 극점과 관측 종가 연결" },
      ...match.guides.map((guide) => ({ points: [guide.from, guide.to], boundary: true, label: guide.label })),
    ],
    marks: [...match.points, ...(match.breakout ? [{ ...match.breakout, label: match.direction === "up" ? "상방 통과" : "하방 통과" }] : [])],
  };
}

export function PatternInspector({ result, display, onChange, search, match, facts, loading, error, onRetry, onClose }: {
  result: AnalysisFindings; display: ChartDisplayState; onChange: (state: ChartDisplayState) => void;
  search: PatternOptions; match: PatternMatch | null; facts?: ChartFacts; loading: boolean; error: string;
  onRetry: () => void; onClose: () => void;
}) {
  const { item, observation, missing } = displayedFinding(result, display);
  return <section id="stock-chart-analysis-panel" className="stock-full-chart-section pattern-inspector" role="region" aria-label="종목 차트 분석" tabIndex={-1}
    onKeyDown={(event) => { if (event.key === "Escape") { event.stopPropagation(); onClose(); } }}>
    <div className="analysis-panel-heading"><h2>차트 분석</h2><button type="button" onClick={onClose} aria-label="차트 분석 패널 닫기">닫기 ×</button></div>
    <label>설명할 항목<select aria-label="상세 차트 분석 항목" value={display.item} disabled={!result.items.length}
      onChange={(event) => onChange({ ...display, item: event.target.value, observation: "" })}>
      <option value="auto">대표 자동 선택</option>
      {missing && display.item !== "auto" && <option value={display.item} disabled>이 범위에 없는 이전 선택</option>}
      {result.groups.map((group) => group.items.length > 0 && <optgroup key={group.key} label={group.label}>
        {group.items.map((entry) => <option key={entry.key} value={entry.key}>{entry.label}{findingWasSelected(entry, search) ? " · 검색 선택" : ""}</option>)}
      </optgroup>)}
    </select></label>
    <label className="pattern-overlay-toggle"><input type="checkbox" checked={display.visible} onChange={(event) => onChange({ ...display, visible: event.target.checked })} />분석 보조선 표시</label>
    {!display.visible && <p className="analysis-overlay-state" data-overlay-state="off">표시 안 함 · 사용자가 분석 보조선을 껐습니다.</p>}
    {missing && <p role="status">이 분석 범위에 이전 표시 항목·관측이 없습니다. 다른 항목이나 대표 자동 선택을 고르세요.</p>}
    <div className="analysis-category-states" aria-label="범주별 분석 상태">{result.groups.map((group) => <span key={group.key}>{group.label} {group.items.length ? `${group.items.length}개` : STATE_LABEL[group.state]}</span>)}</div>
    {!result.items.length && <div role={result.state === "error" ? "alert" : "status"}><strong>{STATE_LABEL[result.state]}</strong>
      {result.groups.filter((group, index, groups) => group.reason && groups.findIndex((candidate) => candidate.reason === group.reason) === index).map((group) => <p key={group.key}>{group.reason}</p>)}
      {result.state === "none" && <p>현재 분석 범위·상태에 해당하는 항목이 없습니다.</p>}
    </div>}
    {item && <div className="analysis-current-item" data-current-finding={item.key}>
      <h3>{item.label}</h3>
      {findingWasSelected(item, search) && <span className="analysis-search-tag">검색에서 선택한 조건</span>}
      {item.observations.length > 1 && <label>관측 사례<select aria-label="상세 차트 관측 사례" value={observation ? observationKey(observation) : ""}
        onChange={(event) => onChange({ ...display, observation: event.target.value })}>
        {!observation && <option value="">이 범위에 없는 이전 관측</option>}
        {item.observations.map((entry) => <option value={observationKey(entry)} key={observationKey(entry)}>{patternStageLabel(entry)} · {displayPatternDate(entry.eventDate)} · {displayPatternDate(entry.startDate)} 시작</option>)}
      </select></label>}
      {item.kind && (loading ? <p role="status" data-overlay-state="loading">실제 보조선과 일봉 일치를 확인 중입니다.</p>
        : error ? <p role="alert" data-overlay-state="error">{error} · 보조선을 표시하지 않습니다.</p>
        : match ? <div className="analysis-observed-evidence">
          <strong>{patternStageLabel(match)}</strong>
          <dl className="pattern-evidence">
            <div><dt>극점 인식 가능일</dt><dd>{displayPatternDate(match.knownAt)}</dd></div>
            <div><dt>종가 경계 통과일</dt><dd>{match.breakoutDate ? displayPatternDate(match.breakoutDate) : "아직 없음"}</dd></div>
            <div><dt>마지막 상태 확인</dt><dd>{displayPatternDate(match.eventDate)}</dd></div>
            <div><dt>돌파일 / 직전 20봉 거래량</dt><dd>{match.volumeRatio === null ? "미관측·돌파 전" : `${match.volumeRatio.toFixed(2)}배`}</dd></div>
          </dl><p>{match.explanation}</p>
          <p className="pattern-note">실선: 실제 극점 연결 · 점선: 경계. 목표가·주문선이 아닙니다.</p>
        </div> : !missing && <p role="alert">검증된 보조선 좌표가 없습니다. 다시 불러오세요.</p>)}
      {item.setup && <p className="pattern-note">이 조합은 저장된 수치로 확인하며 임의의 패턴 보조선을 그리지 않습니다.</p>}
      <details className="pattern-help" open><summary>{item.label} 설명·개념도</summary><AnalysisItemHelp kind={item.kind} setup={item.setup} facts={facts} /></details>
    </div>}
    {(error || result.state === "error") && <button type="button" onClick={onRetry}>분석 자료 다시 불러오기</button>}
    <details className="analysis-scope-controls"><summary>상세 분석 범위 조정</summary>
      <p>이 화면의 표시 범위만 바꾸며 원래 검색 조건은 유지합니다.</p>
      <label>분석 범위<select aria-label="상세 패턴 분석 범위" value={display.lookback} onChange={(event) => onChange({ ...display, lookback: Number(event.target.value) as ChartDisplayState["lookback"], observation: "" })}>
        <option value="60">일봉 60거래일</option><option value="120">일봉 120거래일</option><option value="240">일봉 240거래일</option>
      </select></label>
      <label>최근 확인<select aria-label="상세 패턴 최근 확인" value={display.recent} onChange={(event) => onChange({ ...display, recent: Number(event.target.value) as ChartDisplayState["recent"], observation: "" })}>
        <option value="5">최근 5봉</option><option value="10">최근 10봉</option><option value="20">최근 20봉</option>
      </select></label>
      <label>패턴 구조 상태<select aria-label="상세 패턴 상태" value={display.stage} onChange={(event) => onChange({ ...display, stage: event.target.value as ChartDisplayState["stage"], volume: false, observation: "" })}>
        <option value="active">후보 + 돌파 확인</option><option value="forming">돌파 전 후보</option><option value="confirmed">종가 돌파·이탈 확인</option><option value="invalidated">무효 사례</option>
      </select></label>
      <label className="pattern-overlay-toggle"><input type="checkbox" checked={display.volume} onChange={(event) => onChange({ ...display, volume: event.target.checked, stage: event.target.checked ? "confirmed" : display.stage, observation: "" })} />돌파일 거래량 ≥ 1.5배</label>
    </details>
    <AnalysisMetadata result={result} />
    <AnalysisBasisHelp />
  </section>;
}
