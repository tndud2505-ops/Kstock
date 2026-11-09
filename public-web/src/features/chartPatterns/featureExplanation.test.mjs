import test from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { fileURLToPath } from "node:url";
const load = async path => {
  const result = buildSync({ entryPoints: [fileURLToPath(new URL(path, import.meta.url))], bundle: true, write: false, platform: "node", format: "esm" });
  return import(`data:text/javascript;base64,${Buffer.from(result.outputFiles[0].text).toString("base64")}`);
};
const { evidenceLifecycle } = await load("./evidenceLifecycle.ts");
const { comparisonAnalysis, evidenceState } = await load("./comparisonPresentation.ts");
const { patternEvidence, observedPatternOverlay } = await load("./patternOverlay.ts");
const { rsiSearchColumn, indicatorSearchColumns } = await load("../../../../ui-shared/components/rsiSearchHistory.ts");
const { searchIndicatorField, indicatorValueLabel, defaultIndicatorSettings, withSearchIndicators, retainManualIndicatorChanges } = await load("../../../../ui-shared/components/chartIndicators.ts");
test("search panes are temporary and do not leak when another indicator is manually changed", () => {
  const manual = defaultIndicatorSettings();
  const shown = withSearchIndicators(manual, ["macd", "macd_histogram", "bbw20"]);
  assert.equal(shown.macd.added, true);
  assert.equal(shown.bbw.added, true);
  const edited = { ...shown, rsi: { ...shown.rsi, added: true, period: 10 } };
  const saved = retainManualIndicatorChanges(manual, shown, edited);
  assert.equal(saved.macd.added, false);
  assert.equal(saved.bbw.added, false);
  assert.equal(withSearchIndicators(saved).rsi.period, 10);
  assert.equal(withSearchIndicators(saved).rsi.added, true);
  assert.equal(withSearchIndicators(saved).macd.added, false);
});
test("search uses fixed parameters without replacing a manually saved period", () => {
  const manual = defaultIndicatorSettings();
  manual.rsi = { ...manual.rsi, added: true, period: 10 };
  assert.equal(withSearchIndicators(manual, ["rsi14"]).rsi.period, 14);
  assert.equal(withSearchIndicators(manual).rsi.period, 10);
});
const { evaluateHistory, numericRuleToken } = await load("./searchRuleHistory.ts");
const { buildSearchChartEvidence } = await load("./searchChartEvidence.ts");
const { DEFAULT_PATTERN_OPTIONS } = await load("./classicPatterns.ts");
const { metricParameters, metricField, numericResultValueLabel, metricChipLabel } = await load("./searchConditionDefinitions.ts");
test("result labels are compact without hiding small nonzero values or changing criteria", () => {
  assert.equal(numericResultValueLabel("macd", 16871.27), "16,871");
  assert.equal(numericResultValueLabel("rsi14", 25.22), "25.2");
  assert.equal(numericResultValueLabel("bbw20", 28.99), "29");
  assert.equal(numericResultValueLabel("macd", -0.0041), "-0.0041");
  assert.equal(metricChipLabel({ field: "macd", operator: ">", value: 0, version: 2 }), "MACD 0원 초과");
  assert.match(metricChipLabel({ field: "rsi14", operator: "<", value: 25.22, recentDays: 20, requireCurrent: true }), /25.22.*최근 20거래일.*현재도 충족/);
});
const { evaluateEventHistory, parseEventRule, eventRuleToken } = await load("./searchEvents.ts");
const w = {
  id: "w", kind: "double_bottom", label: "쌍바닥 W", bucket: "pattern", direction: 1,
  phase: "forming", knownAt: "20260928", signalDate: "20260928", breakoutDate: null,
  raw: {}, components: {}, selected: false, contribution: 5.2, quality: .56, freshness: .46,
  stagePoints: 20, volumeBonus: 0, volumeRatio: null, score: 55.2,
  breakoutLevel: null, failureLevel: null, target: null,
  geometry: {
    points: [{ date: "20260821", price: 9770, label: "1차 바닥" }, { date: "20260902", price: 10500, label: "목선" }, { date: "20260921", price: 9890, label: "2차 바닥" }],
    trace: [], breakout: null,
    guides: [{ label: "저항선", from: { date: "20260821", price: 10500 }, to: { date: "20261019", price: 10500 } },
      { label: "지지선", from: { date: "20260821", price: 9770 }, to: { date: "20261019", price: 9770 } }],
  },
};
test("forming W explains second-bottom failure, recognition, no breakout and excluded score", () => {
  const original = JSON.stringify(w);
  const comparison = { status: "ok", asOf: "20261019", evidence: [w] };
  const match = comparisonAnalysis(comparison).matches[0];
  const text = patternEvidence(match).observations.map(r => `${r.label}: ${r.value}`).join("\n");
  assert.match(text, /후보 실패 조건: 종가 9,890원 미만/);
  assert.match(text, /돌파 확인 조건: 종가 10,500원 초과/);
  assert.match(text, /현재 점수 반영: 제외/);
  assert.doesNotMatch(text, /종가 돌파 확인:/);
  assert.doesNotMatch(patternEvidence(match).summary, /09.28.*확인/);
  assert.match(observedPatternOverlay(match).paths.map(p => p.endLabel).join(" "), /외곽선 9,770원/);
  assert.equal(JSON.stringify(w), original);
});
test("neutral families do not invent prebreak failure; descending confirmed triangles use actual direction", () => {
  for (const kind of ["symmetrical_triangle", "range"]) {
    const rows = evidenceLifecycle({ ...w, kind, direction: 0, geometry: { ...w.geometry, points: [] } }, "20261019");
    assert.ok(!rows.some(r => r.label.includes("실패")));
  }
  const rows = evidenceLifecycle({ ...w, kind: "symmetrical_triangle", direction: 1, phase: "confirmed", breakoutDate: "20261013", failureLevel: 9890 }, "20261019");
  assert.match(rows.find(r => r.label === "구조 실패 조건").value, /9,890원 미만/);
});
test("ended and zero-contribution evidence do not claim a stronger substitute", () => {
  const unavailable = evidenceLifecycle({ ...w, contribution: null }, "20261019").find(row => row.label === "현재 점수 반영");
  assert.match(unavailable.value, /미산출/);
  assert.doesNotMatch(unavailable.value, /없음 · 현재 유효한/);
  for (const [phase, contribution] of [["failed", 0], ["forming", 0]]) {
    assert.doesNotMatch(evidenceLifecycle({ ...w, phase, contribution }, "20261019").slice(-1)[0].value, /더 강한/);
  }
});
test("ended bear flags suppress invalid targets while retaining positive historical targets and ended status", () => {
  const flag = { ...w, kind: "bear_flag", direction: -1, phase: "failed", contribution: 0,
    breakoutDate: "20261001", breakoutLevel: 3395, raw: { terminalAt: "20261002" } };
  for (const target of [-10, 0, NaN, Infinity, -Infinity]) {
    const evidence = { ...flag, target };
    const original = structuredClone(evidence);
    const rows = evidenceLifecycle(evidence, "20261019");
    assert.equal(rows.find(row => row.label === "구조상 목표").value, "유효 목표 없음");
    assert.equal(rows.find(row => row.label === "현재 점수 반영").value, "없음 · 종료된 근거");
    assert.ok(rows.some(row => row.label === "종료 관측"));
    assert.deepEqual(evidence, original);
  }
  for (const phase of ["failed", "reached", "expired"]) {
    const rows = evidenceLifecycle({ ...flag, phase, target: 3000 }, "20261019");
    assert.equal(rows.find(row => row.label === "구조상 목표").value, "3,000원");
    assert.equal(rows.find(row => row.label === "현재 점수 반영").value, "없음 · 종료된 근거");
  }
  assert.ok(!evidenceLifecycle({ ...flag, target: null }, "20261019").some(row => row.label === "구조상 목표"));
});
test("wrong first break and pre-recognition crossing are not labelled pattern confirmation", () => {
  const wrong = evidenceLifecycle({ ...w, kind: "bull_pennant", phase: "failed", direction: -1,
    breakoutDate: "20261001", failureLevel: 10500, target: 9500 }, "20261019");
  assert.ok(wrong.some(row => row.label === "종료 사유"));
  assert.ok(!wrong.some(row => ["종가 돌파 확인", "구조 실패 조건", "구조상 목표"].includes(row.label)));
  const early = evidenceLifecycle({ ...w, breakoutDate: "20260925", phase: "reached", target: 11000 }, "20261019");
  assert.ok(early.some(row => row.label === "인식 전 경계 통과"));
  assert.match(evidenceState({ ...w, breakoutDate: "20260925", phase: "confirmed" }), /돌파 후 인식/);
  const expired = evidenceLifecycle({ ...w, phase: "expired" }, "20261019");
  assert.match(expired.find(row => row.label === "만료 기준").value, /인식일·돌파일 중 늦은 날부터 20거래일/);
});
const chartFor = closes => ({ candles: closes.map((close, i) => ({ date: `202609${String(i + 1).padStart(2, "0")}`, close })) });
test("MACD and BBW export preserve warmup, price units, retained seed and cutoff", () => {
  const candles = Array.from({length:50}, (_,i) => ({date: new Date(Date.UTC(2026,7,1+i)).toISOString().slice(0,10).replaceAll('-',''),close:100+i}));
  const dates = candles.map(b=>b.date), columns = indicatorSearchColumns({candles},dates,dates.at(-1));
  assert.equal(columns.macd[24],null); assert.equal(columns.macd[25],7);
  assert.equal(columns.macd_histogram[32],null); assert.equal(columns.macd_histogram[33],0);
  assert.equal(columns.bbw20[18],null);
  assert.ok(Math.abs(columns.bbw20[19] - 4*Math.sqrt(399/12)/109.5*100) < .005);
  assert.deepEqual(indicatorSearchColumns({indicator_history:candles.slice(0,40),candles:candles.slice(40)},dates.slice(40),dates.at(-1)).macd,columns.macd.slice(40));
  const limited = indicatorSearchColumns({candles},dates,dates.at(-2));
  for(const column of Object.values(limited)) assert.equal(column.at(-1),null);
  const gap = candles.map((bar,i)=>i===35?{...bar,close:null}:bar);
  assert.ok(indicatorSearchColumns({candles:gap},dates,dates.at(-1)).macd.slice(35).every(v=>v===null));
});
test("MACD signed values and BBW dated search reject missing columns and retain selected date", () => {
  const chart=chartFor([100,101,99]), dates=chart.candles.map(b=>b.date);
  for(const [field,values,operator,threshold] of [["macd",[-2,3,4],"<",0],["macd_histogram",[-2,3,-1],">",0],["bbw20",[8,12,9],"<=",10]]) {
    const history={dates,columns:{[field]:values}},rule={field,operator,value:threshold,recentDays:3,version:2};
    assert.equal(metricField(metricParameters(field)),field);
    assert.equal(evaluateHistory(history,rule).included,true);
    assert.equal(evaluateHistory({dates,columns:{}},rule).included,false);
    const params=new URLSearchParams({rule:numericRuleToken(rule)});
    const item=buildSearchChartEvidence(chart,{source:{}},{status:"ok",asOf:dates.at(-1),matches:[]},DEFAULT_PATTERN_OPTIONS,params,{history,selectedDates:{[`metric:${numericRuleToken(rule)}`]:dates[0]}}).items[0];
    assert.ok(item.selectedDate); assert.equal(item.overlay.paths.length,0); assert.equal(item.overlay.marks.length,0);
  }
  const history={dates,columns:{macd_histogram:[-2,3,4]}};
  const event={kind:"numeric",field:"macd_histogram",operator:">",value:0,transition:"enter",window:3};
  assert.equal(parseEventRule(eventRuleToken(event)).field,"macd_histogram");
  assert.deepEqual(evaluateEventHistory(history,event).matches.map(m=>m.date),[dates[1]]);
});
test("small nonzero MACD values keep their sign and token metadata is not a field", () => {
  const candles=Array.from({length:40},(_,i)=>({date:String(20260101+i),close:100+i*.0001}));
  const values=indicatorSearchColumns({candles},candles.map(b=>b.date),candles.at(-1).date);
  assert.ok(values.macd.at(-1)>0 && values.macd.at(-1)<.005);
  assert.notEqual(indicatorValueLabel(values.macd.at(-1)),"0");
  assert.equal(searchIndicatorField("gap20:>:0:quick:macd"),undefined);
  assert.equal(searchIndicatorField("event:3:numeric:20:macd_histogram:>:0::enter"),"macd_histogram");
});
test("exported RSI uses chart Wilder seed and completed-day/null semantics", () => {
  const closes = [44.34,44.09,44.15,43.61,44.33,44.83,45.10,45.42,45.84,46.08,45.89,46.03,45.61,46.28,46.28,46.00];
  const chart = chartFor(closes), dates = chart.candles.map(b => b.date);
  const column = rsiSearchColumn(chart, dates, "20260916");
  assert.equal(column[13], null); assert.equal(column[14], 70.46); assert.equal(column[15], 66.25);
  assert.equal(rsiSearchColumn(chart, dates, "20260915")[15], null);
  assert.ok(rsiSearchColumn(chart, dates, null).every(v => v === null));
  for (const [values, expected] of [[Array(16).fill(50), 50], [Array.from({length:16},(_,i)=>100+i),100], [Array.from({length:16},(_,i)=>100-i),0]]) {
    const c = chartFor(values);
    assert.equal(rsiSearchColumn(c,c.candles.map(b=>b.date),"20260916")[15],expected);
  }
  const gap = chartFor([...closes, null, ...closes]);
  assert.ok(rsiSearchColumn(gap, gap.candles.map(b=>b.date), "20261031").slice(16,31).every(v=>v===null));
});
test("RSI threshold search carries dated values and help without using the price axis", () => {
  const chart = chartFor([100, 101, 99]);
  const history = { dates: chart.candles.map(b=>b.date), columns: { rsi14: [29, 45, 55] } };
  const rule = { field:"rsi14",operator:"<",value:30,recentDays:3,version:2 };
  assert.equal(evaluateHistory(history,rule).included,true);
  assert.equal(evaluateHistory(history,{...rule,requireCurrent:true}).included,false);
  assert.equal(evaluateHistory({...history,columns:{rsi14:[null,null,null]}},rule).included,false);
  assert.equal(metricField(metricParameters("rsi14")),"rsi14");
  const params = new URLSearchParams(); params.append("rule", numericRuleToken(rule));
  const item = buildSearchChartEvidence(chart, { source: {} }, { status:"ok", asOf:"20260903", matches:[] }, DEFAULT_PATTERN_OPTIONS, params, { history }).items[0];
  assert.equal(item.selectedDate, "20260901");
  assert.equal(item.observations[0].value, "29");
  assert.match(item.help, /상승폭과 하락폭/);
  assert.equal(item.overlay.paths.length, 0);
  assert.equal(item.overlay.marks.length, 0);
  assert.notEqual(item.group, "scores");
  assert.equal(evaluateHistory({ dates:history.dates, columns:{} },rule).included,false);
  const event = { kind:"numeric", field:"rsi14", operator:">=", value:30, transition:"enter", window:3 };
  assert.equal(parseEventRule(eventRuleToken(event)).field,"rsi14");
  assert.equal(evaluateEventHistory(history,event).matches[0].date,"20260902");
});
