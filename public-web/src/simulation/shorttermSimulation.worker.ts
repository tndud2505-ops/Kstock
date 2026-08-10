import type { PublicShorttermSimulationBase, PublicSimulationQuery } from "@shared/types/publicSimulation";
import {
  isStaticReplayBase,
  STATIC_R2_REPLAY_ORIGIN,
  type StaticPagesReplayDescriptor,
  type StaticR2ReplayDescriptor,
  type StaticR2ReplayShardDescriptor,
  type StaticR2SessionObjectDescriptor,
  type StaticR2SessionReplayDescriptor,
  type StaticR2SessionReplaySource,
  type StaticSimulationReplaySource,
  type StaticSingleReplaySource,
} from "../api/staticSimulationBase";
import { summarizeShorttermSimulationBase } from "./shorttermSimulationEngine";
import {
  StreamingSimulationCancelledError,
  summarizeShorttermSimulationStream,
  type CanonicalSimulationRowBlock,
  type CanonicalSimulationStreamMetadata,
  type ShorttermSimulationBlockProvider,
} from "./shorttermSimulationStreamingEngine.js";

type WorkerRequest =
  | { id: number; type: "initialize"; source: StaticSimulationReplaySource }
  | { id: number; type: "summarize"; query: PublicSimulationQuery }
  | {
      id: number;
      type: "initialize-preview";
      source: {
        identity: string;
        runtimeConnected: false;
        metadata: CanonicalSimulationStreamMetadata;
      };
      blockPort: MessagePort;
    }
  | { id: number; type: "summarize-preview"; query: PublicSimulationQuery };

let activeBase: PublicShorttermSimulationBase | null = null;
let activeSessionSource: StaticR2SessionReplaySource | null = null;
let latestSummaryRequestId = 0;
const workerScope = globalThis as unknown as {
  onmessage: ((event: MessageEvent<WorkerRequest>) => void) | null;
  postMessage: (message: unknown) => void;
};

const CODE = /^[0-9]{6}$/;
const R2_SHARD_CONTRACT = "public-r2-replay-shard-v1";
const R2_SESSION_METADATA_CONTRACT = "public-r2-replay-metadata-v2";
const R2_SESSION_BLOCK_CONTRACT = "public-r2-replay-session-block-v2";
const WINDOW_BARS: Record<string, number> = { "1m": 21, "3m": 63, "6m": 126, "1y": 252 };
const MAX_SESSION_BLOCK_CACHE = 3;

let pagesFallbackCache: {
  key: string;
  value: Promise<PublicShorttermSimulationBase>;
} | null = null;
let disabledSessionReleaseId = "";

type PreviewBlockResponse = {
  requestId?: unknown;
  ok?: unknown;
  block?: unknown;
  message?: unknown;
};

type RemotePreviewProvider = ShorttermSimulationBlockProvider & {
  dispose: () => void;
};

type PreviewSummaryRequest = Extract<WorkerRequest, { type: "summarize-preview" }>;

type PreviewSummaryJob = {
  request: PreviewSummaryRequest;
  provider: ShorttermSimulationBlockProvider;
  sourceGeneration: number;
  cancelled: boolean;
};

let activePreviewSource: {
  identity: string;
  generation: number;
  provider: RemotePreviewProvider;
} | null = null;
let previewSourceGeneration = 0;
let activePreviewJob: PreviewSummaryJob | null = null;
let queuedPreviewRequest: PreviewSummaryRequest | null = null;

function postPreviewSuperseded(id: number) {
  workerScope.postMessage({ id, ok: false, type: "superseded", superseded: true });
}

