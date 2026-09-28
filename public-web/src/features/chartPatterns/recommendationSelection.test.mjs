import test from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { fileURLToPath } from "node:url";
const build = buildSync({ entryPoints: [fileURLToPath(new URL("./recommendationSelection.ts", import.meta.url))], bundle: true, write: false, platform: "node", format: "esm" });
const api = await import(`data:text/javascript;base64,${Buffer.from(build.outputFiles[0].text).toString("base64")}`);
const shared = { field: "gap20", operator: ">=", value: -2 };
test("removing either recommendation preserves shared predicates and manual ownership", () => {
  const rules = api.mergeRecommendationRules([shared, api.withSources(shared, ["a"]), api.withSources(shared, ["b"])]);
  assert.equal(rules.length, 1);
  const afterA = api.removeRuleSource(rules, "a");
  assert.deepEqual(new Set(api.ruleSources(afterA[0])), new Set(["manual", "b"]));
  const afterB = api.removeRuleSource(afterA, "b");
  assert.equal(afterB[0].origin, "metric");
  assert.equal(afterB[0].value, -2);
  assert.equal(api.removeRuleSource(afterB, "manual").length, 0);
});
test("different values and historical windows remain independent", () => {
  assert.equal(api.mergeRecommendationRules([shared, { ...shared, value: 3 }, { ...shared, recentDays: 5 }]).length, 3);
  assert.equal(api.mergeRecommendationRules([shared, { ...shared, version: 2 }]).length, 2);
  const line = { left: "ma20", right: "ma60", operator: ">", withinDays: null };
  assert.equal(api.mergeRecommendationRules([line, { ...line, version: 2 }]).length, 2);
  const cross = { left: "ma5", right: "ma20", operator: "cross_up", withinDays: 10 };
  assert.equal(api.mergeRecommendationRules([cross, { ...cross, version: 2 }]).length, 2);
});
test("a contradictory latest interval is flagged but compatible endpoints are not", () => {
  assert.equal(api.conflictingRuleIds([{ ...shared, value: 3 }, { ...shared, operator: "<", value: 3 }]).size, 2);
  assert.equal(api.conflictingRuleIds([{ ...shared, value: 3 }, { ...shared, operator: "<=", value: 3 }]).size, 0);
  assert.equal(api.conflictingRuleIds([{ ...shared, value: 3, recentDays: 5 }, { ...shared, operator: "<", value: 3, recentDays: 5 }]).size, 0);
});
test("current opposite line relations conflict while crossings on different days do not", () => {
  const above = { left: "ma5", right: "ma20", operator: ">", withinDays: null };
  assert.equal(api.conflictingRuleIds([above, { ...above, operator: "<" }]).size, 2);
  assert.equal(api.conflictingRuleIds([above, { ...above, left: "ma20", right: "ma5" }]).size, 2);
  assert.equal(api.conflictingRuleIds([{ ...above, operator: "cross_up" }, { ...above, operator: "cross_down" }]).size, 0);
});
