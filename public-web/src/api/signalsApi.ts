import { createPublicSignalsApi } from "@shared/api/publicSignalsApi";
import { apiRequest } from "./client";
import { requireDailyLeadLagModel } from "@shared/utils/dailyLeadLagScore";

const publicSignalsApi = createPublicSignalsApi(apiRequest);

export const PUBLIC_SCAN_SNAPSHOT_QUERY_KEY = ["public", "scan", "snapshot"] as const;

export const fetchScannerSnapshot = async () => {
  const snapshot = await publicSignalsApi.fetchScannerSnapshot();
  for (const row of snapshot.rows) requireDailyLeadLagModel(row.rs_scoring_version);
  return snapshot;
};
export const fetchFilterMeta = publicSignalsApi.fetchFilterMeta;
export const fetchSignals = publicSignalsApi.fetchScanResults;
