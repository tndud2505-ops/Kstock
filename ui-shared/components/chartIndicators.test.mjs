import test from 'node:test';
import assert from 'node:assert/strict';
import { calculateChartIndicators, defaultIndicatorSettings, indicatorPath, validIndicatorConfig } from './chartIndicators.ts';

const candles = (closes) => closes.map((close, i) => ({ date: String(i), close }));
const near = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-8, `${actual} != ${expected}`);
test('Bollinger uses population deviation; width is a percentage; warmup stays missing', () => {
  const settings = defaultIndicatorSettings();
  settings.bb.period = settings.bbw.period = 5;
  const values = calculateChartIndicators(candles([1, 2, 3, 4, 5]), settings);
  assert.equal(values.get('3').upper, null);
  near(values.get('4').middle, 3);
  near(values.get('4').upper, 3 + 2 * Math.sqrt(2));
  near(values.get('4').lower, 3 - 2 * Math.sqrt(2));
  near(values.get('4').bbw, 4 * Math.sqrt(2) / 3 * 100);
});
test('Wilder RSI matches the published initial 14-change worked example', () => {
  const input = candles([44.34,44.09,44.15,43.61,44.33,44.83,45.10,45.42,45.84,46.08,45.89,46.03,45.61,46.28,46.28,46.00]);
  const values = calculateChartIndicators(input, defaultIndicatorSettings());
  assert.equal(values.get('13').rsi, null);
  near(values.get('14').rsi, 70.46413502109705);
  near(values.get('15').rsi, 66.24961855355505);
});
test('MACD and signal use separately seeded EMAs with explicit warmup', () => {
  const settings = defaultIndicatorSettings();
  Object.assign(settings.macd, { fast: 2, slow: 3, signal: 2 });
  const values = calculateChartIndicators(candles([10, 12, 11, 15, 14, 18]), settings);
  assert.equal(values.get('1').macd, null);
  assert.equal(values.get('2').signal, null);
  near(values.get('3').macd, 2 / 3);
  near(values.get('3').signal, 1 / 3);
  near(values.get('5').macd, 95 / 108);
  near(values.get('5').signal, 115 / 162);
  near(values.get('5').histogram, 55 / 324);
});
test('Flat prices are finite, gaps restart warmup, and paths do not bridge gaps', () => {
  const settings = defaultIndicatorSettings();
  const values = calculateChartIndicators(candles([...Array(40).fill(10), null, ...Array(10).fill(10)]), settings);
  assert.equal(values.get('39').rsi, 50);
  assert.equal(values.get('39').bbw, 0);
  assert.equal(values.get('39').histogram, 0);
  for (const value of Object.values(values.get('50'))) assert.equal(value, null);
  assert.equal(indicatorPath([{x:0,value:1},{x:1,value:null},{x:2,value:2}], (v) => v), 'M0.00,1.00 M2.00,2.00');
});
test('Appending future candles does not rewrite past values or mutate the source', () => {
  const input = candles(Array.from({length:90}, (_, i) => 100 + i / 3 + Math.sin(i) * 5));
  const original = structuredClone(input), settings = defaultIndicatorSettings();
  const full = calculateChartIndicators(input, settings), prefix = calculateChartIndicators(input.slice(0, 60), settings);
  for (const [date, value] of prefix) assert.deepEqual(full.get(date), value);
  assert.deepEqual(input, original);
  assert.equal(validIndicatorConfig({...settings.macd, fast: 26, slow: 12}), false);
  assert.equal(validIndicatorConfig({...settings.bb, period: 2.5}), false);
});
