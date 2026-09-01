import test from "node:test";
import assert from "node:assert/strict";

import {
  buildRsLeaderboardModel,
  buildRsMomentumGroups,
} from "../../../ui-shared/lib/rsLeaderboard.mjs";
import {
  DEFAULT_RS_SCORE_SETTINGS,
  buildRsDisplayScoreMap,
  computeRsScoreFromComponents,
} from "../../../ui-shared/utils/rsScoreSettings.mjs";

const rows = [
  {
    code: "AAA",
    name: "알파",
    group_key: "semiconductor",
    rs_score: 92,
    rs_gap: 0,
    similarity: 1,
    leader_code: "AAA",
    leader_name: "알파",
    primary_chart_state: "UP_CHANNEL",
    total_score: 81,
    pattern_score: 76,
    quality_score: 61,
    signal_state: "BULLISH_CANDIDATE",
    signal_reasons: ["저장 RS 92", "업종 리더"],
    action_hint: "No action",
    scanned_at: "2026-07-03T09:00:00+09:00",
  },
  {
    code: "BBB",
    name: "베타",
    group_key: "semiconductor",
    rs_score: 84,
    rs_gap: 8,
    similarity: 0.74,
    leader_code: "AAA",
    leader_name: "알파",
    primary_chart_state: "TIGHT_BASE",
    total_score: 74,
    pattern_score: 68,
    quality_score: 57,
    signal_state: "BULLISH_CANDIDATE",
    signal_reasons: ["저장 RS 84", "추종 후보"],
    action_hint: "No action",
    scanned_at: "2026-07-03T09:00:00+09:00",
  },
  {
    code: "EEE",
    name: "엡실론",
    group_key: "semiconductor",
    rs_score: 70,
    rs_gap: 22,
    similarity: 0.9,
    leader_code: "AAA",
    leader_name: "알파",
    primary_chart_state: "WEAK_MIXED",
    total_score: 65,
    pattern_score: 96,
    quality_score: 54,
    gap20: 1.5,
    gap60: 2,
    atr: 1,
    vol_ratio: 1.2,
    signal_state: "BULLISH_CANDIDATE",
    signal_reasons: ["차트 점수 96", "후발 후보"],
    action_hint: "No action",
    scanned_at: "2026-07-03T09:00:00+09:00",
  },
  {
    code: "CCC",
    name: "감마",
    group_key: "battery",
    rs_score: 88,
    rs_gap: 0,
    similarity: 1,
    leader_code: "CCC",
    leader_name: "감마",
    primary_chart_state: "BREAKOUT_READY",
    total_score: 79,
    pattern_score: 72,
    quality_score: 63,
    signal_state: "BULLISH_CANDIDATE",
    signal_reasons: ["저장 RS 88", "거래량 동반"],
    action_hint: "No action",
    scanned_at: "2026-07-03T09:00:00+09:00",
  },
  {
    code: "DDD",
    name: "델타",
    group_key: "battery",
    rs_score: 49,
    rs_gap: 39,
    similarity: 0.22,
    leader_code: "CCC",
    leader_name: "감마",
    primary_chart_state: "BREAKOUT_READY",
    total_score: 46,
    pattern_score: 38,
    quality_score: 52,
    signal_state: "NEUTRAL",
    signal_reasons: ["저장 RS 49", "유사도 부족"],
    action_hint: "No action",
    scanned_at: "2026-07-03T09:00:00+09:00",
  },
];

test("RS score uses only leader gap and similarity with default 70/30 weights", () => {
  const score = computeRsScoreFromComponents(
    {
      rsGap: 8,
      maxRsGap: 22,
      similarity: 0.74,
      trendScore: 0,
    },
    DEFAULT_RS_SCORE_SETTINGS,
  );
  const sameScoreWithDifferentTrend = computeRsScoreFromComponents(
    {
      rsGap: 8,
      maxRsGap: 22,
      similarity: 0.74,
      trendScore: 100,
    },
    DEFAULT_RS_SCORE_SETTINGS,
  );

  assert.equal(score, 27.8);
  assert.equal(sameScoreWithDifferentTrend, score);
  assert.equal(
    computeRsScoreFromComponents(
      {
        rsGap: 10,
        maxRsGap: 100,
        similarity: 0.8,
        trendScore: 0,
      },
      DEFAULT_RS_SCORE_SETTINGS,
    ),
    31,
  );
  assert.equal(
    computeRsScoreFromComponents(
      {
        rsGap: 0,
        maxRsGap: 100,
        similarity: 1,
        trendScore: 100,
      },
      DEFAULT_RS_SCORE_SETTINGS,
    ),
    30,
  );
});

