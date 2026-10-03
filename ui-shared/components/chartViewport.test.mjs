import { test } from 'node:test';
import assert from 'node:assert/strict';
import { anchoredChartViewport } from './chartViewport.ts';

test('pinch preserves the bar under the fingers while zooming and moving', () => {
  const total = 300, initialCount = 120, offset = 35, fraction = 0.4;
  const anchor = total - initialCount - offset + fraction * initialCount - 0.5;
  for (const [count, nextFraction] of [[60, 0.4], [80, 0.6], [160, 0.5]]) {
    const next = anchoredChartViewport(total, count, anchor, nextFraction);
    const observed = total - next.count - next.offset + nextFraction * next.count - 0.5;
    assert.ok(Math.abs(anchor - observed) <= 0.5, `${anchor} vs ${observed}`);
  }
});
test('pinch clamps at actual history boundaries without inventing candles', () => {
  assert.deepEqual(anchoredChartViewport(120, 60, 0, 1), {count: 60, offset: 60});
  assert.deepEqual(anchoredChartViewport(120, 60, 119, 0), {count: 60, offset: 0});
  assert.deepEqual(anchoredChartViewport(75, 240, 74, 0.5), {count: 75, offset: 0});
});
