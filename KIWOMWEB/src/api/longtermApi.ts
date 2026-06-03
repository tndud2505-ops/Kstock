import { apiRequest } from "./client";
import type {
  LongTermApplyMappingSuggestionResponse,
  LongTermBoard,
  LongTermEvidenceBoard,
  LongTermIssuePromoteResponse,
  LongTermIssueQueue,
  LongTermReviewLog,
  LongTermTaxonomy,
  LongTermTheme,
  LongTermThemesPayload,
  LongTermThemeMap,
  LongTermUniverseAudit,
} from "../types/longterm";

export function fetchLongTermBoard() {
  return apiRequest<LongTermBoard>("/api/longterm/summary");
}

export function refreshLongTermBoard() {
  return apiRequest<LongTermBoard>("/api/longterm/refresh", {
    method: "POST",
  });
}

export function fetchLongTermReviews() {
  return apiRequest<LongTermReviewLog>("/api/longterm/reviews");
}

export function fetchLongTermTaxonomy() {
  return apiRequest<LongTermTaxonomy>("/api/longterm/taxonomy");
}

export function fetchLongTermThemes() {
  return apiRequest<LongTermThemesPayload>("/api/longterm/themes");
}

export function fetchLongTermThemeMap() {
  return apiRequest<LongTermThemeMap>("/api/longterm/theme-map");
}

export function fetchLongTermEvidenceBoard() {
  return apiRequest<LongTermEvidenceBoard>("/api/longterm/evidence");
}

export function fetchLongTermUniverseAudit() {
  return apiRequest<LongTermUniverseAudit>("/api/longterm/universe-audit");
}

export function logLongTermExpansionBatchExport(body: {
  batch_key: string;
  row_count: number;
  codes?: string[];
  source?: string;
}) {
  return apiRequest<LongTermUniverseAudit>("/api/longterm/universe-audit/log-batch-export", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function fetchLongTermIssueQueue() {
  return apiRequest<LongTermIssueQueue>("/api/longterm/issues");
}

export function updateLongTermIssueOperatorState(body: {
  issue_id: string;
  seen?: boolean;
  hidden?: boolean;
  review_status?: string;
  mapping_audit_status?: string;
}) {
  return apiRequest<LongTermIssueQueue>("/api/longterm/issues/operator-state", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function applyLongTermMappingSuggestion(body: {
  suggestion_type: string;
  target_key: string;
  issue_ids?: string[];
}) {
  return apiRequest<LongTermApplyMappingSuggestionResponse>("/api/longterm/issues/apply-mapping-suggestion", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function promoteLongTermIssueQueueItems(body: {
  issue_ids?: string[];
  approve_before_promote?: boolean;
}) {
  return apiRequest<LongTermIssuePromoteResponse>("/api/longterm/issues/promote", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function refreshLongTermThemes() {
  return apiRequest<LongTermThemeMap>("/api/longterm/refresh-themes", {
    method: "POST",
  });
}

export function captureLongTermReview(note = "", maxCandidates = 30) {
  return apiRequest<LongTermReviewLog["reviews"][number]>("/api/longterm/reviews/capture", {
    method: "POST",
    body: JSON.stringify({ note, max_candidates: maxCandidates }),
  });
}
