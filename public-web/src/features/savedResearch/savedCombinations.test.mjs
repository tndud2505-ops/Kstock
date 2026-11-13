import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const requirePublic = createRequire(new URL("../../../package.json", import.meta.url));
const { buildSync } = requirePublic("esbuild");
const compiled = buildSync({
  stdin: { contents: `export * from "./savedCombinations";
    export * from "./browserResearchStorage";
    export * from "../chartPatterns/recommendationSelection";
    export { DEFAULT_PATTERN_OPTIONS } from "../chartPatterns/patternPresentation";
    export { CHART_FILTER_PRESETS } from "../chartPatterns/recommendationDefinitions";
    export { parseNumericToken, parseLineToken } from "../chartPatterns/searchConditionDrafts";`,
    resolveDir: new URL(".", import.meta.url).pathname.replace(/^\/(\w:)/, "$1"), loader: "ts" },
  bundle: true, write: false, platform: "node", format: "esm", logLevel: "silent",
});
const { sameCombinationCriteria: same, combinationLabel: label, combinationOwnsChip: owns, combinationOwnedKeys: ownedKeys, removeCombinationCriteria: remove,
  presetModified, DEFAULT_PATTERN_OPTIONS, CHART_FILTER_PRESETS, withSources, mergeRecommendationRules, removeRuleSource,
  parseBrowserResearch, normalizeSavedSearchQuery, parseNumericToken, parseLineToken, ruleIdentity, ruleSources } =
  await import(`data:text/javascript;base64,${Buffer.from(compiled.outputFiles[0].text).toString("base64")}`);
const empty = () => ({ query: "", groupKeys: [], watchOnly: false, patternName: "", classicPattern: structuredClone(DEFAULT_PATTERN_OPTIONS),
  quickPatternRules: [], selectedChartConditions: [], conditionSources: {}, metricRules: [], comparisonRules: [], eventRules: [] });
const metric = { field: "gap20", operator: ">=", value: 3, version: 2 };
const line = { left: "ma20", operator: ">", right: "ma60", withinDays: null, version: 2 };
const event = { version: 3, kind: "numeric", field: "gap60", operator: ">=", value: 0, transition: "enter", window: 20 };
const selectedPreset = preset => ({ ...empty(),
  metricRules: preset.metricRules.map(rule => withSources(rule, [preset.key])),
  comparisonRules: preset.comparisonRules.map(rule => withSources(rule, [preset.key])),
  quickPatternRules: preset.patternName ? [{ sourceKey: preset.key, patternName: preset.patternName }] : [],
  selectedChartConditions: preset.chartConditions ?? [],
  conditionSources: Object.fromEntries((preset.chartConditions ?? []).map(key => [key, [preset.key]])),
});

test("chosen name compares actual criteria, ignoring order, provenance and route display metadata", () => {
  const saved = { ...empty(), query: " 반도체 ", groupKeys: ["industry:a", "industry:b"], metricRules: [metric, { ...metric, field: "gap60" }], comparisonRules: [line], eventRules: [event] };
  const current = { ...saved, query: "반도체", groupKeys: [...saved.groupKeys].reverse(), metricRules: saved.metricRules.toReversed().map(rule => withSources(rule, ["preset", "manual"])), savedCombinationId: "chosen", sortBy: "rs_score", currentPage: 4 };
  assert.equal(same(current, saved), true);
  assert.equal(label("급상승필터", current, saved), "급상승필터");
  const edited = { ...current, metricRules: current.metricRules.map((rule, index) => index ? { ...rule, value: 4 } : rule) };
  assert.equal(label("급상승필터", edited, saved), "급상승필터 · 수정됨");
  assert.equal(same({ ...saved, eventRules: [{ ...event, window: 5 }] }, saved), false);
});

