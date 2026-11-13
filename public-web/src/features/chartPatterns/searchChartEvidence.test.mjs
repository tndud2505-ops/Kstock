import test from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
const here = dirname(fileURLToPath(import.meta.url));
const compiled = buildSync({ entryPoints: [resolve(here, "searchChartEvidence.ts")], bundle: true, write: false, platform: "node", format: "esm" });
const { buildSearchChartEvidence: build, groupCurrentPriceEvidence } = await import(`data:text/javascript;base64,${Buffer.from(compiled.outputFiles[0].text).toString("base64")}`);
const summaryCompiled = buildSync({ entryPoints: [resolve(here, "searchConditionSummary.ts")], bundle: true, write: false, platform: "node", format: "esm", alias: { "@shared": resolve(here, "../../../../ui-shared") } });
const { remainingSearchConditions } = await import(`data:text/javascript;base64,${Buffer.from(summaryCompiled.outputFiles[0].text).toString("base64")}`);
const definitionsCompiled = buildSync({ entryPoints: [resolve(here, "searchConditionDefinitions.ts")], bundle: true, write: false, platform: "node", format: "esm" });
const { numericResultValueLabel } = await import(`data:text/javascript;base64,${Buffer.from(definitionsCompiled.outputFiles[0].text).toString("base64")}`);
const candles = Array.from({length: 20}, (_, i) => ({ date: `202609${String(i + 1).padStart(2, "0")}`, close: 100 + i, open: 100+i, high: 102+i, low: 99+i, volume: 100, ma20: 100, ma60: 90 }));
const facts = { status: "ok", setups: [], source: { current_price: 119, ma20: 100, ma60: 90, rebound20: 19, pullback20: 0, gap20: 19, box_upper: 125, box_lower: 80 } };
const analysis = { status: "ok", asOf: "20260920", matches: [] };
const options = { kind: "", facts: [], setups: [], lookback: 120, recent: 10, stage: "active", volume: false };

test("MA-change headings and evidence use the list observation across chart rounding and selected dates", () => {
  // Synthetic boundary fixture: chart MA coordinates lose precision independently
  // of the published search column. These are not claimed as a live stock case.
  const bars = Array.from({ length: 7 }, (_, i) => ({ date: `202609${14 + i}`, close: 100, ma120: i === 5 ? 90.55688 : i === 6 ? 109.44312 : 100 }));
  const field = "ma120_change_5";
  const history = { dates: bars.slice(-2).map(bar => bar.date), columns: { current_price: [100, 100], ma120: [90.55688, 109.44312], [field]: [-9.4432, 9.4432] } };
  const source = { current_price: 100, ma120: 109.44312, [field]: 9.4432 };
  const raw = `${field}:>=:-20:metric:::5::2`, params = new URLSearchParams({ rule: raw });
  const before = JSON.stringify({ bars, source, history });
  for (const [i, date] of history.dates.entries()) {
    const result = build({ candles: bars }, { ...facts, source }, analysis, options, params,
      { history, selectedDates: { [`metric:${raw}`]: date } }).items[0];
    const listValue = numericResultValueLabel(field, history.columns[field][i]);
    assert.equal(result.compactSummary, listValue);
    assert.equal(result.comparisons[0].value, listValue);
    assert.equal(result.observations.at(-1).value, listValue);
    assert.equal(result.overlay.measurements[0].to.date, date);
    assert.equal(result.overlay.measurements[0].to.price, history.columns.ma120[i]);
    assert.deepEqual(result.matchedDates.map(match => match.value), [9.4432, -9.4432]);
  }
  // Latest/legacy evidence must also use the published observation in its heading.
  const latest = build({ candles: bars }, { ...facts, source }, { ...analysis, asOf: bars.at(-1).date }, options,
    new URLSearchParams({ rule: `${field}:>=:-20` })).items[0];
  assert.equal(latest.compactSummary, numericResultValueLabel(field, source[field]));
  assert.equal(latest.compactSummary, latest.comparisons[0].value);
  assert.equal(JSON.stringify({ bars, source, history }), before);
  assert.equal(params.get("rule"), raw);

  // A published match stays accepted even when rounded chart coordinates fall
  // on the other side of the threshold. The chart discrepancy remains explicit.
  const boundary = build({ candles: bars.slice(0, -1) }, { ...facts, source }, analysis, options,
    new URLSearchParams({ rule: `${field}:<:-9.44315:metric:::::2` }),
    { history: { dates: [history.dates[0]], columns: Object.fromEntries(Object.entries(history.columns).map(([key, values]) => [key, [values[0]]])) } }).items[0];
  assert.equal(boundary.selectedDate, history.dates[0]);
  assert.equal(boundary.compactSummary, "-9.4432%");
  assert.ok(boundary.observations.some(row => row.label === "비교 기준" && row.value.includes("차트 재계산")));
});

