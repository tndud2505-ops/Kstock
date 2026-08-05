import type { PublicAnomalyScoreParameters, PublicAnomalyRiskWeights } from "../types/publicSimulation";

export const ANOMALY_MAX_PENALTY_STORAGE_KEY = "kstock.public.anomalyMaxPenalty.v1";
export const LEGACY_ANOMALY_SIMULATION_SETTINGS_STORAGE_KEY = "kstock.public.anomalySimulationSettings.v1";
export const LEGACY_V2_ANOMALY_SIMULATION_SETTINGS_STORAGE_KEY = "kstock.public.anomalySimulationSettings.v2";
export const ANOMALY_SIMULATION_SETTINGS_STORAGE_KEY = "kstock.public.anomalySimulationSettings.v3";

export type PublicAnomalySimulationSettings = {
  panelOpen: boolean;
  maxPenalty: number;
  shortFlowWeight: number;
  shortTodayWeight: number;
  shortFiveDayWeight: number;
  shortTwentyDayWeight: number;
  riskRangeScale: 0.8 | 1 | 1.2;
};

export type AnomalyPeriodWeightKey =
  | "shortTodayWeight"
  | "shortFiveDayWeight"
  | "shortTwentyDayWeight";

export const DEFAULT_ANOMALY_SIMULATION_SETTINGS: PublicAnomalySimulationSettings = {
  panelOpen: false,
  maxPenalty: 10,
  shortFlowWeight: 85,
  shortTodayWeight: 50,
  shortFiveDayWeight: 30,
  shortTwentyDayWeight: 20,
  riskRangeScale: 1,
};

const ANOMALY_PERIOD_WEIGHT_VALUES = {
  shortTodayWeight: [30, 40, 50, 60, 70],
  shortFiveDayWeight: [20, 30, 40, 50],
  shortTwentyDayWeight: [10, 20, 30, 40, 50],
} as const;

const VALID_ANOMALY_PERIOD_PROFILES = ANOMALY_PERIOD_WEIGHT_VALUES.shortTodayWeight.flatMap(
  (shortTodayWeight) => ANOMALY_PERIOD_WEIGHT_VALUES.shortFiveDayWeight.flatMap(
    (shortFiveDayWeight) => ANOMALY_PERIOD_WEIGHT_VALUES.shortTwentyDayWeight
      .filter((shortTwentyDayWeight) => shortTodayWeight + shortFiveDayWeight + shortTwentyDayWeight === 100)
      .map((shortTwentyDayWeight) => ({ shortTodayWeight, shortFiveDayWeight, shortTwentyDayWeight })),
  ),
);

