import test from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { fileURLToPath } from "node:url";
const load = async path => {
  const result = buildSync({ entryPoints: [fileURLToPath(new URL(path, import.meta.url))], bundle: true, write: false, platform: "node", format: "esm" });
  return import(`data:text/javascript;base64,${Buffer.from(result.outputFiles[0].text).toString("base64")}`);
};
const { eventRuleValidationMessage: message } = await load("./searchConditionValidation.ts");
const { DEFAULT_EVENT_RULE, eventRuleToken, parseEventRule } = await load("./searchEvents.ts");

test("zero rebound stays invalid with its own reason; reversed and equal ranges retain parser meaning", () => {
  const rebound = { version: 3, kind: "rebound", window: 5, drop: 10, rebound: 0 };
  assert.equal(parseEventRule(eventRuleToken(rebound)), null);
  assert.match(message(rebound), /후속 반등률.*0보다/);
  assert.doesNotMatch(message(rebound), /하한|상한/);
  const reversed = { ...DEFAULT_EVENT_RULE, value: 3, upper: 2 };
  assert.equal(parseEventRule(eventRuleToken(reversed)), null);
  assert.match(message(reversed), /하한.*상한 이하/);
  const equal = { ...reversed, upper: 3 };
  assert.ok(parseEventRule(eventRuleToken(equal)));
  assert.equal(message(equal), null);
});

test("event draft reasons agree with parser acceptance across numeric, timing and sequence boundaries", () => {
  const rebound = { version: 3, kind: "rebound", window: 5, drop: 10, rebound: 1 };
  const cross = { version: 3, kind: "cross", window: 3, left: "current_price", right: "ma20", direction: "up" };
  const rules = [DEFAULT_EVENT_RULE, rebound, cross, { ...cross, kind: "recross" }, { version: 3, kind: "breakout", window: 10, period: 40 },
    ...[NaN, Infinity, -Infinity, -1, 0, 0.001, 99.999, 100].flatMap(value => [
      { ...rebound, drop: value }, { ...rebound, rebound: value },
      { ...DEFAULT_EVENT_RULE, value }, { ...DEFAULT_EVENT_RULE, upper: value },
    ]),
    { ...DEFAULT_EVENT_RULE, upper: undefined }, { ...DEFAULT_EVENT_RULE, transition: "exit", operator: ">" },
    { ...cross, left: "ma20" }, { ...cross, right: "current_price" }, { ...cross, direction: "sideways" },
    { ...DEFAULT_EVENT_RULE, field: "total_score" }, { ...DEFAULT_EVENT_RULE, field: "unknown" },
    ...[NaN, 0, 2, 5.5, 30].map(window => ({ ...rebound, window })),
    { version: 3, kind: "breakout", window: 10, period: 5 },
  ];
  for (const rule of rules) {
    const before = eventRuleToken(rule);
    assert.equal(message(rule) === null, Boolean(parseEventRule(before)), before);
    assert.equal(eventRuleToken(rule), before);
  }
  assert.match(message({ ...rebound, rebound: NaN }), /후속 반등률.*입력/);
  assert.match(message({ ...rebound, drop: 100 }), /선행 하락률.*100보다/);
  assert.match(message({ ...rebound, window: 0 }), /발생 기간/);
});
