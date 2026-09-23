export type ScannerMatchContext = {
  code: string;
  scannedAt: string | null;
  query?: string;
  metricValues?: Record<string, number | null>;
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
    query: typeof item.query === "string" ? item.query : undefined,
    metricValues: item.metricValues && typeof item.metricValues === "object" && !Array.isArray(item.metricValues)
      ? Object.fromEntries(Object.entries(item.metricValues).filter(([, value]) => value === null || typeof value === "number" && Number.isFinite(value))) : undefined,
    conditions: item.conditions,
    values: item.values,
  };
}
