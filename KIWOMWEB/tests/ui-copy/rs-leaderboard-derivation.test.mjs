import test from "node:test";
import assert from "node:assert/strict";

import {
  buildRsLeaderboardModel,
} from "../../../ui-shared/lib/rsLeaderboard.mjs";

const rows = [
  {
    code: "AAA",
    name: "알파",
    group_key: "semiconductor",
    rs_score: 92,
    total_score: 81,
    pattern_score: 76,
    quality_score: 61,
    signal_state: "BULLISH_CANDIDATE",
    signal_reasons: ["RS 점수 92", "돌파 직전"],
    action_hint: "No action",
    scanned_at: "2026-07-03T09:00:00+09:00",
  },
  {
    code: "BBB",
    name: "베타",
    group_key: "semiconductor",
    rs_score: 84,
    total_score: 74,
    pattern_score: 68,
    quality_score: 57,
    signal_state: "BULLISH_CANDIDATE",
    signal_reasons: ["RS 점수 84", "눌림 후보"],
    action_hint: "No action",
    scanned_at: "2026-07-03T09:00:00+09:00",
  },
  {
    code: "CCC",
    name: "감마",
    group_key: "battery",
    rs_score: 88,
    total_score: 79,
    pattern_score: 72,
    quality_score: 63,
    signal_state: "BULLISH_CANDIDATE",
    signal_reasons: ["RS 점수 88", "거래량 동반"],
    action_hint: "No action",
    scanned_at: "2026-07-03T09:00:00+09:00",
  },
  {
    code: "DDD",
    name: "델타",
    group_key: "battery",
    rs_score: 49,
    total_score: 46,
    pattern_score: 38,
    quality_score: 52,
    signal_state: "NEUTRAL",
    signal_reasons: ["RS 점수 49", "약세 혼합"],
    action_hint: "No action",
    scanned_at: "2026-07-03T09:00:00+09:00",
  },
];

test("buildRsLeaderboardModel derives hero leaders, group leaders, followers, and laggards", () => {
  const result = buildRsLeaderboardModel(rows, {
    heroLimit: 3,
    groupLimit: 5,
    followerLimit: 5,
    laggardLimit: 5,
  });

  assert.equal(result.heroLeaders.length, 3);
  assert.deepEqual(
    result.heroLeaders.map((item) => item.code),
    ["AAA", "CCC", "BBB"],
  );
  assert.deepEqual(
    result.groupLeaders.map((item) => item.code),
    ["AAA", "CCC"],
  );
  assert.equal(result.groupLeaders[0].groupLabel, "semiconductor");
  assert.equal(result.groupLeaders[0].followerCode, "BBB");
  assert.equal(result.groupLeaders[1].followerCode, "DDD");
  assert.deepEqual(
    result.followerCandidates.map((item) => item.code),
    ["BBB"],
  );
  assert.deepEqual(
    result.laggards.map((item) => item.code),
    ["DDD"],
  );
});
