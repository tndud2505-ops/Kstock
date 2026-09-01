import type {
  RsLeadLagArtifactIdentity,
  RsLeadLagIndustryDetail,
  RsLeadLagLeader,
  RsLeadLagPair,
  RsLeadLagPairScoreInput,
  RsLeadLagPairStatus,
} from "../types/rsLeadLag";
import { RS_LEAD_LAG_MODEL_VERSION } from "../types/rsLeadLag";
import { RS_LEAD_LAG_STATUS_LABELS } from "../utils/rsLeadLagTerms";
import type { RsLeadLagSettings } from "../utils/rsLeadLagSettings";

const BONUS_FOLLOWER_STATUSES = new Set<RsLeadLagPairStatus>(["waiting", "reaction_start"]);

function finite(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

export function clampRsLeadLagScore(value: unknown) {
  const numeric = finite(value);
  return numeric === null ? 0 : Math.min(100, Math.max(0, numeric));
}

function rounded(value: number, digits = 2) {
  const unit = 10 ** digits;
  return Math.round(value * unit) / unit;
}

function weightedScore(entries: Array<[number | null | undefined, number]>) {
  const observed = entries.filter(([score, weight]) => finite(score) !== null && finite(weight) !== null && weight >= 0);
  const totalWeight = observed.reduce((sum, [, weight]) => sum + weight, 0);
  if (totalWeight <= 0) return 0;
  return rounded(observed.reduce(
    (sum, [score, weight]) => sum + clampRsLeadLagScore(score) * weight / totalWeight,
    0,
  ));
}

export type RsLeadLagLeaderDisplayScores = {
  currentStrengthScore: number | null;
  historicalLeadScore: number | null;
  leaderScore: number | null;
};

export function computeRsLeaderScore(
  leader: RsLeadLagLeader,
  settings: RsLeadLagSettings,
): RsLeadLagLeaderDisplayScores {
  if (!leader.components) {
    return {
      currentStrengthScore: finite(leader.current_strength_score),
      historicalLeadScore: finite(leader.historical_lead_score),
      leaderScore: finite(leader.leader_score),
    };
  }
  const components = leader.components;
  const currentStrengthScore = weightedScore([
    [components.return_20d_rank_score, settings.currentStrengthWeights.return20Rank],
    [components.return_60d_rank_score, settings.currentStrengthWeights.return60Rank],
    [components.volume_confirmation_score, settings.currentStrengthWeights.volumeConfirmation],
  ]);
  const historicalLeadScore = weightedScore([
    [components.relationship_coverage_score, settings.historicalLeadWeights.relationshipCoverage],
    [components.lag_correlation_score, settings.historicalLeadWeights.lagCorrelation],
    [components.direction_asymmetry_score, settings.historicalLeadWeights.directionAsymmetry],
    [components.mean_car_3d_score, settings.historicalLeadWeights.meanCar3d],
    [components.stability_score, settings.historicalLeadWeights.stability],
  ]);
  const leaderScore = weightedScore([
    [currentStrengthScore, settings.leaderMixWeights.currentStrength],
    [historicalLeadScore, settings.leaderMixWeights.historicalLead],
  ]);
  return { currentStrengthScore, historicalLeadScore, leaderScore };
}

export type RsLeadLagFollowerDisplayScores = {
  historicalRelationScore: number | null;
  currentResponseScore: number | null;
  followerScore: number | null;
};

export function computeRsFollowerScore(
  pair: RsLeadLagPair | RsLeadLagPairScoreInput,
  settings: RsLeadLagSettings,
): RsLeadLagFollowerDisplayScores {
  if (!pair.components) {
    return {
      historicalRelationScore: finite(pair.historical_relation_score),
      currentResponseScore: finite(pair.current_response_score),
      followerScore: finite(pair.follower_score),
    };
  }
  const components = pair.components;
  const historicalRelationScore = weightedScore([
    [components.lag_correlation_score, settings.historicalRelationWeights.lagCorrelation],
    [components.direction_asymmetry_score, settings.historicalRelationWeights.directionAsymmetry],
    [components.mean_car_3d_score, settings.historicalRelationWeights.meanCar3d],
    [components.positive_car_ratio_score, settings.historicalRelationWeights.positiveCarRatio],
    [components.stability_score, settings.historicalRelationWeights.stability],
  ]);
  const currentResponseScore = weightedScore([
    [components.positive_spread_opportunity_score, settings.currentResponseWeights.positiveSpreadOpportunity],
    [components.volume_confirmation_score, settings.currentResponseWeights.volumeConfirmation],
    [components.short_response_turn_score, settings.currentResponseWeights.shortResponseTurn],
  ]);
  const followerScore = weightedScore([
    [historicalRelationScore, settings.followerMixWeights.historicalRelation],
    [currentResponseScore, settings.followerMixWeights.currentResponse],
  ]);
  return { historicalRelationScore, currentResponseScore, followerScore };
}

export function computeStrongestRoleBonus({
  leaderScore,
  followerScore,
  followerStatus,
  relationConfirmed,
  settings,
}: {
  leaderScore?: number | null;
  followerScore?: number | null;
  followerStatus?: RsLeadLagPairStatus | null;
  relationConfirmed?: boolean;
  settings: RsLeadLagSettings;
}): { role: "leader" | "follower" | null; bonus: number } {
  const leaderBonus = rounded(clampRsLeadLagScore(leaderScore) / 100 * Math.min(5, Math.max(0, settings.leaderBonusCap)));
  const followerBonus = relationConfirmed && followerStatus && BONUS_FOLLOWER_STATUSES.has(followerStatus)
    ? rounded(clampRsLeadLagScore(followerScore) / 100 * Math.min(5, Math.max(0, settings.followerBonusCap)))
    : 0;
  const bonus = Math.min(5, Math.max(leaderBonus, followerBonus));
  if (bonus <= 0) return { role: null, bonus: 0 };
  return {
    role: leaderBonus >= followerBonus ? "leader" : "follower",
    bonus: rounded(bonus),
  };
}

export type RsLeadLagRoleBonus = {
  leaderScore: number | null;
  followerScore: number | null;
  followerStatus: RsLeadLagPairStatus | null;
  role: "leader" | "follower" | null;
  bonus: number;
};

/**
 * Build the read-only lead/lag score used by the public scanner.  The
 * persisted `rs_score` is deliberately not used here: a symbol receives a
 * score only when it is a valid leader or belongs to a confirmed relation.
 * This keeps an unavailable analysis from silently becoming a zero-score
 * penalty in the user-facing composite.
 */
export function buildRsLeadLagScoreMap(
  scoreInputs: { leaders: RsLeadLagLeader[]; pairs: Array<RsLeadLagPair | RsLeadLagPairScoreInput> } | null | undefined,
  settings: RsLeadLagSettings,
) {
  const scores = new Map<string, number>();
  for (const leader of scoreInputs?.leaders ?? []) {
    if (!leader.is_valid) continue;
    const score = computeRsLeaderScore(leader, settings).leaderScore;
    if (score !== null && (!scores.has(leader.code) || score > (scores.get(leader.code) ?? -1))) {
      scores.set(leader.code, score);
    }
  }
  for (const pair of scoreInputs?.pairs ?? []) {
    if (!pair.relation_confirmed) continue;
    const score = computeRsFollowerScore(pair, settings).followerScore;
    if (score !== null && (!scores.has(pair.follower_code) || score > (scores.get(pair.follower_code) ?? -1))) {
      scores.set(pair.follower_code, score);
    }
  }
  return scores;
}

export function buildRsLeadLagRoleBonusMap(
  scoreInputs: { leaders: RsLeadLagLeader[]; pairs: Array<RsLeadLagPair | RsLeadLagPairScoreInput> } | null | undefined,
  settings: RsLeadLagSettings,
) {
  const leaders = new Map<string, number>();
  for (const leader of scoreInputs?.leaders ?? []) {
    if (!leader.is_valid) continue;
    const score = computeRsLeaderScore(leader, settings).leaderScore;
    const current = leaders.get(leader.code);
    if (score !== null && (current === undefined || score > current)) leaders.set(leader.code, score);
  }
  const followers = new Map<string, {
    score: number | null;
    status: RsLeadLagPairStatus;
    relationConfirmed: boolean;
  }>();
  for (const pair of scoreInputs?.pairs ?? []) {
    if (!pair.relation_confirmed || !BONUS_FOLLOWER_STATUSES.has(pair.status)) continue;
    const score = computeRsFollowerScore(pair, settings).followerScore;
    const current = followers.get(pair.follower_code);
    if (!current || (score ?? -1) > (current.score ?? -1)) {
      followers.set(pair.follower_code, {
        score,
        status: pair.status,
        relationConfirmed: pair.relation_confirmed,
      });
    }
  }
  const result = new Map<string, RsLeadLagRoleBonus>();
  const codes = new Set([...leaders.keys(), ...followers.keys()]);
  for (const code of codes) {
    const follower = followers.get(code);
    const bonus = computeStrongestRoleBonus({
      leaderScore: leaders.get(code),
      followerScore: follower?.score,
      followerStatus: follower?.status,
      relationConfirmed: follower?.relationConfirmed,
      settings,
    });
    result.set(code, {
      leaderScore: leaders.get(code) ?? null,
      followerScore: follower?.score ?? null,
      followerStatus: follower?.status ?? null,
      ...bonus,
    });
  }
  return result;
}

export function addRsLeadLagRoleBonus(baseUserScore: number | null | undefined, roleBonus: number | null | undefined) {
  const base = finite(baseUserScore) ?? 0;
  const bonus = Math.min(5, Math.max(0, finite(roleBonus) ?? 0));
  return rounded(base + bonus);
}

export function rsLeadLagStatusLabel(status: RsLeadLagPairStatus) {
  return RS_LEAD_LAG_STATUS_LABELS[status];
}

export function validateRsLeadLagCompatibility(
  manifest: RsLeadLagArtifactIdentity | null | undefined,
  companions: Array<RsLeadLagArtifactIdentity | null | undefined> = [],
  expected: { asOfDate?: string; universeFingerprint?: string; formulaFingerprint?: string } = {},
): { compatible: boolean; reason: string | null } {
  if (!manifest || manifest.analysis_model_version !== RS_LEAD_LAG_MODEL_VERSION || manifest.status !== "ready") {
    return { compatible: false, reason: "analysis_unavailable" };
  }
  if (expected.asOfDate && manifest.as_of_date !== expected.asOfDate) {
    return { compatible: false, reason: "as_of_date_mismatch" };
  }
  if (expected.universeFingerprint && manifest.universe_fingerprint !== expected.universeFingerprint) {
    return { compatible: false, reason: "universe_fingerprint_mismatch" };
  }
  if (expected.formulaFingerprint && manifest.formula_fingerprint !== expected.formulaFingerprint) {
    return { compatible: false, reason: "formula_fingerprint_mismatch" };
  }
  for (const artifact of companions.filter(Boolean) as RsLeadLagArtifactIdentity[]) {
    if (
      artifact.analysis_model_version !== manifest.analysis_model_version
      || artifact.as_of_date !== manifest.as_of_date
      || artifact.universe_fingerprint !== manifest.universe_fingerprint
      || artifact.industry_taxonomy_version !== manifest.industry_taxonomy_version
      || artifact.minimum_industry_size !== manifest.minimum_industry_size
      || artifact.formula_fingerprint !== manifest.formula_fingerprint
    ) {
      return { compatible: false, reason: "artifact_identity_mismatch" };
    }
  }
  return { compatible: true, reason: null };
}

export type RsLeadLagLeaderView = RsLeadLagLeader & { displayScores: RsLeadLagLeaderDisplayScores };
export type RsLeadLagPairView = RsLeadLagPair & { displayScores: RsLeadLagFollowerDisplayScores };
export type RsLeadLagFollowerView = {
  code: string;
  name: string;
  followerScore: number | null;
  adjustedReturn20d: number | null;
  adjustedReturn60d: number | null;
  volumeRatio5d20d: number | null;
  industryRank20d: number | null;
  status: RsLeadLagPairStatus;
  primaryPair: RsLeadLagPairView | null;
  alternativePairs: RsLeadLagPairView[];
};

export function buildRsLeadLagIndustryView(
  detail: RsLeadLagIndustryDetail,
  settings: RsLeadLagSettings,
  selectedLeaderCode?: string | null,
): { leaders: RsLeadLagLeaderView[]; followers: RsLeadLagFollowerView[] } {
  const leaders = detail.leaders
    .filter((leader) => leader.is_valid)
    .map((leader) => ({ ...leader, displayScores: computeRsLeaderScore(leader, settings) }))
    .sort((left, right) => (
      (right.displayScores.leaderScore ?? -1) - (left.displayScores.leaderScore ?? -1)
      || left.code.localeCompare(right.code)
    ))
    .slice(0, 3);

  const followersByCode = new Map(detail.followers.map((follower) => [follower.code, follower]));
  detail.pairs.forEach((pair) => {
    if (!followersByCode.has(pair.follower_code)) {
      followersByCode.set(pair.follower_code, { code: pair.follower_code, name: pair.follower_name });
    }
  });
  detail.leaders.filter((leader) => leader.is_valid).forEach((leader) => {
    if (!followersByCode.has(leader.code)) {
      followersByCode.set(leader.code, { code: leader.code, name: leader.name });
    }
  });
  const excludedLeaderCodes = selectedLeaderCode
    ? new Set([selectedLeaderCode])
    : new Set(detail.leaders.filter((leader) => leader.is_valid).map((leader) => leader.code));
  const followerRows = [...followersByCode.values()]
    .filter((follower) => !excludedLeaderCodes.has(follower.code))
    .map((follower) => {
      const relatedPairs = detail.pairs
        .filter((pair) => pair.follower_code === follower.code)
        .map((pair) => ({ ...pair, displayScores: computeRsFollowerScore(pair, settings) }))
        .sort((left, right) => (
          (right.displayScores.followerScore ?? -1) - (left.displayScores.followerScore ?? -1)
          || left.leader_code.localeCompare(right.leader_code)
        ));
      const selectedPair = selectedLeaderCode
        ? relatedPairs.find((pair) => pair.leader_code === selectedLeaderCode) ?? null
        : null;
      const primaryPair = selectedLeaderCode ? selectedPair : relatedPairs[0] ?? null;
      const alternativePairs = selectedLeaderCode
        ? relatedPairs.filter((pair) => pair.leader_code !== selectedLeaderCode)
        : relatedPairs.slice(1);
      return {
        code: follower.code,
        name: follower.name,
        adjustedReturn20d: finite(follower.adjusted_return_20d),
        adjustedReturn60d: finite(follower.adjusted_return_60d),
        volumeRatio5d20d: finite(follower.volume_ratio_5_20),
        primaryPair,
        alternativePairs,
        followerScore: primaryPair?.displayScores.followerScore
          ?? (selectedLeaderCode ? null : finite(follower.follower_score)),
        status: primaryPair?.status
          ?? (selectedLeaderCode ? "relationship_unconfirmed" : follower.status ?? "relationship_unconfirmed"),
      };
    });

  const rankableFollowers = followerRows
    .filter((follower) => follower.adjustedReturn20d !== null)
    .sort((left, right) => (
      (right.adjustedReturn20d ?? -Infinity) - (left.adjustedReturn20d ?? -Infinity)
      || left.code.localeCompare(right.code)
    ));
  const rankByCode = new Map(rankableFollowers.map((follower, index) => [follower.code, index + 1]));
  const followers = followerRows.map((follower) => ({
    ...follower,
    industryRank20d: rankByCode.get(follower.code) ?? null,
  }));

  return { leaders, followers };
}
