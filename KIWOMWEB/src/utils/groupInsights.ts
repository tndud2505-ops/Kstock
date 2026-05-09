import type { SignalRow } from "../types/scan";

export type GroupInsight = {
  code: string;
  name: string;
  groupKey: string;
  leaderCode: string;
  leaderName: string;
  groupSize: number;
  rankInGroup: number;
  isLeader: boolean;
  isLaggardCandidate: boolean;
  rsGap: number | null;
  rsScore: number | null;
  similarity: number | null;
  totalScore: number | null;
};

function numericOrNull(value?: number | null) {
  return value === null || value === undefined || Number.isNaN(value) ? null : value;
}

function sortableValue(value?: number | null) {
  return value === null || value === undefined || Number.isNaN(value) ? Number.NEGATIVE_INFINITY : value;
}

export function buildGroupInsightMap(rows: SignalRow[]) {
  const grouped = new Map<string, SignalRow[]>();
  for (const row of rows) {
    const groupKey = row.group_key || row.group || "미분류";
    const bucket = grouped.get(groupKey);
    if (bucket) {
      bucket.push(row);
    } else {
      grouped.set(groupKey, [row]);
    }
  }

  const insights = new Map<string, GroupInsight>();
  for (const [groupKey, items] of grouped.entries()) {
    const sorted = [...items].sort((a, b) => {
      const rsDiff = sortableValue(b.rs_score) - sortableValue(a.rs_score);
      if (rsDiff !== 0) return rsDiff;
      const totalDiff = sortableValue(b.total_score) - sortableValue(a.total_score);
      if (totalDiff !== 0) return totalDiff;
      return a.code.localeCompare(b.code);
    });

    const leader = sorted[0];
    const leaderScore = numericOrNull(leader?.rs_score);
    for (const [index, row] of sorted.entries()) {
      const rsScore = numericOrNull(row.rs_score);
      const similarity = numericOrNull(row.similarity);
      const rsGap = leaderScore !== null && rsScore !== null ? Math.max(leaderScore - rsScore, 0) : null;
      const isLeader = index === 0;
      const isLaggardCandidate = !isLeader && similarity !== null && similarity >= 0.5 && rsGap !== null && rsGap > 0;

      insights.set(row.code, {
        code: row.code,
        name: row.name,
        groupKey,
        leaderCode: leader.code,
        leaderName: leader.name || leader.code,
        groupSize: sorted.length,
        rankInGroup: index + 1,
        isLeader,
        isLaggardCandidate,
        rsGap,
        rsScore,
        similarity,
        totalScore: numericOrNull(row.total_score),
      });
    }
  }

  return insights;
}

export function getGroupPeers(rows: SignalRow[], code: string, limit = 5) {
  const insightMap = buildGroupInsightMap(rows);
  const current = insightMap.get(code);
  if (!current) return [];
  return rows
    .filter((row) => (row.group_key || row.group || "미분류") === current.groupKey)
    .sort((a, b) => {
      const aInsight = insightMap.get(a.code);
      const bInsight = insightMap.get(b.code);
      return (aInsight?.rankInGroup || Number.MAX_SAFE_INTEGER) - (bInsight?.rankInGroup || Number.MAX_SAFE_INTEGER);
    })
    .slice(0, limit)
    .map((row) => ({
      row,
      insight: insightMap.get(row.code)!,
    }));
}
