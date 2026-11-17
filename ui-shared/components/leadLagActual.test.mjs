import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const requirePublic = createRequire(new URL('../../public-web/package.json', import.meta.url));
const { buildSync } = requirePublic('esbuild');
const compiled = buildSync({
  entryPoints: [fileURLToPath(new URL('./leadLagActual.ts', import.meta.url))],
  bundle: true,
  write: false,
  platform: 'node',
  format: 'esm',
});
const { buildLeadLagActualSeries } = await import(
  `data:text/javascript;base64,${Buffer.from(compiled.outputFiles[0].text).toString('base64')}`
);

test('keeps raw daily returns on the last 120 union dates without bridging missing sessions', () => {
  const dates = Array.from({ length: 126 }, (_, i) => new Date(Date.UTC(2026, 0, i + 1)).toISOString().slice(0, 10));
  const leader = { candles: dates.flatMap((date, i) => i === 123 ? [] : [{ date: date.replaceAll('-', ''), close: 100 + 2 * i }]).reverse() };
  const follower = { candles: dates.flatMap((date, i) => i === 122 ? [] : [{ date, close: 200 - i }]) };
  const original = structuredClone({ leader, follower });
  const series = buildLeadLagActualSeries(leader, follower);
  assert.deepEqual(series.dates, dates.slice(-120));
  for (let i = 0; i < series.dates.length; i++) {
    const day = i + 6;
    if (day === 123 || day === 124) assert.equal(series.leader[i], null);
    else assert.ok(Math.abs(series.leader[i] - 200 / (100 + 2 * (day - 1))) < 1e-10);
    if (day === 122 || day === 123) assert.equal(series.follower[i], null);
    else assert.ok(Math.abs(series.follower[i] + 100 / (200 - (day - 1))) < 1e-10);
  }
  assert.deepEqual({ leader, follower }, original);
});

test('preserves bad-price gaps and rejects ambiguous dates or insufficient paired returns', () => {
  const chart = (closes) => ({ candles: closes.map((close, i) => ({ date: `202611${String(i + 1).padStart(2, '0')}`, close })) });
  const good = chart([100, 110, 120, 130, 140, 150, 160, 170, 180, 190]);
  const bad = chart([100, 110, null, 130, 140, 0, Infinity, -1, 180, 190]);
  const series = buildLeadLagActualSeries(good, bad);
  assert.equal(series.leader[0], null);
  assert.deepEqual(series.follower.map(value => value === null), [true, false, true, true, false, true, true, true, true, false]);
  assert.ok(series.follower.filter(value => value !== null).every(Number.isFinite));
  assert.throws(() => buildLeadLagActualSeries(good, chart([1, 2])), /2개 이상/);
  // Old paired returns cannot satisfy the minimum for the displayed window.
  const oldAndUnpaired = { candles: Array.from({ length: 125 }, (_, i) => ({
    date: new Date(Date.UTC(2026, 10, i + 1)).toISOString().slice(0, 10), close: i < 3 ? 100 + i : null,
  })) };
  assert.throws(() => buildLeadLagActualSeries(oldAndUnpaired, oldAndUnpaired), /2개 이상/);
  assert.throws(() => buildLeadLagActualSeries(good, { candles: [{ date: '20260230', close: 1 }] }), /날짜/);
  assert.throws(() => buildLeadLagActualSeries(good, {
    candles: [{ date: '20261101', close: 1 }, { date: '2026-11-01', close: 2 }],
  }), /날짜/);
});
