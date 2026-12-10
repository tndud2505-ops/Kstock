import test from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
async function compile(file) {
  const build = buildSync({ entryPoints: [resolve(here, file)], bundle: true, write: false, platform: "node", format: "esm" });
  return import(`data:text/javascript;base64,${Buffer.from(build.outputFiles[0].text).toString("base64")}`);
}
const api = await compile("analysisFindings.ts");
const model = await compile("patternPresentation.ts");
const saved = await compile("publishedAnalysis.ts");
const defaults = model.DEFAULT_PATTERN_OPTIONS;
const makeObservation = (id, kind, changes = {}) => ({
  id, kind, stage: model.isStructureKind(kind) ? "structure" : "forming", direction: "up",
  asOf: "20260918", startDate: "20260801", knownAt: "20260910", eventDate: "20260910",
  barsAgo: 6, breakoutDate: null, volumeRatio: null, ...changes,
});
const window = (matches = [], status = "ok") => ({ status, matches, asOf: "20260918", reason: "", bars: 120 });
const row = (matches = [], setups = []) => ({ code: "TEST", facts: { status: "ok", source: {}, setups, cautions: [] },
  windows: { 60: window(), 120: window(matches), 240: window([], "insufficient") }, detail: null });
const collect = (value, changes = {}, meta = {}) => api.collectAnalysisFindings(value, { ...defaults, ...changes }, meta);
const keys = (result) => result.items.map((entry) => entry.key).sort();

test("all findings and representative are independent of search selections and score projection", () => {
  const data = row([
    makeObservation("w", "double_bottom"), makeObservation("trend", "uptrend", { knownAt: "20260917", eventDate: "20260918", barsAgo: 0 }),
    makeObservation("support", "support"),
  ], ["UP_CHANNEL", "EARLY_TURN", "EXTENDED", "WEAK_MIXED"]);
  const baseline = collect(data);
  for (const selection of [
    { kind: "double_bottom" }, { facts: ["uptrend"] }, { setups: ["UP_CHANNEL"] },
    { kind: "double_bottom", facts: ["uptrend"], setups: ["UP_CHANNEL", "EARLY_TURN"] },
  ]) {
    const result = collect(data, selection);
    assert.deepEqual(result, baseline);
    const chosen = result.items.filter((entry) => api.findingWasSelected(entry, { ...defaults, ...selection }));
    assert.ok(chosen.length);
  }
  data.facts.legacy_projection = "EXTENDED";
  data.primary_chart_state = "TIGHT_BASE";
  data.chart_type_score = 999;
  assert.deepEqual(collect(data), baseline);
  assert.equal(baseline.representative.key, "kind:uptrend");
  assert.deepEqual(baseline.groups.map((group) => group.label), ["패턴 구조", "추세·위치", "검색 조합"]);
});

test("recognition/event recency rather than structural daily refresh chooses the representative", () => {
  const data = row([
    makeObservation("trend", "uptrend", { knownAt: "20260901", eventDate: "20260918", barsAgo: 0 }),
    makeObservation("w", "double_bottom", { knownAt: "20260914", eventDate: "20260914", barsAgo: 4 }),
  ], ["EARLY_TURN"]);
  assert.equal(collect(data).representative.key, "kind:double_bottom");
  data.windows[120].matches.push(makeObservation("fall", "double_top", { stage: "confirmed", eventDate: "20260917", direction: "down" }));
  assert.equal(collect(data).representative.key, "kind:double_top");
  data.windows[120].matches.reverse(); data.facts.setups.reverse();
  assert.equal(collect(data).representative.key, "kind:double_top");
});

test("date tie favors explicit observed state without favoring an upward direction", () => {
  const data = row([
    makeObservation("forming", "double_bottom", { knownAt: "20260917" }),
    makeObservation("confirmed", "double_top", { stage: "confirmed", eventDate: "20260917", direction: "down" }),
  ]);
  assert.equal(collect(data).representative.key, "kind:double_top");
  const numeric = row([], ["UP_CHANNEL", "TIGHT_BASE", "EARLY_TURN", "BREAKOUT_READY"]);
  assert.equal(collect(numeric).representative.key, "setup:EARLY_TURN");
  numeric.facts.setups.reverse();
  assert.equal(collect(numeric).representative.key, "setup:EARLY_TURN");
});

test("one item per kind, exact duplicates collapse, distinct cases/states remain selectable", () => {
  const first = makeObservation("a", "range");
  const second = makeObservation("b", "range", { knownAt: "20260916", startDate: "20260810" });
  const changed = { ...first, stage: "confirmed", direction: "down", eventDate: "20260917" };
  const result = collect(row([first, { ...first }, second, changed], ["UP_CHANNEL", "UP_CHANNEL"]));
  assert.deepEqual(keys(result), ["kind:range", "setup:UP_CHANNEL"]);
  const item = result.items.find((entry) => entry.kind === "range");
  assert.equal(item.observations.length, 3);
  for (const observation of item.observations) {
    const display = { ...defaults, item: item.key, visible: true, observation: api.observationKey(observation) };
    assert.equal(api.displayedFinding(result, display).observation, observation);
  }
});

