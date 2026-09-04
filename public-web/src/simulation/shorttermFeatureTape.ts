import type {
  PublicShorttermSimulationBase,
  PublicSimulationReplayRow,
} from "@shared/types/publicSimulation";
import type {
  CanonicalSimulationRowBlock,
  CanonicalSimulationStreamMetadata,
  ShorttermSimulationBlockProvider,
} from "./shorttermSimulationStreamingEngine";

// Research-only decoder. This module is intentionally disconnected from the
// production simulation worker and public static-manifest loader.
export const LEGACY_SHORTTERM_FEATURE_TAPE_SCHEMA = "shortterm-feature-tape-v1";
export const SHORTTERM_FEATURE_TAPE_SCHEMA = "shortterm-feature-tape-v2";
export const SHORTTERM_FEATURE_TAPE_RUNTIME_CONNECTED = false;

const DELIVERY = "session-blocked-columnar-gzip-v1";
const AUTHORITY = "research_only_runtime_disconnected";
type ShorttermFeatureTapeSchema =
  | typeof LEGACY_SHORTTERM_FEATURE_TAPE_SCHEMA
  | typeof SHORTTERM_FEATURE_TAPE_SCHEMA;
const SUPPORTED_SCHEMAS = new Set<ShorttermFeatureTapeSchema>([
  LEGACY_SHORTTERM_FEATURE_TAPE_SCHEMA,
  SHORTTERM_FEATURE_TAPE_SCHEMA,
]);
const MAGIC_BY_SCHEMA: Record<ShorttermFeatureTapeSchema, Uint8Array> = {
  [LEGACY_SHORTTERM_FEATURE_TAPE_SCHEMA]: Uint8Array.of(
    0x4b, 0x53, 0x54, 0x46, 0x54, 0x42, 0x31, 0x00,
  ),
  [SHORTTERM_FEATURE_TAPE_SCHEMA]: Uint8Array.of(
    0x4b, 0x53, 0x54, 0x46, 0x54, 0x42, 0x32, 0x00,
  ),
};
const MAX_UNIVERSE = 2_500;
const MAX_SESSIONS = 252;
const MAX_MANIFEST_BYTES = 2 * 1024 * 1024;
const MAX_COMPRESSED_BYTES = 32 * 1024 * 1024;
const MAX_RAW_BYTES = 64 * 1024 * 1024;
const REQUIRED_FLOATS = [
  "open", "high", "low", "close", "total_score", "pattern_score",
] as const;
const LEGACY_NULLABLE_FLOATS = [
  "rs_score", "rs_gap", "similarity", "quality_score", "atr", "gap20",
  "gap60", "vol_ratio", "stop_loss", "target_1", "short_trade_ratio",
  "short_trade_ratio_5d", "short_trade_ratio_20d", "loan_change_5d_pct",
] as const;
const NULLABLE_FLOATS = [
  ...LEGACY_NULLABLE_FLOATS.slice(0, -1),
  "short_trade_value_ratio", "short_trade_value_40d_multiple",
  "loan_change_5d_pct",
] as const;
const ENUMS = {
  trade_setup: ["none", "pullback", "breakout", "rebound", "breakdown_follow"],
  trade_side: ["", "long", "short_like", "avoid"],
  anomaly_availability_status: [
    "unavailable", "point_in_time_verified", "derived_unverified",
  ],
} as const;
const LEGACY_ANOMALY_FLOATS = [
  "short_trade_ratio", "short_trade_ratio_5d", "short_trade_ratio_20d",
  "loan_change_5d_pct",
] as const;
const ANOMALY_FLOATS = [
  "short_trade_ratio", "short_trade_ratio_5d", "short_trade_ratio_20d",
  "short_trade_value_ratio", "short_trade_value_40d_multiple",
  "loan_change_5d_pct",
] as const;
const HEX64 = /^[0-9a-f]{64}$/;
const DATE8 = /^[0-9]{8}$/;
const utf8 = new TextEncoder();
const utf8Fatal = new TextDecoder("utf-8", { fatal: true });

type JsonObject = Record<string, unknown>;

export type ShorttermFeatureTapeBaseIdentity = JsonObject & {
  base_id: string;
  membership_fingerprint: string;
  universe_count: number;
  schema_version: number;
  simulation_logic_version: string;
  rs_scoring_version: string;
  universe_id: string;
  source_identity_kind: string;
  source_identity_sha256: string;
};

export type ShorttermFeatureTapeBlockDescriptor = {
  index: number;
  path: string;
  sessions: string[];
  session_fingerprint: string;
  row_count: number;
  bytes: number;
  sha256: string;
  uncompressed_bytes: number;
  uncompressed_sha256: string;
};

export type ShorttermFeatureTapeManifest = JsonObject & {
  schema_version: ShorttermFeatureTapeSchema;
  tape_id: string;
  manifest_identity_payload: string;
  delivery: typeof DELIVERY;
  authority_contract: typeof AUTHORITY;
  research_only: true;
  live_authority: false;
  activation_allowed: false;
  base_identity: ShorttermFeatureTapeBaseIdentity;
  simulation_meta: PublicShorttermSimulationBase["meta"];
  codes: string[];
  symbol_meta: Array<{ code: string; name: string; group_key: string; rs_score: number }>;
  sessions: string[];
  universe_count: number;
  session_count: number;
  block_session_count: number;
  blocks: ShorttermFeatureTapeBlockDescriptor[];
};

export type ShorttermFeatureTapeHandle = {
  readonly manifest: Readonly<ShorttermFeatureTapeManifest>;
  readonly runtimeConnected: false;
  readonly inspectionMode: "pinned" | "explicit_research";
};

export type ShorttermFeatureTapeBlockLoader = (
  descriptor: Readonly<ShorttermFeatureTapeBlockDescriptor>,
) => Promise<Uint8Array | ArrayBuffer>;

export type DecodedShorttermFeatureTapeBlock = {
  descriptor: Readonly<ShorttermFeatureTapeBlockDescriptor>;
  simulationBase: PublicShorttermSimulationBase;
};

