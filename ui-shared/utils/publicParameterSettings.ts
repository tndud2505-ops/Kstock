import {
  DEFAULT_ANOMALY_SIMULATION_SETTINGS,
  anomalySettingsFromScoreParameters,
  normalizeAnomalySimulationSettings,
  readAnomalySimulationSettings,
  type PublicAnomalySimulationSettings,
  writeAnomalySimulationSettings,
} from "./anomalySimulationSettings";
import {
  DEFAULT_RS_SCORE_SETTINGS,
  normalizeRsScoreSettings,
  readSharedRsScoreSettings,
  type PublicRsScoreSettings,
  writeSharedRsScoreSettings,
} from "./rsScoreSettings";
import {
  DEFAULT_MAIN_WEIGHTS,
  DEFAULT_QUALITY_WEIGHTS,
  normalizeWeightMap,
  rebalanceWeightMap,
  readSharedUserScoreState,
  writeSharedUserScoreState,
} from "./userScore";
import type {
  PublicQualityDetailWeights,
  PublicUserScoreWeights,
} from "../types/publicSignals";
import type { PublicParameterDefaults } from "../types/publicParameters";

export const PUBLIC_PARAMETER_SETTINGS_EVENT = "kiwom:public-parameter-settings-change";
export const PUBLIC_PARAMETER_SETTINGS_META_STORAGE_KEY = "kstock.public.parameterSettingsMeta.v1";

export type PublicParameterOverrideState = {
  score: boolean;
  rs: boolean;
  anomaly: boolean;
};

const DEFAULT_OVERRIDE_STATE: PublicParameterOverrideState = {
  score: false,
  rs: false,
  anomaly: false,
};

export type PublicParameterSettings = {
  rs: PublicRsScoreSettings;
  mainWeights: PublicUserScoreWeights;
  qualityWeights: PublicQualityDetailWeights;
  anomaly: PublicAnomalySimulationSettings;
  customActive: PublicParameterOverrideState;
};

export const DEFAULT_PUBLIC_PARAMETER_SETTINGS: PublicParameterSettings = {
  rs: DEFAULT_RS_SCORE_SETTINGS,
  mainWeights: DEFAULT_MAIN_WEIGHTS,
  qualityWeights: DEFAULT_QUALITY_WEIGHTS,
  anomaly: DEFAULT_ANOMALY_SIMULATION_SETTINGS,
  customActive: DEFAULT_OVERRIDE_STATE,
};

