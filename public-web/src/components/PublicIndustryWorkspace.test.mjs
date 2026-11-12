import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const requirePublic = createRequire(new URL("../../package.json", import.meta.url));
const ts = requirePublic("typescript");
// Load the actual pure exports without mounting React or loading stylesheet imports.
function load(relativePath, dependencies = {}) {
  const source = readFileSync(new URL(relativePath, import.meta.url), "utf8");
  const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2020 } });
  const exported = {};
  new Function("exports", "require", "window", outputText)(exported, name => dependencies[name] || {}, dependencies.window);
  return exported;
}
const stockIndustryPerformance = load("../../../ui-shared/components/StockIndustryPerformance.tsx", {
  "../utils/publicMetricHelp": load("../../../ui-shared/utils/publicMetricHelp.ts"),
});
const { buildPublicIndustryComparisonSeries, publicIndustryComparisonPath, defaultPublicIndustrySeries, publicIndustryRelativeReference, readPublicIndustryControls, comparePublicIndustryCandidates, publicIndustryTabIndex } = load("./PublicIndustryWorkspace.tsx", {
  "@shared/components/StockIndustryPerformance": stockIndustryPerformance,
});
const { parseCompanyFundamentalsSnapshot, fetchCompanyFundamentals } = load("../api/companyFundamentals.ts");
const { formatCompanyMeasurement, formatCompanyMarketCap, formatCompanyPer, getCompanyFacts } = load("./CompanyFacts.tsx");
const { parseCompanyFinancialsSnapshot, fetchCompanyFinancials } = load("../api/companyFinancials.ts");
const { formatCompanyFinancialAmount, getCompanyFinancialValues } = load("./companyFinancialValues.ts", {
  "./CompanyFacts": { formatCompanyMarketCap, formatCompanyMeasurement },
});

const financialSnapshot = () => ({ schema_version: 1, source: "opendart_fnlttMultiAcnt", updated_at: "2026-11-06T09:00:00+09:00", stocks: {
  "000001": { code: "000001", name: "기업", status: "observed", bsns_year: 2026, reprt_code: "11014", period_label: "2026년 3분기",
    fs_div: "CFS", period_end: "2026-09-30", cumulative_income: true, rcept_no: "20261106000001",
    revenue_krw: 3e12, operating_income_krw: -3e11, net_income_krw: 0, total_assets_krw: 8e12, total_liabilities_krw: 3e12, total_equity_krw: 5e12 },
} });

test("financial periods, signed money and derived ratios share denominator guards", () => {
  const source = parseCompanyFinancialsSnapshot(financialSnapshot());
  assert.equal(formatCompanyFinancialAmount(-3e11), "-3,000억 원");
  assert.deepEqual(getCompanyFinancialValues("000001", source), {
    period: "2026년 3분기 · 연결", revenue: "3조 원", operatingIncome: "-3,000억 원", netIncome: "0억 원", debtRatio: "60%", operatingMargin: "-10%",
  });
  const row = source.stocks["000001"];
  row.total_equity_krw = 0;
  row.revenue_krw = -1;
  row.fs_div = "OFS";
  assert.equal(getCompanyFinancialValues("000001", source).debtRatio, "미관측");
  assert.equal(getCompanyFinancialValues("000001", source).operatingMargin, "미관측");
  assert.equal(getCompanyFinancialValues("000001", source).period, "2026년 3분기 · 별도");
  row.total_equity_krw = -1;
  assert.equal(getCompanyFinancialValues("000001", source).debtRatio, "미관측");
  row.code = "000002";
  assert.ok(Object.values(getCompanyFinancialValues("000001", source)).every(value => value === "미관측"));
});

test("financial parser rejects identities and provenance, nulls missing values and strips private fields", () => {
  const input = financialSnapshot();
  input.stocks["000002"] = { ...input.stocks["000001"], code: "000003" };
  input.stocks["000004"] = { ...input.stocks["000001"], code: "000004", fs_div: "unknown" };
  input.stocks["000005"] = { ...input.stocks["000001"], code: "000005", status: "unavailable" };
  input.stocks["000001"].net_income_krw = "-";
  input.stocks["000001"].secret = "private";
  const parsed = parseCompanyFinancialsSnapshot(input);
  assert.deepEqual(Object.keys(parsed.stocks), ["000001", "000005"]);
  assert.equal(parsed.stocks["000001"].net_income_krw, null);
  assert.equal(parsed.stocks["000005"].revenue_krw, null);
  assert.equal(parsed.stocks["000005"].period_label, null);
  assert.equal(parsed.stocks["000001"].secret, undefined);
  assert.equal(parseCompanyFinancialsSnapshot({ ...input, source: "other" }), null);
});

