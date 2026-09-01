import type { PublicFilterMeta, PublicScannerSnapshot, PublicSignalRow } from "../types/publicSignals";
import type { RsLeadLagIndustryDetail, RsLeadLagManifest } from "../types/rsLeadLag";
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
    fetchRsLeadLagManifest() {
      return apiRequest<RsLeadLagManifest>("/api/rs/analysis");
    },
    fetchRsLeadLagIndustry(industryKey: string) {
      return apiRequest<RsLeadLagIndustryDetail>(`/api/rs/analysis/${encodeURIComponent(industryKey)}`);
    },
    searchSignals(query: string) {
      return apiRequest<PublicSignalRow[]>(`/api/signals/search?keyword=${encodeURIComponent(query)}`);
    },
  };
}
