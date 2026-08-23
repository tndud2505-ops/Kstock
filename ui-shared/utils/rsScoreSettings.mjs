export const RS_SCORE_STORAGE_KEY = "kiwom.rsScoreSettings.v1";

export const DEFAULT_RS_SCORE_SETTINGS = {
  panelOpen: false,
  gapWeight: 70,
  similarityWeight: 30,
  scoreMax: 100,
};

function finiteNumber(value, fallback = null) {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

export function clampRsWeight(value, min = 0, max = 100) {
  if (!Number.isFinite(value)) return min;
  return Math.min(max, Math.max(min, value));
}

function roundScore(value) {
  return Math.round(value * 10) / 10;
}

function normalizedSimilarity(value) {
  const numeric = finiteNumber(value);
  if (numeric === null) return null;
  return Math.abs(numeric) > 1 ? numeric / 100 : numeric;
}

export function normalizeRsScoreSettings(value, fallback = DEFAULT_RS_SCORE_SETTINGS) {
  return {
    panelOpen: Boolean(value?.panelOpen),
    gapWeight: clampRsWeight(finiteNumber(value?.gapWeight, fallback.gapWeight)),
    similarityWeight: clampRsWeight(finiteNumber(value?.similarityWeight, fallback.similarityWeight)),
    scoreMax: clampRsWeight(finiteNumber(value?.scoreMax, fallback.scoreMax)),
  };
}

export function readSharedRsScoreSettings(fallback = DEFAULT_RS_SCORE_SETTINGS) {
  const normalizedFallback = normalizeRsScoreSettings(fallback);
  if (typeof window === "undefined") return normalizedFallback;
  try {
    const raw = window.localStorage.getItem(RS_SCORE_STORAGE_KEY);
    if (!raw) return normalizedFallback;
    const stored = JSON.parse(raw);
    return normalizeRsScoreSettings({
      ...stored,
      scoreMax: normalizedFallback.scoreMax,
    }, normalizedFallback);
  } catch {
    return normalizedFallback;
  }
}

export function writeSharedRsScoreSettings(value) {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(RS_SCORE_STORAGE_KEY, JSON.stringify(normalizeRsScoreSettings(value)));
  } catch {
    // localStorage can be unavailable in private or embedded contexts.
  }
}

export function computeRsScoreFromComponents(components, settings = DEFAULT_RS_SCORE_SETTINGS) {
  const normalizedSettings = normalizeRsScoreSettings(settings);
  const gapWeight = normalizedSettings.gapWeight;
  const similarityWeight = normalizedSettings.similarityWeight;
  const totalWeight = gapWeight + similarityWeight;
  const scoreMax = normalizedSettings.scoreMax;
  if (totalWeight <= 0 || scoreMax <= 0) return 0;

  const rsGap = Math.max(0, finiteNumber(components.rsGap, 0));
  const gapComponent = clampRsWeight(rsGap);

  const similarity = normalizedSimilarity(components.similarity);
  const similarityComponent = similarity === null ? 0 : clampRsWeight(similarity * 100);

  const rawScore = (gapComponent * gapWeight + similarityComponent * similarityWeight) / totalWeight;
  return roundScore(clampRsWeight(rawScore, 0, scoreMax));
}

export function buildRsDisplayScoreMap(rows, settings = DEFAULT_RS_SCORE_SETTINGS) {
  const scores = new Map();
  for (const row of rows) {
    const explicitGap = finiteNumber(row.rs_gap);
    const similarity = finiteNumber(row.similarity);
    const storedScore = finiteNumber(row.rs_score, 0);
    scores.set(
      row.code,
      explicitGap !== null && similarity !== null
        ? computeRsScoreFromComponents(
            {
              rsGap: Math.max(0, explicitGap),
              maxRsGap: null,
              similarity,
            },
            settings,
          )
        : storedScore,
    );
  }

  return scores;
}
