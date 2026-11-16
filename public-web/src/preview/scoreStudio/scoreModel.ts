import type { ChartComparison, ComparisonEvidence } from "@shared/types/chartComparison";
import type { PublicSignalRow } from "@shared/types/publicSignals";
import { effectiveLeadLagScore } from "@shared/utils/userScore";
import { computePublicAnomalyPenaltyMetrics, DEFAULT_ANOMALY_SIMULATION_SETTINGS } from "@shared/utils/anomalySimulationSettings";
import { EVIDENCE_REGISTRY, type EvidenceDefinition } from "../../features/chartPatterns/evidenceRegistry";

export type GroupId = "relation" | "chart" | "trend" | "quality" | "anomaly";
type MainGroup = Exclude<GroupId, "anomaly">;
export type PatternDefinition = { id: string; label: string };
export type NumericField = { key: string; label: string; unit?: string; min: number; max: number; step?: number };
export type CandidateDefinition = {
  id: string; label: string; description: string; available: boolean;
  unavailableReason?: string; fields: NumericField[];
};
export type ScoreConfig = {
  weights: Record<MainGroup, number>;
  enabled: Record<string, boolean>;
  values: Record<string, number>;
  patternEnabled: Record<string, boolean>;
  patternStages: Record<string, { forming: number; confirmed: number; returned: number }>;
  volumeBonus: number;
  maxPenalty: number;
};
export type PreviewStock = {
  code: string; name: string; industry: string; row: PublicSignalRow; comparison: ChartComparison | null;
};
export type CandidateResult = { id: string; label: string; score: number | null; weight: number; reason: string };
export type GroupResult = { score: number | null; contribution: number | null; candidates: CandidateResult[]; note?: string };
export type ScoreResult = {
  total: number | null; penalty: number | null; groups: Record<GroupId, GroupResult>;
  normalizedWeights: Record<MainGroup, number>; reason?: string;
};

const registry: Record<string, EvidenceDefinition> = EVIDENCE_REGISTRY;
export const patterns: PatternDefinition[] = Object.entries(registry)
  .filter(([, entry]) => entry.score === "pattern")
  .map(([id, entry]) => ({ id, label: entry.label }));
const field = (key: string, label: string, min: number, max: number, step = 1, unit?: string): NumericField =>
  ({ key, label, min, max, step, unit });
const candidate = (id: string, label: string, description: string, fields: NumericField[] = []): CandidateDefinition =>
  ({ id, label, description, available: true, fields });
const unavailable = (id: string, label: string, reason: string): CandidateDefinition =>
  ({ id, label, description: reason, available: false, unavailableReason: reason, fields: [] });
const pressureFields = (id: string, unit = "%") => [
  field(`${id}.start`, "위험 시작", 0, 100, 0.1, unit),
  field(`${id}.full`, "위험 최대", 0.1, 200, 0.1, unit),
];

