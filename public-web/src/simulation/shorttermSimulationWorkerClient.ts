import type { PublicShorttermSimulationBase, PublicShorttermSimulationSummary, PublicSimulationQuery } from "@shared/types/publicSimulation";
import { summarizeShorttermSimulationBase } from "./shorttermSimulationEngine";

type PendingRequest = {
  resolve: (value: unknown) => void;
  reject: (error: Error) => void;
};

let worker: Worker | null = null;
let nextRequestId = 1;
let initializedBaseKey = "";
let initialization: Promise<void> | null = null;
const pending = new Map<number, PendingRequest>();

function replayBaseKey(base: PublicShorttermSimulationBase) {
  return [
    base.schema_version,
    base.meta.snapshot_scanned_at || "",
    base.meta.simulation_filter_version,
    base.symbol_meta.length,
    base.replays.length,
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

function post<T>(message: Record<string, unknown>): Promise<T> {
  const id = nextRequestId;
  nextRequestId += 1;
  return new Promise<T>((resolve, reject) => {
    pending.set(id, { resolve: (value) => resolve(value as T), reject });
    getWorker().postMessage({ ...message, id });
  });
}

async function ensureInitialized(base: PublicShorttermSimulationBase) {
  const nextKey = replayBaseKey(base);
  if (initializedBaseKey === nextKey && initialization) return initialization;
  initializedBaseKey = nextKey;
  initialization = post<void>({ type: "initialize", base }).then(() => undefined);
  try {
    await initialization;
  } catch (error) {
    initialization = null;
    initializedBaseKey = "";
    throw error;
  }
}

export async function summarizeStaticShorttermSimulation(
  base: PublicShorttermSimulationBase,
  query: PublicSimulationQuery,
): Promise<PublicShorttermSimulationSummary> {
  if (typeof Worker === "undefined") return summarizeShorttermSimulationBase(base, query);
  try {
    await ensureInitialized(base);
    return await post<PublicShorttermSimulationSummary>({ type: "summarize", query });
  } catch {
    return summarizeShorttermSimulationBase(base, query);
  }
}
