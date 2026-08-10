import type {
  PublicShorttermSimulationSummary,
  PublicSimulationQuery,
} from "@shared/types/publicSimulation";
import type { StaticSimulationReplaySource } from "../api/staticSimulationBase";
import type {
  CanonicalSimulationRowBlock,
  ShorttermSimulationBlockProvider,
} from "./shorttermSimulationStreamingEngine.js";

type PendingRequest = {
  resolve: (value: unknown) => void;
  reject: (error: Error) => void;
};

let worker: Worker | null = null;
let nextRequestId = 1;
let initializedBaseKey = "";
let initialization: Promise<void> | null = null;
const pending = new Map<number, PendingRequest>();

export type ShorttermFeatureTapePreviewWorkerSource = {
  readonly identity: string;
  readonly runtimeConnected: false;
  readonly provider: ShorttermSimulationBlockProvider & {
    readonly runtimeConnected: false;
  };
};

export class ShorttermSimulationSupersededError extends Error {
  constructor() {
    super("Simulation request was superseded");
    this.name = "ShorttermSimulationSupersededError";
  }
}

type PreviewProviderBridge = {
  workerPort: MessagePort;
  close: () => void;
};

let previewGeneration = 0;
let previewInitialization: {
  identity: string;
  generation: number;
  promise: Promise<void>;
  bridge: PreviewProviderBridge;
} | null = null;

function createPreviewProviderBridge(
  provider: ShorttermSimulationBlockProvider,
): PreviewProviderBridge {
  const channel = new MessageChannel();
  let closed = false;
  channel.port1.onmessage = (event: MessageEvent<{
    type?: unknown;
    requestId?: unknown;
    index?: unknown;
  }>) => {
    const { type, requestId, index } = event.data || {};
    if (
      closed
      || type !== "read-block"
      || typeof requestId !== "number"
      || typeof index !== "number"
    ) return;
    void provider.readBlock(index).then((block: CanonicalSimulationRowBlock) => {
      if (closed) return;
      channel.port1.postMessage({ requestId, ok: true, block });
    }).catch((error) => {
      if (closed) return;
      channel.port1.postMessage({
        requestId,
        ok: false,
        message: error instanceof Error
          ? error.message
          : "Feature-tape preview block request failed",
      });
    });
  };
  channel.port1.start();
  return {
    workerPort: channel.port2,
    close() {
      if (closed) return;
      closed = true;
      channel.port1.close();
    },
  };
}

function replayBaseKey(source: StaticSimulationReplaySource) {
  return [
    source.delivery,
    source.schema_version,
    source.base_id,
    source.membership_fingerprint,
    source.replay_count,
    source.delivery !== "pages-single-v1" ? source.r2.release_id : "",
  ].join(":");
}

function getWorker() {
  if (worker) return worker;
  worker = new Worker(new URL("./shorttermSimulation.worker.ts", import.meta.url), { type: "module" });
  worker.onmessage = (event: MessageEvent<{
    id?: number;
    ok?: boolean;
    type?: string;
    superseded?: boolean;
    message?: string;
    summary?: PublicShorttermSimulationSummary;
  }>) => {
    const id = event.data?.id;
    if (typeof id !== "number") return;
    const request = pending.get(id);
    if (!request) return;
    pending.delete(id);
    if (event.data.type === "superseded" || event.data.superseded === true) {
      request.reject(new ShorttermSimulationSupersededError());
    } else if (event.data.ok) request.resolve(event.data.summary);
    else request.reject(new Error(event.data.message || "Simulation replay failed"));
  };
  worker.onerror = () => {
    for (const request of pending.values()) request.reject(new Error("Simulation worker stopped unexpectedly"));
    pending.clear();
    worker?.terminate();
    worker = null;
    initialization = null;
    initializedBaseKey = "";
    previewGeneration += 1;
    previewInitialization?.bridge.close();
    previewInitialization = null;
  };
  return worker;
}

async function ensurePreviewInitialized(source: ShorttermFeatureTapePreviewWorkerSource) {
  if (
    !source.identity
    || source.runtimeConnected !== false
    || source.provider.runtimeConnected !== false
  ) throw new Error("Feature-tape preview source is not pinned and runtime-disconnected");
  const existing = previewInitialization;
  if (existing?.identity === source.identity) return existing.promise;
  const generation = ++previewGeneration;
  existing?.bridge.close();
  const bridge = createPreviewProviderBridge(source.provider);
  const promise = post<void>({
    type: "initialize-preview",
    source: {
      identity: source.identity,
      runtimeConnected: false,
      metadata: source.provider.metadata,
    },
    blockPort: bridge.workerPort,
  }, [bridge.workerPort]).then(() => {
    if (generation !== previewGeneration) {
      throw new ShorttermSimulationSupersededError();
    }
  }).catch((error) => {
    if (previewInitialization?.generation === generation) {
      previewInitialization = null;
      bridge.close();
    }
    throw error;
  });
  previewInitialization = { identity: source.identity, generation, promise, bridge };
  return promise;
}

function post<T>(message: Record<string, unknown>, transfer: Transferable[] = []): Promise<T> {
  const id = nextRequestId++;
  return new Promise<T>((resolve, reject) => {
    pending.set(id, { resolve: (value) => resolve(value as T), reject });
    getWorker().postMessage({ ...message, id }, transfer);
  });
}

async function ensureInitialized(source: StaticSimulationReplaySource) {
  const nextKey = replayBaseKey(source);
  if (initializedBaseKey === nextKey && initialization) return initialization;
  initializedBaseKey = nextKey;
  if (source.delivery !== "pages-single-v1") {
    initialization = post<void>({ type: "initialize", source }).then(() => undefined);
  } else {
    const transferredBytes = source.bytes.slice(0);
    initialization = post<void>(
      { type: "initialize", source: { ...source, bytes: transferredBytes } },
      [transferredBytes],
    ).then(() => undefined);
  }
  try {
    await initialization;
  } catch (error) {
    initialization = null;
    initializedBaseKey = "";
    throw error;
  }
}

export async function summarizeStaticShorttermSimulation(
  source: StaticSimulationReplaySource,
  query: PublicSimulationQuery,
): Promise<PublicShorttermSimulationSummary> {
  await ensureInitialized(source);
  return post<PublicShorttermSimulationSummary>({ type: "summarize", query });
}

/** Preview-only feature-tape path. No page imports this API until explicit activation. */
export async function summarizePreviewShorttermSimulation(
  source: ShorttermFeatureTapePreviewWorkerSource,
  query: PublicSimulationQuery,
): Promise<PublicShorttermSimulationSummary> {
  await ensurePreviewInitialized(source);
  return post<PublicShorttermSimulationSummary>({ type: "summarize-preview", query });
}
