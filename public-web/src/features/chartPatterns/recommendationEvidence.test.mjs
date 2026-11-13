import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
import { createRequire } from "node:module";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
const require = createRequire(import.meta.url), ts = require("typescript");
const root = resolve(dirname(fileURLToPath(import.meta.url)), "../../../..");
const cache = new Map();
function load(path) {
  path = [path, `${path}.ts`, `${path}.tsx`].find(existsSync);
  if (!path) throw new Error("Missing test module");
  if (cache.has(path)) return cache.get(path).exports;
  if (path.endsWith(".json")) return { default: JSON.parse(readFileSync(path, "utf8")) };
  const module = { exports: {} }; cache.set(path, module);
  const source = ts.transpileModule(readFileSync(path, "utf8"), { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX } }).outputText;
  new Function("require", "module", "exports", source)(id => id.startsWith(".") ? load(resolve(dirname(path), id))
    : id.startsWith("@shared/") ? load(resolve(root, "ui-shared", id.slice(8))) : require(id), module, module.exports);
  return module.exports;
}
const { CHART_FILTER_PRESETS: presets, matchesRecommendation, chartConditionsForRow, formatChartSearchCondition } = load(resolve(root, "public-web/src/features/chartPatterns/recommendationDefinitions.ts"));
const { buildRecommendationEvidence, groupRecommendationSearchEvidence, combineRecommendationEvidence } = load(resolve(root, "public-web/src/features/chartPatterns/recommendationEvidence.ts"));
const { buildSearchChartEvidence } = load(resolve(root, "public-web/src/features/chartPatterns/searchChartEvidence.ts"));
const { remainingSearchConditions } = load(resolve(root, "public-web/src/features/chartPatterns/searchConditionSummary.ts"));
const { numericRuleToken, lineRuleToken } = load(resolve(root, "public-web/src/features/chartPatterns/searchRuleHistory.ts"));
const { DEFAULT_PATTERN_OPTIONS } = load(resolve(root, "public-web/src/features/chartPatterns/patternPresentation.ts"));
const preset = key => presets.find(p => p.key === key);
const pullback = { gap20: -2, pullback20: 3, slope20: .01, slope60: 0, ma20: 100, ma60: 90 };
assert.equal(matchesRecommendation(pullback, preset("trend_pullback")), true);
assert.equal(matchesRecommendation({ ...pullback, slope20: 0 }, preset("trend_pullback")), false);
assert.equal(matchesRecommendation({ ...pullback, gap20: null }, preset("trend_pullback")), false);
const aligned = { primary_chart_state: "UP_CHANNEL", current_price: 110, ma5: 105, ma20: 100, ma60: 95, ma120: 90, slope20: .1, slope60: .1 };
assert.equal(matchesRecommendation(aligned, preset("bullish_alignment")), true);
assert.equal(matchesRecommendation({ ...aligned, primary_chart_state: "BREAKOUT_READY" }, preset("bullish_alignment")), false, "Presets retain representative-state restriction");
const early = { primary_chart_state: "EARLY_TURN", rebound20: 5, days_since_ma5_cross_ma20: 10 };
assert.equal(matchesRecommendation(early, preset("early_turn")), true);
assert.equal(matchesRecommendation({ ...early, days_since_ma5_cross_ma20: 11 }, preset("early_turn")), false);
const support = { gap20: -2, days_since_price_cross_above_ma20: 10 };
assert.equal(matchesRecommendation(support, preset("support_check")), true, "No invented current-above requirement");
assert.equal(matchesRecommendation({ ...support, days_since_price_cross_above_ma20: null }, preset("support_check")), false);
const breakout = { primary_chart_state: "BREAKOUT_READY", breakout_proximity_pct: 4, chart_conditions: ["BOX_TOP_NEAR"] };
assert.equal(matchesRecommendation(breakout, preset("breakout_watch")), true);
assert.equal(matchesRecommendation({ ...breakout, chart_conditions: [] }, preset("breakout_watch")), false, "Never infer saved box flag");
assert.deepEqual(chartConditionsForRow({ gap20: 10, gap60: 18, atr: 3.5, vol_ratio: 1.5 }), ["VOLUME_EXPANSION", "VOLATILITY_EXPANSION"]);
assert.equal(chartConditionsForRow({ gap20: 10.001 }).includes("EXTENDED"), true);
assert.deepEqual(chartConditionsForRow({ gap20: null, atr: null, vol_ratio: null }), []);
const facts = { source: { gap20: 20, atr: 4 }, status: "ok", setups: ["TIGHT_BASE", "BREAKOUT_READY", "EARLY_TURN", "UP_CHANNEL"], cautions: [] };
const analysis = { status: "ok", asOf: "20260930", matches: [], bars: 120 };
const row = { gap20: 20, atr: 4, chart_conditions: ["BOX_TOP_NEAR"], vol_ratio: 2 };
const result = buildRecommendationEvidence(null, facts, analysis, row, 120);
assert.equal(result.filter(item => item.caution).length, 2);
assert.equal(result.length, 8, "Four flags and all four overlapping saved setups");
assert.equal(buildRecommendationEvidence(null, facts, { ...analysis, status: "invalid" }, row, 120).length, 0, "Failed chart verification hides all matches");
assert.equal(buildRecommendationEvidence(null, facts, { ...analysis, status: "insufficient" }, row, 240).length, 8, "Long pattern windows do not suppress verified recommendations");
assert.equal(buildRecommendationEvidence(null, { ...facts, status: "insufficient" }, analysis, row, 120).length, 4, "Incomplete setup inputs do not hide independently verified quick flags");
assert.equal(buildRecommendationEvidence(null, facts, analysis, { ...row, atr: 0 }, 120).length, 0, "Mismatched snapshot cannot contribute recommendation matches");
assert.equal(buildRecommendationEvidence(null, facts, analysis, undefined, 120).length, 0, "Missing snapshot cannot authorize saved setup matches");
const representativeOnly = buildRecommendationEvidence(null, { ...facts, source: {}, setups: [] }, analysis, aligned, 120);
assert.ok(representativeOnly.some(item => item.id.endsWith(":bullish_alignment")), "Representative state remains independent of setup membership");
assert.ok(representativeOnly.find(item => item.id.endsWith(":bullish_alignment")).components.some(item => item.id === "state:UP_CHANNEL"));
const explain = overrides => {
  const values = { ...breakout, breakout_proximity_pct: 3.5, box_width_pct: 12, pullback20: 2, ...overrides };
  return buildRecommendationEvidence(null, { status: "ok", source: values, setups: ["BREAKOUT_READY"] }, analysis, values, 120);
};
const combined = explain({});
assert.deepEqual(combined.map(item => item.id), ["analysis:recommendation:breakout_watch"], "Composite owns its overlapping constituents only in analysis");
assert.equal(combined[0].observations.length, 2);
assert.ok(combined[0].comparisons.some(item => item.value === "12%" && item.criterion.includes("16%")));
assert.match(combined[0].observations[1].value, /3.50% 아래/);
assert.doesNotMatch(explain({ box_width_pct: null })[0].help, /박스 폭 16% 이하·20일/);
assert.match(explain({ box_width_pct: null })[0].compactSummary, /세부 수치 미관측/);
const standalone = explain({ primary_chart_state: "NONE", breakout_proximity_pct: 8 });
assert.equal(standalone.find(item => item.id.endsWith(":BOX_TOP_NEAR")).label, "좁은 가격대·20일 최고 종가 근접");
assert.ok(standalone.some(item => item.id.endsWith(":BREAKOUT_READY")), "Independent setup remains when composite does not match");
assert.equal(explain({ primary_chart_state: "NONE", breakout_proximity_pct: 2 })[0].label, "40일 추정 상단 근처");
// Search uses one recommendation with both price anchors, never two bound rows.
const candles = Array.from({ length: 40 }, (_, i) => ({ date: new Date(Date.UTC(2026, 0, i + 1)).toISOString().slice(0, 10).replaceAll("-", ""), open: 100, close: i === 39 ? 98 : 100, high: 102, low: 90, volume: 100 }));
const measured = { primary_chart_state: "BREAKOUT_READY", current_price: 98, box_upper: 102, box_lower: 90,
  breakout_proximity_pct: 4 / 102 * 100, box_width_pct: 12 / 90 * 100, pullback20: 2, chart_conditions: ["BOX_TOP_NEAR"] };