test("financial fetch is optional and uses only the public static file", async t => {
  const calls = [];
  t.mock.method(globalThis, "fetch", async url => { calls.push(url); return { ok: true, json: async () => financialSnapshot() }; });
  assert.equal((await fetchCompanyFinancials()).stocks["000001"].status, "observed");
  assert.deepEqual(calls, ["/data/company-financials.json"]);
  globalThis.fetch = async () => ({ ok: false, status: 404 });
  assert.equal(await fetchCompanyFinancials(), null);
  globalThis.fetch = async () => ({ ok: true, json: async () => ({}) });
  assert.equal(await fetchCompanyFinancials(), null);
  globalThis.fetch = async () => { throw new Error("offline"); };
  assert.equal(await fetchCompanyFinancials(), null);
});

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

test("both comparison panels subtract the original observations before rounding for display", () => {
  const row = { industryReturn6m: -30.8, baselineReturn6m: -29.5 };
  const observations = { avg_return_6m_pct: -30.83, baseline_return_6m_pct: -29.46 };
  const stock = { code: "005930", name: "기업", return_6m_pct: -23.39, industry_excess_return_6m_pct: 7.44 };
  const projected = buildPublicIndustryComparisonSeries(row, stock, "relative", "industry", observations);
  assert.equal(projected[0].values[1], 7.44);
  assert.equal(projected[1].values[1], 0);
  assert.ok(Math.abs(projected[2].values[1] - 1.37) < 1e-10);
  const missing = buildPublicIndustryComparisonSeries(row, stock, "relative", "industry", { ...observations, avg_return_6m_pct: null });
  assert.deepEqual(missing.map(line => line.values[1]), [null, null, null]);
});

test("relative mode uses the published stock difference and needs an observed industry reference", () => {
  const row = { industry: "산업", industryReturn12m: null, industryReturn6m: 5, industryReturn3m: 0, industryReturn1m: -2, industryReturn5d: 1,
    baselineReturn12m: 10, baselineReturn6m: 1, baselineReturn3m: 0, baselineReturn1m: -3, baselineReturn5d: null };
  const stock = { code: "000001", name: "기업", return_12m_pct: 20, return_6m_pct: 7, return_3m_pct: 0, return_1m_pct: null, return_5d_pct: 3,
    industry_excess_return_12m_pct: null, industry_excess_return_6m_pct: 2, industry_excess_return_3m_pct: 0, industry_excess_return_1m_pct: null, industry_excess_return_5d_pct: 2 };
  assert.deepEqual(buildPublicIndustryComparisonSeries(row, stock, "relative").map(line => line.values), [
    [null, 2, 0, null, 2], [null, 0, 0, 0, 0], [null, -4, 0, -1, null],
  ]);
  assert.deepEqual(defaultPublicIndustrySeries(false), { stock: false, industry: true, baseline: true });
  assert.deepEqual(defaultPublicIndustrySeries(true), { stock: true, industry: true, baseline: false });
});

test("without a visible stock, relative mode keeps the candidate average at zero so the industry line keeps the state's sign", () => {
  // A turnaround industry: behind all candidates over 1 year, ahead over 3 months.
  const row = { industry: "소프트웨어", industryReturn12m: 4, industryReturn6m: 6, industryReturn3m: 5, industryReturn1m: 1, industryReturn5d: null,
    baselineReturn12m: 15, baselineReturn6m: 6, baselineReturn3m: 2, baselineReturn1m: 1.5, baselineReturn5d: 0.4,
    excessReturn12m: -11, excessReturn3m: 3 };
  assert.deepEqual(buildPublicIndustryComparisonSeries(row, null, "relative", "baseline").map(line => line.values), [
    [-11, 0, 3, -0.5, null], [0, 0, 0, 0, 0],
  ]);
  assert.equal(publicIndustryRelativeReference(false, defaultPublicIndustrySeries(false)), "baseline");
  assert.equal(publicIndustryRelativeReference(true, { stock: false, industry: true, baseline: true }), "baseline");
  assert.equal(publicIndustryRelativeReference(true, defaultPublicIndustrySeries(true)), "industry");
});

test("legacy sort URLs resolve to an observed column and missing values stay last in either direction", () => {
  for (const legacy of ["?stock_sort=judgment", "?stock_sort=relative"]) {
    assert.equal(readPublicIndustryControls(legacy).sort, "industry_excess_return_1m_pct");
  }
  assert.equal(readPublicIndustryControls("").sort, "return_1m_pct");
  assert.equal(readPublicIndustryControls("?stock_sort=unknown").sort, "return_1m_pct");
  assert.equal(readPublicIndustryControls("?stock_sort=return_6m_pct&stock_dir=asc").sort, "return_6m_pct");
  const controls = readPublicIndustryControls("?stock_sort=industry_excess_return_6m_pct&stock_dir=asc&stock_q=005930");
  assert.equal(controls.sort, "industry_excess_return_6m_pct");
  assert.equal(controls.direction, "asc");
  assert.equal(controls.search, "005930");
  const rows = [{ code: "000001", name: "가", industry_excess_return_6m_pct: null }, { code: "000002", name: "나", industry_excess_return_6m_pct: 0 },
    { code: "000003", name: "다", industry_excess_return_6m_pct: -2 }, { code: "000004", name: "라", industry_excess_return_6m_pct: 3 }];
  const ordered = direction => [...rows].sort((a, b) => comparePublicIndustryCandidates(a, b, controls.sort, direction)).map(row => row.code);
  assert.deepEqual(ordered("asc"), ["000003", "000002", "000004", "000001"]);
  assert.deepEqual(ordered("desc"), ["000004", "000002", "000003", "000001"]);
  assert.equal(readPublicIndustryControls("?stock_sort=name").direction, "asc");
});

