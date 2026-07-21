import type { ApiEnvelope } from "@shared/types/apiEnvelope";

const DEFAULT_API_BASE = import.meta.env.VITE_API_BASE?.trim() || "";

function buildUrl(path: string) {
  if (!DEFAULT_API_BASE) {
    return path;
  }
  const base = DEFAULT_API_BASE.replace(/\/+$/, "");
  const suffix = path.startsWith("/") ? path : `/${path}`;
  return `${base}${suffix}`;
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(buildUrl(path), {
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
}
