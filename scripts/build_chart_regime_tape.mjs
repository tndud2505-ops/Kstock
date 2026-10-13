/** Point-in-time prefixes of a saved current-universe history. Offline only. */
import {readFileSync,writeFileSync,renameSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {pathToFileURL} from 'node:url';
import {dirname,join} from 'node:path';
import {createHash} from 'node:crypto';
import {Worker,isMainThread,parentPort,workerData} from 'node:worker_threads';
import {applyExclusions} from './chart_regime_policy.mjs';

const positive=x=>Number.isFinite(x)&&x>0;
const median=xs=>{const a=[...xs].sort((a,b)=>a-b);return a[Math.floor(a.length/2)];};
const known=(e,date)=>['knownAt','signalDate','breakoutDate'].every(k=>!e[k]||e[k]<=date)
  && ['touchDate','reactionDate','terminalAt','roleAt'].every(k=>!e.raw?.[k]||e.raw[k]<=date);

export async function build(entries,detector,start,cutoff,excludedKinds=[]){
  const {computeChartFactors,wilderATR,aggregateEvidence}=await import(pathToFileURL(detector).href);
  const {pivots}=await import(pathToFileURL(join(dirname(detector),'classicPatterns.ts')).href);
  const {EVIDENCE_REGISTRY}=await import(pathToFileURL(join(dirname(detector),'evidenceRegistry.ts')).href);
  for(const kind of excludedKinds)if(!EVIDENCE_REGISTRY[kind])throw Error('Unknown excluded kind: '+kind);
  const frames={},excluded=[];
  for(const [code,bars] of entries){
    if(bars.length<120||bars.some((b,i)=>
      ![b.open,b.high,b.low,b.close].every(positive)||b.low>Math.min(b.open,b.close)||
      b.high<Math.max(b.open,b.close)||b.volume<0||(i&&b.date<=bars[i-1].date))){
      excluded.push({code,reason:'insufficient_warmup_or_invalid_OHLC'});continue;
    }
    const result=[];
    for(let i=119;i<bars.length;i++){
      const current=bars[i],date=current.date;
      if(date>cutoff||(date<start&&bars[i+1]?.date<start))continue;
      const prefix=bars.slice(i-119,i+1),atr=wilderATR(prefix).at(-1);
      // Use the same confirmation, tie, outside-bar and compression rules as production.
      const lows=pivots(prefix,3).filter(p=>p.side==='low')
        .map(p=>({date:prefix[p.i].date,knownAt:prefix[p.known].date,price:p.price}));
      const trailingLow=lows.at(-1)??null;
      const turnover=median(prefix.slice(-20).map(b=>b.close*b.volume));
      const frame={date,atr,confirmedLow:trailingLow,turnover,signals:[]};
      if(current.close>=1000&&current.volume>0&&turnover>=100_000_000&&positive(atr)){
        const f=computeChartFactors(prefix,date);
        const filtered=applyExclusions(f,excludedKinds,EVIDENCE_REGISTRY,aggregateEvidence);
        const evidence=filtered.evidence.filter(e=>known(e,date));
        const chartRank=filtered.chartScore??0;
        const trend=evidence.some(e=>e.kind==='uptrend'&&e.phase==='maintained'&&e.freshness>0);
        const resistance=evidence.filter(e=>e.kind==='resistance'&&['near','reacted'].includes(e.phase)&&e.freshness>0)
          .map(e=>e.raw?.level).filter(positive);
        resistance.push(...[20,60,120].map(n=>Math.max(...prefix.slice(-n).map(b=>b.high))));
        for(const e of evidence){
          if(e.direction!==1||!(e.freshness>0))continue;
          let family,stop,boundary,target=null;
          if(e.bucket==='pattern'&&e.phase==='confirmed'&&e.signalDate===date){
            family=['double_bottom','inverse_head_shoulders'].includes(e.kind)?'reversal':'breakout';
            stop=e.failureLevel;boundary=e.breakoutLevel;target=e.target;
            // Detector lifecycle is close-based. Do not recycle a measured move
            // that was already touched intraday after its breakout.
            if(positive(target)&&prefix.some(b=>b.date>=e.breakoutDate&&b.high>=target))continue;
          }else if(e.kind==='support'&&e.phase==='reacted'&&e.raw?.reactionDate===date){
            // Role-change history is ambiguous in the production evidence contract.
            // Only original support in a maintained uptrend belongs to this pilot.
            if(!trend||e.raw.roleChanged)continue;
            const touch=e.raw.touchDate;
            const reaction=prefix.filter(b=>b.date>=touch&&b.date<=date);
            if(!touch||touch>date||!reaction.length)continue;
            family='trend_pullback';
            stop=Math.min(...reaction.map(b=>b.low));boundary=e.raw.level;
          }else continue;
          if(!positive(stop)||!positive(boundary)||stop>=current.close||current.close<=boundary)continue;
          const targets=[...new Set([...resistance,target].filter(x=>positive(x)&&x>current.close))].sort((a,b)=>a-b);
          if(!targets.length)continue;
          // Single geometry selected by known evidence quality, not future returns.
          frame.signals.push({event_id:e.id,family,kind:e.kind,stop,boundary,
            targets,projected_target:target,quality:e.quality??0,
            rank:chartRank+(f.trendScore??0),reference_close:current.close,
            signal_date:date,known_at:e.knownAt,turnover});
        }
        frame.overlap_count=Math.max(0,frame.signals.length-1);
        frame.signals.sort((a,b)=>b.quality-a.quality||a.event_id.localeCompare(b.event_id));
        frame.signals=frame.signals.slice(0,1);
      }
      result.push(frame);
    }
    frames[code]=result;
    parentPort?.postMessage({progress:1});
  }
  return {frames,excluded};
}

if(!isMainThread){
  const {entries,detector,start,cutoff,excludedKinds}=workerData;
  parentPort.postMessage({result:await build(entries,detector,start,cutoff,excludedKinds)});
}else if(process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href){
  const args=Object.fromEntries(process.argv.slice(2).reduce((a,v,i,all)=>i%2?a:[...a,[v.replace(/^--/,''),all[i+1]]],[]));
  if(!args.input||!args.output||!args.detector)throw Error('--input --output --detector required');
  const inputBytes=readFileSync(args.input),input=JSON.parse(gunzipSync(inputBytes));
  const start=args.start??'20260713',cutoff=args.cutoff??input.cutoff;
  const excludedKinds=(args['exclude-kinds']??'').split(',').filter(Boolean);
  const selected=args['only-codes']?new Set(args['only-codes'].split(',')):null;
  const entries=Object.entries(input.histories).filter(([code])=>!selected||selected.has(code)),workers=Number(args.workers??3);
  const chunks=Array.from({length:workers},()=>[]);entries.forEach((e,i)=>chunks[i%workers].push(e));
  let done=0;const status=()=>writeFileSync(args.output+'.progress.json',JSON.stringify({status:'running',done,total:entries.length}));status();
  const results=await Promise.all(chunks.map(entries=>new Promise((resolve,reject)=>{
    const w=new Worker(new URL(import.meta.url),{workerData:{entries,detector:args.detector,start,cutoff,excludedKinds}});
    w.on('message',msg=>{if(msg.progress){done++;if(done%30===0)status();}if(msg.result)resolve(msg.result);});
    w.on('error',reject);w.on('exit',code=>{if(code!==0)reject(Error('worker exit '+code));});
  })));
  const frames=Object.assign({},...results.map(r=>r.frames));
  const payload={authority:'research_only',orders_authorized:false,start,cutoff,
    membership:input.membership,source_scan_at:input.scan_at,names:input.names,
    stale_history:entries.filter(([,bars])=>bars.at(-1).date<cutoff).map(([code,bars])=>({code,last_date:bars.at(-1).date})),
    input_sha256:createHash('sha256').update(inputBytes).digest('hex'),
    builder_sha256:createHash('sha256').update(readFileSync(new URL(import.meta.url))).digest('hex'),
    policy_module_sha256:createHash('sha256').update(readFileSync(new URL('./chart_regime_policy.mjs',import.meta.url))).digest('hex'),
    detector_sha256:createHash('sha256').update(readFileSync(args.detector)).digest('hex'),
    detector_dependencies:Object.fromEntries(['classicPatterns.ts','evidenceRegistry.ts'].map(name=>
      [name,createHash('sha256').update(readFileSync(join(dirname(args.detector),name))).digest('hex')])),
    policy:{excluded_kinds:excludedKinds,exclusion_stage:'before geometry selection and chart-score aggregation',warmup:120,min_price:1000,min_median20_turnover:100_000_000,
      pivot_right_confirmation:3,event_requirement:'fresh prior-close event only',ranking:'chartScore+trendScore then turnover then code'},
    frames,excluded:results.flatMap(r=>r.excluded)};
  writeFileSync(args.output+'.tmp',JSON.stringify(payload));renameSync(args.output+'.tmp',args.output);
  const counts={status:'complete',codes:Object.keys(frames).length,excluded:payload.excluded.length,
    frames:Object.values(frames).reduce((n,v)=>n+v.length,0),signals:Object.values(frames).flat().reduce((n,f)=>n+f.signals.length,0)};
  writeFileSync(args.output+'.progress.json',JSON.stringify(counts));console.log(JSON.stringify(counts));
}
