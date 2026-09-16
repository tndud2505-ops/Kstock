export const SHARED_USER_SCORE_STORAGE_KEY = "kiwom.userScoreSettings.v1";

export const DEFAULT_MAIN_WEIGHTS = {
  lead_lag: 45,
  chart_type: 10,
  trend_structure: 30,
  quality: 15,
};

export const DEFAULT_QUALITY_WEIGHTS = {
  atr: 55,
  vol_ratio: 45,
};

export const DEFAULT_CHART_TYPE_SCORES = {
  TIGHT_BASE: 90,
  BREAKOUT_READY: 85,
  EARLY_TURN: 80,
  UP_CHANNEL: 75,
  WEAK_MIXED: 0,
  EXTENDED: 0,
  NONE: 0,
};

export function normalizeChartTypeScores(value, fallback = DEFAULT_CHART_TYPE_SCORES) {
  const source = value || {};
  return {
    TIGHT_BASE: clampScore(Number(source.TIGHT_BASE ?? fallback.TIGHT_BASE), 60, 100),
    BREAKOUT_READY: clampScore(Number(source.BREAKOUT_READY ?? fallback.BREAKOUT_READY), 60, 100),
    EARLY_TURN: clampScore(Number(source.EARLY_TURN ?? fallback.EARLY_TURN), 60, 100),
    UP_CHANNEL: clampScore(Number(source.UP_CHANNEL ?? fallback.UP_CHANNEL), 60, 100),
    WEAK_MIXED: clampScore(Number(source.WEAK_MIXED ?? fallback.WEAK_MIXED), 0, 40),
    EXTENDED: clampScore(Number(source.EXTENDED ?? fallback.EXTENDED), 0, 20),
    NONE: 0,
  };
}

export const USER_SCORE_PRESETS = [
  { value: "default", label: "기본", description: "저장된 기본 점수 순서를 그대로 봅니다." },
  { value: "rs_focus", label: "선행·후행 우선", description: "관계점수 비중을 더 크게 둡니다.", weights: { lead_lag: 55, chart_type: 10, trend_structure: 25, quality: 10 } },
  { value: "chart_focus", label: "차트 유형 우선", description: "차트 유형 자체의 비중을 더 크게 둡니다.", weights: { lead_lag: 35, chart_type: 25, trend_structure: 25, quality: 15 } },
  { value: "stability", label: "추세·품질 우선", description: "추세 위치와 거래 품질 비중을 더 크게 둡니다.", weights: { lead_lag: 35, chart_type: 5, trend_structure: 35, quality: 25 } },
  { value: "custom", label: "직접 조정", description: "네 요소의 비중을 직접 맞춥니다." },
];

export function clampScore(value, min = 0, max = 100) {
  return Math.min(max, Math.max(min, value));
}

export function normalizeWeightMap(weights) {
  const entries = Object.entries(weights);
  const total = entries.reduce((sum, [, value]) => sum + Math.max(0, value), 0);
  if (total <= 0) {
    const even = 100 / entries.length;
    return Object.fromEntries(entries.map(([key]) => [key, even]));
  }
  return Object.fromEntries(entries.map(([key, value]) => [key, (Math.max(0, value) / total) * 100]));
}

export function rebalanceWeightMap(weights, changedKey, requestedValue) {
  const keys = Object.keys(weights);
  const normalized = normalizeWeightMap(weights);
  const otherKeys = keys.filter((key) => key !== changedKey);
  const safeRequestedValue = Number.isFinite(requestedValue)
    ? requestedValue
    : Number(normalized[changedKey] ?? 0);
  const changedValue = Math.round(clampScore(safeRequestedValue));
  const result = { ...normalized };

  if (otherKeys.length === 0) {
    result[changedKey] = 100;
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
    result[otherKeys[index]] = value;
    allocated += value;
  });

  let remainder = remaining - allocated;
  let remainderIndex = 0;
  while (remainder > 0) {
    const key = otherKeys[remainderIndex % otherKeys.length];
    result[key] = Number(result[key] ?? 0) + 1;
    remainder -= 1;
    remainderIndex += 1;
  }
  result[changedKey] = changedValue;
  return result;
}

export function normalizedWeightFractions(weights) {
  const normalized = normalizeWeightMap(weights);
  return Object.fromEntries(Object.entries(normalized).map(([key, value]) => [key, value / 100]));
}

export function qualityComponentScore(row, key) {
  if (key === "atr") {
    const atr = row.atr;
    if (typeof atr !== "number" || !Number.isFinite(atr) || atr <= 0 || atr >= 3) return 0;
    return clampScore((1 - atr / 3) * 100);
  }
  const volRatio = row.vol_ratio;
  if (typeof volRatio !== "number" || !Number.isFinite(volRatio) || volRatio < 0.5 || volRatio > 3) return 0;
  const distance = Math.abs(volRatio - 1.2);
  return clampScore((1 - distance / 1.2) * 100);
}

