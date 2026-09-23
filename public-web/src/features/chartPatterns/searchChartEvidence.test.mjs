import test from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
const here = dirname(fileURLToPath(import.meta.url));
const compiled = buildSync({ entryPoints: [resolve(here, "searchChartEvidence.ts")], bundle: true, write: false, platform: "node", format: "esm" });
const { buildSearchChartEvidence: build } = await import(`data:text/javascript;base64,${Buffer.from(compiled.outputFiles[0].text).toString("base64")}`);
const candles = Array.from({length: 20}, (_, i) => ({ date: `202609${String(i + 1).padStart(2, "0")}`, close: 100 + i, open: 100+i, high: 102+i, low: 99+i, volume: 100, ma20: 100, ma60: 90 }));
const facts = { status: "ok", setups: [], source: { current_price: 119, ma20: 100, ma60: 90, rebound20: 19, pullback20: 0, gap20: 19, box_upper: 125, box_lower: 80 } };
const analysis = { status: "ok", asOf: "20260920", matches: [] };
const options = { kind: "", facts: [], setups: [], lookback: 120, recent: 10, stage: "active", volume: false };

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
  assert.match(result.items[1].explanation, /준비 중/);
  const missing = build({candles}, facts, analysis, options, new URLSearchParams("rule=total_score:>=:60"), { values: { total_score: 65 }, scannerValues: { total_score: null } });
  assert.equal(missing.items[0].overlay, null);
  assert.equal(missing.items[0].explanation, "검색 당시 미관측");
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
