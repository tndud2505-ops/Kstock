import test from "node:test";
import assert from "node:assert/strict";

import {
  DEFAULT_RS_LEAD_LAG_SETTINGS,
  normalizeRsLeadLagSettings,
  rebalanceRsLeadLagWeightGroup,
  rsLeadLagSettingsFromWireDefaults,
} from "../../../ui-shared/utils/rsLeadLagSettings.mjs";
import {
  addRsLeadLagRoleBonus,
  buildRsLeadLagRoleBonusMap,
  buildRsLeadLagIndustryView,
  computeRsFollowerScore,
  computeRsLeaderScore,
  computeStrongestRoleBonus,
  validateRsLeadLagCompatibility,
} from "../../../ui-shared/lib/rsLeadLag.mjs";

test("lead/lag setting groups stay at 100 and all-zero groups restore defaults", () => {
  const normalized = normalizeRsLeadLagSettings({
    currentStrengthWeights: {
      return20Rank: 0,
      return60Rank: 0,
      volumeConfirmation: 0,
    },
    leaderBonusCap: 99,
    followerBonusCap: -4,
  });

  assert.deepEqual(
    normalized.currentStrengthWeights,
    DEFAULT_RS_LEAD_LAG_SETTINGS.currentStrengthWeights,
  );
  assert.equal(normalized.leaderBonusCap, 5);
  assert.equal(normalized.followerBonusCap, 0);

  const rebalanced = rebalanceRsLeadLagWeightGroup(
    { return20Rank: 60, return60Rank: 25, volumeConfirmation: 15 },
    "return20Rank",
    40,
  );
  assert.equal(Object.values(rebalanced).reduce((sum, value) => sum + value, 0), 100);
  assert.equal(rebalanced.return20Rank, 40);
  assert.deepEqual(rebalanced, {
    return20Rank: 40,
    return60Rank: 38,
    volumeConfirmation: 22,
  });
});

test("wire defaults use the backend score-key contract", () => {
  const settings = rsLeadLagSettingsFromWireDefaults({
    current_strength: { return_20d_rank_score: 50, return_60d_rank_score: 30, volume_confirmation_score: 20 },
    historical_lead: { relationship_coverage_score: 30, lag_correlation_score: 25, direction_asymmetry_score: 20, mean_car_3d_score: 15, stability_score: 10 },
    leader: { current_strength_score: 60, historical_lead_score: 40 },
    historical_relation: { lag_correlation_score: 30, direction_asymmetry_score: 25, mean_car_3d_score: 20, positive_car_ratio_score: 15, stability_score: 10 },
    current_response: { positive_spread_opportunity_score: 50, volume_confirmation_score: 30, short_response_turn_score: 20 },
    follower: { historical_relation_score: 75, current_response_score: 25 },
    role_bonus_caps: { leader: 4, follower: 5, maximum: 5 },
  });
  assert.deepEqual(settings.currentStrengthWeights, {
    return20Rank: 50,
    return60Rank: 30,
    volumeConfirmation: 20,
  });
  assert.deepEqual(settings.leaderMixWeights, { currentStrength: 60, historicalLead: 40 });
  assert.deepEqual(settings.followerMixWeights, { historicalRelation: 75, currentResponse: 25 });
  assert.equal(settings.leaderBonusCap, 4);
  assert.equal(settings.followerBonusCap, 5);
});

test("browser weighted scores use backend 0..100 components only", () => {
  const leader = {
    code: "LEAD",
    name: "선행",
    industry: "chips",
    current_strength_score: 1,
    historical_lead_score: 2,
    leader_score: 3,
    confirmed_follower_count: 1,
    coverage_pct: 50,
    is_valid: true,
    components: {
      return_20d_rank_score: 80,
      return_60d_rank_score: 60,
      volume_confirmation_score: 100,
      relationship_coverage_score: 100,
      lag_correlation_score: 80,
      direction_asymmetry_score: 70,
      mean_car_3d_score: 60,
      stability_score: 50,
    },
  };
  const pair = {
    leader_code: "LEAD",
    leader_name: "선행",
    follower_code: "FOLLOW",
    follower_name: "후행",
    optimal_lag: 2,
    lag_correlation: 0.42,
    reverse_lag_correlation: 0.12,
    same_day_correlation: 0.2,
    direction_asymmetry: 0.3,
    mean_car_3d: 1.8,
    positive_car_ratio: 0.68,
    valid_event_count: 12,
    sample_count: 120,
    spread_20d: 7.5,
    spread_zscore: 1.7,
    follower_volume_ratio_5_20: 1.1,
    stability_score: 40,
    historical_relation_score: 1,
    current_response_score: 2,
    follower_score: 3,
    relation_confirmed: true,
    status: "waiting",
    components: {
      lag_correlation_score: 80,
      direction_asymmetry_score: 70,
      mean_car_3d_score: 60,
      positive_car_ratio_score: 50,
      stability_score: 40,
      positive_spread_opportunity_score: 100,
      volume_confirmation_score: 50,
      short_response_turn_score: 25,
    },
  };

  const leaderScore = computeRsLeaderScore(leader, DEFAULT_RS_LEAD_LAG_SETTINGS);
  const followerScore = computeRsFollowerScore(pair, DEFAULT_RS_LEAD_LAG_SETTINGS);
  assert.deepEqual(leaderScore, {
    currentStrengthScore: 78,
    historicalLeadScore: 78,
    leaderScore: 78,
  });
  assert.deepEqual(followerScore, {
    historicalRelationScore: 65,
    currentResponseScore: 70,
    followerScore: 66.5,
  });
});

