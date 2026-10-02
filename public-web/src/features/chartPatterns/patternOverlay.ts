import type { StockChartOverlay } from "@shared/components/StockPriceChart";
import type { PublicStockChart } from "@shared/types/publicStocks";
import { PATTERN_LABELS, displayPatternDate, candleDateKey, isStructureKind, patternStageLabel, type PatternMatch } from "./patternPresentation";

/** Explain the saved anchors; this does not detect or change a search match. */
export function patternEvidence(match: PatternMatch, chart: PublicStockChart | null | undefined) {
  const price = (value: number) => `${value.toLocaleString("ko-KR", { maximumFractionDigits: 0 })}원`;
  const value = (point: PatternMatch["points"][number]) => `${displayPatternDate(point.date)} ${price(point.price)}`;
  const highs = match.points.filter(point => point.label.includes("고점"));
  const lows = match.points.filter(point => point.label.includes("저점"));
  const observations = [
    ...highs.map((point, index) => ({ label: `고가 ${index + 1}`, value: value(point) })),
    ...lows.map((point, index) => ({ label: `저가 ${index + 1}`, value: value(point) })),
  ];
  let summary = `${patternStageLabel(match)} · ${displayPatternDate(match.eventDate)} 확인`;
  if (match.kind === "resistance" || match.kind === "support") {
    const points = match.kind === "resistance" ? highs : lows;
    const guide = match.guides[0], last = chart?.candles?.[chart.candles.length - 1];
    if (points.length === 2 && guide) {
      const basis = match.kind === "resistance" ? "고가" : "저가";
      const level = guide.from.price;
      summary = `${points.map(point => `${displayPatternDate(point.date)} ${basis} ${price(point.price)}`).join(" · ")}의 평균 ${price(level)}`;
      if (last && candleDateKey(last.date) === candleDateKey(match.asOf) && level > 0 && typeof last.close === "number" && Number.isFinite(last.close)) {
        const distance = (last.close - level) / level * 100;
        const levelName = match.kind === "resistance" ? "저항대" : "지지대";
        summary += ` · ${displayPatternDate(last.date)} 종가 ${price(last.close)} · ${distance === 0 ? `${levelName}와 같은 가격` : `${levelName}보다 ${Math.abs(distance).toFixed(2)}% ${distance < 0 ? "아래" : "위"}`}`;
      }
    }
  } else if ((match.kind === "uptrend" || match.kind === "downtrend") && highs.length && lows.length) {
    summary = `고가 ${highs.map(point => price(point.price)).join(" → ")} · 저가 ${lows.map(point => price(point.price)).join(" → ")}`;
  }
  return { summary, observations };
}

export function observedPatternOverlay(match: PatternMatch | null): StockChartOverlay | null {
  if (!match) return null;
  return {
    id: match.id,
    color: ["#2563eb", "#a16207", "#7c3aed", "#0f766e", "#be185d", "#475569"][Object.keys(PATTERN_LABELS).indexOf(match.kind) % 6],
    label: `${PATTERN_LABELS[match.kind]} · ${patternStageLabel(match)} · ${displayPatternDate(match.asOf)} 기준`,
    legendLabel: PATTERN_LABELS[match.kind],
    compactMarks: true,
    paths: [
      ...(isStructureKind(match.kind) ? [] : [{ points: match.trace, label: "실제 극점과 관측 종가 연결" }]),
      ...match.guides.flatMap((guide) => {
        if (!isStructureKind(match.kind)) return [{ points: [guide.from, guide.to], boundary: true, label: guide.label }];
        const anchors = match.points.filter(point => point.label.includes(guide.label === "저항선" ? "고점" : "저점"));
        const last = anchors[anchors.length - 1];
        if (!last || candleDateKey(last.date) >= candleDateKey(guide.to.date)) return [{ points: [guide.from, guide.to], boundary: true, label: `${guide.label} · 관측 구간` }];
        // Use the saved guide, preserving its trading-session slope and all prices.
        const end = { ...last, price: match.kind === "support" || match.kind === "resistance" ? guide.from.price : last.price };
        return [
          { points: [guide.from, end], boundary: true, label: `${guide.label} · 관측 구간` },
          { points: [end, guide.to], boundary: true, extension: true, label: `${guide.label} · 연장 구간` },
        ];
      }),
    ],
    marks: [...match.points, ...(match.breakout ? [{ ...match.breakout, label: match.direction === "up" ? "상방 통과" : "하방 통과" }] : [])],
  };
}
