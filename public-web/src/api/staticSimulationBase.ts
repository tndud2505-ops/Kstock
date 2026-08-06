import type { PublicShorttermSimulationBase } from "@shared/types/publicSimulation";

export type StaticSimulationReplaySource = {
  schema_version: number;
  base_id: string;
  membership_fingerprint: string;
  universe_count: number;
  replay_count: number;
  snapshot_scanned_at: string | null;
  encoding: "identity" | "gzip";
  artifact_encoding: "identity" | "gzip";
  transport_decoded: boolean;
  bytes: ArrayBuffer;
  compressed_bytes: number;
  uncompressed_bytes: number;
};

type StaticManifest = {
  simulation_replay?: {
    path?: string;
    schema_version?: number;
    base_id?: string;
    membership_fingerprint?: string;
    universe_count?: number;
    replay_count?: number;
    snapshot_scanned_at?: string | null;
    sha256?: string;
    bytes?: number;
    encoding?: string;
    uncompressed_bytes?: number;
  };
};

const REPLAY_PATH = /^data\/simulation\/shortterm-replay-[A-Za-z0-9_-]+\.json(?:\.gz)?$/;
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

async function fetchBytes(path: string): Promise<{ bytes: ArrayBuffer; contentEncoding: string } | null> {
  try {
    const response = await fetch(path, { cache: "no-store" });
    if (!response.ok) return null;
    return {
      bytes: await response.arrayBuffer(),
      contentEncoding: response.headers.get("content-encoding")?.toLowerCase() ?? "",
    };
  } catch {
    return null;
  }
}

async function sha256Hex(value: ArrayBuffer) {
  if (!globalThis.crypto?.subtle) return null;
  const digest = await globalThis.crypto.subtle.digest("SHA-256", value);
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

export function isStaticReplayBase(value: unknown): value is PublicShorttermSimulationBase {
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

export async function fetchStaticShorttermSimulationBase(): Promise<StaticSimulationReplaySource | null> {
  const manifestText = await fetchText("/data/manifest.json");
  if (!manifestText) return null;
  const manifest = JSON.parse(manifestText) as StaticManifest;
  const descriptor = manifest.simulation_replay;
  const path = descriptor?.path;
  const encoding = descriptor?.encoding === "gzip" ? "gzip" : "identity";
  if (
    !path
    || !REPLAY_PATH.test(path)
    || !descriptor?.sha256
    || !SHA256.test(descriptor.sha256)
    || descriptor.schema_version !== 5
    || typeof descriptor.base_id !== "string"
    || !SHA256.test(descriptor.base_id)
    || typeof descriptor.membership_fingerprint !== "string"
    || !SHA256.test(descriptor.membership_fingerprint)
    || typeof descriptor.universe_count !== "number"
    || descriptor.universe_count <= 0
    || typeof descriptor.replay_count !== "number"
    || descriptor.replay_count !== descriptor.universe_count
    || typeof descriptor.bytes !== "number"
    || descriptor.bytes <= 0
    || (encoding === "gzip" && !path.endsWith(".json.gz"))
    || (encoding === "identity" && path.endsWith(".gz"))
  ) return null;
  const fetched = await fetchBytes(`/${path}`);
  if (!fetched) return null;
  const uncompressedBytes = encoding === "gzip" ? descriptor.uncompressed_bytes : descriptor.bytes;
  if (typeof uncompressedBytes !== "number" || uncompressedBytes <= 0) return null;
  const transportDecoded = (
    encoding === "gzip"
    && fetched.contentEncoding.includes("gzip")
    && fetched.bytes.byteLength === uncompressedBytes
  );
  if (!transportDecoded) {
    if (fetched.bytes.byteLength !== descriptor.bytes) return null;
    if ((await sha256Hex(fetched.bytes)) !== descriptor.sha256) return null;
  }
  return {
    schema_version: descriptor.schema_version,
    base_id: descriptor.base_id,
    membership_fingerprint: descriptor.membership_fingerprint,
    universe_count: descriptor.universe_count,
    replay_count: descriptor.replay_count,
    snapshot_scanned_at: descriptor.snapshot_scanned_at ?? null,
    encoding: transportDecoded ? "identity" : encoding,
    artifact_encoding: encoding,
    transport_decoded: transportDecoded,
    bytes: fetched.bytes,
    compressed_bytes: descriptor.bytes,
    uncompressed_bytes: uncompressedBytes,
  };
}
