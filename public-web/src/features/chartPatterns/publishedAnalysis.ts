import type { PeriodPatternIndex } from "./timeframeSearch";
import type { ChartComparison } from "@shared/types/chartComparison";
import type { MarketCalendar } from "./marketSession";
import type { PublicSignalRow } from "@shared/types/publicSignals";
import type { PublicStockCandle } from "@shared/types/publicStocks";
import { fetchPublicDataManifest } from "../../api/publicDataMeta";
import { validSearchHistory, type SearchHistory } from "./searchRuleHistory";
import { comparisonAnalysis, withoutComparisonGeometry } from "./comparisonPresentation";
import {
  PATTERN_LABELS, candleDateKey, matchingPattern,
  type PatternAnalysis, type PatternMatch, type PatternObservation, type PatternOptions,
} from "./patternPresentation";

export type ChartFacts = {
  source: Record<string, number | string | null>;
  status: "ok" | "insufficient";
  setups: string[]; cautions: string[]; legacy_primary: string; legacy_projection_matches: boolean;
};
export type AnalysisDescriptor = { path: string; bytes: number; sha256: string };
export type PublishedAnalysisRelease = { descriptor: AnalysisDescriptor; scannerSha256: string };
export type PublishedChartRow = {
  period_patterns?: PeriodPatternIndex;
  period_source_sha256?: string;
  comparison?: ChartComparison;
  search_history?: SearchHistory;
  code: string; facts: ChartFacts; input_id?: string; chart_sha256?: string;
  detail: AnalysisDescriptor | null; windows: Record<string, PatternAnalysis<PatternObservation>>;
};
export type PublishedChartIndex = {
  market_calendar?: MarketCalendar | null;
  schema_version: number; scanner_as_of: string | null; scanner_sha256: string;
  algorithm_version: string; logic_sha256: string; rows: Record<string, PublishedChartRow>;
};

/** Search availability only; never remove a symbol from the collection universe. */
export function publishedSearchAvailability(rows: Iterable<PublishedChartRow>, expectedSession: string | null) {
  const dated = [...rows].flatMap(row => {
    const daily = row.windows[120], date = daily?.asOf ? candleDateKey(daily.asOf) : "";
    return row.detail && daily?.status !== "invalid" && date && (!expectedSession || date <= expectedSession)
      ? [{ code: row.code, date }] : [];
  });
  // Compare symbols within this publication. An entire batch awaiting its next
  // refresh must not disappear simply because today's exchange has closed.
  const asOf = dated.reduce((latest, row) => row.date > latest ? row.date : latest, "") || null;
  return { asOf, codes: new Set(dated.filter(row => row.date === asOf).map(row => row.code)) };
}
export type PublishedChartDetail = {
  comparison?: ChartComparison;
  search_history?: SearchHistory;
  schema_version: number; code: string; input_id: string; chart_sha256: string; facts: ChartFacts;
  windows: Record<string, PatternAnalysis & { source_bars: number; ohlcv_sha256: string }>;
};
const object = (value: unknown): value is Record<string, unknown> => Boolean(value) && typeof value === "object" && !Array.isArray(value);
const digestPattern = /^[a-f0-9]{64}$/;
export const unavailableAnalysis = (reason: string): PatternAnalysis => ({ status: "invalid", reason, bars: 0, asOf: null, matches: [] });