/** Field keys and candidate IDs are group-qualified; weights live at weight.<id>. */
export const candidateDefinitions: Record<Exclude<GroupId, "chart">, CandidateDefinition[]> = {
  relation: [
    candidate("relation.current", "현재 공개 합성 관계점수", "과거 관계와 현재 강도·반응을 함께 반영합니다. 관계 확인이 어려운 종목은 기본 기준대로 50점으로 계산합니다."),
    unavailable("relation.history", "과거 관계점수", "현재 공개 자료에 해당 세부 값이 없습니다."),
    unavailable("relation.correlation", "상관계수", "현재 공개 자료에 해당 세부 값이 없습니다."),
  ],
  trend: [
    candidate("trend.structure", "고점·저점 방향", "고점과 저점이 함께 높아지면 가점, 함께 낮아지면 감점합니다. 중립 50점이며 기본 비중 60%에서 최대 ±30점을 반영합니다."),
    candidate("trend.reaction", "지지·저항 반응", "지지 후 반등하면 가점, 저항 후 하락하면 감점합니다. 중립 50점이며 기본 비중 40%에서 최대 ±20점을 반영합니다."),
    candidate("trend.maPosition", "20일선 위·아래", "종가가 20일선보다 높으면 50점 위, 낮으면 50점 아래입니다. 설정한 거리에서 100점 또는 0점에 도달합니다.", [field("trend.maPosition.span", "최대 점수에 도달하는 거리", 0.1, 50, 0.1, "%")]),
    candidate("trend.maSlope", "20일선 기울기", "20일선이 상승하면 50점 위, 하락하면 50점 아래입니다. 설정한 기울기에서 100점 또는 0점에 도달합니다.", [field("trend.maSlope.span", "최대 점수에 도달하는 기울기", 0.01, 5, 0.01, "%/일")]),
    candidate("trend.gap", "20일선 이격 적합도", "20일선과의 거리가 선호 이격이면 100점입니다. 선호값에서 멀어질수록 낮아지며 허용폭 이상이면 0점입니다.", [field("trend.gap.ideal", "선호 이격", -30, 30, 0.1, "%"), field("trend.gap.width", "허용폭", 0.1, 50, 0.1, "%")]),
    candidate("trend.pullback", "20일 고점 대비 눌림", "최근 20일 고점에서 내려온 폭이 선호 눌림이면 100점입니다. 선호값에서 멀어질수록 낮아지며 허용폭 이상이면 0점입니다.", [field("trend.pullback.ideal", "선호 눌림", 0, 50, 0.1, "%"), field("trend.pullback.width", "허용폭", 0.1, 50, 0.1, "%")]),
  ],
  quality: [
    candidate("quality.atr", "가격 변동폭 (ATR)", "최근 가격 변동폭이 작을수록 높은 점수입니다. 변동폭이 상한에 도달하거나 0 이하이면 0점입니다. 값이 없으면 관측된 다른 품질 항목만 반영합니다.", [field("quality.atr.cap", "변동폭 상한", 0.1, 20, 0.1, "%")]),
    candidate("quality.volume", "거래량 적합도", "평소 대비 거래량이 선호 배수에 가까울수록 100점에 가깝습니다. 하한~상한 밖이면 0점이며, 값이 없으면 다른 품질 항목만 반영합니다.", [field("quality.volume.min", "거래량 하한", 0, 10, 0.1, "배"), field("quality.volume.max", "거래량 상한", 0.1, 20, 0.1, "배"), field("quality.volume.ideal", "선호 거래량", 0.1, 10, 0.1, "배")]),
    candidate("quality.volumeHigh", "거래량 증가 선호", "평소 대비 거래량이 하한 이하이면 0점, 상한 이상이면 100점입니다. 그 사이는 거래량이 늘수록 점수가 높아집니다.", [field("quality.volumeHigh.start", "0점 거래량", 0, 10, 0.1, "배"), field("quality.volumeHigh.full", "100점 거래량", 0.1, 20, 0.1, "배")]),
    candidate("quality.atrRange", "가격 변동폭 구간 선호", "가격 변동폭이 선호 구간 안이면 100점입니다. 구간 밖에서는 거리에 따라 낮아지며 허용폭 이상 벗어나면 0점입니다.", [field("quality.atrRange.low", "선호 변동폭 하한", 0, 20, 0.1, "%"), field("quality.atrRange.high", "선호 변동폭 상한", 0.1, 20, 0.1, "%"), field("quality.atrRange.width", "구간 밖 허용폭", 0.1, 20, 0.1, "%")]),
    candidate("quality.volumeLow", "낮은 거래량 배수 선호", "평소 대비 거래량이 하한 이하이면 100점, 상한 이상이면 0점입니다. 그 사이는 거래량 배수가 작을수록 점수가 높아집니다.", [field("quality.volumeLow.start", "100점 거래량", 0, 10, 0.1, "배"), field("quality.volumeLow.full", "0점 거래량", 0.1, 20, 0.1, "배")]),
  ],
  anomaly: [
    candidate("anomaly.flow", "공매도 수량 비중", "당일·5일·20일 공매도 비율을 선형 위험으로 변환해 기간 비중으로 합산. 누락 기간의 위험 기여만 0이며 비중을 재분배하지 않습니다. 당일 관측은 필수입니다.", [...pressureFields("anomaly.flow"), field("anomaly.flow.today", "당일 비중", 0, 100, 1, "%"), field("anomaly.flow.five", "5일 비중", 0, 100, 1, "%"), field("anomaly.flow.twenty", "20일 비중", 0, 100, 1, "%")]),
    candidate("anomaly.value", "공매도 거래대금 비중", "전체 거래대금 중 공매도 비중이 위험 시작 이하면 0점, 위험 최대 이상이면 100점입니다. 그 사이는 비례해 계산합니다.", pressureFields("anomaly.value")),
    candidate("anomaly.spike", "공매도 거래대금 급증", "공매도 거래대금의 40일 평균 대비 배수가 위험 시작 이하면 0점, 위험 최대 이상이면 100점입니다. 그 사이는 비례해 계산합니다.", pressureFields("anomaly.spike", "배")),
    candidate("anomaly.loan", "공매도로 확인한 대차 증가", "5일 대차 증가의 선형 위험×선택한 공매도 활동/100. 대차 증가만으로 공매도 위험을 단정하지 않습니다. 당일 공매도 관측이 필수입니다.", pressureFields("anomaly.loan")),
  ],
};

