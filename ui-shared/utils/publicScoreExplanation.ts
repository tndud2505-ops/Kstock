import type { PublicSignalRow, PublicQualityDetailWeights } from "../types/publicSignals";
import type { PublicParameterSettings } from "./publicParameterSettings";
import { computePublicAnomalyPenaltyMetrics } from "./anomalySimulationSettings";
import { normalizeWeightMap, qualityScoreBreakdown } from "./userScore";

export type ScoreExplanationRow = { label: string; value: string };
const number = (value: number | null | undefined, suffix = "점") => typeof value === "number" && Number.isFinite(value) ? `${value.toFixed(1)}${suffix}` : "자료 없음";
export const LEAD_LAG_FORMULA = "선행 = 현재 강도 × 50% + 과거 선행관계 × 50%. 후행 = 과거 관계 × 70% + 현재 반응 × 30%. 유효한 두 점수 중 높은 하나를 반영합니다.";
export const LEAD_LAG_STATUS: Record<string, string> = { leader: "선행주", waiting: "후행 대기", reaction_start: "후행 반응 시작", caught_up: "후행 반응 완료", relationship_departed: "관계 이탈", relationship_unconfirmed: "관계 미확인", insufficient_sample: "표본 부족" };

export function leadLagExplanation(row: Partial<Pick<PublicSignalRow, "code" | "lead_lag_evidence" | "lead_lag_status" | "leader_name" | "leader_code" | "lead_lag_days" | "lead_lag_score" | "rs_score" | "atr" | "vol_ratio" | "short_trade_ratio" | "short_trade_ratio_5d" | "short_trade_ratio_20d" | "short_trade_value_ratio" | "short_trade_value_40d_multiple" | "loan_change_5d_pct" | "anomaly_risk_scoring_version">>): ScoreExplanationRow[] {
  const neutral = ["relationship_unconfirmed", "insufficient_sample"].includes(row.lead_lag_status ?? "");
  const evidence = row.lead_lag_evidence?.follower_code === row.code && row.lead_lag_evidence?.leader_code === row.leader_code && row.lead_lag_status !== "leader" ? row.lead_lag_evidence : null;
  return [
    { label: "현재 관계", value: LEAD_LAG_STATUS[row.lead_lag_status ?? ""] ?? "자료 없음" },
    { label: "기준 종목·시차", value: `${row.leader_name || row.leader_code || "자료 없음"}${row.lead_lag_days ? ` · ${row.lead_lag_days}거래일` : ""}` },
    { label: "선행 / 후행 개별 점수", value: evidence ? `선행 ${number(evidence.leader_role_score)} / 후행 ${number(evidence.follower_role_score)}` : "자료 없음 · 현재 공개 자료에는 최종 관계점수만 제공됩니다." },
    { label: "현재 반영", value: neutral ? "관계 미확인·표본 부족 → 중립 50.0점" : row.lead_lag_score == null && row.rs_score == null ? "자료 없음 · 현재 합산에는 0.0점 반영" : number(row.lead_lag_score ?? row.rs_score) },
  ];
}

export function qualityExplanation(row: Partial<Pick<PublicSignalRow, "lead_lag_status" | "leader_name" | "leader_code" | "lead_lag_days" | "lead_lag_score" | "rs_score" | "atr" | "vol_ratio" | "short_trade_ratio" | "short_trade_ratio_5d" | "short_trade_ratio_20d" | "short_trade_value_ratio" | "short_trade_value_40d_multiple" | "loan_change_5d_pct" | "anomaly_risk_scoring_version">>, weights: PublicQualityDetailWeights): ScoreExplanationRow[] {
  return qualityScoreBreakdown(row, weights).items.map(item => ({
    label: item.key === "atr" ? "14일 변동폭(ATR)" : "거래량 비율",
    value: item.rawValue === null ? "미관측 · 관측된 항목에 비중 재배분" :
      `관측 ${item.rawValue.toFixed(2)}${item.key === "atr" ? "%" : "배"} → ${number(item.componentScore)}\n비중 ${item.weight.toFixed(1)}% → ${number(item.contribution)} 반영`,
  }));
}

export function weightedScoreExplanation(score: number | null | undefined, weight: number): string {
  return score == null || !Number.isFinite(score) ? "미산출" : `${number(score)} × ${weight.toFixed(1)}% → ${number(score * weight / 100)}`;
}

export function penaltyExplanation(row: Partial<Pick<PublicSignalRow, "lead_lag_status" | "leader_name" | "leader_code" | "lead_lag_days" | "lead_lag_score" | "rs_score" | "atr" | "vol_ratio" | "short_trade_ratio" | "short_trade_ratio_5d" | "short_trade_ratio_20d" | "short_trade_value_ratio" | "short_trade_value_40d_multiple" | "loan_change_5d_pct" | "anomaly_risk_scoring_version">>, settings: Pick<PublicParameterSettings, "anomaly">): ScoreExplanationRow[] {
  const metrics = computePublicAnomalyPenaltyMetrics(row, settings.anomaly);
  return [
    { label: "위험점수", value: number(metrics.riskScore) },
    { label: "최대 감점", value: number(settings.anomaly.maxPenalty) },
    { label: "현재 감점", value: settings.anomaly.maxPenalty === 0 ? "0.0점 · 최대 감점이 0점으로 설정됨" : metrics.penalty === null ? "자료 부족 · 감점 미산출" : `${number(metrics.riskScore, "")} ÷ 100 × ${settings.anomaly.maxPenalty} = ${number(metrics.penalty)}` },
    { label: "자료 충족도", value: `${(metrics.coverageRatio * 100).toFixed(0)}%${metrics.confidence === "high" ? "" : " · 일부 자료 부족"}` },
  ];
}

export function totalExplanation(scores: { leadLagScore: number; chartTypeScore: number | null; trendStructureScore: number | null; qualityScore: number; anomalyPenalty: number | null; totalScore: number | null }, settings: PublicParameterSettings): ScoreExplanationRow[] {
  const w = normalizeWeightMap(settings.mainWeights);
  return [
    { label: "선행·후행", value: weightedScoreExplanation(scores.leadLagScore, w.lead_lag) },
    { label: "차트 점수", value: weightedScoreExplanation(scores.chartTypeScore, w.chart_type) },
    { label: "추세·가격 위치", value: weightedScoreExplanation(scores.trendStructureScore, w.trend_structure) },
    { label: "거래 품질", value: weightedScoreExplanation(scores.qualityScore, w.quality) },
    { label: "공매도·대차 감점", value: scores.anomalyPenalty === null ? "미산출 · 현재 합산에서 차감하지 않음" : `−${number(scores.anomalyPenalty)}` },
    { label: "최종 비교점수", value: number(scores.totalScore) },
  ];
}
