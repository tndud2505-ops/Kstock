import test from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { readFileSync, readdirSync, writeFileSync, existsSync } from "node:fs";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const compiled = buildSync({ entryPoints: [resolve(here, "classicPatterns.ts")], bundle: true, write: false, platform: "node", format: "esm" });
const api = await import(`data:text/javascript;base64,${Buffer.from(compiled.outputFiles[0].text).toString("base64")}`);
const { analyzeClassicPatterns: analyze, matchingPattern: match, DEFAULT_PATTERN_OPTIONS: defaults } = api;
const savedBuild = buildSync({ entryPoints: [resolve(here, "publishedAnalysis.ts")], bundle: true, write: false, platform: "node", format: "esm" });
const savedApi = await import(`data:text/javascript;base64,${Buffer.from(savedBuild.outputFiles[0].text).toString("base64")}`);

/** Deliberately synthetic daily bars for algorithm tests, never public snapshots. */
function bars(anchors, length = 120) {
  return Array.from({ length }, (_, i) => {
    let a = anchors[0], b = anchors[anchors.length - 1];
    for (let j = 1; j < anchors.length; j++) if (i <= anchors[j][0]) { a = anchors[j - 1]; b = anchors[j]; break; }
    const close = a[1] + (b[1] - a[1]) * (i - a[0]) / Math.max(1, b[0] - a[0]);
    return { date: new Date(Date.UTC(2025, 0, 1 + i)).toISOString().slice(0, 10), open: close, high: close + .1, low: close - .1, close, volume: 100 };
  });
}
const flip = (source) => source.map((bar) => ({ ...bar, open: 300 - bar.open, high: 300 - bar.low, low: 300 - bar.high, close: 300 - bar.close }));
const w = bars([[0,130],[20,135],[45,140],[60,128],[75,100],[89,114],[104,101],[110,108],[116,118],[119,120]]);
const inverse = bars([[0,150],[50,155],[60,155],[75,116],[82,130],[91,100],[99,130],[107,117],[113,127],[118,136],[119,137]]);
const ascending = bars([[0,90],[45,93],[65,100],[75,80],[87,100],[99,88],[110,100],[115,94],[119,106]]);
const symmetrical = bars([[0,90],[45,95],[65,110],[75,80],[87,105],[99,88],[110,100],[115,94],[119,110]]);
const box = bars([[0,90],[45,93],[65,100],[75,80],[87,100],[99,80],[110,100],[115,80],[119,88]]);
const trend = bars([[0,80],[45,85],[60,88],[65,100],[72,90],[80,110],[87,100],[95,120],[102,110],[112,130],[116,120],[119,125]]);
const flag = bars([[0,100],[70,99],[75,100],[90,130],[94,122],[98,127],[102,119],[106,124],[110,116],[116,131],[119,134]]);
const pennant = bars([[0,100],[70,99],[75,100],[90,130],[94,120],[98,128],[102,122],[106,126],[110,124],[116,133],[119,135]]);

const fixtures = {
  double_bottom: w, double_top: flip(w), inverse_head_shoulders: inverse, head_shoulders: flip(inverse),
  ascending_triangle: ascending, descending_triangle: flip(ascending), symmetrical_triangle: symmetrical,
  range: box, uptrend: trend, downtrend: flip(trend), bull_flag: flag, bear_flag: flip(flag),
  bull_pennant: pennant, bear_pennant: flip(pennant),
  support: bars([[0,90],[45,93],[65,100],[75,80],[87,100],[99,80],[110,100],[115,80],[119,81]]),
  resistance: bars([[0,90],[45,93],[65,100],[75,80],[87,100],[99,80],[110,100],[115,80],[119,99]]),
};
for (const [kind, data] of Object.entries(fixtures)) test(`synthetic geometry: ${kind}`, () => {
  const analysis = analyze(data, 120);
  assert.equal(analysis.status, "ok");
  assert.ok(analysis.matches.some((entry) => entry.kind === kind && entry.stage !== "invalidated"), `${kind}: ${analysis.matches.map((x) => x.kind + '/' + x.stage).join(', ')}`);
});