export const defaultConfig: ScoreConfig = {
  weights: { relation: 45, chart: 10, trend: 30, quality: 15 },
  enabled: Object.fromEntries(Object.values(candidateDefinitions).flat().map(c => [c.id,
    c.available && !["trend.maPosition", "trend.maSlope", "trend.gap", "trend.pullback", "quality.volumeHigh", "quality.atrRange", "quality.volumeLow"].includes(c.id)])),
  values: {
    "weight.relation.current": 100,
    "weight.trend.structure": 60, "weight.trend.reaction": 40,
    "weight.trend.maPosition": 25, "weight.trend.maSlope": 25, "weight.trend.gap": 25, "weight.trend.pullback": 25,
    "trend.maPosition.span": 10, "trend.maSlope.span": 0.5,
    "trend.gap.ideal": 2, "trend.gap.width": 10,
    "trend.pullback.ideal": 5, "trend.pullback.width": 10,
    "weight.quality.atr": 55, "weight.quality.volume": 45,
    "quality.atr.cap": 3, "quality.volume.min": 0.5, "quality.volume.max": 3, "quality.volume.ideal": 1.2,
    "weight.quality.volumeHigh": 25, "quality.volumeHigh.start": 0.5, "quality.volumeHigh.full": 3,
    "weight.quality.atrRange": 25, "quality.atrRange.low": 0.5, "quality.atrRange.high": 2, "quality.atrRange.width": 1,
    "weight.quality.volumeLow": 25, "quality.volumeLow.start": 0.5, "quality.volumeLow.full": 3,
    // Flatten 85% short activity (70/15/15) + 15% confirmed loan pressure.
    "weight.anomaly.flow": 59.5, "weight.anomaly.value": 12.75, "weight.anomaly.spike": 12.75, "weight.anomaly.loan": 15,
    "anomaly.flow.start": 10, "anomaly.flow.full": 40,
    "anomaly.flow.today": 50, "anomaly.flow.five": 30, "anomaly.flow.twenty": 20,
    "anomaly.value.start": 10, "anomaly.value.full": 40,
    "anomaly.spike.start": 2, "anomaly.spike.full": 6,
    "anomaly.loan.start": 10, "anomaly.loan.full": 50,
  },
  patternEnabled: Object.fromEntries(patterns.map(p => [p.id, true])),
  patternStages: Object.fromEntries(patterns.map(p => [p.id, { forming: 20, confirmed: 40, returned: 25 }])),
  volumeBonus: 10,
  maxPenalty: 0,
};

export function cloneConfig(config: ScoreConfig): ScoreConfig {
  return { ...config, weights: { ...config.weights }, enabled: { ...config.enabled }, values: { ...config.values },
    patternEnabled: { ...config.patternEnabled },
    patternStages: Object.fromEntries(Object.entries(config.patternStages).map(([id, stages]) => [id, { ...stages }])) };
}
const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
const clamp = (value: number, max = 100) => Math.max(0, Math.min(max, value));
const positive = (value: unknown) => finite(value) ? Math.max(0, value) : 0;
const round = (value: number) => Math.round(value * 100) / 100;
const pressureRound = (value: number) => Math.round((value + Number.EPSILON) * 100) / 100;
const valueAt = (config: ScoreConfig, key: string) => config.values[key] ?? defaultConfig.values[key];
const usableComparison = (stock: PreviewStock) => stock.comparison?.status === "ok"
  && stock.comparison.score_effect === "public_comparison_only" ? stock.comparison : null;
