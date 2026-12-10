import {
  DEFAULT_PATTERN_OPTIONS, PATTERN_LABELS, SETUP_LABELS, candleDateKey, isStructureKind,
  type PatternKind, type PatternObservation, type PatternOptions,
} from "./patternPresentation";
import type { PublishedChartRow } from "./publishedAnalysis";
import { SETUP_CRITERIA } from "./setupPresentation";

export const ANALYSIS_CATEGORIES = [
  { key: "patterns", label: "패턴 구조", description: "여러 일봉의 극점과 경계로 W·삼각형·박스 등 가격 구조를 관찰합니다. 모양과 종가 돌파·이탈 상태를 구분합니다." },
  { key: "facts", label: "추세·위치", description: "확정된 고점·저점의 진행과 지지·저항대에 대한 마지막 종가 위치를 봅니다. 수치 조합의 종가 회귀 기울기와는 다른 관찰입니다." },
  { key: "setups", label: "검색 조합", description: "기존 20·60일 지표 등 여러 수치 조건을 모두 만족하는 AND 조합입니다. 모양 검출과 별개이며 패턴 분석 범위를 바꿔도 수치의 계산 기간은 바뀌지 않습니다." },
] as const;
export type AnalysisCategory = typeof ANALYSIS_CATEGORIES[number]["key"];
export type AnalysisState = "ready" | "none" | "insufficient" | "loading" | "error";
export type AnalysisScope = Pick<PatternOptions, "lookback" | "recent" | "stage" | "volume">;
export type AnalysisFinding = {
  key: string; category: AnalysisCategory; label: string;
  kind?: PatternKind; setup?: string; observations: PatternObservation[];
};
export type AnalysisGroup = typeof ANALYSIS_CATEGORIES[number] & {
  state: AnalysisState; reason: string; items: AnalysisFinding[];
};
export type AnalysisFindings = {
  groups: AnalysisGroup[]; items: AnalysisFinding[]; representative: AnalysisFinding | null;
  state: AnalysisState; partial: boolean; asOf: string | null; scannerAsOf: string | null;
  scope: AnalysisScope; algorithm: string; cautions: string[];
};
export const REPRESENTATIVE_RULE = "설명을 위한 대표입니다. 실제 인식·상태변화 날짜가 있는 관측 중 최근 사례를 먼저 보여줍니다. 같은 날짜면 명시적 돌파·무효, 후보, 형태 관찰 순으로 구분하고 인식일·시작일을 비교합니다. 수치 조합만 있으면 검사 항목이 더 많은 조합을 사용합니다. 최종 동률만 고정 식별자로 해소하며 검색 선택·종합점수·상승 또는 하락 방향은 사용하지 않습니다. 추천 순위가 아닙니다.";
export const STATE_LABEL: Record<AnalysisState, string> = {
  ready: "분석 완료", none: "해당 없음", insufficient: "자료 부족", loading: "불러오는 중", error: "분석 오류",
};
export function analysisScope(options: AnalysisScope): AnalysisScope {
  return { lookback: options.lookback, recent: options.recent, stage: options.stage, volume: options.volume };
}
// A continuous structural observation has eventDate=last candle every day. Use
// actual recognition, not that artificial daily refresh, for its representative.
const evidenceDate = (m: PatternObservation) => candleDateKey(m.stage === "confirmed" || m.stage === "invalidated" ? m.eventDate : m.knownAt);
const stageDetail = (m: PatternObservation) => m.stage === "confirmed" || m.stage === "invalidated" ? 2 : m.stage === "forming" ? 1 : 0;
export const observationKey = (m: PatternObservation) => JSON.stringify([m.id, m.stage, m.direction, m.knownAt, m.eventDate, m.breakoutDate]);
export function compareObservations(a: PatternObservation, b: PatternObservation): number {
  return evidenceDate(b).localeCompare(evidenceDate(a)) || stageDetail(b) - stageDetail(a)
    || candleDateKey(b.knownAt).localeCompare(candleDateKey(a.knownAt))
    || candleDateKey(b.startDate).localeCompare(candleDateKey(a.startDate)) || a.id.localeCompare(b.id) || observationKey(a).localeCompare(observationKey(b));
}
function eligible(m: PatternObservation, scope: AnalysisScope): boolean {
  return m.barsAgo < scope.recent && (isStructureKind(m.kind) || (
    (scope.stage === "active" ? m.stage !== "invalidated" : m.stage === scope.stage)
    && (!scope.volume || m.stage === "confirmed" && m.volumeRatio !== null && m.volumeRatio >= 1.5)
  ));
}
/** Read one published window only. No detection, numeric evaluation or scoring. */
export function collectAnalysisFindings(row: PublishedChartRow | undefined, scope: AnalysisScope, meta: {
  loading?: boolean; error?: string; scannerAsOf?: string | null; algorithm?: string;
} = {}): AnalysisFindings {
  const window = row?.windows[scope.lookback];
  const globalState: AnalysisState | null = meta.error ? "error" : !row ? meta.loading ? "loading" : "error" : null;
  const observations = window?.status === "ok" ? window.matches.filter((m) => eligible(m, scope)) : [];
  const byKind = new Map<PatternKind, Map<string, PatternObservation>>();
  for (const match of observations) {
    const group = byKind.get(match.kind) ?? new Map<string, PatternObservation>();
    // Preserve different valid cases/stages/directions, even in a malformed
    // duplicate identity, instead of silently dropping a meaningful observation.
    const identity = observationKey(match);
    group.set(identity, match); byKind.set(match.kind, group);
  }
  const items: AnalysisFinding[] = globalState ? [] : [...byKind].map(([kind, cases]) => ({
    key: `kind:${kind}`, category: isStructureKind(kind) ? "facts" : "patterns", kind,
    label: PATTERN_LABELS[kind], observations: [...cases.values()].sort(compareObservations),
  }));
  if (!globalState && row?.facts.status === "ok") {
    for (const setup of new Set(row.facts.setups)) if (Object.prototype.hasOwnProperty.call(SETUP_LABELS, setup)) {
      items.push({ key: `setup:${setup}`, category: "setups", setup, label: SETUP_LABELS[setup], observations: [] });
    }
  }
  const representative = [...items].sort((a, b) => {
    const am = a.observations[0], bm = b.observations[0];
    if (am && bm) return compareObservations(am, bm);
    if (am || bm) return am ? -1 : 1;
    return (SETUP_CRITERIA[b.setup ?? ""]?.length ?? 0) - (SETUP_CRITERIA[a.setup ?? ""]?.length ?? 0) || a.key.localeCompare(b.key);
  })[0] ?? null;
  const groups: AnalysisGroup[] = ANALYSIS_CATEGORIES.map((category) => {
    const found = items.filter((item) => item.category === category.key);
    const savedState = category.key === "setups" ? row?.facts.status : window?.status;
    const state = globalState ?? (savedState === "insufficient" ? "insufficient" : savedState !== "ok" ? "error" : found.length ? "ready" : "none");
    const reason = globalState ? meta.error || (meta.loading ? "저장된 분석 자료를 불러오고 있습니다." : "종목별 분석 자료를 확인할 수 없습니다.")
      : category.key === "setups" ? state === "insufficient" ? "수치 조합을 판단할 입력이 부족합니다." : ""
      : window?.reason || (state === "error" ? "선택한 분석 범위의 자료가 없습니다." : "");
    return { ...category, state, reason, items: found };
  });
  const partial = groups.some((g) => !["ready", "none"].includes(g.state));
  const state: AnalysisState = representative ? "ready" : globalState ?? (groups.some((g) => g.state === "error") ? "error" : partial ? "insufficient" : "none");
  return { groups, items, representative, state, partial, asOf: window?.asOf ?? null, scannerAsOf: meta.scannerAsOf ?? null,
    scope: analysisScope(scope), algorithm: meta.algorithm || "기준 확인 필요", cautions: row?.facts.cautions ?? [] };
}
export function findingWasSelected(item: AnalysisFinding, options: PatternOptions): boolean {
  return item.kind ? options.kind === item.kind || options.facts.includes(item.kind) : Boolean(item.setup && options.setups.includes(item.setup));
}