test("250-session evidence keeps the published highest close/date and requires complete history", () => {
  const bars = Array.from({ length: 250 }, (_, i) => ({ date: new Date(Date.UTC(2025, 0, i + 1)).toISOString().slice(0, 10).replaceAll("-", ""), close: i === 10 ? 200 : 100 }));
  const last = bars.at(-1), history = { dates: [last.date], columns: { current_price: [100], pullback250: [50] } };
  const run = (candles, expected = 50) => build({ candles }, { ...facts, source: { current_price: 100, pullback250: expected } }, { ...analysis, asOf: last.date }, options,
    new URLSearchParams("rule=pullback250:>=:3:metric:::::2"), { history: { ...history, columns: { ...history.columns, pullback250: [expected] } } }).items[0];
  const evidence = run(bars);
  assert.equal(evidence.overlay.marks[0].date, bars[10].date);
  assert.equal(evidence.overlay.marks[0].price, 200);
  assert.deepEqual(evidence.overlay.scalePrices, [200]);
  assert.ok(evidence.observations.some(row => row.value.includes("2025.01.11") && row.value.includes("200원")));
  assert.equal(evidence.overlay.paths[0].points.at(-1).price, 200);
  assert.equal(evidence.overlay.measurements[0].to.price, 100);
  for (const item of [run(bars.slice(-240)), run(bars.map((bar, i) => i === 20 ? { ...bar, close: null } : bar)), run(bars, 45)]) {
    assert.deepEqual(item.overlay.paths, []);
    assert.ok(!item.observations.some(row => row.label.includes("최고")));
  }
});

test("price bounds group only the same verified latest observation and preserve original rules", () => {
  const params = new URLSearchParams();
  params.append("rule", "current_price:>=:100:metric:::::2");
  params.append("rule", "current_price:<=:130:metric:::::2");
  const history = { dates: ["20260920"], columns: { current_price: [119] } };
  const items = build({ candles }, facts, analysis, options, params, { history }).items;
  const original = JSON.stringify(items), grouped = groupCurrentPriceEvidence(items);
  assert.equal(grouped.length, 1);
  assert.equal(grouped[0].overlay.marks.length, 1);
  assert.equal(grouped[0].selectedDate, history.dates[0]);
  assert.deepEqual(grouped[0].representedLabels, items.map(item => item.label));
  assert.match(grouped[0].label, /100~130/);
  assert.deepEqual(grouped[0].comparisons.map(row => [row.value, row.criterion]), [["119원", "100원~130원 (양끝 포함)"]]);
  assert.equal(JSON.stringify(items), original);
  assert.equal(params.getAll("rule").length, 2);
  assert.deepEqual(remainingSearchConditions(options, params, grouped, items.map(item => item.label)), []);
  for (const changed of [
    items.map(item => ({ ...item, id: item.id.replace(":::::2", ":::5::2") })),
    items.map((item, i) => ({ ...item, selectedDate: `202609${19 + i}` })),
    items.map((item, i) => i ? { ...item, overlay: null } : item),
    items.map((item, i) => i ? { ...item, overlay: { ...item.overlay, marks: [{ ...item.overlay.marks[0], date: "20260919" }] } } : item),
    items.map((item, i) => i ? { ...item, id: item.id.replace(":<=:", ":<:") } : item),
  ]) assert.equal(groupCurrentPriceEvidence(changed).length, 2);
});

