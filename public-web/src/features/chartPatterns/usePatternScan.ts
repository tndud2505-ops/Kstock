import { useMemo, useSyncExternalStore } from "react";
import { candleDateKey, type PatternOptions } from "./classicPatterns";
import { patternScanStore, type PatternScanState } from "./patternScanSession";

const EMPTY: PatternScanState = { results: new Map(), errors: 0, done: 0, total: 0, running: false, paused: false };
const emptySnapshot = () => EMPTY;
const noSubscribe = () => () => {};
const noAction = () => {};

/** Subscribe to a resumable job instead of recreating work on each route mount. */
export function usePatternScan(rows: { code: string }[], options: PatternOptions, source: string) {
  const enabled = Boolean(options.kind && source);
  const codesKey = useMemo(() => enabled ? [...new Set(rows.map((row) => row.code))].sort().join(",") : "", [rows, enabled]);
  const session = useMemo(() => enabled
    ? patternScanStore.get(source, codesKey ? codesKey.split(",") : [], options.lookback) : null,
  [source, codesKey, options.lookback, enabled]);
  const current = useSyncExternalStore(session?.subscribe ?? noSubscribe, session?.getSnapshot ?? emptySnapshot, emptySnapshot);
  const summary = useMemo(() => {
    let usable = 0, insufficient = 0, invalid = 0, stale = 0;
    const dates: string[] = [];
    for (const result of current.results.values()) {
      if (result.status === "ok") usable += 1;
      else if (result.status === "insufficient") insufficient += 1;
      else invalid += 1;
      const date = result.asOf ? candleDateKey(result.asOf) : "";
      if (date) {
        dates.push(date);
        const iso = `${date.slice(0, 4)}-${date.slice(4, 6)}-${date.slice(6, 8)}`;
        if (Date.now() - Date.parse(`${iso}T15:30:00+09:00`) > 10 * 86400000) stale += 1;
      }
    }
    dates.sort();
    return { usable, insufficient, invalid, stale, firstDate: dates[0] || null, lastDate: dates[dates.length - 1] || null };
  }, [current.results]);
  return { ...current, ...summary,
    running: enabled && !current.paused && (current.running || current.done < current.total),
    stop: session?.stop ?? noAction, resume: session?.resume ?? noAction };
}

export type PatternScanProgress = ReturnType<typeof usePatternScan>;
