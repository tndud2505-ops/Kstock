import test from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { createHash } from "node:crypto";
import { gzipSync } from "node:zlib";
const here = dirname(fileURLToPath(import.meta.url));
async function compile(name) {
  const built = buildSync({ entryPoints: [resolve(here, name)], bundle: true, write: false, platform: "node", format: "esm" });
  return import(`data:text/javascript;base64,${Buffer.from(built.outputFiles[0].text).toString("base64")}`);
}
const api = await compile("publishedAnalysis.ts");
const presentation = await compile("patternPresentation.ts");

test("detail choices contain only observed, recent matches under the current conditions", () => {
  const match = (kind, extra = {}) => ({ kind, stage: "forming", barsAgo: 1, volumeRatio: null, ...extra });
  const analysis = { status: "ok", matches: [
    match("double_bottom"), match("double_bottom", { barsAgo: 2 }),
    match("double_top", { barsAgo: 10 }), match("bear_flag", { stage: "invalidated" }),
    match("ascending_triangle", { stage: "confirmed", volumeRatio: 1.8 }),
    match("support", { stage: "structure" }),
  ] };
  const options = presentation.DEFAULT_PATTERN_OPTIONS;
  assert.deepEqual(presentation.availablePatternMatches(analysis, options).map(m => m.kind), ["double_bottom", "ascending_triangle", "support"]);
  assert.deepEqual(presentation.availablePatternMatches(analysis, {...options, volume:true, stage:"confirmed"}).map(m => m.kind), ["ascending_triangle", "support"]);
  assert.deepEqual(presentation.availablePatternMatches({...analysis, status:"invalid"}, options), []);
  assert.deepEqual(presentation.availablePatternMatches({...analysis, matches:[]}, options), []);
});
const { publishedIndexKey } = await compile("usePublishedChartIndex.ts");
const digest = (value) => createHash("sha256").update(value).digest("hex");
test("search omits missing or older symbol data and returns it after refresh without emptying an older batch", () => {
  const row = (code, date, detail = {}) => ({ code, detail, windows: { 120: { asOf: date, status: "ok" } } });
  const rows = [row("000001", "20261023"), row("000002", "20261019"), row("000003", null), row("000004", "20261023", null), row("000005", "20261026")];
  const original = structuredClone(rows);
  assert.deepEqual([...api.publishedSearchAvailability(rows, "20261023").codes], ["000001"]);
  assert.deepEqual(rows, original);
  // A later completed session does not hide the entire current publication.
  assert.deepEqual([...api.publishedSearchAvailability(rows.slice(0, 4), "20261026").codes], ["000001"]);
  const refreshed = [rows[0], row("000002", "20261023")];
  assert.deepEqual([...api.publishedSearchAvailability(refreshed, "20261023").codes], ["000001", "000002"]);
  assert.equal(api.publishedSearchAvailability([], "20261023").asOf, null);
});
test("period fallback verifies actual bars and warmup rather than trusting the index hash", async (t) => {
  const bar = { date: "20260924", open: 100, high: 120, low: 90, close: 110, volume: 10 };
  const chart = { code: "005930", candles: [bar], indicator_history: [{ ...bar, date: "20260923" }] };
  const bytes = JSON.stringify(chart), hash = digest(bytes);
  t.mock.method(globalThis, "fetch", async () => new Response(bytes));
  assert.equal(await api.verifyPeriodChartSource("005930", hash, chart), hash);
  await assert.rejects(api.verifyPeriodChartSource("005930", hash, { ...chart, indicator_history: [] }), /검색 원본 불일치/);
  await assert.rejects(api.verifyPeriodChartSource("005930", hash, { ...chart, candles: [{ ...bar, close: 111 }] }), /검색 원본 불일치/);
  await assert.rejects(api.verifyPeriodChartSource("005930", "0".repeat(64), chart), /원본 불일치/);
});
// Synthetic metadata only, never exported as public market observations.
const scanner = "f".repeat(64);
const data = JSON.stringify({ schema_version: 1, scanner_sha256: scanner, scanner_as_of: "2026-09-18", rows: {} });
const release = { descriptor: { path: "data/chart-analysis.json", bytes: Buffer.byteLength(data), sha256: digest(data) }, scannerSha256: scanner };

