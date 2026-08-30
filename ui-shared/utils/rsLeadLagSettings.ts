import type { RsLeadLagDefaultWeights } from "../types/rsLeadLag";

export const RS_LEAD_LAG_SETTINGS_STORAGE_KEY = "kiwom.rsLeadLagSettings.v1";
export const RS_LEAD_LAG_SETTINGS_EVENT = "kiwom:rs-lead-lag-settings-change";

export type RsLeadLagCurrentStrengthWeights = {
  return20Rank: number;
  return60Rank: number;
  volumeConfirmation: number;
};

export type RsLeadLagHistoricalLeadWeights = {
  relationshipCoverage: number;
  lagCorrelation: number;
  directionAsymmetry: number;
  meanCar3d: number;
  stability: number;
};

export type RsLeadLagMixWeights = { currentStrength: number; historicalLead: number };
export type RsLeadLagHistoricalRelationWeights = {
  lagCorrelation: number;
  directionAsymmetry: number;
  meanCar3d: number;
  positiveCarRatio: number;
  stability: number;
};
export type RsLeadLagCurrentResponseWeights = {
  positiveSpreadOpportunity: number;
  volumeConfirmation: number;
  shortResponseTurn: number;
};
export type RsLeadLagFollowerMixWeights = { historicalRelation: number; currentResponse: number };

export type RsLeadLagSettings = {
  panelOpen: boolean;
  currentStrengthWeights: RsLeadLagCurrentStrengthWeights;
  historicalLeadWeights: RsLeadLagHistoricalLeadWeights;
  leaderMixWeights: RsLeadLagMixWeights;
  historicalRelationWeights: RsLeadLagHistoricalRelationWeights;
  currentResponseWeights: RsLeadLagCurrentResponseWeights;
  followerMixWeights: RsLeadLagFollowerMixWeights;
  leaderBonusCap: number;
  followerBonusCap: number;
};

export const DEFAULT_RS_LEAD_LAG_SETTINGS: RsLeadLagSettings = {
  panelOpen: false,
  currentStrengthWeights: { return20Rank: 60, return60Rank: 25, volumeConfirmation: 15 },
  historicalLeadWeights: {
    relationshipCoverage: 30,
    lagCorrelation: 25,
    directionAsymmetry: 20,
    meanCar3d: 15,
    stability: 10,
  },
  leaderMixWeights: { currentStrength: 50, historicalLead: 50 },
  historicalRelationWeights: {
    lagCorrelation: 30,
    directionAsymmetry: 25,
    meanCar3d: 20,
    positiveCarRatio: 15,
    stability: 10,
  },
  currentResponseWeights: {
    positiveSpreadOpportunity: 50,
    volumeConfirmation: 30,
    shortResponseTurn: 20,
  },
  followerMixWeights: { historicalRelation: 70, currentResponse: 30 },
  leaderBonusCap: 3,
  followerBonusCap: 3,
};