const measuredFacts = { status: "ok", source: measured, setups: ["BREAKOUT_READY"] };
const measuredAnalysis = { ...analysis, asOf: candles.at(-1).date };
const query = new URLSearchParams("quick_pattern=breakout_watch:BREAKOUT_READY&condition=BOX_TOP_NEAR");
for (const rule of preset("breakout_watch").metricRules) query.append("rule", numericRuleToken({ ...rule, origin: "quick", sourceKey: "breakout_watch", version: 2 }));
const raw = buildSearchChartEvidence({ candles }, measuredFacts, measuredAnalysis, DEFAULT_PATTERN_OPTIONS, query).items;
const group = (params = query, source = measured, entries = raw) => groupRecommendationSearchEvidence(entries, { candles }, measuredFacts, measuredAnalysis, source, 120, params);
const searchCombined = group();
assert.equal(searchCombined.length, 1);
assert.equal(searchCombined[0].id, "analysis:recommendation:breakout_watch");
assert.equal(searchCombined[0].overlay.paths.length, 2);
assert.deepEqual(searchCombined[0].observations.map(x => x.label), ["20일 최고 종가", "40일 추정 상단"]);
assert.ok(searchCombined[0].comparisons.some(item => Math.abs(parseFloat(item.value) - measured.box_width_pct) < 0.01 && item.criterion.includes("16%")));
assert.deepEqual(remainingSearchConditions(DEFAULT_PATTERN_OPTIONS, query, searchCombined, [preset("breakout_watch").label]), []);
assert.deepEqual(groupRecommendationSearchEvidence(raw, { candles }, measuredFacts, measuredAnalysis, undefined, 120, query), raw, "Missing or stale verified row must not replace saved search evidence");
const manualQuery = new URLSearchParams(query);
const manualRule = numericRuleToken({ field: "breakout_proximity_pct", operator: "<=", value: 4, origin: "metric" });
manualQuery.append("rule", manualRule);
const manual = { id: `metric:${manualRule}`, label: "사용자 상한", explanation: "", overlay: null };
assert.ok(group(manualQuery, measured, [...raw, manual]).includes(manual), "An independent manual rule survives grouping");
for (const extra of [{ recentDays: 5, sourceKey: "breakout_watch" }, { sourceKey: "breakout_watch,manual" }]) {
  const token = numericRuleToken({ field: "breakout_proximity_pct", operator: "<=", value: 4, origin: "quick", ...extra });
  const params = new URLSearchParams(query); params.append("rule", token);
  const item = { id: `metric:${token}`, label: "별도 조건", explanation: "", overlay: null };
  assert.ok(group(params, measured, [...raw, item]).includes(item), "Historical and co-owned rules retain their own evidence");
}
const boxQuery = new URLSearchParams("condition=BOX_TOP_NEAR&condition_source=BOX_TOP_NEAR:manual");
const boxSource = { ...measured, box_upper: 99, breakout_proximity_pct: 1 / 99 * 100 };
const boxItems = groupRecommendationSearchEvidence([], { candles }, { ...measuredFacts, source: boxSource }, measuredAnalysis, boxSource, 120, boxQuery);
assert.equal(boxItems.length, 1);
assert.ok(boxItems[0].overlay.paths.length);
assert.equal(boxItems[0].label, "40일 추정 상단 근처");
assert.match(boxItems[0].observations[0].value, /1.01% 아래/);
assert.deepEqual(remainingSearchConditions(DEFAULT_PATTERN_OPTIONS, boxQuery, boxItems, [formatChartSearchCondition("BOX_TOP_NEAR")]), []);
// Selected OR flags survive direct links and show only the branch actually satisfied.
const wind = { current_price: 55300, ma20: 53000, ma60: 46445.83, gap20: 55300 / 53000 * 100 - 100,
  gap60: 55300 / 46445.83 * 100 - 100, atr: 4, vol_ratio: 2 };
