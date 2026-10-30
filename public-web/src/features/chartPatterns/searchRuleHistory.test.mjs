import test from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { fileURLToPath } from "node:url";
const compiled = buildSync({ entryPoints: [fileURLToPath(new URL("./searchRuleHistory.ts", import.meta.url))], bundle: true, write: false, platform: "node", format: "esm" });
const { evaluateHistory: evaluate, numericRuleToken, lineRuleToken, tokenTiming } = await import(`data:text/javascript;base64,${Buffer.from(compiled.outputFiles[0].text).toString("base64")}`);
const h = (values, extra = {}) => ({ dates: values.map((_, i) => `202609${String(i + 1).padStart(2, "0")}`), columns: { gap20: values, ...extra } });
const rule = { field: "gap20", operator: ">=", value: 1, recentDays: 5, version: 2 };
test("today only, past only, both and neither respect the current checkbox", () => {
  for (const [values, off, on] of [[[0, 0, 0, 0, 2], true, true], [[0, 2, 0, 0, 0], true, false], [[0, 2, 0, 0, 2], true, true], [[0, 0, 0, 0, 0], false, false]]) {
    assert.equal(evaluate(h(values), rule).included, off);
    assert.equal(evaluate(h(values), { ...rule, requireCurrent: true }).included, on);
  }
});
test("recent N means N sessions including latest; latest-only does not inspect earlier days", () => {
  assert.equal(evaluate(h([2, 0, 0, 0, 0, 0]), rule).included, false);
  assert.equal(evaluate(h([0, 2, 0, 0, 0, 0]), rule).included, true);
  assert.equal(evaluate(h([0, 2, 0]), { ...rule, recentDays: undefined }).included, false);
});
test("between needs both bounds on one day; independent rules can match different dates", () => {
  const history = h([-3, 3, -3, 3, -3], { gap60: [2, 0, 0, 0, 0] });
  assert.equal(evaluate(history, { ...rule, operator: "between", value: -2, upper: 2 }).included, false);
  assert.ok([rule, { ...rule, field: "gap60" }].every((r) => evaluate(history, r).included));
  assert.equal(evaluate(h([-3, 0, 3]), { ...rule, operator: "between", value: -2, upper: 2 }).matches[0].date, "20260902");
});
test("all line pairs use actual crossings, with separate current-side requirement", () => {
  const history = h([0, 0, 0, 0, 0], { ma60: [90, 110, 90, 110, 90], ma120: [100, 100, 100, 100, 100] });
  const cross = { left: "ma60", right: "ma120", operator: "cross_up", withinDays: 5, version: 2 };
  assert.deepEqual(evaluate(history, cross).matches.map((m) => m.date), ["20260904", "20260902"]);
  assert.equal(evaluate(history, cross).included, true);
  assert.equal(evaluate(history, { ...cross, requireCurrent: true }).included, false);
  assert.equal(evaluate(history, { ...cross, operator: "cross_down", requireCurrent: true }).included, true);
});
test("legacy event ages keep their inclusive endpoint", () => {
  const history = h([0, 0, 0, 0, 0], { ma20: [90, 110, 110, 110, 110], ma60: [100, 100, 100, 100, 100] });
  const rule = { left: "ma20", right: "ma60", operator: "cross_up", withinDays: 3 };
  assert.equal(evaluate(history, rule).included, true);
  assert.equal(evaluate(history, { ...rule, version: 2 }).included, false);
});
test("missing values do not become zero or invented history", () => {
  const evaluation = evaluate(h([null, null, null]), { ...rule, operator: "<=", value: 0 });
  assert.equal(evaluation.included, false); assert.equal(evaluation.insufficient, true);
  assert.equal(evaluate(undefined, rule).insufficient, true);
});

test("250-session extrema distinguish a zero distance from missing exported history", () => {
  for (const field of ["pullback250", "rebound250"]) {
    const rule = { field, operator: "<=", value: 0, version: 2 };
    for (const history of [h([1]), h([1], { [field]: [null] })]) {
      const result = evaluate(history, rule);
      assert.equal(result.included, false); assert.equal(result.insufficient, true);
    }
    const result = evaluate(h([1], { [field]: [0] }), rule);
    assert.equal(result.included, true); assert.equal(result.matches[0].value, 0);
  }
});
test("URL tokens retain between, timing, current state and source origin", () => {
  const token = numericRuleToken({ ...rule, operator: "between", value: -2, upper: 2, requireCurrent: true, origin: "metric" });
  assert.deepEqual(tokenTiming(token.split(":"), true), { upper: 2, recentDays: 5, requireCurrent: true, version: 2 });
  const compare = lineRuleToken({ left: "current_price", right: "ma120", operator: "cross_up", withinDays: 10, requireCurrent: true, version: 2 });
  assert.deepEqual(tokenTiming(compare.split(":"), false), { requireCurrent: true, version: 2 });
});
