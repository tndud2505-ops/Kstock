import { apiRequest } from "./client";
import type { WorkspaceHealth, WorkspaceSignature } from "../types/api";

export function fetchWorkspaceHealth() {
  return apiRequest<WorkspaceHealth>("/health");
}

export function fetchWorkspaceSignature() {
  return apiRequest<WorkspaceSignature>("/__workspace_signature");
}