function finiteNumber(value: unknown, fallback: number) {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function clamp(value: number, minimum: number, maximum: number) {
  return Math.max(minimum, Math.min(maximum, value));
}

function nearestAllowed(value: number, values: readonly number[]) {
  return values.reduce((best, current) => (
    Math.abs(current - value) < Math.abs(best - value) ? current : best
  ));
}

function nearestPeriodProfile(
  desired: Pick<PublicAnomalySimulationSettings, AnomalyPeriodWeightKey>,
  fixedKey?: AnomalyPeriodWeightKey,
) {
  const fixedValue = fixedKey ? desired[fixedKey] : null;
  const candidates = fixedKey
    ? VALID_ANOMALY_PERIOD_PROFILES.filter((candidate) => candidate[fixedKey] === fixedValue)
    : VALID_ANOMALY_PERIOD_PROFILES;
  return candidates.reduce((best, candidate) => {
    const score = (Object.keys(desired) as AnomalyPeriodWeightKey[]).reduce(
      (total, key) => total + Math.abs(candidate[key] - desired[key]),
      0,
    );
    const bestScore = (Object.keys(desired) as AnomalyPeriodWeightKey[]).reduce(
      (total, key) => total + Math.abs(best[key] - desired[key]),
      0,
    );
    return score < bestScore ? candidate : best;
  });
}

export function normalizeAnomalySimulationSettings(
  value: Partial<PublicAnomalySimulationSettings> | null | undefined,
  fallback: PublicAnomalySimulationSettings = DEFAULT_ANOMALY_SIMULATION_SETTINGS,
): PublicAnomalySimulationSettings {
  const maxPenalty = clamp(finiteNumber(value?.maxPenalty, fallback.maxPenalty), 0, 10);
  const shortFlowWeight = nearestAllowed(
    finiteNumber(value?.shortFlowWeight, fallback.shortFlowWeight),
    [75, 80, 85, 90],
  );
  const shortTodayWeight = nearestAllowed(
    finiteNumber(value?.shortTodayWeight, fallback.shortTodayWeight),
    ANOMALY_PERIOD_WEIGHT_VALUES.shortTodayWeight,
  );
  const shortFiveDayWeight = nearestAllowed(
    finiteNumber(value?.shortFiveDayWeight, fallback.shortFiveDayWeight),
    ANOMALY_PERIOD_WEIGHT_VALUES.shortFiveDayWeight,
  );
  const derivedTwentyDayWeight = 100 - shortTodayWeight - shortFiveDayWeight;
  const shortTwentyDayWeight = nearestAllowed(
    finiteNumber(value?.shortTwentyDayWeight, derivedTwentyDayWeight),
    ANOMALY_PERIOD_WEIGHT_VALUES.shortTwentyDayWeight,
  );
  const periodProfile = nearestPeriodProfile({ shortTodayWeight, shortFiveDayWeight, shortTwentyDayWeight });
  const riskRangeScale = nearestAllowed(
    finiteNumber(value?.riskRangeScale, fallback.riskRangeScale),
    [0.8, 1, 1.2],
  ) as PublicAnomalySimulationSettings["riskRangeScale"];
  return {
    panelOpen: Boolean(value?.panelOpen ?? fallback.panelOpen),
    maxPenalty,
    shortFlowWeight,
    ...periodProfile,
    riskRangeScale,
  };
}

export function updateAnomalyPeriodWeight(
  settings: PublicAnomalySimulationSettings,
  key: AnomalyPeriodWeightKey,
  value: number,
): PublicAnomalySimulationSettings {
  const normalized = normalizeAnomalySimulationSettings(settings);
  const requestedValue = nearestAllowed(value, ANOMALY_PERIOD_WEIGHT_VALUES[key]);
  const periodProfile = nearestPeriodProfile(
    { ...normalized, [key]: requestedValue },
    key,
  );
  return { ...normalized, ...periodProfile };
}

export function anomalySettingsProfileFingerprint(
  profileId?: string | null,
  configFingerprint?: string | null,
) {
  const profile = String(profileId || "").trim();
  const config = String(configFingerprint || "").trim();
  return profile || config ? `${profile || "default"}:${config || "no-config"}` : undefined;
}

export function anomalySettingsFromScoreParameters(
  parameters: PublicAnomalyScoreParameters | {
    short_today_weight: number;
    short_5d_weight: number;
    short_20d_weight?: number;
    short_flow_weight: number;
    risk_range_scale: number;
  } | null | undefined,
  maxPenalty = DEFAULT_ANOMALY_SIMULATION_SETTINGS.maxPenalty,
): PublicAnomalySimulationSettings {
  if (!parameters) {
    return normalizeAnomalySimulationSettings({
      ...DEFAULT_ANOMALY_SIMULATION_SETTINGS,
      maxPenalty,
    });
  }
  const settings = "short_today_weight" in parameters
    ? {
        shortFlowWeight: parameters.short_flow_weight,
        shortTodayWeight: parameters.short_today_weight,
        shortFiveDayWeight: parameters.short_5d_weight,
        shortTwentyDayWeight: parameters.short_20d_weight
          ?? 100 - parameters.short_today_weight - parameters.short_5d_weight,
        riskRangeScale: parameters.risk_range_scale as 0.8 | 1 | 1.2,
      }
    : {
        shortFlowWeight: parameters.composite_weights.short_flow,
        shortTodayWeight: parameters.short_window_weights.short_today,
        shortFiveDayWeight: parameters.short_window_weights.short_5d,
        shortTwentyDayWeight: parameters.short_window_weights.short_20d,
        riskRangeScale: (
          (parameters.short_ratio_risk_full_pct - parameters.short_ratio_risk_start_pct) / 30
        ) as 0.8 | 1 | 1.2,
      };
  return normalizeAnomalySimulationSettings({
    ...DEFAULT_ANOMALY_SIMULATION_SETTINGS,
    ...settings,
    maxPenalty,
  });
}

export function anomalySimulationScoreParameters(
  settings: PublicAnomalySimulationSettings,
): PublicAnomalyScoreParameters {
  const normalized = normalizeAnomalySimulationSettings(settings);
  return {
    short_window_weights: {
      short_today: normalized.shortTodayWeight,
      short_5d: normalized.shortFiveDayWeight,
      short_20d: normalized.shortTwentyDayWeight,
    },
    composite_weights: {
      short_flow: normalized.shortFlowWeight,
      loan_balance: 100 - normalized.shortFlowWeight,
    },
    short_ratio_risk_start_pct: 10,
    short_ratio_risk_full_pct: 10 + 30 * normalized.riskRangeScale,
    loan_change_risk_start_pct: 10,
    loan_change_risk_full_pct: 10 + 40 * normalized.riskRangeScale,
    loan_requires_short_confirmation: true,
    net_short_balance_enabled: false,
  };
}

export function anomalySimulationRiskWeights(
  settings: PublicAnomalySimulationSettings,
): PublicAnomalyRiskWeights {
  return { max_penalty: normalizeAnomalySimulationSettings(settings).maxPenalty };
}

export type PublicAnomalyScoreObservation = {
  short_trade_ratio?: number | null;
  short_trade_ratio_5d?: number | null;
  short_trade_ratio_20d?: number | null;
  loan_change_5d_pct?: number | null;
};

export type PublicAnomalyRiskMetrics = {
  score: number | null;
  coverageRatio: number;
  confidence: "high" | "partial" | "low" | "insufficient";
};

function rounded(value: number, digits = 2) {
  const scale = 10 ** digits;
  return Math.round((value + Number.EPSILON) * scale) / scale;
}

function linearRisk(value: number, start: number, full: number) {
  return rounded(clamp(((value - start) / (full - start)) * 100, 0, 100));
}

/** Mirrors the reviewed Python score policy for browser-side candidate previews. */
export function computePublicAnomalyRiskMetrics(
  observation: PublicAnomalyScoreObservation,
  settings: PublicAnomalySimulationSettings,
): PublicAnomalyRiskMetrics {
  const profile = anomalySimulationScoreParameters(settings);
  const shortStart = profile.short_ratio_risk_start_pct;
  const shortFull = profile.short_ratio_risk_full_pct;
  const loanStart = profile.loan_change_risk_start_pct;
  const loanFull = profile.loan_change_risk_full_pct;
  const values = {
    short_today: finiteNumber(observation.short_trade_ratio, Number.NaN),
    short_5d: finiteNumber(observation.short_trade_ratio_5d, Number.NaN),
    short_20d: finiteNumber(observation.short_trade_ratio_20d, Number.NaN),
  };
  const scores = {
    short_today: Number.isFinite(values.short_today) ? linearRisk(values.short_today, shortStart, shortFull) : null,
    short_5d: Number.isFinite(values.short_5d) ? linearRisk(values.short_5d, shortStart, shortFull) : null,
    short_20d: Number.isFinite(values.short_20d) ? linearRisk(values.short_20d, shortStart, shortFull) : null,
  };
  const shortWeights = profile.short_window_weights;
  const observedWeight = (Object.keys(scores) as Array<keyof typeof scores>).reduce(
    (total, key) => total + (scores[key] === null ? 0 : shortWeights[key]),
    0,
  );
  const composite = profile.composite_weights;
  const loanValue = finiteNumber(observation.loan_change_5d_pct, Number.NaN);
  const loanObserved = Number.isFinite(loanValue);
  const coverageRatio = rounded(clamp(
    ((observedWeight / 100) * composite.short_flow + (loanObserved ? composite.loan_balance : 0)) / 100,
    0,
    1,
  ), 4);
  if (scores.short_today === null || observedWeight <= 0) {
    return { score: null, coverageRatio, confidence: "insufficient" };
  }
  const shortFlow = rounded(
    (Object.keys(scores) as Array<keyof typeof scores>).reduce(
      (total, key) => total + ((scores[key] ?? 0) * shortWeights[key]),
      0,
    ) / 100,
  );
  const loanScore = loanObserved
    ? rounded(linearRisk(loanValue, loanStart, loanFull) * (shortFlow / 100))
    : null;
  const score = rounded(clamp(
    (shortFlow * composite.short_flow + (loanScore ?? 0) * composite.loan_balance) / 100,
    0,
    100,
  ));
  const confidence = coverageRatio >= 0.85 ? "high" : coverageRatio >= 0.6 ? "partial" : "low";
  return { score, coverageRatio, confidence };
}

export function computePublicAnomalyRiskScore(
  observation: PublicAnomalyScoreObservation,
  settings: PublicAnomalySimulationSettings,
) {
  return computePublicAnomalyRiskMetrics(observation, settings).score;
}

type StoredAnomalySimulationSettings = {
  schemaVersion: 3;
  profileFingerprint: string | null;
  settings: PublicAnomalySimulationSettings;
};

function writeStoredSettings(
  settings: PublicAnomalySimulationSettings,
  profileFingerprint?: string,
) {
  const normalized = normalizeAnomalySimulationSettings(settings);
  const stored: StoredAnomalySimulationSettings = {
    schemaVersion: 3,
    profileFingerprint: profileFingerprint || null,
    settings: normalized,
  };
  window.localStorage.setItem(ANOMALY_SIMULATION_SETTINGS_STORAGE_KEY, JSON.stringify(stored));
  window.localStorage.setItem(ANOMALY_MAX_PENALTY_STORAGE_KEY, String(normalized.maxPenalty));
}

export function readAnomalySimulationSettings(
  fallback: PublicAnomalySimulationSettings = DEFAULT_ANOMALY_SIMULATION_SETTINGS,
  profileFingerprint?: string,
): PublicAnomalySimulationSettings {
  const normalizedFallback = normalizeAnomalySimulationSettings(fallback);
  if (typeof window === "undefined") return normalizedFallback;
  try {
    const raw = window.localStorage.getItem(ANOMALY_SIMULATION_SETTINGS_STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) as Partial<StoredAnomalySimulationSettings> : null;
    if (parsed?.schemaVersion === 3 && parsed.settings) {
      if (!profileFingerprint || parsed.profileFingerprint === profileFingerprint) {
        return normalizeAnomalySimulationSettings(parsed.settings, normalizedFallback);
      }
      if (parsed.profileFingerprint) {
        writeStoredSettings(normalizedFallback, profileFingerprint);
        return normalizedFallback;
      }
      const adopted = normalizeAnomalySimulationSettings(parsed.settings, normalizedFallback);
      writeStoredSettings(adopted, profileFingerprint);
      return adopted;
    }

    const legacyV2Raw = window.localStorage.getItem(LEGACY_V2_ANOMALY_SIMULATION_SETTINGS_STORAGE_KEY);
    const legacyV2Parsed = legacyV2Raw
      ? JSON.parse(legacyV2Raw) as { schemaVersion?: number; settings?: Partial<PublicAnomalySimulationSettings> }
      : null;
    const legacyRaw = window.localStorage.getItem(LEGACY_ANOMALY_SIMULATION_SETTINGS_STORAGE_KEY);
    const legacyParsed = legacyV2Parsed?.settings ?? (legacyRaw ? JSON.parse(legacyRaw) : parsed?.settings);
    const legacyPenaltyRaw = window.localStorage.getItem(ANOMALY_MAX_PENALTY_STORAGE_KEY);
    const legacyPenalty = legacyPenaltyRaw === null || legacyPenaltyRaw.trim() === ""
      ? Number.NaN
      : Number(legacyPenaltyRaw);
    const migrated = normalizeAnomalySimulationSettings(
      {
        ...normalizedFallback,
        ...legacyParsed,
        maxPenalty: Number.isFinite(legacyPenalty) ? legacyPenalty : legacyParsed?.maxPenalty,
      },
      normalizedFallback,
    );
    if (profileFingerprint) writeStoredSettings(migrated, profileFingerprint);
    return migrated;
  } catch {
    return normalizedFallback;
  }
}

export function writeAnomalySimulationSettings(
  settings: PublicAnomalySimulationSettings,
  profileFingerprint?: string,
) {
  if (typeof window === "undefined") return;
  try {
    writeStoredSettings(settings, profileFingerprint);
  } catch {
    // localStorage can be unavailable in private or embedded contexts.
  }
}