test("tabs support wraparound, Home and End keyboard navigation", () => {
  assert.equal(publicIndustryTabIndex(0, "ArrowLeft"), 1);
  assert.equal(publicIndustryTabIndex(1, "ArrowRight"), 0);
  assert.equal(publicIndustryTabIndex(1, "Home"), 0);
  assert.equal(publicIndustryTabIndex(0, "End"), 1);
  assert.equal(publicIndustryTabIndex(1, "Tab"), 1);
});

const snapshot = () => ({ schema_version: 1, source: "kiwoom_rest_ka10001", updated_at: "2026-11-03T08:00:00+09:00", stocks: {
  "000001": { code: "000001", name: "기업", market_cap_krw: 3.25e12, per: -4.2, pbr: 0, roe: null, collected_at: "2026-11-03T07:59:00+09:00", status: "observed" },
} });

test("fundamentals validate public source and exact code identity while retaining negatives, zero and missing", () => {
  const input = snapshot();
  input.stocks["000002"] = { ...input.stocks["000001"], code: "000003" };
  input.stocks["A000001"] = { ...input.stocks["000001"], code: "A000001" };
  input.stocks["000004"] = { ...input.stocks["000001"], code: "000004", status: "stale", per: "12", pbr: Infinity, roe: -8, collected_at: "bad-date" };
  input.stocks["000005"] = { ...input.stocks["000001"], code: "000005", status: "unavailable" };
  const parsed = parseCompanyFundamentalsSnapshot(input);
  assert.deepEqual(Object.keys(parsed.stocks), ["000001", "000004", "000005"]);
  assert.equal(parsed.stocks["000001"].per, -4.2);
  assert.equal(parsed.stocks["000001"].pbr, 0);
  assert.equal(parsed.stocks["000001"].roe, null);
  assert.equal(parsed.stocks["000004"].status, "stale");
  assert.equal(parsed.stocks["000004"].per, null);
  assert.equal(parsed.stocks["000004"].pbr, null);
  assert.equal(parsed.stocks["000004"].roe, -8);
  assert.equal(parsed.stocks["000004"].collected_at, null);
  assert.equal(parsed.stocks["000005"].market_cap_krw, null);
  assert.equal(parseCompanyFundamentalsSnapshot({ ...input, source: "other" }), null);
  assert.equal(parseCompanyFundamentalsSnapshot({ ...input, schema_version: 2 }), null);
  assert.equal(parseCompanyFundamentalsSnapshot({ ...input, updated_at: null }), null);
});

test("fundamentals fetch only the optional public file and never substitute a missing response", async t => {
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url, options) => { calls.push([url, options]); return { ok: true, json: async () => snapshot() }; });
  assert.equal((await fetchCompanyFundamentals()).stocks["000001"].code, "000001");
  assert.equal(calls[0][0], "/data/company-fundamentals.json");
  globalThis.fetch = async url => { calls.push([url]); return { ok: false }; };
  assert.equal(await fetchCompanyFundamentals(), null);
  globalThis.fetch = async () => { throw new Error("offline"); };
  assert.equal(await fetchCompanyFundamentals(), null);
  assert.equal(calls.length, 2);
});

test("company units do not invent zero or financial periods", () => {
  assert.equal(formatCompanyMarketCap(3.25e12), "3.25조 원");
  assert.equal(formatCompanyMarketCap(450e8), "450억 원");
  assert.equal(formatCompanyMarketCap(null), "미관측");
  assert.equal(formatCompanyMeasurement(-4.2, "배"), "-4.2배");
  assert.equal(formatCompanyMeasurement(0, "%"), "0%");
  assert.equal(formatCompanyMeasurement(NaN, "%"), "미관측");
  assert.equal(formatCompanyMeasurement(undefined, "배"), "미관측");
  assert.equal(formatCompanyMeasurement(-0.001, "%"), "−<0.01%");
  // A blank PER with negative ROE is a loss, not a missing observation.
  assert.equal(formatCompanyPer(null, -38.9), "적자");
  assert.equal(formatCompanyPer(null, 6.2), "미관측");
  assert.equal(formatCompanyPer(12.5, -3), "12.5배");
  const source = parseCompanyFundamentalsSnapshot(snapshot());
  assert.deepEqual(getCompanyFacts("000001", source).facts.map(fact => fact.value), ["3.25조 원", "-4.2배", "0배", "미관측"]);
  assert.ok(getCompanyFacts("000002", source).facts.every(fact => fact.value === "미관측"));
  source.stocks["000001"].code = "000002";
  assert.ok(getCompanyFacts("000001", source).facts.every(fact => fact.value === "미관측"));
  assert.equal(getCompanyFacts("000001", source).collectedAt, null);
});