const terminal = (e: ComparisonEvidence) => ["failed", "reached", "expired"].includes(e.phase);
const strongest = (values: number[]) => Math.max(0, ...values) + Math.min(0, ...values);
const phaseLabels: Record<string, string> = { forming: "형성 중", confirmed: "돌파 확인", returned: "경계 복귀", failed: "무효", reached: "목표 도달", expired: "기간 만료", unavailable: "자료 부족" };

function weightedGroup(
  group: Exclude<GroupId, "chart" | "anomaly">, config: ScoreConfig,
  results: Record<string, { score: number | null; reason: string }>, observedOnly = false,
): GroupResult {
  const candidates = candidateDefinitions[group].map(def => {
    const result = results[def.id] ?? { score: null, reason: def.unavailableReason ?? "미관측" };
    return { id: def.id, label: def.label, score: def.available ? result.score : null,
      weight: def.available && config.enabled[def.id] ? positive(valueAt(config, `weight.${def.id}`)) : 0,
      reason: def.available ? result.reason : def.unavailableReason! };
  });
  const selected = candidates.filter(c => c.weight > 0);
  const invalid = selected.some(c => c.reason.startsWith("설정 오류"));
  const sum = selected.reduce((n, c) => n + (observedOnly && c.score === null ? 0 : c.weight), 0);
  for (const c of candidates) c.weight = sum > 0 && !(observedOnly && c.score === null) ? c.weight / sum * 100 : 0;
  const missing = selected.some(c => c.score === null);
  const score = !sum || invalid || missing && !observedOnly ? null
    : candidates.reduce((n, c) => n + (c.score ?? 0) * c.weight / 100, 0);
  return { score: score === null ? null : group === "quality" ? round(score) : clamp(score), contribution: null, candidates,
    note: !selected.length ? "선택된 양수 비중 후보가 없습니다."
      : invalid ? "설정 오류가 있어 계산하지 않습니다."
        : missing ? observedOnly ? "부분 관측: 관측된 후보의 비중만 재분배합니다." : "선택한 후보의 필수 관측이 없습니다." : undefined };
}

function chartGroup(stock: PreviewStock, config: ScoreConfig): GroupResult {
  const comparison = usableComparison(stock);
  if (!comparison) return { score: null, contribution: null, candidates: [], note: "기준이 일치하는 실제 차트 비교 근거가 없습니다." };
  if (!patterns.some(p => config.patternEnabled[p.id])) return { score: null, contribution: null, candidates: [], note: "선택한 차트 패턴이 없습니다." };
  const entries = comparison.evidence
    .filter(e => e.bucket === "pattern" && registry[e.kind]?.enabledForScore && config.patternEnabled[e.kind])
    .map(e => {
      let contribution: number | null = null;
      let reason = `${phaseLabels[e.phase] ?? "자료 부족"} · 형태 적합도 ${finite(e.quality) ? round(e.quality * 100) + "%" : "미관측"} · 최근성 ${round(e.freshness * 100)}%`;
      if (terminal(e)) { contribution = 0; reason += " · 종료 상태 기여 0"; }
      else if (e.phase === "forming" || e.phase === "confirmed" || e.phase === "returned") {
        const stage = config.patternStages[e.kind]?.[e.phase];
        const bonus = e.phase === "confirmed" && finite(e.volumeRatio) ? config.volumeBonus * clamp(e.volumeRatio - 1, 1) : 0;
        if (!finite(stage) || stage < 0 || !finite(config.volumeBonus) || config.volumeBonus < 0) reason = "설정 오류: 단계 예산·거래량 보너스는 0 이상이어야 합니다.";
        else if (finite(e.quality) && finite(e.freshness) && finite(e.direction)) {
          contribution = Math.max(-50, Math.min(50, e.direction * clamp(e.quality, 1) * clamp(e.freshness, 1) * (stage + bonus)));
          reason += ` · 단계 ${stage} + 거래량 ${round(bonus)} · 기여 ${round(contribution)}`;
        }
      }
      return { contribution, candidate: { id: `chart.${e.id}`, label: e.label, score: contribution === null ? null : 50 + contribution, weight: 0, reason } };
    });
  const candidates = entries.map(e => e.candidate);
  let score = 50;
  for (const sign of [1, -1]) {
    const best = entries.filter(e => e.contribution !== null && e.contribution * sign > 0)
      .sort((a, b) => Math.abs(b.contribution!) - Math.abs(a.contribution!) || a.candidate.id.localeCompare(b.candidate.id))[0];
    if (best) { best.candidate.weight = 100; best.candidate.reason += " · 이 방향의 최강 근거로 선택"; score += best.contribution!; }
  }
  return { score: candidates.some(c => c.score === null) ? null : clamp(score),
    contribution: null, candidates, note: "중립 50 + 최강 양의 기여 + 최강 음의 기여. 같은 방향의 패턴을 중복 합산하지 않습니다. 근거가 없는 정상 분석은 중립 50점입니다." };
}

