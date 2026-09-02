import type { PublicFilterMeta, PublicScannerSnapshot, PublicSignalRow } from "../types/publicSignals";
import type { ApiRequestFn } from "./request";

export function createPublicSignalsApi(apiRequest: ApiRequestFn) {
  return {
    fetchScannerSnapshot() {
      return apiRequest<PublicScannerSnapshot>("/api/scan/snapshot");
    },
    fetchFilterMeta() {
      return apiRequest<PublicFilterMeta>("/api/meta/filters");
    },
    fetchBullishSignals(limit = 20) {
      return apiRequest<PublicSignalRow[]>(`/api/signals/bullish?n=${limit}`);
    },
    fetchBearishSignals(limit = 20) {
      return apiRequest<PublicSignalRow[]>(`/api/signals/bearish?n=${limit}`);
    },
    fetchBreakdownSignals(limit = 20) {
      return apiRequest<PublicSignalRow[]>(`/api/signals/breakdown?n=${limit}`);
    },
    fetchScanResults() {
      return apiRequest<PublicSignalRow[]>("/api/scan/results");
    },
    searchSignals(query: string) {
      return apiRequest<PublicSignalRow[]>(`/api/signals/search?keyword=${encodeURIComponent(query)}`);
    },
  };
}
