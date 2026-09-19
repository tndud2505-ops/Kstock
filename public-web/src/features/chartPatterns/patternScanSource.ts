import type { PublicScannerSnapshot } from "@shared/types/publicSignals";
import { CLASSIC_PATTERN_VERSION } from "./classicPatterns";

type Manifest = { stock_exports?: Array<{ code?: string | null; chart_sha256?: string | null }> };
type SourceSnapshot = PublicScannerSnapshot & { pattern_scan_source?: string };

/** Exact content identity, not the browser's time-of-download. */
export function createPatternScanSource(snapshot: PublicScannerSnapshot, manifest?: Manifest | null): string {
  const rows = snapshot.rows.map((row) => [row.code, row.scanned_at ?? null,
    row.current_price ?? null, row.ma5 ?? null, row.ma20 ?? null, row.ma60 ?? null,
    row.ma120 ?? null, row.atr ?? null, row.vol_ratio ?? null, row.slope20 ?? null,
    row.slope60 ?? null, row.pullback20 ?? null, row.rebound20 ?? null]);
  rows.sort((a, b) => String(a[0]).localeCompare(String(b[0])));
  const charts = (manifest?.stock_exports ?? []).map((row) => [row.code ?? "", row.chart_sha256 ?? null]);
  charts.sort((a, b) => String(a[0]).localeCompare(String(b[0])));
  // Publication hashes include same-date repairs to historical candles.
  return JSON.stringify([CLASSIC_PATTERN_VERSION, snapshot.snapshot?.scanned_at ?? null, rows, charts]);
}

export function patternScanSource(snapshot?: SourceSnapshot): string {
  if (!snapshot?.rows.length) return "";
  return snapshot.pattern_scan_source || createPatternScanSource(snapshot);
}
