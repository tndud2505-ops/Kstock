import type { PublicShorttermSimulationBase, PublicSimulationQuery } from "@shared/types/publicSimulation";
import {
  isStaticReplayBase,
  STATIC_R2_REPLAY_ORIGIN,
  type StaticPagesReplayDescriptor,
  type StaticR2ReplayDescriptor,
  type StaticR2ReplayShardDescriptor,
  type StaticSimulationReplaySource,
  type StaticSingleReplaySource,
} from "../api/staticSimulationBase";
import { summarizeShorttermSimulationBase } from "./shorttermSimulationEngine";

type WorkerRequest =
  | { id: number; type: "initialize"; source: StaticSimulationReplaySource }
  | { id: number; type: "summarize"; query: PublicSimulationQuery };

let activeBase: PublicShorttermSimulationBase | null = null;
const workerScope = globalThis as unknown as {
  onmessage: ((event: MessageEvent<WorkerRequest>) => void) | null;
  postMessage: (message: unknown) => void;
};

const CODE = /^[0-9]{6}$/;
const R2_SHARD_CONTRACT = "public-r2-replay-shard-v1";

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

async function sha256Hex(value: ArrayBuffer) {
  if (!globalThis.crypto?.subtle) throw new Error("SHA-256 verification is unavailable");
  const digest = await globalThis.crypto.subtle.digest("SHA-256", value);
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

async function sha256Text(value: string) {
  const encoded = new TextEncoder().encode(value);
  return sha256Hex(encoded.buffer.slice(encoded.byteOffset, encoded.byteOffset + encoded.byteLength));
}

async function decompressGzipLimited(
  compressed: ArrayBuffer,
  expectedBytes: number,
  maximumBytes: number,
) {
  if (typeof DecompressionStream !== "function") {
    throw new Error("This browser cannot decompress the simulation replay");
  }
  const reader = new Blob([compressed])
    .stream()
    .pipeThrough(new DecompressionStream("gzip"))
    .getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    total += value.byteLength;
    if (total > expectedBytes || total > maximumBytes) {
      await reader.cancel();
      throw new Error("Simulation replay decompressed byte cap exceeded");
    }
    chunks.push(value);
  }
  if (total !== expectedBytes) {
    throw new Error("Simulation replay decompressed byte count mismatch");
  }
  const output = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    output.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return output.buffer;
}

async function decodeSingleReplaySource(source: StaticSingleReplaySource) {
  let decoded: ArrayBuffer;
  if (source.encoding === "gzip") {
    decoded = await decompressGzipLimited(
      source.bytes,
      source.uncompressed_bytes,
      source.uncompressed_bytes,
    );
  } else {
    decoded = source.bytes;
  }
  if (decoded.byteLength !== source.uncompressed_bytes) {
    throw new Error("Simulation replay decompressed byte count mismatch");
  }
  const payload = JSON.parse(new TextDecoder().decode(decoded).replace(/^\uFEFF/, "")) as unknown;
  if (!isStaticReplayBase(payload)) throw new Error("Simulation replay contract is invalid");
  if (
    payload.schema_version !== source.schema_version
    || payload.base_id !== source.base_id
    || payload.meta.membership_fingerprint !== source.membership_fingerprint
    || payload.meta.universe_count !== source.universe_count
    || payload.meta.snapshot_scanned_at !== source.snapshot_scanned_at
    || payload.symbol_meta.length !== source.universe_count
    || payload.replays.length !== source.replay_count
  ) {
    throw new Error("Simulation replay manifest metadata mismatch");
  }
  return payload;
}

