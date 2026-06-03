import { apiRequest } from "./client";
import type { StockAiIntelPayload, StockChartPayload, StockDetail, StockEventsPayload } from "../types/chart";

export function fetchStockDetail(code: string) {
  return apiRequest<StockDetail>(`/api/stocks/${encodeURIComponent(code)}`);
}

export function fetchStockChart(code: string, period = 60) {
  return apiRequest<StockChartPayload>(`/api/stocks/${encodeURIComponent(code)}/chart?period=${period}`);
}

export function fetchStockEvents(code: string) {
  return apiRequest<StockEventsPayload>(`/api/stocks/${encodeURIComponent(code)}/events`);
}

export function fetchStockAiIntel(code: string) {
  return apiRequest<StockAiIntelPayload>(`/api/stocks/${encodeURIComponent(code)}/intel`);
}
