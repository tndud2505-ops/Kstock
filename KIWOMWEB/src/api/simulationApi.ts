import { createPublicSimulationApi } from "@shared/api/publicSimulationApi";
import type { ApiRequestFn } from "@shared/api/request";
import type { ApiEnvelope } from "@shared/types/apiEnvelope";
import { apiRequest } from "./client";

function detectLocalPublicApiBase() {
  if (typeof window === "undefined") return "";
  const hostname = window.location.hostname;
  if (hostname === "127.0.0.1") return "http://127.0.0.1:8100";
  if (hostname === "localhost") return "http://localhost:8100";
  return "";
}

const PUBLIC_API_BASE = import.meta.env.VITE_PUBLIC_API_BASE?.trim() || detectLocalPublicApiBase();

function buildPublicUrl(path: string) {
  if (!PUBLIC_API_BASE) {
    return "";
  }
  const base = PUBLIC_API_BASE.replace(/\/+$/, "");
  const suffix = path.startsWith("/") ? path : `/${path}`;
  return `${base}${suffix}`;
}

const publicSafeSimulationRequest: ApiRequestFn = async <T>(path: string, init?: RequestInit) => {
  const target = buildPublicUrl(path);
  if (!target) {
    return apiRequest<T>(path, init);
  }

  const response = await fetch(target, {
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  const payload = (await response.json()) as ApiEnvelope<T> | T;
  if (!response.ok) {
    const message =
      typeof payload === "object" && payload !== null && "message" in payload
        ? String((payload as { message?: string }).message || "요청을 처리하지 못했습니다.")
        : "요청을 처리하지 못했습니다.";
    throw new Error(message);
  }

  if (typeof payload === "object" && payload !== null && "data" in payload) {
    return (payload as ApiEnvelope<T>).data;
  }
  return payload as T;
};

const publicSimulationApi = createPublicSimulationApi(publicSafeSimulationRequest);
const operatorSimulationApi = createPublicSimulationApi(apiRequest);

export const fetchShorttermSimulationSummary = publicSimulationApi.fetchShorttermSimulationSummary;
export const fetchOperatorShorttermSimulationSummary = operatorSimulationApi.fetchShorttermSimulationSummary;