function object(value: unknown, label: string): JsonObject {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    throw new Error(`feature tape ${label} must be an object`);
  }
  return value as JsonObject;
}

function integer(value: unknown, label: string, low: number, high: number): number {
  if (!Number.isSafeInteger(value) || (value as number) < low || (value as number) > high) {
    throw new Error(`feature tape ${label} is invalid`);
  }
  return value as number;
}

function finite(value: unknown, label: string): number {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new Error(`feature tape ${label} must be finite`);
  }
  return value;
}

function roundHalfEven(value: number, digits: number): number {
  const factor = 10 ** digits;
  const scaled = value * factor;
  const sign = scaled < 0 ? -1 : 1;
  const absolute = Math.abs(scaled);
  const floor = Math.floor(absolute);
  const fraction = absolute - floor;
  const epsilon = Number.EPSILON * Math.max(1, absolute) * 8;
  const rounded = Math.abs(fraction - 0.5) <= epsilon
    ? floor + (floor % 2 === 0 ? 0 : 1)
    : Math.floor(absolute + 0.5);
  return sign * rounded / factor;
}

function hex64(value: unknown, label: string): string {
  if (typeof value !== "string" || !HEX64.test(value)) {
    throw new Error(`feature tape ${label} is invalid`);
  }
  return value;
}

function equalBytes(left: Uint8Array, right: Uint8Array): boolean {
  return left.byteLength === right.byteLength && left.every((value, index) => value === right[index]);
}

function asBytes(value: Uint8Array | ArrayBuffer): Uint8Array {
  return value instanceof Uint8Array ? value : new Uint8Array(value);
}

function isCalendarDate(value: string): boolean {
  if (!DATE8.test(value)) return false;
  const year = Number(value.slice(0, 4));
  const month = Number(value.slice(4, 6));
  const day = Number(value.slice(6, 8));
  const date = new Date(Date.UTC(year, month - 1, day));
  return date.getUTCFullYear() === year
    && date.getUTCMonth() === month - 1
    && date.getUTCDate() === day;
}

function isoDate(value: string): string {
  return `${value.slice(0, 4)}-${value.slice(4, 6)}-${value.slice(6, 8)}`;
}

async function sha256Hex(value: Uint8Array): Promise<string> {
  const digest = await globalThis.crypto.subtle.digest("SHA-256", Uint8Array.from(value).buffer);
  return Array.from(new Uint8Array(digest), (part) => part.toString(16).padStart(2, "0")).join("");
}

function stableJson(value: unknown): string {
  if (value === null) return "null";
  if (typeof value === "boolean") return value ? "true" : "false";
  if (typeof value === "string") return JSON.stringify(value);
  if (typeof value === "number") {
    if (!Number.isFinite(value)) throw new Error("feature tape manifest number must be finite");
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) {
    return `[${value.map((item) => stableJson(item)).join(",")}]`;
  }
  const record = object(value, "canonical JSON value");
  return `{${Object.keys(record).sort().map((key) => (
    `${JSON.stringify(key)}:${stableJson(record[key])}`
  )).join(",")}}`;
}

function semanticEqual(left: unknown, right: unknown): boolean {
  if (typeof left !== typeof right) return false;
  if (typeof left === "number") return Object.is(left, right);
  if (left === null || right === null || typeof left !== "object") return left === right;
  if (Array.isArray(left) || Array.isArray(right)) {
    return Array.isArray(left)
      && Array.isArray(right)
      && left.length === right.length
      && left.every((value, index) => semanticEqual(value, right[index]));
  }
  const leftObject = left as JsonObject;
  const rightObject = right as JsonObject;
  const leftKeys = Object.keys(leftObject).sort();
  const rightKeys = Object.keys(rightObject).sort();
  return leftKeys.length === rightKeys.length
    && leftKeys.every((key, index) => key === rightKeys[index]
      && semanticEqual(leftObject[key], rightObject[key]));
}

function deepFreeze<T>(value: T): T {
  if (value !== null && typeof value === "object" && !Object.isFrozen(value)) {
    Object.freeze(value);
    for (const child of Object.values(value as Record<string, unknown>)) deepFreeze(child);
  }
  return value;
}

const validatedHandles = new WeakSet<object>();

function nullableFloatsForSchema(schema: ShorttermFeatureTapeSchema) {
  return schema === LEGACY_SHORTTERM_FEATURE_TAPE_SCHEMA
    ? LEGACY_NULLABLE_FLOATS
    : NULLABLE_FLOATS;
}

function anomalyFloatsForSchema(schema: ShorttermFeatureTapeSchema) {
  return schema === LEGACY_SHORTTERM_FEATURE_TAPE_SCHEMA
    ? LEGACY_ANOMALY_FLOATS
    : ANOMALY_FLOATS;
}

function anomalyContract(schema: ShorttermFeatureTapeSchema): JsonObject {
  return {
    raw_components: [...anomalyFloatsForSchema(schema)],
    availability_status_required: true,
    point_in_time_status: "point_in_time_verified",
    derived_status: "derived_unverified",
  };
}

function columnContract(schema: ShorttermFeatureTapeSchema): JsonObject {
  const nullableFloats = nullableFloatsForSchema(schema);
  return {
    block_layout: {
      magic_hex: Array.from(MAGIC_BY_SCHEMA[schema], (value) => (
        value.toString(16).padStart(2, "0")
      )).join(""),
      header_length: "uint32-le",
      header: "canonical-json-utf8",
      columns: "contiguous-in-physical_column_order",
      nullable_column_layout: "validity-bitmap-then-float64-values",
    },
    physical_column_order: [
      "session_index", "symbol_index", ...REQUIRED_FLOATS, ...nullableFloats,
      ...Object.keys(ENUMS),
    ],
    session_index: "uint16-le-block-local",
    symbol_index: "uint32-le",
    required_float64: [...REQUIRED_FLOATS],
    nullable_float64: [...nullableFloats],
    null_encoding: "validity-bitmap-lsb-first",
    float_rounding: "none_raw_float64",
    enum_uint8: {
      trade_setup: { none: 0, pullback: 1, breakout: 2, rebound: 3, breakdown_follow: 4 },
      trade_side: { "": 0, long: 1, short_like: 2, avoid: 3 },
      anomaly_availability_status: {
        unavailable: 0, point_in_time_verified: 1, derived_unverified: 2,
      },
    },
  };
}

