import {
  createPinnedShorttermFeatureTapeStreamProvider,
  openPinnedShorttermFeatureTape,
  type ShorttermFeatureTapeBaseIdentity,
  type ShorttermFeatureTapeBlockDescriptor,
} from "../simulation/shorttermFeatureTape.js";
import { createPartitionedShorttermSimulationProvider } from "../simulation/shorttermFeatureTapeSet.js";
import type { CanonicalSimulationStreamMetadata } from "../simulation/shorttermSimulationStreamingEngine.js";
import type { ShorttermFeatureTapePreviewWorkerSource } from "../simulation/shorttermSimulationWorkerClient.js";

const DESCRIPTOR_SCHEMA = "public-shortterm-feature-tape-set-v1";
const DELIVERY = "pages-feature-tape-set-v1";
const SET_SCHEMA = "shortterm-feature-tape-set-v1";
const SET_AUTHORITY = "research_only_runtime_disconnected";
const SHA256 = /^[0-9a-f]{64}$/;
const MAX_OBJECTS = 128;
const MAX_OBJECT_BYTES = 64 * 1024 * 1024;
const MAX_GLOBAL_UNIVERSE = 2_500;
const MAX_PARTITIONS = 4;

type JsonObject = Record<string, unknown>;
type ObjectDescriptor = {
  relative_path: string;
  path: string;
  bytes: number;
  sha256: string;
};

type PublicFeatureTapeSetDescriptor = JsonObject & {
  schema_version: typeof DESCRIPTOR_SCHEMA;
  delivery: typeof DELIVERY;
  public_simulation_only: true;
  orders_authorized: false;
  set_id: string;
  universe_count: number;
  membership_fingerprint: string;
  session_count: number;
  row_count: number;
  partition_count: number;
  partition_semantics: "storage_only_global_session_reducer_required";
  objects: ObjectDescriptor[];
  descriptor_id: string;
};

type SetPartition = {
  index: number;
  path: string;
  tape_id: string;
  universe_count: number;
  ordered_codes_sha256: string;
  row_count: number;
};

type FeatureTapeSetManifest = JsonObject & {
  schema_version: typeof SET_SCHEMA;
  authority_contract: typeof SET_AUTHORITY;
  research_only: true;
  live_authority: false;
  activation_allowed: false;
  partition_semantics: "storage_only_global_session_reducer_required";
  universe_count: number;
  session_count: number;
  row_count: number;
  ordered_codes_sha256: string;
  global_base_identity: ShorttermFeatureTapeBaseIdentity;
  global_simulation_meta: CanonicalSimulationStreamMetadata["meta"];
  global_symbol_meta: CanonicalSimulationStreamMetadata["symbol_meta"];
  sessions: string[];
  blocks: CanonicalSimulationStreamMetadata["blocks"];
  partitions: SetPartition[];
  manifest_identity_payload: string;
  set_id: string;
};

type StaticManifest = {
  simulation_feature_tape_set?: unknown;
};

function object(value: unknown, label: string): JsonObject {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    throw new Error(`${label} must be an object`);
  }
  return value as JsonObject;
}

function exactKeys(value: JsonObject, keys: readonly string[], label: string) {
  const actual = Object.keys(value).sort();
  const expected = [...keys].sort();
  if (actual.length !== expected.length || actual.some((key, index) => key !== expected[index])) {
    throw new Error(`${label} fields are not exact`);
  }
}

function integer(value: unknown, label: string, maximum: number) {
  if (!Number.isSafeInteger(value) || Number(value) < 1 || Number(value) > maximum) {
    throw new Error(`${label} is invalid`);
  }
  return Number(value);
}

function hex(value: unknown, label: string) {
  if (typeof value !== "string" || !SHA256.test(value)) throw new Error(`${label} is invalid`);
  return value;
}

function safePath(value: unknown, label: string) {
  if (typeof value !== "string" || !value || value.startsWith("/") || value.includes("\\")) {
    throw new Error(`${label} is invalid`);
  }
  const parts = value.split("/");
  if (parts.some((part) => !part || part === "." || part === "..")) {
    throw new Error(`${label} is unsafe`);
  }
  return value;
}

