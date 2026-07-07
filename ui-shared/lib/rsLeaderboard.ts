import type { PublicSignalRow } from "../types/publicSignals";

type RsRowLike = Pick<
  PublicSignalRow,
  | "code"
  | "name"
  | "group_key"
  | "rs_score"
  | "total_score"
  | "pattern_score"
  | "quality_score"
  | "signal_state"
  | "signal_reasons"
  | "action_hint"
  | "scanned_at"
>;

export type RsLeaderboardEntry = {
  code: string;
  name: string;
  groupKey: string;
  groupLabel: string;
  rsScore: number;
  totalScore: number;
  patternScore: number;
  qualityScore: number;
  signalState: string;
  reasons: string[];
  actionHint: string | null;
  scannedAt: string | null;
};

export type RsGroupLeaderEntry = RsLeaderboardEntry & {
  followerCode: string | null;
  followerName: string | null;
  followerRsScore: number | null;
  rsGapToFollower: number | null;
  memberCount: number;
};

export type RsFollowerEntry = RsLeaderboardEntry & {
  leaderCode: string;
  leaderName: string;
  leaderRsScore: number;
  rsGapToLeader: number;
};

export type RsLeaderboardModel = {
  heroLeaders: RsLeaderboardEntry[];
  groupLeaders: RsGroupLeaderEntry[];
  followerCandidates: RsFollowerEntry[];
  laggards: RsFollowerEntry[];
  summary: {
    scannedAt: string | null;
    totalRows: number;
    scoredRows: number;
    groups: number;
    averageRsScore: number | null;
  };
};

type BuildOptions = {
  heroLimit?: number;
  groupLimit?: number;
  followerLimit?: number;
  laggardLimit?: number;
};

function numeric(value: number | null | undefined, fallback = 0) {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function normalizeGroupKey(value: string | null | undefined) {
  return String(value || "other").trim() || "other";
}

function toGroupLabel(groupKey: string) {
  return groupKey.replace(/[_-]+/g, " ");
}

function compareRows(left: RsLeaderboardEntry, right: RsLeaderboardEntry) {
  return (
    right.rsScore - left.rsScore ||
    right.totalScore - left.totalScore ||
    right.patternScore - left.patternScore ||
    left.code.localeCompare(right.code, "ko")
  );
}

function compareFollowerGap(left: RsFollowerEntry, right: RsFollowerEntry) {
  return (
    right.rsScore - left.rsScore ||
    left.rsGapToLeader - right.rsGapToLeader ||
    right.totalScore - left.totalScore ||
    left.code.localeCompare(right.code, "ko")
  );
}

function compareLaggardGap(left: RsFollowerEntry, right: RsFollowerEntry) {
  return (
    left.rsScore - right.rsScore ||
    right.rsGapToLeader - left.rsGapToLeader ||
    left.code.localeCompare(right.code, "ko")
  );
}

function toEntry(row: RsRowLike): RsLeaderboardEntry | null {
  const rsScore = row.rs_score;
  if (typeof rsScore !== "number" || !Number.isFinite(rsScore)) return null;
  const groupKey = normalizeGroupKey(row.group_key);
  return {
    code: row.code,
    name: row.name || row.code,
    groupKey,
    groupLabel: toGroupLabel(groupKey),
    rsScore,
    totalScore: numeric(row.total_score),
    patternScore: numeric(row.pattern_score),
    qualityScore: numeric(row.quality_score),
    signalState: row.signal_state || "NEUTRAL",
    reasons: Array.isArray(row.signal_reasons) ? row.signal_reasons.filter(Boolean) : [],
    actionHint: row.action_hint || null,
    scannedAt: row.scanned_at || null,
  };
}

export function buildRsLeaderboardModel(rows: RsRowLike[], options: BuildOptions = {}): RsLeaderboardModel {
  const config = {
    heroLimit: 10,
    groupLimit: 8,
    followerLimit: 10,
    laggardLimit: 10,
    ...options,
  };
  const scoredRows = rows.map(toEntry).filter((row): row is RsLeaderboardEntry => Boolean(row));
  const sortedRows = [...scoredRows].sort(compareRows);
  const groups = new Map<string, RsLeaderboardEntry[]>();

  for (const row of sortedRows) {
    const bucket = groups.get(row.groupKey);
    if (bucket) {
      bucket.push(row);
    } else {
      groups.set(row.groupKey, [row]);
    }
  }

  const groupLeaders: RsGroupLeaderEntry[] = [];
  const followerCandidates: RsFollowerEntry[] = [];
  const laggards: RsFollowerEntry[] = [];

  for (const members of groups.values()) {
    if (!members.length) continue;
    const leader = members[0];
    const follower = members[1] ?? null;
    const rsGapToFollower = follower ? Math.max(0, leader.rsScore - follower.rsScore) : null;

    groupLeaders.push({
      ...leader,
      followerCode: follower?.code ?? null,
      followerName: follower?.name ?? null,
      followerRsScore: follower?.rsScore ?? null,
      rsGapToFollower,
      memberCount: members.length,
    });

    for (const member of members.slice(1)) {
      const payload: RsFollowerEntry = {
        ...member,
        leaderCode: leader.code,
        leaderName: leader.name,
        leaderRsScore: leader.rsScore,
        rsGapToLeader: Math.max(0, leader.rsScore - member.rsScore),
      };

      if (member.rsScore >= 70 && payload.rsGapToLeader <= 15) {
        followerCandidates.push(payload);
      }

      if (member.rsScore <= 55 && payload.rsGapToLeader >= 15) {
        laggards.push(payload);
      }
    }
  }

  const scannedAt = sortedRows[0]?.scannedAt || rows[0]?.scanned_at || null;
  const averageRsScore = scoredRows.length
    ? Math.round((scoredRows.reduce((sum, row) => sum + row.rsScore, 0) / scoredRows.length) * 10) / 10
    : null;

  return {
    heroLeaders: sortedRows.slice(0, config.heroLimit),
    groupLeaders: groupLeaders.sort(compareRows).slice(0, config.groupLimit),
    followerCandidates: followerCandidates.sort(compareFollowerGap).slice(0, config.followerLimit),
    laggards: laggards.sort(compareLaggardGap).slice(0, config.laggardLimit),
    summary: {
      scannedAt,
      totalRows: rows.length,
      scoredRows: scoredRows.length,
      groups: groups.size,
      averageRsScore,
    },
  };
}