function validateIdentity(value: unknown): ShorttermFeatureTapeBaseIdentity {
  const identity = { ...object(value, "base identity") };
  identity.base_id = hex64(identity.base_id, "base identity base_id");
  identity.membership_fingerprint = hex64(
    identity.membership_fingerprint,
    "base identity membership_fingerprint",
  );
  const canonicalPayload = typeof identity.canonical_payload_sha256 === "string"
    ? identity.canonical_payload_sha256
    : "";
  if (canonicalPayload) {
    identity.canonical_payload_sha256 = hex64(
      canonicalPayload,
      "base identity canonical_payload_sha256",
    );
    identity.source_identity_kind = "sanitized_payload_sha256_v1";
    identity.source_identity_sha256 = canonicalPayload;
  } else {
    if (identity.source_identity_kind !== "streaming_feature_source_v1") {
      throw new Error("feature tape streaming source identity kind is invalid");
    }
    identity.source_identity_sha256 = hex64(
      identity.source_identity_sha256,
      "base identity source_identity_sha256",
    );
  }
  identity.schema_version = integer(
    identity.schema_version,
    "base identity schema_version",
    1,
    Number.MAX_SAFE_INTEGER,
  );
  identity.universe_count = integer(
    identity.universe_count,
    "base identity universe_count",
    1,
    MAX_UNIVERSE,
  );
  for (const field of ["simulation_logic_version", "rs_scoring_version", "universe_id"] as const) {
    if (typeof identity[field] !== "string" || !identity[field]) {
      throw new Error(`feature tape base identity ${field} is missing`);
    }
  }
  return identity as ShorttermFeatureTapeBaseIdentity;
}

function orderedSessionBlocks(sessions: string[], blockSize: number): string[][] {
  const firstSize = sessions.length % blockSize || blockSize;
  const result = [sessions.slice(0, firstSize)];
  for (let cursor = firstSize; cursor < sessions.length; cursor += blockSize) {
    result.push(sessions.slice(cursor, cursor + blockSize));
  }
  return result;
}

function validateSimulationMeta(
  value: unknown,
  identity: ShorttermFeatureTapeBaseIdentity,
): PublicShorttermSimulationBase["meta"] {
  const meta = { ...object(value, "simulation_meta") };
  const exactIdentity: Array<[string, unknown]> = [
    ["base_id", identity.base_id],
    ["simulation_logic_version", identity.simulation_logic_version],
    ["rs_scoring_version", identity.rs_scoring_version],
    ["universe_id", identity.universe_id],
    ["universe_count", identity.universe_count],
    ["membership_fingerprint", identity.membership_fingerprint],
    ["snapshot_scanned_at", identity.snapshot_scanned_at ?? null],
  ];
  if (exactIdentity.some(([field, expected]) => !semanticEqual(meta[field], expected))) {
    throw new Error("feature tape simulation_meta identity mismatch");
  }
  const requiredCounts = [
    "simulation_filter_version",
    "raw_row_count",
    "raw_bullish_count",
    "included_row_count",
    "included_bullish_count",
    "excluded_row_count",
    "excluded_bullish_count",
  ];
  for (const field of requiredCounts) {
    integer(meta[field], `simulation_meta ${field}`, field === "simulation_filter_version" ? 1 : 0, Number.MAX_SAFE_INTEGER);
  }
  if ((meta.included_row_count as number) + (meta.excluded_row_count as number) !== meta.raw_row_count
    || (meta.included_bullish_count as number) + (meta.excluded_bullish_count as number) !== meta.raw_bullish_count) {
    throw new Error("feature tape simulation_meta row accounting mismatch");
  }
  for (const field of ["anomaly_history_row_count", "replay_row_count", "rs_component_row_count"]) {
    if (meta[field] !== undefined) integer(meta[field], `simulation_meta ${field}`, 0, Number.MAX_SAFE_INTEGER);
  }
  if (meta.rs_component_coverage_ratio !== undefined) {
    const ratio = finite(meta.rs_component_coverage_ratio, "simulation_meta rs_component_coverage_ratio");
    if (ratio < 0 || ratio > 1) throw new Error("feature tape simulation_meta coverage ratio is invalid");
  }
  const exactModes: Record<string, string> = {
    membership_mode: "current_core_replayed",
    selection_mode: "date_local_full_universe",
    signal_price_cutoff: "close",
    execution_price_basis: "next_session_open",
  };
  for (const [field, expected] of Object.entries(exactModes)) {
    if (meta[field] !== expected) throw new Error(`feature tape simulation_meta ${field} is invalid`);
  }
  if (!["unavailable_not_scored", "derived_unverified_scored", "point_in_time_verified_scored"]
    .includes(String(meta.anomaly_history_mode || ""))) {
    throw new Error("feature tape simulation_meta anomaly_history_mode is invalid");
  }
  const replayCount = meta.replay_row_count as number;
  const componentCount = meta.rs_component_row_count as number;
  const componentCoverage = meta.rs_component_coverage_ratio as number;
  if (componentCount > replayCount
    || componentCoverage !== (replayCount ? roundHalfEven(componentCount / replayCount, 6) : 0)) {
    throw new Error("feature tape simulation_meta component coverage is inconsistent");
  }
  return meta as PublicShorttermSimulationBase["meta"];
}

