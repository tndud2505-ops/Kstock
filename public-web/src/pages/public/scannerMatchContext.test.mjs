import test from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { fileURLToPath } from "node:url";
const compiled=buildSync({entryPoints:[fileURLToPath(new URL("./scannerMatchContext.ts",import.meta.url))],bundle:true,write:false,platform:"node",format:"esm"});
const {rememberScannerMatchContext:save,restoreScannerMatchContext:restore,readScannerMatchContext:read}=await import(`data:text/javascript;base64,${Buffer.from(compiled.outputFiles[0].text).toString("base64")}`);
const key="kstock.search-result-snapshots.v1";
const fresh=()=>{const values=new Map();globalThis.window={localStorage:{getItem:k=>values.get(k)||null,setItem:(k,v)=>values.set(k,v)}};return values;};
const context=(code="005930")=>({code,query:"event=3%3Across%3A5%3Acurrent_price%3Ama20%3Aup",scannedAt:"2026-09-24",conditions:["교차"],values:[{label:"발생일",value:"2026.09.22"}],metricValues:{quality_score:56.1},history:{dates:["20260922","20260923"],columns:{current_price:[101,103],ma20:[100,100]}}});
test("selected result persists exact code/query, original score/history and return location",()=>{
  fresh();const c=context();save(c,"/?page=2&sort=quality_score");
  assert.deepEqual(restore(c.code,"?"+c.query).context,c);assert.equal(restore(c.code,c.query).from,"/?page=2&sort=quality_score");
  assert.equal(restore("000660",c.query),null);assert.equal(restore(c.code,"event=different"),null);
});
test("bundle epoch survives separately from the stock's completed-bar date",()=>{
  fresh(); const c={...context(),scannedAt:"2026-10-06",snapshotAsOf:"2026-10-07 08:38:46 KST"};
  save(c,"/"); assert.equal(restore(c.code,c.query).context.snapshotAsOf,c.snapshotAsOf);
  assert.equal(restore(c.code,c.query).context.scannedAt,"2026-10-06");
  assert.equal(read(context(),"005930").snapshotAsOf,undefined);
});
test("only eight recent explicit selections are kept; no provenance for direct unrelated visits",()=>{
  const values=fresh();for(let i=0;i<10;i++)save(context(String(i).padStart(6,"0")),"/");
  assert.equal(JSON.parse(values.get(key)).length,8);assert.equal(restore("000000",context().query),null);
  const items=JSON.parse(values.get(key));items[0].savedAt=Date.now()-8*86400000;values.set(key,JSON.stringify(items));
  assert.equal(restore("000009",context().query),null);
});
test("same stock and chart conditions retain distinct industry and text-query snapshots",()=>{
  fresh();
  const first={...context(),query:"shape=double_bottom&industry=consumer&industry=sector%3Aelectronics&q=에이스",conditions:["산업군: 소비재 또는 전자·통신기기","검색: 에이스"]};
  const second={...first,query:"shape=double_bottom&q=003800",conditions:["검색: 003800"]};
  save(first,"/?"+first.query);save(second,"/?"+second.query);
  assert.deepEqual(restore(first.code,first.query).context.conditions,first.conditions);
  assert.equal(restore(first.code,first.query).from,"/?"+first.query);
  assert.equal(restore(first.code,"shape=double_bottom&industry=consumer&q=에이스"),null);
  assert.deepEqual(restore(second.code,second.query).context.conditions,second.conditions);
});
test("storage denial, corruption, invalid history and unsafe return paths fail safely",()=>{
  const values=fresh();save(context(),"//other.example");assert.equal(values.size,0);
  values.set(key,"{broken");assert.equal(restore("005930",context().query),null);
  const c=context();c.history.dates.reverse();assert.equal(read(c,c.code).history,undefined);
  globalThis.window.localStorage.setItem=()=>{throw new Error("quota");};assert.doesNotThrow(()=>save(context(),"/"));
  delete globalThis.window;assert.equal(restore("005930",context().query),null);
});
