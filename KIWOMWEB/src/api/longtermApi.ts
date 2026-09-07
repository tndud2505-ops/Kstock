import type { LongTermBoard, LongTermEngineState } from "../types/longterm";
import { apiRequest } from "./client";

export function fetchLongTermBoard() {
  return apiRequest<LongTermBoard>("/api/longterm/summary");
}

export function fetchLongTermEngineState() {
  return apiRequest<LongTermEngineState>("/api/longterm/state");
}

export function startLongTermEngine() {
  return apiRequest<LongTermEngineState>("/api/longterm/start", {
    method: "POST",
    body: JSON.stringify({ force_refresh: false }),
  });
}

export function stopLongTermEngine() {
  return apiRequest<LongTermEngineState>("/api/longterm/stop", {
    method: "POST",
    body: JSON.stringify({ reason: "web_operator_stop" }),
  });
}

export function runLongTermCloseCycle() {
  return apiRequest<LongTermEngineState>("/api/longterm/run-close-cycle", {
    method: "POST",
  });
}

export function runLongTermNextSessionOrders() {
  return apiRequest<LongTermEngineState>("/api/longterm/run-next-session-orders", {
    method: "POST",
  });
}