async function validateManifest(
  input: string | Uint8Array,
  expectedTapeId?: string,
  expectedBaseIdentity?: JsonObject,
): Promise<ShorttermFeatureTapeManifest> {
  if (typeof input === "string" && input.length > MAX_MANIFEST_BYTES) {
    throw new Error("feature tape manifest exceeds the byte cap");
  }
  const sourceBytes = typeof input === "string" ? utf8.encode(input) : input;
  if (sourceBytes.byteLength < 3 || sourceBytes.byteLength > MAX_MANIFEST_BYTES) {
    throw new Error("feature tape manifest exceeds the byte cap");
  }
  let source: string;
  let parsed: JsonObject;
  try {
    source = utf8Fatal.decode(sourceBytes);
    parsed = object(JSON.parse(source), "manifest");
  } catch {
    throw new Error("feature tape manifest is unreadable");
  }
  const schemaVersion = String(parsed.schema_version || "") as ShorttermFeatureTapeSchema;
  if (!SUPPORTED_SCHEMAS.has(schemaVersion)) {
    throw new Error("feature tape manifest schema is invalid");
  }
  const tapeId = hex64(parsed.tape_id, "manifest tape_id");
  const identityPayload = parsed.manifest_identity_payload;
  if (typeof identityPayload !== "string" || identityPayload.length > MAX_MANIFEST_BYTES) {
    throw new Error("feature tape manifest identity payload is invalid");
  }
  const identityBytes = utf8.encode(identityPayload);
  if (identityBytes.byteLength < 2 || identityBytes.byteLength > MAX_MANIFEST_BYTES) {
    throw new Error("feature tape manifest identity payload exceeds the byte cap");
  }
  let identityBody: JsonObject;
  try {
    identityBody = object(JSON.parse(identityPayload), "manifest identity payload");
  } catch {
    throw new Error("feature tape manifest identity payload is invalid");
  }
  const body = { ...parsed };
  delete body.tape_id;
  delete body.manifest_identity_payload;
  if (!semanticEqual(identityBody, body)) {
    throw new Error("feature tape manifest identity payload does not match its body");
  }
  if (tapeId !== await sha256Hex(identityBytes)) {
    throw new Error("feature tape manifest identity mismatch");
  }
  if (expectedTapeId !== undefined) {
    if (!HEX64.test(expectedTapeId) || tapeId !== expectedTapeId) {
      throw new Error("feature tape expected tape identity mismatch");
    }
  }
  if (parsed.delivery !== DELIVERY || parsed.authority_contract !== AUTHORITY) {
    throw new Error("feature tape delivery or authority contract is invalid");
  }
  if (parsed.research_only !== true
    || parsed.live_authority !== false
    || parsed.activation_allowed !== false) {
    throw new Error("feature tape authority flags are invalid");
  }
  const codes = Array.isArray(parsed.codes) ? parsed.codes.map(String) : [];
  const sessions = Array.isArray(parsed.sessions) ? parsed.sessions.map(String) : [];
  if (codes.length < 1 || codes.length > MAX_UNIVERSE
    || codes.some((code) => !/^[0-9]{6}$/.test(code))
    || codes.some((code, index) => index > 0 && code <= codes[index - 1])) {
    throw new Error("feature tape manifest codes are invalid");
  }
  if (sessions.length < 1 || sessions.length > MAX_SESSIONS
    || sessions.some((session) => !isCalendarDate(session))
    || sessions.some((session, index) => index > 0 && session <= sessions[index - 1])) {
    throw new Error("feature tape manifest sessions are invalid");
  }
  if (integer(parsed.universe_count, "manifest universe_count", 1, MAX_UNIVERSE) !== codes.length
    || integer(parsed.session_count, "manifest session_count", 1, MAX_SESSIONS) !== sessions.length) {
    throw new Error("feature tape manifest geometry is invalid");
  }
  if (parsed.ordered_codes_sha256 !== await sha256Hex(utf8.encode(codes.join("\n")))
    || parsed.session_fingerprint !== await sha256Hex(utf8.encode(sessions.join("\n")))) {
    throw new Error("feature tape manifest membership identity is invalid");
  }
  const identity = validateIdentity(parsed.base_identity);
  if (expectedBaseIdentity !== undefined
    && !semanticEqual(identity, validateIdentity(expectedBaseIdentity))) {
    throw new Error("feature tape expected base identity mismatch");
  }
  if (identity.universe_count !== codes.length
    || identity.membership_fingerprint !== await sha256Hex(utf8.encode(codes.join("\n")))) {
    throw new Error("feature tape manifest base identity is inconsistent");
  }
  const simulationMeta = validateSimulationMeta(parsed.simulation_meta, identity);
  const symbolMetaInput = Array.isArray(parsed.symbol_meta) ? parsed.symbol_meta : [];
  if (symbolMetaInput.length !== codes.length) {
    throw new Error("feature tape manifest symbol metadata is invalid");
  }
  const symbolMeta = symbolMetaInput.map((raw, index) => {
    const row = object(raw, "symbol metadata row");
    const name = typeof row.name === "string" ? row.name.trim() : "";
    const groupKey = typeof row.group_key === "string" ? row.group_key.trim() : "";
    if (row.code !== codes[index] || !name || name.length > 200 || !groupKey || groupKey.length > 100) {
      throw new Error("feature tape manifest symbol metadata is invalid");
    }
    const rsScore = finite(row.rs_score, "symbol rs_score");
    if (rsScore < 0 || rsScore > 100) {
      throw new Error("feature tape manifest symbol score is outside the canonical range");
    }
    return { code: codes[index], name, group_key: groupKey, rs_score: rsScore };
  });
  if (parsed.warmup_bars !== 120 || parsed.buffer_bars !== 16) {
    throw new Error("feature tape manifest history geometry is invalid");
  }
  if (!semanticEqual(parsed.anomaly_contract, anomalyContract(schemaVersion))
    || !semanticEqual(parsed.column_contract, columnContract(schemaVersion))) {
    throw new Error("feature tape manifest column or anomaly contract mismatch");
  }
  const blockSize = integer(parsed.block_session_count, "manifest block size", 1, 21);
  const expectedSessions = orderedSessionBlocks(sessions, blockSize);
  if (!Array.isArray(parsed.blocks) || parsed.blocks.length !== expectedSessions.length) {
    throw new Error("feature tape manifest blocks are incomplete");
  }
  const blocks = parsed.blocks.map((raw, index) => {
    const block = object(raw, "block descriptor");
    const blockSessions = expectedSessions[index];
    const path = `blocks/block-${String(index).padStart(4, "0")}.bin.gz`;
    if (block.index !== index || block.path !== path || !semanticEqual(block.sessions, blockSessions)) {
      throw new Error("feature tape block descriptor identity is invalid");
    }
    const descriptor = {
      index,
      path,
      sessions: blockSessions,
      session_fingerprint: hex64(block.session_fingerprint, "block session_fingerprint"),
      row_count: integer(block.row_count, "block row_count", 1, blockSessions.length * codes.length),
      bytes: integer(block.bytes, "block bytes", 1, MAX_COMPRESSED_BYTES),
      sha256: hex64(block.sha256, "block sha256"),
      uncompressed_bytes: integer(block.uncompressed_bytes, "block uncompressed_bytes", 1, MAX_RAW_BYTES),
      uncompressed_sha256: hex64(block.uncompressed_sha256, "block uncompressed_sha256"),
    };
    return descriptor;
  });
  for (const block of blocks) {
    if (block.session_fingerprint !== await sha256Hex(utf8.encode(block.sessions.join("\n")))) {
      throw new Error("feature tape block descriptor identity is invalid");
    }
  }
  if (simulationMeta.replay_row_count !== blocks.reduce((sum, block) => sum + block.row_count, 0)) {
    throw new Error("feature tape simulation_meta replay_row_count is inconsistent");
  }
  return {
    ...parsed,
    schema_version: schemaVersion,
    tape_id: tapeId,
    manifest_identity_payload: identityPayload,
    base_identity: identity,
    simulation_meta: simulationMeta,
    codes,
    sessions,
    symbol_meta: symbolMeta,
    universe_count: codes.length,
    session_count: sessions.length,
    block_session_count: blockSize,
    blocks,
  } as ShorttermFeatureTapeManifest;
}

