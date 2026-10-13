import test from 'node:test';
import assert from 'node:assert/strict';
import {applyExclusions} from '../scripts/chart_regime_policy.mjs';
const registry=Object.fromEntries(['symmetrical_triangle','ascending_triangle','descending_triangle','uptrend'].map(k=>[k,{enabledForScore:true}]));
const aggregate=es=>es.reduce((sum,e)=>sum+e.contribution,50);
const pattern=(kind,extra={})=>({kind,bucket:'pattern',phase:'confirmed',contribution:5,...extra});
test('exact-kind removal preserves other triangles and trend score',()=>{
 const evidence=[pattern('symmetrical_triangle'),pattern('ascending_triangle'),pattern('descending_triangle'),{kind:'uptrend',bucket:'direction'}];
 const result=applyExclusions({evidence,chartScore:65,trendScore:71},['symmetrical_triangle'],registry,aggregate);
 assert.deepEqual(result.evidence.map(e=>e.kind),['ascending_triangle','descending_triangle','uptrend']);
 assert.equal(result.chartScore,60); assert.equal(result.trendScore,71); assert.equal(evidence.length,4);
});
test('remaining unavailable pattern keeps production null score',()=>{
 const evidence=[pattern('symmetrical_triangle'),pattern('ascending_triangle',{phase:'unavailable',contribution:null})];
 assert.equal(applyExclusions({evidence,chartScore:null},['symmetrical_triangle'],registry,aggregate).chartScore,null);
 assert.equal(applyExclusions({evidence,chartScore:null},[],registry,aggregate).chartScore,null);
});
test('removing the sole unavailable pattern permits the remaining production score',()=>{
 const evidence=[pattern('symmetrical_triangle',{phase:'unavailable'}),pattern('descending_triangle')];
 assert.equal(applyExclusions({evidence,chartScore:null},['symmetrical_triangle'],registry,aggregate).chartScore,55);
 assert.throws(()=>applyExclusions({evidence},['typo'],registry,aggregate),/Unknown excluded/);
});
