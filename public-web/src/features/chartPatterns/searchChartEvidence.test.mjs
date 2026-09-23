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
  assert.equal(build({candles: candles.slice(-10)}, facts, analysis, options, params).items[0].overlay, null);
  assert.equal(build({candles}, {...facts, source: {...facts.source, current_price: 120}}, analysis, options, params).items[0].overlay, null);
  assert.equal(build({candles}, facts, {...analysis, asOf: "20260919"}, options, params).items[0].overlay, null);
  assert.equal(build({candles}, facts, analysis, options, new URLSearchParams("rule=rebound20:>:19")).items[0].overlay, null);
});
test("ambiguous crossing and score pictures are deferred, not recast as price patterns", () => {
  const result = build({candles}, facts, analysis, options, new URLSearchParams("rule=total_score:>=:60&compare=ma5:cross_up:ma20:10"));
  assert.equal(result.items.length, 0);
  assert.equal(result.deferred.length, 2);
});