function validObservation(value: unknown): value is PatternObservation {
  if (!object(value)) return false;
  return typeof value.id === "string" && typeof value.kind === "string" && Object.prototype.hasOwnProperty.call(PATTERN_LABELS, value.kind)
    && ["structure", "forming", "confirmed", "invalidated"].includes(String(value.stage))
    && ["up", "down", "neutral"].includes(String(value.direction))
    && Number.isInteger(value.barsAgo) && Number(value.barsAgo) >= 0
    && [value.asOf, value.startDate, value.knownAt, value.eventDate].every((date) => typeof date === "string" && Boolean(candleDateKey(date)))
    && candleDateKey(String(value.eventDate)) >= candleDateKey(String(value.knownAt))
    && (value.breakoutDate === null || (typeof value.breakoutDate === "string" && Boolean(candleDateKey(value.breakoutDate))))
    && (value.volumeRatio === null || (typeof value.volumeRatio === "number" && Number.isFinite(value.volumeRatio) && value.volumeRatio >= 0));
}
function validAnalysis(value: unknown): value is PatternAnalysis<PatternObservation> {
  return object(value) && ["ok", "insufficient", "invalid"].includes(String(value.status))
    && typeof value.reason === "string" && Number.isInteger(value.bars) && Number(value.bars) >= 0
    && (value.asOf === null || (typeof value.asOf === "string" && Boolean(candleDateKey(value.asOf))))
    && Array.isArray(value.matches) && value.matches.every(validObservation)
    && (value.status === "ok" || value.matches.length === 0);
}
export function parsePublishedIndex(value: unknown): PublishedChartIndex {
  if (!object(value) || !object(value.rows) || typeof value.scanner_sha256 !== "string" || !digestPattern.test(value.scanner_sha256))
    throw new Error("사전 분석 자료 형식 오류");
  if (value.score_effect !== undefined && value.score_effect !== "none" && value.score_effect !== "public_comparison_only") throw new Error("공개 분석 권한 오류");
  for (const [code, row] of Object.entries(value.rows)) {
    if (object(row) && row.comparison !== undefined && (!validComparison(row.comparison)
      || row.comparison.status === "ok" && candleDateKey(row.comparison.asOf ?? "") !== candleDateKey(String(value.comparison_as_of ?? "")))) delete row.comparison;
    if (object(row) && row.search_history !== undefined && !validSearchHistory(row.search_history)) throw new Error("검색 이력 자료 형식 오류");
    if (!/^\d{6}$/.test(code) || !object(row) || row.code !== code || !object(row.facts)
        || !object(row.facts.source) || !Array.isArray(row.facts.setups) || !Array.isArray(row.facts.cautions)
        || !object(row.windows) || ![60, 120, 240].every((period) => validAnalysis((row.windows as Record<string, unknown>)[period])))
      throw new Error("종목별 사전 분석 자료 형식 오류");
    if (row.period_patterns !== undefined) {
      if (!object(row.period_patterns)) delete row.period_patterns;
      else for (const interval of ["week", "month"]) {
        if (!validAnalysis(row.period_patterns[interval])) delete row.period_patterns[interval];
      }
    }
    if (row.detail !== null && (!object(row.detail) || typeof row.detail.path !== "string"
        || !new RegExp(`^data/chart-analysis/${code}-[a-f0-9]{64}\\.json$`).test(row.detail.path)
        || !digestPattern.test(String(row.detail.sha256)) || !Number.isInteger(row.detail.bytes)))
      throw new Error("분석 상세 자료 경로 오류");
  }
  return value as unknown as PublishedChartIndex;
}