const windChart = { candles: [{ date: "20261008", close: wind.current_price, ma20: wind.ma20, ma60: wind.ma60 }] };
const windFacts = { status: "ok", source: wind, setups: [] };
const windAnalysis = { ...analysis, asOf: "20261008" };
const extended = groupRecommendationSearchEvidence([], windChart, windFacts, windAnalysis, wind, 120, new URLSearchParams("condition=EXTENDED"));
assert.equal(extended.length, 1);
assert.match(extended[0].components[0].explanation, /19.06%/);
assert.doesNotMatch(extended[0].components[0].explanation, /20일선/);
assert.equal(extended[0].details, undefined, "Recursive rendering already retains each component's explanation");
assert.ok(extended[0].overlay.paths.some(path => path.lineKey === "ma60"));
assert.equal(groupRecommendationSearchEvidence([], windChart, windFacts, windAnalysis, wind, 120,
  new URLSearchParams("condition=VOLATILITY_EXPANSION&condition=VOLUME_EXPANSION")).length, 2);
// One preset summarizes seven predicates; lower/upper pairs explain one range.
const pullbackQuery = new URLSearchParams();
for (const rule of preset("trend_pullback").metricRules) pullbackQuery.append("rule", numericRuleToken({ ...rule, origin: "quick", sourceKey: "trend_pullback", version: 2 }));
for (const rule of preset("trend_pullback").comparisonRules) pullbackQuery.append("compare", lineRuleToken({ ...rule, origin: "quick", sourceKey: "trend_pullback", version: 2 }));
const pullbackFacts = { status: "ok", source: pullback, setups: [] };
const rawPullback = buildSearchChartEvidence(null, pullbackFacts, analysis, DEFAULT_PATTERN_OPTIONS, pullbackQuery).items;
const groupedPullback = groupRecommendationSearchEvidence(rawPullback, null, pullbackFacts, analysis, pullback, 120, pullbackQuery);
assert.equal(rawPullback.length, 7);
assert.equal(groupedPullback.length, 1);
assert.equal(groupedPullback[0].id, "analysis:recommendation:trend_pullback");
assert.ok(groupedPullback[0].comparisons.some(item => item.criterion.includes("-2%~3%")));
assert.equal(groupedPullback[0].details, undefined);
const incompleteQuery = new URLSearchParams(pullbackQuery);
incompleteQuery.delete("compare");
assert.deepEqual(groupRecommendationSearchEvidence(rawPullback, null, pullbackFacts, analysis, pullback, 120, incompleteQuery), rawPullback);

// Every recommendation retains its own identity, caution, branches and recursive
// details; the compatibility function must never manufacture a flattened combo.
const independent = [...combined, ...extended, ...groupedPullback, manual];
const untouched = structuredClone(independent);
const preserved = combineRecommendationEvidence([...independent, combined[0]]);
assert.deepEqual(preserved, untouched);
assert.ok(preserved.every((item, index) => item === independent[index]));
assert.equal(preserved[1].caution, true);
assert.match(preserved[0].help, /또는.*좁은 가격대/);
assert.ok(preserved[0].observations.length && preserved[0].components.length);
assert.ok(extended[0].comparisons.every(item => item.criterion.includes("OR")), "An unfulfilled alternative cannot become another AND requirement");
const alternatives = combined[0].comparisons.filter(item => /^[①②]/.test(item.label));
assert.equal(alternatives.length, 3, "Both box alternatives retain their complete criteria");
assert.ok(alternatives.some(item => item.criterion.includes("① 또는 ②")));
assert.equal(alternatives.filter(item => item.criterion.includes("②의 두 기준 모두")).length, 2);

