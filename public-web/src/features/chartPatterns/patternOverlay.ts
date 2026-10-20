import type { StockChartOverlay } from "@shared/components/StockPriceChart";
import type { PublicStockChart } from "@shared/types/publicStocks";
import { PATTERN_LABELS, displayPatternDate, candleDateKey, isStructureKind, patternStageLabel, patternColor, type PatternMatch } from "./patternPresentation";
import { oppositeBreakoutFailure } from "./comparisonPresentation";
import { evidenceLifecycle } from "./evidenceLifecycle";

/** Explain the saved anchors; this does not detect or change a search match. */
export function patternEvidence(match: PatternMatch, chart: PublicStockChart | null | undefined) {
  const price = (value: number) => `${value.toLocaleString("ko-KR", { maximumFractionDigits: 0 })}원`;
  const value = (point: PatternMatch["points"][number]) => `${displayPatternDate(point.date)} ${price(point.price)}`;
  const highs = match.points.filter(point => point.label.includes("고점"));
  const lows = match.points.filter(point => point.label.includes("저점"));
  const inputLabel = (label: string) => {
    if (label === "깃대 시작") return "깃대 시작 · 종가";
    if (label.includes("고점")) return label.replace("고점", "고가");
    if (label.includes("저점") || label.includes("바닥")) return label.replace("저점", "저가").replace("바닥", "저가");
    const inverted = match.kind === "inverse_head_shoulders" || match.kind === "double_bottom";
    return `${label} · ${label.includes("목선") === inverted ? "고가" : "저가"}`;
  };
  const observations = isStructureKind(match.kind) ? [
    ...highs.map((point, index) => ({ label: `고가 ${index + 1}`, value: value(point) })),
    ...lows.map((point, index) => ({ label: `저가 ${index + 1}`, value: value(point) })),
  ] : match.points.map(point => ({ label: inputLabel(point.label), value: value(point) }));
  if (match.breakout) observations.push({ label: match.direction === "up" ? "상방 통과 종가" : "하방 통과 종가", value: value(match.breakout) });
  const termination = oppositeBreakoutFailure({ kind: match.kind, phase: match.stage, direction: match.direction === "up" ? 1 : match.direction === "down" ? -1 : 0 });
  if (termination && !match.comparisonEvidence) observations.push({ label: "종료 사유", value: termination });
  let summary = `${patternStageLabel(match)} · ${displayPatternDate(match.eventDate)} 확인`;
  let compactSummary = summary;
  if (match.kind === "resistance" || match.kind === "support") {
    const points = highs.length === 2 ? highs : lows;
    const guide = match.guides[0], last = chart?.candles?.[chart.candles.length - 1];
    if (points.length === 2 && guide) {
      const basis = highs.length === 2 ? "고가" : "저가";
      const level = guide.from.price;
      const levelName = match.kind === "resistance" ? "저항대" : "지지대";
      compactSummary = `${levelName} ${price(level)}${match.comparisonState ? ` · ${match.comparisonState}` : ""}`;
      if (match.comparisonState) observations.push({ label: "현재 단계", value: match.comparisonState });
      observations.push({ label: "가격대의 원래 근거", value: `두 ${basis}로 형성된 ${basis === "고가" ? "저항" : "지지"}대` });
      observations.push({ label: `${levelName} · 두 ${basis} 평균`, value: price(level) });
      summary = `${points.map(point => `${displayPatternDate(point.date)} ${basis} ${price(point.price)}`).join(" · ")}의 평균 ${price(level)}`;
      if (last && candleDateKey(last.date) === candleDateKey(match.asOf) && level > 0 && typeof last.close === "number" && Number.isFinite(last.close)) {
        const distance = (last.close - level) / level * 100;
        observations.push({ label: "기준일 종가", value: `${displayPatternDate(last.date)} ${price(last.close)}` });
        compactSummary += ` · 종가 ${distance === 0 ? "같은 가격" : `${Math.abs(distance).toFixed(2)}% ${distance < 0 ? "아래" : "위"}`}`;
        summary += ` · ${displayPatternDate(last.date)} 종가 ${price(last.close)} · ${distance === 0 ? `${levelName}와 같은 가격` : `${levelName}보다 ${Math.abs(distance).toFixed(2)}% ${distance < 0 ? "아래" : "위"}`}`;
      }
    }
  } else if ((match.kind === "uptrend" || match.kind === "downtrend") && highs.length && lows.length) {
    summary = `고가 ${highs.map(point => price(point.price)).join(" → ")} · 저가 ${lows.map(point => price(point.price)).join(" → ")}`;
    compactSummary = `고가 ${highs.length}개·저가 ${lows.length}개 연속 ${match.kind === "uptrend" ? "상승" : "하락"}`;
  }
  if (match.comparisonEvidence) {
    observations.unshift(...evidenceLifecycle(match.comparisonEvidence, match.asOf));
    summary = `${patternStageLabel(match)} · ${displayPatternDate(match.asOf)} 기준`;
    compactSummary = summary;
  }
  return { summary, compactSummary, observations };
}