async function fetchPagesFallback(descriptor: StaticPagesReplayDescriptor) {
  const response = await fetch(`/${descriptor.path}`, { cache: "no-store" });
  if (!response.ok) throw new Error("Pages simulation replay request failed");
  const bytes = await response.arrayBuffer();
  const contentEncoding = response.headers.get("content-encoding")?.toLowerCase() ?? "";
  const transportDecoded = (
    descriptor.encoding === "gzip"
    && contentEncoding.includes("gzip")
    && bytes.byteLength === descriptor.uncompressed_bytes
  );
  if (!transportDecoded) {
    if (bytes.byteLength !== descriptor.compressed_bytes) {
      throw new Error("Pages simulation replay byte count mismatch");
    }
    if ((await sha256Hex(bytes)) !== descriptor.sha256) {
      throw new Error("Pages simulation replay SHA-256 mismatch");
    }
  }
  return decodeSingleReplaySource({
    delivery: "pages-single-v1",
    schema_version: descriptor.schema_version,
    base_id: descriptor.base_id,
    membership_fingerprint: descriptor.membership_fingerprint,
    universe_count: descriptor.universe_count,
    replay_count: descriptor.replay_count,
    snapshot_scanned_at: descriptor.snapshot_scanned_at,
    encoding: transportDecoded ? "identity" : descriptor.encoding,
    artifact_encoding: descriptor.encoding,
    transport_decoded: transportDecoded,
    bytes,
    compressed_bytes: descriptor.compressed_bytes,
    uncompressed_bytes: descriptor.uncompressed_bytes,
  });
}

function sectionCodes(value: unknown) {
  if (!Array.isArray(value) || !value.every(isRecord)) return null;
  const codes = value.map((item) => item.code);
  return codes.every((code) => typeof code === "string" && CODE.test(code))
    ? codes as string[]
    : null;
}

async function validateShardPayload(
  payload: unknown,
  release: StaticR2ReplayDescriptor,
  descriptor: StaticR2ReplayShardDescriptor,
) {
  if (!isRecord(payload)) throw new Error("R2 simulation shard contract is invalid");
  const codes = Array.isArray(payload.codes) && payload.codes.every(
    (code) => typeof code === "string" && CODE.test(code),
  ) ? payload.codes as string[] : null;
  const symbolCodes = sectionCodes(payload.symbol_meta);
  const replayCodes = sectionCodes(payload.replays);
  const anomalyCodes = sectionCodes(payload.anomaly_history);
  if (
    payload.contract_version !== R2_SHARD_CONTRACT
    || payload.source_schema_version !== release.base.schema_version
    || payload.max_window !== release.base.max_window
    || payload.base_id !== release.base.base_id
    || payload.membership_fingerprint !== release.base.membership_fingerprint
    || payload.universe_count !== release.base.universe_count
    || (payload.snapshot_scanned_at ?? null) !== release.base.snapshot_scanned_at
    || payload.shard_index !== descriptor.index
    || payload.shard_count !== release.shard_count
    || !codes
    || codes.length !== descriptor.symbol_count
    || new Set(codes).size !== codes.length
    || !symbolCodes
    || !replayCodes
    || !anomalyCodes
    || symbolCodes.join("\n") !== codes.join("\n")
    || replayCodes.join("\n") !== codes.join("\n")
    || new Set(anomalyCodes).size !== anomalyCodes.length
    || anomalyCodes.some((code) => !codes.includes(code))
    || anomalyCodes.join("\n") !== codes.filter((code) => anomalyCodes.includes(code)).join("\n")
    || (await sha256Text([...codes].sort().join("\n"))) !== descriptor.code_fingerprint
  ) {
    throw new Error("R2 simulation shard metadata mismatch");
  }
  return {
    codes,
    symbolMeta: payload.symbol_meta as PublicShorttermSimulationBase["symbol_meta"],
    replays: payload.replays as PublicShorttermSimulationBase["replays"],
    anomalyHistory: payload.anomaly_history as NonNullable<PublicShorttermSimulationBase["anomaly_history"]>,
  };
}

async function fetchR2Shard(
  release: StaticR2ReplayDescriptor,
  descriptor: StaticR2ReplayShardDescriptor,
) {
  const response = await fetch(`${STATIC_R2_REPLAY_ORIGIN}/${descriptor.object_key}`, {
    cache: "force-cache",
    credentials: "omit",
    mode: "cors",
  });
  if (!response.ok) throw new Error("R2 simulation shard request failed");
  const compressed = await response.arrayBuffer();
  if (compressed.byteLength !== descriptor.bytes) {
    throw new Error("R2 simulation shard compressed byte count mismatch");
  }
  if ((await sha256Hex(compressed)) !== descriptor.sha256) {
    throw new Error("R2 simulation shard compressed SHA-256 mismatch");
  }
  const decoded = await decompressGzipLimited(
    compressed,
    descriptor.uncompressed_bytes,
    release.safety.max_shard_uncompressed_bytes,
  );
  if ((await sha256Hex(decoded)) !== descriptor.uncompressed_sha256) {
    throw new Error("R2 simulation shard uncompressed SHA-256 mismatch");
  }
  let payload: unknown;
  try {
    payload = JSON.parse(new TextDecoder().decode(decoded).replace(/^\uFEFF/, "")) as unknown;
  } catch {
    throw new Error("R2 simulation shard JSON is invalid");
  }
  return validateShardPayload(payload, release, descriptor);
}

