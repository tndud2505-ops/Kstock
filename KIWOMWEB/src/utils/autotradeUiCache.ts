import type { AccountOverview } from "../types/account";
import type { AutoTradeSummary } from "../types/autotrade";

const AUTOTRADE_SUMMARY_CACHE_KEY = "kiwom.autotrade.summary.v1";
const AUTOTRADE_ACCOUNT_CACHE_KEY = "kiwom.autotrade.account.v1";

function readStorage<T>(key: string): T | undefined {
  if (typeof window === "undefined") return undefined;
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return undefined;
    return JSON.parse(raw) as T;
  } catch {
    return undefined;
  }
}

function writeStorage<T>(key: string, value: T | undefined) {
  if (typeof window === "undefined" || value == null) return;
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Ignore storage quota or serialization failures; UI cache is best-effort only.
  }
}

function parseTimestamp(value?: string | null): number | undefined {
  if (!value) return undefined;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : undefined;
}

export function readCachedAutoTradeSummary() {
  return readStorage<AutoTradeSummary>(AUTOTRADE_SUMMARY_CACHE_KEY);
}

export function readCachedAutoTradeSummaryUpdatedAt(summary?: AutoTradeSummary): number | undefined {
  return parseTimestamp(summary?.state?.generated_at) ?? parseTimestamp(summary?.state?.last_updated_at);
}

export function writeCachedAutoTradeSummary(summary?: AutoTradeSummary) {
  writeStorage(AUTOTRADE_SUMMARY_CACHE_KEY, summary);
}

export function readCachedAccountOverview() {
  return readStorage<AccountOverview>(AUTOTRADE_ACCOUNT_CACHE_KEY);
}

export function readCachedAccountOverviewUpdatedAt(account?: AccountOverview): number | undefined {
  return parseTimestamp(account?.generated_at);
}

export function writeCachedAccountOverview(account?: AccountOverview) {
  writeStorage(AUTOTRADE_ACCOUNT_CACHE_KEY, account);
}