export type ChartDisplayState = AnalysisScope & { item: string; observation: string; visible: boolean };
export function displayedFinding(result: AnalysisFindings, display: ChartDisplayState) {
  const item = display.item === "auto" ? result.representative : result.items.find((entry) => entry.key === display.item) ?? null;
  const observation = display.observation ? item?.observations.find((entry) => observationKey(entry) === display.observation) ?? null : item?.observations[0] ?? null;
  return { item, observation, missing: Boolean(display.item !== "auto" && !item || display.observation && !observation) };
}
/** Search keys are immutable provenance here; only the view_* namespace changes. */
export function readChartDisplay(params: URLSearchParams, search: PatternOptions = DEFAULT_PATTERN_OPTIONS): ChartDisplayState {
  const number = (key: string, allowed: number[], fallback: number) => {
    const value = Number(params.get(key)); return allowed.includes(value) ? value : fallback;
  };
  const stage = params.get("view_stage");
  return {
    lookback: number("view_window", [60, 120, 240], search.lookback) as AnalysisScope["lookback"],
    recent: number("view_recent", [5, 10, 20], search.recent) as AnalysisScope["recent"],
    stage: stage === "active" || stage === "forming" || stage === "confirmed" || stage === "invalidated" ? stage : search.stage,
    volume: params.has("view_volume") ? params.get("view_volume") === "1" : search.volume,
    item: (params.get("view_item") || "auto").slice(0, 100),
    observation: (params.get("view_observation") || "").slice(0, 1500), visible: params.get("view_overlay") !== "0",
  };
}
export function writeChartDisplay(params: URLSearchParams, state: ChartDisplayState): URLSearchParams {
  params.set("view_window", String(state.lookback)); params.set("view_recent", String(state.recent));
  params.set("view_stage", state.stage); params.set("view_volume", state.volume ? "1" : "0");
  params.set("view_item", state.item); params.set("view_overlay", state.visible ? "1" : "0");
  if (state.observation) params.set("view_observation", state.observation); else params.delete("view_observation");
  return params;
}
