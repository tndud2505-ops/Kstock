import type { PublicLongTermBoard } from "../types/publicLongterm";
import type { ApiRequestFn } from "./request";

export function createPublicLongTermApi(apiRequest: ApiRequestFn) {
  return {
    fetchLongTermBoard() {
      return apiRequest<PublicLongTermBoard>("/api/longterm/summary");
    },
    fetchLongTermTaxonomy() {
      return apiRequest("/api/longterm/taxonomy");
    },
    fetchLongTermThemes() {
      return apiRequest("/api/longterm/themes");
    },
    fetchLongTermThemeMap() {
      return apiRequest("/api/longterm/theme-map");
    },
    fetchLongTermEvidence() {
      return apiRequest("/api/longterm/evidence");
    },
  };
}
