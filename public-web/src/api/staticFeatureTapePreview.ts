import {
  createPinnedShorttermFeatureTapeStreamProvider,
  openPinnedShorttermFeatureTape,
  type ShorttermFeatureTapeBaseIdentity,
  type ShorttermFeatureTapeHandle,
  type ShorttermFeatureTapeManifest,
} from "../simulation/shorttermFeatureTape.js";

// Additive preview-only loader. It is intentionally not imported by the
// production static replay loader, simulation worker, or UI yet.
export const STATIC_FEATURE_TAPE_PREVIEW_RUNTIME_CONNECTED = false;
export const STATIC_FEATURE_TAPE_PREVIEW_DELIVERY = "r2-feature-tape-preview-v3";
export const STATIC_FEATURE_TAPE_R2_ORIGIN = "https://data.kstockclock.com";

const RELEASE_SCHEMA = "public-r2-feature-tape-release-v3";
const PREVIEW_DESCRIPTOR_SCHEMA = "simulation-feature-tape-preview-v1";
const OBJECT_PREFIX = "previews/feature-tape";
const PAGES_PREFIX = "data/preview/feature-tape";
const MANIFEST_PATH = "manifest.json";
const BUILD_RECEIPT_PATH = "build-receipt.json";
const RELEASE_RECEIPT_PATH = "release-receipt.json";
const MAX_MANIFEST_BYTES = 2 * 1024 * 1024;
const MAX_COMPRESSED_BLOCK_BYTES = 32 * 1024 * 1024;
const MAX_UNCOMPRESSED_BLOCK_BYTES = 64 * 1024 * 1024;
const MAX_BUILD_RECEIPT_BYTES = 2 * 1024 * 1024;
const MAX_RELEASE_RECEIPT_BYTES = 512 * 1024;
const MAX_CACHE_ENTRIES = 3;
const MAX_CACHE_BYTES = 32 * 1024 * 1024;
const SHA256 = /^[0-9a-f]{64}$/;
const BLOCK_PATH = /^blocks\/block-([0-9]{4})\.bin\.gz$/;
const utf8Fatal = new TextDecoder("utf-8", { fatal: true });

type JsonObject = Record<string, unknown>;
type FetchLike = typeof globalThis.fetch;
type StaticFeatureTapeTransportDescriptor = {
  object_key: string;
  pages_mirror_path: string;
  bytes: number;
  sha256: string;
};

const RECEIPT_KEYS = [
  "schema_version", "delivery", "base_identity", "simulation_meta", "tape_id",
  "build_receipt_id", "build_evidence", "universe_count", "session_count",
  "block_count", "source_objects", "safety", "release_id", "release_digest",
  "objects", "object_count", "receipt_object_key", "receipt_pages_mirror_path",
  "publication_order", "receipt_id",
] as const;
const SOURCE_KEYS = [
  "kind", "source_relative_path", "content_encoding", "bytes", "sha256",
  "uncompressed_bytes", "uncompressed_sha256",
] as const;
const OBJECT_KEYS = [...SOURCE_KEYS, "object_key", "pages_mirror_path"] as const;
const SAFETY_KEYS = [
  "authority_contract", "preview_only", "runtime_connected", "network_calls",
  "upload_allowed", "delete_allowed", "site_switch_allowed",
  "production_activation_allowed", "maximum_universe_count",
] as const;
const BUILD_EVIDENCE_KEYS = [
  "selected_profile_id", "selected_profile_sha256", "profile_window_sessions", "parity",
] as const;
const PARITY_KEYS = [
  "row_count", "source_projection_sha256", "tape_projection_sha256",
  "selected_profile_result_sha256",
] as const;
const PREVIEW_DESCRIPTOR_KEYS = [
  "schema_version", "delivery", "authority_contract", "preview_only",
  "activation_allowed", "runtime_connected", "release_id", "release_digest",
  "receipt_id", "tape_id", "build_receipt_id", "base_identity",
  "simulation_meta", "build_evidence", "receipt", "objects", "publication_order",
] as const;
const RECEIPT_REFERENCE_KEYS = [
  "object_key", "pages_mirror_path", "bytes", "sha256",
] as const;

export type StaticFeatureTapeSourceDescriptor = {
  kind: "feature-tape-manifest" | "feature-tape-block" | "feature-tape-build-receipt";
  source_relative_path: string;
  content_encoding: "identity" | "gzip";
  bytes: number;
  sha256: string;
  uncompressed_bytes: number;
  uncompressed_sha256: string;
};

export type StaticFeatureTapeObjectDescriptor = StaticFeatureTapeSourceDescriptor & {
  object_key: string;
  pages_mirror_path: string;
};

