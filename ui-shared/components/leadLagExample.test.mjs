import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const requirePublic = createRequire(new URL('../../public-web/package.json', import.meta.url));
const { buildSync } = requirePublic('esbuild');
const compiled = buildSync({
  entryPoints: [fileURLToPath(new URL('./leadLagExample.ts', import.meta.url))],
  bundle: true,
  write: false,
  platform: 'node',
  format: 'esm',
});
const { buildLeadLagExample } = await import(
  `data:text/javascript;base64,${Buffer.from(compiled.outputFiles[0].text).toString('base64')}`
);

test('preserves measured R after lag alignment without inventing missing inputs', () => {
  const example = buildLeadLagExample(4, 0.206007);
  assert.ok(example);
  const { leader, follower, lag, correlation } = example;
  assert.equal(lag, 4);
  assert.equal(correlation, 0.206007);
  assert.equal(leader.length, 24);
  assert.equal(follower.length, leader.length);
  assert.deepEqual(buildLeadLagExample(lag, correlation), example);

  // The UI shifts coordinates, not samples: align every follower tick back by lag.
  const followerByTick = new Map(follower.map((value, i) => [i + lag, value]));
  const alignedFollower = leader.map((_, i) => followerByTick.get(i + lag));
  assert.deepEqual(alignedFollower, follower);
  const mean = (values) => values.reduce((sum, value) => sum + value, 0) / values.length;
  const leaderMean = mean(leader);
  const followerMean = mean(alignedFollower);
  const leaderVariance = mean(leader.map((value) => (value - leaderMean) ** 2));
  const followerVariance = mean(alignedFollower.map((value) => (value - followerMean) ** 2));
  const covariance = mean(leader.map(
    (value, i) => (value - leaderMean) * (alignedFollower[i] - followerMean),
  ));
  const measured = covariance / Math.sqrt(leaderVariance * followerVariance);
  assert.ok(Math.abs(measured - correlation) < 1e-12, `aligned Pearson R: ${measured}`);
  assert.ok(Math.abs(leaderMean) < 1e-12);
  assert.ok(Math.abs(followerMean) < 1e-12);
  assert.ok(Math.abs(leaderVariance - 1) < 1e-12);
  assert.ok(Math.abs(followerVariance - 1) < 1e-12);
  assert.notDeepEqual(follower, leader);
  assert.notDeepEqual(follower, leader.map((value) => -value));

  assert.equal(buildLeadLagExample(4), null);
  assert.equal(buildLeadLagExample(4, null), null);
  assert.equal(buildLeadLagExample(4, NaN), null);
  assert.equal(buildLeadLagExample(4, 1.01), null);
  assert.equal(buildLeadLagExample(6, correlation), null);
  assert.equal(buildLeadLagExample(1.5, correlation), null);
  assert.equal(buildLeadLagExample(4, correlation, 2), null);
});
