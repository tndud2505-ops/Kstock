import type { PublicShorttermSimulationBase } from "@shared/types/publicSimulation";

type StaticManifest = {
  simulation_replay?: {
    path?: string;
    schema_version?: number;
    snapshot_scanned_at?: string | null;
  };
};

const REPLAY_PATH = /^data\/simulation\/shortterm-replay-[A-Za-z0-9_-]+\.json$/;

async function fetchJson<T>(path: string): Promise<T | null> {
  try {
    const response = await fetch(path, { cache: "no-store", headers: { Accept: "application/json" } });
    if (!response.ok) return null;
    return JSON.parse((await response.text()).replace(/^\uFEFF/, "")) as T;
  } catch {
    return null;
  }
}

function isReplayBase(value: unknown): value is PublicShorttermSimulationBase {
  if (!value || typeof value !== "object") return false;
  const base = value as Partial<PublicShorttermSimulationBase>;
  return (
    base.schema_version === 2 &&
    base.max_window === "1y" &&
    Array.isArray(base.symbol_meta) &&
    Array.isArray(base.replays) &&
    Boolean(base.meta) &&
    typeof base.meta?.simulation_filter_version === "number" &&
    typeof base.meta?.included_bullish_count === "number"
  );
}

export async function fetchStaticShorttermSimulationBase(): Promise<PublicShorttermSimulationBase | null> {
  const manifest = await fetchJson<StaticManifest>("/data/manifest.json");
  const path = manifest?.simulation_replay?.path;
  if (!path || !REPLAY_PATH.test(path)) return null;
  const base = await fetchJson<unknown>(`/${path}`);
  if (!isReplayBase(base)) return null;
  if (
    manifest.simulation_replay?.schema_version !== base.schema_version ||
    manifest.simulation_replay?.snapshot_scanned_at !== base.meta.snapshot_scanned_at
  ) {
    return null;
  }
  return base;
}