export type StaticFeatureTapePreviewReceipt = JsonObject & {
  schema_version: typeof RELEASE_SCHEMA;
  delivery: typeof STATIC_FEATURE_TAPE_PREVIEW_DELIVERY;
  base_identity: ShorttermFeatureTapeBaseIdentity;
  simulation_meta: JsonObject;
  tape_id: string;
  build_receipt_id: string;
  universe_count: number;
  session_count: number;
  block_count: number;
  source_objects: StaticFeatureTapeSourceDescriptor[];
  release_id: string;
  release_digest: string;
  objects: StaticFeatureTapeObjectDescriptor[];
  object_count: number;
  receipt_object_key: string;
  receipt_pages_mirror_path: string;
  publication_order: string[];
  receipt_id: string;
};

export type StaticFeatureTapeReceiptReference = {
  object_key: string;
  pages_mirror_path: string;
  bytes: number;
  sha256: string;
};

export type StaticFeatureTapePreviewManifestDescriptor = JsonObject & {
  schema_version: typeof PREVIEW_DESCRIPTOR_SCHEMA;
  delivery: typeof STATIC_FEATURE_TAPE_PREVIEW_DELIVERY;
  authority_contract: "public_preview_research_only";
  preview_only: true;
  activation_allowed: false;
  runtime_connected: false;
  release_id: string;
  release_digest: string;
  receipt_id: string;
  tape_id: string;
  build_receipt_id: string;
  base_identity: ShorttermFeatureTapeBaseIdentity;
  simulation_meta: JsonObject;
  build_evidence: JsonObject;
  receipt: StaticFeatureTapeReceiptReference;
  objects: StaticFeatureTapeObjectDescriptor[];
  publication_order: string[];
};

export type StaticFeatureTapePreviewWorkerSource = {
  readonly delivery: typeof STATIC_FEATURE_TAPE_PREVIEW_DELIVERY;
  readonly identity: string;
  readonly descriptor: StaticFeatureTapePreviewManifestDescriptor;
  readonly receipt: StaticFeatureTapePreviewReceipt;
  readonly manifestBytes: Uint8Array;
  readonly r2Origin: string;
};

export type StaticFeatureTapePreviewSource = {
  readonly identity: string;
  readonly descriptor: StaticFeatureTapePreviewManifestDescriptor;
  readonly receipt: StaticFeatureTapePreviewReceipt;
  readonly handle: ShorttermFeatureTapeHandle;
  readonly provider: ReturnType<typeof createPinnedShorttermFeatureTapeStreamProvider>;
  readonly workerSource: StaticFeatureTapePreviewWorkerSource;
  readonly runtimeConnected: false;
};

export type OpenStaticFeatureTapePreviewOptions = {
  signal?: AbortSignal;
  fetchImpl?: FetchLike;
  r2Origin?: string;
};

function record(value: unknown, label: string): JsonObject {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    throw new Error(`${label} must be an object`);
  }
  return value as JsonObject;
}

function exactKeys(value: JsonObject, keys: readonly string[], label: string): void {
  const actual = Object.keys(value).sort();
  const expected = [...keys].sort();
  if (actual.length !== expected.length || actual.some((key, index) => key !== expected[index])) {
    throw new Error(`${label} fields are not exact`);
  }
}

function positiveInteger(value: unknown, label: string, maximum = Number.MAX_SAFE_INTEGER): number {
  if (!Number.isSafeInteger(value) || (value as number) < 1 || (value as number) > maximum) {
    throw new Error(`${label} is invalid`);
  }
  return value as number;
}

function sha256(value: unknown, label: string): string {
  if (typeof value !== "string" || !SHA256.test(value)) throw new Error(`${label} is invalid`);
  return value;
}

function nonempty(value: unknown, label: string): string {
  if (typeof value !== "string" || !value) throw new Error(`${label} is invalid`);
  return value;
}

