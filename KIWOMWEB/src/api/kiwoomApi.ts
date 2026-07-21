import { apiRequest } from "./client";
import type { DashboardPayload, SnapshotMeta } from "../types/scan";
import type { AutoTradeState } from "../types/autotrade";

export type HealthPayload = {
  ok: boolean;
  snapshot_loaded: boolean;
  snapshot_items: number;
  snapshot_at: string | null;
  server_time: string;
};

export function fetchHealth() {
  return apiRequest<HealthPayload>("/health");
}

export function fetchDashboard(userId = "default", preview = 6) {
  return apiRequest<DashboardPayload>(`/api/dashboard?user_id=${encodeURIComponent(userId)}&preview=${preview}`);
}

export function fetchSnapshotMeta() {
  return apiRequest<SnapshotMeta>("/api/meta/snapshot");
}

export function fetchAutoTradeState() {
  return apiRequest<AutoTradeState>("/api/autotrade/status");
}
