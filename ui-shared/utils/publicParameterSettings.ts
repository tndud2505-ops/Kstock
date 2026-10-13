import type { ChartComparison } from "../types/chartComparison";
import {
  DEFAULT_ANOMALY_SIMULATION_SETTINGS,
  anomalySettingsFromScoreParameters,
  computePublicAnomalyPenalty,
  normalizeAnomalySimulationSettings,
  readAnomalySimulationSettings,
  type PublicAnomalySimulationSettings,
  type PublicAnomalyScoreObservation,
  writeAnomalySimulationSettings,
} from "./anomalySimulationSettings";
import {
  DEFAULT_CHART_TYPE_SCORES,
  DEFAULT_MAIN_WEIGHTS,
  DEFAULT_QUALITY_WEIGHTS,
  computeUserChartTypeScore,
  computeUserQualityScore,
  effectiveLeadLagScore,
  normalizedWeightFractions,
  normalizeWeightMap,
  normalizeChartTypeScores,
  rebalanceWeightMap,
  readSharedUserScoreState,
  writeSharedUserScoreState,
} from "./userScore";
import type {
  PublicChartTypeScores,
  PublicQualityDetailWeights,
  PublicSignalRow,
  PublicUserScoreWeights,
} from "../types/publicSignals";
import type { PublicParameterDefaults } from "../types/publicParameters";

export const PUBLIC_PARAMETER_SETTINGS_EVENT = "kiwom:public-parameter-settings-change";
export const PUBLIC_PARAMETER_SETTINGS_META_STORAGE_KEY = "kstock.public.parameterSettingsMeta.v1";

export type PublicParameterOverrideState = {
  score: boolean;
  anomaly: boolean;
};

const SCORE_BASIS_KEY = "kstock.public.chartScoreBasis.v1";
function readScoreBasis(): "current" | "comparison" {
  // Public UI now has one basis. Ignore the retired browser-only legacy choice.
  return "comparison";
}
function writeScoreBasis(value: "current" | "comparison" | undefined) {
  if (value === undefined || typeof window === "undefined") return;
  try { window.localStorage.setItem(SCORE_BASIS_KEY, "comparison"); } catch { /* Browser storage unavailable. */ }
}
const DEFAULT_OVERRIDE_STATE: PublicParameterOverrideState = {
  score: false,
  anomaly: false,
};

export type PublicParameterSettings = {
  scoreBasis?: "current" | "comparison";
  mainWeights: PublicUserScoreWeights;
  qualityWeights: PublicQualityDetailWeights;
  chartTypeScores: PublicChartTypeScores;
  anomaly: PublicAnomalySimulationSettings;
  customActive: PublicParameterOverrideState;
};

export const DEFAULT_PUBLIC_PARAMETER_SETTINGS: PublicParameterSettings = {
  scoreBasis: "comparison",
  mainWeights: DEFAULT_MAIN_WEIGHTS,
  qualityWeights: DEFAULT_QUALITY_WEIGHTS,
  chartTypeScores: DEFAULT_CHART_TYPE_SCORES,
  anomaly: { ...DEFAULT_ANOMALY_SIMULATION_SETTINGS, maxPenalty: 0 },
  customActive: DEFAULT_OVERRIDE_STATE,
};

/** One score basis for search, filters, sorting and active stock detail. */
export function effectivePublicScore(
  row: Pick<Partial<PublicSignalRow>, "lead_lag_score" | "rs_score" | "lead_lag_status" | "chart_type_score"
    | "trend_structure_score" | "quality_score" | "atr" | "atr_definition" | "vol_ratio">
    & { pattern_name?: string | null }
    & PublicAnomalyScoreObservation,
  settings: PublicParameterSettings,
  comparison?: ChartComparison | null,
) {
  const fractions = normalizedWeightFractions(settings.mainWeights);
  const leadLagScore = effectiveLeadLagScore(row);
  const compare = settings.scoreBasis !== "current";
  const available = comparison?.status === "ok" && comparison.score_effect === "public_comparison_only";
  const chartTypeScore = compare ? available ? comparison.chartScore : null : computeUserChartTypeScore(row.pattern_name, settings.chartTypeScores);
  const trendStructureScore = compare ? available ? comparison.trendScore : null : row.trend_structure_score ?? 0;
  const qualityScore = settings.customActive.score
    ? computeUserQualityScore({
        atr: row.atr,
        vol_ratio: row.vol_ratio,
      }, settings.qualityWeights)
    : row.quality_score ?? 0;
  const baseScore = leadLagScore * fractions.lead_lag
    + (chartTypeScore ?? 0) * fractions.chart_type
    + (trendStructureScore ?? 0) * fractions.trend_structure
    + qualityScore * fractions.quality;
  const anomalyPenalty = settings.anomaly.maxPenalty === 0
    ? 0 : computePublicAnomalyPenalty(row, settings.anomaly);
  return {
    leadLagScore,
    chartTypeScore,
    trendStructureScore,
    qualityScore,
    anomalyPenalty,
    totalScore: chartTypeScore === null || trendStructureScore === null ? null : Math.round(Math.max(0, baseScore - (anomalyPenalty ?? 0)) * 100) / 100,
  };
}