test("one declared window; stage, volume, recency retain the existing matching contract", () => {
  const data = row([
    makeObservation("old", "double_bottom", { barsAgo: 15 }),
    makeObservation("confirmed", "double_top", { stage: "confirmed", volumeRatio: 1.6 }),
    makeObservation("failed", "range", { stage: "invalidated", barsAgo: 2 }),
    makeObservation("low-volume", "bull_flag", { stage: "confirmed", volumeRatio: 1.3 }),
    makeObservation("support", "support", { barsAgo: 0 }),
  ], ["UP_CHANNEL"]);
  data.windows[60] = window([makeObservation("other-window", "head_shoulders")]);
  for (const lookback of [60, 120, 240]) for (const recent of [5, 10, 20]) for (const stage of ["active", "forming", "confirmed", "invalidated"]) for (const volume of [false, true]) {
    const options = { ...defaults, lookback, recent, stage, volume };
    const result = collect(data, options);
    for (const kind of Object.keys(model.PATTERN_LABELS)) {
      assert.equal(result.items.some((item) => item.kind === kind), Boolean(model.matchingPattern(data.windows[lookback], { ...options, kind })), `${kind}/${JSON.stringify(options)}`);
    }
  }
  assert.ok(!keys(collect(data)).includes("kind:head_shoulders"));
});

test("empty, insufficient, loading, failed, and partial analysis remain distinct", () => {
  assert.equal(collect(row()).state, "none");
  assert.equal(collect(undefined, {}, { loading: true }).state, "loading");
  assert.equal(collect(undefined).state, "error");
  assert.equal(collect(row(), {}, { error: "corrupt" }).state, "error");
  const insufficient = row(); insufficient.facts.status = "insufficient";
  assert.equal(collect(insufficient, { lookback: 240 }).state, "insufficient");
  const partial = collect(row([], ["UP_CHANNEL"]), { lookback: 240 });
  assert.equal(partial.state, "ready"); assert.equal(partial.partial, true);
  assert.deepEqual(partial.groups.map((group) => group.state), ["insufficient", "insufficient", "ready"]);
  const invalid = row(); invalid.windows[120].status = "invalid";
  assert.equal(collect(invalid).state, "error");
});

test("display URLs preserve original search, direct/reload state and disabled overlays", () => {
  const original = new URLSearchParams("shape=double_bottom&chart_fact=support&chart_setup=UP_CHANNEL&shape_window=120&shape_recent=10&q=test&page=3");
  const options = model.readPatternOptions(original);
  const initial = api.readChartDisplay(original, options);
  assert.equal(initial.item, "auto"); assert.equal(initial.visible, true);
  const changed = { ...initial, item: "kind:support", lookback: 60, visible: false, observation: "specific" };
  const next = api.writeChartDisplay(new URLSearchParams(original), changed);
  for (const [key, value] of original) assert.equal(next.get(key), value, key);
  assert.deepEqual(api.readChartDisplay(next, options), changed);
  assert.deepEqual(model.readPatternOptions(next), options);
  const result = collect(row([makeObservation("s", "support")]));
  assert.equal(api.displayedFinding(result, { ...initial, visible: false }).item.key, "kind:support");
  assert.equal(result.state, "ready");
  assert.equal(api.displayedFinding(result, { ...initial, item: "kind:double_bottom" }).item, null);
  assert.equal(api.displayedFinding(result, { ...initial, item: "kind:double_bottom" }).missing, true);
  assert.equal(api.readChartDisplay(new URLSearchParams("view_window=999&view_stage=bad")).lookback, 120);
});

test("real published rows retain every eligible kind/setup and all filter AND semantics", () => {
  const index = JSON.parse(readFileSync(resolve(here, "../../../public/data/chart-analysis.json"), "utf8"));
  const coverage = { rows: 0, allThreeCategories: 0, multipleObservations: 0, noFindings: 0, examples: [] };
  for (const [code, data] of Object.entries(index.rows)) {
    const result = collect(data);
    coverage.rows++;
    if (!result.items.length) coverage.noFindings++;
    if (result.groups.every((group) => group.items.length)) {
      coverage.allThreeCategories++;
      if (coverage.examples.length < 3) coverage.examples.push({ code, representative: result.representative.key, items: keys(result) });
    }
    if (result.items.some((item) => item.observations.length > 1)) coverage.multipleObservations++;
    for (const kind of Object.keys(model.PATTERN_LABELS)) {
      assert.equal(result.items.some((item) => item.kind === kind), saved.matchesChartSelection(data, { ...defaults, kind }), `${code}/${kind}`);
    }
    for (const setup of Object.keys(model.SETUP_LABELS)) {
      assert.equal(result.items.some((item) => item.setup === setup), saved.matchesChartSelection(data, { ...defaults, setups: [setup] }), `${code}/${setup}`);
    }
    const options = { ...defaults, kind: "double_bottom", facts: ["support"], setups: ["UP_CHANNEL"] };
    assert.equal(saved.matchesChartSelection(data, options), ["kind:double_bottom", "kind:support", "setup:UP_CHANNEL"].every((key) => keys(result).includes(key)), code);
    const shuffled = structuredClone(data);
    shuffled.windows[120].matches.reverse(); shuffled.facts.setups.reverse();
    assert.equal(collect(shuffled).representative?.key, result.representative?.key, code);
  }
  assert.ok(coverage.rows > 0);
  console.log("REAL_DATA_COVERAGE", JSON.stringify(coverage));
});
