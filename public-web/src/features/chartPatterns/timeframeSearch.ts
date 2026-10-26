import { PATTERN_LABELS, isStructureKind, type PatternKind, type PatternAnalysis, type PatternObservation } from "./classicPatterns.ts";

export type PeriodPatternFilter = { interval: "week" | "month"; kind: PatternKind | ""; stage: "active" | "forming" | "confirmed" | "invalidated" };
export type PeriodPatternIndex = Partial<Record<PeriodPatternFilter["interval"], PatternAnalysis<PatternObservation>>>;
export const PERIOD_NAMES = { week: "주봉", month: "월봉" };
export const PERIOD_STAGES = { active: "후보·확인", forming: "돌파 전", confirmed: "돌파·이탈 확인", invalidated: "무효" };
export const PERIOD_SEARCH_HELP = "마감된 주·월봉에서 찾은 최신 패턴 상태로 검색합니다. 진행 중인 봉은 제외하며 최소 40봉이 필요합니다. 자료에 따라 최근 40·60·120봉을 분석하고 최근 20봉 안에 관측된 모양을 표시합니다. 차트 점수와 매매 판단은 기존 일봉 기준을 유지합니다.";
export function readPeriodPattern(params: URLSearchParams): PeriodPatternFilter | null {
  const interval = params.get("period"), kind = params.get("period_shape"), stage = params.get("period_stage");
  if ((interval !== "week" && interval !== "month") || !kind || !Object.prototype.hasOwnProperty.call(PATTERN_LABELS, kind)) return null;
  return { interval, kind: kind as PatternKind, stage: stage === "forming" || stage === "confirmed" || stage === "invalidated" ? stage : "active" };
}
export function writePeriodPattern(params: URLSearchParams, filter: PeriodPatternFilter | null) {
  ["period", "period_shape", "period_stage"].forEach(key => params.delete(key));
  if (filter?.kind) { params.set("period", filter.interval); params.set("period_shape", filter.kind); params.set("period_stage", isStructureKind(filter.kind) ? "active" : filter.stage); }
  return params;
}
export function matchingPeriodPattern(index: PeriodPatternIndex | undefined, filter: PeriodPatternFilter | null) {
  if (!filter?.kind) return undefined;
  const analysis = index?.[filter.interval];
  if (analysis?.status !== "ok") return undefined;
  return analysis.matches.find(match => match.kind === filter.kind && match.barsAgo < 20 &&
    (isStructureKind(filter.kind) ? match.stage === "structure" : filter.stage === "active" ? ["forming", "confirmed"].includes(match.stage) : match.stage === filter.stage));
}
export function periodFilterLabel(filter: PeriodPatternFilter) {
  return `${PERIOD_NAMES[filter.interval]} · ${filter.kind ? PATTERN_LABELS[filter.kind] : "패턴"}${filter.kind && isStructureKind(filter.kind) ? "" : ` · ${PERIOD_STAGES[filter.stage]}`}`;
}

export function periodStageLabel(match: PatternObservation) {
  return match.stage === "confirmed" ? match.direction === "down" ? "이탈 확인" : "돌파 확인"
    : match.stage === "forming" ? "돌파 전" : match.stage === "invalidated" ? "무효" : "구조 확인";
}
