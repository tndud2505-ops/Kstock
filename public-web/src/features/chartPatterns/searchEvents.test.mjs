import test from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { fileURLToPath } from "node:url";
const compiled = buildSync({ entryPoints: [fileURLToPath(new URL("./searchEvents.ts", import.meta.url))], bundle: true, write: false, platform: "node", format: "esm" });
const { evaluateEventHistory: evaluate, parseEventRule, eventRuleToken, DEFAULT_EVENT_RULE } = await import(`data:text/javascript;base64,${Buffer.from(compiled.outputFiles[0].text).toString("base64")}`);
const h = (values, extra = {}) => ({ dates: values.map((_, i) => `202609${String(i + 1).padStart(2, "0")}`), columns: { gap20: values, current_price: values, ...extra } });
const dates = (result) => result.matches.map(m => m.date);
const enter = { ...DEFAULT_EVENT_RULE, window: 5 };

test("entry is a dated false-to-true transition, not any matching day", () => {
  assert.deepEqual(dates(evaluate(h([-5,-4,-3,0,1,2]), enter)), ["20260904"]);
  assert.deepEqual(dates(evaluate(h([0,0,1,2,0,1]), enter)), []);
  assert.deepEqual(dates(evaluate(h([-5,0,5,0,5,0]), enter)), ["20260906","20260904","20260902"]);
  assert.deepEqual(dates(evaluate(h([-5,5,-5,5,-5,5]), enter)), []);
});
test("entry and exit do not require the current state; separate latest rule owns that", () => {
  const historical = evaluate(h([-3,0,1,2,3,4]), enter);
  assert.equal(historical.included, true); assert.equal(historical.current, false);
  assert.deepEqual(dates(evaluate(h([-3,0,1,2,3,4]), {...enter,transition:"exit"})), ["20260905"]);
});
test("both range boundaries inclusive; thresholds distinguish equality", () => {
  assert.deepEqual(dates(evaluate(h([-3,-2,3,2,0,0]), enter)), ["20260904","20260902"]);
  const r = {...enter,operator:">=",value:2,upper:undefined};
  assert.deepEqual(dates(evaluate(h([1,2,3,2,1,2]),r)), ["20260906","20260902"]);
  assert.deepEqual(dates(evaluate(h([1,2,3,2,1,2]),{...r,operator:">"})), ["20260903"]);
  assert.deepEqual(dates(evaluate(h([3,2,1,2,3,2]),{...r,operator:"<="})), ["20260906","20260902"]);
  assert.deepEqual(dates(evaluate(h([3,2,1,2,3,2]),{...r,operator:"<"})), ["20260903"]);
});
test("exact N including latest needs N+1 predecessor values; nulls never become transitions", () => {
  assert.equal(evaluate(h([-3,0,0,0,0,0,0]),enter).included,false);
  assert.equal(evaluate(h([-3,0,0,0,0,0]),enter).included,true);
  const missing = evaluate(h([null,0,0,0,0,0]),enter);
  assert.equal(missing.included,false); assert.equal(missing.insufficient,true);
  assert.equal(evaluate(h([0,0]),enter).insufficient,true);
  assert.equal(evaluate(null,enter).insufficient,true);
});
test("line crossings permit equality before, require strict direction after, and retain reentry", () => {
  const history = h([100,102,99,101,100,101],{ma20:[100,100,100,100,100,100]});
  const r={version:3,kind:"cross",left:"current_price",right:"ma20",direction:"up",window:5};
  assert.deepEqual(dates(evaluate(history,r)),["20260906","20260904","20260902"]);
  assert.deepEqual(dates(evaluate(history,{...r,direction:"down"})),["20260903"]);
  assert.equal(evaluate(h([null,102],{ma20:[100,100]}),r).included,false);
});
test("reverse crossing requires two ordered crossings inside the same window", () => {
  const r={version:3,kind:"recross",left:"current_price",right:"ma20",direction:"up",window:5};
  const right={ma20:[100,100,100,100,100,100]};
  const result=evaluate(h([99,101,102,99,98,101],right),r);
  assert.deepEqual(dates(result),["20260904"]);
  assert.deepEqual(result.matches[0].stages.map(p=>p.date),["20260902","20260904"]);
  assert.equal(evaluate(h([101,99,98,99,99,101],right),r).included,false);
  assert.equal(evaluate(h([99,101,102,99,98,101],right),{...r,window:3}).included,false);
});
test("drop/rebound anchors high BEFORE low, then first threshold entry; not unordered range", () => {
  const r={version:3,kind:"rebound",drop:10,rebound:5,window:5};
  const result=evaluate(h([100,100,90,85,88,90]),r);
  assert.deepEqual(dates(result),["20260906"]);
  assert.deepEqual(result.matches[0].stages.map(p=>p.value),[100,85,90]);
  assert.equal(evaluate(h([100,80,85,90,100,99]),r).included,false);
  assert.equal(evaluate(h([100,100,90,null,88,95]),r).included,false);
  assert.equal(evaluate(h([100,100,85,86,90,91]),r).matches.length,1);
});
test("breakout freezes preceding published boundary instead of following a moving box", () => {
  const r={version:3,kind:"breakout",period:40,window:5};
  const result=evaluate(h([100,102,103,101,99,98],{box40_upper:[100,100,120,120,120,120]}),r);
  assert.deepEqual(dates(result),["20260905"]);
  assert.equal(result.matches[0].boundary,100);
  assert.deepEqual(result.matches[0].stages.map(p=>p.date),["20260902","20260905"]);
  assert.equal(evaluate(h([99,98,99,102,103,104],{box40_upper:[100,100,100,100,100,100]}),r).included,false);
});
test("independent events may occur on different dates without changing latest-only scores", () => {
  const history=h([-3,0,0,0,0,0],{gap60:[-4,-3,-3,-3,0,0]});
  assert.ok([enter,{...enter,field:"gap60"}].every(r=>evaluate(history,r).included));
  assert.notEqual(evaluate(history,enter).matches[0].date,evaluate(history,{...enter,field:"gap60"}).matches[0].date);
  assert.equal(parseEventRule("3:numeric:5:total_score:>=:50::enter"),null);
});
test("v3 token round trips every kind; malformed/legacy/invalid window is not reinterpreted", () => {
  const rules=[enter,{...enter,transition:"exit"},{version:3,kind:"cross",left:"ma5",right:"ma20",direction:"up",window:3},
    {version:3,kind:"recross",left:"ma60",right:"ma120",direction:"down",window:20},
    {version:3,kind:"rebound",drop:10,rebound:5,window:10},{version:3,kind:"breakout",period:20,window:5}];
  for(const rule of rules) assert.deepEqual(parseEventRule(eventRuleToken(rule)),rule);
  for(const raw of ["gap20:between:-2:metric::2:5::2","2:numeric:5:gap20:>=:2::enter","3:numeric:22:gap20:>=:2::enter","3:cross:5:ma20:ma20:up","3:numeric:5:gap20:between:2:-2:enter","3:numeric:5:gap20:>=:::enter","3:rebound:5:100:5"]) assert.equal(parseEventRule(raw),null,raw);
});
