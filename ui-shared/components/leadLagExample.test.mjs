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
const { buildLeadLagExample, buildLeadLagStateExample, selectLeadLagFollowEvents } = await import(
  `data:text/javascript;base64,${Buffer.from(compiled.outputFiles[0].text).toString('base64')}`
);

const states = [
  'leader', 'waiting', 'reaction_start', 'caught_up',
  'relationship_unconfirmed', 'relationship_departed', 'insufficient_sample',
];

function pearson(a, b) {
  const aMean = a.reduce((sum, value) => sum + value, 0) / a.length;
  const bMean = b.reduce((sum, value) => sum + value, 0) / b.length;
  let covariance = 0;
  let aVariance = 0;
  let bVariance = 0;
  a.forEach((value, i) => {
    covariance += (value - aMean) * (b[i] - bMean);
    aVariance += (value - aMean) ** 2;
    bVariance += (b[i] - bMean) ** 2;
  });
  return covariance / Math.sqrt(aVariance * bVariance);
}

// The first observation is a daily increment from the common pre-chart zero.
function increments(path) {
  return path.map((value, i) => value - (i ? path[i - 1] : 0));
}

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

test('state paths preserve exact aligned R continuously on one present-ending calendar', () => {
  const checkEvents = (example, limit = 2) => {
    const events = selectLeadLagFollowEvents(example, limit);
    const { leaderPath, followerPath, lag, recentStart, correlation } = example;
    assert.ok(events.length <= limit);
    if (correlation <= 0) assert.deepEqual(events, []);
    events.forEach((event, index) => {
      const { start, end, direction } = event;
      assert.ok(Number.isInteger(start) && Number.isInteger(end));
      assert.ok(start >= 1 && end >= start + 1);
      assert.ok(end < example.leader.length && end + lag < recentStart);
      assert.ok(direction === 'up' || direction === 'down');
      const sign = direction === 'up' ? 1 : -1;
      for (let i = start; i <= end; i += 1) {
        assert.ok(sign * (leaderPath[i] - leaderPath[i - 1]) > 0);
        assert.ok(sign * (followerPath[i + lag] - followerPath[i + lag - 1]) > 0);
      }
      for (const other of events.slice(0, index)) {
        assert.ok(end + lag < other.start || other.end + lag < start);
      }
    });
    return events;
  };
  const check = (lag, r, state, size = 40) => {
    const example = buildLeadLagStateExample(lag, r, state, size);
    assert.ok(example, `${state}, lag=${lag}, R=${r}, size=${size}`);
    assert.deepEqual(buildLeadLagStateExample(lag, r, state, size), example);
    const { leader, follower, leaderPath, followerPath, recentStart } = example;
    assert.equal(example.lag, lag);
    assert.equal(example.correlation, r);
    assert.equal(leader.length, size);
    assert.equal(follower.length, size);
    assert.equal(leaderPath.length, size + lag);
    assert.equal(followerPath.length, leaderPath.length);
    assert.deepEqual(followerPath.slice(0, lag), Array(lag).fill(null));
    assert.ok([...leader, ...follower, ...leaderPath, ...followerPath.slice(lag)].every(Number.isFinite));
    assert.equal(recentStart, leaderPath.length - Math.min(8, size));
    // Neutral history is identical across states; a recent response must never
    // force compensating historic drift. Paired endpoints may be nonzero.
    const responseStart = size - Math.min(8, Math.floor(size / 3));
    const neutral = buildLeadLagStateExample(lag, r, 'waiting', size);
    assert.deepEqual(follower.slice(0, responseStart), neutral.follower.slice(0, responseStart));
    assert.ok(Math.abs(followerPath[lag + responseStart - 1]) < 1e-10);
    assert.ok(Math.abs(leaderPath[size - 1] - followerPath.at(-1)) < 1e-10);
    const measured = pearson(leader, follower);
    assert.ok(Math.abs(measured - r) < 1e-10, `${state}, lag=${lag}, R=${r}: ${measured}`);

    // Reconstruct DAILY returns from the plotted cumulative paths. The newest
    // lag leader ticks end now but must never enter historical paired Pearson R.
    const plottedLeader = increments(leaderPath).slice(0, size);
    const plottedFollower = increments(followerPath.slice(lag));
    plottedLeader.forEach((value, i) => assert.ok(Math.abs(value - leader[i]) < 1e-12));
    plottedFollower.forEach((value, i) => assert.ok(Math.abs(value - follower[i]) < 1e-12));
    assert.ok(Math.abs(pearson(plottedLeader, plottedFollower) - r) < 1e-10);
    checkEvents(example);
    return example;
  };
  for (const state of states) {
    for (let lag = 1; lag <= 5; lag += 1) {
      for (let step = -20; step <= 20; step += 1) {
        const r = step / 20;
        const example = check(lag, r, state);
        // A value between the requested grid points must not snap to a preset.
        if (step >= 0 && step < 20) {
          const next = buildLeadLagStateExample(lag, r + 1e-7, state);
          assert.notDeepEqual(next.leader, example.leader);
          assert.ok(Math.max(...next.leader.map((value, i) => Math.abs(value - example.leader[i]))) < 1e-4);
        }
      }
      for (const size of [3, 4, 8, 24, 57]) {
        for (const r of [-1, -0.73, 0, 0.95, 1]) check(lag, r, state, size);
      }
    }
  }
  const reported = check(1, 0.23, 'leader');
  const reportedEvents = checkEvents(reported);
  assert.ok(reportedEvents.length > 0, 'reported low-R fixture has a genuine matched movement');
  assert.equal(reportedEvents[0].direction, 'up');
  for (const limit of [0, 1, 4]) checkEvents(reported, limit);
});