test("combined chart selections roundtrip and intersect without replacing other filters", () => {
  const options = { ...defaults, kind: "double_bottom", facts: ["uptrend", "support"], setups: ["UP_CHANNEL", "BREAKOUT_READY"] };
  const params = api.writePatternOptions(new URLSearchParams("industry=IT&pattern=EARLY_TURN"), options);
  assert.deepEqual(api.readPatternOptions(params), options);
  assert.equal(params.get("pattern"), "EARLY_TURN");
  assert.equal(params.get("industry"), "IT");
  assert.equal(api.readPatternOptions(new URLSearchParams("setup=UNKNOWN&chart_fact=double_top")).setups.length, 0);
  assert.equal(api.readPatternOptions(new URLSearchParams("chart_fact=double_top")).facts.length, 0);
  const analysis = analyze(w), trendMatch = analyze(trend).matches.find((m) => m.kind === "uptrend");
  const row = { facts: { status: "ok", setups: ["UP_CHANNEL"] }, windows: { 120: { ...analysis, matches: [...analysis.matches, trendMatch] } } };
  assert.equal(savedApi.matchesChartSelection(row, { ...defaults, kind: "double_bottom", facts: ["uptrend"], setups: ["UP_CHANNEL"] }), true);
  assert.equal(savedApi.matchesChartSelection(row, { ...defaults, kind: "double_bottom", facts: ["downtrend"], setups: ["UP_CHANNEL"] }), false);
  assert.equal(savedApi.matchesChartSelection(row, { ...defaults, setups: ["TIGHT_BASE"] }), false);
});

test("trend guides begin at their own observed anchor, not a negative back-projection", () => {
  for (const source of [trend, flip(trend)]) {
    const item = analyze(source).matches.find((m) => m.kind === "uptrend" || m.kind === "downtrend");
    assert.ok(item);
    for (const guide of item.guides) {
      assert.ok(guide.from.price > 0 && guide.to.price > 0);
      assert.ok(item.points.some((p) => p.date === guide.from.date && p.price === guide.from.price));
    }
  }
});

test("same-date candle repair invalidates saved overlay identity", async () => {
  const content = JSON.stringify(w.map((b) => [b.date, b.open, b.high, b.low, b.close, b.volume]));
  const identity = await savedApi.sha256(new TextEncoder().encode(content).buffer);
  const analysis = { ...analyze(w), source_bars: 120, ohlcv_sha256: identity };
  await savedApi.verifyChartWindow(analysis, w, 120);
  const repaired = structuredClone(w); repaired[119].volume += 1;
  await assert.rejects(savedApi.verifyChartWindow(analysis, repaired, 120), /일봉이 다릅니다/);
  assert.throws(() => savedApi.parsePublishedIndex({ rows: { "../../bad": {} }, scanner_sha256: "a".repeat(64) }), /형식 오류/);
});

