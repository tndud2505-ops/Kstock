import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  buildRsGroupMembers,
  buildRsLeaderboardModel,
} from "../../../ui-shared/lib/rsLeaderboard.mjs";
import {
  computeRsScoreFromComponents,
} from "../../../ui-shared/utils/rsScoreSettings.mjs";

const TEST_DIR = path.dirname(fileURLToPath(import.meta.url));
const RS_WORKSPACE_PATH = path.resolve(TEST_DIR, "../../../ui-shared/components/RsLeaderboardWorkspace.tsx");

function row(overrides) {
  return {
    code: "000001",
    name: "기본 종목",
    group_key: "semiconductor",
    rs_score: 0,
    rs_gap: null,
    rs_value: null,
    similarity: null,
    leader_code: null,
    leader_name: null,
    leader_rs_value: null,
    total_score: 0,
    pattern_score: 0,
    quality_score: 0,
    signal_state: "NEUTRAL",
    ...overrides,
  };
}

test("frontend RS recalculation honors the deployed score_max", () => {
  const components = { rsGap: 100, maxRsGap: 100, similarity: 1 };

  for (const scoreMax of [80, 90, 100]) {
    assert.equal(
      computeRsScoreFromComponents(components, {
        panelOpen: false,
        gapWeight: 70,
        similarityWeight: 30,
        scoreMax,
      }),
      scoreMax,
    );
  }
});

test("explicit leader metadata wins and the highest follower stays separate", () => {
  const rows = [
    row({
      code: "100000",
      name: "명시 리더",
      rs_score: 30,
      rs_gap: 0,
      rs_value: 24,
      similarity: 1,
      leader_code: "100000",
      leader_name: "명시 리더",
      leader_rs_value: 24,
    }),
    row({
      code: "200000",
      name: "최고 추종",
      rs_score: 88,
      rs_gap: 80,
      rs_value: -56,
      similarity: 0.9,
      leader_code: "100000",
      leader_name: "명시 리더",
      leader_rs_value: 24,
    }),
    row({
      code: "300000",
      name: "낮은 추종",
      rs_score: 40,
      rs_gap: 10,
      rs_value: 14,
      similarity: 0.4,
      leader_code: "100000",
      leader_name: "명시 리더",
      leader_rs_value: 24,
    }),
  ];

  const model = buildRsLeaderboardModel(rows, {
    groupLimit: 10,
    rsSettings: {
      panelOpen: false,
      gapWeight: 70,
      similarityWeight: 30,
      scoreMax: 80,
    },
  });

  assert.equal(model.groupLeaders[0].code, "100000");
  assert.equal(model.groupLeaders[0].leaderStrength, 24);
  assert.equal(model.groupLeaders[0].followerCode, "200000");
  assert.equal(model.groupLeaders[0].followerRsScore, 80);
  assert.equal(model.groupLeaders[0].members[0].followerVerdictLabel, "리더");
});

test("legacy rows use zero gap before raw-return fallback", () => {
  const zeroGapRows = [
    row({ code: "100000", name: "원자료 강자", rs_value: 30, rs_gap: 5, similarity: 0.8 }),
    row({ code: "200000", name: "구형 리더", rs_value: 20, rs_gap: 0, similarity: 1 }),
  ];
  const members = buildRsGroupMembers(zeroGapRows).get("semiconductor");

  assert.ok(members);
  assert.equal(members[0].code, "200000");
  assert.equal(members[0].followerVerdictLabel, "리더");
});

test("raw-return fallback matches backend tie-break by choosing the larger code", () => {
  const tiedRows = [
    row({ code: "100000", name: "작은 코드", rs_value: 20, similarity: 0.4 }),
    row({ code: "200000", name: "큰 코드", rs_value: 20, similarity: 0.4 }),
  ];
  const members = buildRsGroupMembers(tiedRows).get("semiconductor");

  assert.ok(members);
  assert.equal(members[0].code, "200000");
});

test("RS workspace keeps central settings as the only editor and names leader-relative columns", () => {
  const source = fs.readFileSync(RS_WORKSPACE_PATH, "utf8");

  for (const label of [
    "리더종목",
    "최고 추종 종목",
    "후발연동 점수",
    "리더 대비 20일 수익률 격차",
    "리더와 일간수익률 상관",
    "최대 64개",
  ]) {
    assert.match(source, new RegExp(label));
  }
  assert.doesNotMatch(source, /const rsSettingsPanel/);
  assert.doesNotMatch(source, /settings=\{rsSettingsPanel\}/);
  assert.doesNotMatch(source, /writeSharedRsScoreSettings/);
});
