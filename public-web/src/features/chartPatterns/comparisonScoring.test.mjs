import test from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { bars, fixtures, w, flip } from "./chartPatternFixtures.mjs";
const here = dirname(fileURLToPath(import.meta.url));
async function compile(file) {
  const b = buildSync({ entryPoints: [resolve(here, file)], bundle: true, write: false, platform: "node", format: "esm" });
  return import(`data:text/javascript;base64,${Buffer.from(b.outputFiles[0].text).toString("base64")}`);
}
const api = await compile("comparisonScoring.ts"), geometry = await compile("classicPatterns.ts"), registry = await compile("evidenceRegistry.ts");
const settings = await compile("../../../../ui-shared/utils/publicParameterSettings.ts");
const presentation = await compile("comparisonPresentation.ts");
const scoreView = await compile("comparisonScoreView.ts");
const scoreExplanation = await compile("../../../../ui-shared/utils/publicScoreExplanation.ts");
const boxObservation = await compile("../../../../ui-shared/utils/publicBoxObservation.ts");
const readModels = await compile("../../../../ui-shared/adapters/publicReadModels.ts");
const characteristics = await compile("patternPresentation.ts");
const overlay = await compile("patternOverlay.ts");

test("chart state remains neutral when only trend prerequisites are unavailable", () => {
  assert.match(scoreView.comparisonStateLabel({ status: "ok", chartScore: 50, trendScore: null, evidence: [] }), /중립/);
  assert.match(scoreView.comparisonStateLabel({ status: "ok", chartScore: null, trendScore: null, evidence: [] }), /미산출/);
});

test("saved trend pivots without guides render their last two anchors without mutating evidence", () => {
  const points = [0, 1, 2].flatMap(i => [
    { date: `2026-10-0${i * 2 + 1}`, price: 110 + i * 5, label: "고점" },
    { date: `2026-10-0${i * 2 + 2}`, price: 100 + i * 5, label: "저점" },
  ]);
  for (const kind of ["uptrend", "downtrend"]) {
    const match = { id: kind, kind, points, guides: [], trace: points, stage: "structure", direction: "up", asOf: "2026-10-06", knownAt: "2026-10-06", eventDate: "2026-10-06" };
    const before = JSON.stringify(match);
    const rendered = overlay.observedPatternOverlay(match);
    assert.deepEqual(rendered.paths.map(p => p.points), [[points[2], points[4]], [points[3], points[5]]]);
    assert.equal(JSON.stringify(match), before);
  }
});

