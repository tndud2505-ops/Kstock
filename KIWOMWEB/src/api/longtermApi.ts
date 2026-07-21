import { apiRequest } from "./client";
import { createPublicLongTermApi } from "@shared/api/publicLongtermApi";
import type {
  LongTermApplyMappingSuggestionResponse,
  LongTermBoard,
  LongTermEngineState,
  LongTermEvidenceBoard,
  LongTermSharedGroupWorkspace,
  LongTermIssuePromoteResponse,
  LongTermIssueQueue,
  LongTermReviewLog,
  LongTermTaxonomy,
  LongTermTheme,
  LongTermThemesPayload,
  LongTermThemeMap,
  LongTermUniverseAudit,
} from "../types/longterm";

const publicLongTermApi = createPublicLongTermApi(apiRequest);

export const fetchLongTermBoard = publicLongTermApi.fetchLongTermBoard as () => Promise<LongTermBoard>;
export function fetchLongTermEngineState() {
  return apiRequest<LongTermEngineState>("/api/longterm/state");
}
export function startLongTermEngine() {
  return apiRequest<LongTermEngineState>("/api/longterm/start", {
    method: "POST",
    body: JSON.stringify({ force_refresh: false }),
  });
}
export function stopLongTermEngine() {
  return apiRequest<LongTermEngineState>("/api/longterm/stop", {
    method: "POST",
    body: JSON.stringify({ reason: "web_operator_stop" }),
  });
}
export function runLongTermCloseCycle() {
  return apiRequest<LongTermEngineState>("/api/longterm/run-close-cycle", {
    method: "POST",
  });
}
export function runLongTermNextSessionOrders() {
  return apiRequest<LongTermEngineState>("/api/longterm/run-next-session-orders", {
    method: "POST",
  });
}
export async function fetchLongTermTaxonomy(): Promise<LongTermTaxonomy> {
  return (await publicLongTermApi.fetchLongTermTaxonomy()) as unknown as LongTermTaxonomy;
}
export const fetchLongTermThemes = publicLongTermApi.fetchLongTermThemes as () => Promise<LongTermThemesPayload>;
export const fetchLongTermThemeMap = publicLongTermApi.fetchLongTermThemeMap as () => Promise<LongTermThemeMap>;
export async function fetchLongTermEvidenceBoard(): Promise<LongTermEvidenceBoard> {
  return (await publicLongTermApi.fetchLongTermEvidence()) as unknown as LongTermEvidenceBoard;
}

export function fetchLongTermSharedGroups() {
  return apiRequest<LongTermSharedGroupWorkspace>("/api/longterm/groups");
}

export function refreshLongTermBoard() {
  return apiRequest<LongTermBoard>("/api/longterm/refresh", {
    method: "POST",
  });
}

export function upsertLongTermSharedGroup(body: {
  group_id?: string | null;
  parent_group_id?: string | null;
  name: string;
  description?: string;
  display_order?: number;
}) {
  return apiRequest<{ group_id?: string | null; workspace: LongTermSharedGroupWorkspace }>("/api/longterm/groups/upsert", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function deleteLongTermSharedGroup(body: { group_id: string }) {
  return apiRequest<LongTermSharedGroupWorkspace>("/api/longterm/groups/delete", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function replaceLongTermSharedGroupMemberships(body: {
  group_id: string;
  codes: string[];
}) {
  return apiRequest<LongTermSharedGroupWorkspace>("/api/longterm/groups/memberships", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function updateLongTermSharedIssueMapping(body: {
  issue_id: string;
  linked_group_ids: string[];
  approved_state?: string;
  matched_reason?: string;
  confidence?: number | null;
  source_type?: string;
  age_days?: number | null;
  llm_assisted?: boolean;
}) {
  return apiRequest<LongTermSharedGroupWorkspace>("/api/longterm/groups/issue-mapping", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function fetchLongTermReviews() {
  return apiRequest<LongTermReviewLog>("/api/longterm/reviews");
}

export function fetchLongTermUniverseAudit() {
  return apiRequest<LongTermUniverseAudit>("/api/longterm/universe-audit");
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
