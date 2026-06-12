const STATIC_FALLBACK_PATHS: Record<string, string> = {
  "/api/scan/snapshot": "/data/scan-snapshot.json",
  "/api/longterm/summary": "/data/longterm-summary.json",
  "/api/longterm/taxonomy": "/data/longterm-taxonomy.json",
  "/api/longterm/theme-map": "/data/longterm-theme-map.json",
  "/api/longterm/evidence": "/data/longterm-evidence.json",
};

export function staticFallbackPath(path: string) {
  return STATIC_FALLBACK_PATHS[path] ?? "";
}

export async function fetchStaticFallback<T>(path: string): Promise<T | null> {
  const fallbackPath = staticFallbackPath(path);
  if (!fallbackPath) {
    return null;
  }

  const response = await fetch(fallbackPath, {
    headers: {
      Accept: "application/json",
    },
  });
  if (!response.ok) {
    return null;
  }
  return (await response.json()) as T;
}
