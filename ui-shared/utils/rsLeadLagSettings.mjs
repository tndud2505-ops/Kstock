export const RS_LEAD_LAG_SETTINGS_STORAGE_KEY = "kiwom.rsLeadLagSettings.v1";
export const RS_LEAD_LAG_SETTINGS_EVENT = "kiwom:rs-lead-lag-settings-change";

export const DEFAULT_RS_LEAD_LAG_SETTINGS = Object.freeze({
  panelOpen: false,
  currentStrengthWeights: Object.freeze({ return20Rank: 60, return60Rank: 25, volumeConfirmation: 15 }),
  historicalLeadWeights: Object.freeze({
    relationshipCoverage: 30,
    lagCorrelation: 25,
    directionAsymmetry: 20,
    meanCar3d: 15,
    stability: 10,
  }),
  leaderMixWeights: Object.freeze({ currentStrength: 50, historicalLead: 50 }),
  historicalRelationWeights: Object.freeze({
    lagCorrelation: 30,
    directionAsymmetry: 25,
    meanCar3d: 20,
    positiveCarRatio: 15,
    stability: 10,
  }),
  currentResponseWeights: Object.freeze({
    positiveSpreadOpportunity: 50,
    volumeConfirmation: 30,
    shortResponseTurn: 20,
  }),
  followerMixWeights: Object.freeze({ historicalRelation: 70, currentResponse: 30 }),
  leaderBonusCap: 3,
  followerBonusCap: 3,
});

function finite(value, fallback) {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function clamp(value, min, max) {
  return Math.min(max, Math.max(min, finite(value, min)));
}

function rounded(value) {
  return Math.round(value * 1_000_000) / 1_000_000;
}

export function normalizeRsLeadLagWeightGroup(value, fallback) {
  const safe = Object.fromEntries(Object.entries(fallback).map(([key, defaultValue]) => [
    key,
    Math.max(0, finite(value?.[key], defaultValue)),
  ]));
  const total = Object.values(safe).reduce((sum, item) => sum + item, 0);
  if (total <= 0) return { ...fallback };
  const normalized = Object.fromEntries(
    Object.entries(safe).map(([key, item]) => [key, rounded(item / total * 100)]),
  );
  const keys = Object.keys(normalized);
  if (keys.length) {
    const drift = rounded(100 - Object.values(normalized).reduce((sum, item) => sum + item, 0));
    normalized[keys[keys.length - 1]] = rounded(normalized[keys[keys.length - 1]] + drift);
  }
  return normalized;
}

export function rebalanceRsLeadLagWeightGroup(weights, changedKey, requestedValue) {
  const keys = Object.keys(weights);
  if (!keys.includes(changedKey)) return { ...weights };
  const current = normalizeRsLeadLagWeightGroup(weights, weights);
  const changedValue = Math.round(clamp(requestedValue, 0, 100));
  const otherKeys = keys.filter((key) => key !== changedKey);
  if (!otherKeys.length) return { [changedKey]: 100 };
  const remaining = 100 - changedValue;
  const otherTotal = otherKeys.reduce((sum, key) => sum + Math.max(0, current[key]), 0);
  const next = { ...current, [changedKey]: changedValue };
  let allocated = 0;
  for (const key of otherKeys) {
    const share = otherTotal > 0
      ? remaining * Math.max(0, current[key]) / otherTotal
      : remaining / otherKeys.length;
    next[key] = Math.floor(share + Number.EPSILON);
    allocated += next[key];
  }
  let remainder = remaining - allocated;
  for (let index = 0; remainder > 0; index += 1, remainder -= 1) {
    const key = otherKeys[index % otherKeys.length];
    next[key] += 1;
  }
  return next;
}

export function normalizeRsLeadLagSettings(value) {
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
    leaderBonusCap: clamp(
      value?.leaderBonusCap ?? DEFAULT_RS_LEAD_LAG_SETTINGS.leaderBonusCap,
      0,
      5,
    ),
    followerBonusCap: clamp(
      value?.followerBonusCap ?? DEFAULT_RS_LEAD_LAG_SETTINGS.followerBonusCap,
      0,
      5,
    ),
  };
}

export function rsLeadLagSettingsFromWireDefaults(value) {
  if (!value) return normalizeRsLeadLagSettings(DEFAULT_RS_LEAD_LAG_SETTINGS);
  return normalizeRsLeadLagSettings({
    currentStrengthWeights: {
      return20Rank: value.current_strength?.return_20d_rank_score,
      return60Rank: value.current_strength?.return_60d_rank_score,
      volumeConfirmation: value.current_strength?.volume_confirmation_score,
    },
    historicalLeadWeights: {
      relationshipCoverage: value.historical_lead?.relationship_coverage_score,
      lagCorrelation: value.historical_lead?.lag_correlation_score,
      directionAsymmetry: value.historical_lead?.direction_asymmetry_score,
      meanCar3d: value.historical_lead?.mean_car_3d_score,
      stability: value.historical_lead?.stability_score,
    },
    leaderMixWeights: {
      currentStrength: value.leader?.current_strength_score,
      historicalLead: value.leader?.historical_lead_score,
    },
    historicalRelationWeights: {
      lagCorrelation: value.historical_relation?.lag_correlation_score,
      directionAsymmetry: value.historical_relation?.direction_asymmetry_score,
      meanCar3d: value.historical_relation?.mean_car_3d_score,
      positiveCarRatio: value.historical_relation?.positive_car_ratio_score,
      stability: value.historical_relation?.stability_score,
    },
    currentResponseWeights: {
      positiveSpreadOpportunity: value.current_response?.positive_spread_opportunity_score,
      volumeConfirmation: value.current_response?.volume_confirmation_score,
      shortResponseTurn: value.current_response?.short_response_turn_score,
    },
    followerMixWeights: {
      historicalRelation: value.follower?.historical_relation_score,
      currentResponse: value.follower?.current_response_score,
    },
    leaderBonusCap: value.role_bonus_caps?.leader,
    followerBonusCap: value.role_bonus_caps?.follower,
  });
}

export function readRsLeadLagSettings(defaults = DEFAULT_RS_LEAD_LAG_SETTINGS) {
  if (typeof window === "undefined") return normalizeRsLeadLagSettings(defaults);
  try {
    const raw = window.localStorage.getItem(RS_LEAD_LAG_SETTINGS_STORAGE_KEY);
    return raw ? normalizeRsLeadLagSettings(JSON.parse(raw)) : normalizeRsLeadLagSettings(defaults);
  } catch {
    return normalizeRsLeadLagSettings(defaults);
  }
}

export function writeRsLeadLagSettings(value) {
  const normalized = normalizeRsLeadLagSettings(value);
  if (typeof window !== "undefined") {
    window.localStorage.setItem(RS_LEAD_LAG_SETTINGS_STORAGE_KEY, JSON.stringify(normalized));
    window.dispatchEvent(new CustomEvent(RS_LEAD_LAG_SETTINGS_EVENT, { detail: normalized }));
  }
  return normalized;
}