test("box references identify their calculation period without changing price geometry", () => {
  const source = { ...facts.source, box20_upper: 130, box20_lower: 90, box60_upper: 140, box60_lower: 80 };
  const items = build({ candles }, { ...facts, source }, analysis, options,
    new URLSearchParams("rule=box20_width:>=:0&rule=box60_distance:>=:0")).items;
  assert.deepEqual(items[0].overlay.paths.map(path => path.endLabel), ["20일 박스 상단", "20일 박스 하단"]);
  assert.equal(items[0].overlay.measurements[0].from.price, 90);
  assert.equal(items[0].overlay.measurements[0].to.price, 130);
  assert.equal(items[1].overlay.paths[0].endLabel, "60일 박스 상단");
  assert.equal(items[1].overlay.measurements[0].from.price, 119);
  assert.equal(items[1].overlay.measurements[0].to.price, 140);
});

test("list and detail count one shape, one fact and one industry with or without saved labels", () => {
  const selected = { ...options, kind: "double_bottom", facts: ["support"] };
  const params = new URLSearchParams("industry=consumer&shape=double_bottom&chart_fact=support&shape_window=120&shape_recent=10");
  const evidence = build({ candles }, facts, analysis, selected, params).items;
  const labels = ["지지대 근처 · 120봉", "모양: 쌍바닥 W · 120봉 / 최근 10봉", "산업군: 소비재"];
  for (const saved of [undefined, labels]) {
    const remaining = remainingSearchConditions(selected, params, evidence, saved);
    assert.deepEqual(remaining, ["산업군: 소비재"]);
    assert.equal(evidence.length + remaining.length, 3);
  }
  assert.deepEqual(remainingSearchConditions({ ...selected, volume: true }, params, evidence,
    ["모양: 쌍바닥 W · 120봉 / 최근 10봉 · 거래량 1.5배", "산업군: 소비재"]), ["산업군: 소비재"]);
});

test("classic guide extensions preserve saved trading-session geometry and named anchors", () => {
  const points = [
    { date: candles[2].date, price: 115, label: "왼쪽 어깨" },
    { date: candles[5].date, price: 105, label: "목선 1" },
    { date: candles[8].date, price: 125, label: "머리" },
    { date: candles[11].date, price: 108, label: "목선 2" },
    { date: candles[15].date, price: 116, label: "오른쪽 어깨" },
  ];
  const guide = { label: "목선", from: { date: candles[2].date, price: 103.5 }, to: { date: candles[19].date, price: 112 } };
  const match = { id: "head", kind: "head_shoulders", stage: "forming", direction: "down", asOf: candles[19].date, eventDate: candles[19].date, barsAgo: 0, points, trace: points, guides: [guide] };
  const item = build({ candles }, facts, { ...analysis, matches: [match] }, { ...options, kind: "head_shoulders" }, new URLSearchParams()).items[0];
  const boundaries = item.overlay.paths.filter(path => path.boundary);
  assert.equal(boundaries.length, 2);
  assert.deepEqual(boundaries[0].points[0], guide.from);
  assert.equal(boundaries[0].points[1].date, points[3].date);
  assert.equal(boundaries[0].points[1].price, 108);
  assert.deepEqual(boundaries[1].points[0], boundaries[0].points[1]);
  assert.deepEqual(boundaries[1].points[1], guide.to);
  assert.equal(boundaries[1].extension, true);
  assert.ok(item.observations.some(entry => entry.label === "머리 · 고가" && entry.value.includes("125")));
});