test("box absence reasons survive detail normalization and do not guess legacy nulls", () => {
  for (const [status, label] of [["not_formed", "박스권 미형성"], ["insufficient_data", "자료 부족"], ["unavailable", "확인 불가"], [undefined, "확인 불가"], ["observed", "확인 불가"]]) {
    const detail = readModels.normalizePublicStockDetail({ code: "006730", name: "sample", box_status: status });
    assert.equal(boxObservation.boxLevelText(detail.box_upper, detail.box_status), label);
    assert.equal(boxObservation.boxLevelText(detail.box_lower, detail.box_status), label);
  }
  assert.equal(boxObservation.boxLevelText(41700, undefined), "41,700원");
  assert.equal(boxObservation.boxLevelText(0, undefined), "확인 불가");
});
test("shared score explanations distinguish missing evidence, zero and normalized quality weights", () => {
  const quality = scoreExplanation.qualityExplanation({ atr: null, vol_ratio: 1.2 }, { atr: 62, vol_ratio: 7 });
  assert.match(quality[0].value, /미관측/);
  assert.match(quality[1].value, /100.0%.*100.0점/);
  assert.deepEqual(scoreExplanation.qualityExplanation({ atr: null, vol_ratio: 1.2 }, { atr: 62, vol_ratio: 7 }, { available: true }), quality);
  const unavailable = { available: false, reason: "필수 관측값 또는 ATR 계산 불가" };
  for (const [atr, qualityScore, observation] of [[0.0002, 99.99, "관측 0.01% 미만"], [0, 0, "관측 0.00%"]]) {
    const rows = scoreExplanation.qualityExplanation({ atr, vol_ratio: null }, { atr: 55, vol_ratio: 45 }, unavailable);
    assert.equal(rows.find(row => row.label === "거래 품질").value, `미산출 · ${unavailable.reason}`);
    assert.equal(rows.find(row => row.label === "14일 변동폭(ATR) 원자료").value, observation);
    assert.equal(rows.find(row => row.label === "거래량 비율 원자료").value, "미관측");
    assert.doesNotMatch(rows.map(row => row.value).join("\n"), /점|비중|반영|재배분|→/);
    // Published invalid rows retain raw quality even though the public total is null.
    const input = { atr, vol_ratio: null, quality_score: qualityScore, total_score: null,
      pattern_name: "WEAK_MIXED", lead_lag_score: 0, lead_lag_status: "insufficient_sample",
      chart_type_score: null, trend_structure_score: null };
    const comparison = { status: "invalid", reason: unavailable.reason, score_effect: "public_comparison_only", chartScore: null, trendScore: null };
    const scores = settings.effectivePublicScore(input, settings.DEFAULT_PUBLIC_PARAMETER_SETTINGS, comparison);
    assert.equal(scores.totalScore, null);
    const normal = scoreExplanation.totalExplanation(scores, settings.DEFAULT_PUBLIC_PARAMETER_SETTINGS);
    const masked = scoreExplanation.totalExplanation(scores, settings.DEFAULT_PUBLIC_PARAMETER_SETTINGS, unavailable);
    assert.equal(masked.find(row => row.label === "거래 품질").value, "미산출");
    assert.match(normal.find(row => row.label === "거래 품질").value, /점.*15.0%/);
    assert.deepEqual(masked.filter(row => row.label !== "거래 품질"), normal.filter(row => row.label !== "거래 품질"));
    for (const custom of [false, true]) {
      const selected = { ...settings.DEFAULT_PUBLIC_PARAMETER_SETTINGS, scoreBasis: "current",
        customActive: { score: custom, anomaly: false },
        ...(custom ? { mainWeights: { lead_lag: 40, chart_type: 10, trend_structure: 25, quality: 25 },
          qualityWeights: { atr: 0, vol_ratio: 100 } } : {}) };
      const current = settings.effectivePublicScore(input, selected, comparison);
      // Custom weights use the missing-volume-only arithmetic (0), not stored quality.
      assert.equal(current.qualityScore, custom ? 0 : qualityScore);
      assert.equal(current.totalScore, custom ? 20 : atr > 0 ? 37.5 : 22.5);
      const currentNormal = scoreExplanation.totalExplanation(current, selected);
      const currentUnavailable = scoreExplanation.totalExplanation(current, selected, unavailable);
      const contribution = currentNormal.find(row => row.label === "거래 품질").value;
      assert.equal(currentUnavailable.find(row => row.label === "거래 품질").value,
        `공개 점수 미산출 · 현재 합산에는 ${contribution} 반영`);
      assert.deepEqual(currentUnavailable.filter(row => row.label !== "거래 품질"), currentNormal.filter(row => row.label !== "거래 품질"));
      assert.deepEqual(scoreExplanation.qualityExplanation(input, selected.qualityWeights, unavailable), rows);
    }
  }
  const rawOnly = scoreExplanation.qualityExplanation({ atr: NaN, vol_ratio: 1.2 }, { atr: 55, vol_ratio: 45 }, { available: false });
  assert.deepEqual(rawOnly.map(row => row.value), ["미산출", "미관측", "관측 1.20배"]);
  const missing = scoreExplanation.penaltyExplanation({}, { anomaly: { ...settings.DEFAULT_PUBLIC_PARAMETER_SETTINGS.anomaly, maxPenalty: 5 } });
  assert.match(missing.find(row => row.label === "현재 감점").value, /미산출/);
  const disabled = scoreExplanation.penaltyExplanation({}, settings.DEFAULT_PUBLIC_PARAMETER_SETTINGS);
  assert.match(disabled.find(row => row.label === "현재 감점").value, /0.0점.*설정/);
  const lead = scoreExplanation.leadLagExplanation({ lead_lag_status: "relationship_unconfirmed", lead_lag_score: 82 });
  assert.match(lead.find(row => row.label === "현재 반영").value, /중립 50/);
  assert.match(lead.find(row => row.label === "선행 \/ 후행 개별 점수").value, /자료 없음/);
  assert.match(scoreExplanation.leadLagExplanation({}).find(row => row.label === "현재 반영").value, /자료 없음.*0.0점 반영/);
});
const candidate = (data, kind) => {
  const matches = []; geometry.collectGeometryCandidates(data, c => { if (c.kind === kind) matches.push(c); });
  assert.ok(matches.length, kind); return matches.at(-1);
};
for (const [kind, definition] of Object.entries(registry.EVIDENCE_REGISTRY)) test(`registered evidence contract: ${kind}`, () => {
  assert.ok(definition.source.startsWith("https://"));
  assert.ok(fixtures[kind], `add a meaningful fixture when registering ${kind}`);
  const data = fixtures[kind], result = api.computeChartComparison(data);
  assert.equal(result.status, "ok");
  assert.ok(result.chartScore >= 0 && result.chartScore <= 100);
  assert.ok(result.trendScore >= 0 && result.trendScore <= 100);
  if (definition.score === "pattern") {
    const c = candidate(data, kind), original = api.evaluateCandidate(data, c);
    assert.ok(original.quality >= 0 && original.quality <= 1);
    assert.equal(Object.keys(original.components).length, 3);
    const known = Math.max(...c.points.map(p => p.known));
    const forming = api.evaluateCandidate(data.slice(0, known + 1), c);
    assert.ok(forming.score >= 30 && forming.score <= 70 || forming.phase !== "forming");
    const anchor = c.points.at(-1).i;
    const cloned = data.map(b => ({ ...b }));
    const direction = definition.expected || 1;
    const boundary = direction === 1 ? c.upper : c.lower;
    const i = Math.max(known, anchor + 1);
    const close = boundary.a + boundary.b * i + direction * .01;
    cloned[i] = { ...cloned[i], open: close, close, high: close + .01, low: close - .01 };
    // Evaluate the same geometry independently of whether the changed data would re-detect it.
    const confirmed = api.evaluateCandidate(cloned.slice(0, i + 1), c);
    assert.ok(["confirmed", "returned"].includes(confirmed.phase), kind);
    {
      const broken = confirmed.failureLevel - direction * 1;
      cloned[i + 1] = { ...cloned[i + 1], date: cloned[i + 1]?.date ?? "2025-05-01", open: broken, close: broken, high: broken + .1, low: broken - .1 };
      const failed = api.evaluateCandidate(cloned.slice(0, i + 2), c);
      assert.equal(failed.phase, "failed"); assert.equal(failed.score, 50);
    }
  }
});
test("W return is alive until second bottom; target/failure are absorbing and IDs stable", () => {
  const c = candidate(w, "double_bottom"), base = api.evaluateCandidate(w, c);
  assert.equal(base.phase, "confirmed");
  const tail = close => ({ date: "2025-05-01", open: close, close, high: close + .1, low: close - .1, volume: 100 });
  const returned = api.evaluateCandidate([...w, tail(base.breakoutLevel - 1)], c);
  assert.equal(returned.phase, "returned"); assert.equal(returned.stagePoints, 25);
  assert.equal(returned.id, base.id); assert.equal(returned.signalDate, base.signalDate);
  const failed = api.evaluateCandidate([...w, tail(base.failureLevel - 1), { ...tail(base.target + 10), date: "2025-05-02" }], c);
  assert.equal(failed.phase, "failed"); assert.equal(failed.score, 50);
  const reached = api.evaluateCandidate([...w, tail(base.target + 1), { ...tail(base.failureLevel - 1), date: "2025-05-02" }], c);
  assert.equal(reached.phase, "reached"); assert.equal(reached.score, 50);
});
test("quality gates all stage credit, null volume cannot strengthen evidence", () => {
  const c = candidate(w, "double_bottom"), full = api.evaluateCandidate(w, c);
  const missing = api.evaluateCandidate(w.map(b => ({ ...b, volume: null })), c);
  assert.equal(missing.volumeBonus, 0); assert.equal(missing.volumeRatio, null);
  assert.ok(Math.abs(missing.contribution - missing.direction * missing.freshness * missing.quality * 40) < 1e-9);
  const enhanced = w.map(b => ({ ...b, volume: b.date === full.breakoutDate ? 150 : 100 }));
  const boosted = api.evaluateCandidate(enhanced, c);
  assert.equal(boosted.volumeBonus, 5);
  assert.ok(Math.abs(boosted.contribution - boosted.quality * boosted.freshness * 45) < 1e-9);
});
test("flag rollback ends the forming event even while inside its descending channel", () => {
  const data = bars([[0, 100], [10, 130], [12, 118], [13, 127], [14, 116], [15, 117], [16, 114.5], [18, 125]], 19);
  const c = { kind: "bull_flag", expected: 1, poleStart: 0, upper: { a: 140, b: -1 }, lower: { a: 130, b: -1 },
    points: [ [10, 130, "high"], [12, 118, "low"], [13, 127, "high"], [14, 116, "low"] ].map(([i, price, side]) => ({ i, price, side, known: i + 2 })) };
  const e = api.evaluateCandidate(data, c);
  assert.equal(e.phase, "failed"); assert.equal(Math.abs(e.contribution), 0); assert.equal(e.breakoutDate, null);
});
test("a pre-break correction-extremum close breach ends both flag directions permanently", () => {
  for (const kind of ["bull_flag", "bear_flag"]) {
    let data = fixtures.bull_flag.map(b => ({ ...b }));
    data[105] = { ...data[105], open: 118.7, close: 118.7, high: 118.8, low: 118.6 };
    if (kind === "bear_flag") data = flip(data);
    const candidates = [];
    geometry.collectGeometryCandidates(data.slice(0, 105), c => { if (c.kind === kind) candidates.push(c); });
    const c = candidates.find(c => c.points.at(-1).i === 102);
    assert.ok(c);
    const before = api.evaluateCandidate(data.slice(0, 105), c);
    assert.equal(before.phase, "forming");
    for (const prefix of [data.slice(0, 106), data]) {
      const e = api.evaluateCandidate(prefix, c);
      assert.equal(e.phase, "failed"); assert.equal(e.score, 50);
      assert.equal(e.breakoutDate, null); assert.equal(e.raw.terminalAt, data[105].date);
    }
  }
});
test("support and resistance reactions remain valid through recognition day +20", () => {
  const source = bars([[0, 102], [12, 102], [13, 100], [14, 101.8], [32, 101.8]], 33);
  for (const sign of [1, -1]) {
    const data = sign === 1 ? source : flip(source), price = sign === 1 ? 100 : 200, side = sign === 1 ? "low" : "high";
    const level = { first: { i: 2, price, known: 5, side }, second: { i: 8, price, known: 11, side }, sign };
    for (const age of [19, 20, 21]) {
      const e = api.evaluateLevel(data.slice(0, 12 + age), level, Array(40).fill(2));
      assert.equal(e.phase, age <= 20 ? "reacted" : "expired");
      assert.ok(Math.abs(e.contribution - (age <= 20 ? sign * 18 : 0)) < 1e-8);
    }
  }
});
test("older selected score evidence remains a characteristic without widening search", () => {
  const base = api.evaluateCandidate(w, candidate(w, "double_bottom"));
  const c = { status: "ok", asOf: w.at(-1).date, evidence: [{ ...base, selected: true, contribution: 15, raw: { ...base.raw, eventAge: 13 } }] };
  const analysis = presentation.comparisonAnalysis(c), options = { ...geometry.DEFAULT_PATTERN_OPTIONS, kind: "double_bottom", recent: 10 };
  assert.equal(geometry.matchingPattern(analysis, options), null);
  const shown = characteristics.characteristicMatches(analysis, options);
  assert.equal(shown.length, 1); assert.equal(shown[0].match.id, base.id);
  assert.equal(shown[0].match.scoreContribution, 15); assert.equal(shown[0].selected, false);
});
test("target reached before recognition is first exposed as terminal, not a backdated signal", () => {
  const c = candidate(w, "double_bottom"), data = w.map(b => ({ ...b }));
  const i = c.points.at(-1).i + 1, known = Math.max(...c.points.map(p => p.known));
  data[i].close = data[i].open = 150; data[i].high = 151; data[i].low = 149;
  const e = api.evaluateCandidate(data.slice(0, known + 1), c);
  assert.equal(e.phase, "reached"); assert.equal(e.score, 50);
  assert.ok(e.breakoutDate < e.knownAt); assert.equal(e.signalDate, e.knownAt);
});
test("head/shoulder, flag channel and pennant opposite-pivot failure landmarks differ", () => {
  for (const kind of ["inverse_head_shoulders", "head_shoulders", "bull_flag", "bear_flag", "bull_pennant", "bear_pennant"]) {
    const data = fixtures[kind], c = candidate(data, kind), e = api.evaluateCandidate(data, c);
    if (!e.breakoutDate) continue;
    const sign = registry.EVIDENCE_REGISTRY[kind].expected;
    const expected = kind.includes("head_shoulders") ? c.points.at(-1).price : kind.includes("pennant")
      ? [...c.points].reverse().find(p => p.side === (sign === 1 ? "low" : "high")).price
      : sign === 1 ? Math.min(...data.slice(c.points[0].i, data.findIndex(b => b.date === e.breakoutDate)).map(b => b.low)) : Math.max(...data.slice(c.points[0].i, data.findIndex(b => b.date === e.breakoutDate)).map(b => b.high));
    assert.equal(e.failureLevel, expected, kind);
  }
});
test("fixed-window cutoff ignores future candles and never fabricates unavailable comparisons", () => {
  const future = [...w, { ...w.at(-1), date: "2026-01-01", close: 999, high: 1000 }];
  assert.deepEqual(api.computeChartComparison(future, w.at(-1).date), api.computeChartComparison(w, w.at(-1).date));
  assert.equal(api.computeChartComparison(w.slice(1)).chartScore, null);
  assert.equal(api.computeChartComparison(w, "2026-01-02").status, "invalid");
  const broken = w.map(b => ({ ...b })); broken[100].low = broken[100].high + 1;
  assert.equal(api.computeChartComparison(broken).status, "invalid");
  for (const e of api.computeChartComparison(w).evidence) assert.ok(e.signalDate >= e.knownAt);
});
test("level proximity, later reaction, opposite-role retest and expiry", () => {
  const level = { first: { i: 2, price: 100, known: 5, side: "low" }, second: { i: 8, price: 100, known: 11, side: "low" }, sign: 1 };
  const source = bars([[0, 101], [12, 101], [13, 100], [14, 102], [15, 104]], 16);
  const atr = Array(40).fill(2);
  assert.equal(api.evaluateLevel(source.slice(0, 14), level, atr).contribution, 0);
  assert.equal(api.evaluateLevel(source.slice(0, 15), level, atr).contribution, 20);
  const set = (data, close) => [...data, { date: `2025-02-${String(data.length).padStart(2, "0")}`, open: close, close, high: close + .1, low: close - .1, volume: 100 }];
  let role = set(source, 98);
  assert.equal(Math.abs(api.evaluateLevel(role, level, atr).contribution), 0);
  role = set(role, 100); assert.equal(Math.abs(api.evaluateLevel(role, level, atr).contribution), 0);
  role = set(role, 98); assert.equal(api.evaluateLevel(role, level, atr).contribution, -20);
  while (role.length < 33) role = set(role, 98);
  assert.equal(api.evaluateLevel(role, level, atr).phase, "expired");
});
test("old highs become support candidates before a separate retest and reaction, with honest captions", () => {
  const level = { first: { i: 2, price: 100, known: 5, side: "high" }, second: { i: 8, price: 100, known: 11, side: "high" }, sign: -1 };
  let data = bars([[0, 98], [12, 98]], 13);
  const append = close => { data.push({ date: `2025-02-${String(data.length).padStart(2, "0")}`, open: close, close, high: close + .1, low: close - .1, volume: 100 }); };
  const evaluate = () => api.evaluateLevel(data, level, Array(40).fill(2));
  append(102);
  let e = evaluate();
  assert.equal(e.kind, "support"); assert.equal(e.contribution, 0);
  assert.match(presentation.evidenceState(e), /지지 전환 후보.*재접촉 대기/);
  const match = presentation.comparisonAnalysis({ status: "ok", asOf: data.at(-1).date, evidence: [e] }).matches[0];
  assert.ok(match.points.every(p => p.label.includes("고점")));
  assert.match(overlay.patternEvidence(match, { candles: data }).compactSummary, /지지 전환 후보/);
  assert.ok(overlay.patternEvidence(match, { candles: data }).observations.some(row => row.label === "가격대의 원래 근거" && row.value.includes("고가로 형성된 저항")));
  assert.ok(overlay.observedPatternOverlay(match, { candles: data }).paths.some(path => path.extension && path.endLabel.includes("지지 전환 후보")));
  append(100); e = evaluate();
  assert.equal(e.contribution, 0); assert.match(presentation.evidenceState(e), /반등 미확인/);
  append(102); e = evaluate();
  assert.equal(e.contribution, 20); assert.match(presentation.evidenceState(e), /지지 전환.*반등 확인/);
  assert.match(presentation.evidenceReason(e), /기존 저항대 상방 돌파.*재접촉.*반등 확인/);
  append(98); e = evaluate();
  assert.equal(e.kind, "resistance"); assert.equal(Math.abs(e.contribution), 0);
  assert.match(presentation.evidenceState(e), /저항 전환 후보.*재접촉 대기/);
});
test("Wilder seed, freshness and max-only aggregation stay bounded", () => {
  const source = Array.from({ length: 15 }, (_, i) => ({ open: 100, close: 100, high: i === 14 ? 114 : 101, low: 99, date: String(i), volume: 100 }));
  const atr = api.wilderATR(source); assert.ok(Math.abs(atr[13] - 2) < 1e-10); assert.ok(Math.abs(atr[14] - 41 / 14) < 1e-10);
  assert.equal(api.freshness(5), 1); assert.equal(api.freshness(20), 0);
  const e = api.evaluateCandidate(w, candidate(w, "double_bottom"));
  const one = api.aggregateEvidence([e], ["pattern"]), many = api.aggregateEvidence([e, { ...e, id: "duplicate" }], ["pattern"]);
  assert.equal(one, many);
  assert.equal(api.aggregateEvidence([{ ...e, kind: "future-display-only", contribution: 50 }], ["pattern"]), 50);
});
test("public score replaces exactly two factors and preserves unavailable instead of legacy fallback", () => {
  const row = { lead_lag_score: 70, trend_structure_score: 80, quality_score: 60, pattern_name: "TIGHT_BASE" };
  const defaults = settings.DEFAULT_PUBLIC_PARAMETER_SETTINGS;
  const baseline = settings.effectivePublicScore(row, { ...defaults, scoreBasis: "current" });
  assert.equal(baseline.chartTypeScore, 90);
  const selected = { ...defaults, scoreBasis: "comparison" };
  assert.equal(defaults.scoreBasis, "comparison");
  assert.equal(settings.effectivePublicScore(row, defaults).totalScore, null);
  assert.equal(settings.effectivePublicScore(row, selected).totalScore, null);
  const newScore = settings.effectivePublicScore(row, selected, { status: "ok", score_effect: "public_comparison_only", chartScore: 50, trendScore: 50 });
  assert.equal(newScore.chartTypeScore, 50); assert.equal(newScore.trendStructureScore, 50);
  assert.equal(newScore.leadLagScore, baseline.leadLagScore); assert.equal(newScore.qualityScore, baseline.qualityScore);
});

