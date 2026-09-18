import type { StockChartOverlay } from "@shared/components/StockPriceChart";
import {
  PATTERN_GROUPS, PATTERN_LABELS, candleDateKey, displayPatternDate, isStructureKind, patternStageLabel,
  type PatternAnalysis, type PatternMatch, type PatternOptions,
} from "./patternPresentation";
import { PatternHelp } from "./PatternControls";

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

export function PatternInspector({ options, onChange, analysis, match, visible, onToggle, onRetry }: {
  options: PatternOptions; onChange: (options: PatternOptions) => void;
  analysis: PatternAnalysis; match: PatternMatch | null;
  visible: boolean; onToggle: (visible: boolean) => void;
  onRetry: () => void;
}) {
  const date = analysis.asOf ? candleDateKey(analysis.asOf) : "";
  const stale = date && Date.now() - Date.parse(`${date.slice(0, 4)}-${date.slice(4, 6)}-${date.slice(6, 8)}T15:30:00+09:00`) > 10 * 86400000;
  return <section className="stock-full-chart-section pattern-inspector" aria-label="실제 차트 패턴">
    <h2>사전 분석 · 실제 차트 <span className="pattern-experimental">실험</span></h2>
    <label>살펴볼 모양<select aria-label="상세 차트 패턴" value={options.kind} onChange={(event) => onChange({ ...options, kind: event.target.value as PatternOptions["kind"], volume: false })}>
      <option value="">선택 안 함</option>
      {PATTERN_GROUPS.map((group) => <optgroup key={group.label} label={group.label}>{group.kinds.map((kind) => <option value={kind} key={kind}>{PATTERN_LABELS[kind]}</option>)}</optgroup>)}
    </select></label>
    {options.kind ? <>
      <label>패턴 분석 범위<select aria-label="상세 패턴 분석 범위" value={options.lookback} onChange={(event) => onChange({ ...options, lookback: Number(event.target.value) as PatternOptions["lookback"] })}>
        <option value="60">일봉 60거래일</option><option value="120">일봉 120거래일</option><option value="240">일봉 240거래일 · 보유 시</option>
      </select></label>
      <p>분석 {options.lookback}봉 · {isStructureKind(options.kind) ? "마지막 일봉의 형태" : `최근 ${options.recent}봉 내 ${options.stage === "confirmed" ? "돌파 확인" : options.stage === "forming" ? "돌파 전 후보" : options.stage === "invalidated" ? "무효 사례" : "후보·돌파 확인"}`}{options.volume ? " · 거래량 1.5배 조건" : ""}. 차트의 확대·이동과 분석 범위는 구분됩니다.</p>
      <p className={stale ? "pattern-stale" : "pattern-note"}>일봉 기준 {displayPatternDate(analysis.asOf)}{stale ? " · 10일 넘은 과거 자료입니다. 현재 신호가 아닙니다." : " · 실시간 아님"}</p>
      {analysis.status !== "ok" ? <div role="status"><p>{analysis.reason}. 일치하는 분석 자료가 없으면 보조선을 표시하지 않습니다.</p><button type="button" onClick={onRetry}>분석 자료 다시 불러오기</button></div>
        : match ? <>
          <strong className="pattern-description">{patternStageLabel(match)}</strong>
          <label className="pattern-overlay-toggle"><input type="checkbox" checked={visible} onChange={(event) => onToggle(event.target.checked)} />실제 차트에 극점·경계선 표시</label>
          <dl className="pattern-evidence">
            <div><dt>극점 인식 가능일</dt><dd>{displayPatternDate(match.knownAt)}</dd></div>
            <div><dt>종가 경계 통과일</dt><dd>{match.breakoutDate ? displayPatternDate(match.breakoutDate) : "아직 없음"}</dd></div>
            <div><dt>마지막 상태 확인</dt><dd>{displayPatternDate(match.eventDate)}</dd></div>
            <div><dt>돌파일 / 직전 20봉 거래량</dt><dd>{match.volumeRatio === null ? "미관측·돌파 전" : `${match.volumeRatio.toFixed(2)}배`}</dd></div>
          </dl>
          <p>{match.explanation}</p>
          <p className="pattern-note">실선은 실제 극점 연결, 점선은 경계입니다. 선은 보조 표시이며 목표가·주문·상승확률이 아닙니다.</p>
        </> : <p role="status">현재 분석 범위와 상태 조건에 일치하는 모양이 없습니다. 실제 차트에 임의의 W·삼각형을 그리지 않습니다.</p>}
    </> : <p>저장된 분석 결과의 날짜·가격 좌표를 표시합니다. 차트와 분석에 사용한 일봉이 같을 때만 보조선을 그립니다.</p>}
    <PatternHelp kind={options.kind || "double_bottom"} />
  </section>;
}