test("dated search evidence switches between actual matching sessions", () => {
  const history = { dates: candles.slice(-5).map((c) => c.date), columns: {
    current_price: [115,116,117,118,119], ma20: [100,100,100,100,100], ma60: [90,90,90,90,90], gap20: [15,16,17,18,19],
  } };
  const raw = "gap20:between:15:metric::18:5::2";
  const params = new URLSearchParams(); params.append("rule", raw);
  const initial = build({ candles }, facts, analysis, options, params, { history }).items[0];
  assert.equal(initial.selectedDate, "20260919");
  assert.equal(initial.matchedDates.length, 4);
  assert.deepEqual(initial.comparisons.map(row => [row.value, row.criterion]), [["18%", "15%~18% (양끝 포함)"]]);
  assert.equal(initial.overlay.measurements[0].to.date, "20260919");
  const changed = build({ candles }, facts, analysis, options, params, { history, selectedDates: { [initial.id]: "20260916" } }).items[0];
  assert.equal(changed.overlay.measurements[0].to.date, "20260916");
  assert.match(changed.explanation, /2026.09.16/);
  assert.match(changed.observations[0].value, /15%/);
  assert.equal(changed.overlay.bands[0].points.at(-1).date, "20260916");
  assert.equal(changed.overlay.bands[0].points.at(-1).lower, 114.99999999999999);
  assert.equal(changed.overlay.bands[0].points.at(-1).upper, 118);
  assert.equal(build({ candles }, facts, analysis, options, params).items[0].overlay, null);
});

test("resistance evidence explains the saved mean without moving its observed anchors", () => {
  const points = [{ date: candles[2].date, price: 120, label: "고점" }, { date: candles[12].date, price: 122, label: "고점" }];
  const guide = { label: "저항선", from: { ...points[0], price: 121 }, to: { date: candles[19].date, price: 121, label: "저항선" } };
  const match = { id: "saved:resistance", kind: "resistance", stage: "structure", direction: "neutral", barsAgo: 0,
    asOf: candles[19].date, eventDate: candles[19].date, points, trace: points, guides: [guide], breakout: null, volumeRatio: null };
  const before = JSON.stringify(match);
  const item = build({ candles }, facts, { ...analysis, matches: [match] }, { ...options, facts: ["resistance"] }, new URLSearchParams()).items[0];
  assert.match(item.explanation, /평균 121원/);
  assert.match(item.explanation, /1.65% 아래/);
  assert.deepEqual(item.observations.slice(0, 2).map(entry => entry.label), ["고가 1", "고가 2"]);
  assert.ok(item.observations.some(entry => entry.label.includes("평균") && entry.value === "121원"));
  assert.ok(item.observations.some(entry => entry.label === "기준일 종가" && entry.value.includes("119원")));
  assert.deepEqual(item.overlay.marks, points);
  assert.deepEqual(item.overlay.paths[0].points, [guide.from, { ...points[1], price: 121 }]);
  assert.deepEqual(item.overlay.paths[1].points, [{ ...points[1], price: 121 }, guide.to]);
  assert.equal(item.overlay.paths[1].extension, true);
  assert.equal(item.overlay.paths[1].endLabel, "저항대 121원");
  assert.equal(JSON.stringify(match), before);
});

test("a searched shape shares the saved event id with the chart-analysis entry", () => {
  const points = [{ date: candles[2].date, price: 120, label: "고점" }, { date: candles[12].date, price: 122, label: "고점" }];
  const guide = { label: "저항선", from: { ...points[0], price: 121 }, to: { date: candles[19].date, price: 121, label: "저항선" } };
  const match = { id: "saved:resistance", kind: "resistance", stage: "structure", direction: "neutral", barsAgo: 0,
    asOf: candles[19].date, eventDate: candles[19].date, points, trace: points, guides: [guide], breakout: null, volumeRatio: null };
  const item = build({ candles }, facts, { ...analysis, matches: [match] }, { ...options, facts: ["resistance"] }, new URLSearchParams()).items[0];
  assert.equal(item.id, "pattern:resistance");
  assert.equal(item.overlay.id, "saved:resistance");
  assert.equal(item.overlay.search, true);
  const metric = build({ candles }, facts, analysis, options, new URLSearchParams("rule=rsi14:<:30"),
    { history: { dates: candles.slice(-1).map(c => c.date), columns: { rsi14: [25] } } }).items[0];
  assert.equal(metric.overlay.id, metric.id);
});

test("short RSI links use published dated values and preserve missing observations", () => {
  const history = { dates: candles.slice(-3).map(c => c.date), columns: { rsi14: [28, 24, 25] } };
  const short = build({ candles }, facts, analysis, options, new URLSearchParams("rule=rsi14:<:30"), { history }).items[0];
  const current = build({ candles }, facts, analysis, options, new URLSearchParams("rule=rsi14:<:30:metric:::::2"), { history }).items[0];
  assert.equal(short.selectedDate, "20260920");
  assert.equal(short.explanation, current.explanation);
  assert.deepEqual(short.matchedDates, current.matchedDates);
  const missing = build({ candles }, facts, analysis, options, new URLSearchParams("rule=rsi14:<:30"), { history: { ...history, columns: { rsi14: [28, 24, null] } } }).items[0];
  assert.equal(missing.overlay, null);
});