function trendGroup(stock: PreviewStock, config: ScoreConfig): GroupResult {
  const row = stock.row, comparison = usableComparison(stock);
  const results: Record<string, { score: number | null; reason: string }> = {};
  for (const [id, bucket, budget] of [["trend.structure", "direction", 30], ["trend.reaction", "reaction", 20]] as const) {
    const evidence = comparison?.evidence.filter(e => e.bucket === bucket && registry[e.kind]?.enabledForScore);
    const missing = !comparison || comparison.trendScore === null || evidence?.some(e => !terminal(e) && !finite(e.contribution));
    results[id] = { score: missing ? null : clamp(50 + strongest(evidence!.map(e => terminal(e) ? 0 : e.contribution!)) / budget * 50),
      reason: missing ? "추세를 계산할 가격 자료가 부족합니다." : bucket === "direction"
        ? "고점·저점 상승과 하락의 가장 강한 근거를 중립 50점에 반영합니다."
        : "지지 후 반등과 저항 후 하락의 가장 강한 근거를 중립 50점에 반영합니다." };
  }
  const spanScore = (id: string, raw: number | null | undefined, reason: string) => {
    const span = valueAt(config, `${id}.span`);
    results[id] = { score: !finite(span) || span <= 0 || !finite(raw) ? null : clamp(50 + raw / span * 50),
      reason: !finite(span) || span <= 0 ? "설정 오류: 포화 범위는 양수여야 합니다." : finite(raw) ? `${reason} ${raw} · 50 + 관측/범위×50` : `${reason} 미관측` };
  };
  spanScore("trend.maPosition", finite(row.current_price) && row.current_price > 0 && finite(row.ma20) && row.ma20 > 0 ? (row.current_price / row.ma20 - 1) * 100 : null, "종가와 20일선 거리(%)");
  spanScore("trend.maSlope", row.ma20_slope, "20일선 기울기(%/일)");
  for (const [id, raw] of [["trend.gap", row.gap20], ["trend.pullback", row.pullback20]] as const) {
    const ideal = valueAt(config, `${id}.ideal`), width = valueAt(config, `${id}.width`);
    const valid = finite(ideal) && finite(width) && width > 0;
    results[id] = { score: !valid || !finite(raw) ? null : clamp(100 * (1 - Math.abs(raw - ideal) / width)),
      reason: !valid ? "설정 오류: 선호값은 유한수, 허용폭은 양수여야 합니다." : !finite(raw) ? "원시 관측 미확보" : `실제 관측 ${raw}% · 선호 ${ideal}%에서 허용폭 ${width}%의 선형 적합도` };
  }
  const group = weightedGroup("trend", config, results);
  const selected = group.candidates.filter(c => c.weight > 0);
  if (group.score !== null && selected.length === 2 && selected[0].id === "trend.structure" && selected[0].weight === 60
    && selected[1].id === "trend.reaction" && selected[1].weight === 40) {
    // Keep the original bucket/sign addition order at the equivalent 30/20 budgets.
    let score = 50;
    for (const bucket of ["direction", "reaction"]) for (const sign of [1, -1]) {
      const values = comparison!.evidence.filter(e => e.bucket === bucket && registry[e.kind]?.enabledForScore
        && !terminal(e) && finite(e.contribution) && e.contribution * sign > 0).map(e => e.contribution!);
      score += sign === 1 ? Math.max(0, ...values) : Math.min(0, ...values);
    }
    group.score = clamp(score);
  }
  return group;
}

