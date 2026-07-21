import type {
  PublicLongTermBoard,
  PublicLongTermEvidence,
  PublicLongTermTaxonomy,
  PublicLongTermThemeMap,
} from "../types/publicLongterm";
import type { ApiRequestFn } from "./request";

export function createPublicLongTermApi(apiRequest: ApiRequestFn) {
  return {
    fetchLongTermBoard() {
      return apiRequest<PublicLongTermBoard>("/api/longterm/summary");
    },
    fetchLongTermTaxonomy() {
      return apiRequest<PublicLongTermTaxonomy>("/api/longterm/taxonomy");
    },
    fetchLongTermThemes() {
      return apiRequest("/api/longterm/themes");
    },
    fetchLongTermThemeMap() {
      return apiRequest<PublicLongTermThemeMap>("/api/longterm/theme-map");
    },
    fetchLongTermEvidence() {
      return apiRequest<PublicLongTermEvidence>("/api/longterm/evidence");
    },
  };
}