test("role bonus selects one strongest eligible role and never exceeds five points", () => {
  assert.deepEqual(
    computeStrongestRoleBonus({
      leaderScore: 78,
      followerScore: 66.5,
      followerStatus: "waiting",
      relationConfirmed: true,
      settings: DEFAULT_RS_LEAD_LAG_SETTINGS,
    }),
    { role: "leader", bonus: 2.34 },
  );
  assert.deepEqual(
    computeStrongestRoleBonus({
      leaderScore: 0,
      followerScore: 100,
      followerStatus: "caught_up",
      relationConfirmed: true,
      settings: { ...DEFAULT_RS_LEAD_LAG_SETTINGS, followerBonusCap: 5 },
    }),
    { role: null, bonus: 0 },
  );
  assert.deepEqual(
    computeStrongestRoleBonus({
      leaderScore: 200,
      followerScore: 100,
      followerStatus: "reaction_start",
      relationConfirmed: true,
      settings: {
        ...DEFAULT_RS_LEAD_LAG_SETTINGS,
        leaderBonusCap: 50,
        followerBonusCap: 50,
      },
    }),
    { role: "leader", bonus: 5 },
  );
  assert.equal(addRsLeadLagRoleBonus(98.75, 5), 103.75);
});

test("role bonus map keeps one bonus when a code has both leader and follower roles", () => {
  const leader = {
    code: "BOTH",
    name: "양쪽",
    industry: "chips",
    current_strength_score: 80,
    historical_lead_score: 80,
    leader_score: 80,
    confirmed_follower_count: 1,
    coverage_pct: 50,
    is_valid: true,
    components: null,
  };
  const pair = {
    leader_code: "OTHER",
    leader_name: "다른 선행",
    follower_code: "BOTH",
    follower_name: "양쪽",
    follower_score: 100,
    historical_relation_score: 100,
    current_response_score: 100,
    relation_confirmed: true,
    status: "reaction_start",
    components: null,
  };
  const map = buildRsLeadLagRoleBonusMap({ leaders: [leader], pairs: [pair] }, DEFAULT_RS_LEAD_LAG_SETTINGS);
  assert.deepEqual(map.get("BOTH"), {
    leaderScore: 80,
    followerScore: 100,
    followerStatus: "reaction_start",
    role: "follower",
    bonus: 3,
  });
});

test("role bonus map selects the strongest bonus-eligible follower relation", () => {
  const makePair = (leaderCode, score, status, relationConfirmed = true) => ({
    leader_code: leaderCode,
    leader_name: leaderCode,
    follower_code: "FOLLOW",
    follower_name: "후행",
    follower_score: score,
    historical_relation_score: score,
    current_response_score: score,
    relation_confirmed: relationConfirmed,
    status,
    components: null,
  });
  const map = buildRsLeadLagRoleBonusMap({
    leaders: [],
    pairs: [
      makePair("CAUGHT", 100, "caught_up"),
      makePair("UNCONFIRMED", 95, "waiting", false),
      makePair("WAITING", 80, "waiting"),
      makePair("START", 70, "reaction_start"),
    ],
  }, DEFAULT_RS_LEAD_LAG_SETTINGS);
  assert.deepEqual(map.get("FOLLOW"), {
    leaderScore: null,
    followerScore: 80,
    followerStatus: "waiting",
    role: "follower",
    bonus: 2.4,
  });
});

