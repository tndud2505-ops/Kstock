import type { PublicSignalRow } from "../types/publicSignals";

export type PublicRsScoreSettings = {
  panelOpen: boolean;
  gapWeight: number;
  similarityWeight: number;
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

export function normalizeRsScoreSettings(value: Partial<PublicRsScoreSettings> | null | undefined): PublicRsScoreSettings {
  return {
    panelOpen: Boolean(value?.panelOpen),
    gapWeight: clampRsWeight(finiteNumber(value?.gapWeight, DEFAULT_RS_SCORE_SETTINGS.gapWeight)!),
    similarityWeight: clampRsWeight(finiteNumber(value?.similarityWeight, DEFAULT_RS_SCORE_SETTINGS.similarityWeight)!),
  };
}

export function readSharedRsScoreSettings(): PublicRsScoreSettings {
  if (typeof window === "undefined") return DEFAULT_RS_SCORE_SETTINGS;
  try {
    const raw = window.localStorage.getItem(RS_SCORE_STORAGE_KEY);
    if (!raw) return DEFAULT_RS_SCORE_SETTINGS;
    return normalizeRsScoreSettings(JSON.parse(raw));
  } catch {
    return DEFAULT_RS_SCORE_SETTINGS;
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
  if (totalWeight <= 0) return 0;

  const rsGap = Math.max(0, finiteNumber(components.rsGap, 0)!);
  const gapComponent = clampRsWeight(rsGap);

  const similarity = normalizedSimilarity(components.similarity);
  const similarityComponent = similarity === null ? 0 : clampRsWeight(similarity * 100);

  return roundScore((gapComponent * gapWeight + similarityComponent * similarityWeight) / totalWeight);
}

export function buildRsDisplayScoreMap(
  rows: Pick<PublicSignalRow, "code" | "group_key" | "rs_score" | "rs_gap" | "similarity">[],
  settings: PublicRsScoreSettings = DEFAULT_RS_SCORE_SETTINGS,
) {
  const groups = new Map<string, typeof rows>();
  for (const row of rows) {
    const groupKey = String(row.group_key || "other").trim() || "other";
    const bucket = groups.get(groupKey);
    if (bucket) bucket.push(row);
    else groups.set(groupKey, [row]);
  }

  const groupGaps = new Map<string, number[]>();
  for (const [groupKey, members] of groups.entries()) {
    const storedLeaderScore = Math.max(...members.map((row) => finiteNumber(row.rs_score, 0)!));
    groupGaps.set(
      groupKey,
      members.map((row) => {
        const explicitGap = finiteNumber(row.rs_gap);
        if (explicitGap !== null) return Math.max(0, explicitGap);
        const storedScore = finiteNumber(row.rs_score);
        return storedScore === null ? 0 : Math.max(0, storedLeaderScore - storedScore);
      }),
    );
  }
  const maxRsGap = Math.max(0, ...Array.from(groupGaps.values()).flat());

  const scores = new Map<string, number>();
  for (const [groupKey, members] of groups.entries()) {
    const gaps = groupGaps.get(groupKey) ?? [];
    members.forEach((row, index) => {
      scores.set(
        row.code,
        computeRsScoreFromComponents(
          {
            rsGap: gaps[index],
            maxRsGap,
            similarity: row.similarity,
          },
          settings,
        ),
      );
    });
  }

  return scores;
}