export function observedPatternOverlay(match: PatternMatch | null, chart?: PublicStockChart | null): StockChartOverlay | null {
  if (!match) return null;
  // Scored trend observations can contain pivots without saved guide segments.
  // Join their last two same-side anchors for display only; never redetect or
  // extrapolate prices from a separate pattern result.
  const guides = match.guides.length || !["uptrend", "downtrend"].includes(match.kind) ? match.guides
    : ["고점", "저점"].flatMap(side => {
      const points = match.points.filter(point => point.label.includes(side)).slice(-2);
      return points.length === 2 ? [{ label: side === "고점" ? "저항선" : "지지선", from: points[0], to: points[1] }] : [];
    });
  return {
    id: match.id,
    color: patternColor(match.kind),
    label: `${PATTERN_LABELS[match.kind]} · ${patternStageLabel(match)} · ${displayPatternDate(match.asOf)} 기준`,
    legendLabel: `${PATTERN_LABELS[match.kind]} · ${displayPatternDate(match.breakoutDate || match.knownAt)} ${match.direction === "up" ? "상방" : match.direction === "down" ? "하방" : "방향 미정"}`,
    compactMarks: true,
    paths: [
      ...(isStructureKind(match.kind) ? [] : [{ points: match.trace, label: "실제 극점과 관측 종가 연결" }]),
      ...guides.flatMap((guide): StockChartOverlay["paths"] => {
        const structural = isStructureKind(match.kind);
        const levelRole = match.kind === "support" ? "지지" : "저항";
        const levelCaption = match.comparisonState?.includes("전환 후보") ? `${levelRole} 전환 후보`
          : match.comparisonState?.includes("전환") ? `${levelRole} 전환 확인` : `${levelRole}대`;
        const reversalOuter = match.comparisonEvidence && ((match.kind === "double_bottom" && guide.label === "지지선") || (match.kind === "double_top" && guide.label === "저항선"));
        const role = reversalOuter ? `${match.kind === "double_bottom" ? "W 저점" : "M 고점"} 외곽선`
          : match.kind === "support" || match.kind === "resistance" ? levelCaption
          : `${match.kind === "double_bottom" ? "W" : match.kind === "double_top" ? "M" : PATTERN_LABELS[match.kind]} ${guide.label}`;
        // Caption saved horizontal levels once; the chart places labels with leaders.
        const endLabel = guide.from.price === guide.to.price
          ? `${role} ${guide.to.price.toLocaleString("ko-KR", { maximumFractionDigits: 0 })}원` : undefined;
        const anchors = match.points.filter(point => {
          if (match.kind === "support" || match.kind === "resistance") return point.label.includes("고점") || point.label.includes("저점");
          if (guide.label === "목선") return point.label.includes("목선");
          if (point.label.includes(guide.label === "저항선" ? "고점" : "저점")) return true;
          if (guide.label === "지지선" && point.label.includes("바닥")) return true;
          return match.kind.includes("head_shoulders") && (point.label.includes("어깨") || point.label === "머리");
        });
        const last = anchors[anchors.length - 1];
        if (!last || candleDateKey(last.date) >= candleDateKey(guide.to.date)) return [{ points: [guide.from, guide.to], boundary: true, label: `${guide.label} · 관측 구간`, endLabel }];
        // Use the saved guide, preserving its trading-session slope and all prices.
        let endPrice = match.kind === "support" || match.kind === "resistance" ? guide.from.price : last.price;
        if (!structural) {
          const index = (date: string) => chart?.candles?.findIndex(bar => candleDateKey(bar.date) === candleDateKey(date)) ?? -1;
          const from = index(guide.from.date), to = index(guide.to.date), end = index(last.date);
          if (from < 0 || to <= from || end <= from || end >= to) return [{ points: [guide.from, guide.to], boundary: true, label: guide.label, endLabel }];
          endPrice = guide.from.price + (guide.to.price - guide.from.price) * (end - from) / (to - from);
        }
        const end = { ...last, price: endPrice };
        return [
          { points: [guide.from, end], boundary: true, label: `${guide.label} · 관측 구간` },
          { points: [end, guide.to], boundary: true, extension: true, label: `${guide.label} · 연장 구간`, endLabel },
        ];
      }),
    ],
    marks: [...match.points, ...(match.breakout ? [{ ...match.breakout, label: match.direction === "up" ? "상방 통과" : "하방 통과" }] : [])],
  };
}