export async function inspectDisconnectedResearchShorttermFeatureTape(
  manifest: string | Uint8Array,
): Promise<ShorttermFeatureTapeHandle> {
  const handle: ShorttermFeatureTapeHandle = {
    manifest: deepFreeze(await validateManifest(manifest)),
    runtimeConnected: false,
    inspectionMode: "explicit_research",
  };
  validatedHandles.add(handle);
  return Object.freeze(handle);
}

export async function openPinnedShorttermFeatureTape(options: {
  manifest: string | Uint8Array;
  expectedTapeId: string;
  expectedBaseIdentity: JsonObject;
}): Promise<ShorttermFeatureTapeHandle> {
  if (!options || typeof options.expectedTapeId !== "string"
    || !options.expectedBaseIdentity) {
    throw new Error("feature tape pinned activation check requires expected tape and base identities");
  }
  const handle: ShorttermFeatureTapeHandle = {
    manifest: deepFreeze(await validateManifest(
      options.manifest,
      options.expectedTapeId,
      options.expectedBaseIdentity,
    )),
    runtimeConnected: false,
    inspectionMode: "pinned",
  };
  validatedHandles.add(handle);
  return Object.freeze(handle);
}

async function decompressGzipCapped(
  compressed: Uint8Array,
  expectedBytes: number,
): Promise<Uint8Array> {
  if (typeof DecompressionStream !== "function") {
    throw new Error("feature tape gzip decompression is unavailable");
  }
  const stream = new Blob([Uint8Array.from(compressed).buffer])
    .stream()
    .pipeThrough(new DecompressionStream("gzip"));
  const reader = stream.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      const chunk = value instanceof Uint8Array ? value : new Uint8Array(value);
      total += chunk.byteLength;
      if (total > expectedBytes || total > MAX_RAW_BYTES) {
        await reader.cancel();
        throw new Error("feature tape block exceeds its uncompressed byte bound");
      }
      chunks.push(chunk);
    }
  } catch (error) {
    if (error instanceof Error && error.message.startsWith("feature tape")) throw error;
    throw new Error("feature tape gzip block is invalid");
  }
  if (total !== expectedBytes) {
    throw new Error("feature tape block uncompressed length mismatch");
  }
  const result = new Uint8Array(total);
  let cursor = 0;
  for (const chunk of chunks) {
    result.set(chunk, cursor);
    cursor += chunk.byteLength;
  }
  return result;
}

type DecodedRow = {
  session: string;
  symbolIndex: number;
  open: number;
  high: number;
  low: number;
  close: number;
  total_score: number;
  pattern_score: number;
  rs_score: number | null;
  rs_gap: number | null;
  similarity: number | null;
  quality_score: number | null;
  atr: number | null;
  gap20: number | null;
  gap60: number | null;
  vol_ratio: number | null;
  stop_loss: number | null;
  target_1: number | null;
  short_trade_ratio: number | null;
  short_trade_ratio_5d: number | null;
  short_trade_ratio_20d: number | null;
  short_trade_value_ratio: number | null;
  short_trade_value_40d_multiple: number | null;
  loan_change_5d_pct: number | null;
  trade_setup: string;
  trade_side: string;
  anomaly_availability_status: string;
};

class ByteCursor {
  private offset = 0;

  constructor(private readonly bytes: Uint8Array) {}

  get position(): number { return this.offset; }

  take(size: number): Uint8Array {
    if (!Number.isSafeInteger(size) || size < 0 || this.offset + size > this.bytes.byteLength) {
      throw new Error("feature tape block is truncated");
    }
    const result = this.bytes.subarray(this.offset, this.offset + size);
    this.offset += size;
    return result;
  }

  uint16(): number {
    const value = this.take(2);
    return new DataView(value.buffer, value.byteOffset, 2).getUint16(0, true);
  }

  uint32(): number {
    const value = this.take(4);
    return new DataView(value.buffer, value.byteOffset, 4).getUint32(0, true);
  }

  float64(): number {
    const value = this.take(8);
    return new DataView(value.buffer, value.byteOffset, 8).getFloat64(0, true);
  }
}

