export type PublicDataManifest = {
  data_as_of?: Record<string, string | null>;
};

export async function fetchPublicDataManifest(): Promise<PublicDataManifest | null> {
  try {
    const response = await fetch("/data/manifest.json", {
      cache: "no-store",
      headers: { Accept: "application/json" },
    });
    if (!response.ok) return null;
    return await response.json() as PublicDataManifest;
  } catch {
    return null;
  }
}

export function latestPublicDataTimestamp(manifest?: PublicDataManifest | null) {
  return Object.values(manifest?.data_as_of ?? {})
    .filter((value): value is string => typeof value === "string" && Number.isFinite(Date.parse(value)))
    .sort((left, right) => Date.parse(right) - Date.parse(left))[0] ?? null;
}
