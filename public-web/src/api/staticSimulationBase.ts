import type { PublicShorttermSimulationBase } from "@shared/types/publicSimulation";

type StaticSimulationReplayIdentity = {
  schema_version: 5 | 6;
  base_id: string;
  membership_fingerprint: string;
  universe_count: number;
  replay_count: number;
  snapshot_scanned_at: string | null;
};

export type StaticPagesReplayDescriptor = StaticSimulationReplayIdentity & {
  path: string;
  sha256: string;
  encoding: "identity" | "gzip";
  compressed_bytes: number;
  uncompressed_bytes: number;
};

export type StaticSingleReplaySource = StaticSimulationReplayIdentity & {
  delivery: "pages-single-v1";
  encoding: "identity" | "gzip";
  artifact_encoding: "identity" | "gzip";
  transport_decoded: boolean;
  bytes: ArrayBuffer;
  compressed_bytes: number;
  uncompressed_bytes: number;
};

export type StaticR2ReplayShardDescriptor = {
  index: number;
  symbol_count: number;
  code_fingerprint: string;
  bytes: number;
  sha256: string;
  uncompressed_bytes: number;
  uncompressed_sha256: string;
  content_type: "application/gzip";
  content_encoding: "identity";
  cache_control: "public, max-age=31536000, immutable";
  object_key: string;
};

export type StaticR2ReplayDescriptor = {
  version: "public-r2-release-v1";
  delivery: "r2-sharded-v1";
  release_id: string;
  base: {
    schema_version: 5 | 6;
    max_window: string;
    base_id: string;
    membership_fingerprint: string;
    universe_count: number;
    snapshot_scanned_at: string | null;
    meta: PublicShorttermSimulationBase["meta"];
    meta_canonical_json: string;
    meta_sha256: string;
    ordered_codes_sha256: string;
  };
  source: {
    path: string;
    bytes: number;
    sha256: string;
    encoding: "identity" | "gzip";
    uncompressed_bytes: number;
    uncompressed_sha256: string;
  };
  safety: {
    max_universe_count: number;
    max_shard_symbol_count: number;
    max_source_compressed_bytes: number;
    max_source_uncompressed_bytes: number;
    max_shard_compressed_bytes: number;
    max_shard_uncompressed_bytes: number;
  };
  shard_symbol_count: number;
  shard_count: number;
  shards: StaticR2ReplayShardDescriptor[];
};

export type StaticR2ReplaySource = StaticSimulationReplayIdentity & {
  delivery: "r2-sharded-v1";
  r2: StaticR2ReplayDescriptor;
  pages_fallback: StaticPagesReplayDescriptor;
};

export type StaticSimulationReplaySource = StaticSingleReplaySource | StaticR2ReplaySource;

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
    r2?: unknown;
  };
};

const REPLAY_PATH = /^data\/simulation\/shortterm-replay-[A-Za-z0-9_-]+\.json(?:\.gz)?$/;
const SHA256 = /^[0-9a-f]{64}$/;
const R2_OBJECT_PATH = /^releases\/([0-9a-f]{64})\/simulation\/shortterm-replay-([0-9]{4})-([0-9a-f]{16})\.json\.gz$/;
const R2_RELEASE_VERSION = "public-r2-release-v1";
const R2_DELIVERY = "r2-sharded-v1";
const R2_CACHE_CONTROL = "public, max-age=31536000, immutable";
const R2_MAX_UNIVERSE_COUNT = 1_000;
const R2_MAX_SHARD_SYMBOL_COUNT = 200;
const R2_MAX_SOURCE_COMPRESSED_BYTES = 32 * 1024 * 1024;
const R2_MAX_SOURCE_UNCOMPRESSED_BYTES = 128 * 1024 * 1024;
const R2_MAX_SHARD_COMPRESSED_BYTES = 16 * 1024 * 1024;
const R2_MAX_SHARD_UNCOMPRESSED_BYTES = 32 * 1024 * 1024;

export const STATIC_R2_REPLAY_ORIGIN = "https://data.kstockclock.com";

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

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function positiveInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value) && value > 0;
}