function finite(value: unknown, fallback: number) {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function clamp(value: unknown, min: number, max: number) {
  return Math.min(max, Math.max(min, finite(value, min)));
}

function rounded(value: number) {
  return Math.round(value * 1_000_000) / 1_000_000;
}

export function normalizeRsLeadLagWeightGroup<T extends Record<string, number>>(
  value: Partial<T> | null | undefined,
  fallback: T,
): T {
  const safe = Object.fromEntries(Object.entries(fallback).map(([key, defaultValue]) => [
    key,
    Math.max(0, finite(value?.[key as keyof T], defaultValue)),
  ])) as T;
  const total = Object.values(safe).reduce((sum, item) => sum + item, 0);
  if (total <= 0) return { ...fallback };
  const normalized = Object.fromEntries(
    Object.entries(safe).map(([key, item]) => [key, rounded(item / total * 100)]),
  ) as T;
  const keys = Object.keys(normalized) as Array<keyof T>;
  if (keys.length) {
    const drift = rounded(100 - Object.values(normalized).reduce((sum, item) => sum + item, 0));
    const lastKey = keys[keys.length - 1];
    normalized[lastKey] = rounded(normalized[lastKey] + drift) as T[keyof T];
  }
  return normalized;
}

export function rebalanceRsLeadLagWeightGroup<T extends Record<string, number>>(
  weights: T,
  changedKey: keyof T,
  requestedValue: number,
): T {
  const keys = Object.keys(weights) as Array<keyof T>;
  if (!keys.includes(changedKey)) return { ...weights };
  const current = normalizeRsLeadLagWeightGroup(weights, weights);
  const changedValue = Math.round(clamp(requestedValue, 0, 100));
  const otherKeys = keys.filter((key) => key !== changedKey);
  if (!otherKeys.length) return { [changedKey]: 100 } as T;
  const remaining = 100 - changedValue;
  const otherTotal = otherKeys.reduce((sum, key) => sum + Math.max(0, current[key]), 0);
  const next = { ...current, [changedKey]: changedValue } as T;
  let allocated = 0;
  for (const key of otherKeys) {
    const share = otherTotal > 0
      ? remaining * Math.max(0, current[key]) / otherTotal
      : remaining / otherKeys.length;
    next[key] = Math.floor(share + Number.EPSILON) as T[keyof T];
    allocated += next[key];
  }
  let remainder = remaining - allocated;
  for (let index = 0; remainder > 0; index += 1, remainder -= 1) {
    const key = otherKeys[index % otherKeys.length];
    next[key] = (next[key] + 1) as T[keyof T];
  }
  return next;
}

export function normalizeRsLeadLagSettings(
  value: Partial<RsLeadLagSettings> | null | undefined,
): RsLeadLagSettings {
  return {
    panelOpen: Boolean(value?.panelOpen),
    currentStrengthWeights: normalizeRsLeadLagWeightGroup(
      value?.currentStrengthWeights,
      DEFAULT_RS_LEAD_LAG_SETTINGS.currentStrengthWeights,
    ),
    historicalLeadWeights: normalizeRsLeadLagWeightGroup(
      value?.historicalLeadWeights,
      DEFAULT_RS_LEAD_LAG_SETTINGS.historicalLeadWeights,
    ),
    leaderMixWeights: normalizeRsLeadLagWeightGroup(
      value?.leaderMixWeights,
      DEFAULT_RS_LEAD_LAG_SETTINGS.leaderMixWeights,
    ),
    historicalRelationWeights: normalizeRsLeadLagWeightGroup(
      value?.historicalRelationWeights,
      DEFAULT_RS_LEAD_LAG_SETTINGS.historicalRelationWeights,
    ),
    currentResponseWeights: normalizeRsLeadLagWeightGroup(
      value?.currentResponseWeights,
      DEFAULT_RS_LEAD_LAG_SETTINGS.currentResponseWeights,
    ),
    followerMixWeights: normalizeRsLeadLagWeightGroup(
      value?.followerMixWeights,
      DEFAULT_RS_LEAD_LAG_SETTINGS.followerMixWeights,
    ),
    leaderBonusCap: clamp(value?.leaderBonusCap ?? DEFAULT_RS_LEAD_LAG_SETTINGS.leaderBonusCap, 0, 5),
    followerBonusCap: clamp(value?.followerBonusCap ?? DEFAULT_RS_LEAD_LAG_SETTINGS.followerBonusCap, 0, 5),
  };
}

export function rsLeadLagSettingsFromWireDefaults(
  value: RsLeadLagDefaultWeights | null | undefined,
): RsLeadLagSettings {
  if (!value) return normalizeRsLeadLagSettings(DEFAULT_RS_LEAD_LAG_SETTINGS);
  return normalizeRsLeadLagSettings({
    currentStrengthWeights: {
      return20Rank: value.current_strength.return_20d_rank_score,
      return60Rank: value.current_strength.return_60d_rank_score,
      volumeConfirmation: value.current_strength.volume_confirmation_score,
    },
    historicalLeadWeights: {
      relationshipCoverage: value.historical_lead.relationship_coverage_score,
      lagCorrelation: value.historical_lead.lag_correlation_score,
      directionAsymmetry: value.historical_lead.direction_asymmetry_score,
      meanCar3d: value.historical_lead.mean_car_3d_score,
      stability: value.historical_lead.stability_score,
    },
    leaderMixWeights: {
      currentStrength: value.leader.current_strength_score,
      historicalLead: value.leader.historical_lead_score,
    },
    historicalRelationWeights: {
      lagCorrelation: value.historical_relation.lag_correlation_score,
      directionAsymmetry: value.historical_relation.direction_asymmetry_score,
      meanCar3d: value.historical_relation.mean_car_3d_score,
      positiveCarRatio: value.historical_relation.positive_car_ratio_score,
      stability: value.historical_relation.stability_score,
    },
    currentResponseWeights: {
      positiveSpreadOpportunity: value.current_response.positive_spread_opportunity_score,
      volumeConfirmation: value.current_response.volume_confirmation_score,
      shortResponseTurn: value.current_response.short_response_turn_score,
    },
    followerMixWeights: {
      historicalRelation: value.follower.historical_relation_score,
      currentResponse: value.follower.current_response_score,
    },
    leaderBonusCap: value.role_bonus_caps.leader,
    followerBonusCap: value.role_bonus_caps.follower,
  });
}

export function readRsLeadLagSettings(defaults: RsLeadLagSettings = DEFAULT_RS_LEAD_LAG_SETTINGS) {
  if (typeof window === "undefined") return normalizeRsLeadLagSettings(defaults);
  try {
    const raw = window.localStorage.getItem(RS_LEAD_LAG_SETTINGS_STORAGE_KEY);
    return raw ? normalizeRsLeadLagSettings(JSON.parse(raw) as Partial<RsLeadLagSettings>) : normalizeRsLeadLagSettings(defaults);
  } catch {
    return normalizeRsLeadLagSettings(defaults);
  }
}

export function writeRsLeadLagSettings(value: Partial<RsLeadLagSettings>) {
  const normalized = normalizeRsLeadLagSettings(value);
  if (typeof window !== "undefined") {
    window.localStorage.setItem(RS_LEAD_LAG_SETTINGS_STORAGE_KEY, JSON.stringify(normalized));
    window.dispatchEvent(new CustomEvent(RS_LEAD_LAG_SETTINGS_EVENT, { detail: normalized }));
  }
  return normalized;
}