test("combined search evidence uses observed dates and each percentage's denominator", () => {
  const params = new URLSearchParams("rule=rebound20:>=:10&rule=gap20:>=:10&rule=breakout_proximity_pct:<=:5&compare=current_price:>:ma20");
  const {items} = build({candles}, facts, analysis, options, params);
  assert.equal(items.length, 4);
  assert.ok(items.every(item => item.overlay));
  assert.match(items[0].explanation, /19\.00%/);
  assert.equal(items[1].label, "현재가가 20일선보다 10% 이상 높음");
  assert.equal(items[1].overlay.measurements[0].label, "현재가 ↔ 20일선 +19.00%");
  assert.match(items[2].explanation, /4\.80% \(상단 기준\)/);
  assert.equal(items[0].overlay.marks[0].date, candles[0].date);
  assert.equal(items[0].overlay.marks[0].price, 100);
  assert.equal(items[0].overlay.measurements[0].to.price, 119);
  assert.equal(items[1].overlay.measurements[0].from.price, 100);
  assert.equal(items[1].overlay.measurements[0].to.price, 119);
  assert.equal(items[1].overlay.paths[0].endLabel, "20일선");
  assert.notEqual(items[0].overlay.measurements[0].color, items[1].overlay.measurements[0].color);
});
test("changed input, missing history and failed criteria never fabricate evidence", () => {
  const params = new URLSearchParams("rule=rebound20:>=:10");
  const results = [build({candles: candles.slice(-10)}, facts, analysis, options, params),
    build({candles}, {...facts, source: {...facts.source, current_price: 120}}, analysis, options, params),
    build({candles}, facts, {...analysis, asOf: "20260919"}, options, params),
    build({candles}, facts, analysis, options, new URLSearchParams("rule=rebound20:>:19"))];
  for (const result of results) {
    assert.deepEqual(result.items[0].overlay.paths, []);
    assert.deepEqual(result.items[0].overlay.marks, []);
    assert.equal(result.items[0].presentation, "수치");
  }
  assert.match(results[3].items[0].explanation, /기준 불충족/);
});
test("every selected condition remains listed; scores are readouts and missing crossings are explicit", () => {
  const result = build({candles}, facts, analysis, options, new URLSearchParams("rule=total_score:>=:60&compare=ma5:cross_up:ma20:10"), { values: { total_score: 65 } });
  assert.equal(result.items.length, 2);
  assert.equal(result.items[0].overlay.readouts[0].value, "65점");
  assert.match(result.items[0].explanation, /현재 값 · 검색 당시 값 없음/);
  assert.deepEqual(result.items[0].overlay.paths, []);
  assert.equal(result.items[1].overlay, null);
  assert.match(result.items[1].explanation, /교차일 정보가 없습니다/);
  const missing = build({candles}, facts, analysis, options, new URLSearchParams("rule=total_score:>=:60"), { values: { total_score: 65 }, scannerValues: { total_score: null } });
  assert.equal(missing.items[0].overlay, null);
  assert.equal(missing.items[0].explanation, "검색 당시 미관측");
});