async function fetchBytes(path: string, signal?: AbortSignal, max = 64 * 1024 * 1024): Promise<ArrayBuffer> {
  const controller = new AbortController();
  const abort = () => controller.abort();
  signal?.addEventListener("abort", abort, { once: true });
  if (signal?.aborted) controller.abort();
  const timer = setTimeout(abort, 15000);
  try {
    const immutable = /^\/data\/chart-analysis\/(\d{6}|search-history)-[a-f0-9]{64}\.json$/.test(path);
    const response = await fetch(path, { signal: controller.signal, cache: immutable ? "default" : "no-cache", headers: { Accept: "application/json" } });
    if (!response.ok) throw new Error("사전 분석 자료를 불러오지 못했습니다");
    if (Number(response.headers.get("content-length") || 0) > max) throw new Error("분석 자료 크기 오류");
    const bytes = await response.arrayBuffer();
    if (bytes.byteLength > max) throw new Error("분석 자료 크기 오류");
    return bytes;
  } catch (error) {
    if (signal?.aborted) throw error;
    if (error instanceof Error && /[가-힣]/.test(error.message)) throw error;
    throw new Error(controller.signal.aborted
      ? "사전 분석 자료를 불러오지 못했습니다 · 응답 시간 초과"
      : "사전 분석 자료를 불러오지 못했습니다 · 연결을 확인하고 다시 불러오세요");
  } finally { clearTimeout(timer); signal?.removeEventListener("abort", abort); }
}
export const sha256 = async (bytes: ArrayBuffer) => Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)), (b) => b.toString(16).padStart(2, "0")).join("");
const parseBytes = (bytes: ArrayBuffer): unknown => JSON.parse(new TextDecoder().decode(bytes).replace(/^\uFEFF/, ""));
export function parseAnalysisRelease(value: unknown): PublishedAnalysisRelease {
  const manifest = object(value) ? value : {};
  const hashes = object(manifest.artifact_hashes) ? manifest.artifact_hashes : {};
  const descriptor = hashes["data/chart-analysis.json"];
  const scanner = hashes["data/scan-snapshot.json"];
  if (!object(descriptor) || descriptor.path !== "data/chart-analysis.json"
      || !digestPattern.test(String(descriptor.sha256)) || !Number.isInteger(descriptor.bytes)
      || Number(descriptor.bytes) <= 0 || !object(scanner) || !digestPattern.test(String(scanner.sha256)))
    throw new Error("사전 분석 자료가 아직 배포되지 않았습니다");
  return { descriptor: descriptor as AnalysisDescriptor, scannerSha256: String(scanner.sha256) };
}
export async function fetchAnalysisRelease(signal?: AbortSignal) {
  if (signal?.aborted) throw signal.reason;
  const manifest = await fetchPublicDataManifest(signal);
  if (signal?.aborted) throw signal.reason;
  if (!manifest) throw new Error("사전 분석 자료를 불러오지 못했습니다 · 연결을 확인하고 다시 불러오세요");
  return parseAnalysisRelease(manifest);
}
export async function fetchPublishedIndex(release: PublishedAnalysisRelease, signal?: AbortSignal) {
  const bytes = await fetchBytes(`/${release.descriptor.path}`, signal);
  if (bytes.byteLength !== release.descriptor.bytes || await sha256(bytes) !== release.descriptor.sha256)
    throw new Error("분석 요약 무결성 불일치 · 배포 자료를 다시 확인하세요");
  const payload = parseBytes(bytes);
  if (object(payload) && payload.search_history_artifact !== undefined) {
    const artifact = payload.search_history_artifact;
    if (!object(artifact) || !/^data\/chart-analysis\/search-history-[a-f0-9]{64}\.json$/.test(String(artifact.path))
        || !digestPattern.test(String(artifact.sha256)) || !Number.isInteger(artifact.bytes) || Number(artifact.bytes) <= 0)
      throw new Error("검색 이력 자료 경로 오류");
    const historyBytes = await fetchBytes(`/${artifact.path}`, signal);
    if (historyBytes.byteLength !== artifact.bytes || await sha256(historyBytes) !== artifact.sha256)
      throw new Error("검색 이력 자료 무결성 불일치");
    const historyPayload = parseBytes(historyBytes);
    if (!object(historyPayload) || typeof historyPayload.search_history_payload !== "string") throw new Error("검색 이력 자료 형식 오류");
    payload.search_history_payload = historyPayload.search_history_payload;
  }
  const index = parsePublishedIndex(payload);
  if (index.scanner_sha256 !== release.scannerSha256) throw new Error("검색 자료와 분석 자료의 세대가 다릅니다");
  if (object(payload) && typeof payload.search_history_payload === "string") {
    const compressed = Uint8Array.from(atob(payload.search_history_payload), (c) => c.charCodeAt(0));
    const reader = new Blob([compressed]).stream().pipeThrough(new DecompressionStream("gzip")).getReader();
    const chunks: Uint8Array[] = []; let length = 0;
    try {
      for (;;) {
        const chunk = await reader.read(); if (chunk.done) break;
        length += chunk.value.byteLength;
        if (length > 64 * 1024 * 1024) throw new Error("검색 이력 자료 크기 오류");
        chunks.push(chunk.value);
      }
    } finally { await reader.cancel(); }
    const raw = new Uint8Array(length); let offset = 0;
    for (const chunk of chunks) { raw.set(chunk, offset); offset += chunk.byteLength; }
    const histories = JSON.parse(new TextDecoder().decode(raw));
    if (!object(histories)) throw new Error("검색 이력 자료 형식 오류");
    for (const [code, history] of Object.entries(histories)) {
      if (!index.rows[code] || !validSearchHistory(history)) throw new Error("검색 이력 자료 형식 오류");
      index.rows[code].search_history = history;
    }
    delete payload.search_history_payload;
  }
  return index;
}
export async function fetchPublishedDetail(row: PublishedChartRow, signal?: AbortSignal): Promise<PublishedChartDetail> {
  if (!row.detail) throw new Error("종목별 사전 분석 자료 없음");
  const bytes = await fetchBytes(`/${row.detail.path}`, signal, 2 * 1024 * 1024);
  if (bytes.byteLength !== row.detail.bytes || await sha256(bytes) !== row.detail.sha256) throw new Error("분석 상세 자료 무결성 불일치");
  const value = parseBytes(bytes);
  if (!object(value) || value.code !== row.code || value.input_id !== row.input_id || value.chart_sha256 !== row.chart_sha256 || !object(value.windows))
    throw new Error("분석 자료 세대 불일치");
  if (value.search_history !== undefined && !validSearchHistory(value.search_history)) throw new Error("검색 이력 자료 형식 오류");
  for (const window of Object.values(value.windows)) {
    if (!validAnalysis(window) || !window.matches.every((m) => {
      const match = m as PatternMatch;
      const point = (p: unknown) => object(p) && typeof p.date === "string" && Boolean(candleDateKey(p.date))
        && typeof p.price === "number" && Number.isFinite(p.price) && p.price > 0 && typeof p.label === "string";
      return Array.isArray(match.points) && match.points.every(point) && Array.isArray(match.trace) && match.trace.every(point)
        && Array.isArray(match.guides) && match.guides.every((g) => point(g.from) && point(g.to))
        && (match.breakout === null || point(match.breakout));
    })) throw new Error("분석 좌표 형식 오류");
  }
  if (value.comparison !== undefined && (!row.comparison || !validComparison(value.comparison) || JSON.stringify(withoutComparisonGeometry(value.comparison)) !== JSON.stringify(withoutComparisonGeometry(row.comparison))))
    delete value.comparison;
  return value as unknown as PublishedChartDetail;
}

