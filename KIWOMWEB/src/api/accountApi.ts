import { apiRequest } from "./client";
import type { AccountOverview } from "../types/account";

export function fetchAccountAuthStatus() {
  return apiRequest<AccountOverview>("/api/account/auth-status");
}

export function refreshAccountOverview() {
  return apiRequest<AccountOverview>("/api/account/refresh", {
    method: "POST",
  });
}

export function resetAccountSession() {
  return apiRequest<AccountOverview>("/api/account/session-reset", {
    method: "POST",
  });
}

export function logoutAccountSession() {
  return apiRequest<AccountOverview>("/api/account/logout", {
    method: "POST",
  });
}

export function openAccountWindow() {
  return apiRequest<AccountOverview>("/api/account/show-account-window", {
    method: "POST",
  });
}

export function connectAccountApi() {
  return apiRequest<AccountOverview>("/api/account/connect", {
    method: "POST",
  });
}

export function prepareAccountSession() {
  return apiRequest<AccountOverview>("/api/account/prepare", {
    method: "POST",
  });
}