test("published crossings draw the intersection and preserve event-only versus current-side meaning", () => {
  const bars = [98, 102, 99, 103, 99].map((value, i) => ({ date: `202609${16+i}`, close: 110, ma20: value, ma60: 100 }));
  const input = {...facts, source: {current_price:110, ma20:99, ma60:100}};
  const context = {values: {days_since_ma20_cross_ma60:1, days_since_ma20_cross_down_ma60:0}};
  const run = (query, ctx=context, history=bars) => build({candles:history}, input, analysis, options, new URLSearchParams(query),ctx).items[0];
  const up = run("compare=ma20:cross_up:ma60:1");
  assert.ok(up.overlay);
  assert.equal(up.overlay.marks[0].date, "20260919");
  assert.equal(up.overlay.marks[0].price, 100);
  assert.equal(up.overlay.marks[0].barOffset, -0.75);
  assert.equal(up.overlay.marks[0].kind, "crossing");
  assert.match(up.explanation, /1거래일 전/);
  assert.match(up.overlay.measurements[0].label, /20일선 < 60일선/);
  assert.notEqual(up.overlay.paths[0].color, up.overlay.paths[1].color);
  assert.equal(run("compare=ma20:cross_up_above:ma60:10").overlay,null);
  const down = run("compare=ma20:cross_down_below:ma60:5");
  assert.ok(down.overlay);
  assert.match(down.explanation,/하향 이탈 · 기준일/);
  assert.equal(down.overlay.marks[0].barOffset,-0.25);
  // Do not infer a replacement from visible history when the saved event is missing or inconsistent.
  assert.equal(run("compare=ma20:cross_up:ma60:10",{values:{}}).overlay,null);
  assert.equal(run("compare=ma20:cross_up:ma60:10",{values:{days_since_ma20_cross_ma60:0}}).overlay,null);
  assert.equal(run("compare=ma20:cross_up:ma60:1",{values:{days_since_ma20_cross_ma60:3}}).overlay,null);
  assert.equal(run("compare=ma20:cross_up:ma60:10",context,bars.slice(-2)).overlay,null);
});

test("price crossings draw a close line, allow equality before crossing and reject a stale date", () => {
  const bars = [100,100,104].map((close,i)=>({date:`202609${18+i}`,close,ma5:100}));
  const input = {...facts,source:{current_price:104,ma5:100}};
  const params = new URLSearchParams("compare=current_price:cross_up_above:ma5:5");
  const context = {values:{days_since_price_cross_above_ma5:0}};
  const result = build({candles:bars},input,analysis,options,params,context).items[0];
  assert.ok(result.overlay);
  assert.equal(result.overlay.paths[0].endLabel,"종가");
  assert.equal(result.overlay.marks[0].barOffset,-1);
  assert.equal(result.overlay.marks[0].price,100);
  assert.equal(build({candles:bars},input,{...analysis,asOf:"20260919"},options,params,context).items[0].overlay,null);
});
test("closing ranges use highest close denominator regardless of extrema order", () => {
  for (const descending of [true,false]) {
    const bars=Array.from({length:60},(_,i)=>({date:new Date(Date.UTC(2026,6,i+1)).toISOString().slice(0,10),close:descending?200-i:100+i,ma20:100,ma60:90}));
    const last=bars.at(-1);
    const input={...facts,source:{current_price:last.close,ma20:100,ma60:90}};
    const {items}=build({candles:bars},input,{...analysis,asOf:last.date},options,new URLSearchParams("rule=recent_large_drop_pct_20d:>=:0&rule=recent_large_drop_pct_60d:>=:0"));
    for (const [i,period] of [20,60].entries()) {
      const values=bars.slice(-period).map(b=>b.close), high=Math.max(...values), low=Math.min(...values);
      const overlay=items[i].overlay;
      assert.ok(overlay);
      assert.equal(overlay.measurements[0].from.price,low);
      assert.equal(overlay.measurements[0].to.price,high);
      assert.ok(overlay.measurements[0].label.includes(((high-low)/high*100).toFixed(2)));
      assert.notEqual(overlay.paths[0].color,overlay.paths[1].color);
    }
  }
});