function qualityGroup(stock: PreviewStock, config: ScoreConfig): GroupResult {
  const row = stock.row, cap = valueAt(config, "quality.atr.cap");
  const min = valueAt(config, "quality.volume.min"), max = valueAt(config, "quality.volume.max"), ideal = valueAt(config, "quality.volume.ideal");
  const atr = row.atr_definition === "wilder_true_range_14_v1" ? row.atr : null;
  const atrValid = finite(cap) && cap > 0, volValid = finite(min) && finite(max) && max > min && finite(ideal) && ideal > 0;
  const results: Record<string, { score: number | null; reason: string }> = {
    "quality.atr": { score: !atrValid || !finite(atr) ? null : atr <= 0 || atr >= cap ? 0 : clamp((1 - atr / cap) * 100),
      reason: !atrValid ? "설정 오류: 변동폭 상한은 0보다 커야 합니다." : !finite(atr) ? "가격 변동폭 자료가 없습니다." : `가격 변동폭 ${atr}% · 상한 ${cap}%` },
    "quality.volume": { score: !volValid || !finite(row.vol_ratio) ? null : row.vol_ratio < min || row.vol_ratio > max ? 0 : clamp((1 - Math.abs(row.vol_ratio - ideal) / ideal) * 100),
      reason: !volValid ? "설정 오류: 하한<상한, 선호배수>0이 필요합니다." : !finite(row.vol_ratio) ? "거래량 배수 미관측" : `관측 거래량 ${row.vol_ratio}배 · 선호 ${ideal}배` },
  };
  for (const id of ["quality.volumeHigh", "quality.volumeLow"]) {
    const start = valueAt(config, `${id}.start`), full = valueAt(config, `${id}.full`);
    const valid = finite(start) && finite(full) && full > start;
    const increasing = valid && finite(row.vol_ratio) ? clamp((row.vol_ratio - start) / (full - start) * 100) : null;
    results[id] = { score: increasing === null ? null : id === "quality.volumeHigh" ? increasing : 100 - increasing,
      reason: !valid ? "설정 오류: 거래량 상한은 하한보다 커야 합니다." : !finite(row.vol_ratio) ? "거래량 배수 자료가 없습니다." : `거래량 ${row.vol_ratio}배 · ${start}~${full}배 사이에서 점수를 계산합니다.` };
  }
  const low = valueAt(config, "quality.atrRange.low"), high = valueAt(config, "quality.atrRange.high"), width = valueAt(config, "quality.atrRange.width");
  const validRange = finite(low) && finite(high) && high >= low && finite(width) && width > 0;
  results["quality.atrRange"] = { score: !validRange || !finite(atr) ? null : clamp(100 * (1 - Math.max(low - atr, atr - high, 0) / width)),
    reason: !validRange ? "설정 오류: 선호 구간 하한≤상한, 허용폭>0이 필요합니다." : !finite(atr) ? "가격 변동폭 자료가 없습니다." : `가격 변동폭 ${atr}% · 선호 ${low}~${high}% · 허용폭 ${width}%` };
  const group = weightedGroup("quality", config, results, true);
  const selected = group.candidates.filter(c => c.weight > 0);
  const samePublicFormula = selected.every(c => c.id === "quality.atr" || c.id === "quality.volume")
    && candidateDefinitions.quality.slice(0, 2).every(c => config.enabled[c.id] === defaultConfig.enabled[c.id])
    && ["weight.quality.atr", "weight.quality.volume", "quality.atr.cap", "quality.volume.min", "quality.volume.max", "quality.volume.ideal"]
      .every(key => valueAt(config, key) === defaultConfig.values[key]);
  // Published defaults retain their source rounding; edited formulas use observed components.
  if (group.score !== null && samePublicFormula && finite(row.quality_score)) group.score = clamp(row.quality_score);
  return group;
}

