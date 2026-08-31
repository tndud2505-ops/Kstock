import {
  computeRsFollowerScore,
  computeRsLeaderScore,
  computeStrongestRoleBonus,
  validateRsLeadLagCompatibility,
} from "@shared/lib/rsLeadLag";
import type {
  RsLeadLagIndustryDetail,
  RsLeadLagManifest,
  RsLeadLagPairStatus,
} from "@shared/types/rsLeadLag";
import type { RsLeadLagSettings } from "@shared/utils/rsLeadLagSettings";

export type StockRsLeadLagRoleCandidate = {
  industryKey: string;
  connectedLeaderCode: string | null;
};

export type StockRsLeadLagRoleSummary = {
  leaderScore: number | null;
  followerScore: number | null;
  connectedLeaderName: string | null;
  optimalLag: number | null;
  status: RsLeadLagPairStatus | null;
  roleBonus: number;
  bonusRole: "leader" | "follower" | null;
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
  const leaderScore = leader ? finite(computeRsLeaderScore(leader, settings).leaderScore) : null;
  const followerScore = pair ? finite(computeRsFollowerScore(pair, settings).followerScore) : null;
  if (!leader && !pair) return null;
  const roleBonus = computeStrongestRoleBonus({
    leaderScore,
    followerScore,
    followerStatus: pair?.status,
    relationConfirmed: pair?.relation_confirmed,
    settings,
  });

  return {
    leaderScore,
    followerScore,
    connectedLeaderName: pair?.leader_name ?? null,
    optimalLag: finite(pair?.optimal_lag),
    status: pair?.status ?? null,
    roleBonus: roleBonus.bonus,
    bonusRole: roleBonus.role,
  };
}
