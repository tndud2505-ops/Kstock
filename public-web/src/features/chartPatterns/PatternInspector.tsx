import type { StockChartOverlay } from "@shared/components/StockPriceChart";
import {
  PATTERN_LABELS, displayPatternDate, patternStageLabel,
  type PatternAnalysis, type PatternMatch, type PatternOptions,
} from "./patternPresentation";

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

export function PatternInspector({ options, onChange, analysis, matches, match, loading, visible, onToggle, onRetry }: {
  options: PatternOptions; onChange: (options: PatternOptions) => void;
  analysis: PatternAnalysis; matches: PatternMatch[]; match: PatternMatch | null; loading: boolean;
  visible: boolean; onToggle: (visible: boolean) => void;
  onRetry: () => void;
}) {
  return <section className="stock-full-chart-section pattern-inspector" aria-label="실제 차트 패턴">
      <label>분석 범위<select aria-label="상세 패턴 분석 범위" value={options.lookback} onChange={(event) => onChange({ ...options, lookback: Number(event.target.value) as PatternOptions["lookback"] })}>
        <option value="60">60봉</option><option value="120">120봉</option><option value="240">240봉</option>
      </select></label>
      {loading ? <p role="status">분석 불러오는 중…</p>
        : analysis.status === "insufficient" ? <p role="status">분석할 봉 수가 부족합니다.</p>
        : analysis.status !== "ok" ? <div role="status"><p>분석 자료를 확인할 수 없습니다.</p><button type="button" onClick={onRetry}>다시 불러오기</button></div>
        : match ? <>
          <label>확인된 모양<select aria-label="상세 차트 패턴" value={match.kind} onChange={(event) => onChange({ ...options, kind: event.target.value as PatternOptions["kind"] })}>
            {matches.map((item) => <option value={item.kind} key={item.kind}>{PATTERN_LABELS[item.kind]}</option>)}
          </select></label>
          <strong className="pattern-description">{patternStageLabel(match)}</strong>
          <label className="pattern-overlay-toggle"><input type="checkbox" checked={visible} onChange={(event) => onToggle(event.target.checked)} />차트에 표시</label>
          <dl className="pattern-evidence">
            <div><dt>극점 인식 가능일</dt><dd>{displayPatternDate(match.knownAt)}</dd></div>
            <div><dt>종가 경계 통과일</dt><dd>{match.breakoutDate ? displayPatternDate(match.breakoutDate) : "아직 없음"}</dd></div>
            <div><dt>마지막 상태 확인</dt><dd>{displayPatternDate(match.eventDate)}</dd></div>
            <div><dt>돌파일 / 직전 20봉 거래량</dt><dd>{match.volumeRatio === null ? "미관측·돌파 전" : `${match.volumeRatio.toFixed(2)}배`}</dd></div>
          </dl>
        </> : <p role="status">해당 분석 없음</p>}
  </section>;
}