test("250-session result evidence uses the saved matching date and ignores later extrema", () => {
  const bars = Array.from({ length: 271 }, (_, i) => ({
    date: new Date(Date.UTC(2025, 0, i + 1)).toISOString().slice(0, 10), close: 150, high: 10000, low: 1,
  }));
  for (const [i, close] of [[0, 1000], [1, 1], [30, 200], [40, 120], [269, 165], [270, 9999]]) bars[i].close = close;
  const savedDate = bars[269].date.replaceAll("-", "");
  const history = { dates: [savedDate, bars[270].date.replaceAll("-", "")], columns: {
    current_price: [165, 9999], pullback250: [17.5, 0], rebound250: [37.5, 8232.5],
  } };
  const query = new URLSearchParams();
  query.append("rule", "pullback250:>=:10:metric:::3::2");
  query.append("rule", "rebound250:between:30:metric::40:3::2");
  const result = build({ candles: bars }, { ...facts, source: { current_price: 9999 } },
    { ...analysis, asOf: bars[270].date }, options, query, { history });
  assert.equal(result.items.length, 2);
  for (const [i, extreme] of [200, 120].entries()) {
    const item = result.items[i];
    assert.equal(item.selectedDate, savedDate);
    assert.equal(item.overlay.measurements[0].from.price, extreme);
    assert.equal(item.overlay.measurements[0].to.price, 165);
    assert.ok(item.overlay.paths[0].points.every(point => point.date.replaceAll("-", "") <= savedDate));
  }
});

test("ATR readout compares Wilder magnitude with daily TR without drawing TR as ATR price evidence", () => {
  const bars=[...candles.slice(0,-1),{...candles.at(-1),high:124,low:120,close:122}];
  const source={...facts.source,current_price:122,atr:2,atr_definition:"wilder_true_range_14_v1"};
  const result=build({candles:bars},{...facts,source},analysis,options,new URLSearchParams("rule=atr:<=:3&rule=ma20_ma60_gap_pct:>=:0"));
  const atr=result.items[0].overlay;
  assert.deepEqual(atr.readouts[0].bars.map(b=>b.value),[2.44,6]);
  assert.equal(atr.readouts[0].barUnit,"원");
  assert.deepEqual(atr.measurements, []);
  assert.deepEqual(atr.marks, []);
  assert.deepEqual(atr.paths, []);
  assert.equal(result.items[0].comparisons[0].value, "2%");
  assert.equal(result.items[0].comparisons[0].criterion, "3% 이하");
  const gap=result.items[1].overlay;
  assert.deepEqual(gap.paths.map(p=>p.endLabel),["60일선","20일선"]);
  assert.notEqual(gap.paths[0].lineKey,gap.paths[1].lineKey);
  assert.equal(gap.measurements[0].label,"20일선 ↔ 60일선 +11.11%");
  const reverse = build({candles:bars},{...facts,source},analysis,options,new URLSearchParams("rule=ma60_ma20_gap_pct:<=:0")).items[0].overlay;
  assert.deepEqual(reverse.paths.map(p => [p.lineKey, p.endLabel, p.points.at(-1).price]), [["ma20", "20일선", 100], ["ma60", "60일선", 90]]);
  assert.equal(reverse.measurements[0].label, "60일선 ↔ 20일선 -10.00%");
  assert.equal(reverse.measurements[0].lineKey, "ma20");
});

test("regression diagrams retain signed per-session slope and the correct 19/59 intervals", () => {
  for (const dailyChange of [-2, 0, 3]) {
    const bars = Array.from({length:60}, (_, i) => ({date:new Date(Date.UTC(2026,6,i+1)).toISOString().slice(0,10),close:500 + dailyChange * i}));
    const last = bars.at(-1);
    const result = build({candles:bars}, {...facts,source:{current_price:last.close}}, {...analysis,asOf:last.date}, options,
      new URLSearchParams("rule=slope20:>=:-100&rule=slope60:>=:-100"));
    for (const [i, period] of [20,60].entries()) {
      const slope = result.items[i].overlay.slope;
      assert.equal(slope.period, period);
      assert.equal(slope.perDay, dailyChange);
      assert.equal(slope.to.price - slope.from.price, dailyChange * (period - 1));
      assert.equal(slope.percent, dailyChange / slope.mean * 100);
      assert.match(result.items[i].label, /종가 회귀선 기울기/);
    }
  }
});

