import type { ChartComparison, ComparisonEvidence } from "@shared/types/chartComparison";
import type { PatternAnalysis, PatternMatch, PatternKind } from "./classicPatterns";
import { EVIDENCE_REGISTRY } from "./evidenceRegistry.ts";
import { displayPatternDate } from "./patternPresentation";

const number = (n: number) => Number(n.toFixed(1)).toString();
export function evidenceTiming(e: ComparisonEvidence, includeRate = true): string {
  if (e.bucket === "reaction" || e.contribution === null || ["failed", "reached", "expired"].includes(e.phase)) return "";
  const origin = e.breakoutDate && e.breakoutDate >= e.knownAt ? "돌파" : "인식";
  const age = typeof e.raw.signalAge === "number" ? ` · ${e.raw.signalAge}거래일 경과` : "";
  const priorBreakout = e.breakoutDate && e.breakoutDate < e.knownAt ? `${displayPatternDate(e.breakoutDate)} 돌파 · ` : "";
  return `${priorBreakout}${displayPatternDate(e.signalDate)} ${origin}${age}${includeRate ? ` · 시간 경과 반영률 ${number(e.freshness * 100)}%${e.freshness < 1 ? "로 감소" : " 유지"}` : ""}`;
}
export function evidenceContributionPath(e: ComparisonEvidence): string {
  if (e.bucket !== "pattern" || e.quality === null || e.contribution === null || !e.contribution) return "";
  const signed = (value: number) => `${value < 0 ? "−" : "+"}${number(Math.abs(value))}`;
  const base = e.direction * e.quality * (e.stagePoints + e.volumeBonus);
  return `기본 ${signed(base)}점 → ${e.freshness < 1 ? `시간 경과로 ${number(e.freshness * 100)}%만 반영` : "100% 유지"} → 현재 ${signed(e.contribution)}점`;
}
export function evidenceState(e: ComparisonEvidence): string {
  if (e.phase === "forming") return e.direction === 0 ? "돌파 전 · 방향 미정" : e.direction > 0 ? "상방 형성 후보" : "하방 형성 후보";
  if (e.phase === "confirmed") return e.direction > 0 ? "상방 돌파 확인" : "하방 이탈 확인";
  return ({ returned: "돌파선 회귀 · 구조 유지", failed: "구조 실패 · 종료", reached: "목표 도달 · 종료", expired: "만료 · 종료",
    unavailable: "판정 불가", maintained: e.direction > 0 ? "상승 구조 유지" : "하락 구조 유지", near: "접촉 뒤 반응 미확인", reacted: e.direction > 0 ? "지지 반등 확인" : "저항 반락 확인" })[e.phase];
}
export function evidenceReason(e: ComparisonEvidence): string {
  if (e.contribution === null) return "필수 관측값이 없어 미산출입니다. 중립 50점으로 대체하지 않습니다.";
  if (["failed", "reached", "expired"].includes(e.phase)) return `${evidenceState(e)} 상태이므로 기여를 종료해 50점입니다.`;
  if (e.phase === "forming" && e.direction === 0) return `${e.label}이지만 종가 돌파 방향이 정해지지 않아 50점입니다.`;
  if (e.phase === "near") return "가격대에 가깝거나 접촉한 것만으로 가감하지 않습니다. 이후 다른 봉의 반등·반락 확인이 필요해 50점입니다.";
  if (e.contribution === 0) return "현재 강도·최근성 조건에서 반영할 기여가 없어 50점입니다.";
  const verb = e.contribution > 0 ? "더해" : "빼서";
  if (e.bucket === "pattern") return `${evidenceTiming(e, false)}. ${evidenceContributionPath(e)}. 중립 50점 기준 이 모양은 ${number(e.score!)}점입니다.`;
  return `중립 50점에서 확인된 ${e.bucket === "direction" ? "추세" : "가격대 반응"} 기여 ${number(Math.abs(e.contribution))}점을 ${verb} ${number(e.score!)}점입니다.`;
}
export function comparisonSummary(c: ChartComparison, bucket: "pattern" | "trend"): string {
  const score = bucket === "pattern" ? c.chartScore : c.trendScore;
  if (score === null) return "필수 자료 부족으로 미산출입니다.";
  const items = c.evidence.filter(e => bucket === "pattern" ? e.bucket === "pattern" : e.bucket !== "pattern");
  const selected = items.filter(e => e.selected && e.contribution !== null && e.contribution !== 0);
  if (selected.length) {
    const displayedSum = 50 + selected.reduce((sum, e) => sum + Number(e.contribution!.toFixed(1)), 0);
    const approximate = number(displayedSum) !== number(score);
    return `50 ${selected.map(e => `${e.contribution! > 0 ? "+" : "−"} ${number(Math.abs(e.contribution!))}(${e.label})`).join(" ")} ${approximate ? "≈" : "="} ${number(score)}점${Math.abs(score - 50) < 1e-8 ? " · 상승·하락 근거가 상쇄됨" : ""}`;
  }
  if (!items.length) return "충분한 자료로 검사했지만 해당 근거가 없어 중립 50점입니다.";
  if (items.every(e => ["failed", "reached", "expired"].includes(e.phase))) return "관측된 근거가 모두 종료되어 중립 50점입니다.";
  return bucket === "pattern" ? "돌파 방향 미정 또는 현재 유효한 기여 없음 · 중립 50점" : "유효한 추세·반응 기여 없음 · 중립 50점";
}