export type PublicParameterSettingsPatch = {
  scoreBasis?: "current" | "comparison";
  mainWeights?: Partial<PublicUserScoreWeights>;
  qualityWeights?: Partial<PublicQualityDetailWeights>;
  chartTypeScores?: Partial<PublicChartTypeScores>;
  anomaly?: Pick<Partial<PublicAnomalySimulationSettings>, "maxPenalty">;
};

function announcePublicParameterSettingsChange() {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(PUBLIC_PARAMETER_SETTINGS_EVENT));
  }
}

type StoredPublicParameterSettingsMeta = {
  schemaVersion: 1;
  profileFingerprint: string | null;
  customActive: PublicParameterOverrideState;
};

function readStoredOverrideState(legacyScoreActive = false): PublicParameterOverrideState {
  if (typeof window === "undefined") {
    return { ...DEFAULT_OVERRIDE_STATE, score: legacyScoreActive };
  }
  try {
    const raw = window.localStorage.getItem(PUBLIC_PARAMETER_SETTINGS_META_STORAGE_KEY);
    if (!raw) return { ...DEFAULT_OVERRIDE_STATE, score: legacyScoreActive };
    const parsed = JSON.parse(raw) as Partial<StoredPublicParameterSettingsMeta>;
    if (parsed.schemaVersion !== 1 || !parsed.customActive) {
      return { ...DEFAULT_OVERRIDE_STATE, score: legacyScoreActive };
    }
    return {
      score: Boolean(parsed.customActive.score),
      anomaly: Boolean(parsed.customActive.anomaly),
    };
  } catch {
    return { ...DEFAULT_OVERRIDE_STATE, score: legacyScoreActive };
  }
}

function writeStoredOverrideState(
  customActive: PublicParameterOverrideState,
  profileFingerprint?: string,
) {
  if (typeof window === "undefined") return;
  try {
    const stored: StoredPublicParameterSettingsMeta = {
      schemaVersion: 1,
      profileFingerprint: profileFingerprint || null,
      customActive,
    };
    window.localStorage.setItem(PUBLIC_PARAMETER_SETTINGS_META_STORAGE_KEY, JSON.stringify(stored));
  } catch {
    // localStorage can be unavailable in private or embedded contexts.
  }
}

export function publicParameterSettingsFromDefaults(
  value: PublicParameterDefaults | null | undefined,
): PublicParameterSettings {
  if (!value) return DEFAULT_PUBLIC_PARAMETER_SETTINGS;
  const outer = value.shortterm.score.outer as typeof value.shortterm.score.outer & {
    rs?: number;
    pattern?: number;
  };
  return {
    scoreBasis: "comparison",
    mainWeights: {
      lead_lag: outer.lead_lag ?? outer.rs ?? DEFAULT_MAIN_WEIGHTS.lead_lag,
      chart_type: outer.chart_type ?? 0,
      trend_structure: outer.trend_structure ?? outer.pattern ?? DEFAULT_MAIN_WEIGHTS.trend_structure,
      quality: outer.quality ?? DEFAULT_MAIN_WEIGHTS.quality,
    },
    qualityWeights: {
      atr: value.shortterm.score.quality.component_weights.atr,
      vol_ratio: value.shortterm.score.quality.component_weights.volume,
    },
    chartTypeScores: normalizeChartTypeScores(
      value.shortterm.score.chart_type?.type_scores as Partial<PublicChartTypeScores> | undefined,
    ),
    anomaly: anomalySettingsFromScoreParameters(
      value.anomaly.score_parameters,
      value.anomaly.max_penalty ?? value.shortterm.score.anomaly_max_penalty,
      value.anomaly.risk_scoring_version,
    ),
    customActive: DEFAULT_OVERRIDE_STATE,
  };
}