// Exercise the component's actual handlers with a small hook/JSX adapter.
// This covers state wiring; rendered layout and focus are verified by the site harness.
const graphPreferencesKey = "kstock-public-industry-graph-preferences";
function memoryStorage(initialValue = null) {
  const values = new Map(initialValue === null ? [] : [[graphPreferencesKey, initialValue]]);
  return { values, getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, value) };
}

function workspaceHarness({ stocks = [
  { code: "000001", name: "가 기업", return_1m_pct: 3, industry_excess_return_1m_pct: 1 },
  { code: "000002", name: "나 기업", return_1m_pct: 8, industry_excess_return_1m_pct: 2 },
], unclassified = false, search = "", storage = memoryStorage(), session = memoryStorage() } = {}) {
  const state = [];
  let cursor = 0, dirty = false, pendingEffects = [], selectedIndustry = "example";
  const listeners = new Map();
  const jsx = (type, props, key) => ({ type, props, key });
  const row = { groupKey: "example", industry: "산업", trendLabel: "상승 추세", trendTone: "positive", samples: stocks };
  const browser = { localStorage: storage, sessionStorage: session, location: new URL(`https://example.test/industry${search}`), history: { state: null,
    replaceState(_state, _title, href) { browser.location = new URL(href, browser.location); },
  }, addEventListener: (name, fn) => listeners.set(name, fn), removeEventListener: name => listeners.delete(name) };
  function useEffect(effect, deps) {
    const index = cursor++, previous = state[index];
    if (!previous || !deps || deps.some((value, i) => !Object.is(value, previous.deps[i]))) {
      pendingEffects.push(() => { previous?.cleanup?.(); state[index] = { deps, cleanup: effect() }; });
    }
  }
  const dependencies = {
    window: browser,
    react: {
      useState(initial) { const index = cursor++; if (!(index in state)) state[index] = typeof initial === "function" ? initial() : initial; return [state[index], value => { const next = typeof value === "function" ? value(state[index]) : value; if (!Object.is(state[index], next)) { state[index] = next; dirty = true; } }]; },
      useMemo: fn => fn(), useRef(initial) { const index = cursor++; return state[index] ||= { current: initial }; },
      useId: () => "test-industry", useEffect, useLayoutEffect: useEffect,
    },
    "react/jsx-runtime": { jsx, jsxs: jsx },
    "@shared/adapters/publicReadModels": load("../../../ui-shared/adapters/publicReadModels.ts"),
    "@shared/utils/longTermIndustryStates": { LONG_TERM_INDUSTRY_STATE_ORDER: ["상승 추세"] },
    "@shared/utils/formatters": { formatNumber: value => String(value) },
    "@shared/components/StockIndustryPerformance": stockIndustryPerformance,
    "@shared/components/LongTermIndustryExplorer": { buildIndustryRows: board => [row, { ...row, groupKey: "other", industry: "다른 산업" }].map(industry => ({ ...industry, samples: board.candidates })), normalizeIndustryGroupKey: value => value },
    "@shared/components/LongTermStockWorkspace": { candidateMatchesSearch: (candidate, query) => !query || `${candidate.name} ${candidate.code}`.toLowerCase().includes(query), isUnclassifiedIndustrySelection: () => unclassified, normalizeCandidateSearch: value => value.trim().toLowerCase() },
    "./IndustryCompanyDetails": load("./IndustryCompanyDetails.tsx", { "react/jsx-runtime": { jsx, jsxs: jsx } }),
  };
  const { PublicIndustryWorkspace } = load("./PublicIndustryWorkspace.tsx", dependencies);
  function render(options = {}) {
    if (options.industry !== undefined) selectedIndustry = options.industry;
    if (options.search !== undefined) browser.location = new URL(`https://example.test/industry${options.search}`);
    if (options.stocks !== undefined) stocks = options.stocks;
    let tree, passes = 0;
    do {
      assert.ok(passes++ < 10, "workspace effects should settle");
      cursor = 0; dirty = false; pendingEffects = [];
      tree = PublicIndustryWorkspace({ board: { candidates: stocks, sectors: [{ group_key: "example", return_1m_pct: 5 }] }, taxonomy: {}, selectedIndustry,
        onSelectIndustry(industry) { selectedIndustry = industry; browser.location = new URL(`/longterm/${industry || ""}${browser.location.search}`, browser.location); dirty = true; },
        candidateHrefBuilder: stock => `/stocks/${stock.code}` });
      pendingEffects.forEach(effect => effect());
    } while (dirty);
    const nodes = [];
    function visit(node) { if (Array.isArray(node)) return node.forEach(visit); if (!node || typeof node !== "object") return; nodes.push(node); visit(node.props?.children); }
    visit(tree);
    return { nodes, url: browser.location, one: predicate => { const found = nodes.find(predicate); assert.ok(found, "expected component element"); return found; } };
  }
  render.remount = options => {
    state.forEach(value => value?.cleanup?.());
    state.length = 0;
    return render(options);
  };
  render.popstate = search => {
    browser.location = new URL(`https://example.test/industry${search}`);
    listeners.get("popstate")?.();
    return render();
  };
  return render;
}

