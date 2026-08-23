import type { PublicSignalRow } from "../types/publicSignals";

export type PublicRsScoreSettings = {
  panelOpen: boolean;
  gapWeight: number;
  similarityWeight: number;
  scoreMax: number;
};

export type RsScoreComponents = {
  rsGap: number | null | undefined;
  maxRsGap: number | null | undefined;
  similarity: number | null | undefined;
  trendScore?: number | null | undefined;
};

export const RS_SCORE_STORAGE_KEY = "kiwom.rsScoreSettings.v1";

export const DEFAULT_RS_SCORE_SETTINGS: PublicRsScoreSettings = {
  panelOpen: false,
  gapWeight: 70,
  similarityWeight: 30,
  scoreMax: 100,
};

function finiteNumber(value: unknown, fallback: number | null = null) {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

export function clampRsWeight(value: number, min = 0, max = 100) {
  if (!Number.isFinite(value)) return min;
  return Math.min(max, Math.max(min, value));
}

function roundScore(value: number) {
  return Math.round(value * 10) / 10;
}

function normalizedSimilarity(value: number | null | undefined) {
  const numeric = finiteNumber(value);
  if (numeric === null) return null;
  return Math.abs(numeric) > 1 ? numeric / 100 : numeric;
}

export function normalizeRsScoreSettings(
  value: Partial<PublicRsScoreSettings> | null | undefined,
  fallback: PublicRsScoreSettings = DEFAULT_RS_SCORE_SETTINGS,
): PublicRsScoreSettings {
  return {
    panelOpen: Boolean(value?.panelOpen),
    gapWeight: clampRsWeight(finiteNumber(value?.gapWeight, fallback.gapWeight)!),
    similarityWeight: clampRsWeight(finiteNumber(value?.similarityWeight, fallback.similarityWeight)!),
    scoreMax: clampRsWeight(finiteNumber(value?.scoreMax, fallback.scoreMax)!),
  };
}

export function readSharedRsScoreSettings(
  fallback: PublicRsScoreSettings = DEFAULT_RS_SCORE_SETTINGS,
): PublicRsScoreSettings {
  const normalizedFallback = normalizeRsScoreSettings(fallback);
  if (typeof window === "undefined") return normalizedFallback;
  try {
    const raw = window.localStorage.getItem(RS_SCORE_STORAGE_KEY);
    if (!raw) return normalizedFallback;
    const stored = JSON.parse(raw) as Partial<PublicRsScoreSettings>;
    return normalizeRsScoreSettings({
      ...stored,
      // score_max is deployment-owned, not a browser-adjustable preference.
      scoreMax: normalizedFallback.scoreMax,
    }, normalizedFallback);
  } catch {
    return normalizedFallback;
  }
}

export function writeSharedRsScoreSettings(value: PublicRsScoreSettings) {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(RS_SCORE_STORAGE_KEY, JSON.stringify(normalizeRsScoreSettings(value)));
  } catch {
    // localStorage can be unavailable in private or embedded contexts.
  }
}

export function computeRsScoreFromComponents(
  components: RsScoreComponents,
  settings: PublicRsScoreSettings = DEFAULT_RS_SCORE_SETTINGS,
) {
  const normalizedSettings = normalizeRsScoreSettings(settings);
  const gapWeight = normalizedSettings.gapWeight;
  const similarityWeight = normalizedSettings.similarityWeight;
  const totalWeight = gapWeight + similarityWeight;
  const scoreMax = normalizedSettings.scoreMax;
  if (totalWeight <= 0 || scoreMax <= 0) return 0;

  const rsGap = Math.max(0, finiteNumber(components.rsGap, 0)!);
  const gapComponent = clampRsWeight(rsGap);

  const similarity = normalizedSimilarity(components.similarity);
  const similarityComponent = similarity === null ? 0 : clampRsWeight(similarity * 100);

  const rawScore = (gapComponent * gapWeight + similarityComponent * similarityWeight) / totalWeight;
  return roundScore(clampRsWeight(rawScore, 0, scoreMax));
}

export function buildRsDisplayScoreMap(
  rows: Pick<PublicSignalRow, "code" | "group_key" | "rs_score" | "rs_gap" | "similarity">[],
  settings: PublicRsScoreSettings = DEFAULT_RS_SCORE_SETTINGS,
) {
  const scores = new Map<string, number>();
  for (const row of rows) {
    const explicitGap = finiteNumber(row.rs_gap);
    const similarity = finiteNumber(row.similarity);
    const storedScore = finiteNumber(row.rs_score, 0)!;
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