export function readPublicParameterSettings(
  defaults: PublicParameterSettings = DEFAULT_PUBLIC_PARAMETER_SETTINGS,
  profileFingerprint?: string,
): PublicParameterSettings {
  const userScore = readSharedUserScoreState(
    defaults.mainWeights,
    defaults.qualityWeights,
    defaults.chartTypeScores,
  );
  const customActive = readStoredOverrideState(userScore.customActive);
  customActive.score = customActive.score && userScore.customActive;
  return {
    scoreBasis: readScoreBasis(),
    mainWeights: customActive.score ? userScore.mainWeights : defaults.mainWeights,
    qualityWeights: customActive.score ? userScore.qualityWeights : defaults.qualityWeights,
    chartTypeScores: customActive.score ? userScore.chartTypeScores : defaults.chartTypeScores,
    anomaly: customActive.anomaly
      ? {
          ...normalizeAnomalySimulationSettings(defaults.anomaly),
          maxPenalty: readAnomalySimulationSettings(defaults.anomaly, profileFingerprint).maxPenalty,
        }
      : normalizeAnomalySimulationSettings(defaults.anomaly),
    customActive,
  };
}

function rebalancePatchedWeights<T extends Record<string, number>>(
  current: T,
  patch: Partial<T> | undefined,
): T {
  const entries = Object.entries(patch || {}).filter(([, value]) => (
    typeof value === "number" && Number.isFinite(value)
  )) as Array<[keyof T, number]>;
  return entries.reduce(
    (next, [key, value]) => rebalanceWeightMap(next, key, value),
    current,
  );
}

export function updatePublicParameterSettings(
  patch: PublicParameterSettingsPatch,
  defaults: PublicParameterSettings = DEFAULT_PUBLIC_PARAMETER_SETTINGS,
  profileFingerprint?: string,
): PublicParameterSettings {
  const currentSettings = readPublicParameterSettings(defaults, profileFingerprint);
  writeScoreBasis(patch.scoreBasis);
  const currentUserScore = readSharedUserScoreState(
    defaults.mainWeights,
    defaults.qualityWeights,
    defaults.chartTypeScores,
  );
  const nextMainWeights = rebalancePatchedWeights(currentSettings.mainWeights, patch.mainWeights);
  const nextQualityWeights = rebalancePatchedWeights(currentSettings.qualityWeights, patch.qualityWeights);
  const nextChartTypeScores = normalizeChartTypeScores(
    { ...currentSettings.chartTypeScores, ...patch.chartTypeScores },
    defaults.chartTypeScores,
  );
  try {
    if (patch.mainWeights || patch.qualityWeights || patch.chartTypeScores) {
      writeSharedUserScoreState({
        ...currentUserScore,
        preset: "custom",
        customActive: true,
        mainWeights: nextMainWeights,
        qualityWeights: nextQualityWeights,
        chartTypeScores: nextChartTypeScores,
      });
    }
    if (patch.anomaly) {
      writeAnomalySimulationSettings({
        ...normalizeAnomalySimulationSettings(defaults.anomaly),
        maxPenalty: patch.anomaly.maxPenalty ?? currentSettings.anomaly.maxPenalty,
      }, profileFingerprint, true);
    }
    writeStoredOverrideState({
      score: currentSettings.customActive.score || Boolean(
        patch.mainWeights || patch.qualityWeights || patch.chartTypeScores
      ),
      anomaly: currentSettings.customActive.anomaly || Boolean(patch.anomaly),
    }, profileFingerprint);
  } finally {
    announcePublicParameterSettingsChange();
  }
  return readPublicParameterSettings(defaults, profileFingerprint);
}