test("industry view keeps three valid leaders and each nonleader exactly once", () => {
  const makeLeader = (code, score, isValid = true) => ({
    code,
    name: code,
    industry: "chips",
    current_strength_score: score,
    historical_lead_score: score,
    leader_score: score,
    confirmed_follower_count: 1,
    coverage_pct: 50,
    is_valid: isValid,
    components: {
      return_20d_rank_score: score,
      return_60d_rank_score: score,
      volume_confirmation_score: score,
      relationship_coverage_score: score,
      lag_correlation_score: score,
      direction_asymmetry_score: score,
      mean_car_3d_score: score,
      stability_score: score,
    },
  });
  const makePair = (leaderCode, followerCode, score, status = "waiting") => ({
    leader_code: leaderCode,
    leader_name: leaderCode,
    follower_code: followerCode,
    follower_name: followerCode,
    optimal_lag: 2,
    lag_correlation: 0.4,
    reverse_lag_correlation: 0.1,
    same_day_correlation: 0.2,
    direction_asymmetry: 0.3,
    mean_car_3d: 1.2,
    positive_car_ratio: 0.6,
    valid_event_count: 10,
    sample_count: 120,
    spread_20d: 4,
    spread_zscore: 1.4,
    follower_volume_ratio_5_20: 1.1,
    stability_score: score,
    historical_relation_score: score,
    current_response_score: score,
    follower_score: score,
    relation_confirmed: status !== "relationship_unconfirmed",
    status,
    components: {
      lag_correlation_score: score,
      direction_asymmetry_score: score,
      mean_car_3d_score: score,
      positive_car_ratio_score: score,
      stability_score: score,
      positive_spread_opportunity_score: score,
      volume_confirmation_score: score,
      short_response_turn_score: score,
    },
  });
  const detail = {
    schema_version: "rs-lead-lag-detail-v1",
    analysis_model_version: "industry_lead_lag_v1",
    status: "ready",
    as_of_date: "2026-08-31",
    source_snapshot_scanned_at: "2026-08-31T16:00:00+09:00",
    universe_fingerprint: "u1",
    formula_fingerprint: "f1",
    industry_key: "chips",
    industry_label: "반도체",
    leaders: [
      makeLeader("L4", 70),
      makeLeader("L1", 99),
      makeLeader("L2", 90),
      makeLeader("L3", 80),
      makeLeader("BAD", 100, false),
    ],
    followers: [
      { code: "F1", name: "후행1" },
      { code: "F2", name: "후행2" },
      { code: "F3", name: "관계없음" },
    ],
    pairs: [
      makePair("L1", "F1", 60),
      makePair("L2", "F1", 85, "reaction_start"),
      makePair("L3", "F1", 70),
      makePair("L1", "F2", 50, "caught_up"),
    ],
  };

  const result = buildRsLeadLagIndustryView(detail, DEFAULT_RS_LEAD_LAG_SETTINGS);
  assert.deepEqual(result.leaders.map((item) => item.code), ["L1", "L2", "L3"]);
  assert.deepEqual(result.followers.map((item) => item.code), ["F1", "F2", "F3"]);
  assert.equal(result.followers[0].primaryPair.leader_code, "L2");
  assert.deepEqual(
    result.followers[0].alternativePairs.map((item) => item.leader_code),
    ["L3", "L1"],
  );
  assert.equal(result.followers[2].primaryPair, null);
  assert.equal(result.followers[2].status, "relationship_unconfirmed");

  const selectedLeaderResult = buildRsLeadLagIndustryView(
    detail,
    DEFAULT_RS_LEAD_LAG_SETTINGS,
    "L1",
  );
  const selectedLeaderFollowerCodes = selectedLeaderResult.followers.map((item) => item.code);
  assert.deepEqual(
    [...selectedLeaderFollowerCodes].sort(),
    ["F1", "F2", "F3", "L2", "L3", "L4"],
  );
  assert.equal(new Set(selectedLeaderFollowerCodes).size, selectedLeaderFollowerCodes.length);
  assert.equal(selectedLeaderFollowerCodes.includes("L1"), false);
  assert.equal(selectedLeaderResult.followers[0].primaryPair.leader_code, "L1");
  assert.equal(selectedLeaderResult.followers[0].followerScore, 60);
  assert.deepEqual(
    selectedLeaderResult.followers[0].alternativePairs.map((item) => item.leader_code),
    ["L2", "L3"],
  );

  const missingSelectedPair = buildRsLeadLagIndustryView(
    detail,
    DEFAULT_RS_LEAD_LAG_SETTINGS,
    "L3",
  ).followers.find((item) => item.code === "F2");
  assert.equal(missingSelectedPair.primaryPair, null);
  assert.equal(missingSelectedPair.followerScore, null);
  assert.equal(missingSelectedPair.status, "relationship_unconfirmed");
});

test("identity mismatch hides only the lead/lag artifact", () => {
  const identity = {
    schema_version: 1,
    analysis_model_version: "industry_lead_lag_v1",
    status: "ready",
    as_of_date: "2026-08-31",
    source_snapshot_scanned_at: "2026-08-31T16:00:00+09:00",
    universe_fingerprint: "universe-a",
    formula_fingerprint: "formula-a",
  };
  assert.deepEqual(validateRsLeadLagCompatibility(identity), { compatible: true, reason: null });
  assert.deepEqual(
    validateRsLeadLagCompatibility(identity, [{ ...identity, universe_fingerprint: "universe-b" }]),
    { compatible: false, reason: "artifact_identity_mismatch" },
  );
  assert.deepEqual(
    validateRsLeadLagCompatibility(identity, [], { asOfDate: "2026-08-30" }),
    { compatible: false, reason: "as_of_date_mismatch" },
  );
});
