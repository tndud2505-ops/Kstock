import { test } from 'node:test';
import assert from 'node:assert/strict';
import { priceCaptionYRange } from './chartCaptionLayout.ts';

test('nearby price captions keep price order despite conflicting preferred positions', () => {
  // 2050, 2001, 1935, 1931: the reported multi-overlay inversion.
  const heights = [19, 34, 19, 19];
  const preferred = [420, 435, 468, 342];
  for (const [top, bottom] of [[130, 500], [80, 280]]) {
    let previous;
    const positions = heights.map((height, index) => {
      const { min, max } = priceCaptionYRange(heights, index, top, bottom, previous);
      const y = Math.max(min, Math.min(max, preferred[index]));
      assert.ok(y >= top && y + height <= bottom);
      if (previous !== undefined) assert.ok(y >= previous + 6);
      previous = y + height;
      return y;
    });
    assert.ok(positions[3] > positions[1]);
  }
});

test('dense captions retain bounded, ordered centers without shrinking text', () => {
  const heights = [19, 34, 19, 34, 19, 19, 34, 19];
  let center = -Infinity;
  heights.forEach((height, index) => {
    const { min, max } = priceCaptionYRange(heights, index, 80, 220);
    assert.equal(min, max);
    assert.ok(min >= 80 && min + height <= 220);
    assert.ok(min + height / 2 > center);
    center = min + height / 2;
  });
});