test("buildRsLeaderboardModel uses raw gap points instead of making group tops score 100", () => {
  const result = buildRsLeaderboardModel(rows, {
    heroLimit: 0,
    groupLimit: 5,
    followerLimit: 5,
    laggardLimit: 5,
    rsSettings: DEFAULT_RS_SCORE_SETTINGS,
  });

  assert.deepEqual(
    result.groupLeaders.map((item) => item.code),
    ["AAA", "CCC"],
  );

  const semiconductor = result.groupLeaders.find((item) => item.groupKey === "semiconductor");
  assert.ok(semiconductor);
  assert.equal(semiconductor.followerCode, "EEE");
  assert.equal(semiconductor.followerRsScore, 42.4);
  assert.equal(semiconductor.followerLeaderGap, 22);
  assert.equal(semiconductor.followerSimilarity, 0.9);
  assert.equal(semiconductor.followerVerdictLabel, "추종 가능");
  assert.equal(semiconductor.members[0].followerVerdictLabel, "리더");
  assert.equal(semiconductor.members[1].code, "EEE");
  assert.equal(semiconductor.members[1].rsScore, 42.4);
  assert.equal(semiconductor.members[1].storedRsScore, 70);
  assert.equal(semiconductor.members[2].rsScore, 27.8);
  assert.equal(semiconductor.members[2].followerVerdictLabel, "관찰");

  const battery = result.groupLeaders.find((item) => item.groupKey === "battery");
  assert.ok(battery);
  assert.equal(battery.followerCode, "DDD");
  assert.equal(battery.followerVerdictLabel, "약세 후발");
  assert.equal(battery.members[1].rsScore, 33.9);

  assert.deepEqual(
    result.followerCandidates.map((item) => item.code),
    [],
  );
  assert.deepEqual(
    result.laggards.map((item) => item.code),
    ["DDD"],
  );

  const displayScoreMap = buildRsDisplayScoreMap(rows, DEFAULT_RS_SCORE_SETTINGS);
  assert.equal(displayScoreMap.get("EEE"), 42.4);
  assert.equal(displayScoreMap.get("DDD"), 33.9);
  assert.notEqual(displayScoreMap.get("EEE"), 100);
});

test("missing RS components keep stored scores and never manufacture a leader gap", () => {
  const missingComponentRows = [
    {
      code: "LEAD",
      name: "원자료리더",
      group_key: "steel",
      rs_score: 30,
      rs_gap: null,
      rs_value: null,
      similarity: 1,
      leader_code: null,
      leader_name: null,
    },
    {
      code: "FOLLOW",
      name: "원자료후발",
      group_key: "steel",
      rs_score: 73.6,
      rs_gap: null,
      rs_value: null,
      similarity: 0.1211,
      leader_code: null,
      leader_name: null,
    },
  ];

  const result = buildRsLeaderboardModel(missingComponentRows, {
    heroLimit: 0,
    groupLimit: 5,
    followerLimit: 5,
    laggardLimit: 5,
    rsSettings: DEFAULT_RS_SCORE_SETTINGS,
  });

  assert.equal(result.groupLeaders[0].code, "LEAD");
  assert.equal(result.groupLeaders[0].leaderGap, null);
  const follower = result.groupLeaders[0].members.find((item) => item.code === "FOLLOW");
  assert.ok(follower);
  assert.equal(follower.rsScore, 73.6);
  assert.equal(follower.leaderGap, null);
  assert.equal(follower.followerVerdictLabel, "원자료 미관측");

  const displayScoreMap = buildRsDisplayScoreMap(missingComponentRows, DEFAULT_RS_SCORE_SETTINGS);
  assert.equal(displayScoreMap.get("LEAD"), 30);
  assert.equal(displayScoreMap.get("FOLLOW"), 73.6);
});

test("industry momentum rows preserve backend scores and ignore legacy gap leadership", () => {
  const momentumRows = [
    {
      code: "NEW1",
      name: "새주도주",
      group_key: "legacy-risk-group",
      rs_industry_key: "semiconductor_electronics",
      rs_industry_label: "반도체·전자",
      rs_model_version: "group-laggard-follow-pit-v1",
      rs_score: 10,
      rs_gap: 80,
      similarity: 1,
      leader_code: "OLD1",
      industry_momentum_score: 83.25,
      stock_leadership_score: 91.75,
      stock_return_20d: 18.5,
      stock_return_60d: 32.0,
      industry_return_20d: 9.5,
      industry_return_60d: 17.0,
      industry_breadth_20d: 66.7,
      volume_confirmation_score: 80,
      leader_confidence: 72.5,
      vol_ratio: 1.2,
    },
    {
      code: "OLD1",
      name: "구형리더",
      group_key: "legacy-risk-group",
      rs_industry_key: "semiconductor_electronics",
      rs_industry_label: "반도체·전자",
      rs_model_version: "group-laggard-follow-pit-v1",
      rs_score: 99,
      rs_gap: 0,
      similarity: 1,
      leader_code: "OLD1",
      industry_momentum_score: 83.25,
      stock_leadership_score: 70.25,
      stock_return_20d: 10.0,
      stock_return_60d: 20.0,
      industry_return_20d: 9.5,
      industry_return_60d: 17.0,
      industry_breadth_20d: 66.7,
      volume_confirmation_score: 100,
      leader_confidence: 72.5,
      vol_ratio: 1.2,
    },
  ];

  const [group] = buildRsMomentumGroups(momentumRows);
  assert.equal(group.groupKey, "semiconductor_electronics");
  assert.equal(group.leader.code, "NEW1");
  assert.equal(group.leader.industryMomentumScore, 83.25);
  assert.equal(group.leader.stockLeadershipScore, 91.75);
  assert.equal(group.leader.leaderConfidence, 72.5);
});