export function commitPublicParameterSettings(
  patch: PublicParameterSettingsPatch,
  defaults: PublicParameterSettings = DEFAULT_PUBLIC_PARAMETER_SETTINGS,
  profileFingerprint?: string,
): PublicParameterSettings {
  const currentSettings = readPublicParameterSettings(defaults, profileFingerprint);
  writeScoreBasis(patch.scoreBasis);
  const currentUserScore = readSharedUserScoreState(
    defaults.mainWeights,
    defaults.qualityWeights,
    defaults.chartTypeScores,
  );
  try {
    if (patch.mainWeights || patch.qualityWeights || patch.chartTypeScores) {
      writeSharedUserScoreState({
        ...currentUserScore,
        preset: "custom",
        customActive: true,
        mainWeights: normalizeWeightMap({
          ...currentSettings.mainWeights,
          ...patch.mainWeights,
        }),
        qualityWeights: normalizeWeightMap({
          ...currentSettings.qualityWeights,
          ...patch.qualityWeights,
        }),
        chartTypeScores: normalizeChartTypeScores({
          ...currentSettings.chartTypeScores,
          ...patch.chartTypeScores,
        }, defaults.chartTypeScores),
      });
    }
    if (patch.anomaly) {
      writeAnomalySimulationSettings({
        ...normalizeAnomalySimulationSettings(defaults.anomaly),
        maxPenalty: patch.anomaly.maxPenalty ?? currentSettings.anomaly.maxPenalty,
      }, profileFingerprint, true);
    }
    writeStoredOverrideState({
      score: currentSettings.customActive.score || Boolean(
        patch.mainWeights || patch.qualityWeights || patch.chartTypeScores
      ),
      anomaly: currentSettings.customActive.anomaly || Boolean(patch.anomaly),
    }, profileFingerprint);
  } finally {
    announcePublicParameterSettingsChange();
  }
  return readPublicParameterSettings(defaults, profileFingerprint);
}

export function restorePublicParameterSettings(
  settings: PublicParameterSettings,
  profileFingerprint?: string,
): PublicParameterSettings {
  writeScoreBasis("comparison");
  const normalizedAnomaly = normalizeAnomalySimulationSettings(settings.anomaly);
  const customActive = {
    score: Boolean(settings.customActive.score),
    anomaly: Boolean(settings.customActive.anomaly),
  };
  const currentUserScore = readSharedUserScoreState(
    settings.mainWeights,
    settings.qualityWeights,
    settings.chartTypeScores,
  );
  try {
    writeSharedUserScoreState({
      ...currentUserScore,
      preset: customActive.score ? "custom" : "default",
      customActive: customActive.score,
      mainWeights: normalizeWeightMap(settings.mainWeights),
      qualityWeights: normalizeWeightMap(settings.qualityWeights),
      chartTypeScores: normalizeChartTypeScores(settings.chartTypeScores),
    });
    writeAnomalySimulationSettings(
      normalizedAnomaly,
      profileFingerprint,
      customActive.anomaly,
    );
    writeStoredOverrideState(customActive, profileFingerprint);
  } finally {
    announcePublicParameterSettingsChange();
  }
  return {
    ...settings,
    scoreBasis: "comparison",
    mainWeights: normalizeWeightMap(settings.mainWeights),
    qualityWeights: normalizeWeightMap(settings.qualityWeights),
    chartTypeScores: normalizeChartTypeScores(settings.chartTypeScores),
    anomaly: normalizedAnomaly,
    customActive,
  };
}

export function resetPublicParameterSettings(
  defaults: PublicParameterSettings = DEFAULT_PUBLIC_PARAMETER_SETTINGS,
  profileFingerprint?: string,
): PublicParameterSettings {
  const currentUserScore = readSharedUserScoreState(
    defaults.mainWeights,
    defaults.qualityWeights,
    defaults.chartTypeScores,
  );
  try {
    writeSharedUserScoreState({
      ...currentUserScore,
      preset: "default",
      customActive: false,
      mainWeights: defaults.mainWeights,
      qualityWeights: defaults.qualityWeights,
      chartTypeScores: defaults.chartTypeScores,
    });
    writeAnomalySimulationSettings({
      ...normalizeAnomalySimulationSettings(defaults.anomaly),
      panelOpen: currentUserScore.panelOpen,
    }, profileFingerprint, false);
    writeScoreBasis("comparison");
    writeStoredOverrideState(DEFAULT_OVERRIDE_STATE, profileFingerprint);
  } finally {
    announcePublicParameterSettingsChange();
  }
  return readPublicParameterSettings(defaults, profileFingerprint);
}