test("expired W stays ended across full re-detection, late breakout, target and failure", () => {
  const c = candidate(w, "double_bottom"), known = Math.max(...c.points.map(p => p.known));
  const quiet = (c.points.at(-1).price + c.upper.a) / 2;
  const bar = (i, close) => ({ date: new Date(Date.UTC(2025, 0, i + 1)).toISOString().slice(0, 10), open: close, close, high: close + .1, low: close - .1, volume: 100 });
  const prefix = w.slice(0, known + 1).map(b => ({ ...b }));
  for (let i = known + 1; i <= known + 20; i++) prefix.push(bar(i, quiet));
  const get = data => api.computeChartComparison(data).evidence.find(e => e.kind === "double_bottom" && e.knownAt === w[known].date);
  const ended = get(prefix); assert.ok(ended); assert.equal(ended.phase, "expired");
  for (const close of [c.upper.a + .1, c.upper.a + api.candidateFit(w, c).height + 1, c.points.at(-1).price - 1]) {
    const next = get([...prefix, bar(known + 21, close)]);
    assert.equal(next.id, ended.id); assert.equal(next.phase, "expired"); assert.equal(next.score, 50);
    assert.equal(next.breakoutDate, null); assert.equal(next.raw.terminalAt, ended.raw.terminalAt);
  }
});