export function qualityScoreBreakdown(row, weights) {
  const entries = [
    ["atr", row.atr],
    ["vol_ratio", row.vol_ratio],
  ];
  const observedWeight = entries.reduce((sum, [key, rawValue]) => (
    typeof rawValue === "number" && Number.isFinite(rawValue)
      ? sum + Math.max(0, weights[key])
      : sum
  ), 0);
  const items = entries.map(([key, rawValue]) => {
    if (typeof rawValue !== "number" || !Number.isFinite(rawValue) || observedWeight <= 0) {
      return { key, rawValue: null, componentScore: null, weight: 0, contribution: null };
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

export function computeUserQualityScore(row, weights) {
  return qualityScoreBreakdown(row, weights).totalScore;
}

export function computeUserChartTypeScore(patternName, scores) {
  const key = String(patternName || "NONE").trim().toUpperCase();
  return clampScore(Number(scores[key] ?? scores.NONE ?? 0));
}

export function effectiveLeadLagScore(row) {
  if (row.lead_lag_status === "relationship_unconfirmed" || row.lead_lag_status === "insufficient_sample") {
    return 50;
  }
  return row.lead_lag_score ?? row.rs_score ?? 0;
}

export function computeUserScore(row, scoring) {
  const fractions = normalizedWeightFractions(scoring.mainWeights);
  const qualityScore = computeUserQualityScore(row, scoring.qualityWeights);
  const total =
    effectiveLeadLagScore(row) * fractions.lead_lag +
    computeUserChartTypeScore(row.pattern_name, scoring.chartTypeScores) * fractions.chart_type +
    (row.trend_structure_score ?? 0) * fractions.trend_structure +
    qualityScore * fractions.quality;
  return Math.round(total * 100) / 100;
}

export function createDefaultUserScoreState(
  mainWeights = DEFAULT_MAIN_WEIGHTS,
  qualityWeights = DEFAULT_QUALITY_WEIGHTS,
  chartTypeScores = DEFAULT_CHART_TYPE_SCORES,
) {
  return {
    preset: "default",
    panelOpen: false,
    qualityDetailOpen: false,
    customActive: false,
    mainWeights,
    qualityWeights,
    chartTypeScores,
  };
}

function isWeightMap(value, keys) {
  if (!value || typeof value !== "object") return false;
  return keys.every((key) => typeof value[key] === "number" && Number.isFinite(value[key]));
}

export function readSharedUserScoreState(
  fallbackMainWeights = DEFAULT_MAIN_WEIGHTS,
  fallbackQualityWeights = DEFAULT_QUALITY_WEIGHTS,
  fallbackChartTypeScores = DEFAULT_CHART_TYPE_SCORES,
) {
  if (typeof window === "undefined") {
    return createDefaultUserScoreState(fallbackMainWeights, fallbackQualityWeights, fallbackChartTypeScores);
  }
  try {
    const raw = window.localStorage.getItem(SHARED_USER_SCORE_STORAGE_KEY);
    if (!raw) return createDefaultUserScoreState(fallbackMainWeights, fallbackQualityWeights, fallbackChartTypeScores);
    const parsed = JSON.parse(raw);
    let mainWeights = fallbackMainWeights;
    if (isWeightMap(parsed.mainWeights, ["lead_lag", "chart_type", "trend_structure", "quality"])) {
      mainWeights = parsed.mainWeights;
    } else if (isWeightMap(parsed.mainWeights, ["rs", "chart", "quality"])) {
      mainWeights = normalizeWeightMap({
        lead_lag: parsed.mainWeights.rs,
        chart_type: 0,
        trend_structure: parsed.mainWeights.chart,
        quality: parsed.mainWeights.quality,
      });
    }
    const qualityWeights = isWeightMap(parsed.qualityWeights, ["atr", "vol_ratio"])
      ? normalizeWeightMap(parsed.qualityWeights)
      : fallbackQualityWeights;
    const chartTypeScores = isWeightMap(
      parsed.chartTypeScores,
      ["TIGHT_BASE", "BREAKOUT_READY", "EARLY_TURN", "UP_CHANNEL", "WEAK_MIXED", "EXTENDED", "NONE"],
    )
      ? normalizeChartTypeScores(parsed.chartTypeScores, fallbackChartTypeScores)
      : fallbackChartTypeScores;
    const preset = USER_SCORE_PRESETS.some((item) => item.value === parsed.preset) ? parsed.preset : "default";
    return {
      preset,
      panelOpen: Boolean(parsed.panelOpen),
      qualityDetailOpen: Boolean(parsed.qualityDetailOpen),
      customActive: Boolean(parsed.customActive) && preset !== "default",
      mainWeights,
      qualityWeights,
      chartTypeScores,
    };
  } catch {
    return createDefaultUserScoreState(fallbackMainWeights, fallbackQualityWeights, fallbackChartTypeScores);
  }
}

export function writeSharedUserScoreState(state) {
  if (typeof window === "undefined") return;
  const payload = {
    preset: state.preset,
    panelOpen: state.panelOpen,
    qualityDetailOpen: state.qualityDetailOpen,
    customActive: state.customActive,
    mainWeights: normalizeWeightMap(state.mainWeights),
    qualityWeights: normalizeWeightMap(state.qualityWeights),
    chartTypeScores: normalizeChartTypeScores(state.chartTypeScores),
  };
  window.localStorage.setItem(SHARED_USER_SCORE_STORAGE_KEY, JSON.stringify(payload));
}
