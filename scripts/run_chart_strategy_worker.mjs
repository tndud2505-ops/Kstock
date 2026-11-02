/** Isolated decision worker. No credentials, network, account state or orders. */
import {readFileSync,writeFileSync,renameSync,mkdirSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {build} from './build_chart_regime_tape.mjs';

const args=Object.fromEntries(process.argv.slice(2).reduce((a,v,i,all)=>i%2?a:[...a,[v.replace(/^--/,''),all[i+1]]],[]));
const root=resolve(fileURLToPath(new URL('..',import.meta.url)));
const market=resolve(args.market??'/market'), output=resolve(args.output??'/decisions');
const sha=b=>createHash('sha256').update(b).digest('hex');
const source=readFileSync(args['source-file']??'/opt/kstock/source-commit','utf8').trim();
if(!/^[0-9a-f]{40}$/.test(source))throw Error('Missing immutable source identity');
const detector=join(root,'public-web/src/features/chartPatterns/comparisonScoring.ts');
const policy=sha(Buffer.concat(['scripts/build_chart_regime_tape.mjs','scripts/chart_regime_policy.mjs',
  'public-web/src/features/chartPatterns/comparisonScoring.ts','public-web/src/features/chartPatterns/classicPatterns.ts',
  'public-web/src/features/chartPatterns/evidenceRegistry.ts'].map(p=>readFileSync(join(root,p)))));
mkdirSync(output,{recursive:true});
function save(name,value){const p=join(output,name);writeFileSync(p+'.tmp',JSON.stringify(value));renameSync(p+'.tmp',p);}
let priorIdentity=null, prior=null;
async function once(){
  const bytes=readFileSync(join(market,'manifest.json')), manifest=JSON.parse(bytes);
  if(!Array.isArray(manifest.stock_exports)||!manifest.stock_exports.length)throw Error('No sealed market membership');
  const identity=sha(bytes), entries=[], names={}, hashes={}, excluded=[];
  const seen=new Set();
  for(const row of manifest.stock_exports){
    const code=row.code;
    if(typeof code!=='string'||!/^\d{6}$/.test(code)||row.chart!==`data/stocks/${code}-chart.json`||seen.has(code))throw Error('Invalid chart identity');
    seen.add(code);
    // A read-only mount does not stop host publishers mutating its files.
    // Verify every chart before refreshing even a cached generation heartbeat.
    const b=readFileSync(join(market,'stocks',`${code}-chart.json`));
    if(sha(b)!==row.chart_sha256)throw Error(`Chart integrity mismatch: ${code}`);
    try{
      const chart=JSON.parse(b), byDate=new Map();
      if(chart.code!==code)throw Error('chart code mismatch');
      for(const raw of [...(chart.indicator_history??[]),...(chart.candles??[])]){
        const bar=Object.fromEntries(['date','open','high','low','close','volume'].map(k=>[k,raw[k]]));
        if(typeof bar.date!=='string'||!/^\d{8}$/.test(bar.date))throw Error('bad candle date');
        const date=new Date(`${bar.date.slice(0,4)}-${bar.date.slice(4,6)}-${bar.date.slice(6,8)}T00:00:00Z`);
        if(Number.isNaN(date.getTime())||date.toISOString().slice(0,10).replaceAll('-','')!==bar.date)throw Error('impossible candle date');
        if(['open','high','low','close','volume'].some(k=>typeof bar[k]!=='number'||!Number.isFinite(bar[k])) ||
          bar.volume<0||bar.low<=0||bar.low>Math.min(bar.open,bar.close)||bar.high<Math.max(bar.open,bar.close))throw Error('invalid OHLCV');
        if(byDate.has(bar.date)&&JSON.stringify(byDate.get(bar.date))!==JSON.stringify(bar))throw Error('conflicting bars');
        byDate.set(bar.date,bar);
      }
      const bars=[...byDate.values()].sort((a,b)=>a.date.localeCompare(b.date));
      // A trailing zero-volume bar is a no-trade placeholder (pre-open rows of
      // delisting/halted symbols). It must not define the market as-of date and
      // disable every other symbol, so the symbol is simply treated as stale.
      while(bars.length&&bars.at(-1).volume===0)bars.pop();
      entries.push([code,bars]);
      names[code]=chart.name??code;hashes[code]=row.chart_sha256;
    }catch(error){excluded.push({code,reason:String(error.message)});}
  }
  if(sha(readFileSync(join(market,'manifest.json')))!==identity)throw Error('Market generation changed during read');
  if(identity===priorIdentity&&prior){save('signals.json',{...prior,heartbeat_at:new Date().toISOString()});return;}
  // Latest completed daily date is checked against the KRX calendar by gateway.
  const asOf=entries.map(([,bars])=>bars.at(-1)?.date??'').sort().at(-1);
  if(!asOf)throw Error('No valid daily history');
  const fresh=entries.filter(([,bars])=>bars.at(-1)?.date===asOf);
  const closes=Object.fromEntries(fresh.map(([code,bars])=>[code,bars.at(-1).close]));
  const result=await build(fresh,detector,asOf,asOf,['symmetrical_triangle']);
  const frames=Object.fromEntries(Object.entries(result.frames).map(([code,list])=>[code,list.find(f=>f.date===asOf)]).filter(([,f])=>f).map(([code,frame])=>[code,{...frame,close:closes[code]}]));
  if(!Object.keys(frames).length)throw Error('No usable chart frames');
  if(sha(readFileSync(join(market,'manifest.json')))!==identity)throw Error('Market generation changed during calculation');
  prior={version:1,strategy_id:'chart-no-symmetric-v1',source_commit:source,policy_id:policy,
    market_manifest_sha256:identity,as_of:asOf,calculated_at:new Date().toISOString(),
    authority:'decision_only',orders_authorized:false,names,chart_hashes:hashes,frames,
    excluded:[...excluded,...result.excluded],stale_codes:entries.filter(([,bars])=>bars.at(-1)?.date!==asOf).map(([code])=>code)};
  priorIdentity=identity;
  save('signals.json',{...prior,heartbeat_at:new Date().toISOString()});
}
do{
  try{await once();save('status.json',{status:'ready',at:new Date().toISOString(),source_commit:source});}
  catch(error){
    save('signals.json',{version:1,strategy_id:'chart-no-symmetric-v1',authority:'decision_only',orders_authorized:false,frames:{},blocked:true});
    save('status.json',{status:'blocked',at:new Date().toISOString(),reason:String(error.message),source_commit:source});
    if(args.once==='true')process.exitCode=1;
  }
  if(args.once==='true')break;
  await new Promise(r=>setTimeout(r,60000));
}while(true);