function anomalyGroup(stock: PreviewStock, config: ScoreConfig): { group: GroupResult; penalty: number | null } {
  const row = stock.row;
  const results: Record<string, { score: number | null; reason: string }> = {};
  const pressure = (id: string, raw: unknown) => {
    const start = valueAt(config, `${id}.start`), full = valueAt(config, `${id}.full`);
    const valid = finite(start) && finite(full) && full > start;
    const score = valid && finite(raw) ? pressureRound(clamp((raw - start) / (full - start) * 100)) : null;
    results[id] = { score, reason: !valid ? "설정 오류: 최대 위험 경계는 시작보다 커야 합니다." : !finite(raw) ? "원시 관측 없음" : `실제 관측 ${raw} · 선형 위험 ${score}점` };
    return score;
  };
  const periodWeights = ["today", "five", "twenty"].map(k => positive(valueAt(config, `anomaly.flow.${k}`)));
  const periodSum = periodWeights.reduce((a, b) => a + b, 0);
  const periods = [row.short_trade_ratio, row.short_trade_ratio_5d, row.short_trade_ratio_20d]
    .map(raw => pressure("anomaly.flow", raw));
  const flowValid = periodSum > 0 && !results["anomaly.flow"].reason.startsWith("설정 오류");
  results["anomaly.flow"] = { score: flowValid && finite(row.short_trade_ratio)
    ? pressureRound(periods.reduce<number>((sum, score, i) => sum + (score ?? 0) * periodWeights[i] / periodSum, 0)) : null,
    reason: !flowValid ? "설정 오류: 위험 경계와 양수 기간 비중이 필요합니다." : !finite(row.short_trade_ratio) ? "핵심 당일 공매도 관측 없음"
      : `실제 당일/5일/20일 ${row.short_trade_ratio}/${row.short_trade_ratio_5d ?? "미관측"}/${row.short_trade_ratio_20d ?? "미관측"}% · 누락 기간 비중 유지` };
  pressure("anomaly.value", row.short_trade_value_ratio);
  pressure("anomaly.spike", row.short_trade_value_40d_multiple);
  const loan = pressure("anomaly.loan", row.loan_change_5d_pct);
  const v3 = row.anomaly_risk_scoring_version === "short-value-loan-composite-risk-v3";
  const candidates = candidateDefinitions.anomaly.map(def => ({ id: def.id, label: def.label, ...results[def.id],
    weight: config.enabled[def.id] ? positive(valueAt(config, `weight.${def.id}`)) : 0 }));
  // Older source policies use flow only inside the short-activity budget.
  if (!v3) {
    const flow = candidates[0];
    for (const c of candidates.slice(1, 3)) {
      flow.weight += c.weight; c.weight = 0; c.score = null; c.reason = "이 행의 공개 정책은 거래대금 근거를 사용하지 않습니다.";
    }
  }
  const totalWeight = candidates.reduce((n, c) => n + c.weight, 0);
  const shortWeight = candidates.slice(0, 3).reduce((n, c) => n + c.weight, 0);
  const activity = shortWeight > 0 ? pressureRound(candidates.slice(0, 3).reduce((n, c) => n + (c.score ?? 0) * c.weight / shortWeight, 0)) : 0;
  candidates[3].score = loan === null || !finite(row.short_trade_ratio) ? null : pressureRound(loan * activity / 100);
  candidates[3].reason += ` · 선택 공매도 활동 ${activity}점으로 확인`;
  const invalid = candidates.some(c => c.weight > 0 && c.reason.startsWith("설정 오류"));
  let risk = !totalWeight || invalid || !finite(row.short_trade_ratio) ? null
    : pressureRound(clamp((activity * shortWeight + (candidates[3].score ?? 0) * candidates[3].weight) / totalWeight));
  const samePublicFormula = candidateDefinitions.anomaly.every(c => config.enabled[c.id] === defaultConfig.enabled[c.id])
    && Object.keys(defaultConfig.values).filter(key => key.startsWith("anomaly.") || key.startsWith("weight.anomaly."))
      .every(key => valueAt(config, key) === defaultConfig.values[key]);
  if (samePublicFormula) {
    // Reuse the public policy's nested rounding and source-version handling exactly.
    risk = computePublicAnomalyPenaltyMetrics(row, DEFAULT_ANOMALY_SIMULATION_SETTINGS).riskScore;
  }
  for (const c of candidates) c.weight = totalWeight > 0 ? c.weight / totalWeight * 100 : 0;
  const capValid = finite(config.maxPenalty) && config.maxPenalty >= 0 && config.maxPenalty <= 100;
  const penalty = !capValid ? null : config.maxPenalty === 0 || !totalWeight ? 0 : risk === null ? null : pressureRound(risk / 100 * config.maxPenalty);
  return { penalty, group: { score: risk, contribution: penalty === null ? null : -penalty, candidates,
    note: !capValid ? "설정 오류: 최대 감점은 0~100점이어야 합니다."
      : `높을수록 위험. 선택된 누락 근거는 미관측으로 표시하고 위험 기여만 0; 비중 재분배 없음. ${config.maxPenalty === 0 ? "최대 감점 0: 위험 미관측도 합계를 차단하지 않습니다." : risk === null ? "감점 미산출: 기존 공개 계산처럼 합계는 감점 전 값입니다." : "위험×최대감점/100을 차감합니다."}` } };
}