test("saved scoring geometry drives the same search stage, date and volume as detail", () => {
  const c = candidate(w, "double_bottom"), initial = api.evaluateCandidate(w, c);
  const close = initial.breakoutLevel - 1;
  const data = [...w, { date: "2025-05-01", open: close, close, high: close + .1, low: close - .1, volume: 100 }];
  const e = api.evaluateCandidate(data, c), comparison = { status: "ok", asOf: data.at(-1).date, evidence: [e], chartScore: e.score, trendScore: 50 };
  const full = presentation.comparisonAnalysis(comparison), summary = presentation.comparisonAnalysis(presentation.withoutComparisonGeometry(comparison));
  for (const analysis of [full, summary]) {
    const match = geometry.matchingPattern(analysis, { ...geometry.DEFAULT_PATTERN_OPTIONS, kind: "double_bottom", stage: "returned", recent: 20 });
    assert.ok(match); assert.equal(match.id, e.id); assert.equal(match.breakoutDate, e.breakoutDate); assert.equal(match.volumeRatio, e.volumeRatio);
    assert.equal(geometry.matchingPattern(analysis, { ...geometry.DEFAULT_PATTERN_OPTIONS, kind: "double_bottom", stage: "confirmed" }), null);
  }
  assert.deepEqual(full.matches[0].points.map(p => p.price), c.points.map(p => p.price));
  assert.ok(full.matches[0].breakout); assert.equal(summary.matches[0].points.length, 0);
  for (const phase of ["failed", "reached", "expired"]) {
    const analysis = presentation.comparisonAnalysis({ ...comparison, evidence: [{ ...e, phase, contribution: 0, score: 50 }] });
    assert.equal(geometry.matchingPattern(analysis, { ...geometry.DEFAULT_PATTERN_OPTIONS, kind: "double_bottom" }), null);
  }
});

