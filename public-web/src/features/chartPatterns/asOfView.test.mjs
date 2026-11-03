import test from 'node:test';
import assert from 'node:assert/strict';
import { buildSync } from 'esbuild';
import { fileURLToPath } from 'node:url';
const load = async path => {
  const result = buildSync({entryPoints: [fileURLToPath(new URL(path, import.meta.url))], bundle: true, write: false, platform: 'node', format: 'esm', tsconfig: fileURLToPath(new URL('../../../tsconfig.json', import.meta.url))});
  return import(`data:text/javascript;base64,${Buffer.from(result.outputFiles[0].text).toString('base64')}`);
};
const { chartUntil, canViewUntil, nextViewDate, anchoredBy, analyzeAsOf } = await load('./asOfView.ts');
const { aggregateChart } = await load('../../../../ui-shared/components/chartTimeframe.ts');
const { computeChartComparison } = await load('./comparisonScoring.ts');
const { comparisonAnalysis } = await load('./comparisonPresentation.ts');
const cal = {valid_from:'20200101', valid_to:'20301231', closed_dates:[]};
// Weekdays only, so week boundaries follow the real calendar.
const days = []; for (let d = new Date('2026-01-05T00:00:00Z'); days.length < 160; d.setUTCDate(d.getUTCDate() + 1)) if (d.getUTCDay() % 6) days.push(d.toISOString().slice(0, 10).replace(/-/g, ''));
const wave = i => 100 + 12 * Math.sin(i / 6) + i * 0.15;
const candles = days.map((date, i) => ({date, open: wave(i) - 1, high: wave(i) + 2, low: wave(i) - 2, close: wave(i), volume: 1000 + i}));
const chart = {candles, indicator_history: candles.slice(0, 10), foreign_avg: {d20: 1}, foreign_avg_source: 'scan_snapshot', box_upper: 1, box_lower: 1};

test('past-date view keeps only earlier closes and drops later-observed levels', () => {
  const cut = days[100];
  const view = chartUntil(chart, cut);
  assert.equal(view.candles.at(-1).date, cut);
  assert.ok(view.candles.every(bar => bar.date <= cut));
  assert.equal(view.foreign_avg, undefined);
  assert.equal(view.box_upper, undefined);
  assert.equal(chart.candles.length, 160); // source untouched
});

test('weekly view on a mid-week date leaves that week open', () => {
  const wednesday = days.find((d, i) => i > 60 && new Date(`${d.slice(0,4)}-${d.slice(4,6)}-${d.slice(6)}T00:00:00Z`).getUTCDay() === 3);
  const weeks = aggregateChart(chartUntil(chart, wednesday), 'week', cal).candles;
  assert.equal(weeks.at(-1).date, wednesday);
  assert.equal(weeks.at(-1).complete, false);
  assert.equal(weeks.at(-2).complete, true);
});

test('next bar follows the viewed interval and ends at the latest close', () => {
  assert.equal(nextViewDate(chart, days[50], 'day', cal), days[51]);
  assert.equal(nextViewDate(chart, days[50], 'day', cal, 5), days[55]);
  assert.equal(nextViewDate(chart, days[150], 'day', cal, 20), null); // passing the latest close ends replay
  const friday = nextViewDate(chart, days[52], 'week', cal);
  assert.equal(new Date(`${friday.slice(0,4)}-${friday.slice(4,6)}-${friday.slice(6)}T00:00:00Z`).getUTCDay(), 5);
  assert.equal(nextViewDate(chart, days[158], 'day', cal), null);
  assert.equal(canViewUntil(chart, days[18]), false); // too few earlier closes
  assert.equal(canViewUntil(chart, days[19]), true);
  assert.equal(canViewUntil(chart, days[159]), false); // latest close is the normal view
});

test('drawings anchored after the viewed date are excluded', () => {
  const overlay = {paths: [{points: [{date: days[10], price: 1}, {date: days[90], price: 2}]}], marks: [{date: days[20], price: 1}]};
  assert.equal(anchoredBy(overlay, days[90]), true);
  assert.equal(anchoredBy(overlay, days[89]), false);
});

test('past-date shapes equal the published scorer applied to the same prefix', () => {
  const cut = days[130];
  const prefix = candles.filter(bar => bar.date <= cut);
  assert.deepEqual(analyzeAsOf(chartUntil(chart, cut), true, 120), comparisonAnalysis(computeChartComparison(prefix)));
  const later = analyzeAsOf(chart, true, 120);
  assert.ok(analyzeAsOf(chartUntil(chart, cut), true, 120).asOf <= cut);
  assert.equal(later.asOf, days[159]);
});

