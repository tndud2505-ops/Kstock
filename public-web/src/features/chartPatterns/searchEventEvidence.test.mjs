import test from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { fileURLToPath } from "node:url";
const compiled = buildSync({ entryPoints: [fileURLToPath(new URL("./searchChartEvidence.ts", import.meta.url))], bundle: true, write: false, platform: "node", format: "esm" });
const { buildSearchChartEvidence: build, hasPriceGeometry } = await import(`data:text/javascript;base64,${Buffer.from(compiled.outputFiles[0].text).toString("base64")}`);
const options = {kind:"",facts:[],setups:[],lookback:120,recent:10,stage:"active",volume:false};
function fixture(closes, extra = {}) {
  const candles = closes.map((close,i)=>({date:`202609${String(i+1).padStart(2,"0")}`,close,open:close,high:close+2,low:close-2,volume:100,ma20:100,ma60:90}));
  const history={dates:candles.map(c=>c.date),columns:{current_price:closes,ma20:closes.map(()=>100),ma60:closes.map(()=>90),gap20:closes.map(c=>c-100),...extra}};
  const source=Object.fromEntries(Object.entries(history.columns).map(([k,values])=>[k,values.at(-1)]));
  return {chart:{candles},history,facts:{status:"ok",setups:[],source},analysis:{status:"ok",asOf:candles.at(-1).date,matches:[]}};
}
const evidence=(f,token,selectedDates={})=>build(f.chart,f.facts,f.analysis,options,new URLSearchParams({event:token}),{history:f.history,selectedDates}).items[0];

test("event date selector changes marks, range band and before/after/current observations together",()=>{
  const f=fixture([97,101,104,102,104,101]);
  const token="3:numeric:5:gap20:between:-2:2:enter", first=evidence(f,token);
  assert.equal(first.group,"events");assert.equal(first.selectedDate,"20260906");assert.equal(first.matchedDates.length,3);
  const older=evidence(f,token,{[first.id]:"20260902"});
  assert.equal(older.selectedDate,"20260902");
  assert.equal(older.overlay.measurements[0].from.price,100);assert.equal(older.overlay.measurements[0].to.price,101);
  assert.equal(older.overlay.measurements[0].to.date,"20260902");
  assert.ok(older.overlay.marks.some(m=>m.date==="20260902"&&m.price===101));
  assert.equal(older.overlay.bands[0].points.at(-1).date,"20260902");
  assert.equal(older.overlay.bands[0].points.at(-1).lower,98);assert.equal(older.overlay.bands[0].points.at(-1).upper,102);
  assert.deepEqual(older.observations.map(p=>p.value),["-3%","1%","1% · 현재 범위 안"]);
  assert.match(older.observations[2].label,/2026.09.06/);
});
test("line crossing marks are observed closing values, not invented intraday intersections",()=>{
  const f=fixture([99,101,102,99,98,97]);
  const item=evidence(f,"3:recross:5:current_price:ma20:up");
  assert.deepEqual(item.overlay.marks.map(m=>[m.date,m.price]),[["20260902",101],["20260904",99]]);
  assert.ok(item.overlay.marks.every(m=>m.barOffset===undefined&&m.kind!=="crossing"));
  assert.equal(item.overlay.paths[1].lineKey,"ma20");
  assert.match(item.observations.at(-1).value,/현재 아래/);
});
test("ordered rebound annotations and fixed box boundary use actual dated prices",()=>{
  const reb=evidence(fixture([100,100,90,85,88,90]),"3:rebound:5:10:5");
  assert.deepEqual(reb.overlay.marks.map(m=>m.price),[100,85,90]);
  assert.deepEqual(reb.overlay.measurements.map(m=>[m.from.price,m.to.price]),[[100,85],[85,90]]);
  const box=evidence(fixture([100,102,103,101,99,98],{box40_upper:[100,100,120,120,120,120]}),"3:breakout:5:40");
  assert.deepEqual(box.overlay.paths.at(-1).points.map(p=>p.price),[100,100]);
  assert.deepEqual(box.overlay.marks.map(m=>m.date),["20260902","20260905"]);
  assert.match(box.details,/100원/);
});
test("mismatching candle/MA history never creates price geometry but observed event values stay visible",()=>{
  const f=fixture([99,101,102,99,98,97]);f.chart.candles[1].close=150;
  const item=evidence(f,"3:cross:5:current_price:ma20:up");
  assert.equal(item.overlay,null);assert.ok(item.observations.some(p=>p.value.includes("101원")));
  assert.equal(hasPriceGeometry(item),false);
});
test("numeric dimensions do not acquire fabricated price bands; stored scores remain literal",()=>{
  const f=fixture(Array.from({length:22},(_,i)=>100+i),{atr:Array.from({length:22},(_,i)=>i===19?1:3),vol_ratio:Array.from({length:22},(_,i)=>i===19?1:3)});
  f.facts.source.atr_definition="wilder_true_range_14_v1";
  for(const field of ["atr","vol_ratio"]){
    const item=evidence(f,`3:numeric:5:${field}:between:0:2:enter`);
    assert.equal(item.selectedDate,"20260920");assert.equal(item.overlay?.bands?.length||0,0);
    assert.ok(item.observations.length>=3);
  }
  const score=build(f.chart,f.facts,f.analysis,options,new URLSearchParams({rule:"quality_score:>=:40:score:::::"}),{scannerValues:{quality_score:56.1},values:{quality_score:88}}).items[0];
  assert.equal(score.group,"scores");assert.equal(score.overlay.readouts[0].value,"56.1점");assert.equal(hasPriceGeometry(score),false);
});
test("unsupported or absent event evidence is explicit instead of silently omitted",()=>{
  const f=fixture([100,100,100,100,100,100]);
  assert.equal(evidence(f,"3:cross:5:current_price:ma20:up").overlay,null);
  const invalid=evidence(f,"3:numeric:5:total_score:>=:50::enter");
  assert.match(invalid.explanation,/지원하지 않거나/);assert.equal(invalid.overlay,null);
});
test("a later visit preserves event dates from the search while current values use newer public history",()=>{
  const saved=fixture([97,101,104,102,104,101]);
  const live=fixture([97,101,104,102,104,101,105]);
  const item=build(live.chart,live.facts,live.analysis,options,new URLSearchParams({event:"3:numeric:5:gap20:between:-2:2:enter"}),{history:saved.history,currentHistory:live.history}).items[0];
  assert.equal(item.selectedDate,"20260906");
  assert.deepEqual(item.matchedDates.map(m=>m.date),["20260906","20260904","20260902"]);
  assert.match(item.observations.at(-1).label,/2026.09.07/);
  assert.equal(item.observations.at(-1).value,"5% · 현재 범위 밖");
  assert.ok(item.overlay.marks.some(mark=>mark.date==="20260906"&&mark.price===101));
});