test("grouped custom criteria leave independent additions visible and removable without stale ownership", () => {
  const preset = CHART_FILTER_PRESETS.find(item => item.chartConditions?.length);
  const saved = { ...selectedPreset(preset), metricRules: [...selectedPreset(preset).metricRules, metric], eventRules: [event], savedCombinationId: "saved" };
  const extra = { ...metric, field: "rsi14", value: 45 };
  const current = { ...saved, metricRules: [...saved.metricRules, extra], eventRules: [...saved.eventRules, { ...event, field: "gap120" }] };
  assert.equal(owns(`quick-preset-${preset.key}`, current, saved), true);
  assert.equal(owns("metric-0", current, saved), true);
  assert.equal(owns("metric-1", current, saved), false);
  assert.equal(owns("event-1", current, saved), false);
  const remaining = remove(current, saved);
  assert.deepEqual(remaining.metricRules, [extra]);
  assert.deepEqual(remaining.eventRules, [current.eventRules[1]]);
  assert.deepEqual(remaining.conditionSources, {});
  assert.deepEqual(remaining.quickPatternRules, []);
  assert.equal(remaining.savedCombinationId, undefined);
  assert.equal(same(remove(saved, saved), empty()), true);
  const baseline = { ...empty(), metricRules: [metric] };
  const modified = { ...baseline, metricRules: [{ ...metric, value: 4 }, extra] };
  assert.equal(label("급상승필터", modified, baseline), "급상승필터 · 수정됨");
  assert.equal(owns("metric-0", modified, baseline), true);
  assert.equal(owns("metric-1", modified, baseline), false);
  assert.deepEqual(remove(modified, baseline).metricRules, [extra]);
  const sameFieldAddition = { ...baseline, metricRules: [metric, { ...metric, value: 9 }] };
  assert.equal(owns("metric-1", sameFieldAddition, baseline), false);
});

test("clearing a saved combination preserves criteria shared with a later preset or manual choice", () => {
  const first = CHART_FILTER_PRESETS.find(item => item.label === "상승 추세 눌림");
  const second = CHART_FILTER_PRESETS.find(item => item.label === "20일선 돌파 후 근접");
  const saved = selectedPreset(first), added = selectedPreset(second);
  const current = { ...saved,
    metricRules: mergeRecommendationRules([...saved.metricRules, ...added.metricRules]),
    comparisonRules: mergeRecommendationRules([...saved.comparisonRules, ...added.comparisonRules]),
  };
  const remaining = remove(current, saved);
  assert.equal(same(remaining, added), true);
  const shared = remaining.metricRules.find(rule => rule.field === "gap20" && rule.operator === ">=" && rule.value === -2);
  assert.ok(shared, "the second combination still needs its lower bound");
  assert.deepEqual(ruleSources(shared), [second.key]);

  const flag = "VOLUME_EXPANSION";
  const baseline = { ...empty(), metricRules: [withSources(metric, [first.key])], comparisonRules: [withSources(line, [first.key])],
    selectedChartConditions: [flag], conditionSources: { [flag]: [first.key] } };
  const combined = { ...baseline, metricRules: [withSources({ ...metric, value: 4 }, [first.key, second.key])],
    comparisonRules: [withSources(line, [first.key, "manual"])], conditionSources: { [flag]: [first.key, second.key, "manual"] } };
  const kept = remove(combined, baseline);
  assert.deepEqual(ruleSources(kept.metricRules[0]), [second.key]);
  assert.equal(kept.metricRules[0].value, 4);
  assert.deepEqual(ruleSources(kept.comparisonRules[0]), ["manual"]);
  assert.equal(ruleIdentity(kept.comparisonRules[0]), ruleIdentity(line));
  assert.deepEqual(kept.selectedChartConditions, [flag]);
  assert.deepEqual(kept.conditionSources[flag], [second.key, "manual"]);
});

test("removing one nested rule releases only that combination's ownership and marks its name modified", () => {
  const saved = { ...empty(), savedCombinationId: "named", metricRules: [withSources(metric, ["first"])],
    comparisonRules: [withSources(line, ["first"])], eventRules: [event] };
  const current = { ...saved, metricRules: [withSources(metric, ["first", "second", "manual"])] };
  const key = `metric:${ruleIdentity(metric)}`;
  assert.equal(label("내 조합", current, saved), "내 조합");
  const edited = remove(current, saved, key);
  assert.equal(edited.savedCombinationId, "named");
  assert.deepEqual(ruleSources(edited.metricRules[0]), ["second", "manual"]);
  assert.equal(ownedKeys(edited, saved).has(key), false);
  assert.equal(ownedKeys(edited, saved).has(`compare:${ruleIdentity(line)}`), true);
  assert.equal(label("내 조합", edited, saved), "내 조합 · 수정됨");
  assert.deepEqual(edited.comparisonRules, current.comparisonRules);
  assert.deepEqual(edited.eventRules, [event]);
  const cleared = remove(edited, saved);
  assert.deepEqual(cleared.metricRules, edited.metricRules);
  assert.deepEqual(cleared.comparisonRules, []);
  assert.deepEqual(cleared.eventRules, []);
});

