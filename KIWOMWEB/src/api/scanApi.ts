import { apiRequest } from "./client";
import type { FilterMeta, SignalRow, WatchlistPayload, WatchlistSignalsPayload } from "../types/scan";

export function fetchFilterMeta() {
  return apiRequest<FilterMeta>("/api/meta/filters");
}

export function fetchBullish(limit = 20) {
  return apiRequest<SignalRow[]>(`/api/signals/bullish?n=${limit}`);
}

export function fetchBearish(limit = 20) {
  return apiRequest<SignalRow[]>(`/api/signals/bearish?n=${limit}`);
}

export function fetchBreakdown(limit = 20) {
  return apiRequest<SignalRow[]>(`/api/signals/breakdown?n=${limit}`);
}

export function fetchAllSignals() {
  return apiRequest<SignalRow[]>("/api/scan/results");
}

export function searchSignals(query: string) {
  return apiRequest<SignalRow[]>(`/api/scan/results?keyword=${encodeURIComponent(query)}`);
}

export function fetchWatchlist(userId = "default") {
  return apiRequest<WatchlistPayload>(`/api/watchlist/${encodeURIComponent(userId)}`);
}

export function fetchWatchlistSignals(userId = "default") {
  return apiRequest<WatchlistSignalsPayload>(`/api/watchlist/${encodeURIComponent(userId)}/signals`);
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
