import { test } from 'node:test';
import assert from 'node:assert/strict';
import { measureChartRange } from './chartMeasurement.ts';

const candles = [{ date: '20261016' }, { date: '20261019' }, { date: '20261020' }];
const anchor = (date, price) => ({ date, price });
test('selection order changes the reference price; holidays add days, not bars', () => {
  const start = anchor('20261016', 100), end = anchor('2026-10-20', 120);
  const forward = measureChartRange(start, end, candles);
  assert.deepEqual(forward, { priceChange: 20, percentChange: 20, barIntervals: 2, calendarDays: 4, includesIncomplete: false });
  const reverse = measureChartRange(end, start, candles);
  assert.equal(reverse.priceChange, -20);
  assert.ok(Math.abs(reverse.percentChange - (-100 / 6)) < 1e-8);
  assert.equal(reverse.barIntervals, 2);
  assert.equal(reverse.calendarDays, 4);
});
test('same-bar price range has zero elapsed time, and identical endpoints give zero', () => {
  assert.equal(measureChartRange(anchor('20261019', 100), anchor('20261019', 110), candles).percentChange, 10);
  assert.equal(measureChartRange(anchor('20261019', 100), anchor('20261019', 110), candles).barIntervals, 0);
  const point = anchor('20261019', 100);
  assert.equal(measureChartRange(point, point, candles).calendarDays, 0);
  assert.equal(measureChartRange(point, point, candles).priceChange, 0);
});
test('weekly/monthly count actual bars and mark a partially observed period', () => {
  for (const dates of [['20261016', '20261023'], ['20260930', '20261023']]) {
    const bars = [{ date: dates[0], complete: true }, { date: dates[1], complete: false }];
    const value = measureChartRange(anchor(dates[0], 1000), anchor(dates[1], 900), bars);
    assert.equal(value.barIntervals, 1);
    assert.equal(value.calendarDays, dates[0] === '20260930' ? 23 : 7);
    assert.equal(value.includesIncomplete, true);
  }
});
test('absent endpoints, invalid dates and invalid prices remain unavailable', () => {
  for (const price of [0, -10, NaN, Infinity]) assert.equal(measureChartRange(anchor('20261016', price), anchor('20261020', 100), candles), null);
  assert.equal(measureChartRange(anchor('20261017', 100), anchor('20261020', 100), candles), null);
  assert.equal(measureChartRange(anchor('20260230', 100), anchor('20261020', 100), [...candles, { date: '20260230' }]), null);
});
