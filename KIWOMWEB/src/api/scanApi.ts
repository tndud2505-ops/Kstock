import { apiRequest } from "./client";
import { createPublicSignalsApi } from "@shared/api/publicSignalsApi";
import type { FilterMeta, SignalRow, WatchlistIssuesPayload, WatchlistPayload, WatchlistSignalsPayload } from "../types/scan";

const publicSignalsApi = createPublicSignalsApi(apiRequest);

export const fetchFilterMeta = publicSignalsApi.fetchFilterMeta as () => Promise<FilterMeta>;
export const fetchBullish = publicSignalsApi.fetchBullishSignals as (limit?: number) => Promise<SignalRow[]>;
export const fetchBearish = publicSignalsApi.fetchBearishSignals as (limit?: number) => Promise<SignalRow[]>;
export const fetchBreakdown = publicSignalsApi.fetchBreakdownSignals as (limit?: number) => Promise<SignalRow[]>;
export const fetchAllSignals = publicSignalsApi.fetchScanResults as () => Promise<SignalRow[]>;
export const fetchRsLeadLagManifest = publicSignalsApi.fetchRsLeadLagManifest;
export const fetchRsLeadLagIndustry = publicSignalsApi.fetchRsLeadLagIndustry;
export const searchSignals = publicSignalsApi.searchSignals as (query: string) => Promise<SignalRow[]>;

export function fetchWatchlist(userId = "default") {
  return apiRequest<WatchlistPayload>(`/api/watchlist/${encodeURIComponent(userId)}`);
}

export function fetchWatchlistSignals(userId = "default") {
  return apiRequest<WatchlistSignalsPayload>(`/api/watchlist/${encodeURIComponent(userId)}/signals`);
}

export function fetchWatchlistIssues(userId = "default") {
  return apiRequest<WatchlistIssuesPayload>(`/api/watchlist/${encodeURIComponent(userId)}/issues`);
}

export function addWatchlistItem(userId: string, code: string, name: string) {
  return apiRequest<{ code: string; name: string; message: string }>(`/api/watchlist/${encodeURIComponent(userId)}`, {
    method: "POST",
    body: JSON.stringify({ code, name }),
  });
}

export function removeWatchlistItem(userId: string, code: string) {
  return apiRequest<{ ok: boolean; code: string; message: string }>(
    `/api/watchlist/${encodeURIComponent(userId)}/${encodeURIComponent(code)}`,
    { method: "DELETE" },
  );
}
