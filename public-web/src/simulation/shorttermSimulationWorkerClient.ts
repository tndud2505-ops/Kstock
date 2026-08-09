import type {
  PublicShorttermSimulationSummary,
  PublicSimulationQuery,
} from "@shared/types/publicSimulation";
import type { StaticSimulationReplaySource } from "../api/staticSimulationBase";

type PendingRequest = {
  resolve: (value: unknown) => void;
  reject: (error: Error) => void;
};

let worker: Worker | null = null;
let nextRequestId = 1;
let initializedBaseKey = "";
let initialization: Promise<void> | null = null;
const pending = new Map<number, PendingRequest>();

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
  worker.onmessage = (event: MessageEvent<{ id?: number; ok?: boolean; message?: string; summary?: PublicShorttermSimulationSummary }>) => {
    const id = event.data?.id;
    if (typeof id !== "number") return;
    const request = pending.get(id);
    if (!request) return;
    pending.delete(id);
    if (event.data.ok) request.resolve(event.data.summary);
    else request.reject(new Error(event.data.message || "Simulation replay failed"));
  };
  worker.onerror = () => {
    for (const request of pending.values()) request.reject(new Error("Simulation worker stopped unexpectedly"));
    pending.clear();
    worker?.terminate();
    worker = null;
    initialization = null;
    initializedBaseKey = "";
  };
  return worker;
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