test("stock entry URLs override remembered and filtered first rows, then follow manual choices and detail returns", () => {
  const session = memoryStorage();
  session.setItem("kstock-public-industry-selection", JSON.stringify({ industry: "example", code: "000001" }));
  const render = workspaceHarness({ session, search: "?stock=005930&stock_q=다른&stock_sort=return_6m_pct&stock_dir=asc", stocks: [
    { code: "000001", name: "다른 기업", return_1m_pct: 20 },
    { code: "005930", name: "삼성전자", return_1m_pct: 3 },
  ] });
  const chart = view => view.one(node => node.type?.name === "ReturnComparison");
  let view = render();
  assert.equal(chart(view).props.stock.code, "005930");
  assert.equal(view.url.searchParams.get("stock_q"), "다른");
  assert.deepEqual(view.nodes.filter(node => node.props?.className === "public-industry-stock-name").map(node => node.props.children), ["다른 기업"]);
  view.one(node => node.props?.role === "tab" && node.props.id.endsWith("-company")).props.onClick();
  view = render();
  assert.equal(view.one(node => node.type?.name === "IndustryCompanyDetails").props.stock.code, "005930");
  view.one(node => node.props?.className === "public-industry-stock-name" && node.props.children === "다른 기업").props.onClick();
  view = render();
  assert.equal(view.url.searchParams.get("stock"), "000001");
  assert.equal(view.url.searchParams.get("stock_q"), "다른");
  assert.equal(view.url.searchParams.get("stock_sort"), "return_6m_pct");
  assert.equal(view.url.searchParams.get("stock_dir"), "asc");
  view.one(node => node.props?.role === "tab" && node.props.id.endsWith("-returns")).props.onClick();
  view = render();
  assert.equal(chart(view).props.stock.code, "000001");
  view = render.remount();
  assert.equal(chart(view).props.stock.code, "000001", "returning from detail does not restore the old query's company");
  view.one(node => node.type?.name === "SelectionHead").props.onClear();
  view = render();
  assert.equal(chart(view).props.stock, null);
  assert.equal(view.url.searchParams.get("stock"), null);
  assert.equal(chart(render.remount()).props.stock, null);
});

test("unavailable or invalid requested stock identities never select a different company, including during data refresh", () => {
  const session = memoryStorage();
  session.setItem("kstock-public-industry-selection", JSON.stringify({ industry: "example", code: "000001" }));
  const stocks = [{ code: "000001", name: "기존 기업", return_1m_pct: 5 }];
  const render = workspaceHarness({ session, stocks, search: "?stock=005930" });
  const chart = view => view.one(node => node.type?.name === "ReturnComparison");
  let view = render();
  assert.equal(chart(view).props.stock, null);
  assert.equal(view.one(node => node.type?.name === "SelectionHead").props.unavailableCode, "005930");
  assert.equal(view.nodes.filter(node => node.props?.className === "public-industry-stock-name" && node.props["aria-pressed"]).length, 0);
  view = render({ stocks: [...stocks, { code: "005930", name: "삼성전자", return_1m_pct: 1 }] });
  assert.equal(chart(view).props.stock.code, "005930");
  assert.equal(chart(render({ stocks })).props.stock, null);
  for (const code of ["", "bad", "000001%20"]) {
    view = render({ search: `?stock=${code}` });
    assert.equal(chart(view).props.stock, null);
  }
});

test("same-industry URL and history navigation honor each requested stock without resetting graph preferences", () => {
  const choices = { stock: true, industry: false, baseline: true };
  const render = workspaceHarness({ search: "?stock=000001", storage: memoryStorage(JSON.stringify({ choices, mode: "relative" })) });
  const chart = view => view.one(node => node.type?.name === "ReturnComparison");
  assert.equal(chart(render()).props.stock.code, "000001");
  let view = render({ search: "?stock=000002" });
  assert.equal(chart(view).props.stock.code, "000002");
  view = render.popstate("?stock=000001&stock_sort=return_6m_pct&stock_dir=asc");
  assert.equal(chart(view).props.stock.code, "000001");
  assert.equal(chart(view).props.mode, "absolute");
  assert.deepEqual(chart(view).props.choices, choices);
  view = render.popstate("?stock=000002");
  assert.equal(chart(view).props.stock.code, "000002");
  assert.equal(chart(view).props.mode, "relative");
  assert.deepEqual(chart(view).props.choices, choices);
});