test("explanations distinguish no evidence, neutral formation, ended and unavailable", () => {
  const e = api.evaluateCandidate(fixtures.range, candidate(fixtures.range, "range"));
  assert.match(presentation.evidenceReason(e), /돌파 방향 미정 · 현재 기여 0점/);
  assert.match(presentation.evidenceReason({ ...e, phase: "failed" }), /구조 실패/);
  assert.match(presentation.evidenceReason({ ...e, contribution: null }), /미산출/);
  assert.match(presentation.comparisonSummary({ chartScore: 50, evidence: [] }, "pattern"), /근거가 없어/);
  assert.match(presentation.comparisonSummary({ chartScore: 50, evidence: [{ ...e, phase: "expired" }] }, "pattern"), /모두 종료/);
  const none = api.computeChartComparison(bars([[0, 100], [119, 200]]));
  assert.equal(none.chartScore, 50); assert.equal(none.trendScore, 50); assert.equal(none.evidence.length, 0);
  assert.match(presentation.comparisonSummary({ chartScore: 50, evidence: [
    { ...e, selected: true, contribution: 8 }, { ...e, selected: true, contribution: -8 },
  ] }, "pattern"), /상쇄/);
  const rounded = presentation.comparisonSummary({ trendScore: 57.1, evidence: [
    { ...e, bucket: "direction", selected: true, contribution: -3.96, label: "하락" },
    { ...e, bucket: "level", selected: true, contribution: 11.01, label: "지지" },
  ] }, "trend");
  assert.match(rounded, /50 − 4\(하락\) \+ 11\(지지\) ≈ 57.1점/);
  assert.doesNotMatch(rounded, /반올림/);
  const aged = { ...e, phase: "confirmed", direction: 1, quality: .7956174, stagePoints: 40, volumeBonus: .7801837, signalDate: "20260904", breakoutDate: "20260904", knownAt: "20260902", raw: { signalAge: 19 }, freshness: 1 / 15, contribution: 2.163, score: 52.163 };
  assert.match(presentation.evidenceReason(aged), /19거래일 경과/);
  assert.deepEqual(presentation.evidenceContributionSteps(aged), [
    { label: "시간 감소 전", value: "+32.4점" },
    { label: "19거래일 경과", value: "약 30.3점 감소" },
    { label: "현재 기여", value: "+2.2점" },
  ]);
  assert.doesNotMatch(presentation.evidenceContributionPath(aged), /2026|6.7%/);
  assert.match(presentation.evidenceTiming(aged), /2026.09.04 돌파/);
  assert.match(presentation.evidenceReason(aged), /중립 50점 기준 이 모양은 52.2점/);
  assert.equal(presentation.evidenceTiming({ ...aged, phase: "failed" }), "");
  assert.match(presentation.comparisonSummary({ chartScore: 52.2, evidence: [
    { ...e, selected: true, contribution: 2.222, label: "대칭삼각형" },
  ] }, "pattern"), /50 \+ 2.2\(대칭삼각형\) = 52.2점$/);
});