function canonicalJson(value: unknown): string {
  if (value === null || typeof value !== "object") return JSON.stringify(value);
  if (Array.isArray(value)) return `[${value.map((item) => canonicalJson(item)).join(",")}]`;
  const record = value as Record<string, unknown>;
  return `{${Object.keys(record)
    .sort()
    .map((key) => `${JSON.stringify(key)}:${canonicalJson(record[key])}`)
    .join(",")}}`;
}

async function sha256Text(value: string) {
  const encoded = new TextEncoder().encode(value);
  return sha256Hex(encoded.buffer.slice(encoded.byteOffset, encoded.byteOffset + encoded.byteLength));
}

function parsePagesDescriptor(descriptor: StaticManifest["simulation_replay"]): StaticPagesReplayDescriptor | null {
  const path = descriptor?.path;
  const encoding = descriptor?.encoding === "gzip" ? "gzip" : "identity";
  const snapshotScannedAt = descriptor?.snapshot_scanned_at ?? null;
  if (
    !path
    || !REPLAY_PATH.test(path)
    || !descriptor?.sha256
    || !SHA256.test(descriptor.sha256)
    || (descriptor.schema_version !== 5 && descriptor.schema_version !== 6)
    || typeof descriptor.base_id !== "string"
    || !SHA256.test(descriptor.base_id)
    || typeof descriptor.membership_fingerprint !== "string"
    || !SHA256.test(descriptor.membership_fingerprint)
    || !positiveInteger(descriptor.universe_count)
    || !positiveInteger(descriptor.replay_count)
    || descriptor.replay_count !== descriptor.universe_count
    || !positiveInteger(descriptor.bytes)
    || (snapshotScannedAt !== null && typeof snapshotScannedAt !== "string")
    || (encoding === "gzip" && !path.endsWith(".json.gz"))
    || (encoding === "identity" && path.endsWith(".gz"))
  ) return null;
  const uncompressedBytes = encoding === "gzip" ? descriptor.uncompressed_bytes : descriptor.bytes;
  if (!positiveInteger(uncompressedBytes)) return null;
  return {
    path,
    sha256: descriptor.sha256,
    schema_version: descriptor.schema_version,
    base_id: descriptor.base_id,
    membership_fingerprint: descriptor.membership_fingerprint,
    universe_count: descriptor.universe_count,
    replay_count: descriptor.replay_count,
    snapshot_scanned_at: snapshotScannedAt,
    encoding,
    compressed_bytes: descriptor.bytes,
    uncompressed_bytes: uncompressedBytes,
  };
}