function semanticEqual(left: unknown, right: unknown): boolean {
  if (typeof left !== typeof right) return false;
  if (typeof left === "number") return Object.is(left, right);
  if (left === null || right === null || typeof left !== "object") return left === right;
  if (Array.isArray(left) || Array.isArray(right)) {
    return Array.isArray(left) && Array.isArray(right)
      && left.length === right.length
      && left.every((item, index) => semanticEqual(item, right[index]));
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
  if (ArrayBuffer.isView(value)) return value;
  if (value !== null && typeof value === "object" && !Object.isFrozen(value)) {
    Object.freeze(value);
    for (const child of Object.values(value as JsonObject)) deepFreeze(child);
  }
  return value;
}

function parseSourceDescriptor(value: unknown, withPaths: false): StaticFeatureTapeSourceDescriptor;
function parseSourceDescriptor(value: unknown, withPaths: true): StaticFeatureTapeObjectDescriptor;
function parseSourceDescriptor(
  value: unknown,
  withPaths: boolean,
): StaticFeatureTapeSourceDescriptor | StaticFeatureTapeObjectDescriptor {
  const source = { ...record(value, "feature tape release object") };
  exactKeys(source, withPaths ? OBJECT_KEYS : SOURCE_KEYS, "feature tape release object");
  const kind = source.kind;
  if (![
    "feature-tape-manifest", "feature-tape-block", "feature-tape-build-receipt",
  ].includes(String(kind))) throw new Error("feature tape release object kind is invalid");
  const path = nonempty(source.source_relative_path, "feature tape release source path");
  if (path.includes("\\") || path.startsWith("/") || path.split("/").some(
    (part) => !part || part === "." || part === "..",
  )) throw new Error("feature tape release source path is unsafe");
  const isBlock = kind === "feature-tape-block";
  if ((kind === "feature-tape-manifest" && path !== MANIFEST_PATH)
    || (kind === "feature-tape-build-receipt" && path !== BUILD_RECEIPT_PATH)
    || (isBlock && !BLOCK_PATH.test(path))) {
    throw new Error("feature tape release object kind/path mismatch");
  }
  if (source.content_encoding !== (isBlock ? "gzip" : "identity")) {
    throw new Error("feature tape release object encoding is invalid");
  }
  const byteMaximum = isBlock
    ? MAX_COMPRESSED_BLOCK_BYTES
    : (kind === "feature-tape-manifest" ? MAX_MANIFEST_BYTES : MAX_BUILD_RECEIPT_BYTES);
  const rawMaximum = isBlock ? MAX_UNCOMPRESSED_BLOCK_BYTES : byteMaximum;
  const parsed: StaticFeatureTapeSourceDescriptor = {
    kind: kind as StaticFeatureTapeSourceDescriptor["kind"],
    source_relative_path: path,
    content_encoding: source.content_encoding as StaticFeatureTapeSourceDescriptor["content_encoding"],
    bytes: positiveInteger(source.bytes, "feature tape release object bytes", byteMaximum),
    sha256: sha256(source.sha256, "feature tape release object sha256"),
    uncompressed_bytes: positiveInteger(
      source.uncompressed_bytes,
      "feature tape release object uncompressed bytes",
      rawMaximum,
    ),
    uncompressed_sha256: sha256(
      source.uncompressed_sha256,
      "feature tape release object uncompressed sha256",
    ),
  };
  if (!isBlock && (parsed.uncompressed_bytes !== parsed.bytes
    || parsed.uncompressed_sha256 !== parsed.sha256)) {
    throw new Error("feature tape identity object byte contract is invalid");
  }
  if (!withPaths) return parsed;
  return {
    ...parsed,
    object_key: nonempty(source.object_key, "feature tape release object key"),
    pages_mirror_path: nonempty(
      source.pages_mirror_path,
      "feature tape release Pages path",
    ),
  };
}

function parseSafety(value: unknown): JsonObject {
  const safety = { ...record(value, "feature tape release safety") };
  exactKeys(safety, SAFETY_KEYS, "feature tape release safety");
  const expected: JsonObject = {
    authority_contract: "research_only_runtime_disconnected",
    preview_only: true,
    runtime_connected: false,
    network_calls: 0,
    upload_allowed: false,
    delete_allowed: false,
    site_switch_allowed: false,
    production_activation_allowed: false,
    maximum_universe_count: 1_000,
  };
  if (!semanticEqual(safety, expected)) throw new Error("feature tape release safety is invalid");
  return safety;
}

function parseBuildEvidence(value: unknown): JsonObject {
  const evidence = { ...record(value, "feature tape build evidence") };
  exactKeys(evidence, BUILD_EVIDENCE_KEYS, "feature tape build evidence");
  nonempty(evidence.selected_profile_id, "feature tape selected profile id");
  sha256(evidence.selected_profile_sha256, "feature tape selected profile sha256");
  positiveInteger(evidence.profile_window_sessions, "feature tape profile window", 252);
  const parity = { ...record(evidence.parity, "feature tape parity evidence") };
  exactKeys(parity, PARITY_KEYS, "feature tape parity evidence");
  positiveInteger(parity.row_count, "feature tape parity row count");
  sha256(parity.source_projection_sha256, "feature tape source projection sha256");
  sha256(parity.tape_projection_sha256, "feature tape projection sha256");
  sha256(parity.selected_profile_result_sha256, "feature tape result sha256");
  return { ...evidence, parity };
}

export function parseStaticFeatureTapePreviewManifestDescriptor(
  value: unknown,
): StaticFeatureTapePreviewManifestDescriptor {
  const descriptor = { ...record(value, "feature tape preview descriptor") };
  exactKeys(descriptor, PREVIEW_DESCRIPTOR_KEYS, "feature tape preview descriptor");
  if (descriptor.schema_version !== PREVIEW_DESCRIPTOR_SCHEMA
    || descriptor.delivery !== STATIC_FEATURE_TAPE_PREVIEW_DELIVERY
    || descriptor.authority_contract !== "public_preview_research_only"
    || descriptor.preview_only !== true
    || descriptor.activation_allowed !== false
    || descriptor.runtime_connected !== false) {
    throw new Error("feature tape preview descriptor contract is invalid");
  }
  const releaseId = sha256(descriptor.release_id, "feature tape descriptor release id");
  if (descriptor.release_digest !== releaseId) {
    throw new Error("feature tape descriptor release digest mismatch");
  }
  const receiptId = sha256(descriptor.receipt_id, "feature tape descriptor receipt id");
  const tapeId = sha256(descriptor.tape_id, "feature tape descriptor tape id");
  const buildReceiptId = sha256(
    descriptor.build_receipt_id,
    "feature tape descriptor build receipt id",
  );
  const baseIdentity = {
    ...record(descriptor.base_identity, "feature tape descriptor base identity"),
  } as ShorttermFeatureTapeBaseIdentity;
  const simulationMeta = {
    ...record(descriptor.simulation_meta, "feature tape descriptor simulation meta"),
  };
  if (baseIdentity.base_id === undefined
    || simulationMeta.base_id !== baseIdentity.base_id
    || simulationMeta.universe_count !== baseIdentity.universe_count) {
    throw new Error("feature tape descriptor simulation identity mismatch");
  }
  const buildEvidence = parseBuildEvidence(descriptor.build_evidence);
  const receiptReference = { ...record(descriptor.receipt, "feature tape receipt reference") };
  exactKeys(receiptReference, RECEIPT_REFERENCE_KEYS, "feature tape receipt reference");
  const expectedReceiptKey = `${OBJECT_PREFIX}/${releaseId}/${RELEASE_RECEIPT_PATH}`;
  const expectedReceiptPages = `${PAGES_PREFIX}/${releaseId}/${RELEASE_RECEIPT_PATH}`;
  const receipt: StaticFeatureTapeReceiptReference = {
    object_key: nonempty(receiptReference.object_key, "feature tape receipt object key"),
    pages_mirror_path: nonempty(
      receiptReference.pages_mirror_path,
      "feature tape receipt Pages path",
    ),
    bytes: positiveInteger(
      receiptReference.bytes,
      "feature tape receipt bytes",
      MAX_RELEASE_RECEIPT_BYTES,
    ),
    sha256: sha256(receiptReference.sha256, "feature tape receipt raw sha256"),
  };
  if (receipt.object_key !== expectedReceiptKey
    || receipt.pages_mirror_path !== expectedReceiptPages) {
    throw new Error("feature tape descriptor receipt path mapping is invalid");
  }
  if (!Array.isArray(descriptor.objects) || descriptor.objects.length < 3) {
    throw new Error("feature tape descriptor object inventory is invalid");
  }
  const objects = descriptor.objects.map((item) => parseSourceDescriptor(item, true));
  const blockCount = objects.length - 2;
  objects.forEach((object, index) => {
    const expectedKind = index === 0
      ? "feature-tape-manifest"
      : (index === objects.length - 1 ? "feature-tape-build-receipt" : "feature-tape-block");
    const expectedObjectKey = `${OBJECT_PREFIX}/${releaseId}/${object.source_relative_path}`;
    const expectedPagesPath = `${PAGES_PREFIX}/${releaseId}/${object.source_relative_path}`;
    if (object.kind !== expectedKind
      || object.object_key !== expectedObjectKey
      || object.pages_mirror_path !== expectedPagesPath) {
      throw new Error("feature tape descriptor object mapping is invalid");
    }
    if (object.kind === "feature-tape-block") {
      const match = BLOCK_PATH.exec(object.source_relative_path);
      if (!match || Number(match[1]) !== index - 1) {
        throw new Error("feature tape descriptor block order is invalid");
      }
    }
  });
  if (blockCount < 1) throw new Error("feature tape descriptor block inventory is empty");
  const publicationOrder = objects.map((object) => object.object_key);
  publicationOrder.push(expectedReceiptKey);
  if (!semanticEqual(descriptor.publication_order, publicationOrder)) {
    throw new Error("feature tape descriptor publication order is invalid");
  }
  return deepFreeze({
    ...descriptor,
    schema_version: PREVIEW_DESCRIPTOR_SCHEMA,
    delivery: STATIC_FEATURE_TAPE_PREVIEW_DELIVERY,
    authority_contract: "public_preview_research_only",
    preview_only: true,
    activation_allowed: false,
    runtime_connected: false,
    release_id: releaseId,
    release_digest: releaseId,
    receipt_id: receiptId,
    tape_id: tapeId,
    build_receipt_id: buildReceiptId,
    base_identity: baseIdentity,
    simulation_meta: simulationMeta,
    build_evidence: buildEvidence,
    receipt,
    objects,
    publication_order: publicationOrder,
  }) as StaticFeatureTapePreviewManifestDescriptor;
}

export function parseStaticFeatureTapePreviewReceipt(value: unknown): StaticFeatureTapePreviewReceipt {
  const receipt = { ...record(value, "feature tape preview receipt") };
  exactKeys(receipt, RECEIPT_KEYS, "feature tape preview receipt");
  if (receipt.schema_version !== RELEASE_SCHEMA
    || receipt.delivery !== STATIC_FEATURE_TAPE_PREVIEW_DELIVERY) {
    throw new Error("feature tape preview receipt contract is invalid");
  }
  const releaseId = sha256(receipt.release_id, "feature tape release id");
  if (receipt.release_digest !== releaseId) throw new Error("feature tape release digest mismatch");
  const tapeId = sha256(receipt.tape_id, "feature tape tape id");
  const buildReceiptId = sha256(receipt.build_receipt_id, "feature tape build receipt id");
  sha256(receipt.receipt_id, "feature tape receipt id");
  const universeCount = positiveInteger(receipt.universe_count, "feature tape universe count", 1_000);
  const sessionCount = positiveInteger(receipt.session_count, "feature tape session count", 252);
  const blockCount = positiveInteger(receipt.block_count, "feature tape block count", 252);
  const baseIdentity = {
    ...record(receipt.base_identity, "feature tape base identity"),
  } as ShorttermFeatureTapeBaseIdentity;
  const simulationMeta = { ...record(receipt.simulation_meta, "feature tape simulation meta") };
  const safety = parseSafety(receipt.safety);
  const buildEvidence = parseBuildEvidence(receipt.build_evidence);
  if (baseIdentity.base_id === undefined || baseIdentity.universe_count !== universeCount) {
    throw new Error("feature tape receipt base identity mismatch");
  }
  if (simulationMeta.base_id !== baseIdentity.base_id
    || simulationMeta.universe_count !== universeCount) {
    throw new Error("feature tape receipt simulation meta mismatch");
  }
  if (!Array.isArray(receipt.source_objects) || !Array.isArray(receipt.objects)) {
    throw new Error("feature tape release inventory is invalid");
  }
  const sourceObjects = receipt.source_objects.map((item) => parseSourceDescriptor(item, false));
  const objects = receipt.objects.map((item) => parseSourceDescriptor(item, true));
  if (positiveInteger(receipt.object_count, "feature tape object count") !== objects.length
    || sourceObjects.length !== objects.length
    || objects.length !== blockCount + 2) {
    throw new Error("feature tape release inventory count mismatch");
  }
  const expectedKinds = [
    "feature-tape-manifest",
    ...Array.from({ length: blockCount }, () => "feature-tape-block"),
    "feature-tape-build-receipt",
  ];
  objects.forEach((descriptor, index) => {
    if (descriptor.kind !== expectedKinds[index]
      || !semanticEqual(sourceObjects[index], {
        kind: descriptor.kind,
        source_relative_path: descriptor.source_relative_path,
        content_encoding: descriptor.content_encoding,
        bytes: descriptor.bytes,
        sha256: descriptor.sha256,
        uncompressed_bytes: descriptor.uncompressed_bytes,
        uncompressed_sha256: descriptor.uncompressed_sha256,
      })) throw new Error("feature tape source/object inventory mismatch");
    const expectedObjectKey = `${OBJECT_PREFIX}/${releaseId}/${descriptor.source_relative_path}`;
    const expectedPagesPath = `${PAGES_PREFIX}/${releaseId}/${descriptor.source_relative_path}`;
    if (descriptor.object_key !== expectedObjectKey
      || descriptor.pages_mirror_path !== expectedPagesPath) {
      throw new Error("feature tape release object path mapping is invalid");
    }
    if (descriptor.kind === "feature-tape-block") {
      const blockMatch = BLOCK_PATH.exec(descriptor.source_relative_path);
      if (!blockMatch || Number(blockMatch[1]) !== index - 1) {
        throw new Error("feature tape release block order is invalid");
      }
    }
  });
  const receiptObjectKey = `${OBJECT_PREFIX}/${releaseId}/${RELEASE_RECEIPT_PATH}`;
  const receiptPagesPath = `${PAGES_PREFIX}/${releaseId}/${RELEASE_RECEIPT_PATH}`;
  const publicationOrder = objects.map((descriptor) => descriptor.object_key);
  publicationOrder.push(receiptObjectKey);
  if (receipt.receipt_object_key !== receiptObjectKey
    || receipt.receipt_pages_mirror_path !== receiptPagesPath
    || !semanticEqual(receipt.publication_order, publicationOrder)) {
    throw new Error("feature tape receipt-last contract is invalid");
  }
  return deepFreeze({
    ...receipt,
    schema_version: RELEASE_SCHEMA,
    delivery: STATIC_FEATURE_TAPE_PREVIEW_DELIVERY,
    base_identity: baseIdentity,
    simulation_meta: simulationMeta,
    tape_id: tapeId,
    build_receipt_id: buildReceiptId,
    build_evidence: buildEvidence,
    universe_count: universeCount,
    session_count: sessionCount,
    block_count: blockCount,
    source_objects: sourceObjects,
    safety,
    release_id: releaseId,
    release_digest: releaseId,
    objects,
    object_count: objects.length,
    receipt_object_key: receiptObjectKey,
    receipt_pages_mirror_path: receiptPagesPath,
    publication_order: publicationOrder,
    receipt_id: receipt.receipt_id as string,
  }) as StaticFeatureTapePreviewReceipt;
}

function assertDescriptorReceiptPins(
  descriptor: StaticFeatureTapePreviewManifestDescriptor,
  receipt: StaticFeatureTapePreviewReceipt,
): void {
  if (receipt.release_id !== descriptor.release_id
    || receipt.release_digest !== descriptor.release_digest
    || receipt.receipt_id !== descriptor.receipt_id
    || receipt.tape_id !== descriptor.tape_id
    || receipt.build_receipt_id !== descriptor.build_receipt_id
    || !semanticEqual(receipt.base_identity, descriptor.base_identity)
    || !semanticEqual(receipt.simulation_meta, descriptor.simulation_meta)
    || !semanticEqual(receipt.build_evidence, descriptor.build_evidence)
    || !semanticEqual(receipt.objects, descriptor.objects)
    || !semanticEqual(receipt.publication_order, descriptor.publication_order)
    || receipt.receipt_object_key !== descriptor.receipt.object_key
    || receipt.receipt_pages_mirror_path !== descriptor.receipt.pages_mirror_path) {
    throw new Error("feature tape preview descriptor/receipt pin mismatch");
  }
}

async function parsePinnedReceiptBytes(
  bytes: Uint8Array,
  descriptor: StaticFeatureTapePreviewManifestDescriptor,
): Promise<StaticFeatureTapePreviewReceipt> {
  let source: string;
  let parsed: unknown;
  try {
    source = utf8Fatal.decode(bytes);
    if (!source.endsWith("}\n")) throw new Error("noncanonical receipt terminator");
    parsed = JSON.parse(source);
  } catch {
    throw new Error("feature tape release receipt JSON is invalid");
  }
  const receipt = parseStaticFeatureTapePreviewReceipt(parsed);
  const marker = `,"receipt_id":"${receipt.receipt_id}"`;
  const bodyWithNewline = source.replace(marker, "");
  if (bodyWithNewline === source
    || bodyWithNewline.includes(marker)
    || !bodyWithNewline.endsWith("}\n")) {
    throw new Error("feature tape release receipt identity field is not canonical");
  }
  const body = new TextEncoder().encode(bodyWithNewline.slice(0, -1));
  if (await digestHex(body) !== receipt.receipt_id) {
    throw new Error("feature tape release receipt body identity mismatch");
  }
  assertDescriptorReceiptPins(descriptor, receipt);
  return receipt;
}

function abortError(): Error {
  if (typeof DOMException === "function") return new DOMException("The operation was aborted", "AbortError");
  const error = new Error("The operation was aborted");
  error.name = "AbortError";
  return error;
}

function isAbort(error: unknown, signal?: AbortSignal): boolean {
  return signal?.aborted === true
    || (error !== null && typeof error === "object" && (error as { name?: unknown }).name === "AbortError");
}

class FeatureTapeFallbackEligibleTransportError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "FeatureTapeFallbackEligibleTransportError";
  }
}

