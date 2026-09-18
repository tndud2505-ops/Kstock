import { useEffect, useMemo, useState } from "react";
import type { PublicStockCandle } from "@shared/types/publicStocks";
import { analyzeClassicPatterns, candleDateKey, type PatternAnalysis, type PatternOptions } from "./classicPatterns";

type CachedChart = { candles: PublicStockCandle[]; analyses: Map<number, PatternAnalysis> };
const cache = new Map<string, CachedChart>();
const MAX_CACHED_CHARTS = 3500;
const CONCURRENCY = 6;
type ScanState = { key: string; results: Map<string, PatternAnalysis>; errors: number; done: number; running: boolean };

async function loadChart(code: string, epoch: string, signal: AbortSignal): Promise<CachedChart> {
  const key = `${epoch}:${code}`;
  const saved = cache.get(key);
  if (saved) return saved;
  if (!/^\d{6}$/.test(code)) throw new Error("Invalid public stock code");
  const request = new AbortController();
  const abort = () => request.abort();
  signal.addEventListener("abort", abort, { once: true });
  if (signal.aborted) request.abort();
  const timer = window.setTimeout(abort, 15000);
  try {
    // The same published daily chart used by the detail page. No broker/private API.
    const response = await fetch(`/data/stocks/${code}-chart.json`, {
      headers: { Accept: "application/json" }, signal: request.signal,
    });
    if (!response.ok) throw new Error(`Public chart HTTP ${response.status}`);
    const text = await response.text();
    if (text.length > 2_000_000) throw new Error("Public chart exceeds the size bound");
    const chart = JSON.parse(text.replace(/^\uFEFF/, ""));
    if (chart?.code !== code || !Array.isArray(chart.candles)) throw new Error("Public chart contract mismatch");
    const entry: CachedChart = { candles: chart.candles, analyses: new Map() };
    if (cache.size >= MAX_CACHED_CHARTS) cache.delete(cache.keys().next().value!);
    cache.set(key, entry);
    return entry;
  } finally {
    window.clearTimeout(timer);
    signal.removeEventListener("abort", abort);
  }
}

/** Lazy, bounded full-set scan, AFTER existing AND filters and BEFORE pagination. */
export function usePatternScan(rows: { code: string }[], options: PatternOptions, epoch: string) {
  const enabled = Boolean(options.kind);
  const codesKey = useMemo(() => enabled ? [...new Set(rows.map((row) => row.code))].sort().join(",") : "", [rows, enabled]);
  const key = `${epoch}:${options.lookback}:${codesKey}`;
  const [paused, setPaused] = useState(false);
  const [retry, setRetry] = useState(0);
  const [state, setState] = useState<ScanState>({ key: "", results: new Map(), errors: 0, done: 0, running: false });
  useEffect(() => { setPaused(false); }, [key, enabled]);
  useEffect(() => {
    if (!enabled || paused) return;
    const codes = codesKey ? codesKey.split(",") : [];
    const controller = new AbortController();
    let active = true, cursor = 0, done = 0, errors = 0, lastPublish = 0;
    const results = new Map<string, PatternAnalysis>();
    const publish = (running: boolean, force = false) => {
      if (!active || (!force && Date.now() - lastPublish < 120)) return;
      lastPublish = Date.now();
      setState({ key, results: new Map(results), errors, done, running });
    };
    publish(codes.length > 0, true);
    const worker = async () => {
      while (active && cursor < codes.length) {
        const code = codes[cursor++];
        try {
          const chart = await loadChart(code, epoch, controller.signal);
          if (!active) return;
          let analysis = chart.analyses.get(options.lookback);
          if (!analysis) {
            analysis = analyzeClassicPatterns(chart.candles, options.lookback);
            chart.analyses.set(options.lookback, analysis);
          }
          results.set(code, analysis);
        } catch {
          if (!active) return;
          errors += 1;
        }
        done += 1;
        publish(true);
        if (done % 8 === 0) await new Promise((resolve) => window.setTimeout(resolve, 0));
      }
    };
    void Promise.all(Array.from({ length: Math.min(CONCURRENCY, codes.length) }, worker)).then(() => publish(false, true));
    return () => { active = false; controller.abort(); };
  }, [key, codesKey, epoch, options.lookback, enabled, paused, retry]);

  const current = state.key === key ? state : { key, results: new Map<string, PatternAnalysis>(), errors: 0, done: 0, running: enabled };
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
  return { ...current, ...summary, total: codesKey ? codesKey.split(",").length : 0,
    running: enabled && !paused && current.running, paused,
    stop: () => setPaused(true), resume: () => { setPaused(false); setRetry((value) => value + 1); } };
}

export type PatternScanProgress = ReturnType<typeof usePatternScan>;
