import type { PeriodCandle, ChartInterval } from "@shared/components/chartTimeframe";
import { INTERVAL_LABELS } from "@shared/components/chartTimeframe";
import { analyzeGeometryWindow, type PatternAnalysis } from "./classicPatterns";
import { PATTERN_LABELS, displayPatternDate, isStructureKind } from "./patternPresentation";
import { observedPatternOverlay, patternEvidence } from "./patternOverlay";
import type { SearchChartEvidence } from "./searchChartEvidence";

/** The input is period OHLCV, never daily saved scoring evidence. No score output. */
export function analyzeTimeframePatterns(candles: PeriodCandle[], interval: Exclude<ChartInterval, "day">): { analysis: PatternAnalysis; items: SearchChartEvidence[] } {
  const closed = candles.filter(bar => bar.complete);
  const lookback = closed.length >= 120 ? 120 : closed.length >= 60 ? 60 : 40;
  const analysis = analyzeGeometryWindow(closed, lookback);
  const chart = { candles: closed };
  const seen = new Set<string>();
  const items: SearchChartEvidence[] = analysis.matches.filter(match => {
    if (match.barsAgo >= 20 || seen.has(match.kind)) return false;
    seen.add(match.kind); return true;
  }).map(match => {
    const label = `${INTERVAL_LABELS[interval]} ${PATTERN_LABELS[match.kind]}`;
    const evidence = patternEvidence(match, chart), overlay = observedPatternOverlay(match, chart);
    const guides = match.guides.map(guide => ({ label: `${guide.label} · ${displayPatternDate(guide.to.date)}`, value: `${Math.round(guide.to.price).toLocaleString("ko-KR")}원` }));
    const structural = isStructureKind(match.kind);
    const upper = match.guides.find(guide => guide.label === "저항선" || (guide.label === "목선" && ["double_bottom", "inverse_head_shoulders"].includes(match.kind)));
    const lower = match.guides.find(guide => guide.label === "지지선" || (guide.label === "목선" && ["double_top", "head_shoulders"].includes(match.kind)));
    const levelAt = (guide: typeof upper, date: string) => {
      if (!guide) return null;
      const from = closed.findIndex(bar => bar.date === guide.from.date), to = closed.findIndex(bar => bar.date === guide.to.date), at = closed.findIndex(bar => bar.date === date);
      if (from < 0 || to < from || at < from || at > to) return null;
      return from === to ? guide.to.price : guide.from.price + (guide.to.price - guide.from.price) * (at - from) / (to - from);
    };
    const rules: {label: string; value: string}[] = [];
    const price = (value: number) => value.toLocaleString("ko-KR", { maximumFractionDigits: 2 });
    if (!structural && match.stage === "forming") {
      const up = levelAt(upper, match.asOf), down = levelAt(lower, match.asOf);
      if (up !== null) rules.push({ label: "상방 통과 조건", value: `${INTERVAL_LABELS[interval]} 종가 ${price(up * 1.005)}원 초과` });
      if (down !== null) rules.push({ label: "하방 통과 조건", value: `${INTERVAL_LABELS[interval]} 종가 ${price(down * .995)}원 미만` });
    } else if (!structural && match.stage === "confirmed" && match.breakoutDate) {
      const crossed = levelAt(match.direction === "up" ? upper : lower, match.breakoutDate);
      if (crossed !== null) rules.push({ label: "돌파 후 무효 조건", value: `${INTERVAL_LABELS[interval]} 종가 ${price(crossed * (match.direction === "up" ? .995 : 1.005))}원 ${match.direction === "up" ? "미만" : "초과"}` });
    }
    if (match.stage === "invalidated") {
      const observedClose = closed.find(bar => bar.date === match.eventDate)?.close;
      if (typeof observedClose === "number") rules.push({ label: "무효 확인 봉 종가", value: `${displayPatternDate(match.eventDate)} · ${price(observedClose)}원` });
    }
    return {
      id: `analysis:pattern:${interval}:${match.id}`, patternKind: match.kind, label,
      compactSummary: evidence.compactSummary, explanation: evidence.summary,
      details: match.explanation,
      help: `마감된 ${INTERVAL_LABELS[interval]}의 고가·저가·종가로 찾은 모양입니다. 최근 ${lookback}봉을 분석합니다. 극점은 뒤의 2~3봉으로 확인합니다. 진행 중인 봉은 제외하며 일봉 검색·점수·매매 판단에 반영하지 않습니다. ${structural ? "고점·저점의 배열과 지지·저항을 관찰하며 돌파 신호를 뜻하지 않습니다." : "경계선보다 종가가 0.5%를 초과해 넘어야 돌파로 확인합니다. 반대쪽 경계 이탈 또는 돌파선 안쪽 0.5% 초과 되돌림은 무효로 표시합니다. 기울어진 경계의 다음 봉 기준 가격은 달라질 수 있습니다."}`,
      observations: [
        { label: "분석 기준", value: `${INTERVAL_LABELS[interval]} · ${displayPatternDate(analysis.asOf)}까지 마감된 봉` },
        { label: "인식 시점", value: displayPatternDate(match.knownAt) },
        ...evidence.observations, ...guides, ...rules,
        { label: "점수·매매 반영", value: "반영하지 않음 · 차트 확인용" },
      ],
      overlay: overlay ? { ...overlay, id: `${interval}:${overlay.id}`, label: `${INTERVAL_LABELS[interval]} ${overlay.label}`, legendLabel: label } : null,
    };
  });
  return { analysis, items };
}