test("industry clicks start ordinary selection and a return URL restores its requested stock", () => {
  const render = workspaceHarness({ search: "?stock=000001" });
  let view = render();
  view.one(node => node.type === "button" && node.props.children === "다른 산업").props.onClick();
  view = render();
  const chart = view.one(node => node.type?.name === "ReturnComparison");
  assert.equal(chart.props.row.groupKey, "other");
  assert.equal(chart.props.stock.code, "000002");
  assert.equal(view.url.searchParams.get("stock"), "000002");
  view = render({ industry: "example", search: "?stock=000001" });
  assert.equal(view.one(node => node.type?.name === "ReturnComparison").props.stock.code, "000001");
});

test("one selected row and the lower table persist through upper tabs, collapse and series changes", () => {
  const render = workspaceHarness();
  let view = render();
  const isChart = node => node.type?.name === "ReturnComparison";
  assert.equal(view.one(isChart).props.stock.code, "000002");
  assert.equal(view.nodes.filter(node => node.props?.role === "tab").length, 2);
  view.one(node => node.props?.className === "public-industry-stock-name" && node.props.children === "가 기업").props.onClick();
  view = render();
  const selectedCode = view.one(isChart).props.stock.code;
  assert.deepEqual(view.one(isChart).props.choices, defaultPublicIndustrySeries(true));
  view.one(isChart).props.onChoices({ stock: true, industry: false, baseline: true });
  view.one(isChart).props.onMode("relative");
  view = render();
  view.one(node => node.props?.className === "public-industry-stock-name" && node.props.children === "나 기업").props.onClick();
  view = render();
  assert.deepEqual(view.one(isChart).props.choices, { stock: true, industry: false, baseline: true });
  view.one(node => node.props?.className === "public-industry-stock-name" && node.props.children === "가 기업").props.onClick();
  view = render();
  for (const tab of ["company", "returns"]) {
    view.one(node => node.props?.role === "tab" && node.props.id.endsWith(`-${tab}`)).props.onClick();
    view = render();
    assert.equal(view.nodes.filter(node => node.type === "table").length, 1);
    assert.equal(view.nodes.filter(node => node.type === "tr" && node.props.className?.includes("is-selected")).length, 1);
    assert.equal(view.nodes.filter(node => node.props?.className === "public-industry-stock-name" && node.props["aria-pressed"]).length, 1);
    if (tab !== "returns") assert.equal(view.one(node => node.type?.name === "IndustryCompanyDetails").props.stock.code, selectedCode);
  }
  assert.equal(view.one(isChart).props.stock.code, selectedCode);
  assert.equal(view.one(isChart).props.mode, "relative");
  assert.deepEqual(view.one(isChart).props.choices, { stock: true, industry: false, baseline: true });
  const collapse = node => node.props?.className === "public-industry-collapse";
  view.one(collapse).props.onClick();
  view = render();
  assert.equal(view.one(collapse).props["aria-expanded"], false);
  assert.equal(view.one(node => node.props?.id === "test-industry-content").props.hidden, true);
  view.one(collapse).props.onClick();
  view = render();
  assert.equal(view.one(collapse).props["aria-expanded"], true);
  assert.equal(view.one(isChart).props.stock.code, selectedCode);
  assert.equal(view.one(isChart).props.mode, "relative");
  assert.deepEqual(view.one(isChart).props.choices, { stock: true, industry: false, baseline: true });
  view.one(node => node.type?.name === "SelectionHead").props.onClear();
  view = render();
  assert.equal(view.one(isChart).props.stock, null);
  assert.deepEqual(view.one(isChart).props.choices, { stock: true, industry: false, baseline: true });
  view.one(node => node.props?.role === "tab" && node.props.id.endsWith("-company")).props.onClick();
  view = render();
  assert.equal(view.nodes.filter(node => node.type?.name === "IndustryCompanyDetails").length, 0);
  assert.equal(view.nodes.filter(node => node.type === "table").length, 1);
  assert.ok(view.one(node => node.type === "p" && node.props.role === "status"));
  view.one(node => node.props?.className === "public-industry-stock-name" && node.props.children === "가 기업").props.onClick();
  view = render();
  assert.equal(view.one(node => node.type?.name === "IndustryCompanyDetails").props.stock.code, "000001");
  assert.equal(view.nodes.filter(node => node.type === "tr" && node.props.className?.includes("is-selected")).length, 1);
});