test("publication pointer requires an explicit same-origin precomputed artifact", () => {
  assert.throws(() => api.parseAnalysisRelease({}), /아직 배포/);
  assert.deepEqual(api.parseAnalysisRelease({artifact_hashes: {
    "data/chart-analysis.json": release.descriptor, "data/scan-snapshot.json": {sha256: scanner},
  }}), release);
  assert.throws(() => api.parseAnalysisRelease({artifact_hashes: {
    "data/chart-analysis.json": {...release.descriptor, path: "https://wrong.example/index.json"},
    "data/scan-snapshot.json": {sha256: scanner},
  }}), /아직 배포/);
});
test("saved index reads exactly one static file and verifies source identity", async (t) => {
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url) => {calls.push(url); return new Response(data);});
  const index = await api.fetchPublishedIndex(release);
  assert.equal(index.scanner_sha256, scanner);
  assert.deepEqual(calls, ["/data/chart-analysis.json"]);
});
test("corrupt index fails closed without falling back to candle scanning", async (t) => {
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url) => {calls.push(url); return new Response("{}");});
  await assert.rejects(api.fetchPublishedIndex(release), /무결성/);
  assert.deepEqual(calls, ["/data/chart-analysis.json"]);
});
test("compressed dated values are decoded from the same verified index", async (t) => {
  const history = { dates: ["20260923", "20260924"], columns: { gap20: [null, 1.2] } };
  const window = { status: "insufficient", reason: "warmup", bars: 2, matches: [], asOf: "20260924" };
  const row = { code: "005930", facts: { source: {}, setups: [], cautions: [] }, detail: null, windows: { 60: window, 120: window, 240: window } };
  const body = JSON.stringify({ ...JSON.parse(data), rows: { "005930": row }, search_history_payload: gzipSync(JSON.stringify({ "005930": history })).toString("base64") });
  const pointer = { ...release, descriptor: { ...release.descriptor, bytes: Buffer.byteLength(body), sha256: digest(body) } };
  t.mock.method(globalThis, "fetch", async () => new Response(body));
  const index = await api.fetchPublishedIndex(pointer);
  assert.deepEqual(index.rows["005930"].search_history, history);
  assert.equal(index.search_history_payload, undefined);
});
test("valid bytes from a different scanner generation are rejected", async (t) => {
  t.mock.method(globalThis, "fetch", async () => new Response(data));
  await assert.rejects(api.fetchPublishedIndex({...release, scannerSha256: "a".repeat(64)}), /세대/);
});
test("split search history verifies its immutable bytes and keeps legacy index compatibility", async (t) => {
  const history = { dates: ["20261023"], columns: { macd: [-0.0004], macd_histogram: [0.0007], bbw20: [10.2] } };
  const window = { status: "insufficient", reason: "warmup", bars: 1, matches: [], asOf: "20261023" };
  const row = { code: "005930", facts: { source: {}, setups: [], cautions: [] }, detail: null, windows: {60:window,120:window,240:window} };
  const historyBody=JSON.stringify({search_history_payload:gzipSync(JSON.stringify({"005930":history})).toString("base64")});
  const artifact={path:`data/chart-analysis/search-history-${digest(historyBody)}.json`,sha256:digest(historyBody),bytes:Buffer.byteLength(historyBody)};
  const body=JSON.stringify({...JSON.parse(data),rows:{"005930":row},search_history_artifact:artifact});
  const pointer={...release,descriptor:{...release.descriptor,bytes:Buffer.byteLength(body),sha256:digest(body)}};
  let corrupt=false;
  t.mock.method(globalThis,"fetch",async url=>new Response(url==="/data/chart-analysis.json"?body:corrupt?"{}":historyBody));
  assert.deepEqual((await api.fetchPublishedIndex(pointer)).rows["005930"].search_history,history);
  corrupt=true;
  await assert.rejects(api.fetchPublishedIndex(pointer),/무결성/);
});
test("network errors explain failure without starting another computation path", async (t) => {
  t.mock.method(globalThis, "fetch", async () => { throw new TypeError("Failed to fetch"); });
  await assert.rejects(api.fetchPublishedIndex(release), /사전 분석 자료를 불러오지 못했습니다/);
});
test("cache identity is content, not mount time, symbol selection or market date", () => {
  assert.deepEqual(publishedIndexKey(release), publishedIndexKey(structuredClone(release)));
  assert.notDeepEqual(publishedIndexKey(release), publishedIndexKey({...release,
    descriptor: {...release.descriptor, sha256: "a".repeat(64)}}));
  assert.notDeepEqual(publishedIndexKey(release), publishedIndexKey({...release, scannerSha256: "b".repeat(64)}));
});
test("scanner entry excludes legacy jobs and detector executable", () => {
  const built = buildSync({ entryPoints: [resolve(here, "../../pages/public/ScannerPage.tsx")], bundle: true,
    platform: "browser", format: "esm", write: false, metafile: true,
    external: ["*.css"], nodePaths: [resolve(here, "../../../node_modules")], treeShaking: true, minify: false,
    define: {"import.meta.env.DEV": "false", "import.meta.env.VITE_API_BASE": '""'},
  });
  assert.ok(!Object.keys(built.metafile.inputs).some((path) => /patternScan(Session|Source)\.ts$/.test(path)));
  const code = built.outputFiles[0].text;
  assert.ok(!code.includes("function analyzeClassicPatterns("));
  assert.ok(!code.includes("function reversalMatches("));
  assert.ok(code.includes("data/chart-analysis.json"));
});