async function decodeR2ReplaySource(source: Extract<StaticSimulationReplaySource, { delivery: "r2-sharded-v1" }>) {
  const symbolMeta: PublicShorttermSimulationBase["symbol_meta"] = [];
  const replays: PublicShorttermSimulationBase["replays"] = [];
  const anomalyHistory: NonNullable<PublicShorttermSimulationBase["anomaly_history"]> = [];
  const combinedCodes: string[] = [];
  for (const descriptor of source.r2.shards) {
    const shard = await fetchR2Shard(source.r2, descriptor);
    combinedCodes.push(...shard.codes);
    symbolMeta.push(...shard.symbolMeta);
    replays.push(...shard.replays);
    anomalyHistory.push(...shard.anomalyHistory);
  }
  if (
    combinedCodes.length !== source.universe_count
    || new Set(combinedCodes).size !== source.universe_count
    || (await sha256Text([...combinedCodes].sort().join("\n"))) !== source.membership_fingerprint
    || (await sha256Text(combinedCodes.join("\n"))) !== source.r2.base.ordered_codes_sha256
  ) {
    throw new Error("R2 simulation replay combined universe mismatch");
  }
  const payload: PublicShorttermSimulationBase = {
    schema_version: source.r2.base.schema_version,
    max_window: source.r2.base.max_window,
    base_id: source.r2.base.base_id,
    symbol_meta: symbolMeta,
    replays,
    anomaly_history: anomalyHistory,
    meta: source.r2.base.meta,
  };
  if (!isStaticReplayBase(payload)) throw new Error("R2 simulation replay contract is invalid");
  if (
    payload.schema_version !== source.schema_version
    || payload.base_id !== source.base_id
    || payload.meta.membership_fingerprint !== source.membership_fingerprint
    || payload.meta.universe_count !== source.universe_count
    || payload.meta.snapshot_scanned_at !== source.snapshot_scanned_at
    || payload.symbol_meta.length !== source.universe_count
    || payload.replays.length !== source.replay_count
  ) {
    throw new Error("R2 simulation replay manifest metadata mismatch");
  }
  return payload;
}

export async function decodeReplaySource(source: StaticSimulationReplaySource) {
  if (source.delivery === "pages-single-v1") return decodeSingleReplaySource(source);
  try {
    return await decodeR2ReplaySource(source);
  } catch {
    return fetchPagesFallback(source.pages_fallback);
  }
}

workerScope.onmessage = (event) => {
  const request = event.data;
  if (request.type === "initialize") {
    void decodeReplaySource(request.source)
      .then((base) => {
        activeBase = base;
        workerScope.postMessage({
          id: request.id,
          ok: true,
          type: "initialized",
          baseId: base.base_id,
          replayCount: base.replays.length,
          symbolCount: base.symbol_meta.length,
          universeCount: base.meta.universe_count,
        });
      })
      .catch((error) => {
        activeBase = null;
        workerScope.postMessage({
          id: request.id,
          ok: false,
          type: "initialized",
          message: error instanceof Error ? error.message : "Simulation replay failed",
        });
      });
    return;
  }
  try {
    if (!activeBase) throw new Error("Simulation replay data is not initialized");
    workerScope.postMessage({
      id: request.id,
      ok: true,
      type: "summary",
      summary: summarizeShorttermSimulationBase(activeBase, request.query),
    });
  } catch (error) {
    workerScope.postMessage({
      id: request.id,
      ok: false,
      message: error instanceof Error ? error.message : "Simulation replay failed",
    });
  }
};