function createRemotePreviewProvider(
  metadata: CanonicalSimulationStreamMetadata,
  port: MessagePort,
): RemotePreviewProvider {
  let nextRequestId = 1;
  let disposed = false;
  const pending = new Map<number, {
    resolve: (block: CanonicalSimulationRowBlock) => void;
    reject: (error: Error) => void;
  }>();
  port.onmessage = (event: MessageEvent<PreviewBlockResponse>) => {
    const requestId = event.data?.requestId;
    if (typeof requestId !== "number") return;
    const request = pending.get(requestId);
    if (!request) return;
    pending.delete(requestId);
    if (event.data.ok === true) {
      request.resolve(event.data.block as CanonicalSimulationRowBlock);
    } else {
      request.reject(new Error(
        typeof event.data.message === "string"
          ? event.data.message
          : "Feature-tape preview block request failed",
      ));
    }
  };
  port.start();
  return {
    metadata,
    readBlock(index) {
      if (disposed) return Promise.reject(new StreamingSimulationCancelledError());
      const requestId = nextRequestId++;
      return new Promise<CanonicalSimulationRowBlock>((resolve, reject) => {
        pending.set(requestId, { resolve, reject });
        port.postMessage({ type: "read-block", requestId, index });
      });
    },
    dispose() {
      if (disposed) return;
      disposed = true;
      port.close();
      for (const request of pending.values()) {
        request.reject(new StreamingSimulationCancelledError());
      }
      pending.clear();
    },
  };
}

function nextWorkerTurn() {
  return new Promise<void>((resolve) => setTimeout(resolve, 0));
}

function startPreviewSummary(request: PreviewSummaryRequest) {
  const source = activePreviewSource;
  if (!source) {
    workerScope.postMessage({
      id: request.id,
      ok: false,
      type: "summary-preview",
      message: "Feature-tape preview is not initialized",
    });
    return;
  }
  const job: PreviewSummaryJob = {
    request,
    provider: source.provider,
    sourceGeneration: source.generation,
    cancelled: false,
  };
  activePreviewJob = job;
  void summarizeShorttermSimulationStream(job.provider, request.query, {
    isCancelled: () => (
      job.cancelled
      || job.sourceGeneration !== previewSourceGeneration
      || activePreviewSource?.provider !== job.provider
    ),
    yieldControl: nextWorkerTurn,
  }).then((summary) => {
    if (
      job.cancelled
      || job.sourceGeneration !== previewSourceGeneration
      || activePreviewSource?.provider !== job.provider
      || activePreviewJob !== job
    ) throw new StreamingSimulationCancelledError();
    workerScope.postMessage({
      id: request.id,
      ok: true,
      type: "summary-preview",
      summary,
    });
  }).catch((error) => {
    if (
      error instanceof StreamingSimulationCancelledError
      || job.cancelled
      || job.sourceGeneration !== previewSourceGeneration
      || activePreviewSource?.provider !== job.provider
    ) {
      postPreviewSuperseded(request.id);
      return;
    }
    workerScope.postMessage({
      id: request.id,
      ok: false,
      type: "summary-preview",
      message: error instanceof Error
        ? error.message
        : "Feature-tape preview simulation failed",
    });
  }).finally(() => {
    if (activePreviewJob !== job) return;
    activePreviewJob = null;
    const queued = queuedPreviewRequest;
    queuedPreviewRequest = null;
    if (queued) startPreviewSummary(queued);
  });
}

function enqueuePreviewSummary(request: PreviewSummaryRequest) {
  if (!activePreviewJob) {
    startPreviewSummary(request);
    return;
  }
  activePreviewJob.cancelled = true;
  if (queuedPreviewRequest) postPreviewSuperseded(queuedPreviewRequest.id);
  queuedPreviewRequest = request;
}

