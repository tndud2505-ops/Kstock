import type {
  PublicQualityDetailWeights,
  PublicSignalRow,
  PublicUserScorePreset,
  PublicUserScoreState,
  PublicUserScoreWeights,
} from "../types/publicSignals";

export const SHARED_USER_SCORE_STORAGE_KEY = "kiwom.userScoreSettings.v1";

export const DEFAULT_MAIN_WEIGHTS: PublicUserScoreWeights = {
  rs: 50,
  chart: 35,
  quality: 15,
};

export const DEFAULT_QUALITY_WEIGHTS: PublicQualityDetailWeights = {
  atr: 25,
  gap20: 25,
  gap60: 25,
  vol_ratio: 25,
};

export const USER_SCORE_PRESETS: Array<{
  value: PublicUserScorePreset;
  label: string;
  description: string;
  weights?: PublicUserScoreWeights;
}> = [
  { value: "default", label: "기본", description: "저장된 기본 점수 순서를 그대로 봅니다." },
  { value: "rs_focus", label: "선후행주 우선", description: "업종 안에서 선행·후행 관계가 확인된 종목의 점수 비중을 더 크게 둡니다.", weights: { rs: 65, chart: 25, quality: 10 } },
  { value: "chart_focus", label: "차트 우선", description: "차트 유형 점수 비중을 더 크게 둡니다.", weights: { rs: 35, chart: 50, quality: 15 } },
  { value: "stability", label: "안정형", description: "품질과 과열 회피 쪽을 더 봅니다.", weights: { rs: 40, chart: 30, quality: 30 } },
  { value: "custom", label: "직접 조정", description: "선후행주, 차트, 품질 비중을 직접 맞춥니다." },
];

export function clampScore(value: number, min = 0, max = 100) {
  return Math.min(max, Math.max(min, value));
}

export function normalizeWeightMap<T extends Record<string, number>>(weights: T): T {
  const entries = Object.entries(weights) as Array<[keyof T, number]>;
  const total = entries.reduce((sum, [, value]) => sum + Math.max(0, value), 0);
  if (total <= 0) {
    const even = 100 / entries.length;
    return Object.fromEntries(entries.map(([key]) => [key, even])) as T;
  }
  return Object.fromEntries(entries.map(([key, value]) => [key, (Math.max(0, value) / total) * 100])) as T;
}

/**
 * Keep a percentage group at 100 while the user changes one member.
 * The remaining members preserve their current relative proportions.
 */
export function rebalanceWeightMap<T extends Record<string, number>>(
  weights: T,
  changedKey: keyof T,
  requestedValue: number,
): T {
  const keys = Object.keys(weights) as Array<keyof T>;
  const normalized = normalizeWeightMap(weights);
  const otherKeys = keys.filter((key) => key !== changedKey);
  const safeRequestedValue = Number.isFinite(requestedValue)
    ? requestedValue
    : Number(normalized[changedKey] ?? 0);
  const changedValue = Math.round(clampScore(safeRequestedValue));
  const result = { ...normalized } as T;

  if (otherKeys.length === 0) {
    result[changedKey] = 100 as T[keyof T];
    return result;
  }

  const remaining = 100 - changedValue;
  const currentOtherTotal = otherKeys.reduce(
    (sum, key) => sum + Math.max(0, Number(normalized[key] ?? 0)),
    0,
  );
  const shares = otherKeys.map((key) => currentOtherTotal > 0
    ? remaining * Math.max(0, Number(normalized[key] ?? 0)) / currentOtherTotal
    : remaining / otherKeys.length);
  let allocated = 0;
  shares.forEach((share, index) => {
    const value = Math.floor(share + Number.EPSILON);
    result[otherKeys[index]] = value as T[keyof T];
    allocated += value;
  });

  let remainder = remaining - allocated;
  let remainderIndex = 0;
  while (remainder > 0) {
    const key = otherKeys[remainderIndex % otherKeys.length];
    result[key] = (Number(result[key] ?? 0) + 1) as T[keyof T];
    remainder -= 1;
    remainderIndex += 1;
  }
  result[changedKey] = changedValue as T[keyof T];
  return result;
}

