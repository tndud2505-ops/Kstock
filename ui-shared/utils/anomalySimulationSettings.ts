import type { PublicAnomalyScoreParameters, PublicAnomalyRiskWeights } from "../types/publicSimulation";

export const ANOMALY_MAX_PENALTY_STORAGE_KEY = "kstock.public.anomalyMaxPenalty.v1";
export const ANOMALY_SIMULATION_SETTINGS_STORAGE_KEY = "kstock.public.anomalySimulationSettings.v1";

export type PublicAnomalySimulationSettings = {
  maxPenalty: number;
  shortFlowWeight: number;
  shortTodayWeight: number;
  shortFiveDayWeight: number;
  riskRangeScale: 0.8 | 1 | 1.2;
};

export const DEFAULT_ANOMALY_SIMULATION_SETTINGS: PublicAnomalySimulationSettings = {
  maxPenalty: 10,
  shortFlowWeight: 85,
  shortTodayWeight: 50,
  shortFiveDayWeight: 30,
  riskRangeScale: 1,
};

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

export function normalizeAnomalySimulationSettings(
  value: Partial<PublicAnomalySimulationSettings> | null | undefined,
  fallback: PublicAnomalySimulationSettings = DEFAULT_ANOMALY_SIMULATION_SETTINGS,
): PublicAnomalySimulationSettings {
  const maxPenalty = clamp(finiteNumber(value?.maxPenalty, fallback.maxPenalty), 0, 10);
  const shortFlowWeight = nearestAllowed(
    finiteNumber(value?.shortFlowWeight, fallback.shortFlowWeight),
    [75, 80, 85, 90],
  );
  const shortTodayWeight = clamp(
    Math.round(finiteNumber(value?.shortTodayWeight, fallback.shortTodayWeight) / 10) * 10,
    30,
    70,
  );
  const maxFiveDayWeight = Math.min(50, 90 - shortTodayWeight);
  const shortFiveDayWeight = clamp(
    Math.round(finiteNumber(value?.shortFiveDayWeight, fallback.shortFiveDayWeight) / 10) * 10,
    20,
    maxFiveDayWeight,
  );
  const riskRangeScale = nearestAllowed(
    finiteNumber(value?.riskRangeScale, fallback.riskRangeScale),
    [0.8, 1, 1.2],
  ) as PublicAnomalySimulationSettings["riskRangeScale"];
  return { maxPenalty, shortFlowWeight, shortTodayWeight, shortFiveDayWeight, riskRangeScale };
}

export function anomalySimulationScoreParameters(
  settings: PublicAnomalySimulationSettings,
): PublicAnomalyScoreParameters {
  const normalized = normalizeAnomalySimulationSettings(settings);
  const shortTwentyDayWeight = 100 - normalized.shortTodayWeight - normalized.shortFiveDayWeight;
  return {
    short_window_weights: {
      short_today: normalized.shortTodayWeight,
      short_5d: normalized.shortFiveDayWeight,
      short_20d: shortTwentyDayWeight,
    },
    composite_weights: {
      short_flow: normalized.shortFlowWeight,
      loan_balance: 100 - normalized.shortFlowWeight,
    },
    short_ratio_risk_start_pct: 10 * normalized.riskRangeScale,
    short_ratio_risk_full_pct: 40 * normalized.riskRangeScale,
    loan_change_risk_start_pct: 10 * normalized.riskRangeScale,
    loan_change_risk_full_pct: 50 * normalized.riskRangeScale,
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

function rounded(value: number, digits = 2) {
  const scale = 10 ** digits;
  return Math.round((value + Number.EPSILON) * scale) / scale;
}

function linearRisk(value: number, start: number, full: number) {
  return rounded(clamp(((value - start) / (full - start)) * 100, 0, 100));
}

/** Mirrors the reviewed Python score policy for browser-side candidate previews. */
export function computePublicAnomalyRiskScore(
  observation: PublicAnomalyScoreObservation,
  settings: PublicAnomalySimulationSettings,
) {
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
  if (scores.short_today === null || observedWeight <= 0) return null;
  const shortFlow = rounded(
    (Object.keys(scores) as Array<keyof typeof scores>).reduce(
      (total, key) => total + ((scores[key] ?? 0) * shortWeights[key]),
      0,
    ) / 100,
  );
  const loanValue = finiteNumber(observation.loan_change_5d_pct, Number.NaN);
  const loanScore = Number.isFinite(loanValue)
    ? rounded(linearRisk(loanValue, loanStart, loanFull) * (shortFlow / 100))
    : null;
  const composite = profile.composite_weights;
  return rounded(clamp((shortFlow * composite.short_flow + (loanScore ?? 0) * composite.loan_balance) / 100, 0, 100));
}

export function readAnomalySimulationSettings(
  fallback: PublicAnomalySimulationSettings = DEFAULT_ANOMALY_SIMULATION_SETTINGS,
): PublicAnomalySimulationSettings {
  if (typeof window === "undefined") return fallback;
  try {
    const raw = window.localStorage.getItem(ANOMALY_SIMULATION_SETTINGS_STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : null;
    const legacyPenaltyRaw = window.localStorage.getItem(ANOMALY_MAX_PENALTY_STORAGE_KEY);
    const legacyPenalty = legacyPenaltyRaw === null || legacyPenaltyRaw.trim() === ""
      ? Number.NaN
      : Number(legacyPenaltyRaw);
    return normalizeAnomalySimulationSettings(
      {
        maxPenalty: Number.isFinite(legacyPenalty) ? legacyPenalty : parsed?.maxPenalty,
        shortFlowWeight: fallback.shortFlowWeight,
        shortTodayWeight: fallback.shortTodayWeight,
        shortFiveDayWeight: fallback.shortFiveDayWeight,
        riskRangeScale: fallback.riskRangeScale,
      },
      fallback,
    );
  } catch {
    return fallback;
  }
}

export function writeAnomalySimulationSettings(settings: PublicAnomalySimulationSettings) {
  if (typeof window === "undefined") return;
  const normalized = normalizeAnomalySimulationSettings(settings);
  window.localStorage.setItem(ANOMALY_SIMULATION_SETTINGS_STORAGE_KEY, JSON.stringify(normalized));
  window.localStorage.setItem(ANOMALY_MAX_PENALTY_STORAGE_KEY, String(normalized.maxPenalty));
}