export function calculateScore(stock: PreviewStock, config: ScoreConfig): ScoreResult {
  const row = stock.row;
  const relationObserved = ["relationship_unconfirmed", "insufficient_sample"].includes(row.lead_lag_status ?? "")
    || finite(row.lead_lag_score) || finite(row.rs_score);
  const anomaly = anomalyGroup(stock, config);
  const groups: Record<GroupId, GroupResult> = {
    relation: weightedGroup("relation", config, { "relation.current": {
      score: relationObserved ? clamp(effectiveLeadLagScore(row)) : null,
      reason: relationObserved ? ["relationship_unconfirmed", "insufficient_sample"].includes(row.lead_lag_status ?? "")
        ? "관계 확인이 어려워 기본 기준대로 50점입니다." : "과거 관계와 현재 강도·반응을 함께 반영한 점수입니다." : "현재 공개 관계점수가 없습니다.",
    } }),
    chart: chartGroup(stock, config), trend: trendGroup(stock, config), quality: qualityGroup(stock, config), anomaly: anomaly.group,
  };
  const keys: MainGroup[] = ["relation", "chart", "trend", "quality"];
  const sum = keys.reduce((n, key) => n + positive(config.weights[key]), 0);
  const normalizedWeights = Object.fromEntries(keys.map(key => [key, sum > 0 ? positive(config.weights[key]) / sum * 100 : 0])) as Record<MainGroup, number>;
  for (const key of keys) groups[key].contribution = normalizedWeights[key] === 0 ? 0
    : groups[key].score === null ? null : groups[key].score! * (normalizedWeights[key] / 100);
  const missing = keys.filter(key => normalizedWeights[key] > 0 && groups[key].score === null);
  const capInvalid = !finite(config.maxPenalty) || config.maxPenalty < 0 || config.maxPenalty > 100;
  const groupLabels: Record<MainGroup, string> = { relation: "관계", chart: "차트 패턴", trend: "추세", quality: "품질" };
  const reason = !sum ? "점수를 계산할 항목의 비중을 0보다 크게 설정하세요." : missing.length ? `자료가 부족하거나 설정을 확인할 항목: ${missing.map(key => groupLabels[key]).join(", ")}`
    : capInvalid ? "최대 감점 설정 오류" : undefined;
  const total = reason ? null : round(clamp(keys.reduce((n, key) => n + (groups[key].contribution ?? 0), 0) - (anomaly.penalty ?? 0)));
  return { total, penalty: anomaly.penalty, groups, normalizedWeights, reason };
}

export function calculateBaseline(stock: PreviewStock): ScoreResult {
  return calculateScore(stock, defaultConfig);
}