function canonicalJson(value: unknown): string {
  if (value === null || typeof value === "boolean" || typeof value === "string") {
    return JSON.stringify(value);
  }
  if (typeof value === "number") {
    if (!Number.isFinite(value)) throw new Error("feature tape set contains a non-finite number");
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(",")}]`;
  const row = object(value, "feature tape set canonical value");
  return `{${Object.keys(row).sort().map((key) => `${JSON.stringify(key)}:${canonicalJson(row[key])}`).join(",")}}`;
}

function semanticEqual(left: unknown, right: unknown): boolean {
  if (typeof left !== typeof right) return false;
  if (left === null || right === null || typeof left !== "object") return Object.is(left, right);
  if (Array.isArray(left) || Array.isArray(right)) {
    return Array.isArray(left) && Array.isArray(right)
      && left.length === right.length
      && left.every((item, index) => semanticEqual(item, right[index]));
  }
  const leftRow = left as JsonObject;
  const rightRow = right as JsonObject;
  const leftKeys = Object.keys(leftRow).sort();
  const rightKeys = Object.keys(rightRow).sort();
  return leftKeys.length === rightKeys.length
    && leftKeys.every((key, index) => key === rightKeys[index]
      && semanticEqual(leftRow[key], rightRow[key]));
}

async function digest(bytes: Uint8Array | string) {
  const raw = typeof bytes === "string" ? new TextEncoder().encode(bytes) : bytes;
  const copy = Uint8Array.from(raw);
  return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", copy.buffer)))
    .map((value) => value.toString(16).padStart(2, "0"))
    .join("");
}

async function fetchBytes(
  path: string,
  expected: ObjectDescriptor,
  signal?: AbortSignal,
  transportDecoded?: Pick<ShorttermFeatureTapeBlockDescriptor, "uncompressed_bytes" | "uncompressed_sha256">,
) {
  const response = await fetch(`/${path}`, { cache: "force-cache", signal });
  if (!response.ok) throw new Error(`Feature tape set object request failed: ${response.status}`);
  const raw = await response.arrayBuffer();
  const bytes = new Uint8Array(raw);
  const identity = await digest(bytes);
  const compressedMatches = raw.byteLength === expected.bytes && identity === expected.sha256;
  const decodedMatches = transportDecoded !== undefined
    && raw.byteLength === transportDecoded.uncompressed_bytes
    && identity === transportDecoded.uncompressed_sha256;
  if (!compressedMatches && !decodedMatches) {
    throw new Error("Feature tape set object identity mismatch");
  }
  return bytes;
}

async function parseDescriptor(value: unknown): Promise<PublicFeatureTapeSetDescriptor> {
  const row = { ...object(value, "feature tape set descriptor") };
  exactKeys(row, [
    "schema_version", "delivery", "public_simulation_only", "orders_authorized",
    "set_id", "active_universe_artifact_id", "source_shadow_artifact_fingerprint",
    "universe_count", "membership_fingerprint", "session_count", "row_count",
    "partition_count", "partition_semantics", "objects", "descriptor_id",
    ...(Object.prototype.hasOwnProperty.call(row, "feature_tape_schema_version") ? ["feature_tape_schema_version"] : []),
  ], "feature tape set descriptor");
  const descriptorId = hex(row.descriptor_id, "feature tape set descriptor id");
  const body = { ...row };
  delete body.descriptor_id;
  if (
    descriptorId !== await digest(canonicalJson(body))
    || row.schema_version !== DESCRIPTOR_SCHEMA
    || row.delivery !== DELIVERY
    || row.public_simulation_only !== true
    || row.orders_authorized !== false
    || (row.feature_tape_schema_version !== undefined
      && !["shortterm-feature-tape-v1", "shortterm-feature-tape-v2"].includes(String(row.feature_tape_schema_version)))
    || row.partition_semantics !== "storage_only_global_session_reducer_required"
  ) throw new Error("Feature tape set descriptor identity mismatch");
  const setId = hex(row.set_id, "feature tape set id");
  const universeCount = integer(row.universe_count, "feature tape set universe", MAX_GLOBAL_UNIVERSE);
  const partitionCount = integer(row.partition_count, "feature tape set partitions", MAX_PARTITIONS);
  const rawObjects = row.objects;
  if (!Array.isArray(rawObjects) || rawObjects.length < 2 || rawObjects.length > MAX_OBJECTS) {
    throw new Error("Feature tape set object inventory is invalid");
  }
  const objects = rawObjects.map((value) => {
    const item = { ...object(value, "feature tape set object") };
    exactKeys(item, ["relative_path", "path", "bytes", "sha256"], "feature tape set object");
    const relative = safePath(item.relative_path, "feature tape set relative path");
    const path = safePath(item.path, "feature tape set public path");
    if (path !== `data/simulation/feature-tape-sets/${setId}/${relative}`) {
      throw new Error("Feature tape set public object path mismatch");
    }
    return {
      relative_path: relative,
      path,
      bytes: integer(item.bytes, "feature tape set object bytes", MAX_OBJECT_BYTES),
      sha256: hex(item.sha256, "feature tape set object sha256"),
    };
  });
  if (new Set(objects.map((item) => item.relative_path)).size !== objects.length
    || objects[0]?.relative_path !== "manifest.json") {
    throw new Error("Feature tape set object inventory is not exact");
  }
  return {
    ...row,
    descriptor_id: descriptorId,
    set_id: setId,
    universe_count: universeCount,
    membership_fingerprint: hex(row.membership_fingerprint, "feature tape set membership"),
    session_count: integer(row.session_count, "feature tape set sessions", 252),
    row_count: integer(row.row_count, "feature tape set rows", 1_000_000),
    partition_count: partitionCount,
    objects,
  } as PublicFeatureTapeSetDescriptor;
}

async function parseSetManifest(
  bytes: Uint8Array,
  descriptor: PublicFeatureTapeSetDescriptor,
): Promise<FeatureTapeSetManifest> {
  let parsed: JsonObject;
  try {
    parsed = object(JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes)), "feature tape set manifest");
  } catch {
    throw new Error("Feature tape set manifest is unreadable");
  }
  const identityPayload = parsed.manifest_identity_payload;
  const setId = parsed.set_id;
  const body = { ...parsed };
  delete body.manifest_identity_payload;
  delete body.set_id;
  let identityBody: unknown;
  try {
    identityBody = JSON.parse(String(identityPayload));
  } catch {
    throw new Error("Feature tape set manifest identity is unreadable");
  }
  if (
    typeof identityPayload !== "string"
    || setId !== descriptor.set_id
    || await digest(identityPayload) !== setId
    || !semanticEqual(identityBody, body)
    || body.schema_version !== SET_SCHEMA
    || body.authority_contract !== SET_AUTHORITY
    || body.research_only !== true
    || body.live_authority !== false
    || body.activation_allowed !== false
    || body.partition_semantics !== "storage_only_global_session_reducer_required"
    || body.universe_count !== descriptor.universe_count
    || body.ordered_codes_sha256 !== descriptor.membership_fingerprint
    || body.feature_tape_schema_version !== descriptor.feature_tape_schema_version
  ) throw new Error("Feature tape set manifest contract mismatch");
  const partitions = body.partitions;
  if (!Array.isArray(partitions) || partitions.length !== descriptor.partition_count) {
    throw new Error("Feature tape set partition inventory mismatch");
  }
  return parsed as FeatureTapeSetManifest;
}

export async function fetchStaticShorttermFeatureTapeSet(
  signal?: AbortSignal,
): Promise<ShorttermFeatureTapePreviewWorkerSource | null> {
  const manifestResponse = await fetch("/data/manifest.json", {
    cache: "no-store",
    headers: { Accept: "application/json" },
    signal,
  });
  if (!manifestResponse.ok) return null;
  const staticManifest = await manifestResponse.json() as StaticManifest;
  if (!staticManifest.simulation_feature_tape_set) return null;
  const descriptor = await parseDescriptor(staticManifest.simulation_feature_tape_set);
  const objects = new Map(descriptor.objects.map((item) => [item.relative_path, item]));
  const setObject = objects.get("manifest.json");
  if (!setObject) throw new Error("Feature tape set manifest object is missing");
  const setManifest = await parseSetManifest(
    await fetchBytes(setObject.path, setObject, signal),
    descriptor,
  );
  const providers = [];
  for (const rawPartition of setManifest.partitions) {
    const partition = object(rawPartition, "feature tape set partition") as SetPartition;
    const expectedPath = `partitions/part-${String(partition.index).padStart(4, "0")}`;
    if (partition.path !== expectedPath || !SHA256.test(partition.tape_id)) {
      throw new Error("Feature tape set partition descriptor is invalid");
    }
    const manifestRelative = `${partition.path}/manifest.json`;
    const childObject = objects.get(manifestRelative);
    if (!childObject) throw new Error("Feature tape set child manifest is missing");
    const childBytes = await fetchBytes(childObject.path, childObject, signal);
    let childJson: JsonObject;
    try {
      childJson = object(JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(childBytes)), "feature tape child manifest");
    } catch {
      throw new Error("Feature tape set child manifest is unreadable");
    }
    const handle = await openPinnedShorttermFeatureTape({
      manifest: childBytes,
      expectedTapeId: partition.tape_id,
      expectedBaseIdentity: object(childJson.base_identity, "feature tape child base identity"),
    });
    providers.push(createPinnedShorttermFeatureTapeStreamProvider(handle, async (
      block: Readonly<ShorttermFeatureTapeBlockDescriptor>,
    ) => {
      const relative = `${partition.path}/${block.path}`;
      const source = objects.get(relative);
      if (!source) throw new Error("Feature tape set block is missing");
      return fetchBytes(source.path, source, undefined, block);
    }));
  }
  const metadata: CanonicalSimulationStreamMetadata = {
    schema_version: setManifest.global_base_identity.schema_version,
    max_window: "1y",
    base_id: setManifest.global_base_identity.base_id,
    symbol_meta: setManifest.global_symbol_meta,
    sessions: setManifest.sessions,
    blocks: setManifest.blocks,
    meta: setManifest.global_simulation_meta,
  };
  const provider = createPartitionedShorttermSimulationProvider(metadata, providers);
  return Object.freeze({
    identity: descriptor.set_id,
    runtimeConnected: false as const,
    provider,
  });
}
