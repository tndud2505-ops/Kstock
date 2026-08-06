import type { PublicShorttermSimulationBase } from "@shared/types/publicSimulation";

type StaticManifest = {
  simulation_replay?: {
    path?: string;
    schema_version?: number;
    base_id?: string;
    membership_fingerprint?: string;
    universe_count?: number;
    snapshot_scanned_at?: string | null;
    sha256?: string;
    bytes?: number;
  };
};

const REPLAY_PATH = /^data\/simulation\/shortterm-replay-[A-Za-z0-9_-]+\.json$/;
const SHA256 = /^[0-9a-f]{64}$/;

async function fetchText(path: string): Promise<string | null> {
  try {
    const response = await fetch(path, { cache: "no-store", headers: { Accept: "application/json" } });
    if (!response.ok) return null;
    return (await response.text()).replace(/^\uFEFF/, "");
  } catch {
    return null;
  }
}

async function sha256Hex(value: string) {
  if (!globalThis.crypto?.subtle) return null;
  const digest = await globalThis.crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

function isReplayBase(value: unknown): value is PublicShorttermSimulationBase {
  if (!value || typeof value !== "object") return false;
  const base = value as Partial<PublicShorttermSimulationBase>;
  return (
    base.schema_version === 5
    && base.max_window === "1y"
    && typeof base.base_id === "string"
    && SHA256.test(base.base_id)
    && Array.isArray(base.symbol_meta)
    && Array.isArray(base.replays)
    && base.replays.every((replay) =>
      Array.isArray(replay.rows)
      && replay.rows.every((row) =>
        Object.prototype.hasOwnProperty.call(row, "rs_gap")
        && Object.prototype.hasOwnProperty.call(row, "similarity")
        && (row.rs_gap === null || (typeof row.rs_gap === "number" && Number.isFinite(row.rs_gap)))
        && (row.similarity === null || (typeof row.similarity === "number" && Number.isFinite(row.similarity)))
      )
    )
    && Array.isArray(base.anomaly_history)
    && Boolean(base.meta)
    && typeof base.meta?.simulation_filter_version === "number"
    && typeof base.meta?.universe_count === "number"
    && typeof base.meta?.membership_fingerprint === "string"
  );
}

export async function fetchStaticShorttermSimulationBase(): Promise<PublicShorttermSimulationBase | null> {
  const manifestText = await fetchText("/data/manifest.json");
  if (!manifestText) return null;
  const manifest = JSON.parse(manifestText) as StaticManifest;
  const descriptor = manifest.simulation_replay;
  const path = descriptor?.path;
  if (!path || !REPLAY_PATH.test(path) || !descriptor?.sha256 || !SHA256.test(descriptor.sha256)) return null;
  const raw = await fetchText(`/${path}`);
  if (!raw || new TextEncoder().encode(raw).byteLength !== descriptor.bytes) return null;
  if ((await sha256Hex(raw)) !== descriptor.sha256) return null;
  const base = JSON.parse(raw) as unknown;
  if (!isReplayBase(base)) return null;
  if (
    descriptor.schema_version !== base.schema_version
    || descriptor.base_id !== base.base_id
    || descriptor.snapshot_scanned_at !== base.meta.snapshot_scanned_at
    || descriptor.membership_fingerprint !== base.meta.membership_fingerprint
    || descriptor.universe_count !== base.meta.universe_count
    || base.symbol_meta.length !== base.meta.universe_count
    || base.replays.length !== base.meta.universe_count
  ) {
    return null;
  }
  return base;
}