const calendarApi = await compile("marketSession.ts");
const marketCalendar = { valid_from: "20250101", valid_to: "20271231", closed_dates: ["20261009"], time_zone: "Asia/Seoul", close_minutes: 930 };
test("daily freshness uses completed KRX sessions across holidays and weekends", () => {
  const expected = (iso) => calendarApi.latestCompletedSession(marketCalendar, new Date(iso));
  assert.equal(expected("2026-10-09T10:17:00+09:00"), "20261008");
  assert.equal(expected("2026-10-12T15:29:00+09:00"), "20261008");
  assert.equal(expected("2026-10-12T15:30:00+09:00"), "20261012");
  assert.equal(calendarApi.sessionLag("20261006", "20261008", marketCalendar), 2);
  assert.equal(calendarApi.sessionLag("20261008", "20261012", marketCalendar), 1);
  assert.equal(calendarApi.sessionLag("20261008", "20261008", marketCalendar), 0);
});
test("missing or expired calendars never claim current market data", () => {
  assert.equal(calendarApi.latestCompletedSession(undefined), null);
  assert.equal(calendarApi.latestCompletedSession(marketCalendar, new Date("2028-01-03T16:00:00+09:00")), null);
  assert.equal(calendarApi.latestCompletedSession({...marketCalendar, closed_dates: ["20260230"]}), null);
  assert.equal(calendarApi.sessionLag("20261009", "20261008", marketCalendar), null);
});

test("detail freshness calls out unknown and future price dates", () => {
  assert.equal(calendarApi.dailyFreshnessLabel("20261006", "20261008", marketCalendar), "2거래일 지연");
  assert.equal(calendarApi.dailyFreshnessLabel("20261008", "20261008", marketCalendar), null);
  assert.equal(calendarApi.dailyFreshnessLabel("20261009", "20261008", marketCalendar), "일봉 기준일 확인 필요");
  assert.equal(calendarApi.dailyFreshnessLabel("20260230", "20261008", marketCalendar), "일봉 기준일 확인 필요");
  assert.equal(calendarApi.dailyFreshnessLabel("20261008", null, undefined), "최신성 확인 불가");
});

test("publication lag waits for a confirmed scan of the newly closed session", () => {
  const lag = (scannedAt) => calendarApi.confirmedPublicationLag("20261120", "20261123", marketCalendar, scannedAt);
  assert.equal(lag("2026-11-23T06:46:39+09:00"), 0);
  assert.equal(lag("2026-11-23T17:36:00+09:00"), 1);
  assert.equal(lag(null), null);
});
