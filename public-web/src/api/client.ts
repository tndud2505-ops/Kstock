import type { ApiEnvelope } from "@shared/types/apiEnvelope";
import { loadStaticFallback } from "./staticFallback";

function detectLocalPreviewApiBase() {
  if (typeof window === "undefined") return "";
  const hostname = window.location.hostname;
  if (hostname === "127.0.0.1") return "http://127.0.0.1:8100";
  if (hostname === "localhost") return "http://localhost:8100";
  return "";
}

const DEFAULT_API_BASE = import.meta.env.VITE_API_BASE?.trim() || (import.meta.env.DEV ? detectLocalPreviewApiBase() : "");
const SHOULD_USE_STATIC_FIRST = !import.meta.env.DEV && !DEFAULT_API_BASE;
export const PUBLIC_API_IS_STATIC_ONLY = SHOULD_USE_STATIC_FIRST;
const FAIL_CLOSED_STATIC_ENDPOINTS = new Set(["/api/anomaly/summary"]);

function buildUrl(path: string) {
  if (!DEFAULT_API_BASE) {
    return path;
  }
  const base = DEFAULT_API_BASE.replace(/\/+$/, "");
  const suffix = path.startsWith("/") ? path : `/${path}`;
  return `${base}${suffix}`;
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  if (SHOULD_USE_STATIC_FIRST && !init?.body) {
    const fallback = await loadStaticFallback<T>(path);
    if (fallback !== null) return fallback;
    const pathname = path.split("?", 1)[0].replace(/\/+$/, "") || "/";
    if (FAIL_CLOSED_STATIC_ENDPOINTS.has(pathname)) {
      throw new Error("Verified REST snapshot is unavailable");
    }
  }

  try {
    const headers = new Headers(init?.headers);
    if (!headers.has("Accept")) {
      headers.set("Accept", "application/json");
    }
    if (init?.body && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    const response = await fetch(buildUrl(path), {
      ...init,
      headers,
    });

    let payload: ApiEnvelope<T> | T;
    try {
      payload = (await response.json()) as ApiEnvelope<T> | T;
    } catch (error) {
      const fallback = await loadStaticFallback<T>(path);
      if (fallback !== null) return fallback;
      throw error;
    }

    if (!response.ok) {
      const fallback = await loadStaticFallback<T>(path);
      if (fallback !== null) return fallback;
      const message =
        typeof payload === "object" && payload !== null && "message" in payload
          ? String((payload as { message?: string }).message || "Request failed")
          : "Request failed";
      throw new Error(message);
    }

    if (typeof payload === "object" && payload !== null && "data" in payload) {
      return (payload as ApiEnvelope<T>).data;
    }
    return payload as T;
  } catch (error) {
    const fallback = await loadStaticFallback<T>(path);
    if (fallback !== null) return fallback;
    throw error;
  }
}
