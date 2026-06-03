import { apiRequest } from "./client";
import type { ResearchLabSummary } from "../types/researchLab";

export function fetchResearchLabSummary() {
  return apiRequest<ResearchLabSummary>("/api/research-lab/summary");
}