// Base setups replace their own raw setup row, without consuming manual or
// historical rules, or another independently selected setup/preset.
const setupValues = { ...aligned, gap20: 2, gap60: -1, rebound20: 8, atr: 2, pullback20: 2, vol_ratio: 1.1 };
const setupFacts = { status: "ok", source: setupValues, setups: ["UP_CHANNEL", "EARLY_TURN"] };
const setupQuery = new URLSearchParams("setup=UP_CHANNEL&setup=UP_CHANNEL&setup=EARLY_TURN");
const historicalToken = numericRuleToken({ field: "gap20", operator: ">=", value: 0, recentDays: 5, origin: "quick", sourceKey: "bullish_alignment" });
const historical = { id: `metric:${historicalToken}`, label: "과거 조건", explanation: "과거 관측", overlay: null };
setupQuery.append("rule", manualRule); setupQuery.append("rule", historicalToken);
const rawSetups = buildSearchChartEvidence(null, setupFacts, analysis, { ...DEFAULT_PATTERN_OPTIONS, setups: ["UP_CHANNEL", "EARLY_TURN"] }, new URLSearchParams()).items;
const baseGroups = groupRecommendationSearchEvidence([...rawSetups, manual, historical], null, setupFacts, analysis, setupValues, 120, setupQuery);
assert.deepEqual(baseGroups.map(item => item.id), ["analysis:recommendation:UP_CHANNEL", "analysis:recommendation:EARLY_TURN", manual.id, historical.id]);
assert.ok(baseGroups.includes(manual) && baseGroups.includes(historical));
for (const item of baseGroups.slice(0, 2)) {
  assert.ok(item.comparisons.some(row => row.label.includes("ATR") && row.value === "2%"));
  assert.ok(item.help && item.components[0].help);
  assert.equal(item.details, undefined);
}
assert.ok(!baseGroups[0].representedLabels.includes(baseGroups[1].label), "A setup may only claim its own labels");
assert.deepEqual(groupRecommendationSearchEvidence(rawSetups, null, setupFacts, analysis, undefined, 120, setupQuery), rawSetups);
const combinedSetupQuery = new URLSearchParams(query); combinedSetupQuery.append("setup", "BREAKOUT_READY");
const rawBase = buildSearchChartEvidence({ candles }, measuredFacts, measuredAnalysis, { ...DEFAULT_PATTERN_OPTIONS, setups: ["BREAKOUT_READY"] }, new URLSearchParams()).items;
const bothSelected = group(combinedSetupQuery, measured, [...raw, ...rawBase]);
assert.deepEqual(bothSelected.map(item => item.id), ["analysis:recommendation:breakout_watch", "analysis:recommendation:BREAKOUT_READY"]);

// Inherited setup limits remain visible even when no aligned chart geometry is
// available; saved representative state and setup membership stay independent.
const alignmentEvidence = buildRecommendationEvidence(null, setupFacts, analysis, setupValues, 120, ["bullish_alignment"])[0];
for (const criterion of ["-1.5%~8% (양끝 포함)", "0.03%/일 초과", "0.01%/일 초과", "3.8% 미만"])
  assert.ok(alignmentEvidence.comparisons.some(row => row.criterion === criterion), criterion);
assert.match(alignmentEvidence.comparisons[0].criterion, /종가 > 5일선/);
assert.ok(alignmentEvidence.comparisons.findIndex(row => row.criterion === "-1.5%~8% (양끝 포함)") < alignmentEvidence.comparisons.findIndex(row => row.criterion === "0.03%/일 초과"));
assert.equal(alignmentEvidence.comparisons.at(-1).criterion, "3.8% 미만");