async function digestHex(bytes: Uint8Array): Promise<string> {
  if (!globalThis.crypto?.subtle) throw new Error("feature tape SHA-256 is unavailable");
  const digest = await globalThis.crypto.subtle.digest("SHA-256", Uint8Array.from(bytes).buffer);
  return Array.from(new Uint8Array(digest), (part) => part.toString(16).padStart(2, "0")).join("");
}

async function readResponseExact(
  response: Response,
  expectedBytes: number,
  signal?: AbortSignal,
): Promise<Uint8Array> {
  if (signal?.aborted) throw abortError();
  const contentLength = response.headers.get("content-length");
  if (contentLength !== null && (!/^[0-9]+$/.test(contentLength)
    || Number(contentLength) !== expectedBytes)) {
    throw new FeatureTapeFallbackEligibleTransportError(
      "feature tape object HTTP length mismatch",
    );
  }
  if (!response.body) {
    const fallback = new Uint8Array(await response.arrayBuffer());
    if (fallback.byteLength !== expectedBytes) {
      throw new FeatureTapeFallbackEligibleTransportError(
        "feature tape object length mismatch",
      );
    }
    return fallback;
  }
  const reader = response.body.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  try {
    while (true) {
      if (signal?.aborted) throw abortError();
      const { done, value } = await reader.read();
      if (done) break;
      total += value.byteLength;
      if (total > expectedBytes || total > MAX_COMPRESSED_BLOCK_BYTES) {
        await reader.cancel();
        throw new FeatureTapeFallbackEligibleTransportError(
          "feature tape object length mismatch",
        );
      }
      chunks.push(value);
    }
  } catch (error) {
    try { await reader.cancel(); } catch { /* best-effort cancellation */ }
    throw error;
  }
  if (total !== expectedBytes) {
    throw new FeatureTapeFallbackEligibleTransportError(
      "feature tape object length mismatch",
    );
  }
  const result = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    result.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return result;
}

