import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
const require = createRequire(import.meta.url);
const ts = require("typescript");
const React = require("react");
const { renderToStaticMarkup } = require("react-dom/server");
const source = readFileSync(new URL("../../ui-shared/components/StockChartSeries.tsx", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022 } });
const module = { exports: {} };
new Function("require", "module", "exports", compiled.outputText)((id) => id.endsWith(".css") ? {} : require(id), module, module.exports);
const { CHART_TYPES, hollowStyle, seriesPath, StockChartSeries, isChartType } = module.exports;
assert.equal(new Set(CHART_TYPES.map((item) => item.id)).size, CHART_TYPES.length);
assert.equal(isChartType("renko"), false);
assert.equal(isChartType("volumeFootprint"), false);
assert.deepEqual(hollowStyle({ open: 100, close: 110, previousClose: 105 }), { hollow: true, up: true });
assert.deepEqual(hollowStyle({ open: 115, close: 110, previousClose: 105 }), { hollow: false, up: true });
assert.deepEqual(hollowStyle({ open: 100, close: 110, previousClose: 120 }), { hollow: true, up: false });
assert.deepEqual(hollowStyle({ open: 115, close: 110, previousClose: 120 }), { hollow: false, up: false });
const bars = [
  { date: "20260901", x: 20, open: 100, high: 120, low: 90, close: 110, previousClose: 105, openY: 60, highY: 20, lowY: 80, closeY: 40 },
  { date: "20260902", x: 70, open: 115, high: 125, low: 95, close: 100, previousClose: 110, openY: 30, highY: 10, lowY: 70, closeY: 60 },
];
const before = JSON.stringify(bars);
assert.equal(seriesPath(bars, "closeY", true), "M 20.00 40.00 H 70.00 V 60.00");
const render = (type, extra = {}) => renderToStaticMarkup(React.createElement("svg", null, React.createElement(StockChartSeries, { bars, type, bodyWidth: 8, top: 0, bottom: 100, left: 0, right: 100, id: "fixture", baselinePercent: 50, showRangeLabels: true, ...extra })));
for (const { id } of CHART_TYPES) {
  const markup = render(id);
  assert.ok(markup.includes(`data-chart-type="${id}"`), id);
  assert.ok(!/NaN|Infinity|undefined/.test(markup), id);
  assert.equal(render(id, { bars: [] }), "<svg></svg>");
}
assert.match(render("bars"), /M 20 20 V 80 M 16 60 H 20 M 20 40 H 24/);
assert.match(render("hollow"), /fill="var\(--surface, white\)"/);
assert.match(render("hlc"), /M 20\.00 20\.00 L 70\.00 10\.00 L 70 60 L 20 40 Z/);
assert.match(render("baseline"), /y="0" width="100" height="50"/);
assert.match(render("baseline", { baselinePercent: 100 }), /height="100"/);
assert.match(render("baseline", { baselinePercent: 0 }), /height="0"/);
assert.match(render("columns"), /x="16" y="40" width="8" height="60"/);
assert.match(render("highLow"), /x="16" y="20" width="8" height="60"/);
assert.match(render("highLow", { bars: [{ ...bars[0], open: null }] }), /x="16" y="20" width="8" height="60"/);
assert.doesNotMatch(render("candles", { bars: [{ ...bars[0], high: 80 }] }), /x="16"/);
assert.doesNotMatch(render("hlc", { bars: [{ ...bars[0], high: null }] }), /class="series-line"/);
assert.match(render("highLow", { bars: [bars[0], { ...bars[1], x: 62 }] }), /series-range-label/);
assert.doesNotMatch(render("highLow", { showRangeLabels: false }), /series-range-label/);
assert.match(render("candles"), /var\(--chart-up-color/);
assert.equal(JSON.stringify(bars), before, "Display types must not mutate source prices.");
console.log(`PASS: ${CHART_TYPES.length} display types, hollow directions, step/area/bar geometry, baseline bounds, source immutability (${fileURLToPath(import.meta.url)})`);