// Parent overlays remove regressions and same-date arrows only; constituents
// retain exact manual geometry and published crossing evidence for expansion.
const trendBars = Array.from({ length: 60 }, (_, i) => ({ date: new Date(Date.UTC(2026, 0, i + 1)).toISOString().slice(0, 10), close: 100 + i, ma5: 157, ma20: 155, ma60: 150, ma120: 145 }));
const trendValues = { primary_chart_state: "UP_CHANNEL", current_price: 159, ma5: 157, ma20: 155, ma60: 150, ma120: 145, slope20: 100 / 149.5, slope60: 100 / 129.5 };
const trendEvidence = buildRecommendationEvidence({ candles: trendBars }, { status: "ok", source: trendValues, setups: [] }, { ...analysis, asOf: trendBars.at(-1).date }, trendValues, 120, ["bullish_alignment"])[0];
assert.ok(trendEvidence.overlay.paths.length);
assert.deepEqual(trendEvidence.overlay.measurements, []);
const slopeParts = trendEvidence.components.filter(item => item.overlay?.slope);
assert.equal(slopeParts.length, 2);
assert.ok(slopeParts.every(item => item.overlay.paths.length && !trendEvidence.overlay.paths.includes(item.overlay.paths[0])));
assert.ok(trendEvidence.components.some(item => item.overlay?.measurements?.length));
const crossingBars = [{ date: "20260929", close: 99, ma20: 100 }, { date: "20260930", close: 101, ma20: 100 }];
const crossingValues = { current_price: 101, ma20: 100, gap20: 1, days_since_price_cross_above_ma20: 0 };
const crossingEvidence = buildRecommendationEvidence({ candles: crossingBars }, { status: "ok", source: crossingValues, setups: [] }, analysis, crossingValues, 120, ["support_check"])[0];
assert.ok(crossingEvidence.overlay.marks.some(mark => mark.kind === "crossing"));
assert.deepEqual(crossingEvidence.overlay.measurements, []);
assert.ok(crossingEvidence.components.some(item => item.overlay?.measurements?.length));
assert.ok(crossingEvidence.comparisons.some(item => item.criterion.includes("0~10거래일")));
// Official industry drives labels and filters without touching the stored risk group.
const { publicIndustryKey, publicIndustryLabel, publicIndustrySearchText, matchesPublicIndustry } = load(resolve(root, "public-web/src/features/publicIndustry.ts"));
const { projectPublicLongTermIndustries } = load(resolve(root, "public-web/src/features/publicLongTermIndustries.ts"));
const { buildPublicStockIndustryPerformance } = load(resolve(root, "ui-shared/utils/stockIndustryPerformance.ts"));
const { industryComparisonValues } = load(resolve(root, "ui-shared/components/StockIndustryPerformance.tsx"));
// Both graph surfaces keep one relative reference and the original missing observations.
const industryObservation = { stock_return_pct: 10, industry_return_pct: 4, market_return_pct: 6, excess_return_pct: 5.9 };
assert.deepEqual(industryComparisonValues(industryObservation, "absolute"), [10, 4, 6]);
assert.deepEqual(industryComparisonValues(industryObservation, "relative"), [5.9, 0, 2]);
assert.deepEqual(industryComparisonValues(industryObservation, "relative", "baseline", -1.9), [4, -1.9, 0]);
assert.deepEqual(industryComparisonValues({ ...industryObservation, market_return_pct: null }, "relative"), [5.9, 0, null]);
assert.deepEqual(industryComparisonValues({ ...industryObservation, industry_return_pct: null }, "relative"), [null, null, null]);
assert.deepEqual(industryComparisonValues({ ...industryObservation, stock_return_pct: null }, "relative"), [null, 0, 2]);
assert.deepEqual(industryComparisonValues({ ...industryObservation, excess_return_pct: null }, "relative"), [null, 0, 2]);
const originalBoard = { candidates: [
  { code: "001450", name: "현대해상", group_key: "auto", industry: "auto", longterm_score: 64, industry_turnaround_score: 50,
    return_3m_pct: 28, return_6m_pct: 57.17, industry_excess_return_6m_pct: 70.36, linked_themes: ["ev", "vehicle"] },
  { code: "000810", name: "보험 동종", group_key: "insurance", longterm_score: 0, return_3m_pct: 10, return_6m_pct: 10 },
  { code: "000270", name: "기아", group_key: "shipbuilding", longterm_score: 50, return_3m_pct: -5, return_6m_pct: -20 },
  { code: "000890", name: "보해양조", group_key: "shipbuilding", longterm_score: null, return_3m_pct: 1, return_6m_pct: 0 },
  { code: "999999", name: "업종 없음", group_key: "auto", longterm_score: 90, return_6m_pct: 80 },
] };
const beforeProjection = structuredClone(originalBoard);
const corrected = projectPublicLongTermIndustries(originalBoard, { industries: [{ industry: "auto", candidate_count: 3, avg_return_6m_pct: -13.19 }] }, [
  { code: "A001450", rs_group_key: "industry:보험업" }, { code: "000810", rs_group_key: "industry:보험업" },
  { code: "000270", rs_group_key: "industry:자동차용 엔진 및 자동차 제조업" },
  { code: "000890", rs_group_key: "industry:알코올음료 제조업" }, { code: "999999", rs_group_key: "unclassified_999999" },
]);
assert.deepEqual(originalBoard, beforeProjection, "Public projection never rewrites private/source groups or scores");
const insuranceCohort = corrected.taxonomy.industries.find(row => row.group_key === "finance");
assert.equal(insuranceCohort.candidate_count, 2);
assert.equal(insuranceCohort.avg_return_6m_pct, 33.59);
const hyundai = corrected.board.candidates.find(row => row.code === "001450");
assert.equal(hyundai.group_key, "finance");
assert.equal(hyundai.industry, "금융·지주·투자");
assert.equal(hyundai.sub_industry, "보험업");
assert.equal(hyundai.industry_excess_return_6m_pct, 23.59);
assert.equal(hyundai.industry_relative_rank, 1);
assert.equal(corrected.board.candidates.find(row => row.code === "000810").industry_relative_rank, 2);
assert.equal(hyundai.industry_turnaround_score, null, "Old automotive turnaround score cannot describe insurance peers");
assert.equal(hyundai.longterm_score, 64, "Stored research score is not recomputed by a UI classification correction");
assert.deepEqual(hyundai.linked_themes, [], "Incompatible inherited automotive themes cannot classify an insurer");
assert.equal(corrected.board.candidates.find(row => row.code === "000270").group_key, "auto");
assert.equal(corrected.board.candidates.find(row => row.code === "000890").group_key, "food");
assert.equal(corrected.board.candidates.find(row => row.code === "000890").industry_persistence_3m_label, "1/3 확인");
assert.equal(corrected.taxonomy.industries.find(row => row.group_key === "other").avg_return_6m_pct, null);
assert.equal(corrected.board.candidates.find(row => row.code === "999999").industry_excess_return_6m_pct, null);
const comparison = buildPublicStockIndustryPerformance({ code: "001450", ...corrected });
assert.equal(comparison.industry_label, "금융·지주·투자");
assert.equal(comparison.sub_industry_label, "보험업");
assert.equal(comparison.periods.find(row => row.key === "6m").excess_return_pct, 23.59);
// Different official sub-industries share one parent comparison, without
// dropping missing-return stocks or rewriting the published observations.
const { publicComparisonIndustry, resolveComparisonIndustryRoute } = load(resolve(root, "public-web/src/features/publicComparisonIndustry.ts"));
const foodBoard = { candidates: [
  { code: "111111", name: "음료", return_3m_pct: 10, group_key: "shipbuilding" },
  { code: "222222", name: "식품", return_3m_pct: 30, group_key: "other" },
  { code: "333333", name: "결측", return_3m_pct: null, risk_flags: ["manual_review_required"] },
  { code: "444444", name: "격리", return_3m_pct: 1000 },
] };
const foodBefore = structuredClone(foodBoard);
const groupedFood = projectPublicLongTermIndustries(foodBoard, null, [
  { code: "111111", rs_group_key: "industry:알코올음료 제조업" },
  { code: "222222", rs_group_key: "industry:기타 식품 제조업" },
  { code: "333333", rs_group_key: "industry:비알코올음료 및 얼음 제조업" },
]);
assert.deepEqual(foodBoard, foodBefore);
assert.equal(groupedFood.taxonomy.industries.length, 1);
assert.equal(groupedFood.taxonomy.industries[0].candidate_count, 3);
assert.equal(groupedFood.taxonomy.industries[0].avg_return_3m_pct, 20);
assert.equal(groupedFood.board.candidates[0].industry_excess_return_3m_pct, -10);
assert.equal(groupedFood.board.candidates[2].industry_excess_return_3m_pct, null);
assert.equal(groupedFood.board.candidates[0].sub_industry, "알코올음료 제조업");
assert.deepEqual(resolveComparisonIndustryRoute("알코올음료_제조업", groupedFood.taxonomy.industries), { key: "food", subIndustry: "알코올음료 제조업" });
assert.deepEqual(resolveComparisonIndustryRoute("food", groupedFood.taxonomy.industries), { key: "food", subIndustry: "" });
assert.equal(resolveComparisonIndustryRoute("unknown", groupedFood.taxonomy.industries), null);
assert.equal(publicComparisonIndustry("industry:새 공식 업종").key, "새 공식 업종", "New official labels stay visible for review");
assert.equal(publicComparisonIndustry("auto").key, "other", "Legacy trading identity cannot invent public peers");
const mappedLabels = load(resolve(root, "config/industry_groups.json")).default.flatMap(group => group.industries);
assert.equal(new Set(mappedLabels).size, mappedLabels.length, "Each official industry has one comparison parent");
const noIdentity = projectPublicLongTermIndustries(originalBoard, null, undefined);
assert.ok(noIdentity.board.candidates.every(row => row.group_key === "other" && row.industry_excess_return_6m_pct === null), "Missing identities do not revive false legacy peer comparisons");
const zeroScoreOrder = projectPublicLongTermIndustries({ candidates: [
  { code: "111111", name: "관측 0점", longterm_score: 0, return_3m_pct: 0 },
  { code: "222222", name: "점수 없음", longterm_score: null, return_3m_pct: 100 },
] }, null, [{ code: "111111", rs_group_key: "industry:보험업" }, { code: "222222", rs_group_key: "industry:보험업" }]);
assert.equal(zeroScoreOrder.board.candidates[0].industry_relative_rank, 1, "A valid zero research score ranks before a missing score");
// Current scanner observations reach the industry trading tab by normalized
// stock identity; ATR and its definition must always come from the same source.
const tradingBoard = { candidates: [
  { code: "005930", name: "삼성전자", longterm_score: 60, return_3m_pct: 10, return_6m_pct: 20,
    atr: null, atr_definition: null, vol_ratio: null, avg_volume_20: 123450.5, avg_trading_value_20: 123e8,
    volatility_60d_pct: 40, max_drawdown_6m_pct: -25 },
  { code: " A000660 ", name: "동종", longterm_score: 40, return_3m_pct: -5, return_6m_pct: null,
    atr: 2, atr_definition: "wilder_true_range_14_v1", vol_ratio: 1.5 },
] };
const tradingScan = [
  { code: "a005930", rs_group_key: "industry:반도체 제조업", atr: 6.6005, atr_definition: "wilder_true_range_14_v1", vol_ratio: .989 },
  { code: "000660", rs_group_key: "industry:반도체 제조업", atr: null, atr_definition: "wilder_true_range_14_v1", vol_ratio: null },
  { code: "999999", rs_group_key: "industry:반도체 제조업", atr: 99, atr_definition: "wilder_true_range_14_v1", vol_ratio: 99 },
];
const tradingInputs = structuredClone({ board: tradingBoard, scan: tradingScan });
const tradingProjection = projectPublicLongTermIndustries(tradingBoard, null, tradingScan);
const tradingStock = tradingProjection.board.candidates[0];
assert.equal(tradingStock.atr, 6.6005);
assert.equal(tradingStock.atr_definition, "wilder_true_range_14_v1");
assert.equal(tradingStock.vol_ratio, .989);
const { normalizePublicLongTermBoard } = load(resolve(root, "ui-shared/adapters/publicReadModels.ts"));
const normalizedTradingStock = normalizePublicLongTermBoard(tradingProjection.board).candidates[0];
for (const key of ["atr", "atr_definition", "vol_ratio", "avg_volume_20", "avg_trading_value_20", "volatility_60d_pct", "max_drawdown_6m_pct"]) {
  assert.equal(normalizedTradingStock[key], tradingStock[key], `Workspace normalization must retain ${key}`);
}
for (const key of ["avg_volume_20", "avg_trading_value_20", "volatility_60d_pct", "max_drawdown_6m_pct", "longterm_score", "return_3m_pct", "return_6m_pct"]) {
  assert.equal(tradingStock[key], tradingBoard.candidates[0][key], `Scanner facts must preserve board ${key}`);
}
assert.equal(tradingProjection.board.candidates[1].atr, null, "Explicit scanner null must not revive an older board ATR");
assert.equal(tradingProjection.board.candidates[1].vol_ratio, null);
assert.deepEqual({ board: tradingBoard, scan: tradingScan }, tradingInputs, "Fact projection never mutates either source");
const identityOnlyScan = tradingScan.map(({ code, rs_group_key }) => ({ code, rs_group_key }));
const identityOnlyProjection = projectPublicLongTermIndustries(tradingBoard, null, identityOnlyScan);
assert.deepEqual(tradingProjection.taxonomy.industries, identityOnlyProjection.taxonomy.industries, "Display facts cannot change industry returns, states or scores");
assert.equal(identityOnlyProjection.board.candidates[1].atr, 2, "Legacy scanner rows without ATR fields retain a trusted board pair");
assert.equal(identityOnlyProjection.board.candidates[1].vol_ratio, 1.5);
const mismatchedAtr = projectPublicLongTermIndustries(tradingBoard, null, [
  tradingScan[0], { ...tradingScan[1], atr: 8, atr_definition: null, vol_ratio: NaN },
]).board.candidates[1];
assert.equal(mismatchedAtr.atr, null, "Scanner ATR cannot borrow the board's trusted definition");
assert.equal(mismatchedAtr.atr_definition, null);
assert.equal(mismatchedAtr.vol_ratio, null);
const zeroTrading = projectPublicLongTermIndustries(tradingBoard, null, [{ ...tradingScan[0], atr: 0, vol_ratio: 0 }]).board.candidates[0];
assert.equal(zeroTrading.atr, 0);
assert.equal(zeroTrading.vol_ratio, 0);
const insurer = { group_key: "auto", rs_group_key: "industry:보험업" };
assert.equal(publicIndustryLabel(publicIndustryKey(insurer)), "보험업");
assert.equal(matchesPublicIndustry(insurer, "auto"), false);
assert.equal(matchesPublicIndustry(insurer, "industry:보험업"), true);
assert.equal(matchesPublicIndustry(insurer, "insurance"), true);
assert.equal(matchesPublicIndustry({ group_key: "insurance", rs_group_key: "industry:보험 및 연금관련 서비스업" }, "insurance"), true);
const kia = { group_key: "shipbuilding", rs_group_key: "industry:자동차용 엔진 및 자동차 제조업" };
assert.equal(matchesPublicIndustry(kia, "shipbuilding"), false);
assert.equal(matchesPublicIndustry(kia, "auto"), true);
assert.equal(matchesPublicIndustry({ group_key: "auto", rs_group_key: "industry:자동차 부품 및 내장품 판매업" }, "auto"), true);
assert.doesNotMatch(publicIndustrySearchText(kia), /조선|shipbuilding/);
assert.equal(matchesPublicIndustry({ group_key: "shipbuilding", rs_group_key: "industry:알코올음료 제조업" }, "shipbuilding"), false);
assert.equal(insurer.group_key, "auto");
const estec = { group_key: "other", rs_group_key: "industry:영상 및 음향기기 제조업" };
assert.equal(publicIndustryLabel(publicIndustryKey(estec)), "영상 및 음향기기 제조업");
assert.equal(matchesPublicIndustry(estec, "other"), false, "Officially classified stocks cannot enter the unclassified bucket");
assert.equal(matchesPublicIndustry(estec, estec.rs_group_key), true);
assert.equal(matchesPublicIndustry({ group_key: "other" }, "other"), true);
assert.equal(matchesPublicIndustry({ group_key: "other", rs_group_key: "industry:  " }, "other"), true);
assert.equal(estec.group_key, "other", "Public classification does not mutate legacy trading groups");
const industrySample = [estec, { group_key: "other" }, insurer, kia];
const { scannerIndustryOptions, matchesScannerIndustry, matchesScannerIndustries, scannerIndustryLabel } = load(resolve(root, "public-web/src/features/publicComparisonIndustry.ts"));
const scannerSample = [...industrySample, { group_key: "auto" }, { rs_group_key: "industry:새 공식 업종" }, { rs_group_key: "industry:컴퓨터 및 주변장치 제조업" }];
const parentOptions = scannerIndustryOptions(scannerSample);
assert.equal(parentOptions.reduce((sum, item) => sum + item.count, 0), scannerSample.length);
for (const option of parentOptions) {
  assert.equal(scannerSample.filter(row => matchesScannerIndustry(row, option.value)).length, option.count);
  assert.equal(scannerIndustryLabel(option.value), option.label);
  for (const child of option.children) assert.equal(scannerSample.filter(row => matchesScannerIndustry(row, child.value)).length, child.count);
}
assert.equal(matchesScannerIndustry(estec, "sector:electronics"), true);
assert.equal(matchesScannerIndustry(estec, "sector:other"), false);
assert.equal(matchesScannerIndustry(insurer, "auto"), false, "Keep legacy bookmarks distinct from canonical parent selections");
assert.deepEqual(remainingSearchConditions(DEFAULT_PATTERN_OPTIONS, new URLSearchParams("industry=sector:electronics"), [], undefined, estec), ["산업군: 전자·통신기기"]);
for (const key of new Set(industrySample.map(publicIndustryKey))) {
  assert.equal(industrySample.filter(row => publicIndustryKey(row) === key).length,
    industrySample.filter(row => matchesPublicIndustry(row, key)).length, "Menu membership and filter results share the resolved identity");
}
assert.deepEqual(remainingSearchConditions(DEFAULT_PATTERN_OPTIONS, new URLSearchParams("industry=other"), [], undefined, estec),
  ["산업군: 기타/미분류 · 현재 분류: 영상 및 음향기기 제조업 (조건 미충족)"], "Old direct links disclose a current classification mismatch");
