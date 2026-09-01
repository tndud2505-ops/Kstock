import {
  DEFAULT_RS_SCORE_SETTINGS,
  computeRsScoreFromComponents,
  normalizeRsScoreSettings,
} from "../utils/rsScoreSettings.mjs";

function numeric(value, fallback = 0) {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function nullableNumber(value) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function normalizeGroupKey(value) {
  return String(value || "other").trim() || "other";
}

function toGroupLabel(groupKey) {
  return groupKey.replace(/[_-]+/g, " ");
}

function compareStoredStrength(left, right) {
  return (
    numeric(right.storedRsScore) - numeric(left.storedRsScore) ||
    right.leaderStrength - left.leaderStrength ||
    right.totalScore - left.totalScore ||
    left.code.localeCompare(right.code, "ko")
  );
}

function compareFollowerScore(left, right) {
  return (
    right.rsScore - left.rsScore ||
    numeric(right.similarityToLeader) - numeric(left.similarityToLeader) ||
    numeric(left.leaderGap) - numeric(right.leaderGap) ||
    left.code.localeCompare(right.code, "ko")
  );
}

function compareGroupLeaders(left, right) {
  return (
    right.leaderStrength - left.leaderStrength ||
    numeric(right.followerRsScore) - numeric(left.followerRsScore) ||
    right.memberCount - left.memberCount ||
    left.groupKey.localeCompare(right.groupKey, "ko")
  );
}

function compareLaggardGap(left, right) {
  return (
    numeric(right.leaderGap) - numeric(left.leaderGap) ||
    numeric(left.similarityToLeader) - numeric(right.similarityToLeader) ||
    left.code.localeCompare(right.code, "ko")
  );
}

function normalizeSimilarity(value) {
  const numericValue = nullableNumber(value);
  if (numericValue === null) return null;
  return Math.abs(numericValue) > 1 ? numericValue / 100 : numericValue;
}

function classifyFollowerVerdict(leaderGap, similarity, rsScore, settings) {
  if (leaderGap === null) return { verdict: "watch", label: "원자료 미관측" };
  if (leaderGap <= 0) return { verdict: "leader", label: "리더" };
  const safeSimilarity = normalizeSimilarity(similarity) ?? 0;
  if (safeSimilarity < 0.3) return { verdict: "weak_follower", label: "약세 후발" };
  if (rsScore >= 60 && safeSimilarity >= 0.5) return { verdict: "late_strength", label: "후발 후보" };
  if (rsScore >= 40) return { verdict: "follow_possible", label: "추종 가능" };
  return { verdict: "watch", label: "관찰" };
}

function withLeaderContext(member, leader, leaderGap, settings) {
  const verdict = classifyFollowerVerdict(leaderGap, member.similarityToLeader, member.rsScore, settings);
  return {
    ...member,
    followerVerdict: verdict.verdict,
    followerVerdictLabel: verdict.label,
    leaderCode: leader.code,
    leaderName: leader.name,
    leaderRsScore: leader.leaderStrength,
    rsGapToLeader: leaderGap,
    leaderGap,
  };
}

function toBaseEntry(row) {
  if (!row.code) return null;
  const groupKey = normalizeGroupKey(row.group_key);
  const storedRsScore = nullableNumber(row.rs_score);
  const rsValue = nullableNumber(row.rs_value);
  return {
    code: row.code,
    name: row.name || row.code,
    groupKey,
    groupLabel: toGroupLabel(groupKey),
    storedRsScore,
    rsValue,
    rsGap: nullableNumber(row.rs_gap),
    totalScore: numeric(row.total_score),
    patternScore: numeric(row.pattern_score),
    qualityScore: numeric(row.quality_score),
    signalState: row.signal_state || "NEUTRAL",
    chartState: row.primary_chart_state || row.pattern_name || "NONE",
    similarityToLeader: normalizeSimilarity(row.similarity),
    explicitLeaderCode: row.leader_code || null,
    explicitLeaderName: row.leader_name || null,
    reasons: Array.isArray(row.signal_reasons) ? row.signal_reasons.filter(Boolean) : [],
    actionHint: row.action_hint || null,
    scannedAt: row.scanned_at || null,
  };
}

function resolveLeader(members) {
  const explicitLeaderCode = members.find((member) => member?.explicitLeaderCode)?.explicitLeaderCode;
  if (explicitLeaderCode) {
    const explicitLeader = members.find((member) => member?.code === explicitLeaderCode);
    if (explicitLeader) return explicitLeader;
  }
  const zeroGapLeader = members.find((member) => member.rsGap === 0);
  if (zeroGapLeader) return zeroGapLeader;
  const perfectCorrelationRows = members.filter((member) => member.similarityToLeader === 1);
  if (perfectCorrelationRows.length === 1) return perfectCorrelationRows[0];
  const strongestRawReturn = [...members]
    .filter((member) => member.rsValue !== null)
    .sort((left, right) => numeric(right.rsValue) - numeric(left.rsValue) || left.code.localeCompare(right.code, "ko"))[0];
  return strongestRawReturn || members[0];
}

function buildGlobalScoreContext(groups) {
  const gaps = [];

  for (const members of groups.values()) {
    if (!members.length) continue;
    for (const member of members) {
      if (member.rsGap !== null) gaps.push(Math.max(0, member.rsGap));
    }
  }

  return {
    maxRsGap: Math.max(0, ...gaps),
  };
}

function buildGroupEntries(baseMembers, settings, scoreContext) {
  const leaderBase = resolveLeader(baseMembers);

  const entries = baseMembers.map((member) => {
    const leaderGap = member.rsGap;
    const canRecompute = leaderGap !== null && member.similarityToLeader !== null;
    const rsScore = canRecompute
      ? computeRsScoreFromComponents(
          {
            rsGap: leaderGap,
            maxRsGap: scoreContext.maxRsGap,
            similarity: member.similarityToLeader,
          },
          settings,
        )
      : numeric(member.storedRsScore);
    const leaderStrength = member.rsValue !== null ? member.rsValue : numeric(member.storedRsScore);
    const leaderStrengthLabel = member.rsValue !== null ? "최근 20일 성격" : "저장 RS";
    return {
      ...member,
      rsScore,
      leaderStrength,
      leaderStrengthLabel,
      followerVerdict: "watch",
      followerVerdictLabel: "관찰",
      _leaderGap: leaderGap,
    };
  });

  const leader = entries.find((member) => member.code === leaderBase.code) || entries[0];
  const contextMembers = entries
    .map((member) => withLeaderContext(member, leader, member._leaderGap, settings))
    .sort((left, right) => {
      if (left.code === leader.code) return -1;
      if (right.code === leader.code) return 1;
      return compareFollowerScore(left, right);
    });

  return { leader: contextMembers[0], members: contextMembers };
}

export function buildRsGroupMembers(rows, rsSettings) {
  const settings = normalizeRsScoreSettings(rsSettings || DEFAULT_RS_SCORE_SETTINGS);
  const baseRows = rows.map((row) => toBaseEntry(row)).filter(Boolean);
  const groups = new Map();

  for (const row of baseRows) {
    const bucket = groups.get(row.groupKey);
    if (bucket) bucket.push(row);
    else groups.set(row.groupKey, [row]);
  }

  const scoreContext = buildGlobalScoreContext(groups);
  const membersByGroup = new Map();
  for (const [groupKey, members] of groups.entries()) {
    if (!members.length) continue;
    membersByGroup.set(groupKey, buildGroupEntries(members, settings, scoreContext).members);
  }

  return membersByGroup;
}

export function buildRsLeaderboardModel(rows, options = {}) {
  const config = {
    heroLimit: 10,
    groupLimit: 8,
    followerLimit: 10,
    laggardLimit: 10,
    ...options,
  };
  const settings = normalizeRsScoreSettings(config.rsSettings || DEFAULT_RS_SCORE_SETTINGS);
  const baseRows = rows.map((row) => toBaseEntry(row)).filter(Boolean);
  const groups = new Map();

  for (const row of baseRows) {
    const bucket = groups.get(row.groupKey);
    if (bucket) bucket.push(row);
    else groups.set(row.groupKey, [row]);
  }
  const scoreContext = buildGlobalScoreContext(groups);

  const groupLeaders = [];
  const followerCandidates = [];
  const laggards = [];
  const allEntries = [];

  for (const members of groups.values()) {
    if (!members.length) continue;
    const { leader, members: contextualMembers } = buildGroupEntries(members, settings, scoreContext);
    allEntries.push(...contextualMembers);
    const followerPool = contextualMembers.filter((member) => member.code !== leader.code);
    const follower = [...followerPool].sort(compareFollowerScore)[0] ?? null;

    groupLeaders.push({
      ...leader,
      followerCode: follower?.code ?? null,
      followerName: follower?.name ?? null,
      followerRsScore: follower?.rsScore ?? null,
      followerStoredRsScore: follower?.storedRsScore ?? null,
      rsGapToFollower: follower?.leaderGap ?? null,
      followerLeaderGap: follower?.leaderGap ?? null,
      followerSimilarity: follower?.similarityToLeader ?? null,
      followerVerdictLabel: follower?.followerVerdictLabel ?? "없음",
      memberCount: contextualMembers.length,
      members: contextualMembers,
    });

    for (const member of followerPool) {
      if (member.followerVerdict === "late_strength") followerCandidates.push(member);
      if (member.followerVerdict === "weak_follower") laggards.push(member);
    }
  }

  const scannedAt = allEntries[0]?.scannedAt || rows[0]?.scanned_at || null;
  const averageRsScore = allEntries.length
    ? Math.round((allEntries.reduce((sum, row) => sum + row.rsScore, 0) / allEntries.length) * 10) / 10
    : null;

  return {
    heroLeaders: [...allEntries].sort(compareStoredStrength).slice(0, config.heroLimit),
    groupLeaders: groupLeaders.sort(compareGroupLeaders).slice(0, config.groupLimit),
    followerCandidates: followerCandidates.sort(compareFollowerScore).slice(0, config.followerLimit),
    laggards: laggards.sort(compareLaggardGap).slice(0, config.laggardLimit),
    summary: {
      scannedAt,
      totalRows: rows.length,
      scoredRows: allEntries.length,
      groups: groups.size,
      averageRsScore,
    },
  };
}

function momentumGroupKey(row) {
  return normalizeGroupKey(row.rs_industry_key || row.group_key);
}

function momentumGroupLabel(row, groupKey) {
  const explicit = String(row.rs_industry_label || "").trim();
  return explicit || groupKey;
}

function hasIndustryMomentumFields(row) {
  return String(row.rs_model_version || "").trim() === "industry_momentum_leadership_v1"
    || nullableNumber(row.industry_momentum_score) !== null
    || nullableNumber(row.stock_leadership_score) !== null;
}

function compareMomentumMembers(left, right) {
  return (
    numeric(right.stockLeadershipScore, Number.NEGATIVE_INFINITY)
    - numeric(left.stockLeadershipScore, Number.NEGATIVE_INFINITY)
    || numeric(right.rsScore, Number.NEGATIVE_INFINITY)
    - numeric(left.rsScore, Number.NEGATIVE_INFINITY)
    || left.name.localeCompare(right.name, "ko")
    || left.code.localeCompare(right.code, "ko")
  );
}

// Display-only industry momentum model. Legacy gap/correlation values are not recomputed.
export function buildRsMomentumGroups(rows) {
  const grouped = new Map();
  for (const row of rows) {
    if (!row.code) continue;
    const groupKey = momentumGroupKey(row);
    const bucket = grouped.get(groupKey);
    if (bucket) bucket.push(row);
    else grouped.set(groupKey, [row]);
  }

  const result = [];
  for (const [groupKey, groupRows] of grouped.entries()) {
    const explicitLeaderCode = groupRows.find(
      (row) => row.rs_model_version === "industry_momentum_leadership_v1" && row.leader_code,
    )?.leader_code || null;
    const groupIsLegacy = groupRows.every((row) => !hasIndustryMomentumFields(row));
    const zeroGapLeaderCode = groupRows.find((row) => nullableNumber(row.rs_gap) === 0)?.code || null;
    const perfectSimilarityRows = groupRows.filter((row) => normalizeSimilarity(row.similarity) === 1);
    const strongestLegacyReturnCode = [...groupRows]
      .filter((row) => nullableNumber(row.rs_value) !== null)
      .sort((left, right) => numeric(right.rs_value) - numeric(left.rs_value) || left.code.localeCompare(right.code, "ko"))[0]?.code || null;
    const entries = groupRows.map((row) => ({
      code: row.code,
      name: row.name || row.code,
      groupKey,
      groupLabel: momentumGroupLabel(row, groupKey),
      modelVersion: String(row.rs_model_version || "").trim() || null,
      isLegacy: !hasIndustryMomentumFields(row),
      rsScore: nullableNumber(row.rs_score),
      industryMomentumScore: nullableNumber(row.industry_momentum_score),
      stockLeadershipScore: nullableNumber(row.stock_leadership_score),
      industryReturn20d: nullableNumber(row.industry_return_20d),
      industryReturn60d: nullableNumber(row.industry_return_60d),
      stockReturn20d: nullableNumber(row.stock_return_20d),
      stockReturn60d: nullableNumber(row.stock_return_60d),
      industryBreadth20d: nullableNumber(row.industry_breadth_20d),
      volumeConfirmationScore: nullableNumber(row.volume_confirmation_score),
      relativeVolumeRatio: nullableNumber(row.vol_ratio),
      leaderConfidence: nullableNumber(row.leader_confidence),
      explicitLeaderCode: row.leader_code || null,
      explicitLeaderName: row.leader_name || null,
      isLeader: false,
      industryRank: 0,
      scannedAt: row.scanned_at || null,
    })).sort(compareMomentumMembers);
    if (!entries.length) continue;

    const resolvedLeaderCode = explicitLeaderCode
      || (groupIsLegacy ? zeroGapLeaderCode : null)
      || (groupIsLegacy && perfectSimilarityRows.length === 1 ? perfectSimilarityRows[0].code : null)
      || (groupIsLegacy ? strongestLegacyReturnCode : null);
    const resolvedLeaderIndex = resolvedLeaderCode
      ? entries.findIndex((entry) => entry.code === resolvedLeaderCode)
      : 0;
    const leaderIndex = resolvedLeaderIndex >= 0 ? resolvedLeaderIndex : 0;
    const ranked = entries.map((entry, index) => ({
      ...entry,
      isLeader: index === leaderIndex,
      industryRank: index + 1,
    }));
    const leader = ranked[leaderIndex] || ranked[0];
    const representative = ranked.find((entry) => !entry.isLegacy) || leader;

    result.push({
      groupKey,
      groupLabel: representative.groupLabel,
      modelVersion: representative.modelVersion,
      isLegacy: ranked.every((entry) => entry.isLegacy),
      memberCount: ranked.length,
      leader,
      members: ranked,
    });
  }

  return result.sort((left, right) => (
    numeric(right.leader.industryMomentumScore, Number.NEGATIVE_INFINITY)
    - numeric(left.leader.industryMomentumScore, Number.NEGATIVE_INFINITY)
    || numeric(right.leader.rsScore, Number.NEGATIVE_INFINITY)
    - numeric(left.leader.rsScore, Number.NEGATIVE_INFINITY)
    || left.groupLabel.localeCompare(right.groupLabel, "ko")
  ));
}