async function fetchVerifiedObject(
  url: string,
  descriptor: StaticFeatureTapeTransportDescriptor,
  fetchImpl: FetchLike,
  signal?: AbortSignal,
): Promise<Uint8Array> {
  if (signal?.aborted) throw abortError();
  let response: Response;
  try {
    response = await fetchImpl(url, { cache: "force-cache", signal });
  } catch (error) {
    if (isAbort(error, signal)) throw error;
    throw new FeatureTapeFallbackEligibleTransportError(
      "feature tape object network request failed",
    );
  }
  if (!response.ok) {
    throw new FeatureTapeFallbackEligibleTransportError(
      `feature tape object HTTP ${response.status}`,
    );
  }
  let bytes: Uint8Array;
  try {
    bytes = await readResponseExact(response, descriptor.bytes, signal);
  } catch (error) {
    if (isAbort(error, signal)
      || error instanceof FeatureTapeFallbackEligibleTransportError) throw error;
    throw new FeatureTapeFallbackEligibleTransportError(
      "feature tape object network body failed",
    );
  }
  const digest = await digestHex(bytes);
  if (signal?.aborted) throw abortError();
  if (digest !== descriptor.sha256) {
    throw new FeatureTapeFallbackEligibleTransportError(
      "feature tape object SHA-256 mismatch",
    );
  }
  return bytes;
}