function validateOhlcAndScores(
  row: DecodedRow,
  schema: ShorttermFeatureTapeSchema,
): void {
  if (![row.open, row.high, row.low, row.close].every((value) => Number.isFinite(value) && value > 0)
    || row.low > Math.min(row.open, row.close)
    || row.high < Math.max(row.open, row.close)
    || row.low > row.high) {
    throw new Error("feature tape decoded OHLC geometry is invalid");
  }
  if (row.total_score < 0 || row.total_score > 100
    || row.pattern_score < 0 || row.pattern_score > 100
    || (row.rs_score !== null && (row.rs_score < 0 || row.rs_score > 100))
    || (row.quality_score !== null && (row.quality_score < 0 || row.quality_score > 100))) {
    throw new Error("feature tape decoded score is outside the canonical range");
  }
  const anomaly = anomalyFloatsForSchema(schema).map((column) => row[column]);
  if (row.anomaly_availability_status === "unavailable" && anomaly.some((value) => value !== null)) {
    throw new Error("feature tape decoded unavailable anomaly row has raw values");
  }
  if (row.anomaly_availability_status === "point_in_time_verified"
    && LEGACY_ANOMALY_FLOATS.some((column) => row[column] === null)) {
    throw new Error("feature tape decoded point-in-time anomaly row is incomplete");
  }
  if (row.anomaly_availability_status === "derived_unverified" && anomaly.every((value) => value === null)) {
    throw new Error("feature tape decoded derived anomaly row has no raw values");
  }
}

function decodeBlockRows(
  raw: Uint8Array,
  descriptor: ShorttermFeatureTapeBlockDescriptor,
  manifest: ShorttermFeatureTapeManifest,
): DecodedRow[] {
  const schema = manifest.schema_version;
  const magic = MAGIC_BY_SCHEMA[schema];
  if (raw.byteLength < magic.byteLength + 4
    || !equalBytes(raw.subarray(0, magic.byteLength), magic)) {
    throw new Error("feature tape block magic is invalid");
  }
  const cursor = new ByteCursor(raw);
  cursor.take(magic.byteLength);
  const headerLength = cursor.uint32();
  if (headerLength < 2 || headerLength > MAX_MANIFEST_BYTES) {
    throw new Error("feature tape block header length is invalid");
  }
  const headerBytes = cursor.take(headerLength);
  let header: JsonObject;
  try {
    const source = utf8Fatal.decode(headerBytes);
    header = object(JSON.parse(source), "block header");
    if (source !== stableJson(header)) {
      throw new Error("noncanonical header");
    }
  } catch (error) {
    throw new Error("feature tape block header is invalid");
  }
  if (header.schema_version !== schema
    || header.block_index !== descriptor.index
    || !semanticEqual(header.sessions, descriptor.sessions)
    || !semanticEqual(header.column_contract, columnContract(schema))) {
    throw new Error("feature tape block identity or column contract mismatch");
  }
  const rowCount = integer(header.row_count, "block header row_count", 1, descriptor.row_count);
  if (rowCount !== descriptor.row_count) {
    throw new Error("feature tape block row count mismatch");
  }
  const bitmapSize = Math.ceil(rowCount / 8);
  const sessionBytes = cursor.take(rowCount * 2);
  const symbolBytes = cursor.take(rowCount * 4);
  const requiredBytes = Object.fromEntries(
    REQUIRED_FLOATS.map((column) => [column, cursor.take(rowCount * 8)]),
  ) as Record<(typeof REQUIRED_FLOATS)[number], Uint8Array>;
  const nullableColumns = nullableFloatsForSchema(schema);
  const nullableBytes = {} as Record<
    string,
    { bitmap: Uint8Array; values: Uint8Array }
  >;
  for (const column of nullableColumns) {
    nullableBytes[column] = {
      bitmap: cursor.take(bitmapSize),
      values: cursor.take(rowCount * 8),
    };
  }
  const enumBytes = Object.fromEntries(
    Object.keys(ENUMS).map((column) => [column, cursor.take(rowCount)]),
  ) as Record<keyof typeof ENUMS, Uint8Array>;
  if (cursor.position !== raw.byteLength) {
    throw new Error("feature tape block has trailing bytes");
  }
  for (const { bitmap } of Object.values(nullableBytes)) {
    const remainder = rowCount % 8;
    if (remainder && (bitmap[bitmap.length - 1] & ~((1 << remainder) - 1)) !== 0) {
      throw new Error("feature tape validity bitmap padding is invalid");
    }
  }
  const sessionView = new DataView(sessionBytes.buffer, sessionBytes.byteOffset, sessionBytes.byteLength);
  const symbolView = new DataView(symbolBytes.buffer, symbolBytes.byteOffset, symbolBytes.byteLength);
  const requiredViews = Object.fromEntries(Object.entries(requiredBytes).map(
    ([column, bytes]) => [column, new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)],
  )) as Record<(typeof REQUIRED_FLOATS)[number], DataView>;
  const nullableViews = Object.fromEntries(Object.entries(nullableBytes).map(
    ([column, parts]) => [column, new DataView(parts.values.buffer, parts.values.byteOffset, parts.values.byteLength)],
  )) as Record<string, DataView>;
  const rows: DecodedRow[] = [];
  for (let index = 0; index < rowCount; index += 1) {
    const sessionIndex = sessionView.getUint16(index * 2, true);
    const symbolIndex = symbolView.getUint32(index * 4, true);
    if (sessionIndex >= descriptor.sessions.length || symbolIndex >= manifest.codes.length) {
      throw new Error("feature tape session or symbol index is invalid");
    }
    const required = Object.fromEntries(REQUIRED_FLOATS.map((column) => {
      const value = requiredViews[column].getFloat64(index * 8, true);
      if (!Number.isFinite(value)) throw new Error("feature tape decoded float must be finite");
      return [column, value];
    })) as Record<(typeof REQUIRED_FLOATS)[number], number>;
    const nullable = Object.fromEntries(
      NULLABLE_FLOATS.map((column) => [column, null]),
    ) as Record<(typeof NULLABLE_FLOATS)[number], number | null>;
    for (const column of nullableColumns) {
      const parts = nullableBytes[column];
      const valid = (parts.bitmap[Math.floor(index / 8)] & (1 << (index % 8))) !== 0;
      const encoded = parts.values.subarray(index * 8, index * 8 + 8);
      const value = nullableViews[column].getFloat64(index * 8, true);
      if (!Number.isFinite(value)) throw new Error("feature tape decoded float must be finite");
      if (!valid && encoded.some((byte) => byte !== 0)) {
        throw new Error("feature tape null slot is not canonical positive zero");
      }
      nullable[column] = valid ? value : null;
    }
    const decodedEnums = {} as Record<keyof typeof ENUMS, string>;
    for (const column of Object.keys(ENUMS) as Array<keyof typeof ENUMS>) {
      const token = ENUMS[column][enumBytes[column][index]];
      if (token === undefined) throw new Error("feature tape enum value is invalid");
      decodedEnums[column] = token;
    }
    const row: DecodedRow = {
      session: descriptor.sessions[sessionIndex],
      symbolIndex,
      ...required,
      ...nullable,
      ...decodedEnums,
    };
    validateOhlcAndScores(row, schema);
    rows.push(row);
  }
  return rows;
}