export type PublicParameterSettingsPatch = {
  rs?: Partial<PublicRsScoreSettings>;
  mainWeights?: Partial<PublicUserScoreWeights>;
  qualityWeights?: Partial<PublicQualityDetailWeights>;
  anomaly?: Partial<PublicAnomalySimulationSettings>;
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
      rs: Boolean(parsed.customActive.rs),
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
  return {
    rs: normalizeRsScoreSettings({
      panelOpen: false,
      gapWeight: value.shortterm.score.rs.gap_weight,
      similarityWeight: value.shortterm.score.rs.similarity_weight,
      scoreMax: value.shortterm.score.rs.score_max,
    }),
    mainWeights: {
      rs: value.shortterm.score.outer.rs,
      chart: value.shortterm.score.outer.pattern,
      quality: value.shortterm.score.outer.quality,
    },
    qualityWeights: {
      atr: value.shortterm.score.quality.component_weights.atr,
      gap20: value.shortterm.score.quality.component_weights.gap20,
      gap60: value.shortterm.score.quality.component_weights.gap60,
      vol_ratio: value.shortterm.score.quality.component_weights.volume,
    },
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
  const userScore = readSharedUserScoreState(defaults.mainWeights);
  const customActive = readStoredOverrideState(userScore.customActive);
  return {
    rs: customActive.rs
      ? readSharedRsScoreSettings(defaults.rs)
      : normalizeRsScoreSettings(defaults.rs),
    mainWeights: customActive.score ? userScore.mainWeights : defaults.mainWeights,
    qualityWeights: customActive.score ? userScore.qualityWeights : defaults.qualityWeights,
    anomaly: customActive.anomaly
      ? readAnomalySimulationSettings(defaults.anomaly, profileFingerprint)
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

function applyWeightPatch<T extends Record<string, number>>(
  current: T,
  patch: Partial<T> | undefined,
): T {
  const numericPatch = Object.fromEntries(
    Object.entries(patch || {}).filter(([, value]) => (
      typeof value === "number" && Number.isFinite(value)
    )),
  ) as Partial<T>;
  if (Object.keys(numericPatch).length === Object.keys(current).length) {
    return normalizeWeightMap({ ...current, ...numericPatch }) as T;
  }
  return rebalancePatchedWeights(current, numericPatch);
}

export function updatePublicParameterSettings(
  patch: PublicParameterSettingsPatch,
  defaults: PublicParameterSettings = DEFAULT_PUBLIC_PARAMETER_SETTINGS,
  profileFingerprint?: string,
): PublicParameterSettings {
  const currentSettings = readPublicParameterSettings(defaults, profileFingerprint);
  const currentUserScore = readSharedUserScoreState(defaults.mainWeights);
  const nextMainWeights = rebalancePatchedWeights(currentSettings.mainWeights, patch.mainWeights);
  const nextQualityWeights = rebalancePatchedWeights(currentSettings.qualityWeights, patch.qualityWeights);
  const nextRsWeights = rebalancePatchedWeights(
    {
      gapWeight: currentSettings.rs.gapWeight,
      similarityWeight: currentSettings.rs.similarityWeight,
    },
    {
      gapWeight: patch.rs?.gapWeight,
      similarityWeight: patch.rs?.similarityWeight,
    },
  );
  const nextPeriodWeights = rebalancePatchedWeights(
    {
      shortTodayWeight: currentSettings.anomaly.shortTodayWeight,
      shortFiveDayWeight: currentSettings.anomaly.shortFiveDayWeight,
      shortTwentyDayWeight: currentSettings.anomaly.shortTwentyDayWeight,
    },
    {
      shortTodayWeight: patch.anomaly?.shortTodayWeight,
      shortFiveDayWeight: patch.anomaly?.shortFiveDayWeight,
      shortTwentyDayWeight: patch.anomaly?.shortTwentyDayWeight,
    },
  );
  const nextCompositeWeights = rebalancePatchedWeights(
    {
      shortFlowWeight: currentSettings.anomaly.shortFlowWeight,
      loanBalanceWeight: currentSettings.anomaly.loanBalanceWeight,
    },
    {
      shortFlowWeight: patch.anomaly?.shortFlowWeight,
      loanBalanceWeight: patch.anomaly?.loanBalanceWeight,
    },
  );
  const nextEvidenceWeights = applyWeightPatch(
    {
      shortVolumeFlowWeight: currentSettings.anomaly.shortVolumeFlowWeight,
      shortValueRatioWeight: currentSettings.anomaly.shortValueRatioWeight,
      shortValueSpikeWeight: currentSettings.anomaly.shortValueSpikeWeight,
    },
    {
      shortVolumeFlowWeight: patch.anomaly?.shortVolumeFlowWeight,
      shortValueRatioWeight: patch.anomaly?.shortValueRatioWeight,
      shortValueSpikeWeight: patch.anomaly?.shortValueSpikeWeight,
    },
  );
  try {
    if (patch.rs) {
      writeSharedRsScoreSettings({
        ...currentSettings.rs,
        ...patch.rs,
        ...nextRsWeights,
      });
    }
    if (patch.mainWeights || patch.qualityWeights) {
      writeSharedUserScoreState({
        ...currentUserScore,
        preset: "custom",
        customActive: true,
        mainWeights: nextMainWeights,
        qualityWeights: nextQualityWeights,
      });
    }
    if (patch.anomaly) {
      writeAnomalySimulationSettings({
        ...currentSettings.anomaly,
        ...patch.anomaly,
        ...nextPeriodWeights,
        ...nextCompositeWeights,
        ...nextEvidenceWeights,
      }, profileFingerprint, true);
    }
    writeStoredOverrideState({
      score: currentSettings.customActive.score || Boolean(patch.mainWeights || patch.qualityWeights),
      rs: currentSettings.customActive.rs || Boolean(patch.rs),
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
  const currentUserScore = readSharedUserScoreState(defaults.mainWeights);
  try {
    if (patch.rs) {
      writeSharedRsScoreSettings({
        ...currentSettings.rs,
        ...patch.rs,
      });
    }
    if (patch.mainWeights || patch.qualityWeights) {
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
      });
    }
    if (patch.anomaly) {
      writeAnomalySimulationSettings({
        ...currentSettings.anomaly,
        ...patch.anomaly,
      }, profileFingerprint, true);
    }
    writeStoredOverrideState({
      score: currentSettings.customActive.score || Boolean(patch.mainWeights || patch.qualityWeights),
      rs: currentSettings.customActive.rs || Boolean(patch.rs),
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
  const normalizedRs = normalizeRsScoreSettings(settings.rs);
  const normalizedAnomaly = normalizeAnomalySimulationSettings(settings.anomaly);
  const customActive = {
    score: Boolean(settings.customActive.score),
    rs: Boolean(settings.customActive.rs),
    anomaly: Boolean(settings.customActive.anomaly),
  };
  const currentUserScore = readSharedUserScoreState(settings.mainWeights);
  try {
    writeSharedRsScoreSettings(normalizedRs);
    writeSharedUserScoreState({
      ...currentUserScore,
      preset: customActive.score ? "custom" : "default",
      customActive: customActive.score,
      mainWeights: normalizeWeightMap(settings.mainWeights),
      qualityWeights: normalizeWeightMap(settings.qualityWeights),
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
    rs: normalizedRs,
    mainWeights: normalizeWeightMap(settings.mainWeights),
    qualityWeights: normalizeWeightMap(settings.qualityWeights),
    anomaly: normalizedAnomaly,
    customActive,
  };
}

export function resetPublicParameterSettings(
  defaults: PublicParameterSettings = DEFAULT_PUBLIC_PARAMETER_SETTINGS,
  profileFingerprint?: string,
): PublicParameterSettings {
  const currentUserScore = readSharedUserScoreState(defaults.mainWeights);
  try {
    writeSharedRsScoreSettings({
      ...normalizeRsScoreSettings(defaults.rs),
      panelOpen: currentUserScore.panelOpen,
    });
    writeSharedUserScoreState({
      ...currentUserScore,
      preset: "default",
      customActive: false,
      mainWeights: defaults.mainWeights,
      qualityWeights: defaults.qualityWeights,
    });
    writeAnomalySimulationSettings({
      ...normalizeAnomalySimulationSettings(defaults.anomaly),
      panelOpen: currentUserScore.panelOpen,
    }, profileFingerprint, false);
    writeStoredOverrideState(DEFAULT_OVERRIDE_STATE, profileFingerprint);
  } finally {
    announcePublicParameterSettingsChange();
  }
  return readPublicParameterSettings(defaults, profileFingerprint);
}