test("baseline-only and empty selections survive company context, industry navigation and remounts", () => {
  const storage = memoryStorage();
  const render = workspaceHarness({ storage });
  const isChart = node => node.type?.name === "ReturnComparison";
  let view = render();
  view.one(node => node.type?.name === "SelectionHead").props.onClear();
  view = render();
  assert.deepEqual(view.one(isChart).props.choices, defaultPublicIndustrySeries(false));
  assert.equal(storage.values.size, 0, "adaptive defaults are not saved as a user choice");
  const baselineOnly = { stock: false, industry: false, baseline: true };
  view.one(isChart).props.onChoices(baselineOnly);
  view.one(isChart).props.onMode("relative");
  view = render();
  view.one(node => node.props?.className === "public-industry-stock-name" && node.props.children === "가 기업").props.onClick();
  view = render();
  assert.deepEqual(view.one(isChart).props.choices, baselineOnly);
  view.one(node => node.type?.name === "SelectionHead").props.onClear();
  view = render();
  assert.deepEqual(view.one(isChart).props.choices, baselineOnly);
  view.one(node => node.props?.className === "public-industry-stock-name" && node.props.children === "나 기업").props.onClick();
  view = render({ industry: "other", search: "" });
  assert.equal(view.one(isChart).props.row.groupKey, "other");
  assert.deepEqual(view.one(isChart).props.choices, baselineOnly);
  assert.equal(view.one(isChart).props.mode, "relative");
  assert.ok(view.one(node => node.props?.className === "public-industry-sort" && node.props.children[0] === "1개월").props.children[1], "restored mode also restores the displayed sort column");
  view = render.remount({ search: "" });
  assert.deepEqual(view.one(isChart).props.choices, baselineOnly);
  assert.equal(view.one(isChart).props.mode, "relative");
  // A new workspace/module represents returning to the page or refreshing it.
  view = workspaceHarness({ storage, unclassified: true, stocks: [] })();
  assert.equal(view.one(isChart).props.stock, null);
  assert.deepEqual(view.one(isChart).props.choices, baselineOnly, "unavailable series do not replace the saved choice");
  assert.equal(storage.values.size, 1);
  assert.deepEqual(JSON.parse(storage.getItem(graphPreferencesKey)), { choices: baselineOnly, mode: "relative" });
  const empty = { stock: false, industry: false, baseline: false };
  view = render();
  view.one(isChart).props.onChoices(empty);
  render();
  view = render.remount({ search: "" });
  assert.deepEqual(view.one(isChart).props.choices, empty);
});

test("invalid or unavailable browser storage keeps adaptive defaults and usable in-memory preferences", () => {
  const denied = () => { throw new Error("storage denied"); };
  for (const storage of [memoryStorage("{bad json"), memoryStorage('{"choices":{"stock":true},"mode":"unknown"}'),
    { getItem: denied, setItem: denied }, { getItem: () => null, setItem: denied }]) {
    const render = workspaceHarness({ storage });
    const isChart = node => node.type?.name === "ReturnComparison";
    let view = render();
    assert.deepEqual(view.one(isChart).props.choices, defaultPublicIndustrySeries(true));
    assert.equal(view.one(isChart).props.mode, "absolute");
    view.one(node => node.type?.name === "SelectionHead").props.onClear();
    view = render();
    assert.deepEqual(view.one(isChart).props.choices, defaultPublicIndustrySeries(false));
    const choices = { stock: true, industry: false, baseline: true };
    view.one(isChart).props.onChoices(choices);
    view.one(isChart).props.onMode("relative");
    view = render({ industry: "other", search: "" });
    assert.deepEqual(view.one(isChart).props.choices, choices);
    assert.equal(view.one(isChart).props.mode, "relative");
  }
});

