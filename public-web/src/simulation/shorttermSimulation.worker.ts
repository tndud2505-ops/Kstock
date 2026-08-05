import type { PublicShorttermSimulationBase, PublicSimulationQuery } from "@shared/types/publicSimulation";
import { summarizeShorttermSimulationBase } from "./shorttermSimulationEngine";

type WorkerRequest =
  | { id: number; type: "initialize"; base: PublicShorttermSimulationBase }
  | { id: number; type: "summarize"; query: PublicSimulationQuery };

let activeBase: PublicShorttermSimulationBase | null = null;
const workerScope = globalThis as unknown as {
  onmessage: ((event: MessageEvent<WorkerRequest>) => void) | null;
  postMessage: (message: unknown) => void;
};

workerScope.onmessage = (event) => {
  const request = event.data;
  try {
    if (request.type === "initialize") {
      activeBase = request.base;
      workerScope.postMessage({ id: request.id, ok: true, type: "initialized" });
      return;
    }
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