test("ageing reduces a negative deduction; unavailable and ended evidence have no active path", () => {
  const e = { ...api.evaluateCandidate(w, candidate(w, "double_bottom")), direction: -1,
    quality: .5, stagePoints: 20, volumeBonus: 0, phase: "forming", freshness: .8,
    contribution: -8, raw: { signalAge: 8 } };
  assert.deepEqual(presentation.evidenceContributionSteps(e), [
    { label: "시간 감소 전", value: "−10.0점" },
    { label: "8거래일 경과", value: "감점 약 2.0점 감소" },
    { label: "현재 기여", value: "−8.0점" },
  ]);
  const fresh = { ...e, freshness: 1, contribution: -10, raw: { signalAge: 1 } };
  assert.equal(presentation.evidenceContributionSteps(fresh)[1].value, "감소 없음");
  for (const changed of [{ contribution: null }, { quality: null }, { contribution: 0 },
    { phase: "failed" }, { phase: "reached" }, { phase: "expired" }, { bucket: "reaction" }]) {
    assert.deepEqual(presentation.evidenceContributionSteps({ ...e, ...changed }), []);
  }
});

test("score explanation uses strongest positive and negative patterns and distinguishes excluded ones", () => {
  const base = api.evaluateCandidate(w, candidate(w, "double_bottom"));
  const evidence = [
    { ...base, id: "up-strong", contribution: 20, direction: 1, selected: false },
    { ...base, id: "up-weak", contribution: 8, direction: 1, selected: false },
    { ...base, id: "down-strong", kind: "double_top", label: "쌍봉 M", contribution: -10, direction: -1, selected: false },
    { ...base, id: "down-weak", kind: "double_top", label: "쌍봉 M", contribution: -4, direction: -1, selected: false },
  ];
  const chartScore = api.aggregateEvidence(evidence, ["pattern"]);
  assert.equal(chartScore, 60);
  assert.deepEqual(evidence.filter(e => e.selected).map(e => e.id), ["up-strong", "down-strong"]);
  const rows = scoreView.comparisonScoreRows({ status: "ok", chartScore, evidence }, "pattern");
  assert.equal(rows.filter(row => row.label.startsWith("상승 근거")).length, 1);
  assert.equal(rows.filter(row => row.label.startsWith("하락 근거")).length, 1);
  assert.match(rows.find(row => row.label === "추가 반영 없음").value, /^2건/);
});

