import type { PublicStockCandle } from "@shared/types/publicStocks";
import { analyzeClassicPatterns, type PatternAnalysis } from "./classicPatterns";

type CachedChart = { candles: PublicStockCandle[]; analyses: Map<number, PatternAnalysis> };
export type PatternScanState = {
  results: Map<string, PatternAnalysis>; errors: number; done: number; total: number;
  running: boolean; paused: boolean;
};
type Dependencies = {
  load: (code: string, signal: AbortSignal) => Promise<PublicStockCandle[]>;
  analyze: typeof analyzeClassicPatterns;
  concurrency: number;
};

async function loadPublicChart(code: string, signal: AbortSignal): Promise<PublicStockCandle[]> {
  if (!/^\d{6}$/.test(code)) throw new Error("Invalid public stock code");
  const request = new AbortController();
  const abort = () => request.abort();
  signal.addEventListener("abort", abort, { once: true });
  if (signal.aborted) abort();
  const timer = setTimeout(abort, 15000);
  try {
    const response = await fetch(`/data/stocks/${code}-chart.json`, {
      headers: { Accept: "application/json" }, signal: request.signal, cache: "no-cache",
    });
    if (!response.ok) throw new Error(`Public chart HTTP ${response.status}`);
    const text = await response.text();
    if (text.length > 2_000_000) throw new Error("Public chart exceeds the size bound");
    const chart = JSON.parse(text.replace(/^\uFEFF/, ""));
    if (chart?.code !== code || !Array.isArray(chart.candles)) throw new Error("Public chart contract mismatch");
    return chart.candles;
  } finally {
    clearTimeout(timer);
    signal.removeEventListener("abort", abort);
  }
}

/** Leaving a route cancels outstanding requests, not completed work or manual pause. */
export class PatternScanSession {
  private results = new Map<string, PatternAnalysis>();
  private failures = new Set<string>();
  private listeners = new Set<() => void>();
  private controller: AbortController | null = null;
  private paused = false;
  private lastPublish = 0;
  private publishTimer: ReturnType<typeof setTimeout> | null = null;
  private snapshot: PatternScanState;

  constructor(private codes: string[], private lookback: number,
    private charts: Map<string, CachedChart>, private dependencies: Dependencies) {
    this.hydrate();
    this.snapshot = this.capture();
  }

  get active() { return this.listeners.size > 0; }
  getSnapshot = () => this.snapshot;
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    // React StrictMode's subscribe/cleanup probe must not duplicate requests.
    queueMicrotask(() => { if (this.listeners.has(listener)) this.start(); });
    return () => {
      this.listeners.delete(listener);
      if (!this.active) this.interrupt();
    };
  };
  stop = () => { this.paused = true; this.interrupt(); };
  resume = () => {
    this.paused = false;
    this.failures.clear();
    this.publish(true);
    if (this.active) this.start();
  };

  private hydrate() {
    for (const code of this.codes) {
      const analysis = this.charts.get(code)?.analyses.get(this.lookback);
      if (analysis) { this.results.set(code, analysis); this.failures.delete(code); }
    }
  }
  private capture(): PatternScanState {
    return { results: new Map(this.results), errors: this.failures.size,
      done: this.results.size + this.failures.size, total: this.codes.length,
      running: this.controller !== null, paused: this.paused };
  }
  private publish(force = false) {
    const remaining = 120 - (Date.now() - this.lastPublish);
    if (!force && remaining > 0) {
      // Publish the trailing batch even if the final request is slow or stalled.
      if (this.publishTimer === null) this.publishTimer = setTimeout(() => this.publish(true), remaining);
      return;
    }
    if (this.publishTimer !== null) { clearTimeout(this.publishTimer); this.publishTimer = null; }
    this.lastPublish = Date.now();
    this.snapshot = this.capture();
    for (const listener of this.listeners) listener();
  }
  private interrupt() {
    const controller = this.controller;
    this.controller = null;
    controller?.abort();
    this.publish(true);
  }
  private start() {
    if (this.paused || this.controller) return;
    this.hydrate();
    const pending = this.codes.filter((code) => !this.results.has(code) && !this.failures.has(code));
    if (!pending.length) { this.publish(true); return; }
    const controller = new AbortController();
    this.controller = controller;
    this.publish(true);
    let cursor = 0;
    const current = () => this.controller === controller && !controller.signal.aborted;
    const worker = async () => {
      while (current() && cursor < pending.length) {
        const code = pending[cursor++];
        try {
          let cached = this.charts.get(code);
          if (!cached) {
            const candles = await this.dependencies.load(code, controller.signal);
            if (!current()) return;
            cached = { candles, analyses: new Map() };
            if (this.charts.size >= 3500) this.charts.delete(this.charts.keys().next().value!);
            this.charts.set(code, cached);
          }
          let analysis = cached.analyses.get(this.lookback);
          if (!analysis) {
            analysis = this.dependencies.analyze(cached.candles, this.lookback);
            cached.analyses.set(this.lookback, analysis);
          }
          this.results.set(code, analysis);
        } catch {
          if (!current()) return; // Navigation/stop is not a failed data request.
          this.failures.add(code);
        }
        this.publish();
        if (cursor % 8 === 0) await new Promise((resolve) => setTimeout(resolve, 0));
      }
    };
    void Promise.all(Array.from({ length: Math.min(this.dependencies.concurrency, pending.length) }, worker)).then(() => {
      if (!current()) return;
      this.controller = null;
      this.publish(true);
    });
  }
}

/** Bounded tab-local LRU; refresh/new tab starts a fresh inspection. */
export function createPatternScanStore(overrides: Partial<Dependencies> = {}) {
  const dependencies = { load: loadPublicChart, analyze: analyzeClassicPatterns, concurrency: 6, ...overrides };
  const sources = new Map<string, { charts: Map<string, CachedChart>; sessions: Map<string, PatternScanSession> }>();
  return {
    get(sourceKey: string, codes: string[], lookback: number) {
      let source = sources.get(sourceKey);
      if (!source) source = { charts: new Map(), sessions: new Map() };
      sources.delete(sourceKey);
      sources.set(sourceKey, source);
      for (const [key, candidate] of sources) {
        if (sources.size <= 2) break;
        if (key !== sourceKey && ![...candidate.sessions.values()].some((job) => job.active)) sources.delete(key);
      }
      const uniqueCodes = [...new Set(codes)].sort();
      const key = `${lookback}:${uniqueCodes.join(",")}`;
      let session = source.sessions.get(key);
      if (!session) session = new PatternScanSession(uniqueCodes, lookback, source.charts, dependencies);
      source.sessions.delete(key);
      source.sessions.set(key, session);
      for (const [oldKey, old] of source.sessions) {
        if (source.sessions.size <= 8) break;
        if (oldKey !== key && !old.active) source.sessions.delete(oldKey);
      }
      return session;
    },
  };
}

export const patternScanStore = createPatternScanStore();