test("nested flag removal preserves another selected combination without retaining the removed membership", () => {
  const flag = "VOLUME_EXPANSION", key = `condition-${flag}`;
  const saved = { ...empty(), savedCombinationId: "named", selectedChartConditions: [flag], conditionSources: { [flag]: ["first"] } };
  const current = { ...saved, conditionSources: { [flag]: ["first", "second"] } };
  const edited = remove(current, saved, key);
  assert.deepEqual(edited.selectedChartConditions, [flag]);
  assert.deepEqual(edited.conditionSources[flag], ["second"]);
  assert.equal(ownedKeys(edited, saved).size, 0);
  assert.equal(label("내 조합", edited, saved), "내 조합 · 수정됨");
  assert.deepEqual(remove(edited, saved).conditionSources[flag], ["second"]);
});

test("all current builtins keep their definitions and detect partial edits, including shared manual rules", () => {
  for (const preset of CHART_FILTER_PRESETS) {
    const selected = selectedPreset(preset);
    assert.equal(presetModified(selected, preset), false, preset.key);
    const independent = { ...metric, field: "rsi14" };
    assert.equal(presetModified({ ...selected, metricRules: [...selected.metricRules, independent] }, preset), false);
    const changed = { ...selected, metricRules: selected.metricRules.map((rule, index) => index ? rule : { ...rule, value: rule.value + 1 }) };
    assert.equal(presetModified(changed, preset), true, preset.key);
    const shared = mergeRecommendationRules([...selected.metricRules, { ...preset.metricRules[0], origin: "metric" }]);
    const remaining = removeRuleSource(shared, preset.key);
    assert.equal(remaining.length, 1);
    assert.equal(remaining[0].value, preset.metricRules[0].value);
  }
});

test("browser v1 searches retain legacy watch, repeated rules, names and IDs without a migration", () => {
  const query = "watch=1&rule=gap20%3A%3E%3D%3A3%3Ametric%3A%3A%3A%3A%3A2&rule=gap60%3A%3E%3D%3A0%3Ametric%3A%3A%3A%3A%3A2&compare=ma20%3A%3E%3Ama60%3A%3Acomparison%3A%3A%3A%3A2&sort=rs_score&page=3";
  const original = { version: 1, watchlist: ["005930"], searches: [{ id: "legacy_saved", name: "급상승필터", query }] };
  const raw = JSON.stringify(original), parsed = parseBrowserResearch(raw);
  assert.equal(parsed.error, null);
  assert.deepEqual(parsed.watchlist, original.watchlist);
  assert.equal(parsed.searches[0].id, "legacy_saved");
  assert.equal(parsed.searches[0].name, "급상승필터");
  const params = new URLSearchParams(parsed.searches[0].query);
  assert.equal(params.get("watch"), "1");
  assert.equal(params.has("page"), false);
  assert.equal(params.get("sort"), "rs_score");
  const criteria = { ...empty(), watchOnly: true, metricRules: params.getAll("rule").map(parseNumericToken), comparisonRules: params.getAll("compare").map(parseLineToken) };
  assert.ok(criteria.metricRules.every(Boolean)); assert.ok(criteria.comparisonRules.every(Boolean));
  assert.equal(label(parsed.searches[0].name, { ...criteria, savedCombinationId: "legacy_saved" }, criteria), "급상승필터");
  assert.equal(same({ ...criteria, watchOnly: false }, criteria), false);
  params.set("combination", "legacy_saved");
  assert.equal(new URLSearchParams(normalizeSavedSearchQuery(params.toString())).get("combination"), "legacy_saved");
  assert.equal(JSON.stringify(original), raw);
});

test("pattern and industry changes cannot retain an exact-match name", () => {
  const saved = { ...empty(), groupKeys: ["industry:a"], classicPattern: { ...DEFAULT_PATTERN_OPTIONS, facts: ["UPTREND"] }, periodPattern: { interval: "week", kind: "DOUBLE_BOTTOM", stage: "active" } };
  assert.equal(same(saved, structuredClone(saved)), true);
  assert.equal(same({ ...saved, groupKeys: [...saved.groupKeys, "industry:b"] }, saved), false);
  assert.equal(same({ ...saved, classicPattern: { ...saved.classicPattern, recent: 20 } }, saved), false);
  assert.equal(same({ ...saved, periodPattern: { ...saved.periodPattern, interval: "month" } }, saved), false);
});
