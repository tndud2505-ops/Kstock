import { PatternSchematic } from "./PatternControls";
import { PATTERN_EXPLANATIONS, patternStateExplanation } from "./patternExplanations";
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
  return <details className="chart-tools-menu chart-analysis-menu" onKeyDown={(event) => {
    if (event.key === "Escape") { event.currentTarget.open = false; event.currentTarget.querySelector("summary")?.focus(); }
  }}>
    <summary>분석{visible && match ? ` · ${PATTERN_LABELS[match.kind]}` : ""}</summary>
    <section className="chart-tools-menu-body pattern-inspector" aria-label="실제 차트 패턴">
      <span className="pattern-menu-heading">확인된 패턴</span>
      {loading ? <p role="status">분석 불러오는 중…</p>
        : analysis.status === "insufficient" ? <p role="status">분석할 봉 수가 부족합니다.</p>
        : analysis.status !== "ok" ? <div role="status"><p>분석 자료를 확인할 수 없습니다.</p><button type="button" onClick={onRetry}>다시 불러오기</button></div>
        : matches.length ? matches.map((item) => <button key={item.id} type="button" className="pattern-menu-option"
            aria-pressed={visible && item.id === match?.id} onClick={(event) => {
              onChange({ ...options, kind: item.kind }); onToggle(true);
              event.currentTarget.closest("details")!.open = false;
            }}>
            <span className="pattern-menu-check" aria-hidden="true">{visible && item.id === match?.id ? "✓" : ""}</span>
            <span className="pattern-menu-copy"><span className="pattern-menu-title"><strong>{PATTERN_LABELS[item.kind]}</strong>
              <span>{item.stage === "confirmed" ? item.direction === "up" ? "상방 돌파" : "하방 이탈" : item.stage === "forming" ? "형성 중" : item.stage === "invalidated" ? "무효" : "형태 관찰"}</span></span>
              <small>{displayPatternDate(item.eventDate)} 확인{item.volumeRatio !== null ? ` · 거래량 ${item.volumeRatio.toFixed(2)}배` : ""}</small>
            </span>
          </button>) : <p role="status">해당 분석 없음</p>}
      {!loading && analysis.status === "ok" && match && matches.some((item) => item.id === match.id) ?
        <details key={match.id} className="pattern-menu-explanation">
          <summary>{PATTERN_LABELS[match.kind]} 설명 보기</summary>
          <div>
            <figure className="pattern-menu-example">
              <PatternSchematic kind={match.kind} />
              <figcaption>모양 예시 · 실선: 가격 흐름 · 점선: 경계</figcaption>
            </figure>
            <p>{PATTERN_EXPLANATIONS[match.kind]}</p>
            <p>{patternStateExplanation(match)}</p>
          </div>
        </details> : null}
      {matches.length ? <button className="pattern-menu-hide" type="button" aria-pressed={!visible} onClick={(event) => {
        onToggle(false); event.currentTarget.closest("details")!.open = false;
      }}>표시 안 함</button> : null}
    </section>
  </details>;
}
