import type { PublicShorttermSimulationSummary } from "../types/publicSimulation";
import type { ApiRequestFn } from "./request";

export function createPublicSimulationApi(apiRequest: ApiRequestFn) {
  return {
    fetchShorttermSimulationSummary() {
      return apiRequest<PublicShorttermSimulationSummary>("/api/simulation/shortterm/summary");
    },
  };
}
