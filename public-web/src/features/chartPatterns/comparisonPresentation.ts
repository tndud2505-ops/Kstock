import type { ChartComparison, ComparisonEvidence } from "@shared/types/chartComparison";
import type { PatternAnalysis, PatternMatch, PatternKind } from "./classicPatterns";
import { EVIDENCE_REGISTRY } from "./evidenceRegistry.ts";
import { displayPatternDate } from "./classicPatterns.ts";

const number = (n: number) => Number(n.toFixed(1)).toString();
export function oppositeBreakoutFailure(e: { kind: string; phase: string; direction: number }): string {
  const definition = EVIDENCE_REGISTRY[e.kind as keyof typeof EVIDENCE_REGISTRY];
  if (e.phase !== "failed" || definition?.score !== "pattern" || !definition.expected || !e.direction || e.direction === definition.expected) return "";
  return `${definition.expected > 0 ? "상승" : "하락"} 가설과 반대로 최초 종가가 ${e.direction > 0 ? "상방 돌파" : "하방 이탈"}해 사건을 종료했습니다.`;
}
export function evidenceTiming(e: ComparisonEvidence, includeRate = true): string {
  if (e.bucket === "reaction" || e.contribution === null || ["failed", "reached", "expired"].includes(e.phase)) return "";
  const origin = e.breakoutDate && e.breakoutDate >= e.knownAt ? "돌파" : "인식";
  const age = typeof e.raw.signalAge === "number" ? ` · ${e.raw.signalAge}거래일 경과` : "";
  const priorBreakout = e.breakoutDate && e.breakoutDate < e.knownAt ? `${displayPatternDate(e.breakoutDate)} 돌파 · ` : "";
  return `${priorBreakout}${displayPatternDate(e.signalDate)} ${origin}${age}${includeRate ? ` · 시간 경과 반영률 ${number(e.freshness * 100)}%${e.freshness < 1 ? "로 감소" : " 유지"}` : ""}`;
}
export function evidenceContributionSteps(e: ComparisonEvidence): { label: string; value: string }[] {
  if (e.bucket !== "pattern" || e.quality === null || e.contribution === null || !e.contribution
    || ["failed", "reached", "expired", "unavailable"].includes(e.phase)) return [];
  const base = e.direction * e.quality * (e.stagePoints + e.volumeBonus);
  if (!Number.isFinite(base) || !Number.isFinite(e.contribution)) return [];
  const signed = (value: number) => `${value < 0 ? "−" : "+"}${Math.abs(value).toFixed(1)}점`;
  // Use full precision for the reduction; the saved contribution stays authoritative.
  const reduction = Math.max(0, Math.abs(base) - Math.abs(e.contribution));
  const age = typeof e.raw.signalAge === "number" && Number.isFinite(e.raw.signalAge) ? e.raw.signalAge : null;
  return [
    { label: "시간 감소 전", value: signed(base) },
    { label: age === null ? "시간 경과" : `${age}거래일 경과`, value: e.freshness >= 1 ? "감소 없음" : `${e.contribution < 0 ? "감점 " : ""}약 ${reduction.toFixed(1)}점 감소` },
    { label: "현재 기여", value: signed(e.contribution) },
  ];
}
export function trendContributionSteps(e: ComparisonEvidence): { label: string; value: string }[] {
  if (e.bucket === "pattern" || e.quality === null || !e.contribution || ["failed", "expired", "unavailable"].includes(e.phase)) return [];
  const signed = (n: number) => `${n < 0 ? "−" : "+"}${Math.abs(n).toFixed(1)}점`;
  if (e.bucket === "reaction") return [
    { label: "확인된 반응 배점", value: signed(e.direction * e.stagePoints) },
    { label: "현재 거리 반영", value: `${(e.quality * 100).toFixed(1)}%` },
    { label: "현재 기여", value: signed(e.contribution) },
  ];
  const base = e.direction * e.quality * e.stagePoints;
  return [
    { label: "추세 강도 반영", value: `${e.stagePoints}점 × ${(e.quality * 100).toFixed(1)}% → ${signed(base)}` },
    { label: `${typeof e.raw.signalAge === "number" ? e.raw.signalAge : "—"}거래일 경과`, value: e.freshness >= 1 ? "감소 없음" : `${e.contribution < 0 ? "감점 " : ""}약 ${Math.max(0, Math.abs(base) - Math.abs(e.contribution)).toFixed(1)}점 감소` },
    { label: "현재 기여", value: signed(e.contribution) },
  ];
}
export function evidenceContributionPath(e: ComparisonEvidence): string {
  return evidenceContributionSteps(e).map(row => `${row.label} ${row.value}`).join(" → ");
}
export function evidenceState(e: ComparisonEvidence): string {
  if (e.bucket === "reaction" && (e.phase === "near" || e.phase === "reacted")) {
    const support = e.direction > 0, role = support ? "지지" : "저항", reaction = support ? "반등" : "반락";
    const switched = e.raw.roleChanged === 1;
    if (e.phase === "reacted") return `${role}${switched ? " 전환" : ""} · ${reaction} 확인`;
    return `${role}${switched ? " 전환 후보" : "대"} · ${e.raw.touchDate ? `${reaction} 미확인` : "재접촉 대기"}`;
  }
  if (e.phase === "forming") return e.direction === 0 ? "후보 · 돌파 전 · 방향 미정" : e.direction > 0 ? "상방 후보 · 돌파 전" : "하방 후보 · 돌파 전";
  if (e.phase === "confirmed") {
    if (e.breakoutDate && e.breakoutDate < e.knownAt) return e.direction > 0 ? "상방 돌파 후 인식" : "하방 이탈 후 인식";
    return e.direction > 0 ? "상방 돌파 확인" : "하방 이탈 확인";
  }
  return ({ returned: "돌파선 회귀 · 구조 유지", failed: "구조 실패 · 종료", reached: "목표 도달 · 종료", expired: "만료 · 종료",
    unavailable: "판정 불가", maintained: e.direction > 0 ? "상승 구조 유지" : "하락 구조 유지", near: "접촉 뒤 반응 미확인", reacted: e.direction > 0 ? "지지 반등 확인" : "저항 반락 확인" })[e.phase];
}
export function evidenceReason(e: ComparisonEvidence): string {
  if (e.contribution === null) return "필수 관측값이 없어 미산출입니다. 중립 50점으로 대체하지 않습니다.";
  const opposite = oppositeBreakoutFailure(e);
  if (opposite) return `${opposite} 실패 가격 이탈로 종료된 것이 아닙니다. 기여를 종료해 50점입니다.`;
  if (["failed", "reached", "expired"].includes(e.phase)) return `${evidenceState(e)} 상태이므로 기여를 종료해 50점입니다.`;
  if (e.phase === "forming" && e.direction === 0) return `${e.label}이지만 종가 돌파 방향이 정해지지 않아 50점입니다.`;
  const levelHistory = e.bucket === "reaction" ? levelRoleHistory(e) : "";
  if (e.phase === "near") return `${levelHistory}가격대에 가깝거나 접촉한 것만으로 가감하지 않습니다. 이후 다른 봉의 반등·반락 확인이 필요해 50점입니다.`;
  if (e.contribution === 0) return `${levelHistory}현재 강도·최근성 조건에서 반영할 기여가 없어 50점입니다.`;
  const verb = e.contribution > 0 ? "더해" : "빼서";
  if (e.bucket === "pattern") return `${evidenceContributionPath(e)}. 중립 50점 기준 이 모양은 ${number(e.score!)}점입니다.`;
  return `${levelHistory}중립 50점에서 확인된 ${e.bucket === "direction" ? "추세" : "가격대 반응"} 기여 ${number(Math.abs(e.contribution))}점을 ${verb} ${number(e.score!)}점입니다.`;
}
export function levelRoleHistory(e: ComparisonEvidence): string {
  const support = e.direction > 0;
  const steps: string[] = [];
  if (e.raw.roleChanged === 1 && typeof e.raw.roleAt === "string") steps.push(`${displayPatternDate(e.raw.roleAt)} 기존 ${support ? "저항" : "지지"}대 ${support ? "상방 돌파" : "하방 이탈"}`);
  if (typeof e.raw.touchDate === "string") steps.push(`${displayPatternDate(e.raw.touchDate)} 재접촉`);
  if (typeof e.raw.reactionDate === "string") steps.push(`${displayPatternDate(e.raw.reactionDate)} ${support ? "반등" : "반락"} 확인`);
  return steps.length ? `${steps.join(" → ")}. ` : "";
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
      comparisonEvidence: e, scoreContribution: e.selected ? e.contribution ?? 0 : 0,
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