/** Check same-session input repairs too; never substitute new formulas for missing facts. */
export function factsMatchRow(facts: ChartFacts, row: PublicSignalRow): boolean {
  return Object.entries(facts.source).every(([key, expected]) => {
    const raw = key === "primary_chart_state" ? row.primary_chart_state || row.pattern_name || "NONE"
      : (row as unknown as Record<string, unknown>)[key];
    const actual = typeof raw === "number" ? Number.isFinite(raw) ? raw : null : raw ?? null;
    return actual === expected;
  });
}
export function matchesChartSelection(row: PublishedChartRow | undefined, options: PatternOptions, comparison = false): boolean {
  if (!row) return false;
  const analysis = comparison ? comparisonAnalysis(row.comparison) : row.windows[options.lookback];
  if (options.setups.length && (row.facts.status !== "ok" || !options.setups.every((setup) => row.facts.setups.includes(setup)))) return false;
  if (!options.facts.every((kind) => Boolean(matchingPattern(analysis, { ...options, kind })))) return false;
  return !options.kind || Boolean(matchingPattern(analysis, options));
}
export async function verifyChartWindow(analysis: PublishedChartDetail["windows"][string], candles: PublicStockCandle[] | undefined, period: number): Promise<void> {
  if (!Array.isArray(candles)) throw new Error("차트 일봉을 불러오는 중입니다");
  const selected = candles.slice(-period);
  const content = JSON.stringify(selected.map((bar) => [bar.date, bar.open ?? null, bar.high ?? null, bar.low ?? null, bar.close ?? null, bar.volume ?? null]));
  const digest = await sha256(new TextEncoder().encode(content).buffer);
  if (selected.length !== analysis.source_bars || digest !== analysis.ohlcv_sha256)
    throw new Error("차트와 사전 분석의 일봉이 다릅니다. 자료 갱신 후 다시 확인하세요");
}