async function parseR2Descriptor(
  value: unknown,
  pages: StaticPagesReplayDescriptor,
): Promise<StaticR2ReplayDescriptor | null> {
  if (!isRecord(value)) return null;
  const base = value.base;
  const source = value.source;
  const safety = value.safety;
  const shards = value.shards;
  if (!isRecord(base) || !isRecord(source) || !isRecord(safety) || !Array.isArray(shards)) return null;
  if (
    value.version !== R2_RELEASE_VERSION
    || value.delivery !== R2_DELIVERY
    || typeof value.release_id !== "string"
    || !SHA256.test(value.release_id)
    || base.schema_version !== pages.schema_version
    || base.max_window !== "1y"
    || base.base_id !== pages.base_id
    || base.membership_fingerprint !== pages.membership_fingerprint
    || base.universe_count !== pages.universe_count
    || (base.snapshot_scanned_at ?? null) !== pages.snapshot_scanned_at
    || !isRecord(base.meta)
    || typeof base.meta_canonical_json !== "string"
    || typeof base.meta_sha256 !== "string"
    || !SHA256.test(base.meta_sha256)
    || typeof base.ordered_codes_sha256 !== "string"
    || !SHA256.test(base.ordered_codes_sha256)
    || source.path !== pages.path
    || source.bytes !== pages.compressed_bytes
    || source.sha256 !== pages.sha256
    || source.encoding !== pages.encoding
    || source.uncompressed_bytes !== pages.uncompressed_bytes
    || typeof source.uncompressed_sha256 !== "string"
    || !SHA256.test(source.uncompressed_sha256)
    || !positiveInteger(value.shard_symbol_count)
    || !positiveInteger(value.shard_count)
    || value.shard_count !== shards.length
  ) return null;
  if (
    base.meta.universe_count !== base.universe_count
    || base.meta.membership_fingerprint !== base.membership_fingerprint
    || base.meta.snapshot_scanned_at !== base.snapshot_scanned_at
    || typeof base.meta.simulation_filter_version !== "number"
    || !Number.isFinite(base.meta.simulation_filter_version)
    || (base.meta.base_id !== undefined && base.meta.base_id !== base.base_id)
  ) return null;
  if ((await sha256Text(base.meta_canonical_json)) !== base.meta_sha256) return null;
  let canonicalMeta: unknown;
  try {
    canonicalMeta = JSON.parse(base.meta_canonical_json) as unknown;
  } catch {
    return null;
  }
  if (canonicalJson(canonicalMeta) !== canonicalJson(base.meta)) return null;
  const safetyLimits = {
    max_universe_count: R2_MAX_UNIVERSE_COUNT,
    max_shard_symbol_count: R2_MAX_SHARD_SYMBOL_COUNT,
    max_source_compressed_bytes: R2_MAX_SOURCE_COMPRESSED_BYTES,
    max_source_uncompressed_bytes: R2_MAX_SOURCE_UNCOMPRESSED_BYTES,
    max_shard_compressed_bytes: R2_MAX_SHARD_COMPRESSED_BYTES,
    max_shard_uncompressed_bytes: R2_MAX_SHARD_UNCOMPRESSED_BYTES,
  } as const;
  for (const [key, maximum] of Object.entries(safetyLimits)) {
    const declared = safety[key];
    if (!positiveInteger(declared) || declared > maximum) return null;
  }
  const normalizedSafety = safety as StaticR2ReplayDescriptor["safety"];
  const shardSymbolCount = value.shard_symbol_count as number;
  const shardCount = value.shard_count as number;
  if (
    pages.universe_count > normalizedSafety.max_universe_count
    || shardSymbolCount > normalizedSafety.max_shard_symbol_count
    || (
      pages.encoding === "gzip"
      ? pages.compressed_bytes > normalizedSafety.max_source_compressed_bytes
      : pages.compressed_bytes > normalizedSafety.max_source_uncompressed_bytes
    )
    || pages.uncompressed_bytes > normalizedSafety.max_source_uncompressed_bytes
    || shardCount !== Math.ceil(pages.universe_count / shardSymbolCount)
  ) return null;
  const normalizedShards: StaticR2ReplayShardDescriptor[] = [];
  let combinedSymbolCount = 0;
  for (let index = 0; index < shards.length; index += 1) {
    const row = shards[index];
    if (!isRecord(row)) return null;
    const expectedSymbolCount = Math.min(
      shardSymbolCount,
      pages.universe_count - index * shardSymbolCount,
    );
    const pathMatch = typeof row.object_key === "string" ? R2_OBJECT_PATH.exec(row.object_key) : null;
    if (
      row.index !== index
      || row.symbol_count !== expectedSymbolCount
      || typeof row.code_fingerprint !== "string"
      || !SHA256.test(row.code_fingerprint)
      || !positiveInteger(row.bytes)
      || row.bytes > normalizedSafety.max_shard_compressed_bytes
      || typeof row.sha256 !== "string"
      || !SHA256.test(row.sha256)
      || !positiveInteger(row.uncompressed_bytes)
      || row.uncompressed_bytes > normalizedSafety.max_shard_uncompressed_bytes
      || typeof row.uncompressed_sha256 !== "string"
      || !SHA256.test(row.uncompressed_sha256)
      || row.content_type !== "application/gzip"
      || row.content_encoding !== "identity"
      || row.cache_control !== R2_CACHE_CONTROL
      || !pathMatch
      || pathMatch[1] !== value.release_id
      || Number(pathMatch[2]) !== index
      || pathMatch[3] !== row.sha256.slice(0, 16)
    ) return null;
    combinedSymbolCount += row.symbol_count;
    normalizedShards.push(row as StaticR2ReplayShardDescriptor);
  }
  if (combinedSymbolCount !== pages.universe_count) return null;

  const identity = {
    version: value.version,
    delivery: value.delivery,
    schema_version: base.schema_version,
    max_window: base.max_window,
    base_id: base.base_id,
    membership_fingerprint: base.membership_fingerprint,
    universe_count: base.universe_count,
    snapshot_scanned_at: base.snapshot_scanned_at,
    meta_sha256: base.meta_sha256,
    ordered_codes_sha256: base.ordered_codes_sha256,
    source,
    safety,
    shard_symbol_count: value.shard_symbol_count,
    shards: normalizedShards.map((row) => ({
      index: row.index,
      symbol_count: row.symbol_count,
      code_fingerprint: row.code_fingerprint,
      bytes: row.bytes,
      sha256: row.sha256,
      uncompressed_bytes: row.uncompressed_bytes,
      uncompressed_sha256: row.uncompressed_sha256,
    })),
  };
  if ((await sha256Text(canonicalJson(identity))) !== value.release_id) return null;
  return value as StaticR2ReplayDescriptor;
}