async function fetchR2ThenPages(
  descriptor: StaticFeatureTapeTransportDescriptor,
  options: Required<Pick<OpenStaticFeatureTapePreviewOptions, "fetchImpl" | "r2Origin">>
    & Pick<OpenStaticFeatureTapePreviewOptions, "signal">,
): Promise<Uint8Array> {
  const r2Url = `${options.r2Origin}/${descriptor.object_key}`;
  try {
    return await fetchVerifiedObject(r2Url, descriptor, options.fetchImpl, options.signal);
  } catch (error) {
    if (isAbort(error, options.signal)) throw error;
    if (!(error instanceof FeatureTapeFallbackEligibleTransportError)) throw error;
  }
  const pagesUrl = `/${descriptor.pages_mirror_path}`;
  return fetchVerifiedObject(pagesUrl, descriptor, options.fetchImpl, options.signal);
}

class CompressedBlockLru {
  private readonly entries = new Map<string, {
    size: number;
    promise: Promise<Uint8Array>;
  }>();

  private totalBytes = 0;

  load(key: string, size: number, loader: () => Promise<Uint8Array>): Promise<Uint8Array> {
    const existing = this.entries.get(key);
    if (existing) {
      this.entries.delete(key);
      this.entries.set(key, existing);
      return existing.promise;
    }
    let entry: { size: number; promise: Promise<Uint8Array> };
    const promise = loader().catch((error) => {
      if (this.entries.get(key) === entry) {
        this.entries.delete(key);
        this.totalBytes -= size;
      }
      throw error;
    });
    entry = { size, promise };
    this.entries.set(key, entry);
    this.totalBytes += size;
    while (this.entries.size > MAX_CACHE_ENTRIES || this.totalBytes > MAX_CACHE_BYTES) {
      const oldestKey = this.entries.keys().next().value as string | undefined;
      if (oldestKey === undefined) break;
      const oldest = this.entries.get(oldestKey)!;
      this.entries.delete(oldestKey);
      this.totalBytes -= oldest.size;
    }
    return promise;
  }
}