test("W/M require close confirmation, not a wick", () => {
  const forming = bars([[0,130],[45,140],[60,128],[75,100],[89,114],[104,101],[119,112]]);
  forming[119].high = 120;
  const found = match(analyze(forming), { ...defaults, kind: "double_bottom", recent: 20, stage: "forming" });
  assert.ok(found);
  assert.equal(found.breakoutDate, null);
  assert.equal(match(analyze(forming), { ...defaults, kind: "double_bottom", recent:20, stage:"confirmed" }), null);
});
test("post-breakout return invalidates; a later recovery does not erase it", () => {
  const data = bars([[0,130],[45,140],[60,128],[75,100],[89,114],[104,101],[113,118],[116,111],[119,120]]);
  const result = analyze(data);
  assert.ok(result.matches.some((x) => x.kind === "double_bottom" && x.stage === "invalidated"));
  assert.equal(match(result, { ...defaults, kind:"double_bottom", stage:"confirmed" }), null);
});
test("future candles are excluded including right-side pivot confirmation", () => {
  for (const data of Object.values(fixtures)) for (const index of [65,90,108,116]) {
    assert.deepEqual(analyze(data,60,data[index].date), analyze(data.slice(0,index+1),60));
  }
  for (const item of analyze(w).matches) assert.ok(api.candleDateKey(item.eventDate) >= api.candleDateKey(item.knownAt));
});
test("volume uses 20 preceding observations, excludes event bar and respects null", () => {
  const initial = match(analyze(w), { ...defaults, kind:"double_bottom", stage:"confirmed" });
  assert.ok(initial);
  const data = structuredClone(w), index = data.findIndex((b) => b.date === initial.breakoutDate);
  data[index].volume = 300;
  const positive = match(analyze(data), { ...defaults, kind:"double_bottom", stage:"confirmed", volume:true });
  assert.equal(positive?.volumeRatio,3);
  data[index - 1].volume = null;
  assert.equal(match(analyze(data), { ...defaults, kind:"double_bottom", volume:true }),null);
  data.forEach((bar) => { bar.volume = 0; });
  assert.equal(match(analyze(data), { ...defaults, kind:"double_bottom", stage:"confirmed" })?.volumeRatio,null);
});
test("insufficient periods are not silently shortened", () => {
  assert.equal(analyze(w,240).status,"insufficient");
  assert.equal(analyze(w.slice(-59),60).status,"insufficient");
  assert.equal(analyze(w,30).status,"invalid");
});
test("malformed, duplicate, unordered and impossible candles fail closed", () => {
  for (const mutate of [
    (b) => { b[100].close = null; }, (b) => { b[100].high = b[100].low - 1; },
    (b) => { b[100].date = b[99].date; }, (b) => { b[100].date = "2025-02-30"; },
    (b) => { b[100].open = NaN; }, (b) => { b.reverse(); },
  ]) { const data = structuredClone(w); mutate(data); assert.equal(analyze(data).status,"invalid"); }
  assert.equal(analyze(undefined).status,"insufficient");
});
test("flat lines and simple monotonic movement are not W/head/triangle/flag", () => {
  assert.deepEqual(analyze(bars([[0,100],[119,100]])).matches,[]);
  assert.deepEqual(analyze(bars([[0,100],[119,120]])).matches,[]);
});
test("displayed outer legs are observed prices, not predicted arms", () => {
  for (const data of Object.values(fixtures)) for (const item of analyze(data).matches) {
    assert.ok(item.trace.length >= item.points.length);
    for (const point of item.trace) {
      const bar = data.find((bar) => bar.date === point.date);
      assert.ok(bar && [bar.high,bar.low,bar.close].some((value) => Math.abs(value-point.price)<1e-6));
    }
  }
});
test("no preceding impulse means no flag or pennant", () => {
  const data = structuredClone(flag);
  for(let i=0;i<90;i++) Object.assign(data[i], { open:130, high:130.1,low:129.9,close:130 });
  assert.ok(!analyze(data).matches.some((x) => /flag|pennant/.test(x.kind)));
});
test("URL state roundtrips without altering existing scanner rules", () => {
  const params = new URLSearchParams("industry=software&rule=gap20:>=:-2&sort=user_score");
  const options = { ...defaults,kind:"double_bottom",lookback:60,recent:20,stage:"confirmed",volume:true };
  api.writePatternOptions(params,options);
  assert.deepEqual(api.readPatternOptions(params),options);
  assert.equal(params.get("industry"),"software"); assert.equal(params.getAll("rule").length,1);
  api.writePatternOptions(params,defaults);
  assert.equal(params.has("shape"),false);
  assert.equal(api.readPatternOptions(new URLSearchParams("shape=__proto__&shape_window=-3")).kind,"");
});

// Optional local evidence inventory. Report actual matches, never seed fake stock results.
if (process.env.KSTOCK_PATTERN_AUDIT === "1") {
  const root = resolve(here,"../../../.."), dataRoot = process.env.KSTOCK_PATTERN_DATA_ROOT || resolve(root,"public-web/public/data");
  const snapshot = JSON.parse(readFileSync(resolve(dataRoot,"scan-snapshot.json"),"utf8").replace(/^\uFEFF/,""));
  const available = new Set(readdirSync(resolve(dataRoot,"stocks")));
  const counts = {}, examples = {}, statuses = {}, dates = {}, rows = [];
  for (const row of snapshot.rows || []) {
    const path = resolve(dataRoot,`stocks/${row.code}-chart.json`);
    if(!available.has(`${row.code}-chart.json`)) continue;
    const chart = JSON.parse(readFileSync(path,"utf8").replace(/^\uFEFF/,""));
    const analysis = analyze(chart.candles);
    statuses[analysis.status]=(statuses[analysis.status]||0)+1;
    dates[analysis.asOf]=(dates[analysis.asOf]||0)+1;
    for(const kind of Object.keys(api.PATTERN_LABELS)) {
      const item = match(analysis,{...defaults,kind});
      if(!item) continue;
      counts[kind]=(counts[kind]||0)+1;
      if(!examples[kind]) examples[kind]={code:row.code,name:row.name,asOf:item.asOf,stage:item.stage};
      rows.push({code:row.code,kind,stage:item.stage,asOf:item.asOf});
    }
  }
  const report = { snapshotRows:snapshot.rows.length, statuses,dates,counts,examples,rows };
  if(existsSync(resolve(root,"tmp"))) writeFileSync(process.env.KSTOCK_PATTERN_AUDIT_OUTPUT || resolve(root,"tmp/classic-pattern-audit.json"),JSON.stringify(report,null,2));
  console.log("ACTUAL_PUBLISHED_DATA_AUDIT",JSON.stringify({...report,rows:undefined}));
}