/** Project saved scoring events into chart/search observations; never re-detect. */
export function comparisonAnalysis(c?: ChartComparison): PatternAnalysis {
  if (!c || c.status !== "ok") return { status: c?.status ?? "invalid", reason: c?.reason || "비교 자료 없음", bars: 0, asOf: c?.asOf ?? null, matches: [] };
  const evidence = [...c.evidence].sort((a, b) => Number(b.selected) - Number(a.selected) || Math.abs(b.contribution ?? 0) - Math.abs(a.contribution ?? 0) || b.signalDate.localeCompare(a.signalDate));
  const matches: PatternMatch[] = evidence.flatMap(e => {
    if (!(e.kind in EVIDENCE_REGISTRY) || e.phase === "unavailable") return [];
    const shape = e.geometry ?? { points: [], trace: [], guides: [], breakout: null };
    const end = typeof e.raw.terminalAt === "string" ? e.raw.terminalAt : e.signalDate;
    const stage = e.bucket !== "pattern" && !["failed", "expired"].includes(e.phase) ? "structure" : e.phase === "maintained" || e.phase === "near" || e.phase === "reacted" ? "structure" : e.phase;
    return [{ ...shape, id: e.id, kind: e.kind as PatternKind, stage, comparisonState: evidenceState(e),
      scoreContribution: e.selected ? e.contribution ?? 0 : 0,
      direction: e.direction > 0 ? "up" : e.direction < 0 ? "down" : "neutral", asOf: c.asOf!,
      startDate: shape.trace[0]?.date ?? e.knownAt, knownAt: e.knownAt, eventDate: end > e.knownAt ? end : e.knownAt,
      barsAgo: Number(e.raw.eventAge ?? e.raw.signalAge ?? 0), breakoutDate: e.breakoutDate, volumeRatio: e.volumeRatio,
      explanation: `${evidenceReason(e)} ${e.breakoutDate ? `돌파 종가 관측일 ${e.breakoutDate}. ` : ""}비교 점수와 같은 120봉 관측입니다.` } as PatternMatch];
  });
  return { status: "ok", reason: "", bars: 120, asOf: c.asOf, matches };
}

/** Coordinates belong only in per-stock detail; summary score identity is shared. */
export function withoutComparisonGeometry(c: ChartComparison): ChartComparison {
  return { ...c, evidence: c.evidence.map(({ geometry: _geometry, ...e }) => e) };
}