function normalizedOptions(options: OpenStaticFeatureTapePreviewOptions = {}) {
  const fetchImpl = options.fetchImpl ?? globalThis.fetch;
  if (typeof fetchImpl !== "function") throw new Error("feature tape fetch is unavailable");
  const r2Origin = (options.r2Origin ?? STATIC_FEATURE_TAPE_R2_ORIGIN).replace(/\/$/, "");
  if (!/^https:\/\/[A-Za-z0-9.-]+(?::[0-9]+)?$/.test(r2Origin)) {
    throw new Error("feature tape R2 origin is invalid");
  }
  return { fetchImpl, r2Origin, signal: options.signal };
}

function manifestObject(receipt: StaticFeatureTapePreviewReceipt) {
  return receipt.objects[0];
}

function blockObjectMap(receipt: StaticFeatureTapePreviewReceipt) {
  return new Map(receipt.objects
    .filter((descriptor) => descriptor.kind === "feature-tape-block")
    .map((descriptor) => [descriptor.source_relative_path, descriptor]));
}

function assertManifestInventory(
  receipt: StaticFeatureTapePreviewReceipt,
  manifest: Readonly<ShorttermFeatureTapeManifest>,
): void {
  const blocks = receipt.objects.filter((descriptor) => descriptor.kind === "feature-tape-block");
  if (manifest.tape_id !== receipt.tape_id
    || manifest.universe_count !== receipt.universe_count
    || manifest.session_count !== receipt.session_count
    || manifest.blocks.length !== receipt.block_count
    || !semanticEqual(manifest.base_identity, receipt.base_identity)
    || !semanticEqual(manifest.simulation_meta, receipt.simulation_meta)) {
    throw new Error("feature tape receipt/manifest identity mismatch");
  }
  manifest.blocks.forEach((block, index) => {
    const object = blocks[index];
    if (!object || object.source_relative_path !== block.path
      || object.bytes !== block.bytes || object.sha256 !== block.sha256
      || object.uncompressed_bytes !== block.uncompressed_bytes
      || object.uncompressed_sha256 !== block.uncompressed_sha256) {
      throw new Error("feature tape receipt/manifest block inventory mismatch");
    }
  });
}