/** Verify the complete fallback period input, including indicator warmup. */
export async function verifyPeriodChartSource(code: string, expectedHash: string, chart: { candles?: PublicStockCandle[]; indicator_history?: PublicStockCandle[] }, signal?: AbortSignal) {
  if (!/^\d{6}$/.test(code) || !digestPattern.test(expectedHash)) throw new Error("주·월봉 원본 확인 불가");
  const bytes = await fetchBytes(`/data/stocks/${code}-chart.json`, signal);
  if (await sha256(bytes) !== expectedHash) throw new Error("주·월봉 원본 불일치");
  const saved = JSON.parse(new TextDecoder().decode(bytes).replace(/^\uFEFF/, ""));
  const input = (value: typeof chart) => JSON.stringify([...new Map([...(value.indicator_history ?? []), ...(value.candles ?? [])]
    .map(bar => [bar.date.slice(0, 10).replace(/-/g, ""), bar])).entries()]
    .sort(([a], [b]) => a.localeCompare(b)).map(([date, bar]) => [date, bar.open ?? null, bar.high ?? null, bar.low ?? null, bar.close ?? null, bar.volume ?? null]));
  if (input(saved) !== input(chart)) throw new Error("주·월봉 차트와 검색 원본 불일치");
  return expectedHash;
}

function validComparison(v: unknown): v is ChartComparison {
  if (!object(v) || v.score_effect !== "public_comparison_only" || v.window !== 120 || typeof v.policy !== "string"
    || !["ok", "insufficient", "invalid"].includes(String(v.status)) || typeof v.reason !== "string" || !Array.isArray(v.evidence)) return false;
  const score = (x: unknown) => x === null || typeof x === "number" && Number.isFinite(x) && x >= 0 && x <= 100;
  const point = (p: unknown) => object(p) && typeof p.date === "string" && Boolean(candleDateKey(p.date))
    && typeof p.price === "number" && Number.isFinite(p.price) && p.price > 0 && typeof p.label === "string";
  const geometry = (g: unknown) => g === undefined || object(g) && Array.isArray(g.points) && g.points.every(point)
    && Array.isArray(g.trace) && g.trace.every(point) && Array.isArray(g.guides) && g.guides.every(v => object(v) && point(v.from) && point(v.to))
    && (g.breakout === null || point(g.breakout));
  if (!score(v.chartScore) || !score(v.trendScore) || v.status !== "ok" && (v.chartScore !== null || v.trendScore !== null)) return false;
  return v.evidence.every(e => object(e) && typeof e.id === "string" && typeof e.kind === "string" && typeof e.label === "string"
    && typeof e.source === "string" && object(e.raw) && object(e.components) && typeof e.selected === "boolean" && geometry(e.geometry)
    && typeof e.phase === "string" && typeof e.knownAt === "string" && typeof e.signalDate === "string"
    && candleDateKey(e.signalDate) >= candleDateKey(e.knownAt)
    && (e.contribution === null || typeof e.contribution === "number" && Number.isFinite(e.contribution) && Math.abs(e.contribution) <= 50));
}
