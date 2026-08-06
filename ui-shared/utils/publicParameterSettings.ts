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
  RS_SCORE_STORAGE_KEY,
  normalizeRsScoreSettings,
  readSharedRsScoreSettings,
  type PublicRsScoreSettings,
  writeSharedRsScoreSettings,
} from "./rsScoreSettings";
import {
  DEFAULT_MAIN_WEIGHTS,
  DEFAULT_QUALITY_WEIGHTS,
  readSharedUserScoreState,
  writeSharedUserScoreState,
} from "./userScore";
import type {
  PublicQualityDetailWeights,
  PublicUserScoreState,
  PublicUserScoreWeights,
} from "../types/publicSignals";
import type { PublicParameterDefaults } from "../types/publicParameters";

export const PUBLIC_PARAMETER_SETTINGS_EVENT = "kiwom:public-parameter-settings-change";

export type PublicParameterSettings = {
  rs: PublicRsScoreSettings;
  mainWeights: PublicUserScoreWeights;
  qualityWeights: PublicQualityDetailWeights;
  anomaly: PublicAnomalySimulationSettings;
};

export const DEFAULT_PUBLIC_PARAMETER_SETTINGS: PublicParameterSettings = {
  rs: DEFAULT_RS_SCORE_SETTINGS,
  mainWeights: DEFAULT_MAIN_WEIGHTS,
  qualityWeights: DEFAULT_QUALITY_WEIGHTS,
  anomaly: DEFAULT_ANOMALY_SIMULATION_SETTINGS,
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

function writeUserScoreSettings(
  current: PublicUserScoreState,
  patch: PublicParameterSettingsPatch,
) {
  const hasScorePatch = patch.mainWeights || patch.qualityWeights;
  writeSharedUserScoreState({
    ...current,
    ...(hasScorePatch ? { preset: "custom", customActive: true } : {}),
    mainWeights: {
      ...current.mainWeights,
      ...patch.mainWeights,
    },
    qualityWeights: {
      ...current.qualityWeights,
      ...patch.qualityWeights,
    },
  });
}

function hasStoredRsSettings() {
  if (typeof window === "undefined") return false;
  try {
    return window.localStorage.getItem(RS_SCORE_STORAGE_KEY) !== null;
  } catch {
    return false;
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
    ),
  };
}

export function readPublicParameterSettings(
  defaults: PublicParameterSettings = DEFAULT_PUBLIC_PARAMETER_SETTINGS,
  profileFingerprint?: string,
): PublicParameterSettings {
  const userScore = readSharedUserScoreState(defaults.mainWeights);
  return {
    rs: hasStoredRsSettings()
      ? readSharedRsScoreSettings()
      : normalizeRsScoreSettings(defaults.rs),
    mainWeights: userScore.customActive ? userScore.mainWeights : defaults.mainWeights,
    qualityWeights: userScore.customActive ? userScore.qualityWeights : defaults.qualityWeights,
    anomaly: readAnomalySimulationSettings(defaults.anomaly, profileFingerprint),
  };
}

export function updatePublicParameterSettings(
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
      writeUserScoreSettings(
        {
          ...currentUserScore,
          mainWeights: currentSettings.mainWeights,
          qualityWeights: currentSettings.qualityWeights,
        },
        patch,
      );
    }
    if (patch.anomaly) {
      writeAnomalySimulationSettings({
        ...currentSettings.anomaly,
        ...patch.anomaly,
      }, profileFingerprint);
    }
  } finally {
    announcePublicParameterSettingsChange();
  }
  return readPublicParameterSettings(defaults, profileFingerprint);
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
    }, profileFingerprint);
  } finally {
    announcePublicParameterSettingsChange();
  }
  return readPublicParameterSettings(defaults, profileFingerprint);
}