async function createOpenedSource(
  descriptor: StaticFeatureTapePreviewManifestDescriptor,
  receipt: StaticFeatureTapePreviewReceipt,
  manifestBytes: Uint8Array,
  options: ReturnType<typeof normalizedOptions>,
): Promise<StaticFeatureTapePreviewSource> {
  const manifestDescriptor = manifestObject(receipt);
  if (manifestBytes.byteLength !== manifestDescriptor.bytes
    || await digestHex(manifestBytes) !== manifestDescriptor.sha256) {
    throw new Error("feature tape worker manifest bytes mismatch");
  }
  const handle = await openPinnedShorttermFeatureTape({
    manifest: manifestBytes,
    expectedTapeId: receipt.tape_id,
    expectedBaseIdentity: receipt.base_identity,
  });
  assertManifestInventory(receipt, handle.manifest);
  const identity = [
    receipt.release_id,
    receipt.tape_id,
    manifestDescriptor.sha256,
    receipt.build_receipt_id,
  ].join(":");
  const blocks = blockObjectMap(receipt);
  const cache = new CompressedBlockLru();
  const provider = createPinnedShorttermFeatureTapeStreamProvider(handle, (descriptor) => {
    const object = blocks.get(descriptor.path);
    if (!object) return Promise.reject(new Error("feature tape block is absent from release"));
    return cache.load(`${identity}:${descriptor.index}:${object.sha256}`, object.bytes, () => (
      fetchR2ThenPages(object, options)
    ));
  });
  const workerSource: StaticFeatureTapePreviewWorkerSource = deepFreeze({
    delivery: STATIC_FEATURE_TAPE_PREVIEW_DELIVERY,
    identity,
    descriptor,
    receipt,
    manifestBytes: Uint8Array.from(manifestBytes),
    r2Origin: options.r2Origin,
  });
  return Object.freeze({
    identity,
    descriptor,
    receipt,
    handle,
    provider,
    workerSource,
    runtimeConnected: false as const,
  });
}

export async function openStaticFeatureTapePreviewWorkerSource(
  source: StaticFeatureTapePreviewWorkerSource,
  options: Omit<OpenStaticFeatureTapePreviewOptions, "r2Origin"> = {},
): Promise<StaticFeatureTapePreviewSource> {
  const descriptor = parseStaticFeatureTapePreviewManifestDescriptor(source?.descriptor);
  const receipt = parseStaticFeatureTapePreviewReceipt(source?.receipt);
  assertDescriptorReceiptPins(descriptor, receipt);
  const normalized = normalizedOptions({ ...options, r2Origin: source?.r2Origin });
  const manifestBytes = source?.manifestBytes;
  if (!(manifestBytes instanceof Uint8Array)) {
    throw new Error("feature tape worker manifest bytes are invalid");
  }
  const expectedIdentity = [
    receipt.release_id,
    receipt.tape_id,
    manifestObject(receipt).sha256,
    receipt.build_receipt_id,
  ].join(":");
  if (source.delivery !== STATIC_FEATURE_TAPE_PREVIEW_DELIVERY
    || source.identity !== expectedIdentity) {
    throw new Error("feature tape worker source identity mismatch");
  }
  return createOpenedSource(descriptor, receipt, manifestBytes, normalized);
}

export async function openStaticFeatureTapePreview(
  staticManifest: unknown,
  options: OpenStaticFeatureTapePreviewOptions = {},
): Promise<StaticFeatureTapePreviewSource | null> {
  const root = record(staticManifest, "public data manifest");
  if (!Object.prototype.hasOwnProperty.call(root, "simulation_feature_tape_preview")) return null;
  const descriptor = parseStaticFeatureTapePreviewManifestDescriptor(
    root.simulation_feature_tape_preview,
  );
  const normalized = normalizedOptions(options);
  const receiptBytes = await fetchR2ThenPages(descriptor.receipt, normalized);
  const receipt = await parsePinnedReceiptBytes(receiptBytes, descriptor);
  const manifestBytes = await fetchR2ThenPages(manifestObject(receipt), normalized);
  // Decoder failures happen after transport selection and must not retry Pages.
  return createOpenedSource(descriptor, receipt, manifestBytes, normalized);
}