export function normalizedWeightFractions<T extends Record<string, number>>(weights: T): Record<keyof T, number> {
  const normalized = normalizeWeightMap(weights);
  return Object.fromEntries(
    (Object.entries(normalized) as Array<[keyof T, number]>).map(([key, value]) => [key, value / 100]),
  ) as Record<keyof T, number>;
}

export function qualityComponentScore(row: PublicSignalRow, key: keyof PublicQualityDetailWeights) {
  if (key === "atr") {
    const atr = row.atr;
    if (typeof atr !== "number" || !Number.isFinite(atr) || atr <= 0 || atr >= 3) return 0;
    return clampScore((1 - atr / 3) * 100);
  }
  if (key === "gap20") {
    const gap20 = row.gap20;
    if (typeof gap20 !== "number" || !Number.isFinite(gap20)) return 0;
    const distance = Math.abs(gap20 - 1.5);
    if (distance >= 8) return 0;
    return clampScore((1 - distance / 8) * 100);
  }
  if (key === "gap60") {
    const gap60 = row.gap60;
    if (typeof gap60 !== "number" || !Number.isFinite(gap60) || gap60 < -3 || gap60 > 10) return 0;
    const distance = Math.abs(gap60 - 2);
    return clampScore((1 - distance / 10) * 100);
  }
  const volRatio = row.vol_ratio;
  if (typeof volRatio !== "number" || !Number.isFinite(volRatio) || volRatio < 0.5 || volRatio > 3) return 0;
  const distance = Math.abs(volRatio - 1.2);
  return clampScore((1 - distance / 1.2) * 100);
}

export type PublicQualityScoreBreakdownItem = {
  key: keyof PublicQualityDetailWeights;
  rawValue: number | null;
  componentScore: number | null;
  weight: number;
  contribution: number | null;
};

export type PublicUserScoreOptions = {
  excludeVolumeConfirmation?: boolean;
  /** Read-only lead/lag replacement for the legacy `rs` component. */
  leadLagScore?: number | null;
};

export function qualityScoreBreakdown(
  row: PublicSignalRow,
  weights: PublicQualityDetailWeights,
  options: PublicUserScoreOptions = {},
) {
  const volumeUsedInLeadership = options.excludeVolumeConfirmation === true;
  const entries: Array<[keyof PublicQualityDetailWeights, number | null | undefined]> = [
    ["atr", row.atr],
    ["gap20", row.gap20],
    ["gap60", row.gap60],
    ["vol_ratio", volumeUsedInLeadership ? null : row.vol_ratio],
  ];
  const observedWeight = entries.reduce((sum, [key, rawValue]) => (
    typeof rawValue === "number" && Number.isFinite(rawValue)
      ? sum + Math.max(0, weights[key])
      : sum
  ), 0);
  const items: PublicQualityScoreBreakdownItem[] = entries.map(([key, rawValue]) => {
    if (typeof rawValue !== "number" || !Number.isFinite(rawValue) || observedWeight <= 0) {
      return {
        key,
        rawValue: null,
        componentScore: null,
        weight: 0,
        contribution: null,
      };
    }
    const weight = Math.max(0, weights[key]) / observedWeight * 100;
    const componentScore = qualityComponentScore(row, key);
    return {
      key,
      rawValue,
      componentScore,
      weight,
      contribution: componentScore * weight / 100,
    };
  });
  return {
    items,
    totalScore: Math.round(items.reduce((sum, item) => sum + (item.contribution ?? 0), 0) * 100) / 100,
  };
}

export function computeUserQualityScore(
  row: PublicSignalRow,
  weights: PublicQualityDetailWeights,
  options: PublicUserScoreOptions = {},
) {
  return qualityScoreBreakdown(row, weights, options).totalScore;
}