export function isStaticReplayBase(value: unknown): value is PublicShorttermSimulationBase {
  if (!value || typeof value !== "object") return false;
  const base = value as Partial<PublicShorttermSimulationBase>;
  const supportedSchema = base.schema_version === 5 || base.schema_version === 6;
  const requiredV6Fields = [
    "rs_model_version",
    "candidate_rs_model_version",
    "legacy_rs_score",
    "candidate_rs_score",
    "rs_industry_key",
    "industry_momentum_score",
    "stock_leadership_score",
    "industry_return_20d",
    "industry_return_60d",
    "stock_return_20d",
    "stock_return_60d",
    "industry_breadth_20d",
    "volume_confirmation_score",
    "leader_confidence",
  ];
  return (
    supportedSchema
    && base.max_window === "1y"
    && typeof base.base_id === "string"
    && SHA256.test(base.base_id)
    && Array.isArray(base.symbol_meta)
    && base.symbol_meta.every((symbol) => (
      base.schema_version === 5
      || (typeof symbol.rs_industry_key === "string" && symbol.rs_industry_key.length > 0)
    ))
    && Array.isArray(base.replays)
    && base.replays.every((replay) =>
      Array.isArray(replay.rows)
      && replay.rows.every((row) =>
        (
          base.schema_version === 5
            ? (
              Object.prototype.hasOwnProperty.call(row, "rs_gap")
              && Object.prototype.hasOwnProperty.call(row, "similarity")
              && (row.rs_gap === null || (typeof row.rs_gap === "number" && Number.isFinite(row.rs_gap)))
              && (row.similarity === null || (typeof row.similarity === "number" && Number.isFinite(row.similarity)))
            )
            : requiredV6Fields.every((field) => Object.prototype.hasOwnProperty.call(row, field))
        )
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
  let manifest: StaticManifest;
  try {
    manifest = JSON.parse(manifestText) as StaticManifest;
  } catch {
    return null;
  }
  const descriptor = manifest.simulation_replay;
  const pages = parsePagesDescriptor(descriptor);
  if (!pages) return null;
  const r2 = await parseR2Descriptor(descriptor?.r2, pages);
  if (r2) {
    return {
      delivery: "r2-sharded-v1",
      schema_version: pages.schema_version,
      base_id: pages.base_id,
      membership_fingerprint: pages.membership_fingerprint,
      universe_count: pages.universe_count,
      replay_count: pages.replay_count,
      snapshot_scanned_at: pages.snapshot_scanned_at,
      r2,
      pages_fallback: pages,
    };
  }

  const fetched = await fetchBytes(`/${pages.path}`);
  if (!fetched) return null;
  const transportDecoded = (
    pages.encoding === "gzip"
    && fetched.contentEncoding.includes("gzip")
    && fetched.bytes.byteLength === pages.uncompressed_bytes
  );
  if (!transportDecoded) {
    if (fetched.bytes.byteLength !== pages.compressed_bytes) return null;
    if ((await sha256Hex(fetched.bytes)) !== pages.sha256) return null;
  }
  return {
    delivery: "pages-single-v1",
    schema_version: pages.schema_version,
    base_id: pages.base_id,
    membership_fingerprint: pages.membership_fingerprint,
    universe_count: pages.universe_count,
    replay_count: pages.replay_count,
    snapshot_scanned_at: pages.snapshot_scanned_at,
    encoding: transportDecoded ? "identity" : pages.encoding,
    artifact_encoding: pages.encoding,
    transport_decoded: transportDecoded,
    bytes: fetched.bytes,
    compressed_bytes: pages.compressed_bytes,
    uncompressed_bytes: pages.uncompressed_bytes,
  };
}