test("table and chart share absolute/relative mode, displayed sorting and selection even when collapsed", () => {
  const render = workspaceHarness({ stocks: [
    { code: "000001", name: "가 기업", group_key: "example", return_1m_pct: 20, industry_excess_return_1m_pct: -7 },
    { code: "000002", name: "나 기업", group_key: "example", return_1m_pct: 10, industry_excess_return_1m_pct: 99 },
    { code: "000003", name: "다 기업", group_key: "without-reference", return_1m_pct: 0, industry_excess_return_1m_pct: null },
  ] });
  const rows = view => view.nodes.filter(node => node.type === "tr" && node.props.className?.includes("public-industry-stock-row"));
  const names = view => rows(view).map(row => row.props.children[0].props.children.props.children);
  const values = view => rows(view).map(row => row.props.children[1][3].props.children);
  const isChart = node => node.type?.name === "ReturnComparison";
  const tableMode = view => view.one(node => node.props?.className === "public-industry-table-controls").props.children;
  let view = render();
  assert.equal(view.one(isChart).props.mode, "absolute");
  assert.deepEqual(names(view), ["가 기업", "나 기업", "다 기업"]);
  assert.deepEqual(values(view), ["+20", "+10", "0"]);
  view.one(node => node.props?.className === "public-industry-stock-name" && node.props.children === "나 기업").props.onClick();
  view = render();
  view.one(isChart).props.onMode("relative");
  view = render();
  assert.deepEqual(names(view), ["나 기업", "가 기업", "다 기업"]);
  assert.deepEqual(values(view), ["+99", "−7", "–"]);
  assert.equal(view.url.searchParams.get("stock_sort"), "industry_excess_return_1m_pct");
  assert.equal(view.nodes.filter(node => node.props?.className === "public-industry-table-controls").length, 0);
  assert.ok(view.one(node => node.type === "th" && node.props.scope === "colgroup" && node.props.children[0] === "산업 대비 수익률 (%p)"));
  view.one(node => node.props?.className === "public-industry-sort" && node.props.children[0] === "1개월").props.onClick();
  view = render();
  assert.deepEqual(names(view), ["가 기업", "나 기업", "다 기업"]);
  assert.equal(view.url.searchParams.get("stock_dir"), "asc");
  view.one(node => node.props?.className === "public-industry-collapse").props.onClick();
  view = render();
  assert.equal(view.one(node => node.props?.id === "test-industry-content").props.hidden, true);
  assert.equal(tableMode(view).props.children[1].props["aria-pressed"], true);
  tableMode(view).props.children[0].props.onClick();
  view = render();
  assert.equal(view.one(isChart).props.mode, "absolute");
  assert.equal(view.one(isChart).props.stock.code, "000002");
  assert.deepEqual(names(view), ["다 기업", "나 기업", "가 기업"]);
  assert.deepEqual(values(view), ["0", "+10", "+20"]);
  assert.ok(view.one(node => node.type === "th" && node.props.scope === "colgroup" && node.props.children[0] === "등락률 (%)"));
  assert.equal(view.url.searchParams.get("stock_sort"), null);
  view.one(node => node.props?.className === "public-industry-collapse").props.onClick();
  view = render();
  assert.equal(view.nodes.filter(node => node.props?.className === "public-industry-table-controls").length, 0);
  view.one(node => node.props?.role === "tab" && node.props.id.endsWith("-company")).props.onClick();
  view = render();
  assert.equal(tableMode(view).props.children[0].props["aria-pressed"], true);
});

test("legacy relative sort URLs restore relative mode; unclassified returns are only absolute", () => {
  const legacy = workspaceHarness({ search: "?stock_sort=industry_excess_return_1m_pct&stock_dir=asc" })();
  assert.equal(legacy.one(node => node.type?.name === "ReturnComparison").props.mode, "relative");
  const render = workspaceHarness({ unclassified: true });
  let view = render();
  assert.ok(view.nodes.some(node => node.type === "td" && node.props.children === "+8"));
  view.one(node => node.type?.name === "ReturnComparison").props.onMode("relative");
  view = render();
  assert.ok(view.nodes.filter(node => node.type === "td").every(node => node.props.children === "–"));
  const rows = [{ code: "000001", name: "가", industry_excess_return_1m_pct: 20 }, { code: "000002", name: "나", industry_excess_return_1m_pct: 30 }];
  assert.ok(comparePublicIndustryCandidates(rows[0], rows[1], "industry_excess_return_1m_pct", "desc", true) < 0);
});

test("valid URL sorts override remembered mode while route defaults and history restore it", () => {
  const storage = memoryStorage(JSON.stringify({ choices: { stock: false, industry: false, baseline: true }, mode: "relative" }));
  const isChart = node => node.type?.name === "ReturnComparison";
  const render = workspaceHarness({ storage, search: "?stock_sort=return_6m_pct&stock_dir=asc" });
  let view = render();
  assert.equal(view.one(isChart).props.mode, "absolute");
  assert.ok(view.one(node => node.type === "th" && node.props.scope === "colgroup" && node.props.children[0] === "등락률 (%)"));
  view = render({ industry: "other", search: "?stock_sort=return_1m_pct" });
  assert.equal(view.one(isChart).props.mode, "absolute", "an explicit default column still overrides the saved relative mode");
  view = render.popstate("");
  assert.equal(view.one(isChart).props.mode, "relative");
  assert.ok(view.one(node => node.type === "th" && node.props.scope === "colgroup" && node.props.children[0] === "산업 대비 수익률 (%p)"));
  for (const sort of ["relative", "judgment", "industry_excess_return_6m_pct"]) {
    const storedAbsolute = memoryStorage(JSON.stringify({ mode: "absolute" }));
    view = workspaceHarness({ storage: storedAbsolute, search: `?stock_sort=${sort}` })();
    assert.equal(view.one(isChart).props.mode, "relative");
  }
  view = render.popstate("?stock_sort=unknown");
  assert.equal(view.one(isChart).props.mode, "relative", "invalid URL sorts do not override a saved mode");
});