test("registered patterns retain their actual anchors and family-specific measured targets", () => {
  for (const [kind, definition] of Object.entries(registry.EVIDENCE_REGISTRY)) {
    if (definition.score !== "pattern") continue;
    const data = fixtures[kind], c = candidate(data, kind), e = api.evaluateCandidate(data, c), p = c.points;
    assert.deepEqual(e.geometry.points.map(p => [p.date, p.price]), p.map(p => [data[p.i].date, p.price]), kind);
    const at = (line, i) => line.a + line.b * i;
    const height = definition.evaluator === "double" ? Math.abs(p[1].price - (p[0].price + p.at(-1).price) / 2)
      : definition.evaluator === "shoulders" ? Math.abs(at(c.expected > 0 ? c.upper : c.lower, p[2].i) - p[2].price)
      : ["flag", "pennant"].includes(definition.evaluator) ? Math.abs(p[0].price - data[c.poleStart].close)
      : at(c.upper, p[0].i) - at(c.lower, p[0].i);
    if (kind === "range") { assert.equal(e.direction, 0); assert.equal(e.score, 50); assert.equal(e.target, null); }
    else {
      assert.ok(e.breakoutDate, kind); assert.ok(Math.abs(e.target - (e.breakoutLevel + e.direction * height)) < 1e-8, kind);
      assert.equal(e.geometry.breakout.date, e.breakoutDate);
    }
  }
});
