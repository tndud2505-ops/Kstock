import test from 'node:test';
import assert from 'node:assert/strict';
import { buildSync } from 'esbuild';
import { fileURLToPath } from 'node:url';
const load = async path => {
  const result = buildSync({entryPoints: [fileURLToPath(new URL(path, import.meta.url))], bundle: true, write: false, platform: 'node', format: 'esm', tsconfig: fileURLToPath(new URL('../../../tsconfig.json', import.meta.url))});
  return import(`data:text/javascript;base64,${Buffer.from(result.outputFiles[0].text).toString('base64')}`);
};
const { aggregateChart, periodBounds, dateInPeriod } = await load('../../../../ui-shared/components/chartTimeframe.ts');
const { analyzeTimeframePatterns } = await load('./timeframePatterns.ts');
const { analyzeClassicPatterns } = await load('./classicPatterns.ts');
const { w } = await import('./chartPatternFixtures.mjs');
const cal = {valid_from:'20200101', valid_to:'20301231', closed_dates:['20260101','20261023']};
const bar = (date, close, volume=10) => ({date,open:close-1,high:close+2,low:close-2,close,volume,ma20:999});
test('ISO week/year and month boundaries; OHLCV aggregation preserves source', () => {
  assert.deepEqual(periodBounds('20260101','week'), ['20251229','20260104']);
  assert.deepEqual(periodBounds('20240210','month'), ['20240201','20240229']);
  const candles=[bar('20261012',10),bar('20261016',20),bar('20261019',30),bar('20261022',40)];
  const before=structuredClone(candles), result=aggregateChart({candles},'week',cal);
  assert.deepEqual(candles,before);
  assert.equal(result.candles.length,2);
  assert.deepEqual([result.candles[0].open,result.candles[0].high,result.candles[0].low,result.candles[0].close,result.candles[0].volume],[9,22,8,20,20]);
  assert.equal(result.candles[0].ma20,null);
  assert.equal(result.candles[1].complete,true); // Friday holiday: Thursday is last session.
  assert.equal(dateInPeriod(result.candles,'2026-10-20'),'20261022');
});
test('partial current period and missing volume do not become completed or zero', () => {
  const result=aggregateChart({candles:[bar('20261019',20),bar('20261020',30,null)]},'week',cal);
  assert.equal(result.candles[0].complete,false);
  assert.equal(result.candles[0].volume,null);
  assert.equal(aggregateChart({candles:[bar('20261020',20),bar('20261026',30)]},'week',cal).candles.length,1);
});
test('monthly indicator warmup uses monthly closes, not saved daily MA or daily seed', () => {
  const candles=Array.from({length:25},(_,i)=>{ const date=new Date(Date.UTC(2023,i,1)); return bar(date.toISOString().slice(0,10).replaceAll('-',''),i+10); });
  const result=aggregateChart({indicator_history:candles.slice(0,5),candles:candles.slice(5)},'month',cal);
  assert.equal(result.candles[18].ma20,null);
  assert.equal(result.candles[19].ma20,19.5);
  assert.deepEqual(result.indicator_history,[]);
});
test('unfinished extreme cannot confirm or invalidate patterns; daily scanner windows unchanged', () => {
  const closed=w.map(b=>({...b,complete:true}));
  const before=analyzeTimeframePatterns(closed,'week');
  const after=analyzeTimeframePatterns([...closed,{...bar('20991231',999999),complete:false}],'week');
  assert.deepEqual(after,before);
  assert.ok(before.items.some(i=>i.patternKind==='double_bottom'));
  assert.ok(before.items.every(i=>i.observations.some(o=>o.label==='점수·매매 반영'&&o.value.includes('반영하지 않음'))));
  assert.equal(analyzeClassicPatterns(w,40).status,'invalid');
  assert.equal(analyzeTimeframePatterns(closed.slice(0,39),'month').analysis.status,'insufficient');
});