function adaptRowsToSimulationBase(
  manifest: ShorttermFeatureTapeManifest,
  rows: DecodedRow[],
): PublicShorttermSimulationBase {
  const replayRows = new Map<number, PublicSimulationReplayRow[]>();
  const anomalyRows = new Map<number, NonNullable<PublicShorttermSimulationBase["anomaly_history"]>[number]["rows"]>();
  let bullish = 0;
  for (const row of rows) {
    const date = isoDate(row.session);
    const replay: PublicSimulationReplayRow = {
      date,
      close: row.close,
      open: row.open,
      high: row.high,
      low: row.low,
      trade_setup: row.trade_setup,
      trade_side: row.trade_side,
      total_score: row.total_score,
      pattern_score: row.pattern_score,
      rs_score: row.rs_score,
      rs_gap: row.rs_gap,
      similarity: row.similarity,
      quality_score: row.quality_score,
      gap20: row.gap20,
      gap60: row.gap60,
      atr: row.atr,
      vol_ratio: row.vol_ratio,
      stop_loss: row.stop_loss,
      target_1: row.target_1,
    };
    if (!replayRows.has(row.symbolIndex)) replayRows.set(row.symbolIndex, []);
    replayRows.get(row.symbolIndex)!.push(replay);
    if (!anomalyRows.has(row.symbolIndex)) anomalyRows.set(row.symbolIndex, []);
    anomalyRows.get(row.symbolIndex)!.push({
      date,
      short_trade_ratio: row.short_trade_ratio,
      short_trade_ratio_5d: row.short_trade_ratio_5d,
      short_trade_ratio_20d: row.short_trade_ratio_20d,
      short_trade_value_ratio: row.short_trade_value_ratio,
      short_trade_value_40d_multiple: row.short_trade_value_40d_multiple,
      net_short_balance_ratio: null,
      net_short_balance_change_5d_pct: null,
      net_short_as_of_date: null,
      loan_change_5d_pct: row.loan_change_5d_pct,
      availability_status: row.anomaly_availability_status,
    });
    if (row.trade_side === "long") bullish += 1;
  }
  const identity = manifest.base_identity;
  const snapshot = typeof identity.snapshot_scanned_at === "string"
    ? identity.snapshot_scanned_at
    : null;
  return {
    schema_version: identity.schema_version,
    base_id: identity.base_id,
    max_window: "1m",
    symbol_meta: manifest.symbol_meta,
    replays: Array.from(replayRows, ([index, itemRows]) => ({
      code: manifest.codes[index],
      name: manifest.symbol_meta[index].name,
      rows: itemRows,
    })),
    anomaly_history: Array.from(anomalyRows, ([index, itemRows]) => ({
      code: manifest.codes[index],
      rows: itemRows,
    })),
    meta: {
      snapshot_scanned_at: snapshot,
      simulation_filter_version: 1,
      raw_row_count: rows.length,
      raw_bullish_count: bullish,
      included_row_count: rows.length,
      included_bullish_count: bullish,
      excluded_row_count: 0,
      excluded_bullish_count: 0,
      base_id: identity.base_id,
      simulation_logic_version: identity.simulation_logic_version,
      rs_scoring_version: identity.rs_scoring_version,
      universe_id: identity.universe_id,
      universe_count: manifest.universe_count,
      membership_fingerprint: identity.membership_fingerprint,
      membership_mode: "sealed_feature_tape",
      selection_mode: "session_block",
      anomaly_history_mode: "feature_tape_row_status_v1",
      anomaly_scoring_version: manifest.simulation_meta.anomaly_scoring_version,
      anomaly_history_row_count: rows.length,
      replay_row_count: rows.length,
      rs_component_row_count: rows.filter((row) => row.rs_gap !== null && row.similarity !== null).length,
      rs_component_coverage_ratio: rows.length
        ? rows.filter((row) => row.rs_gap !== null && row.similarity !== null).length / rows.length
        : 0,
    },
  };
}

function adaptRowsToStreamBlock(
  manifest: ShorttermFeatureTapeManifest,
  descriptor: ShorttermFeatureTapeBlockDescriptor,
  rows: DecodedRow[],
): CanonicalSimulationRowBlock {
  return {
    index: descriptor.index,
    sessions: [...descriptor.sessions],
    rows: rows.map((row) => {
      const date = row.session;
      const replay: PublicSimulationReplayRow = {
        date,
        close: row.close,
        open: row.open,
        high: row.high,
        low: row.low,
        trade_setup: row.trade_setup,
        trade_side: row.trade_side,
        total_score: row.total_score,
        pattern_score: row.pattern_score,
        rs_score: row.rs_score,
        rs_gap: row.rs_gap,
        similarity: row.similarity,
        quality_score: row.quality_score,
        gap20: row.gap20,
        gap60: row.gap60,
        atr: row.atr,
        vol_ratio: row.vol_ratio,
        stop_loss: row.stop_loss,
        target_1: row.target_1,
      };
      const hasAnomaly = row.anomaly_availability_status !== "unavailable"
        || row.short_trade_ratio !== null
        || row.short_trade_ratio_5d !== null
        || row.short_trade_ratio_20d !== null
        || row.short_trade_value_ratio !== null
        || row.short_trade_value_40d_multiple !== null
        || row.loan_change_5d_pct !== null;
      return {
        code: manifest.codes[row.symbolIndex],
        row: replay,
        anomaly: hasAnomaly ? {
          date,
          short_trade_ratio: row.short_trade_ratio,
          short_trade_ratio_5d: row.short_trade_ratio_5d,
          short_trade_ratio_20d: row.short_trade_ratio_20d,
          short_trade_value_ratio: row.short_trade_value_ratio,
          short_trade_value_40d_multiple: row.short_trade_value_40d_multiple,
          loan_change_5d_pct: row.loan_change_5d_pct,
          availability_status: row.anomaly_availability_status,
        } : null,
      };
    }),
  };
}

