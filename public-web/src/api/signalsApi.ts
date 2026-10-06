import { createPublicSignalsApi } from "@shared/api/publicSignalsApi";
import { apiRequest } from "./client";
import { DailyLeadLagDataError, hasReadablePublicCandidateScoreModel, requireDailyLeadLagModel } from "@shared/utils/dailyLeadLagScore";

const publicSignalsApi = createPublicSignalsApi(apiRequest);

export const PUBLIC_SCAN_SNAPSHOT_QUERY_KEY = ["public", "scan", "snapshot"] as const;

export const fetchScannerSnapshot = async () => {
  const snapshot = await publicSignalsApi.fetchScannerSnapshot();
  for (const row of snapshot.rows) {
    requireDailyLeadLagModel(row.rs_scoring_version);
    if (!hasReadablePublicCandidateScoreModel(row)) throw new DailyLeadLagDataError("4요소 분석 자료를 준비 중입니다. 구형 점수는 대신 표시하지 않습니다.");
  }
  return snapshot;
};
export const fetchFilterMeta = publicSignalsApi.fetchFilterMeta;
export const fetchSignals = publicSignalsApi.fetchScanResults;
