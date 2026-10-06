export const DAILY_LEAD_LAG_SCORE_VERSION = "industry-lead-lag-daily-role-max-v1";
export const CANDIDATE_SCORE_MODEL_VERSION = "candidate-four-factor-v2";

export function hasCurrentCandidateScoreModel(row: { rs_scoring_version?: string | null; score_model_version?: string | null }) {
  return row.rs_scoring_version === DAILY_LEAD_LAG_SCORE_VERSION
    && row.score_model_version === CANDIDATE_SCORE_MODEL_VERSION;
}

/** Old daily snapshots remain readable; public chart values come from saved geometry. */
export function hasReadablePublicCandidateScoreModel(row: { rs_scoring_version?: string | null; score_model_version?: string | null }) {
  return row.rs_scoring_version === DAILY_LEAD_LAG_SCORE_VERSION
    && ["candidate-four-factor-v1", CANDIDATE_SCORE_MODEL_VERSION].includes(row.score_model_version ?? "");
}

export class DailyLeadLagDataError extends Error {}

export function requireDailyLeadLagModel(version: unknown) {
  if (version !== DAILY_LEAD_LAG_SCORE_VERSION) {
    throw new DailyLeadLagDataError("선행·후행 일봉 분석 자료를 준비 중입니다. 구형 RS 결과는 대신 표시하지 않습니다.");
  }
}

export function dailyLeadLagScore(row: { rs_score?: number | null; rs_gap?: number | null; similarity?: number | null }) {
  if (row.rs_gap != null || row.similarity != null) {
    throw new DailyLeadLagDataError("선행·후행 자료에 구형 RS 산식이 섞여 있습니다.");
  }
  return typeof row.rs_score === "number" && Number.isFinite(row.rs_score)
    ? Math.min(100, Math.max(0, row.rs_score)) : 0;
}
