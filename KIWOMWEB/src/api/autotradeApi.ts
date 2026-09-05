import { apiRequest } from "./client";
import type {
  AutoTradeAnomalyRiskWeights,
  AutoTradeControlResult,
  AutoTradeScanRefreshResult,
  AutoTradeState,
  AutoTradeSummary,
  AutoTradeScoreWeights,
} from "../types/autotrade";

type AutoTradeModePayload = {
  mode: "real";
};

type AutoTradeStartPayload = AutoTradeModePayload & {
  confirm_live?: boolean;
};

export function fetchAutoTradeSummary(limit = 8) {
  const safeLimit = Math.max(1, Math.min(50, Math.floor(limit)));
  return apiRequest<AutoTradeSummary>(`/api/autotrade/summary?limit=${safeLimit}`);
}

export function fetchAutoTradeControlState() {
  return apiRequest<AutoTradeState>("/api/autotrade/control-state");
}

export function startAutoTrade(mode: "real", options?: { confirmLive?: boolean }) {
  const payload: AutoTradeStartPayload = {
    mode,
    confirm_live: options?.confirmLive || false,
  };
  return apiRequest<AutoTradeControlResult>("/api/autotrade/start", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function refreshAutoTradeScan(options?: {
  scoreWeights?: AutoTradeScoreWeights;
  anomalyRiskWeights?: AutoTradeAnomalyRiskWeights;
  source?: string;
}) {
  return apiRequest<AutoTradeScanRefreshResult>("/api/autotrade/refresh-scan", {
    method: "POST",
    body: JSON.stringify({
      score_weights: options?.scoreWeights,
      anomaly_risk_weights: options?.anomalyRiskWeights,
      source: options?.source || "web_autotrade_page",
    }),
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
