import { apiRequest } from "./client";
import type { AutoTradeControlResult, AutoTradeScanRefreshResult, AutoTradeSummary } from "../types/autotrade";

type AutoTradeModePayload = {
  mode: "paper" | "real";
};

type AutoTradeStartPayload = AutoTradeModePayload & {
  confirm_live?: boolean;
};

export function fetchAutoTradeSummary(limit = 8) {
  const safeLimit = Math.max(1, Math.min(50, Math.floor(limit)));
  return apiRequest<AutoTradeSummary>(`/api/autotrade/summary?limit=${safeLimit}`);
}

export function startAutoTrade(mode: "paper" | "real", options?: { confirmLive?: boolean }) {
  const payload: AutoTradeStartPayload = {
    mode,
    confirm_live: options?.confirmLive || false,
  };
  return apiRequest<AutoTradeControlResult>("/api/autotrade/start", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function refreshAutoTradeScan() {
  return apiRequest<AutoTradeScanRefreshResult>("/api/autotrade/refresh-scan", {
    method: "POST",
  });
}

export function setContextBrakeEnabled(enabled: boolean, options?: { confirmDisable?: boolean }) {
  return apiRequest<AutoTradeControlResult>("/api/autotrade/context-brake", {
    method: "POST",
    body: JSON.stringify({
      enabled,
      confirm_disable: options?.confirmDisable || false,
      source: "web_autotrade_page",
    }),
  });
}

export function stopAutoTrade() {
  return apiRequest<AutoTradeControlResult>("/api/autotrade/stop", {
    method: "POST",
  });
}

export function setAutoTradeMode(mode: "paper" | "real") {
  return apiRequest<AutoTradeControlResult>("/api/autotrade/mode", {
    method: "POST",
    body: JSON.stringify({ mode } satisfies AutoTradeModePayload),
  });
}
