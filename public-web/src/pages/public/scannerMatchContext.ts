import { validSearchHistory, type SearchHistory } from "../../features/chartPatterns/searchRuleHistory";

export type ScannerMatchContext = {
  code: string;
  scannedAt: string | null;
  snapshotAsOf?: string;
  query?: string;
  metricValues?: Record<string, number | null>;
  history?: SearchHistory;
  conditions: string[];
  values: Array<{ label: string; value: string }>;
};

// History state is optional; direct visits must not invent search provenance.
export function readScannerMatchContext(value: unknown, code: string): ScannerMatchContext | null {
  if (!value || typeof value !== "object") return null;
  const item = value as Partial<ScannerMatchContext>;
  if (item.code !== code || !Array.isArray(item.conditions) || !Array.isArray(item.values)) return null;
  if (!item.conditions.every((condition) => typeof condition === "string")
    || !item.values.every((entry) => entry && typeof entry.label === "string" && typeof entry.value === "string")) return null;
  return {
    code,
    scannedAt: typeof item.scannedAt === "string" ? item.scannedAt : null,
    ...(typeof item.snapshotAsOf === "string" && item.snapshotAsOf.trim() ? { snapshotAsOf: item.snapshotAsOf } : {}),
    query: typeof item.query === "string" ? item.query : undefined,
    metricValues: item.metricValues && typeof item.metricValues === "object" && !Array.isArray(item.metricValues)
      ? Object.fromEntries(Object.entries(item.metricValues).filter(([, value]) => value === null || typeof value === "number" && Number.isFinite(value))) : undefined,
    conditions: item.conditions,
    values: item.values,
    history: validSearchHistory(item.history) ? item.history : undefined,
  };
}

const SNAPSHOTS_KEY = "kstock.search-result-snapshots.v1";
type StoredMatch = { context: ScannerMatchContext; from: string; savedAt: number };
const canonicalQuery = (query: string) => new URLSearchParams(query).toString();
const validFrom = (value: unknown): value is string => typeof value === "string" && value.startsWith("/") && !value.startsWith("//") && !value.includes("\\");

/** Public observations only, bounded to eight selected stocks. No writes during React rendering. */
export function rememberScannerMatchContext(context: ScannerMatchContext, from: string): void {
  try {
    const saved = readScannerMatchContext(context, context.code);
    if (!saved || !validFrom(from)) return;
    const key = `${context.code}\n${canonicalQuery(context.query || "")}`;
    const raw = JSON.parse(window.localStorage.getItem(SNAPSHOTS_KEY) || "[]");
    const entries = Array.isArray(raw) ? raw.filter((item) => item && item.key !== key && typeof item.key === "string" && Date.now() - Number(item.savedAt) < 7 * 86400000) : [];
    window.localStorage.setItem(SNAPSHOTS_KEY, JSON.stringify([{ key, context: saved, from, savedAt: Date.now() }, ...entries].slice(0, 8)));
  } catch { /* Quota/private mode must not prevent navigation. History state still carries this selection. */ }
}

export function restoreScannerMatchContext(code: string, query: string): StoredMatch | null {
  try {
    const raw = JSON.parse(window.localStorage.getItem(SNAPSHOTS_KEY) || "[]");
    if (!Array.isArray(raw)) return null;
    const item = raw.find((entry) => entry?.key === `${code}\n${canonicalQuery(query)}` && Date.now() - Number(entry.savedAt) < 7 * 86400000);
    const context = readScannerMatchContext(item?.context, code);
    return context && canonicalQuery(context.query || "") === canonicalQuery(query) && validFrom(item.from) ? { context, from: item.from, savedAt: item.savedAt } : null;
  } catch { return null; }
}
