import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import {
  buildRsLeaderboardModel,
} from "../../../ui-shared/lib/rsLeaderboard.mjs";
import {
  DEFAULT_RS_SCORE_SETTINGS,
  buildRsDisplayScoreMap,
  computeRsScoreFromComponents,
} from "../../../ui-shared/utils/rsScoreSettings.mjs";

const rsWorkspaceSource = readFileSync(
  new URL("../../../ui-shared/components/RsLeaderboardWorkspace.tsx", import.meta.url),
  "utf8",
);
const publicScannerSource = readFileSync(
  new URL("../../../public-web/src/pages/public/ScannerPage.tsx", import.meta.url),
  "utf8",
);
const localScannerSource = readFileSync(
  new URL("../../src/pages/public-safe/ScanPage.tsx", import.meta.url),
  "utf8",
);
const localStylesSource = readFileSync(
  new URL("../../src/styles/global.css", import.meta.url),
  "utf8",
);
const publicStylesSource = readFileSync(
  new URL("../../../public-web/src/styles/global.css", import.meta.url),
  "utf8",
);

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

test("visible RS screens keep settings and upper/lower tables without follower verdict copy", () => {
  const rsForbidden = ["저장 RS", "기본 RS", "후발 후보", "후발 후보 여부", "약세 후발", "상위 후보", "리더", "최소 유사도"];
  for (const forbidden of rsForbidden) {
    assert.equal(rsWorkspaceSource.includes(forbidden), false, `${forbidden} should not be visible in /rs`);
  }

  assert.equal(rsWorkspaceSource.includes("RS 산식 설정"), true);
  assert.equal(rsWorkspaceSource.includes("상단 요약"), true);
  assert.equal(rsWorkspaceSource.includes("하단 상세"), true);
  assert.equal(rsWorkspaceSource.includes("<th>RS 점수</th>"), true);
  assert.equal(rsWorkspaceSource.includes("<th>갭</th>"), true);
  assert.equal(rsWorkspaceSource.includes("<th>유사도</th>"), true);

  for (const forbidden of ["저장 RS", "기본 RS"]) {
    assert.equal(publicScannerSource.includes(forbidden), false, `${forbidden} should not be visible in public scanner`);
    assert.equal(localScannerSource.includes(forbidden), false, `${forbidden} should not be visible in local scanner`);
  }
});

test("RS score cells preserve native table-cell layout", () => {
  for (const stylesSource of [localStylesSource, publicStylesSource]) {
    const strengthRule = stylesSource.match(/\.rs-table-strength\s*\{([^}]*)\}/)?.[1] ?? "";
    assert.notEqual(strengthRule, "", "RS strength rule should exist");
    assert.doesNotMatch(strengthRule, /display\s*:\s*(?:grid|flex|block)/);
    assert.match(stylesSource, /\.rs-table-shell\s*\{[^}]*scrollbar-gutter\s*:\s*stable/s);
  }
});