export function computeUserScore(
  row: PublicSignalRow,
  scoring: Pick<PublicUserScoreState, "mainWeights" | "qualityWeights">,
  options: PublicUserScoreOptions = {},
) {
  const fractions = normalizedWeightFractions(scoring.mainWeights);
  const qualityScore = computeUserQualityScore(row, scoring.qualityWeights, options);
  // `leadLagScore: null` means the analysis is unavailable for this symbol.
  // Exclude that component and re-normalize the observed weights instead of
  // turning an unavailable analysis into a zero score. When the option is not
  // supplied, preserve the old calculation for simulation/rollback callers.
  const hasLeadLagOverride = Object.prototype.hasOwnProperty.call(options, "leadLagScore");
  const primaryScore = hasLeadLagOverride ? options.leadLagScore : row.rs_score;
  const components: Array<[number | null | undefined, number]> = [
    [primaryScore, scoring.mainWeights.rs],
    [row.pattern_score, scoring.mainWeights.chart],
    [qualityScore, scoring.mainWeights.quality],
  ];
  const observedWeight = components.reduce(
    (sum, [value, weight]) => typeof value === "number" && Number.isFinite(value) ? sum + Math.max(0, weight) : sum,
    0,
  );
  if (observedWeight <= 0) return 0;
  const total = components.reduce(
    (sum, [value, weight]) => typeof value === "number" && Number.isFinite(value)
      ? sum + value * Math.max(0, weight) / observedWeight
      : sum,
    0,
  );
  return Math.round(total * 100) / 100;
}

export function createDefaultUserScoreState(
  mainWeights: PublicUserScoreWeights = DEFAULT_MAIN_WEIGHTS,
  qualityWeights: PublicQualityDetailWeights = DEFAULT_QUALITY_WEIGHTS,
): PublicUserScoreState {
  return {
    preset: "default",
    panelOpen: false,
    qualityDetailOpen: false,
    customActive: false,
    mainWeights,
    qualityWeights,
  };
}

function isWeightMap(value: unknown, keys: string[]) {
  if (!value || typeof value !== "object") return false;
  const record = value as Record<string, unknown>;
  return keys.every((key) => typeof record[key] === "number" && Number.isFinite(record[key]));
}

export function readSharedUserScoreState(fallbackMainWeights: PublicUserScoreWeights = DEFAULT_MAIN_WEIGHTS): PublicUserScoreState {
  if (typeof window === "undefined") return createDefaultUserScoreState(fallbackMainWeights);
  try {
    const raw = window.localStorage.getItem(SHARED_USER_SCORE_STORAGE_KEY);
    if (!raw) return createDefaultUserScoreState(fallbackMainWeights);
    const parsed = JSON.parse(raw) as Partial<PublicUserScoreState>;
    const mainWeights = isWeightMap(parsed.mainWeights, ["rs", "chart", "quality"])
      ? (parsed.mainWeights as PublicUserScoreWeights)
      : fallbackMainWeights;
    const qualityWeights = isWeightMap(parsed.qualityWeights, ["atr", "gap20", "gap60", "vol_ratio"])
      ? (parsed.qualityWeights as PublicQualityDetailWeights)
      : DEFAULT_QUALITY_WEIGHTS;
    const preset = USER_SCORE_PRESETS.some((item) => item.value === parsed.preset) ? parsed.preset! : "default";
    return {
      preset,
      panelOpen: Boolean(parsed.panelOpen),
      qualityDetailOpen: Boolean(parsed.qualityDetailOpen),
      customActive: Boolean(parsed.customActive) && preset !== "default",
      mainWeights,
      qualityWeights,
    };
  } catch {
    return createDefaultUserScoreState(fallbackMainWeights);
  }
}

export function writeSharedUserScoreState(state: PublicUserScoreState) {
  if (typeof window === "undefined") return;
  const payload: PublicUserScoreState = {
    preset: state.preset,
    panelOpen: state.panelOpen,
    qualityDetailOpen: state.qualityDetailOpen,
    customActive: state.customActive,
    mainWeights: normalizeWeightMap(state.mainWeights),
    qualityWeights: normalizeWeightMap(state.qualityWeights),
  };
  window.localStorage.setItem(SHARED_USER_SCORE_STORAGE_KEY, JSON.stringify(payload));
}