function initializePreviewSource(
  request: Extract<WorkerRequest, { type: "initialize-preview" }>,
) {
  if (!request.source.identity || request.source.runtimeConnected !== false) {
    request.blockPort.close();
    workerScope.postMessage({
      id: request.id,
      ok: false,
      type: "initialized-preview",
      message: "Feature-tape preview source is not pinned and runtime-disconnected",
    });
    return;
  }
  previewSourceGeneration += 1;
  if (activePreviewJob) activePreviewJob.cancelled = true;
  if (queuedPreviewRequest) {
    postPreviewSuperseded(queuedPreviewRequest.id);
    queuedPreviewRequest = null;
  }
  activePreviewSource?.provider.dispose();
  const provider = createRemotePreviewProvider(request.source.metadata, request.blockPort);
  activePreviewSource = {
    identity: request.source.identity,
    generation: previewSourceGeneration,
    provider,
  };
  workerScope.postMessage({
    id: request.id,
    ok: true,
    type: "initialized-preview",
    identity: request.source.identity,
    baseId: provider.metadata.base_id,
    symbolCount: provider.metadata.symbol_meta.length,
    sessionCount: provider.metadata.sessions.length,
  });
}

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

async function fetchPagesFallbackUncached(descriptor: StaticPagesReplayDescriptor) {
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

function fetchPagesFallback(descriptor: StaticPagesReplayDescriptor) {
  const key = [descriptor.base_id, descriptor.sha256, descriptor.compressed_bytes].join(":");
  if (pagesFallbackCache?.key === key) return pagesFallbackCache.value;
  const value = fetchPagesFallbackUncached(descriptor).catch((error) => {
    if (pagesFallbackCache?.key === key) pagesFallbackCache = null;
    throw error;
  });
  pagesFallbackCache = { key, value };
  return value;
}

function sectionCodes(value: unknown) {
  if (!Array.isArray(value) || !value.every(isRecord)) return null;
  const codes = value.map((item) => item.code);
  return codes.every((code) => typeof code === "string" && CODE.test(code))
    ? codes as string[]
    : null;
}

function sectionRowsHaveOrderedUniqueDates(value: unknown, sessions: Set<string>) {
  if (!Array.isArray(value)) return false;
  return value.every((item) => {
    if (!isRecord(item) || !Array.isArray(item.rows)) return false;
    let previous = "";
    return item.rows.every((row) => {
      if (!isRecord(row)) return false;
      const session = typeof row.date === "string" ? row.date : "";
      if (!sessions.has(session) || session <= previous) return false;
      previous = session;
      return true;
    });
  });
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

type SessionMetadataPayload = {
  codes: string[];
  symbolMeta: PublicShorttermSimulationBase["symbol_meta"];
  sessions: string[];
};

type SessionBlockPayload = {
  sessions: string[];
  replays: PublicShorttermSimulationBase["replays"];
  anomalyHistory: NonNullable<PublicShorttermSimulationBase["anomaly_history"]>;
};

let sessionCache: {
  releaseId: string;
  metadata: Promise<SessionMetadataPayload>;
  blocks: Map<number, Promise<SessionBlockPayload>>;
} | null = null;

async function fetchR2SessionJson(
  release: StaticR2SessionReplayDescriptor,
  descriptor: StaticR2SessionObjectDescriptor,
) {
  const response = await fetch(`${STATIC_R2_REPLAY_ORIGIN}/${descriptor.object_key}`, {
    cache: "force-cache",
    credentials: "omit",
    mode: "cors",
  });
  if (!response.ok) throw new Error("R2 simulation session object request failed");
  const compressed = await response.arrayBuffer();
  if (compressed.byteLength !== descriptor.bytes) {
    throw new Error("R2 simulation session object byte count mismatch");
  }
  if ((await sha256Hex(compressed)) !== descriptor.sha256) {
    throw new Error("R2 simulation session object SHA-256 mismatch");
  }
  const decoded = await decompressGzipLimited(
    compressed,
    descriptor.uncompressed_bytes,
    release.safety.max_shard_uncompressed_bytes,
  );
  if ((await sha256Hex(decoded)) !== descriptor.uncompressed_sha256) {
    throw new Error("R2 simulation session object uncompressed SHA-256 mismatch");
  }
  try {
    return JSON.parse(new TextDecoder().decode(decoded).replace(/^\uFEFF/, "")) as unknown;
  } catch {
    throw new Error("R2 simulation session object JSON is invalid");
  }
}

async function loadSessionMetadata(
  release: StaticR2SessionReplayDescriptor,
): Promise<SessionMetadataPayload> {
  const payload = await fetchR2SessionJson(release, release.metadata);
  if (!isRecord(payload)) throw new Error("R2 simulation metadata contract is invalid");
  const codes = Array.isArray(payload.codes) && payload.codes.every(
    (code) => typeof code === "string" && CODE.test(code),
  ) ? payload.codes as string[] : null;
  const symbolCodes = sectionCodes(payload.symbol_meta);
  const sessions = Array.isArray(payload.available_sessions) && payload.available_sessions.every(
    (session) => typeof session === "string" && /^\d{8}$/.test(session),
  ) ? payload.available_sessions as string[] : null;
  if (
    payload.contract_version !== R2_SESSION_METADATA_CONTRACT
    || payload.source_schema_version !== release.base.schema_version
    || payload.max_window !== release.base.max_window
    || payload.base_id !== release.base.base_id
    || payload.membership_fingerprint !== release.base.membership_fingerprint
    || payload.universe_count !== release.base.universe_count
    || (payload.snapshot_scanned_at ?? null) !== release.base.snapshot_scanned_at
    || !codes
    || codes.length !== release.base.universe_count
    || new Set(codes).size !== codes.length
    || !symbolCodes
    || symbolCodes.join("\n") !== codes.join("\n")
    || !sessions
    || sessions.length !== release.metadata.session_count
    || new Set(sessions).size !== sessions.length
    || sessions.join("\n") !== [...sessions].sort().join("\n")
    || (await sha256Text([...codes].sort().join("\n"))) !== release.base.membership_fingerprint
    || (await sha256Text(codes.join("\n"))) !== release.base.ordered_codes_sha256
    || (await sha256Text(sessions.join("\n"))) !== release.metadata.session_calendar_sha256
  ) throw new Error("R2 simulation metadata identity mismatch");
  return {
    codes,
    symbolMeta: payload.symbol_meta as PublicShorttermSimulationBase["symbol_meta"],
    sessions,
  };
}

async function loadSessionBlock(
  release: StaticR2SessionReplayDescriptor,
  descriptor: StaticR2SessionReplayDescriptor["blocks"][number],
  codes: string[],
  expectedSessions: string[],
): Promise<SessionBlockPayload> {
  const payload = await fetchR2SessionJson(release, descriptor);
  if (!isRecord(payload)) throw new Error("R2 simulation session block contract is invalid");
  const payloadCodes = Array.isArray(payload.codes) && payload.codes.every(
    (code) => typeof code === "string" && CODE.test(code),
  ) ? payload.codes as string[] : null;
  const replayCodes = sectionCodes(payload.replays);
  const anomalyCodes = sectionCodes(payload.anomaly_history);
  const sessions = Array.isArray(payload.sessions) && payload.sessions.every(
    (session) => typeof session === "string" && /^\d{8}$/.test(session),
  ) ? payload.sessions as string[] : null;
  if (
    payload.contract_version !== R2_SESSION_BLOCK_CONTRACT
    || payload.source_schema_version !== release.base.schema_version
    || payload.max_window !== release.base.max_window
    || payload.base_id !== release.base.base_id
    || payload.membership_fingerprint !== release.base.membership_fingerprint
    || payload.universe_count !== release.base.universe_count
    || (payload.snapshot_scanned_at ?? null) !== release.base.snapshot_scanned_at
    || payload.block_index !== descriptor.index
    || payload.block_count !== release.block_count
    || !payloadCodes
    || payloadCodes.join("\n") !== codes.join("\n")
    || !replayCodes
    || replayCodes.join("\n") !== codes.join("\n")
    || !anomalyCodes
    || anomalyCodes.join("\n") !== codes.join("\n")
    || !sessions
    || sessions.length !== descriptor.session_count
    || sessions[0] !== descriptor.start_date
    || sessions[sessions.length - 1] !== descriptor.end_date
    || sessions.join("\n") !== expectedSessions.join("\n")
  ) throw new Error("R2 simulation session block metadata mismatch");
  const sessionSet = new Set(sessions);
  const replays = payload.replays as PublicShorttermSimulationBase["replays"];
  const anomalyHistory = payload.anomaly_history as NonNullable<PublicShorttermSimulationBase["anomaly_history"]>;
  if (
    !sectionRowsHaveOrderedUniqueDates(payload.replays, sessionSet)
    || !sectionRowsHaveOrderedUniqueDates(payload.anomaly_history, sessionSet)
    || replays.reduce((sum, replay) => sum + replay.rows.length, 0) !== descriptor.replay_row_count
    || anomalyHistory.reduce((sum, history) => sum + history.rows.length, 0) !== descriptor.anomaly_row_count
  ) throw new Error("R2 simulation session block row boundary mismatch");
  return { sessions, replays, anomalyHistory };
}

function sessionCacheFor(source: StaticR2SessionReplaySource) {
  if (sessionCache?.releaseId === source.r2.release_id) return sessionCache;
  sessionCache = {
    releaseId: source.r2.release_id,
    metadata: loadSessionMetadata(source.r2),
    blocks: new Map(),
  };
  return sessionCache;
}

async function decodeR2SessionReplaySource(
  source: StaticR2SessionReplaySource,
  requestedWindow = "1m",
) {
  const cache = sessionCacheFor(source);
  const metadata = await cache.metadata;
  const normalizedWindow = requestedWindow in WINDOW_BARS ? requestedWindow : "1m";
  const requestedSessions = Math.min(WINDOW_BARS[normalizedWindow], metadata.sessions.length);
  const requiredBlocks = Math.ceil(requestedSessions / source.r2.session_block_size);
  const descriptors = source.r2.blocks.slice(-requiredBlocks);
  const selectedSessions = metadata.sessions.slice(-requestedSessions);
  const selectedSessionSet = new Set(selectedSessions);
  const retainedIndexes = new Set(
    source.r2.blocks.slice(-MAX_SESSION_BLOCK_CACHE).map((descriptor) => descriptor.index),
  );
  const replayByCode = new Map(metadata.codes.map((code) => [code, [] as PublicShorttermSimulationBase["replays"][number]["rows"]]));
  const anomalyByCode = new Map(metadata.codes.map((code) => [code, [] as NonNullable<PublicShorttermSimulationBase["anomaly_history"]>[number]["rows"]]));
  for (const descriptor of descriptors) {
    const expectedBlockSessions = metadata.sessions.filter(
      (session) => session >= descriptor.start_date && session <= descriptor.end_date,
    );
    let pending = cache.blocks.get(descriptor.index);
    if (!pending) {
      pending = loadSessionBlock(
        source.r2,
        descriptor,
        metadata.codes,
        expectedBlockSessions,
      );
      cache.blocks.set(descriptor.index, pending);
    }
    let block: SessionBlockPayload;
    try {
      block = await pending;
    } catch (error) {
      cache.blocks.delete(descriptor.index);
      throw error;
    }
    for (const replay of block.replays) {
      replayByCode.get(replay.code)?.push(...replay.rows.filter((row) => selectedSessionSet.has(row.date)));
    }
    for (const history of block.anomalyHistory) {
      anomalyByCode.get(history.code)?.push(...history.rows.filter((row) => selectedSessionSet.has(row.date)));
    }
    if (!retainedIndexes.has(descriptor.index)) cache.blocks.delete(descriptor.index);
  }
  for (const index of cache.blocks.keys()) {
    if (!retainedIndexes.has(index)) cache.blocks.delete(index);
  }
  const symbolNameByCode = new Map(metadata.symbolMeta.map((row) => [row.code, row.name]));
  const replays = metadata.codes.map((code) => ({
    code,
    name: symbolNameByCode.get(code) ?? code,
    rows: replayByCode.get(code) ?? [],
  }));
  const anomalyHistory = metadata.codes.map((code) => ({ code, rows: anomalyByCode.get(code) ?? [] }));
  const payload: PublicShorttermSimulationBase = {
    schema_version: source.r2.base.schema_version,
    max_window: source.r2.base.max_window,
    base_id: source.r2.base.base_id,
    symbol_meta: metadata.symbolMeta,
    replays,
    anomaly_history: anomalyHistory,
    meta: source.r2.base.meta,
  };
  if (!isStaticReplayBase(payload)) throw new Error("R2 session replay contract is invalid");
  return payload;
}

export async function decodeReplaySource(source: StaticSimulationReplaySource, requestedWindow = "1m") {
  if (source.delivery === "pages-single-v1") return decodeSingleReplaySource(source);
  if (
    source.delivery === "r2-session-blocks-v2"
    && disabledSessionReleaseId === source.r2.release_id
  ) return fetchPagesFallback(source.pages_fallback);
  try {
    if (source.delivery === "r2-session-blocks-v2") {
      const base = await decodeR2SessionReplaySource(source, requestedWindow);
      if (disabledSessionReleaseId === source.r2.release_id) {
        return fetchPagesFallback(source.pages_fallback);
      }
      return base;
    }
    return await decodeR2ReplaySource(source);
  } catch {
    if (source.delivery === "r2-session-blocks-v2") {
      disabledSessionReleaseId = source.r2.release_id;
    }
    return fetchPagesFallback(source.pages_fallback);
  }
}

workerScope.onmessage = (event) => {
  const request = event.data;
  if (request.type === "initialize-preview") {
    initializePreviewSource(request);
    return;
  }
  if (request.type === "summarize-preview") {
    enqueuePreviewSummary(request);
    return;
  }
  if (request.type === "initialize") {
    activeSessionSource = request.source.delivery === "r2-session-blocks-v2"
      ? request.source
      : null;
    void decodeReplaySource(request.source)
      .then((base) => {
        activeBase = base;
        if (
          activeSessionSource
          && disabledSessionReleaseId === activeSessionSource.r2.release_id
        ) activeSessionSource = null;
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
        activeSessionSource = null;
        workerScope.postMessage({
          id: request.id,
          ok: false,
          type: "initialized",
          message: error instanceof Error ? error.message : "Simulation replay failed",
        });
      });
    return;
  }
  latestSummaryRequestId = request.id;
  const sessionSource = activeSessionSource;
  void (
    sessionSource
      ? decodeReplaySource(sessionSource, request.query.window)
      : Promise.resolve(activeBase)
  ).then(async (resolvedBase) => {
    let base = resolvedBase;
    if (!base) throw new Error("Simulation replay data is not initialized");
    if (request.id !== latestSummaryRequestId) {
      throw new Error("Simulation request superseded by a newer request");
    }
    if (
      sessionSource
      && disabledSessionReleaseId === sessionSource.r2.release_id
    ) {
      base = await fetchPagesFallback(sessionSource.pages_fallback);
      if (request.id !== latestSummaryRequestId) {
        throw new Error("Simulation request superseded by a newer request");
      }
    }
    activeBase = base;
    if (
      activeSessionSource
      && disabledSessionReleaseId === activeSessionSource.r2.release_id
    ) activeSessionSource = null;
    workerScope.postMessage({
      id: request.id,
      ok: true,
      type: "summary",
      summary: summarizeShorttermSimulationBase(base, request.query),
    });
  }).catch((error) => {
    workerScope.postMessage({
      id: request.id,
      ok: false,
      message: error instanceof Error ? error.message : "Simulation replay failed",
    });
  });
};
