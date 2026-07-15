import type { PublicAnomalySummary } from "../types/publicAnomaly";
import type { ApiRequestFn } from "./request";

export function createPublicAnomalyApi(apiRequest: ApiRequestFn) {
  return {
    fetchSummary() {
      return apiRequest<PublicAnomalySummary>("/api/anomaly/summary");
    },
  };
}