function assertValidatedHandle(
  handle: ShorttermFeatureTapeHandle,
): ShorttermFeatureTapeManifest {
  if (!validatedHandles.has(handle)) {
    throw new Error("feature tape handle was not produced by a validated open operation");
  }
  return handle.manifest as ShorttermFeatureTapeManifest;
}

async function loadVerifiedRows(
  handle: ShorttermFeatureTapeHandle,
  blockIndex: number,
  loadBlock: ShorttermFeatureTapeBlockLoader,
): Promise<{ descriptor: ShorttermFeatureTapeBlockDescriptor; rows: DecodedRow[] }> {
  const manifest = assertValidatedHandle(handle);
  if (!Number.isSafeInteger(blockIndex) || blockIndex < 0 || blockIndex >= manifest.blocks.length) {
    throw new Error("feature tape block index is invalid");
  }
  const descriptor = manifest.blocks[blockIndex];
  const loaded = await loadBlock(descriptor);
  const received = asBytes(loaded);
  const mayBeCompressed = received.byteLength === descriptor.bytes
    && received.byteLength <= MAX_COMPRESSED_BYTES;
  const mayBeTransportDecoded = received.byteLength === descriptor.uncompressed_bytes
    && received.byteLength <= MAX_RAW_BYTES;
  if (!mayBeCompressed && !mayBeTransportDecoded) {
    throw new Error("feature tape compressed block mismatch");
  }
  const receivedIdentity = await sha256Hex(received);
  let raw: Uint8Array;
  if (
    received.byteLength === descriptor.uncompressed_bytes
    && receivedIdentity === descriptor.uncompressed_sha256
  ) {
    // Static hosts may attach Content-Encoding: gzip to *.gz objects, so the
    // browser returns verified transport-decoded bytes here.
    raw = received;
  } else {
    if (received.byteLength !== descriptor.bytes || received.byteLength > MAX_COMPRESSED_BYTES) {
      throw new Error("feature tape compressed block mismatch");
    }
    if (receivedIdentity !== descriptor.sha256) {
      throw new Error("feature tape compressed block mismatch");
    }
    raw = await decompressGzipCapped(received, descriptor.uncompressed_bytes);
  }
  if (await sha256Hex(raw) !== descriptor.uncompressed_sha256) {
    throw new Error("feature tape uncompressed block mismatch");
  }
  const rows = decodeBlockRows(raw, descriptor, manifest);
  let previousKey: string | null = null;
  for (const row of rows) {
    const key = `${row.session}\u0000${manifest.codes[row.symbolIndex]}`;
    if (previousKey !== null && key <= previousKey) {
      throw new Error("feature tape decoded rows are not ordered and unique");
    }
    previousKey = key;
  }
  return { descriptor, rows };
}

export async function decodeShorttermFeatureTapeBlock(
  handle: ShorttermFeatureTapeHandle,
  blockIndex: number,
  loadBlock: ShorttermFeatureTapeBlockLoader,
): Promise<DecodedShorttermFeatureTapeBlock> {
  const manifest = assertValidatedHandle(handle);
  const { descriptor, rows } = await loadVerifiedRows(handle, blockIndex, loadBlock);
  return { descriptor, simulationBase: adaptRowsToSimulationBase(manifest, rows) };
}

async function decodeShorttermFeatureTapeStreamBlock(
  handle: ShorttermFeatureTapeHandle,
  blockIndex: number,
  loadBlock: ShorttermFeatureTapeBlockLoader,
): Promise<CanonicalSimulationRowBlock> {
  const manifest = assertValidatedHandle(handle);
  const { descriptor, rows } = await loadVerifiedRows(handle, blockIndex, loadBlock);
  return adaptRowsToStreamBlock(manifest, descriptor, rows);
}

export function createPinnedShorttermFeatureTapeStreamProvider(
  handle: ShorttermFeatureTapeHandle,
  loadBlock: ShorttermFeatureTapeBlockLoader,
): ShorttermSimulationBlockProvider & { readonly runtimeConnected: false } {
  const manifest = assertValidatedHandle(handle);
  if (handle.inspectionMode !== "pinned") {
    throw new Error("feature tape stream provider requires a pinned handle");
  }
  const metadata: CanonicalSimulationStreamMetadata = deepFreeze({
    schema_version: manifest.base_identity.schema_version,
    max_window: "1y",
    base_id: manifest.base_identity.base_id,
    symbol_meta: manifest.symbol_meta,
    sessions: manifest.sessions,
    blocks: manifest.blocks.map(({ index, sessions }) => ({ index, sessions })),
    meta: manifest.simulation_meta,
  });
  return Object.freeze({
    runtimeConnected: false as const,
    metadata,
    readBlock: (index: number) => decodeShorttermFeatureTapeStreamBlock(
      handle,
      index,
      loadBlock,
    ),
  });
}

/** Decode selected blocks without retaining rows from earlier blocks. */
export async function* decodeShorttermFeatureTapeBlocks(
  handle: ShorttermFeatureTapeHandle,
  loadBlock: ShorttermFeatureTapeBlockLoader,
  blockIndexes?: Iterable<number>,
): AsyncGenerator<DecodedShorttermFeatureTapeBlock> {
  const manifest = assertValidatedHandle(handle);
  const indexes = blockIndexes ?? manifest.blocks.map(({ index }) => index);
  for (const index of indexes) {
    yield await decodeShorttermFeatureTapeBlock(handle, index, loadBlock);
  }
}
