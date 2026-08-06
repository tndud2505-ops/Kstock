import type { PublicShorttermSimulationBase, PublicSimulationQuery } from "@shared/types/publicSimulation";
import { isStaticReplayBase, type StaticSimulationReplaySource } from "../api/staticSimulationBase";
import { summarizeShorttermSimulationBase } from "./shorttermSimulationEngine";

type WorkerRequest =
  | { id: number; type: "initialize"; source: StaticSimulationReplaySource }
  | { id: number; type: "summarize"; query: PublicSimulationQuery };

let activeBase: PublicShorttermSimulationBase | null = null;
const workerScope = globalThis as unknown as {
  onmessage: ((event: MessageEvent<WorkerRequest>) => void) | null;
  postMessage: (message: unknown) => void;
};

async function decodeReplaySource(source: StaticSimulationReplaySource) {
  let decoded: ArrayBuffer;
  if (source.encoding === "gzip") {
    if (typeof DecompressionStream !== "function") {
      throw new Error("This browser cannot decompress the simulation replay");
    }
    const decompressed = new Blob([source.bytes])
      .stream()
      .pipeThrough(new DecompressionStream("gzip"));
    decoded = await new Response(decompressed).arrayBuffer();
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