test("six-filter evidence uses actual regression, previous MA and 5-over-20 volume; preserves scanner score", () => {
  const bars = candles.map((bar, index) => ({ ...bar, ma5: 95, ma20: 99 + index * 0.1, volume: index >= 15 ? 200 : 100 }));
  const source = { ...facts.source, ma5: 95, ma20: 100.9, slope20: 0.9132, ma20_slope: 0.0992, vol_ratio: 1.6, box_width_pct: 56.25 };
  const result = build({candles: bars}, {...facts, source}, analysis, options,
    new URLSearchParams("rule=quality_score:>:20&rule=vol_ratio:>=:1.2&rule=box_width_pct:<=:60&rule=slope20:>:0.2&rule=ma20_slope:>:0&compare=ma20:>:ma5:"),
    { values: { quality_score: 14 }, scannerValues: { quality_score: 41.29 } });
  assert.equal(result.items.length, 6);
  assert.ok(result.items.every(item => item.overlay && item.help));
  assert.equal(result.items[0].overlay.readouts[0].value, "41.29점");
  assert.match(result.items[0].explanation, /검색 당시/);
  assert.deepEqual(result.items[1].overlay.readouts[0].bars.map(bar => bar.value), [200, 125]);
  assert.equal(result.items[3].overlay.paths[0].points[0].price, 100);
  assert.equal(result.items[3].overlay.paths[0].points[1].price, 119);
  assert.match(result.items[3].label, /0.2%\/일 초과/);
  assert.equal(result.items[4].overlay.measurements[0].from.date, candles[18].date);
  assert.equal(result.items[4].overlay.measurements[0].to.price, 100.9);
  assert.equal(result.items[5].label, "20일선이 5일선보다 높음");
});

test("structured comparisons retain raw precision, missing values, ranges and current line ordering", () => {
  const source = { slope20: -0.00000012, slope60: 0, total_score: 60, current_price: 119, ma20: 100 };
  const result = build(null, { ...facts, source }, analysis, options,
    new URLSearchParams("rule=slope20:<=:-0.0000001&rule=slope60:>=:0&rule=total_score:>=:60&rule=gap20:between:-2:metric::3&compare=current_price:>:ma20"),
    { scannerValues: { total_score: null } }).items;
  assert.equal(result[0].comparisons[0].value, "-0.00000012%/일");
  assert.equal(result[0].comparisons[0].criterion, "-0.0000001%/일 이하");
  assert.equal(result[1].comparisons[0].value, "0%/일");
  assert.equal(result[2].comparisons[0].value, "미관측");
  assert.equal(result[2].overlay, null);
  assert.deepEqual(result[3].comparisons.map(row => [row.value, row.criterion]), [["미관측", "-2%~3% (양끝 포함)"]]);
  assert.deepEqual(result[4].comparisons, [{ label: "종가 · 20일선", value: "119원 / 100원", criterion: "종가 > 20일선" }]);
  assert.equal(result[4].overlay, null, "Published comparisons cannot invent aligned geometry");
});

test("setup comparisons include all inherited thresholds without candles and never zero-fill missing observations", () => {
  const source = { gap20: 1, gap60: null, rebound20: 5, slope20: 0.030001, slope60: 0.00000012, atr: null, vol_ratio: 0.9 };
  const setups = ["TIGHT_BASE", "BREAKOUT_READY", "EARLY_TURN", "UP_CHANNEL"];
  const items = build(null, { ...facts, source, setups }, analysis, { ...options, setups }, new URLSearchParams()).items;
  for (const item of items) {
    assert.ok(item.comparisons.length >= 4 && item.help);
    assert.equal(item.overlay, null);
    assert.ok(item.comparisons.some(row => row.value === "0.00000012%/일"));
    assert.ok(!item.comparisons.some(row => row.value.includes("NaN") || row.value.includes("undefined")));
  }
  assert.ok(items[2].comparisons.some(row => row.value === "미관측" && row.criterion === "-3% 이상"));
  assert.ok(items[2].comparisons.some(row => row.value === "미관측" && row.criterion === "3% 미만"));
  assert.ok(items[2].comparisons.some(row => row.value === "0.030001%/일" && row.criterion === "0.03%/일 초과"), "Near-boundary values must not round into apparent equality");
  assert.match(items[2].help, /이평선 혼조/);
  assert.ok(items[2].comparisons.some(row => row.label === "이동평균 배열" && row.value === "미관측"));
  assert.ok(items[1].comparisons.some(row => row.criterion === "0.9배 이상"));
  assert.ok(items[3].comparisons.some(row => row.criterion === "-1.5%~8% (양끝 포함)"));
});
