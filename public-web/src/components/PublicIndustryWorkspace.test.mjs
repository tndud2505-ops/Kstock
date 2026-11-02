import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const requirePublic = createRequire(new URL("../../package.json", import.meta.url));
const ts = requirePublic("typescript");
// Load the actual pure exports without mounting React or loading stylesheet imports.
const source = readFileSync(new URL("./PublicIndustryWorkspace.tsx", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2020 } });
const exported = {};
new Function("exports", "require", outputText)(exported, () => ({}));
const { buildPublicIndustryComparisonSeries, publicIndustryComparisonPath } = exported;

test("the comparison plots absolute returns, preserving each missing horizon and the fixed candidate baseline", () => {
  const industry = {
    industry: "비교 산업", industryReturn12m: null, industryReturn6m: 12.3, industryReturn3m: 4.5, industryReturn1m: -2.8, industryReturn5d: 0,
    baselineReturn12m: null, baselineReturn6m: -7.5, baselineReturn3m: 1.1, baselineReturn1m: -9.6, baselineReturn5d: -1,
    excessReturn6m: 19.8, excessReturn1m: 6.8,
  };
  const stock = { name: "비교 종목", code: "000001", return_12m_pct: null, return_6m_pct: 25.4, return_3m_pct: NaN, return_1m_pct: 11, return_5d_pct: 0,
    industry_excess_return_6m_pct: 13.1, industry_excess_return_1m_pct: 13.8 };
  const originalIndustry = structuredClone(industry), originalStock = structuredClone(stock);
  const selected = buildPublicIndustryComparisonSeries(industry, stock);
  assert.deepEqual(selected.map(line => line.values), [[null, 25.4, null, 11, 0], [null, 12.3, 4.5, -2.8, 0], [null, -7.5, 1.1, -9.6, -1]]);
  assert.deepEqual(selected.filter(line => line.key !== "stock"), buildPublicIndustryComparisonSeries(industry));
  assert.deepEqual(industry, originalIndustry);
  assert.deepEqual(stock, originalStock);
  const replacement = buildPublicIndustryComparisonSeries(industry, { ...stock, code: "000002", name: "다른 종목", return_1m_pct: -3 });
  assert.equal(replacement.filter(line => line.key === "stock").length, 1);
  assert.equal(replacement[0].values[3], -3);
});

test("missing points break a line and an observed zero remains a plotted point", () => {
  const path = publicIndustryComparisonPath([null, 5, null, 0, -1], i => i * 10, value => value * 2);
  assert.equal(path, "M10.00,10.00 M30.00,0.00 L40.00,-2.00");
  assert.equal(publicIndustryComparisonPath([null, null, null, null, null], i => i, value => value), "");
});