assert.deepEqual(remainingSearchConditions(DEFAULT_PATTERN_OPTIONS, new URLSearchParams("industry="+encodeURIComponent(estec.rs_group_key)), [], undefined, estec),
  ["산업군: 영상 및 음향기기 제조업"]);
assert.equal(matchesPublicIndustry({ group_key: "semiconductor", rs_group_key: "industry:반도체 제조업" }, "semiconductor"), true, "Unmapped legacy bookmarks remain usable");
// Failed contrary first breakout explains termination, without implying a price threshold crossing.
const { oppositeBreakoutFailure, evidenceReason } = load(resolve(root, "public-web/src/features/chartPatterns/comparisonPresentation.ts"));
assert.match(oppositeBreakoutFailure({ kind: "bear_flag", phase: "failed", direction: 1 }), /하락형.*상방 돌파/);
assert.equal(oppositeBreakoutFailure({ kind: "bear_flag", phase: "failed", direction: -1 }), "");
assert.equal(oppositeBreakoutFailure({ kind: "descending_triangle", phase: "failed", direction: 1 }), "");
assert.match(evidenceReason({ kind: "bear_flag", phase: "failed", direction: 1, contribution: 0 }), /상방 돌파.*기여.*0점/);
const data = process.argv[2];
if (data) {
  const scan = JSON.parse(readFileSync(resolve(data, "scan-snapshot.json"), "utf8"));
  const index = JSON.parse(readFileSync(resolve(data, "chart-analysis.json"), "utf8"));
  const counts = {};
  for (const row of scan.rows) {
    const published = index.rows[row.code];
    if (!published?.detail || published.windows[120].status !== "ok" || published.facts.status !== "ok") continue;
    const actual = buildRecommendationEvidence(null, published.facts, published.windows[120], row, 120);
    const grouped = matchesRecommendation(row, preset("breakout_watch"));
    const expected = [...presets.filter(p => matchesRecommendation(row, p)).map(p => p.key),
      ...chartConditionsForRow(row).filter(key => ["BOX_TOP_NEAR", "EXTENDED", "VOLATILITY_EXPANSION", "VOLUME_EXPANSION"].includes(key) && !(grouped && key === "BOX_TOP_NEAR")),
      ...published.facts.setups.filter(key => ["TIGHT_BASE", "BREAKOUT_READY", "EARLY_TURN", "UP_CHANNEL"].includes(key) && !(grouped && key === "BREAKOUT_READY"))];
    assert.deepEqual(actual.map(item => item.id.split(":").at(-1)).sort(), expected.sort(), row.code);
    for (const item of actual) { const key = item.id.split(":").at(-1); counts[key] ||= { count: 0, example: row.code }; counts[key].count++; }
  }
  console.log(JSON.stringify(counts));
}
console.log("PASS recommendation thresholds, missing inputs, saved flags, overlapping setups, chart integrity and published-row parity");

assert.equal(matchesScannerIndustries(estec, ["industry:보험업", estec.rs_group_key]), true);
assert.equal(matchesScannerIndustries(insurer, ["sector:electronics", "industry:보험업"]), true);
assert.equal(matchesScannerIndustries(kia, ["sector:electronics", "industry:보험업"]), false);
assert.deepEqual(scannerSample.filter(row => matchesScannerIndustries(row, ["sector:electronics", estec.rs_group_key])), scannerSample.filter(row => matchesScannerIndustry(row, "sector:electronics")), "parent and child selection does not duplicate rows");
const multiIndustrySummary = remainingSearchConditions(DEFAULT_PATTERN_OPTIONS, new URLSearchParams([["industry", "sector:electronics"], ["industry", "industry:보험업"]]), [], undefined, insurer);
assert.ok(multiIndustrySummary.some(label => label.includes("또는") && !label.includes("미충족")), "detail evaluates the entire industry OR group");