test('state endings communicate waiting, response and catch-up without fabricating missing R', () => {
  const waiting = buildLeadLagStateExample(3, 0.7, 'waiting');
  assert.ok(waiting.follower.slice(-8).every((value) => value === 0));
  assert.ok(waiting.followerPath.slice(-8).every((value) => value === waiting.followerPath.at(-1)));
  assert.ok(waiting.leaderPath.at(-1) > waiting.leaderPath.at(-4));
  assert.ok(waiting.leaderPath.at(-1) > waiting.followerPath.at(-1));

  const starting = buildLeadLagStateExample(3, 0.7, 'reaction_start');
  assert.ok(starting.follower.at(-1) > starting.follower.at(-4));
  assert.ok(starting.follower.at(-4) > 0);
  assert.ok(starting.followerPath.at(-1) > starting.followerPath.at(-4));
  assert.ok(starting.leaderPath.at(-1) > starting.followerPath.at(-1));

  const caughtUp = buildLeadLagStateExample(3, 0.7, 'caught_up');
  const gaps = caughtUp.followerPath.slice(3).map((value, i) => caughtUp.leaderPath[i + 3] - value);
  assert.ok(Math.max(...gaps.slice(0, -3)) > 1);
  assert.ok(Math.abs(gaps.at(-1)) < 0.2 * Math.max(...gaps));
  assert.ok(caughtUp.followerPath.at(-1) > caughtUp.followerPath.at(-4));

  const departed = buildLeadLagStateExample(3, 0.7, 'relationship_departed');
  assert.ok(pearson(departed.leader.slice(0, -8), departed.follower.slice(0, -8)) > 0.9);
  assert.ok(departed.followerPath.at(-1) < departed.followerPath.at(-8));
  assert.ok(departed.leaderPath.at(-1) > departed.leaderPath.at(-4));
  const perfect = buildLeadLagStateExample(3, 1, 'relationship_departed');
  assert.ok(Math.abs(pearson(perfect.leader.slice(-8), perfect.follower.slice(-8)) - 1) < 1e-10);

  for (const state of states) {
    for (const r of [undefined, null, NaN, Infinity, -Infinity, -1.01, 1.01, '0.7']) {
      assert.equal(buildLeadLagStateExample(3, r, state), null);
    }
    for (const lag of [undefined, null, 0, 6, 1.5, NaN, Infinity]) {
      assert.equal(buildLeadLagStateExample(lag, 0.7, state), null);
    }
    for (const size of [null, 0, 2, 3.5, NaN, Infinity]) {
      assert.equal(buildLeadLagStateExample(3, 0.7, state, size), null);
    }
  }
  assert.equal(buildLeadLagStateExample(3, 0.7, 'unknown'), null);
  assert.equal(buildLeadLagStateExample(3, 0.7, null), null);
});
