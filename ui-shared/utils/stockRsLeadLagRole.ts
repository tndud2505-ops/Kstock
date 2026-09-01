import {
  computeRsFollowerScore,
  computeRsLeaderScore,
  computeStrongestRoleBonus,
  validateRsLeadLagCompatibility,
} from "../lib/rsLeadLag";
import type {
  RsLeadLagIndustryDetail,
  RsLeadLagManifest,
  RsLeadLagPairStatus,
} from "../types/rsLeadLag";
import type { RsLeadLagSettings } from "./rsLeadLagSettings";

export type StockRsLeadLagRoleCandidate = {
  industryKey: string;
  connectedLeaderCode: string | null;
};

export type StockRsLeadLagLeaderEvidence = {
  leaderScore: number | null;
  currentStrengthScore: number | null;
  historicalLeadScore: number | null;
  adjustedReturn20d: number | null;
  adjustedReturn60d: number | null;
  volumeRatio5d20d: number | null;
  confirmedFollowerCount: number;
  coveragePct: number | null;
};

export type StockRsLeadLagFollowerEvidence = {
  followerScore: number | null;
  historicalRelationScore: number | null;
  currentResponseScore: number | null;
  connectedLeaderCode: string;
  connectedLeaderName: string;
  optimalLag: number | null;
  lagCorrelation: number | null;
  directionAsymmetry: number | null;
  meanCar3d: number | null;
  positiveCarRatio: number | null;
  validEventCount: number;
  sampleCount: number;
  spreadZscore: number | null;
  volumeRatio5d20d: number | null;
  adjustedReturn20d: number | null;
  adjustedReturn60d: number | null;
  status: RsLeadLagPairStatus;
  relationConfirmed: boolean;
};

export type StockRsLeadLagRoleSummary = {
  industryKey: string;
  industryLabel: string;
  asOfDate: string;
  leader: StockRsLeadLagLeaderEvidence | null;
  follower: StockRsLeadLagFollowerEvidence | null;
  leaderScore: number | null;
  followerScore: number | null;
  connectedLeaderName: string | null;
  optimalLag: number | null;
  status: RsLeadLagPairStatus | null;
  roleBonus: number;
  bonusRole: "leader" | "follower" | null;
  industryReturn20d: number | null;
  industryReturn60d: number | null;
  breadthPositive20d: number | null;
  industryMomentumScore: number | null;
};

export function isStockRsLeadLagSourceCompatible(
  manifest: RsLeadLagManifest | null | undefined,
  stockScannedAt: string | null | undefined,
) {
  return Boolean(
    manifest
    && validateRsLeadLagCompatibility(manifest).compatible
    && manifest.source_snapshot_scanned_at
    && stockScannedAt
    && manifest.source_snapshot_scanned_at === stockScannedAt,
  );
}

