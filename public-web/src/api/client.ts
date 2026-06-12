import type { ApiEnvelope } from "@shared/types/apiEnvelope";
import { fetchStaticFallback } from "./staticFallback";

const DEFAULT_API_BASE = import.meta.env.VITE_API_BASE?.trim() || "";
const STATIC_FALLBACK_ENABLED = import.meta.env.VITE_STATIC_FALLBACK_ENABLED !== "0";
const API_TIMEOUT_MS = Number(import.meta.env.VITE_API_TIMEOUT_MS || 4500);

function buildUrl(path: string) {
  if (!DEFAULT_API_BASE) {
    return path;
  }
  const base = DEFAULT_API_BASE.replace(/\/+$/, "");
  const suffix = path.startsWith("/") ? path : `/${path}`;
  return `${base}${suffix}`;
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), API_TIMEOUT_MS);
  try {
    const response = await fetch(buildUrl(path), {
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
      ...init,
      signal: init?.signal ?? controller.signal,
    });
    window.clearTimeout(timeoutId);

    const payload = (await response.json()) as ApiEnvelope<T> | T;
    if (!response.ok) {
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
    window.clearTimeout(timeoutId);
    if (!STATIC_FALLBACK_ENABLED || init?.method) {
      throw error;
    }
    const fallback = await fetchStaticFallback<T>(path);
    if (fallback !== null) {
      return fallback;
    }
    throw error;
  }
}
