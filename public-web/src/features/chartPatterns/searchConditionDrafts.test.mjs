import test from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { fileURLToPath } from "node:url";
const compiled=buildSync({entryPoints:[fileURLToPath(new URL("./searchConditionDrafts.ts",import.meta.url))],bundle:true,write:false,platform:"node",format:"esm"});
const {decodeConditionDrafts:decode,encodeConditionDrafts:encode,defaultConditionDrafts:defaults,parseNumericToken,parseLineToken,readConditionDrafts}=await import(`data:text/javascript;base64,${Buffer.from(compiled.outputFiles[0].text).toString("base64")}`);

test("old recent-state input is retained as explicit legacy, never converted into an entry event",()=>{
  const token="gap60:between:-2:metric::3:20:1:2";
  const d=decode(null,JSON.stringify({tab:"metric",metric:token}));
  assert.equal(d.tab,"general"); assert.equal(d.metric.field,"gap60"); assert.equal(d.metric.upper,3);
  assert.equal(d.metric.recentDays,undefined); assert.equal(d.metric.requireCurrent,false);
  assert.deepEqual(d.legacy,[{kind:"metric",token}]); assert.equal(d.event.field,"gap20");
  assert.equal(parseNumericToken(d.legacy[0].token).recentDays,20);
});
test("old line tab migrates to general or events; inclusive-age/current-state token stays available verbatim",()=>{
  const token="ma5:cross_up_above:ma20:5:comparison:::1:";
  const d=decode(null,JSON.stringify({tab:"comparison",comparison:token}));
  assert.equal(d.tab,"events"); assert.equal(d.event.left,"ma5"); assert.equal(d.event.window,5);
  assert.deepEqual(d.legacy,[{kind:"comparison",token}]);
  assert.equal(parseLineToken(token).version,undefined); assert.equal(parseLineToken(token).requireCurrent,true);
  const normal=decode(null,JSON.stringify({tab:"comparison",comparison:"ma20:<:ma60::comparison::::2"}));
  assert.equal(normal.tab,"general");assert.equal(normal.generalItem,"line");assert.equal(normal.comparison.operator,"<");
});
test("all editors, event parameters, incomplete ranges, active tab and migration notices round trip without applying filters",()=>{
  const d=defaults(); d.tab="events";d.generalItem="line";d.metric={field:"ma120_change_60",operator:"between",value:NaN,upper:undefined};
  d.event={version:3,kind:"numeric",field:"gap120",operator:"between",value:-3,upper:undefined,transition:"exit",window:20};
  d.score={field:"quality_score",operator:">",value:77};
  const restored=decode(encode(d),null);
  assert.equal(restored.tab,"events");assert.equal(restored.generalItem,"line");assert.equal(restored.metric.field,"ma120_change_60");
  assert.ok(Number.isNaN(restored.metric.value));assert.equal(restored.event.transition,"exit");assert.equal(restored.event.window,20);
  assert.equal(restored.event.upper,undefined);assert.equal(restored.score.value,77);assert.ok(!("rules" in restored));
});
test("invalid storage fails safely; malformed applied tokens cannot become zero thresholds or unknown fields",()=>{
  assert.deepEqual(decode("{bad",null),defaults());assert.deepEqual(readConditionDrafts(),defaults());
  assert.equal(parseNumericToken("gap20:>=::metric:::::2"),null);
  assert.equal(parseNumericToken("constructor:>=:3:metric:::::2"),null);
  assert.equal(parseLineToken("current_price:>:current_price::comparison::::2"),null);
});

test("250-session close extrema survive applied URLs and saved drafts without widening other metrics",()=>{
  for(const field of ["pullback250","rebound250"]){
    const token=`${field}:between:0:metric::5:::2`;
    const rule=parseNumericToken(token);
    assert.ok(rule);assert.equal(rule.field,field);assert.equal(rule.value,0);assert.equal(rule.upper,5);
    const d=defaults();d.metric=rule;
    assert.equal(decode(encode(d),null).metric.field,field);
  }
  assert.equal(parseNumericToken("slope250:>=:0:metric:::::2"),null);
  assert.equal(parseNumericToken("range250:>=:0:metric:::::2"),null);
});