function finite(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function leaderIndustryMap(manifest: RsLeadLagManifest) {
  const result = new Map<string, string>();
  for (const industry of manifest.industries) {
    for (const leader of industry.leaders) {
      const previous = result.get(leader.code);
      if (previous && previous !== industry.industry_key) return null;
      result.set(leader.code, industry.industry_key);
    }
  }
  return result;
}

export function selectStockRsLeadLagRoleCandidate(
  manifest: RsLeadLagManifest | null | undefined,
  code: string,
  settings: RsLeadLagSettings,
  stockScannedAt?: string | null,
): StockRsLeadLagRoleCandidate | null {
  if (!code || !isStockRsLeadLagSourceCompatible(manifest, stockScannedAt) || !manifest) return null;
  const industryByLeader = leaderIndustryMap(manifest);
  if (!industryByLeader) return null;

  const leader = manifest.score_inputs.leaders.find((item) => item.code === code && item.is_valid) ?? null;
  const leaderIndustryKey = leader ? industryByLeader.get(leader.code) ?? null : null;
  const followerPair = manifest.score_inputs.pairs
    .filter((pair) => pair.follower_code === code && industryByLeader.has(pair.leader_code))
    .map((pair) => ({ pair, score: computeRsFollowerScore(pair, settings).followerScore }))
    .sort((left, right) => (
      (right.score ?? -1) - (left.score ?? -1)
      || left.pair.leader_code.localeCompare(right.pair.leader_code)
    ))[0]?.pair ?? null;
  const followerIndustryKey = followerPair ? industryByLeader.get(followerPair.leader_code) ?? null : null;

  if (leaderIndustryKey && followerIndustryKey && leaderIndustryKey !== followerIndustryKey) return null;
  const industryKey = followerIndustryKey ?? leaderIndustryKey;
  if (!industryKey) return null;
  return {
    industryKey,
    connectedLeaderCode: followerPair?.leader_code ?? null,
  };
}

export function buildStockRsLeadLagRoleSummary({
  manifest,
  detail,
  code,
  candidate,
  settings,
}: {
  manifest: RsLeadLagManifest | null | undefined;
  detail: RsLeadLagIndustryDetail | null | undefined;
  code: string;
  candidate: StockRsLeadLagRoleCandidate | null | undefined;
  settings: RsLeadLagSettings;
}): StockRsLeadLagRoleSummary | null {
  if (
    !manifest
    || !detail
    || !candidate
    || detail.status !== "ready"
    || detail.industry_key !== candidate.industryKey
    || !validateRsLeadLagCompatibility(manifest, [detail]).compatible
  ) {
    return null;
  }

  const leader = detail.leaders.find((item) => item.code === code && item.is_valid) ?? null;
  const pair = candidate.connectedLeaderCode
    ? detail.pairs.find((item) => (
        item.leader_code === candidate.connectedLeaderCode
        && item.follower_code === code
      )) ?? null
    : null;
  const leaderScores = leader ? computeRsLeaderScore(leader, settings) : null;
  const followerScores = pair ? computeRsFollowerScore(pair, settings) : null;
  const leaderScore = finite(leaderScores?.leaderScore);
  const followerScore = finite(followerScores?.followerScore);
  if (!leader && !pair) return null;
  const roleBonus = computeStrongestRoleBonus({
    leaderScore,
    followerScore,
    followerStatus: pair?.status,
    relationConfirmed: pair?.relation_confirmed,
    settings,
  });

  return {
    industryKey: detail.industry_key,
    industryLabel: detail.industry_label,
    asOfDate: detail.as_of_date,
    leader: leader ? {
      leaderScore,
      currentStrengthScore: finite(leaderScores?.currentStrengthScore),
      historicalLeadScore: finite(leaderScores?.historicalLeadScore),
      adjustedReturn20d: finite(leader.adjusted_return_20d),
      adjustedReturn60d: finite(leader.adjusted_return_60d),
      volumeRatio5d20d: finite(leader.volume_ratio_5_20),
      confirmedFollowerCount: leader.confirmed_follower_count,
      coveragePct: finite(leader.coverage_pct),
    } : null,
    follower: pair ? {
      followerScore,
      historicalRelationScore: finite(followerScores?.historicalRelationScore),
      currentResponseScore: finite(followerScores?.currentResponseScore),
      connectedLeaderCode: pair.leader_code,
      connectedLeaderName: pair.leader_name,
      optimalLag: finite(pair.optimal_lag),
      lagCorrelation: finite(pair.lag_correlation),
      directionAsymmetry: finite(pair.direction_asymmetry),
      meanCar3d: finite(pair.mean_car_3d),
      positiveCarRatio: finite(pair.positive_car_ratio),
      validEventCount: pair.valid_event_count,
      sampleCount: pair.sample_count,
      spreadZscore: finite(pair.spread_zscore),
      volumeRatio5d20d: finite(pair.follower_volume_ratio_5_20),
      adjustedReturn20d: finite(detail.followers.find((item) => item.code === code)?.adjusted_return_20d),
      adjustedReturn60d: finite(detail.followers.find((item) => item.code === code)?.adjusted_return_60d),
      status: pair.status,
      relationConfirmed: pair.relation_confirmed,
    } : null,
    leaderScore,
    followerScore,
    connectedLeaderName: pair?.leader_name ?? null,
    optimalLag: finite(pair?.optimal_lag),
    status: pair?.status ?? null,
    roleBonus: roleBonus.bonus,
    bonusRole: roleBonus.role,
    industryReturn20d: finite(detail.industry_return_20d_pct),
    industryReturn60d: finite(detail.industry_return_60d_pct),
    breadthPositive20d: finite(detail.breadth_positive_20d_pct),
    industryMomentumScore: finite(detail.industry_momentum_score),
  };
}
