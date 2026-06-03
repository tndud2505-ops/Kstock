import type { ReactNode } from "react";
import { useMemo } from "react";
import { Link } from "react-router-dom";
import type { LongTermBoard, LongTermEvidence, LongTermEvidenceBoard, LongTermIssueQueue, LongTermIssueQueueItem, OfficialSourceReadiness } from "../../types/longterm";

type Tone = "positive" | "warning" | "danger" | "muted" | "info";

function normalizedEvidenceValue(value?: string | null) {
  return String(value || "").trim().toLowerCase();
}

const GENERIC_OFFICIAL_DIRECTORY_HINTS = [
  "\uacf5\uc2dd \ucc44\ub110\uc785\ub2c8\ub2e4",
  "\uacf5\uc2dd \ucd9c\ucc98\uc785\ub2c8\ub2e4",
  "\uba54\ud0c0\ub370\uc774\ud130\uc640 \uc6d0\ubb38 \ubb38\uc11c\ub97c \uc81c\uacf5\ud569\ub2c8\ub2e4",
];

function deriveOfficialBridgeContract(
  item: Pick<
    LongTermEvidence,
    | "source_name"
    | "source_url"
    | "bridge_upgrade_template"
    | "bridge_upgrade_next_action"
    | "bridge_seed_target"
    | "bridge_seed_followup"
    | "bridge_audit_scope"
    | "bridge_scope_priority"
    | "bridge_taxonomy_target"
    | "bridge_code_rule"
  > &
    Partial<Pick<LongTermEvidence, "title" | "published_at" | "affected_codes">>,
) {
  const sourceName = normalizedEvidenceValue(item.source_name);
  const sourceUrl = normalizedEvidenceValue(item.source_url);
  const normalizedTitle = normalizedEvidenceValue(item.title);
  const isGenericDirectoryRow =
    !String(item.published_at || "").trim() &&
    !(item.affected_codes || []).some((code) => String(code || "").trim()) &&
    GENERIC_OFFICIAL_DIRECTORY_HINTS.some((hint) => normalizedTitle.includes(hint));
  if (sourceName.includes("data.krx") || sourceUrl.includes("data.krx")) {
    return {
      newsTopicId: "market_breadth_official",
      newsTopicName: "Market breadth official",
      bridgePath: ["source:exchange", "topic:market_breadth_official", "industry:Exchange", "sub:Market breadth"],
      template: "exchange bridge",
      nextAction: "news-topic alias first",
      seedTarget: "seed market-breadth topic + exchange taxonomy",
      seedFollowup: "attach code only after company-level follow-on evidence",
      auditScope: "market-wide official context",
      scopePriority: "outside initial 90% target",
      taxonomyTarget: "exchange > market breadth",
      codeRule: "wait for issuer-linked follow-on evidence before attaching a stock code",
      affectedSector: "Exchange",
      affectedIndustries: ["Exchange"],
      affectedSubIndustries: ["Market breadth"],
    };
  }
  if (sourceName.includes("kind") || sourceUrl.includes("kind.krx")) {
    return {
      newsTopicId: "issuer_notice_official",
      newsTopicName: "Issuer notice official",
      bridgePath: ["source:exchange", "topic:issuer_notice_official", "industry:Disclosure", "sub:Issuer notice"],
      template: "exchange bridge",
      nextAction: isGenericDirectoryRow ? "collect issuer-clear row first" : "news-topic alias first",
      seedTarget: "seed issuer-notice topic + disclosure taxonomy",
      seedFollowup: "attach issuer code from the single-company exchange notice",
      auditScope: isGenericDirectoryRow ? "generic official directory context" : "issuer-clear official update",
      scopePriority: isGenericDirectoryRow ? "outside initial 90% target" : "inside initial 90% target",
      taxonomyTarget: "disclosure > issuer notice",
      codeRule: isGenericDirectoryRow
        ? "wait for an issuer-clear exchange notice before attaching a stock code"
        : "single-company exchange notice should attach the issuer code",
      affectedSector: "Disclosure",
      affectedIndustries: ["Disclosure"],
      affectedSubIndustries: ["Issuer notice"],
    };
  }
  if (sourceName.includes("opendart") || sourceUrl.includes("opendart")) {
    return {
      newsTopicId: "issuer_filing_official",
      newsTopicName: "Issuer filing official",
      bridgePath: ["source:disclosure", "topic:issuer_filing_official", "industry:Disclosure", "sub:Filing"],
      template: "disclosure bridge",
      nextAction: isGenericDirectoryRow ? "collect issuer-clear row first" : "news-topic alias first",
      seedTarget: "seed filing topic + disclosure taxonomy",
      seedFollowup: "attach issuer code from the filing company",
      auditScope: isGenericDirectoryRow ? "generic official directory context" : "issuer-clear official update",
      scopePriority: isGenericDirectoryRow ? "outside initial 90% target" : "inside initial 90% target",
      taxonomyTarget: "disclosure > filing",
      codeRule: isGenericDirectoryRow
        ? "wait for an issuer-clear filing before attaching a stock code"
        : "filing company should attach the issuer code",
      affectedSector: "Disclosure",
      affectedIndustries: ["Disclosure"],
      affectedSubIndustries: ["Filing"],
    };
  }
  return null;
}

function resolveLegacyOfficialEvidence(item: LongTermEvidence): LongTermEvidence {
  const fallback = deriveOfficialBridgeContract(item);
  if (!fallback) return item;
  return {
    ...item,
    news_topic_id: item.news_topic_id || fallback.newsTopicId,
    news_topic_name: item.news_topic_name || fallback.newsTopicName,
    bridge_path: item.bridge_path?.length ? item.bridge_path : fallback.bridgePath,
    bridge_audit_scope: item.bridge_audit_scope || fallback.auditScope,
    bridge_scope_priority: item.bridge_scope_priority || fallback.scopePriority,
    bridge_taxonomy_target: item.bridge_taxonomy_target || fallback.taxonomyTarget,
    bridge_code_rule: item.bridge_code_rule || fallback.codeRule,
    bridge_seed_target: item.bridge_seed_target || fallback.seedTarget,
    bridge_seed_followup: item.bridge_seed_followup || fallback.seedFollowup,
    bridge_upgrade_next_action: item.bridge_upgrade_next_action || fallback.nextAction,
    bridge_upgrade_template: item.bridge_upgrade_template || fallback.template,
    affected_sector: item.affected_sector || fallback.affectedSector,
    affected_industries: item.affected_industries?.length ? item.affected_industries : fallback.affectedIndustries,
    affected_sub_industries: item.affected_sub_industries?.length ? item.affected_sub_industries : fallback.affectedSubIndustries,
  };
}

function usesLegacyOfficialBridgeFallback(item: Pick<
  LongTermEvidence,
  | "source_name"
  | "source_url"
  | "bridge_upgrade_next_action"
  | "bridge_seed_target"
  | "bridge_audit_scope"
  | "bridge_scope_priority"
  | "bridge_taxonomy_target"
  | "bridge_code_rule"
>) {
  if (!deriveOfficialBridgeContract(item)) return false;
  return ![
    item.bridge_audit_scope,
    item.bridge_scope_priority,
    item.bridge_taxonomy_target,
    item.bridge_code_rule,
    item.bridge_upgrade_next_action,
    item.bridge_seed_target,
  ].some((value) => String(value || "").trim());
}

function renderEvidenceIssuerContext(item: Pick<LongTermEvidence, "corp_name" | "claim" | "title" | "matched_company_aliases" | "affected_codes">) {
  const corpName = String(item.corp_name || "").trim();
  const claim = String(item.claim || "").trim();
  const title = String(item.title || "").trim();
  const companyAliases = (item.matched_company_aliases || []).filter(Boolean);
  const codes = (item.affected_codes || []).filter(Boolean);
  return [
    corpName && !claim.includes(corpName) && !title.includes(corpName) ? `issuer ${corpName}` : "",
    !corpName && companyAliases.length ? `issuer ${companyAliases.slice(0, 2).join(", ")}` : "",
    codes.length ? `codes ${codes.slice(0, 2).join(", ")}` : "",
  ]
    .filter(Boolean)
    .join(" / ");
}

function renderEvidenceClaimContext(item: Pick<LongTermEvidence, "claim" | "title">) {
  const claim = String(item.claim || "").trim();
  const title = String(item.title || "").trim();
  if (!claim || claim === title) return "";
  return claim;
}

function renderEvidenceBridgeContext(
  item: Pick<LongTermEvidence, "matched_company_aliases"> & {
    mapping_method?: string | null;
    entity_match_method?: string | null;
  },
) {
  const companyAliases = (item.matched_company_aliases || []).filter(Boolean);
  return [
    item.mapping_method ? `match ${item.mapping_method}` : "",
    item.entity_match_method ? `entity ${item.entity_match_method}` : "",
    companyAliases.length ? `issuer aliases ${companyAliases.slice(0, 2).join(", ")}` : "",
  ]
    .filter(Boolean)
    .join(" / ");
}

function issuerClearTopicShortLabel(topicKey?: string | null) {
  switch (String(topicKey || "").trim()) {
    case "issuer_filing_official":
      return "filing";
    case "issuer_notice_official":
      return "notice";
    case "market_breadth_official":
      return "market";
    default:
      return String(topicKey || "").trim() || "unknown";
  }
}

function deriveEvidenceTopicKey(
  item: Pick<
    LongTermEvidence,
    | "news_topic_id"
    | "bridge_taxonomy_target"
    | "bridge_seed_target"
    | "source_name"
    | "source_url"
    | "title"
    | "published_at"
    | "affected_codes"
    | "bridge_audit_scope"
  >,
) {
  const topicKey = String(item.news_topic_id || "").trim();
  if (topicKey) return topicKey;
  const fallback = deriveOfficialBridgeContract(item);
  const taxonomyTarget = normalizedEvidenceValue(
    item.bridge_taxonomy_target || fallback?.taxonomyTarget || item.bridge_seed_target || fallback?.seedTarget,
  );
  if (taxonomyTarget.includes("filing")) return "issuer_filing_official";
  if (taxonomyTarget.includes("issuer notice")) return "issuer_notice_official";
  if (taxonomyTarget.includes("market breadth")) return "market_breadth_official";
  return "unknown_topic";
}

function usesLegacyOfficialTopicFallback(
  item: Pick<
    LongTermEvidence,
    | "news_topic_id"
    | "bridge_taxonomy_target"
    | "bridge_seed_target"
    | "source_name"
    | "source_url"
    | "title"
    | "published_at"
    | "affected_codes"
    | "bridge_audit_scope"
  >,
) {
  if (String(item.news_topic_id || "").trim()) return false;
  return deriveEvidenceTopicKey(item) !== "unknown_topic";
}

function formatIntegerSigned(value: number) {
  return `${value >= 0 ? "+" : ""}${value}`;
}

function formatIssuerClearEvidenceTopicReason(
  topicKey: string,
  bucket: { visible: number; exact_code: number; alias_match: number; still_review: number; in_scope: number },
  collectBucket?: { visible: number; exact_code: number; alias_match: number; still_review: number },
  trendBucket?: { visible: number; exact_code: number; alias_match: number; still_review: number },
) {
  const bridgeGap = Math.max(0, bucket.visible - bucket.exact_code - bucket.alias_match);
  const reasons = [
    bucket.still_review > 0 ? `review ${bucket.still_review}` : "",
    collectBucket && collectBucket.visible > 0 ? `last collect ${collectBucket.exact_code}/${collectBucket.alias_match}/${collectBucket.still_review}` : "",
    trendBucket && trendBucket.still_review !== 0 ? `trend review ${formatIntegerSigned(trendBucket.still_review)}` : "",
    bucket.in_scope > 0 ? `in-scope ${bucket.in_scope}` : "",
    bridgeGap > 0 ? `bridge gap ${bridgeGap}` : "",
  ].filter(Boolean);
  if (!reasons.length) return "";
  return `why ${issuerClearTopicShortLabel(topicKey)} here: ${reasons.join(" / ")}`;
}

function formatIssuerClearEvidenceCollectImpact(
  topicKey: string,
  collectBucket?: { visible: number; exact_code: number; alias_match: number; still_review: number },
  trendBucket?: { visible: number; exact_code: number; alias_match: number; still_review: number },
) {
  const hasCollect = Boolean(collectBucket && collectBucket.visible > 0);
  const hasTrend = Boolean(
    trendBucket &&
      (trendBucket.visible !== 0 ||
        trendBucket.exact_code !== 0 ||
        trendBucket.alias_match !== 0 ||
        trendBucket.still_review !== 0),
  );
  if (!hasCollect && !hasTrend) return "";
  const parts = [
    hasCollect && collectBucket ? `latest collect ${collectBucket.exact_code}/${collectBucket.alias_match}/${collectBucket.still_review}` : "",
    hasTrend && trendBucket
      ? `trend exact ${formatIntegerSigned(trendBucket.exact_code)} / alias ${formatIntegerSigned(trendBucket.alias_match)} / review ${formatIntegerSigned(trendBucket.still_review)}`
      : "",
  ].filter(Boolean);
  return `collect impact ${issuerClearTopicShortLabel(topicKey)}: ${parts.join(" / ")}`;
}

function formatIssuerClearEvidenceBacklogVsProgress(
  topicKey: string,
  collectBucket?: { visible: number; exact_code: number; alias_match: number; still_review: number },
  trendBucket?: { visible: number; exact_code: number; alias_match: number; still_review: number },
) {
  const collectPressure = collectBucket?.still_review ?? 0;
  const exactGain = Math.max(0, trendBucket?.exact_code ?? 0);
  const aliasGain = Math.max(0, trendBucket?.alias_match ?? 0);
  const reviewDrop = Math.max(0, -((trendBucket?.still_review ?? 0)));
  if (collectPressure <= 0 && exactGain <= 0 && aliasGain <= 0 && reviewDrop <= 0) return "";
  return `backlog vs progress ${issuerClearTopicShortLabel(topicKey)}: collect review ${collectPressure} / exact gain ${exactGain} / alias gain ${aliasGain} / review drop ${reviewDrop}`;
}

function formatIssuerClearEvidenceStalledTopic(
  topicKey: string,
  bucket: { visible: number; exact_code: number; alias_match: number; still_review: number; in_scope: number },
  collectBucket?: { visible: number; exact_code: number; alias_match: number; still_review: number },
  trendBucket?: { visible: number; exact_code: number; alias_match: number; still_review: number },
) {
  const collectPressure = collectBucket?.still_review ?? 0;
  const exactGain = Math.max(0, trendBucket?.exact_code ?? 0);
  const aliasGain = Math.max(0, trendBucket?.alias_match ?? 0);
  const reviewDrop = Math.max(0, -((trendBucket?.still_review ?? 0)));
  if (collectPressure <= 0 || exactGain > 0 || aliasGain > 0 || reviewDrop > 0) return "";
  return `stalled ${issuerClearTopicShortLabel(topicKey)}: current review ${bucket.still_review} of visible ${bucket.visible} / collect review ${collectPressure} with no exact/alias gain yet`;
}

function formatIssuerClearEvidencePromotionPace(
  topicKey: string,
  bucket: { visible: number; exact_code: number; alias_match: number; still_review: number; in_scope: number },
  collectBucket?: { visible: number; exact_code: number; alias_match: number; still_review: number },
  trendBucket?: { visible: number; exact_code: number; alias_match: number; still_review: number },
) {
  const currentBridged = bucket.exact_code + bucket.alias_match;
  const collectPromoted = (collectBucket?.exact_code ?? 0) + (collectBucket?.alias_match ?? 0);
  const trendPromoted = Math.max(0, trendBucket?.exact_code ?? 0) + Math.max(0, trendBucket?.alias_match ?? 0);
  if (bucket.still_review <= 0 && collectPromoted <= 0 && trendPromoted <= 0) return "";
  return `promotion pace ${issuerClearTopicShortLabel(topicKey)}: current bridged ${currentBridged} / review ${bucket.still_review} / latest collect promoted ${collectPromoted} / trend promoted +${trendPromoted}`;
}

function formatIssuerClearEvidenceOutpaced(
  topicKey: string,
  bucket: { visible: number; exact_code: number; alias_match: number; still_review: number; in_scope: number },
  trendBucket?: { visible: number; exact_code: number; alias_match: number; still_review: number },
) {
  const currentBridged = bucket.exact_code + bucket.alias_match;
  const trendPromoted = Math.max(0, trendBucket?.exact_code ?? 0) + Math.max(0, trendBucket?.alias_match ?? 0);
  if (bucket.still_review <= currentBridged + trendPromoted) return "";
  return `outpaced ${issuerClearTopicShortLabel(topicKey)}: review ${bucket.still_review} > bridged ${currentBridged} + trend gain ${trendPromoted}`;
}

function formatIssuerClearEvidencePromotionDeficit(
  topicKey: string,
  bucket: { visible: number; exact_code: number; alias_match: number; still_review: number; in_scope: number },
  collectBucket?: { visible: number; exact_code: number; alias_match: number; still_review: number },
  trendBucket?: { visible: number; exact_code: number; alias_match: number; still_review: number },
) {
  const currentBridged = bucket.exact_code + bucket.alias_match;
  const collectPromoted = (collectBucket?.exact_code ?? 0) + (collectBucket?.alias_match ?? 0);
  const trendPromoted = Math.max(0, trendBucket?.exact_code ?? 0) + Math.max(0, trendBucket?.alias_match ?? 0);
  const deficit = bucket.still_review - (currentBridged + trendPromoted);
  if (deficit <= 0) return "";
  return `promotion deficit ${issuerClearTopicShortLabel(topicKey)}: behind by ${deficit} rows / review ${bucket.still_review} vs bridged ${currentBridged} + trend gain ${trendPromoted} / latest collect promoted ${collectPromoted}`;
}

function formatIssuerClearEvidenceFastPathFocus(
  breakdown?: Record<string, { exact_code: number; alias_match: number; total: number }> | null,
) {
  const rows = Object.entries(breakdown || {})
    .filter(([, value]) => value && typeof value.total === "number" && value.total > 0)
    .sort((left, right) => right[1].total - left[1].total || left[0].localeCompare(right[0]))
    .slice(0, 1);
  if (!rows.length) return "";
  const [topicKey, value] = rows[0];
  return `fast-path focus ${issuerClearTopicShortLabel(topicKey)}: exact ${value.exact_code} / alias ${value.alias_match} / pending audit ${value.total}`;
}

function formatIssuerClearEvidenceFastPathReason(
  breakdown?: Record<string, { exact_code: number; alias_match: number; total: number }> | null,
  reviewedCount?: number | null,
  reviewedCoverageRate?: number | null,
) {
  const rows = Object.entries(breakdown || {})
    .filter(([, value]) => value && typeof value.total === "number" && value.total > 0)
    .sort((left, right) => right[1].total - left[1].total || left[0].localeCompare(right[0]))
    .slice(0, 1);
  if (!rows.length) return "";
  const [topicKey, value] = rows[0];
  const reviewed = typeof reviewedCount === "number" ? reviewedCount : 0;
  const reviewedCoverage =
    typeof reviewedCoverageRate === "number" ? `${Math.round(reviewedCoverageRate * 100)}% reviewed coverage` : "coverage still building";
  return `why ${issuerClearTopicShortLabel(topicKey)} fast-path: pending audit ${value.total} / exact ${value.exact_code} / alias ${value.alias_match} / reviewed ${reviewed} / ${reviewedCoverage}`;
}

function formatIssuerClearEvidenceFastPathConversion(
  pendingBreakdown?: Record<string, { exact_code: number; alias_match: number; total: number }> | null,
  confirmedBreakdown?: Record<string, { exact_code: number; alias_match: number; total: number }> | null,
) {
  const topicKeys = Array.from(new Set([...Object.keys(pendingBreakdown || {}), ...Object.keys(confirmedBreakdown || {})]));
  const ranked = topicKeys
    .map((topicKey) => {
      const pending = pendingBreakdown?.[topicKey]?.total ?? 0;
      const confirmed = confirmedBreakdown?.[topicKey]?.total ?? 0;
      const total = pending + confirmed;
      const conversionRate = total > 0 ? confirmed / total : 0;
      return { topicKey, pending, confirmed, total, conversionRate };
    })
    .filter((row) => row.total > 0)
    .sort((left, right) => {
      const leftHasPending = left.pending > 0 ? 1 : 0;
      const rightHasPending = right.pending > 0 ? 1 : 0;
      if (leftHasPending !== rightHasPending) return rightHasPending - leftHasPending;
      if (left.conversionRate !== right.conversionRate) return right.conversionRate - left.conversionRate;
      if (left.pending !== right.pending) return left.pending - right.pending;
      if (left.confirmed !== right.confirmed) return right.confirmed - left.confirmed;
      return left.topicKey.localeCompare(right.topicKey);
    });
  const top = ranked[0];
  if (!top) return "";
  return `fast-path conversion ${issuerClearTopicShortLabel(top.topicKey)}: pending ${top.pending} / confirmed ${top.confirmed} / ${Math.round(top.conversionRate * 100)}% confirmed`;
}

function formatIssuerClearEvidenceFastPathLift(
  pendingBreakdown?: Record<string, { exact_code: number; alias_match: number; total: number }> | null,
  reviewedCount?: number | null,
  visibleCount?: number | null,
) {
  const rows = Object.entries(pendingBreakdown || {})
    .filter(([, value]) => value && typeof value.total === "number" && value.total > 0)
    .sort((left, right) => right[1].total - left[1].total || right[1].exact_code - left[1].exact_code || left[0].localeCompare(right[0]))
    .slice(0, 1);
  if (!rows.length) return "";
  const [topicKey, value] = rows[0];
  const visible = typeof visibleCount === "number" ? visibleCount : 0;
  const liftCoverage = visible > 0 ? Math.round((value.total / visible) * 100) : 0;
  if ((reviewedCount ?? 0) <= 0) {
    return `fast-path audit lift ${issuerClearTopicShortLabel(topicKey)}: first reviewed coverage batch / +${value.total} reviewed / +${value.exact_code + value.alias_match} confirmed if this audit pass holds${visible > 0 ? ` / up to ${liftCoverage}% of current scoped rows` : ""}`;
  }
  return `fast-path audit lift ${issuerClearTopicShortLabel(topicKey)}: +${value.total} reviewed / +${value.exact_code + value.alias_match} confirmed if this audit pass holds${visible > 0 ? ` / up to ${liftCoverage}% of current scoped rows` : ""}`;
}

function formatIssuerClearEvidenceFastPathProjection(
  pendingCount?: number | null,
  reviewedCount?: number | null,
  confirmedCount?: number | null,
  visibleCount?: number | null,
) {
  const pending = typeof pendingCount === "number" ? pendingCount : 0;
  const reviewed = typeof reviewedCount === "number" ? reviewedCount : 0;
  const confirmed = typeof confirmedCount === "number" ? confirmedCount : 0;
  const visible = typeof visibleCount === "number" ? visibleCount : 0;
  if (pending <= 0 || visible <= 0) return "";
  const projectedReviewed = Math.min(visible, reviewed + pending);
  const projectedConfirmed = Math.min(visible, confirmed + pending);
  const currentCoverage = Math.round((reviewed / visible) * 100);
  const projectedCoverage = Math.round((projectedReviewed / visible) * 100);
  return `fast-path audit projection: reviewed ${reviewed} -> ${projectedReviewed} / confirmed ${confirmed} -> ${projectedConfirmed} / scoped coverage ${currentCoverage}% -> ${projectedCoverage}% if this batch confirms`;
}

function formatIssuerClearEvidenceFastPathCompletion(
  pendingCount?: number | null,
  reviewedCount?: number | null,
  confirmedCount?: number | null,
  visibleCount?: number | null,
  bridgedCount?: number | null,
) {
  const pending = typeof pendingCount === "number" ? pendingCount : 0;
  const reviewed = typeof reviewedCount === "number" ? reviewedCount : 0;
  const confirmed = typeof confirmedCount === "number" ? confirmedCount : 0;
  const visible = typeof visibleCount === "number" ? visibleCount : 0;
  const bridged = typeof bridgedCount === "number" ? bridgedCount : 0;
  if (pending <= 0 || visible <= 0) return "";
  const reviewedGap = Math.max(0, visible - reviewed);
  const confirmedGap = Math.max(0, bridged - confirmed);
  const remainingReviewedGap = Math.max(0, reviewedGap - pending);
  const remainingConfirmedGap = Math.max(0, confirmedGap - pending);
  if (remainingReviewedGap <= 0 && remainingConfirmedGap <= 0) {
    return `fast-path completion: this batch can fully clear the visible issuer-clear bridge-ready backlog / reviewed gap ${reviewedGap} / confirmed gap ${confirmedGap}`;
  }
  return `fast-path completion: one audit pass still leaves reviewed gap ${remainingReviewedGap} / confirmed gap ${remainingConfirmedGap}`;
}

function formatIssuerClearEvidenceFastPathConcentration(
  breakdown?: Record<string, { exact_code: number; alias_match: number; total: number }> | null,
) {
  const rows = Object.entries(breakdown || {})
    .filter(([, value]) => value && typeof value.total === "number" && value.total > 0)
    .sort((left, right) => right[1].total - left[1].total || right[1].exact_code - left[1].exact_code || left[0].localeCompare(right[0]));
  if (!rows.length) return "";
  const total = rows.reduce((sum, [, value]) => sum + value.total, 0);
  const [topicKey, value] = rows[0];
  const share = total > 0 ? Math.round((value.total / total) * 100) : 0;
  if (rows.length === 1) {
    return `fast-path concentration: all ${value.total} pending rows are in ${issuerClearTopicShortLabel(topicKey)} / exact ${value.exact_code} / alias ${value.alias_match}`;
  }
  return `fast-path concentration: ${issuerClearTopicShortLabel(topicKey)} holds ${value.total}/${total} pending rows (${share}%) / exact ${value.exact_code} / alias ${value.alias_match}`;
}

function formatIssuerClearEvidenceFastPathTitleMix(items: LongTermIssueQueueItem[]) {
  const titles = items
    .filter((item) => !item.hidden && itemMatchesEvidenceFastPathPendingAudit(item))
    .map((item) => String(item.title || item.claim || "official row").trim())
    .filter(Boolean);
  if (!titles.length) return "";
  const counts = titles.reduce<Map<string, number>>((acc, title) => {
    acc.set(title, (acc.get(title) || 0) + 1);
    return acc;
  }, new Map());
  const top = Array.from(counts.entries())
    .sort((left, right) => right[1] - left[1] || left[0].localeCompare(right[0]))
    .slice(0, 3)
    .map(([title, count]) => `${title} ${count}`);
  return top.length ? `fast-path title mix: ${top.join(" / ")}` : "";
}

function formatIssuerClearEvidenceFastPathTitleProgress(items: LongTermIssueQueueItem[]) {
  const rows = items.reduce<Map<string, { confirmed: number; total: number }>>((acc, item) => {
    if (item.hidden) return acc;
    const isPending = itemMatchesEvidenceFastPathPendingAudit(item);
    const isConfirmed = itemMatchesEvidenceFastPathConfirmedAudit(item);
    if (!isPending && !isConfirmed) return acc;
    const title = String(item.title || item.claim || "official row").trim() || "official row";
    const bucket = acc.get(title) || { confirmed: 0, total: 0 };
    if (isConfirmed) bucket.confirmed += 1;
    bucket.total += 1;
    acc.set(title, bucket);
    return acc;
  }, new Map());
  const top = Array.from(rows.entries())
    .sort((left, right) => right[1].total - left[1].total || right[1].confirmed - left[1].confirmed || left[0].localeCompare(right[0]))
    .slice(0, 3)
    .map(([title, value]) => `${title} ${value.confirmed}/${value.total} confirmed`);
  return top.length ? `fast-path title progress: ${top.join(" / ")}` : "";
}

function formatIssuerClearEvidenceFastPathTitleFocus(items: LongTermIssueQueueItem[]) {
  const rows = items.reduce<Map<string, { pending: number; confirmed: number; total: number }>>((acc, item) => {
    if (item.hidden) return acc;
    const isPending = itemMatchesEvidenceFastPathPendingAudit(item);
    const isConfirmed = itemMatchesEvidenceFastPathConfirmedAudit(item);
    if (!isPending && !isConfirmed) return acc;
    const title = String(item.title || item.claim || "official row").trim() || "official row";
    const bucket = acc.get(title) || { pending: 0, confirmed: 0, total: 0 };
    if (isPending) bucket.pending += 1;
    if (isConfirmed) bucket.confirmed += 1;
    bucket.total += 1;
    acc.set(title, bucket);
    return acc;
  }, new Map());
  const top = Array.from(rows.entries()).sort(
    (left, right) =>
      right[1].pending - left[1].pending ||
      right[1].total - left[1].total ||
      right[1].confirmed - left[1].confirmed ||
      left[0].localeCompare(right[0]),
  )[0];
  if (!top) return "";
  const [title, value] = top;
  const remaining = Math.max(0, value.total - value.confirmed);
  return `fast-path title focus: ${title} / pending ${value.pending} / confirmed ${value.confirmed} / remaining ${remaining}`;
}

function formatIssuerClearEvidenceFastPathTitleLeaderboard(items: LongTermIssueQueueItem[]) {
  const rows = items.reduce<Map<string, { pending: number; confirmed: number; total: number }>>((acc, item) => {
    if (item.hidden) return acc;
    const isPending = itemMatchesEvidenceFastPathPendingAudit(item);
    const isConfirmed = itemMatchesEvidenceFastPathConfirmedAudit(item);
    if (!isPending && !isConfirmed) return acc;
    const title = String(item.title || item.claim || "official row").trim() || "official row";
    const bucket = acc.get(title) || { pending: 0, confirmed: 0, total: 0 };
    if (isPending) bucket.pending += 1;
    if (isConfirmed) bucket.confirmed += 1;
    bucket.total += 1;
    acc.set(title, bucket);
    return acc;
  }, new Map());
  const top = Array.from(rows.entries())
    .sort((left, right) => right[1].pending - left[1].pending || right[1].total - left[1].total || right[1].confirmed - left[1].confirmed || left[0].localeCompare(right[0]))
    .slice(0, 3)
    .map(([title, value]) => `${title} pending ${value.pending} / confirmed ${value.confirmed} / remaining ${Math.max(0, value.total - value.confirmed)}`);
  return top.length ? `fast-path title leaderboard: ${top.join(" / ")}` : "";
}

function buildIssuerClearEvidenceFastPathTitleFamilies(items: LongTermIssueQueueItem[]) {
  const rows = items.reduce<Map<string, { pending: number; confirmed: number; total: number }>>((acc, item) => {
    if (item.hidden) return acc;
    const isPending = itemMatchesEvidenceFastPathPendingAudit(item);
    const isConfirmed = itemMatchesEvidenceFastPathConfirmedAudit(item);
    if (!isPending && !isConfirmed) return acc;
    const title = String(item.title || item.claim || "official row").trim() || "official row";
    const bucket = acc.get(title) || { pending: 0, confirmed: 0, total: 0 };
    if (isPending) bucket.pending += 1;
    if (isConfirmed) bucket.confirmed += 1;
    bucket.total += 1;
    acc.set(title, bucket);
    return acc;
  }, new Map());
  return Array.from(rows.entries())
    .sort((left, right) => right[1].pending - left[1].pending || right[1].total - left[1].total || right[1].confirmed - left[1].confirmed || left[0].localeCompare(right[0]))
    .slice(0, 3)
    .map(([title, value]) => ({ title, ...value, remaining: Math.max(0, value.total - value.confirmed) }));
}

function formatIssuerClearEvidenceFastPathTitleFamilyLift(
  family: { pending: number; confirmed: number; remaining: number },
  visibleCount?: number | null,
) {
  if (family.pending <= 0) return "";
  const scopedCoverage =
    (visibleCount ?? 0) > 0 ? ` / up to ${Math.round((family.pending / Math.max(1, visibleCount || 0)) * 100)}% of current scoped rows` : "";
  return `family lift +${family.pending} reviewed / +${family.pending} confirmed if this family confirms${scopedCoverage}`;
}

function buildResearchLabFastPathAuditHref(title?: string | null) {
  const params = new URLSearchParams();
  params.set("tab", "mapping");
  if (title) params.set("mapping_fast_path_title", title);
  return `/research-lab?${params.toString()}#research-lab-mapping-fast-path-audit`;
}

function formatIssuerClearEvidenceIntakeGap(
  visibleCount?: number | null,
  lastCollectSummary?: {
    collected_count?: number | null;
    issuer_clear_visible_count?: number | null;
  } | null,
  issueQueueCount?: number | null,
) {
  if ((visibleCount ?? 0) > 0) return "";
  const collectedCount = lastCollectSummary?.collected_count ?? 0;
  const collectedIssuerClear = lastCollectSummary?.issuer_clear_visible_count ?? 0;
  if (collectedCount > 0 && collectedIssuerClear <= 0) {
    return `official intake gap: latest collect captured ${collectedCount} rows but none are issuer-clear official yet`;
  }
  if ((issueQueueCount ?? 0) > 0) {
    return "official intake gap: live raw issue queue is present but no scoped issuer-clear collect snapshot is visible yet";
  }
  return "official intake gap: no live issuer-clear official rows are visible yet; run a scoped collect on codes or weekly sync to seed KIND/OpenDART intake";
}

function formatEvidenceOfficialSourceReadinessStatus(status?: string | null) {
  const normalized = String(status || "").trim();
  if (!normalized) return "--";
  return normalized.replace(/_/g, " ");
}

function formatEvidenceOfficialIntakeFocusLabel(value?: string | null) {
  switch (String(value || "").trim()) {
    case "issuer_filing_source_unavailable":
      return "Seed filing intake first";
    case "issuer_clear_visible":
      return "Issuer-clear intake visible";
    case "collect_no_issuer_clear":
      return "Collect found no issuer-clear rows";
    case "collect_has_issuer_clear_window_empty":
      return "Collect seeded issuer-clear rows; live window is empty";
    case "queue_present_collect_missing":
      return "Queue present; collect snapshot missing";
    case "queue_empty_collect_missing":
      return "Queue empty; collect snapshot missing";
    default:
      return String(value || "").trim().replace(/_/g, " ") || "--";
  }
}

function buildEvidenceOfficialSourceReadinessRows(sourceReadiness?: OfficialSourceReadiness | null) {
  return Object.entries(sourceReadiness || {})
    .map(([key, value]) => ({
      key,
      sourceName: String(value?.source_name || key).trim() || key,
      topicKey: String(value?.topic_key || "").trim(),
      enabled: Boolean(value?.enabled),
      status: String(value?.status || "").trim(),
    }))
    .sort((left, right) => {
      const leftRank = left.enabled && left.status === "ready" ? 1 : 0;
      const rightRank = right.enabled && right.status === "ready" ? 1 : 0;
      return leftRank - rightRank || left.sourceName.localeCompare(right.sourceName);
    });
}

function deriveEvidenceOfficialFilingSourceRow(
  rows: Array<{ key: string; sourceName: string; topicKey: string; enabled: boolean; status: string }>,
) {
  return rows.find((row) => row.topicKey === "issuer_filing_official" || row.key.includes("opendart") || /opendart/i.test(row.sourceName)) || null;
}

function formatEvidenceOfficialFilingBlockerLabel(
  actionSummary?: LongTermEvidenceBoard["mapping_audit_action_summary"] | LongTermIssueQueue["mapping_audit_action_summary"] | null,
  filingRow?: { sourceName: string; status: string } | null,
) {
  if (actionSummary?.intake_focus === "issuer_filing_source_unavailable") {
    if (filingRow?.status) {
      return `${filingRow.sourceName} filing blocked: ${formatEvidenceOfficialSourceReadinessStatus(filingRow.status)}`;
    }
    return "OpenDART filing intake is blocked";
  }
  if (filingRow?.status === "ready") {
    return `${filingRow.sourceName} filing source ready`;
  }
  return "No filing-source blocker is visible yet";
}

function formatEvidenceOfficialNextWorkbenchLabel(
  actionSummary?: LongTermEvidenceBoard["mapping_audit_action_summary"] | LongTermIssueQueue["mapping_audit_action_summary"] | null,
) {
  if (actionSummary?.intake_focus === "issuer_filing_source_unavailable") {
    return "next workbench: seed issuer_filing_official intake, not more notice review";
  }
  if (actionSummary?.current_focus === "fast_path_audit_first") {
    return "next workbench: fast-path issuer-clear audit";
  }
  if (actionSummary?.current_focus === "issuer_clear_scope_complete") {
    return "next workbench: move past notice lane or seed filing intake";
  }
  return "next workbench: follow the current issuer-clear focus";
}

function formatEvidenceOfficialLaneStatusLabel(status?: string | null) {
  switch (String(status || "").trim()) {
    case "scope_complete":
      return "complete";
    case "source_blocked":
      return "source blocked";
    case "audit_pending":
      return "audit pending";
    case "ready_to_seed":
      return "ready to seed";
    case "visible":
      return "visible";
    case "unseeded":
      return "unseeded";
    default:
      return String(status || "").trim().replace(/_/g, " ") || "--";
  }
}

function formatEvidenceOfficialLaneStatusSummary(
  lanes?: Array<{
    topic_key: string;
    topic_label: string;
    status: string;
    visible_count: number;
    confirmed_count: number;
    next_step?: string | null;
  }> | null,
) {
  if (!Array.isArray(lanes) || !lanes.length) return "";
  return lanes
    .slice(0, 2)
    .map((lane) => `${lane.topic_label || lane.topic_key} ${formatEvidenceOfficialLaneStatusLabel(lane.status)} ${lane.confirmed_count}/${lane.visible_count || 0}`)
    .join(" / ");
}

function formatEvidenceOfficialLaneNextStepSummary(
  lanes?: Array<{
    topic_key: string;
    topic_label: string;
    status: string;
    next_step?: string | null;
  }> | null,
) {
  if (!Array.isArray(lanes) || !lanes.length) return "";
  const blockedLane = lanes.find((lane) => lane.status === "source_blocked");
  if (blockedLane?.next_step) return `${blockedLane.topic_label || blockedLane.topic_key}: ${blockedLane.next_step}`;
  const pendingLane = lanes.find((lane) => lane.status === "audit_pending");
  if (pendingLane?.next_step) return `${pendingLane.topic_label || pendingLane.topic_key}: ${pendingLane.next_step}`;
  return lanes[0]?.next_step || "";
}

function formatEvidenceExternalGateStatusLabel(status?: string | null) {
  switch (String(status || "").trim()) {
    case "missing":
      return "missing";
    case "ready":
      return "ready";
    default:
      return String(status || "").trim().replace(/_/g, " ") || "--";
  }
}

function formatEvidenceWorkbenchScopeLabel(value?: string | null) {
  switch (String(value || "").trim()) {
    case "external_config":
      return "outside current research surfaces";
    case "research_lab_mapping":
      return "inside ResearchLab";
    case "longterm_issues":
      return "inside Long-Term";
    default:
      return String(value || "").trim().replace(/_/g, " ") || "--";
  }
}

function formatEvidenceSavedRawQueueRepairStatusLabel(
  status?: LongTermEvidenceBoard["saved_raw_queue_repair_status"] | LongTermIssueQueue["saved_raw_queue_repair_status"] | null,
) {
  if (!status) {
    return "no saved raw queue repair status is visible yet";
  }
  return `saved raw queue ${status.label} / rows ${status.repair_needed_count} / runtime repaired ${status.runtime_repaired_count}`;
}

function formatEvidenceSavedRawQueueRepairReason(
  status?: LongTermEvidenceBoard["saved_raw_queue_repair_status"] | LongTermIssueQueue["saved_raw_queue_repair_status"] | null,
) {
  if (!status) {
    return "no saved raw queue repair next step is visible yet";
  }
  return `${status.reason} ${status.next_step}`.trim();
}

function formatEvidenceSavedEvidenceRepairStatusLabel(
  status?: LongTermEvidenceBoard["saved_evidence_repair_status"] | null,
) {
  if (!status) {
    return "no saved official evidence repair status is visible yet";
  }
  return `saved official evidence ${status.label} / rows ${status.repair_needed_count} / runtime repaired ${status.runtime_repaired_count}`;
}

function formatEvidenceSavedEvidenceRepairReason(
  status?: LongTermEvidenceBoard["saved_evidence_repair_status"] | null,
) {
  if (!status) {
    return "no saved official evidence repair next step is visible yet";
  }
  return `${status.reason} ${status.next_step}`.trim();
}

function itemMatchesEvidenceFastPathPendingAudit(
  item: Pick<
    LongTermIssueQueueItem,
    "source_name" | "source_url" | "title" | "published_at" | "affected_codes" | "bridge_audit_scope" | "news_topic_id" | "mapping_method" | "review_required" | "mapping_audit_status"
  >,
) {
  const contractItem = {
    source_name: item.source_name,
    source_url: item.source_url || "",
    title: item.title,
    published_at: item.published_at || null,
    affected_codes: item.affected_codes || [],
    bridge_audit_scope: item.bridge_audit_scope || undefined,
  };
  return (
    itemHasIssuerClearOfficialScope(contractItem) &&
    !itemIsGenericOfficialDirectoryContextSafe(contractItem) &&
    !item.review_required &&
    ["exact_code", "alias_match"].includes(String(item.mapping_method || "")) &&
    !String(item.mapping_audit_status || "").trim()
  );
}

function itemMatchesEvidenceFastPathConfirmedAudit(
  item: Pick<
    LongTermIssueQueueItem,
    "source_name" | "source_url" | "title" | "published_at" | "affected_codes" | "bridge_audit_scope" | "news_topic_id" | "mapping_method" | "review_required" | "mapping_audit_status"
  >,
) {
  const contractItem = {
    source_name: item.source_name,
    source_url: item.source_url || "",
    title: item.title,
    published_at: item.published_at || null,
    affected_codes: item.affected_codes || [],
    bridge_audit_scope: item.bridge_audit_scope || undefined,
  };
  return (
    itemHasIssuerClearOfficialScope(contractItem) &&
    !itemIsGenericOfficialDirectoryContextSafe(contractItem) &&
    !item.review_required &&
    ["exact_code", "alias_match"].includes(String(item.mapping_method || "")) &&
    item.mapping_audit_status === "confirmed_match"
  );
}

function deriveIssueQueueEvidenceTopicKey(
  item: Pick<
    LongTermIssueQueueItem,
    "news_topic_id" | "source_name" | "source_url" | "title" | "published_at" | "affected_codes" | "bridge_audit_scope"
  >,
) {
  const topicKey = String(item.news_topic_id || "").trim();
  if (topicKey) return topicKey;
  const fallback = deriveOfficialBridgeContract({
    source_name: item.source_name,
    source_url: item.source_url || "",
    title: item.title,
    published_at: item.published_at || null,
    affected_codes: item.affected_codes || [],
    bridge_audit_scope: item.bridge_audit_scope || undefined,
  });
  const taxonomyTarget = normalizedEvidenceValue(fallback?.taxonomyTarget || fallback?.seedTarget || "");
  if (taxonomyTarget.includes("filing")) return "issuer_filing_official";
  if (taxonomyTarget.includes("issuer notice")) return "issuer_notice_official";
  if (taxonomyTarget.includes("market breadth")) return "market_breadth_official";
  return "unknown_topic";
}

function buildIssueQueueFastPathTopicBreakdown(
  items: LongTermIssueQueueItem[],
  matcher: (item: LongTermIssueQueueItem) => boolean,
) {
  return items.reduce<Record<string, { exact_code: number; alias_match: number; total: number }>>((acc, item) => {
    if (item.hidden || !matcher(item)) return acc;
    const topicKey = deriveIssueQueueEvidenceTopicKey(item);
    const bucket = acc[topicKey] || { exact_code: 0, alias_match: 0, total: 0 };
    if (item.mapping_method === "exact_code") {
      bucket.exact_code += 1;
    } else if (item.mapping_method === "alias_match") {
      bucket.alias_match += 1;
    }
    bucket.total += 1;
    acc[topicKey] = bucket;
    return acc;
  }, {});
}

function countEvidenceFastPathAuditRows(
  items: LongTermIssueQueueItem[],
  matcher: (item: LongTermIssueQueueItem) => boolean,
) {
  return items.reduce((count, item) => (item.hidden || !matcher(item) ? count : count + 1), 0);
}

function deriveIssueQueueFastPathActionSummary(issueQueue?: LongTermIssueQueue | null) {
  const actionSummary = issueQueue?.mapping_audit_action_summary || null;
  if (actionSummary?.current_focus === "issuer_clear_scope_complete") {
    return actionSummary;
  }
  if (actionSummary?.current_focus === "fast_path_audit_first" && actionSummary.fast_path_audit_focus) {
    return actionSummary;
  }
  const confirmedFastPathCount = countEvidenceFastPathAuditRows(issueQueue?.items || [], itemMatchesEvidenceFastPathConfirmedAudit);
  const visibleIssuerClearCount = issueQueue?.mapping_audit?.issuer_clear_visible_count ?? issueQueue?.counts?.issuer_clear_visible ?? 0;
  const breakdown = buildIssueQueueFastPathTopicBreakdown(issueQueue?.items || [], itemMatchesEvidenceFastPathPendingAudit);
  if (visibleIssuerClearCount > 0 && !Object.keys(breakdown).length && confirmedFastPathCount >= visibleIssuerClearCount) {
    const scopeCompleteReason = `Scoped issuer-clear official audit is complete: confirmed ${confirmedFastPathCount}/${visibleIssuerClearCount}. Remaining review backlog is outside the narrowed official 90% target.`;
    return {
      ...(actionSummary || {}),
      current_focus: "issuer_clear_scope_complete",
      current_focus_reason: scopeCompleteReason,
      fast_path_audit_reason: scopeCompleteReason,
    };
  }
  if (!Object.keys(breakdown).length) return actionSummary;
  const top = Object.entries(breakdown)
    .sort((left, right) => right[1].total - left[1].total || right[1].exact_code - left[1].exact_code || left[0].localeCompare(right[0]))[0];
  if (!top) return actionSummary;
  const [topicKey, bucket] = top;
  const fastPathReason =
    formatIssuerClearEvidenceFastPathReason(
      breakdown,
      issueQueue?.mapping_audit?.reviewed_count ?? null,
      issueQueue?.mapping_audit?.reviewed_coverage_rate ?? null,
    ) ||
    `Cheapest reviewed-coverage lift is the visible issuer-clear ${issuerClearTopicShortLabel(topicKey)} batch that already has exact/alias mapping and only needs audit confirmation.`;
  return {
    ...(actionSummary || {}),
    current_focus: "fast_path_audit_first",
    current_focus_reason: fastPathReason,
    fast_path_audit_focus: {
      topic_key: topicKey,
      pending_count: bucket.total,
      exact_count: bucket.exact_code,
      alias_count: bucket.alias_match,
    },
    fast_path_audit_reason: fastPathReason,
  };
}

function itemHasIssuerClearOfficialScope(item: Pick<LongTermEvidence, "source_name" | "source_url" | "bridge_audit_scope">) {
  return String(item.bridge_audit_scope || deriveOfficialBridgeContract(item)?.auditScope || "").trim() === "issuer-clear official update";
}

function itemIsGenericOfficialDirectoryContext(
  item: Pick<LongTermEvidence, "title" | "published_at" | "affected_codes" | "source_name" | "source_url" | "bridge_audit_scope">,
) {
  if (!deriveOfficialBridgeContract(item)) return false;
  if (String(item.published_at || "").trim()) return false;
  if ((item.affected_codes || []).some((code) => String(code || "").trim())) return false;
  const normalizedTitle = normalizedEvidenceValue(item.title);
  return (
    normalizedTitle.includes("공식 채널입니다") ||
    normalizedTitle.includes("공식 출처입니다") ||
    normalizedTitle.includes("메타데이터와 원문 문서를 제공합니다")
  );
}

function itemIsGenericOfficialDirectoryContextSafe(
  item: Pick<LongTermEvidence, "title" | "published_at" | "affected_codes" | "source_name" | "source_url" | "bridge_audit_scope">,
) {
  if (!deriveOfficialBridgeContract(item)) return false;
  if (String(item.published_at || "").trim()) return false;
  if ((item.affected_codes || []).some((code) => String(code || "").trim())) return false;
  const normalizedTitle = normalizedEvidenceValue(item.title);
  return GENERIC_OFFICIAL_DIRECTORY_HINTS.some((hint) => normalizedTitle.includes(normalizedEvidenceValue(hint)));
}

type EvidenceTabProps = {
  displayIndustryLabel: (value?: string | null) => string;
  displaySourceTierLabel: (value?: string | null) => string;
  EmptyLine: (props: { title: string; detail: string }) => JSX.Element;
  evidence: LongTermEvidence[];
  evidenceBoard?: LongTermEvidenceBoard;
  issueQueue?: LongTermIssueQueue;
  formatDateTime: (value?: string | null) => string;
  formatInteger: (value: number | null | undefined) => string;
  formatNumber: (value: number | null | undefined, digits?: number) => string;
  FreshnessHint: (props: { freshnessStatus?: string; requiresRefreshBeforeInterpretation?: boolean }) => JSX.Element | null;
  joinReasonCodes: (codes?: string[] | null, emptyLabel?: string) => string;
  labelReasonCode: (code?: string | null) => string;
  sourceRegistry: LongTermBoard["source_registry"];
  sourceTone: (item: Pick<LongTermEvidence, "score_eligible" | "source_tier">) => Tone;
  StatusBadge: (props: { tone: Tone; children: ReactNode }) => JSX.Element;
  themeStatusLabel: Record<string, string>;
};

export function EvidenceTab({
  displayIndustryLabel,
  displaySourceTierLabel,
  EmptyLine,
  evidence,
  evidenceBoard,
  issueQueue,
  formatDateTime,
  formatInteger,
  formatNumber,
  FreshnessHint,
  joinReasonCodes,
  labelReasonCode,
  sourceRegistry,
  sourceTone,
  StatusBadge,
  themeStatusLabel,
}: EvidenceTabProps) {
  const resolvedEvidence = useMemo(() => evidence.map((item) => resolveLegacyOfficialEvidence(item)), [evidence]);
  const groupedEvidence = useMemo(
    () => ({
      score_input_ready: (evidenceBoard?.groups?.score_input_ready || resolvedEvidence.filter((item) => item.score_input_ready)).map((item) =>
        resolveLegacyOfficialEvidence(item),
      ),
      official_but_not_ready: (
        evidenceBoard?.groups?.official_but_not_ready || resolvedEvidence.filter((item) => item.score_eligible && !item.score_input_ready)
      ).map((item) => resolveLegacyOfficialEvidence(item)),
      watch_only: (evidenceBoard?.groups?.watch_only || resolvedEvidence.filter((item) => !item.score_eligible)).map((item) =>
        resolveLegacyOfficialEvidence(item),
      ),
    }),
    [evidenceBoard, resolvedEvidence],
  );

  const score_input_ready = groupedEvidence.score_input_ready || [];
  const official_but_not_ready = groupedEvidence.official_but_not_ready || [];
  const watch_only = groupedEvidence.watch_only || [];

  const sorted = useMemo(
    () =>
      [...score_input_ready, ...official_but_not_ready, ...watch_only].sort((a, b) => {
        if (a.score_input_ready !== b.score_input_ready) return a.score_input_ready ? -1 : 1;
        if (a.score_eligible !== b.score_eligible) return a.score_eligible ? -1 : 1;
        return String(b.published_at || "").localeCompare(String(a.published_at || ""));
      }),
    [official_but_not_ready, score_input_ready, watch_only],
  );

  const priorityMappingRows = useMemo(
    () =>
      [...official_but_not_ready].sort((a, b) => {
        const aFallback = deriveOfficialBridgeContract(a);
        const bFallback = deriveOfficialBridgeContract(b);
        const aInScope = String(a.bridge_scope_priority || aFallback?.scopePriority || "").trim() === "inside initial 90% target";
        const bInScope = String(b.bridge_scope_priority || bFallback?.scopePriority || "").trim() === "inside initial 90% target";
        if (aInScope !== bInScope) return aInScope ? -1 : 1;
        return String(b.published_at || "").localeCompare(String(a.published_at || ""));
      }),
    [official_but_not_ready],
  );
  const inScopePriorityCount = priorityMappingRows.filter(
    (item) => String(item.bridge_scope_priority || deriveOfficialBridgeContract(item)?.scopePriority || "").trim() === "inside initial 90% target",
  ).length;
  const outOfScopePriorityCount = priorityMappingRows.filter(
    (item) => String(item.bridge_scope_priority || deriveOfficialBridgeContract(item)?.scopePriority || "").trim() === "outside initial 90% target",
  ).length;
  const fallbackPriorityCount = priorityMappingRows.filter((item) => usesLegacyOfficialBridgeFallback(item)).length;
  const fallbackTopicPriorityCount = priorityMappingRows.filter((item) => usesLegacyOfficialTopicFallback(item)).length;
  const genericOfficialDirectoryCount = priorityMappingRows.filter((item) => itemIsGenericOfficialDirectoryContextSafe(item)).length;
  const issuerClearOfficialRows = sorted.filter((item) => itemHasIssuerClearOfficialScope(item) && !itemIsGenericOfficialDirectoryContextSafe(item));
  const issuerClearVisibleCount = issuerClearOfficialRows.length;
  const issuerClearExactCount = issuerClearOfficialRows.filter((item) => item.mapping_method === "exact_code").length;
  const issuerClearAliasCount = issuerClearOfficialRows.filter((item) => item.mapping_method === "alias_match").length;
  const issuerClearReviewCount = issuerClearOfficialRows.filter((item) => item.review_required).length;
  const issueQueueFastPathItems = useMemo(
    () =>
      (issueQueue?.items || [])
        .filter((item) => !item.hidden && itemMatchesEvidenceFastPathPendingAudit(item))
        .sort((left, right) => {
          const leftMethodRank = left.mapping_method === "exact_code" ? 0 : left.mapping_method === "alias_match" ? 1 : 2;
          const rightMethodRank = right.mapping_method === "exact_code" ? 0 : right.mapping_method === "alias_match" ? 1 : 2;
          if (leftMethodRank !== rightMethodRank) return leftMethodRank - rightMethodRank;
          const leftTopic = deriveIssueQueueEvidenceTopicKey(left);
          const rightTopic = deriveIssueQueueEvidenceTopicKey(right);
          if (leftTopic !== rightTopic) return leftTopic.localeCompare(rightTopic);
          return String(right.published_at || "").localeCompare(String(left.published_at || ""));
        }),
    [issueQueue],
  );
  const issueQueueFastPathPendingTopicBreakdown = useMemo(
    () => buildIssueQueueFastPathTopicBreakdown(issueQueue?.items || [], itemMatchesEvidenceFastPathPendingAudit),
    [issueQueue],
  );
  const issueQueueFastPathConfirmedTopicBreakdown = useMemo(
    () => buildIssueQueueFastPathTopicBreakdown(issueQueue?.items || [], itemMatchesEvidenceFastPathConfirmedAudit),
    [issueQueue],
  );
  const issueQueueFastPathConfirmedItems = useMemo(
    () =>
      (issueQueue?.items || [])
        .filter((item) => !item.hidden && itemMatchesEvidenceFastPathConfirmedAudit(item))
        .sort((left, right) => String(right.mapping_audited_at || "").localeCompare(String(left.mapping_audited_at || ""))),
    [issueQueue],
  );
  const issueQueueFastPathTitleMix = useMemo(
    () => formatIssuerClearEvidenceFastPathTitleMix(issueQueue?.items || []),
    [issueQueue],
  );
  const issueQueueFastPathTitleProgress = useMemo(
    () => formatIssuerClearEvidenceFastPathTitleProgress(issueQueue?.items || []),
    [issueQueue],
  );
  const issueQueueFastPathTitleFocus = useMemo(
    () => formatIssuerClearEvidenceFastPathTitleFocus(issueQueue?.items || []),
    [issueQueue],
  );
  const issueQueueFastPathTitleLeaderboard = useMemo(
    () => formatIssuerClearEvidenceFastPathTitleLeaderboard(issueQueue?.items || []),
    [issueQueue],
  );
  const issueQueueFastPathTitleFamilies = useMemo(
    () => buildIssuerClearEvidenceFastPathTitleFamilies(issueQueue?.items || []),
    [issueQueue],
  );
  const actionSummary = deriveIssueQueueFastPathActionSummary(issueQueue) ?? evidenceBoard?.mapping_audit_action_summary ?? null;
  const officialSourceReadinessRows = useMemo(
    () =>
      buildEvidenceOfficialSourceReadinessRows(
        evidenceBoard?.last_collect_summary?.source_readiness || issueQueue?.last_collect_summary?.source_readiness || undefined,
      ),
    [evidenceBoard?.last_collect_summary?.source_readiness, issueQueue?.last_collect_summary?.source_readiness],
  );
  const officialSourceReadinessSummary = officialSourceReadinessRows.length
    ? officialSourceReadinessRows
        .map((row) => {
          const topicLabel = row.topicKey ? issuerClearTopicShortLabel(row.topicKey) : "official source";
          return `${row.sourceName} ${topicLabel}: ${formatEvidenceOfficialSourceReadinessStatus(row.status)}`;
        })
        .join(" / ")
    : "no official source readiness snapshot is visible yet";
  const officialFilingSourceReadiness = deriveEvidenceOfficialFilingSourceRow(officialSourceReadinessRows);
  const officialFilingBlockerLabel =
    actionSummary?.intake_blocker_label || formatEvidenceOfficialFilingBlockerLabel(actionSummary, officialFilingSourceReadiness);
  const officialNextWorkbenchLabel =
    actionSummary?.next_workbench_label || formatEvidenceOfficialNextWorkbenchLabel(actionSummary);
  const officialExternalGateLabel = actionSummary?.external_gate_label || "";
  const officialExternalGateStatus = actionSummary?.external_gate_status || "";
  const officialExternalGateReason = actionSummary?.external_gate_reason || "";
  const officialExternalGateNextStep = actionSummary?.external_gate_next_step || "";
  const officialWorkbenchScope = actionSummary?.next_workbench_scope || "";
  const officialWorkbenchSurfaceLabel = actionSummary?.next_workbench_surface_label || "";
  const officialWorkbenchRoute = actionSummary?.next_workbench_route || "";
  const savedRawQueueRepairStatus = issueQueue?.saved_raw_queue_repair_status || evidenceBoard?.saved_raw_queue_repair_status || null;
  const savedEvidenceRepairStatus = evidenceBoard?.saved_evidence_repair_status || null;
  const officialLaneStatusSummary = formatEvidenceOfficialLaneStatusSummary(actionSummary?.lane_statuses);
  const officialLaneNextStepSummary = formatEvidenceOfficialLaneNextStepSummary(actionSummary?.lane_statuses);
  const issuerClearFastPathPendingCount =
    evidenceBoard?.mapping_audit?.issuer_clear_fast_path_pending_count ??
    issueQueue?.mapping_audit?.issuer_clear_fast_path_pending_count ??
    issueQueueFastPathItems.length;
  const issuerClearFastPathPendingExactCount =
    evidenceBoard?.mapping_audit?.issuer_clear_fast_path_pending_exact_count ??
    issueQueue?.mapping_audit?.issuer_clear_fast_path_pending_exact_count ??
    issueQueueFastPathItems.filter((item) => item.mapping_method === "exact_code").length;
  const issuerClearFastPathPendingAliasCount =
    evidenceBoard?.mapping_audit?.issuer_clear_fast_path_pending_alias_count ??
    issueQueue?.mapping_audit?.issuer_clear_fast_path_pending_alias_count ??
    issueQueueFastPathItems.filter((item) => item.mapping_method === "alias_match").length;
  const issuerClearFastPathPendingTopicBreakdown =
    evidenceBoard?.mapping_audit?.issuer_clear_fast_path_pending_topic_breakdown ||
    evidenceBoard?.last_collect_summary?.issuer_clear_fast_path_pending_topic_breakdown ||
    issueQueue?.mapping_audit?.issuer_clear_fast_path_pending_topic_breakdown ||
    issueQueue?.last_collect_summary?.issuer_clear_fast_path_pending_topic_breakdown ||
    issueQueueFastPathPendingTopicBreakdown;
  const issuerClearFastPathConfirmedCount =
    evidenceBoard?.mapping_audit?.issuer_clear_fast_path_confirmed_count ??
    issueQueue?.mapping_audit?.issuer_clear_fast_path_confirmed_count ??
    issueQueueFastPathConfirmedItems.length;
  const issuerClearFastPathConfirmedExactCount =
    evidenceBoard?.mapping_audit?.issuer_clear_fast_path_confirmed_exact_count ??
    issueQueue?.mapping_audit?.issuer_clear_fast_path_confirmed_exact_count ??
    issueQueueFastPathConfirmedItems.filter((item) => item.mapping_method === "exact_code").length;
  const issuerClearFastPathConfirmedAliasCount =
    evidenceBoard?.mapping_audit?.issuer_clear_fast_path_confirmed_alias_count ??
    issueQueue?.mapping_audit?.issuer_clear_fast_path_confirmed_alias_count ??
    issueQueueFastPathConfirmedItems.filter((item) => item.mapping_method === "alias_match").length;
  const issuerClearFastPathConfirmedTopicBreakdown =
    evidenceBoard?.mapping_audit?.issuer_clear_fast_path_confirmed_topic_breakdown ||
    issueQueue?.mapping_audit?.issuer_clear_fast_path_confirmed_topic_breakdown ||
    issueQueueFastPathConfirmedTopicBreakdown;
  const issuerClearSummaryVisibleMismatchCount = Math.max(
    0,
    (evidenceBoard?.mapping_audit?.issuer_clear_visible_count ?? issuerClearVisibleCount) - issuerClearVisibleCount,
  );
  const issuerClearSummaryExactMismatchCount = Math.max(
    0,
    (evidenceBoard?.mapping_audit?.issuer_clear_exact_code_count ?? issuerClearExactCount) - issuerClearExactCount,
  );
  const issuerClearFastPathFocus = actionSummary?.fast_path_audit_focus
    ? `${issuerClearTopicShortLabel(actionSummary.fast_path_audit_focus.topic_key)} / pending ${formatInteger(actionSummary.fast_path_audit_focus.pending_count)} / exact ${formatInteger(actionSummary.fast_path_audit_focus.exact_count)} / alias ${formatInteger(actionSummary.fast_path_audit_focus.alias_count)}`
    : formatIssuerClearEvidenceFastPathFocus(issuerClearFastPathPendingTopicBreakdown);
  const issuerClearFastPathReason = actionSummary?.fast_path_audit_reason || formatIssuerClearEvidenceFastPathReason(
    issuerClearFastPathPendingTopicBreakdown,
    evidenceBoard?.mapping_audit?.reviewed_count ?? null,
    evidenceBoard?.mapping_audit?.reviewed_coverage_rate ?? null,
  );
  const issuerClearFastPathConfirmedFocus = formatIssuerClearEvidenceFastPathFocus(issuerClearFastPathConfirmedTopicBreakdown);
  const issuerClearFastPathConversion = formatIssuerClearEvidenceFastPathConversion(
    issuerClearFastPathPendingTopicBreakdown,
    issuerClearFastPathConfirmedTopicBreakdown,
  );
  const issuerClearFastPathLift = formatIssuerClearEvidenceFastPathLift(
    issuerClearFastPathPendingTopicBreakdown,
    evidenceBoard?.mapping_audit?.reviewed_count ?? issueQueue?.mapping_audit?.reviewed_count ?? null,
    issuerClearVisibleCount,
  );
  const issuerClearFastPathProjection = formatIssuerClearEvidenceFastPathProjection(
    issuerClearFastPathPendingCount,
    evidenceBoard?.mapping_audit?.reviewed_count ?? issueQueue?.mapping_audit?.reviewed_count ?? null,
    evidenceBoard?.mapping_audit?.confirmed_count ?? issueQueue?.mapping_audit?.confirmed_count ?? null,
    issuerClearVisibleCount,
  );
  const issuerClearFastPathCompletion = formatIssuerClearEvidenceFastPathCompletion(
    issuerClearFastPathPendingCount,
    evidenceBoard?.mapping_audit?.reviewed_count ?? issueQueue?.mapping_audit?.reviewed_count ?? null,
    evidenceBoard?.mapping_audit?.confirmed_count ?? issueQueue?.mapping_audit?.confirmed_count ?? null,
    issuerClearVisibleCount,
    issuerClearExactCount + issuerClearAliasCount,
  );
  const issuerClearFastPathConcentration = formatIssuerClearEvidenceFastPathConcentration(
    issuerClearFastPathPendingTopicBreakdown,
  );
  const issuerClearIntakeGap = formatIssuerClearEvidenceIntakeGap(
    issuerClearVisibleCount,
    evidenceBoard?.last_collect_summary || issueQueue?.last_collect_summary,
    evidenceBoard?.issue_queue_count ?? issueQueue?.counts?.total ?? issueQueue?.items.length,
  );
  const issuerClearCollectTopicBreakdown =
    evidenceBoard?.last_collect_summary?.issuer_clear_topic_breakdown ||
    issueQueue?.last_collect_summary?.issuer_clear_topic_breakdown ||
    null;
  const issuerClearTrendTopicBreakdown =
    evidenceBoard?.mapping_audit_trend_summary?.delta?.issuer_clear_topic_breakdown ||
    issueQueue?.mapping_audit_trend_summary?.delta?.issuer_clear_topic_breakdown ||
    null;
  const {
    issuerClearTopicFocusLabel,
    issuerClearTopicFocusReason,
    issuerClearTopicCollectImpact,
    issuerClearBacklogVsProgress,
    issuerClearStalledTopic,
    issuerClearPromotionPace,
    issuerClearOutpaced,
    issuerClearPromotionDeficit,
  } = useMemo(() => {
    const topicRows = priorityMappingRows.reduce((map, item) => {
      const topicKey = deriveEvidenceTopicKey(item);
      const bucket = map.get(topicKey) || {
        visible: 0,
        exact_code: 0,
        alias_match: 0,
        still_review: 0,
        in_scope: 0,
      };
      bucket.visible += 1;
      if (item.mapping_method === "exact_code") {
        bucket.exact_code += 1;
      } else if (item.mapping_method === "alias_match") {
        bucket.alias_match += 1;
      } else if (item.review_required) {
        bucket.still_review += 1;
      }
      if (String(item.bridge_scope_priority || deriveOfficialBridgeContract(item)?.scopePriority || "").trim() === "inside initial 90% target") {
        bucket.in_scope += 1;
      }
      map.set(topicKey, bucket);
      return map;
    }, new Map<string, { visible: number; exact_code: number; alias_match: number; still_review: number; in_scope: number }>());
    const collectByTopic = issuerClearCollectTopicBreakdown || {};
    const trendByTopic = issuerClearTrendTopicBreakdown || {};
    const ranked = Array.from(topicRows.entries()).sort((left, right) => {
      const leftCollect = collectByTopic[left[0]] || { visible: 0, exact_code: 0, alias_match: 0, still_review: 0 };
      const rightCollect = collectByTopic[right[0]] || { visible: 0, exact_code: 0, alias_match: 0, still_review: 0 };
      const leftTrend = trendByTopic[left[0]] || { visible: 0, exact_code: 0, alias_match: 0, still_review: 0 };
      const rightTrend = trendByTopic[right[0]] || { visible: 0, exact_code: 0, alias_match: 0, still_review: 0 };
      const leftScore =
        left[1].still_review * 1000 +
        leftCollect.still_review * 250 +
        Math.max(0, leftTrend.still_review) * 100 +
        leftCollect.visible * 100 +
        left[1].in_scope * 100 +
        left[1].visible;
      const rightScore =
        right[1].still_review * 1000 +
        rightCollect.still_review * 250 +
        Math.max(0, rightTrend.still_review) * 100 +
        rightCollect.visible * 100 +
        right[1].in_scope * 100 +
        right[1].visible;
      return rightScore - leftScore || left[0].localeCompare(right[0]);
    });
    const top = ranked[0];
    if (!top || top[1].visible <= 0) {
      return {
        issuerClearTopicFocusLabel: "",
        issuerClearTopicFocusReason: "",
        issuerClearTopicCollectImpact: "",
        issuerClearBacklogVsProgress: "",
        issuerClearStalledTopic: "",
        issuerClearPromotionPace: "",
        issuerClearOutpaced: "",
        issuerClearPromotionDeficit: "",
      };
    }
    const collectTop = collectByTopic[top[0]] || { visible: 0, exact_code: 0, alias_match: 0, still_review: 0 };
    const trendTop = trendByTopic[top[0]] || { visible: 0, exact_code: 0, alias_match: 0, still_review: 0 };
    return {
      issuerClearTopicFocusLabel: `focus ${issuerClearTopicShortLabel(top[0])} next: exact ${top[1].exact_code} / alias ${top[1].alias_match} / review ${top[1].still_review} / collect ${collectTop.exact_code}/${collectTop.alias_match}/${collectTop.still_review} / trend review ${formatIntegerSigned(trendTop.still_review)} / in-scope ${formatIntegerSigned(top[1].in_scope)}`,
      issuerClearTopicFocusReason: formatIssuerClearEvidenceTopicReason(top[0], top[1], collectTop, trendTop),
      issuerClearTopicCollectImpact: formatIssuerClearEvidenceCollectImpact(top[0], collectTop, trendTop),
      issuerClearBacklogVsProgress: formatIssuerClearEvidenceBacklogVsProgress(top[0], collectTop, trendTop),
      issuerClearStalledTopic: formatIssuerClearEvidenceStalledTopic(top[0], top[1], collectTop, trendTop),
      issuerClearPromotionPace: formatIssuerClearEvidencePromotionPace(top[0], top[1], collectTop, trendTop),
      issuerClearOutpaced: formatIssuerClearEvidenceOutpaced(top[0], top[1], trendTop),
      issuerClearPromotionDeficit: formatIssuerClearEvidencePromotionDeficit(top[0], top[1], collectTop, trendTop),
    };
  }, [issuerClearCollectTopicBreakdown, issuerClearTrendTopicBreakdown, priorityMappingRows]);
  const researchLabFastPathAuditHref = buildResearchLabFastPathAuditHref();
  const researchLabFocusedFastPathAuditHref = buildResearchLabFastPathAuditHref(
    issueQueueFastPathItems[0]?.title || issueQueueFastPathItems[0]?.claim || null,
  );
  const issuerClearScopeStatusLabel =
    issuerClearVisibleCount > 0
      ? issuerClearFastPathPendingCount > 0
        ? "live issuer-clear notices or filings are visible and still need scoped audit work"
        : issuerClearFastPathConfirmedCount >= issuerClearVisibleCount
          ? "current narrowed issuer-clear official window is already confirmed in the live queue"
          : "live issuer-clear notices or filings are visible in the current window"
      : "Current live official rows are still source-directory context, not issuer-clear notices or filings yet.";
  const issuerClearScopedConfirmedRate = issuerClearVisibleCount > 0 ? issuerClearFastPathConfirmedCount / issuerClearVisibleCount : 0;
  const issuerClearScopedOutsideBacklogCount = Math.max(0, (issueQueue?.counts?.total ?? 0) - issuerClearVisibleCount);

  return (
    <section className="longterm-tab-panel">
      <div className="longterm-policy-line">
        <FreshnessHint
          freshnessStatus={evidenceBoard?.freshness_status}
          requiresRefreshBeforeInterpretation={evidenceBoard?.requires_refresh_before_interpretation}
        />
        <StatusBadge tone="positive">{`Score-input ready ${formatInteger(score_input_ready.length)}`}</StatusBadge>
        <StatusBadge tone={official_but_not_ready.length ? "warning" : "muted"}>{`Needs mapping ${formatInteger(official_but_not_ready.length)}`}</StatusBadge>
        <StatusBadge tone="muted">{`Watch-only ${formatInteger(watch_only.length)}`}</StatusBadge>
      </div>

      <div className="longterm-policy-line">
        <StatusBadge tone="positive">Score-input gate</StatusBadge>
        <span>Official source plus published date, sector mapping, and allowlist must all pass.</span>
        <span>News, politics, and rumor-linked themes stay watch-only.</span>
      </div>

      <div className="longterm-policy-line">
        <StatusBadge tone={official_but_not_ready.length ? "warning" : "muted"}>Mapping audit handoff</StatusBadge>
        <span>
          {official_but_not_ready.length
            ? `Review ${formatInteger(official_but_not_ready.length)} official rows in ResearchLab before score promotion.`
            : "No official evidence rows are waiting for mapping handoff right now."}
        </span>
        <Link to="/research-lab?tab=mapping">Open mapping audit</Link>
        <Link to="/research-lab?tab=mapping&mapping_section=phase1500">Open 1500 readiness</Link>
      </div>

      {priorityMappingRows.length ? (
        <>
          <div className="longterm-policy-line">
            <StatusBadge tone="warning">Priority bridge mapping</StatusBadge>
            <span>Issuer-clear progress</span>
            <span>{`exact-code ${formatInteger(issuerClearExactCount)} / alias-match ${formatInteger(issuerClearAliasCount)} / still-review ${formatInteger(issuerClearReviewCount)}`}</span>
            <span>{`issuer-clear visible ${formatInteger(issuerClearVisibleCount)} / generic official ${formatInteger(genericOfficialDirectoryCount)}`}</span>
            <span>
              {issuerClearFastPathPendingCount > 0
                ? `fast-path pending exact ${formatInteger(issuerClearFastPathPendingExactCount)} / alias ${formatInteger(issuerClearFastPathPendingAliasCount)} / total ${formatInteger(issuerClearFastPathPendingCount)}`
                : "no issuer-clear fast-path audit batch is visible yet"}
            </span>
            <span>
              {issuerClearFastPathConfirmedCount > 0
                ? `fast-path confirmed exact ${formatInteger(issuerClearFastPathConfirmedExactCount)} / alias ${formatInteger(issuerClearFastPathConfirmedAliasCount)} / total ${formatInteger(issuerClearFastPathConfirmedCount)}`
                : "no issuer-clear fast-path confirmation is visible yet"}
            </span>
            <span>{issuerClearFastPathFocus || "no issuer-clear fast-path topic focus is visible yet"}</span>
            <span>{issuerClearFastPathReason || "no issuer-clear fast-path audit reason is visible yet"}</span>
            <span>{issuerClearFastPathConfirmedFocus || "no issuer-clear fast-path confirmed topic is visible yet"}</span>
            <span>{issuerClearFastPathConversion || "no issuer-clear fast-path conversion is visible yet"}</span>
            <span>{issuerClearFastPathLift || "no issuer-clear fast-path audit lift is visible yet"}</span>
            <span>{issuerClearFastPathProjection || "no issuer-clear fast-path audit projection is visible yet"}</span>
            <span>{issuerClearFastPathCompletion || "no issuer-clear fast-path completion signal is visible yet"}</span>
            <span>{issuerClearFastPathConcentration || "no issuer-clear fast-path concentration is visible yet"}</span>
            <span>{`scoped official audited ${Math.round(issuerClearScopedConfirmedRate * 100)}% / confirmed ${issuerClearFastPathConfirmedCount} / visible ${issuerClearVisibleCount}`}</span>
            <span>{`remaining queue outside narrowed official scope ${issuerClearScopedOutsideBacklogCount}`}</span>
            {issuerClearSummaryVisibleMismatchCount > 0 || issuerClearSummaryExactMismatchCount > 0 ? (
              <>
                <span>{`summary-vs-live mismatch visible +${issuerClearSummaryVisibleMismatchCount} / exact +${issuerClearSummaryExactMismatchCount}`}</span>
                <span>shared summary still overstates current issuer-clear official progress because promoted evidence is riding along with the raw queue window.</span>
              </>
            ) : null}
            <span>{issueQueueFastPathTitleMix || "no issuer-clear fast-path title mix is visible yet"}</span>
            <span>{issueQueueFastPathTitleProgress || "no issuer-clear fast-path title progress is visible yet"}</span>
            <span>{issueQueueFastPathTitleFocus || "no issuer-clear fast-path title focus is visible yet"}</span>
            <span>{issueQueueFastPathTitleLeaderboard || "no issuer-clear fast-path title leaderboard is visible yet"}</span>
            <span>
              {evidenceBoard?.mapping_audit_trend_summary || issueQueue?.mapping_audit_trend_summary
                ? `fast-path confirmed trend ${(((evidenceBoard?.mapping_audit_trend_summary || issueQueue?.mapping_audit_trend_summary)?.delta.issuer_clear_fast_path_confirmed_count ?? 0) >= 0 ? "+" : "")}${(evidenceBoard?.mapping_audit_trend_summary || issueQueue?.mapping_audit_trend_summary)?.delta.issuer_clear_fast_path_confirmed_count ?? 0} / exact ${(((evidenceBoard?.mapping_audit_trend_summary || issueQueue?.mapping_audit_trend_summary)?.delta.issuer_clear_fast_path_confirmed_exact_count ?? 0) >= 0 ? "+" : "")}${(evidenceBoard?.mapping_audit_trend_summary || issueQueue?.mapping_audit_trend_summary)?.delta.issuer_clear_fast_path_confirmed_exact_count ?? 0} / alias ${(((evidenceBoard?.mapping_audit_trend_summary || issueQueue?.mapping_audit_trend_summary)?.delta.issuer_clear_fast_path_confirmed_alias_count ?? 0) >= 0 ? "+" : "")}${(evidenceBoard?.mapping_audit_trend_summary || issueQueue?.mapping_audit_trend_summary)?.delta.issuer_clear_fast_path_confirmed_alias_count ?? 0}`
                : "no issuer-clear fast-path confirmed trend is visible yet"}
            </span>
            <span>{`in-scope ${formatInteger(inScopePriorityCount)} / out-of-scope ${formatInteger(outOfScopePriorityCount)}`}</span>
            <span>{issuerClearTopicFocusLabel || "no issuer-clear topic focus is visible yet"}</span>
            <span>{issuerClearTopicFocusReason || "no issuer-clear topic focus reason is visible yet"}</span>
            <span>{issuerClearTopicCollectImpact || "no issuer-clear collect impact is visible yet"}</span>
            <span>{issuerClearBacklogVsProgress || "no issuer-clear backlog-vs-progress signal is visible yet"}</span>
            <span>{issuerClearStalledTopic || "no stalled issuer-clear topic is visible yet"}</span>
            <span>{issuerClearPromotionPace || "no issuer-clear promotion pace signal is visible yet"}</span>
            <span>{issuerClearOutpaced || "no issuer-clear outpaced signal is visible yet"}</span>
            <span>{issuerClearPromotionDeficit || "no issuer-clear promotion deficit is visible yet"}</span>
            <span>{`issuer-clear intake ${actionSummary?.intake_focus_label || formatEvidenceOfficialIntakeFocusLabel(actionSummary?.intake_focus)}`}</span>
            <span>{actionSummary?.intake_reason || issuerClearIntakeGap || "live issuer-clear official intake is visible"}</span>
            <span>{officialFilingBlockerLabel}</span>
            <span>{officialNextWorkbenchLabel}</span>
            <span>
              {officialWorkbenchSurfaceLabel
                ? `workbench surface ${officialWorkbenchSurfaceLabel} / ${formatEvidenceWorkbenchScopeLabel(officialWorkbenchScope)}`
                : "no workbench surface is visible yet"}
            </span>
            {officialWorkbenchRoute ? <Link to={officialWorkbenchRoute}>Open workbench</Link> : null}
            <span>{officialLaneStatusSummary || "no official lane status summary is visible yet"}</span>
            <span>{officialLaneNextStepSummary || "no official lane next step is visible yet"}</span>
              <span>
                {officialExternalGateLabel
                  ? `external gate ${officialExternalGateLabel} ${formatEvidenceExternalGateStatusLabel(officialExternalGateStatus)}`
                  : "no external config gate is visible yet"}
              </span>
              <span>{officialExternalGateReason || officialExternalGateNextStep || "no external gate next step is visible yet"}</span>
              <span>{formatEvidenceSavedRawQueueRepairStatusLabel(savedRawQueueRepairStatus)}</span>
              <span>{formatEvidenceSavedRawQueueRepairReason(savedRawQueueRepairStatus)}</span>
              <span>{formatEvidenceSavedEvidenceRepairStatusLabel(savedEvidenceRepairStatus)}</span>
              <span>{formatEvidenceSavedEvidenceRepairReason(savedEvidenceRepairStatus)}</span>
              <span>{actionSummary?.intake_next_step || "no issuer-clear intake next step is visible yet"}</span>
              <span>{`official source readiness ${officialSourceReadinessSummary}`}</span>
            <span>
              {fallbackPriorityCount > 0
                ? `fallback-derived ${formatInteger(fallbackPriorityCount)} legacy official rows restored from source-name/url hints`
                : "live rows already carry explicit bridge guidance"}
            </span>
            <span>
              {fallbackTopicPriorityCount > 0
                ? `topic-restored ${formatInteger(fallbackTopicPriorityCount)} live official rows still miss explicit backend topic ids`
                : "live rows already carry explicit official topic ids"}
            </span>
            <span>Issuer-clear official rows should be bridged first for the initial audited 90% target.</span>
            <span>{issuerClearScopeStatusLabel}</span>
            <span>Bridge this narrowed issuer-clear official scope first before claiming broader article coverage.</span>
          </div>
          {issueQueueFastPathItems.length ? (
            <>
              <div className="longterm-policy-line">
                <StatusBadge tone="positive">Queue-backed fast-path audit</StatusBadge>
                <span>{`raw issuer-clear exact/alias ${formatInteger(issueQueueFastPathItems.length)}`}</span>
                <span>
                  {actionSummary?.current_focus === "fast_path_audit_first"
                    ? "These live raw queue rows already match the next cheap reviewed-coverage lift."
                    : actionSummary?.current_focus === "issuer_clear_scope_complete"
                      ? "This narrowed issuer-clear official batch is already confirmed; remaining backlog is outside the current official target."
                    : "These live raw queue rows already have exact/alias mapping and only need audit confirmation."}
                </span>
                <span>{issuerClearFastPathProjection || "No issuer-clear fast-path audit projection is visible yet."}</span>
                <span>{issuerClearFastPathCompletion || "No issuer-clear fast-path completion signal is visible yet."}</span>
                <span>{issuerClearFastPathConcentration || "No issuer-clear fast-path concentration is visible yet."}</span>
                <span>{officialFilingBlockerLabel}</span>
                <span>{officialNextWorkbenchLabel}</span>
                <span>
                  {officialWorkbenchSurfaceLabel
                    ? `workbench surface ${officialWorkbenchSurfaceLabel} / ${formatEvidenceWorkbenchScopeLabel(officialWorkbenchScope)}`
                    : "No workbench surface is visible yet."}
                </span>
                {officialWorkbenchRoute ? <Link to={officialWorkbenchRoute}>Open workbench</Link> : null}
                <span>{officialLaneStatusSummary || "No official lane status summary is visible yet."}</span>
                <span>{officialLaneNextStepSummary || "No official lane next step is visible yet."}</span>
                  <span>
                    {officialExternalGateLabel
                      ? `external gate ${officialExternalGateLabel} ${formatEvidenceExternalGateStatusLabel(officialExternalGateStatus)}`
                      : "No external config gate is visible yet."}
                  </span>
                  <span>{officialExternalGateReason || officialExternalGateNextStep || "No external gate next step is visible yet."}</span>
                  <span>{formatEvidenceSavedRawQueueRepairStatusLabel(savedRawQueueRepairStatus)}</span>
                  <span>{formatEvidenceSavedRawQueueRepairReason(savedRawQueueRepairStatus)}</span>
                  <span>{formatEvidenceSavedEvidenceRepairStatusLabel(savedEvidenceRepairStatus)}</span>
                  <span>{formatEvidenceSavedEvidenceRepairReason(savedEvidenceRepairStatus)}</span>
                  <span>{issueQueueFastPathTitleMix || "No issuer-clear fast-path title mix is visible yet."}</span>
                <span>{issueQueueFastPathTitleProgress || "No issuer-clear fast-path title progress is visible yet."}</span>
                <span>{issueQueueFastPathTitleFocus || "No issuer-clear fast-path title focus is visible yet."}</span>
                <span>{issueQueueFastPathTitleLeaderboard || "No issuer-clear fast-path title leaderboard is visible yet."}</span>
                <Link to={researchLabFastPathAuditHref}>Open fast-path audit rows</Link>
                <Link to={researchLabFocusedFastPathAuditHref}>Open dominant family in ResearchLab</Link>
              </div>
              {issueQueueFastPathTitleFamilies.length ? (
                <div className="longterm-mini-list">
                {issueQueueFastPathTitleFamilies.map((family) => (
                  <div key={`queue-fast-path-family-${family.title}`} className="longterm-mini-row">
                    <strong>{family.title}</strong>
                    <span>{`pending ${family.pending} / confirmed ${family.confirmed} / remaining ${family.remaining}`}</span>
                    <span>{formatIssuerClearEvidenceFastPathTitleFamilyLift(family, issueQueue?.counts?.issuer_clear_visible ?? 0)}</span>
                    <Link to={buildResearchLabFastPathAuditHref(family.title)}>Focus family in ResearchLab</Link>
                  </div>
                ))}
                </div>
              ) : null}
              <div className="table-shell longterm-table-shell">
                <table className="longterm-table longterm-evidence-table">
                  <thead>
                    <tr>
                      <th>Official row</th>
                      <th>Source</th>
                      <th>Topic</th>
                      <th>Mapping</th>
                      <th>Published</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {issueQueueFastPathItems.slice(0, 5).map((item) => (
                      <tr key={`queue-fast-path-${item.issue_id || item.item_id}`}>
                        <td>
                          <strong>{item.title || item.claim || "Official row"}</strong>
                          {renderEvidenceClaimContext(item) ? <span>{renderEvidenceClaimContext(item)}</span> : null}
                          {renderEvidenceIssuerContext({
                            title: item.title,
                            claim: item.claim,
                            corp_name: item.corp_name ?? null,
                            affected_codes: item.affected_codes || [],
                            matched_company_aliases: item.matched_company_aliases || [],
                          }) ? (
                            <span>
                              {renderEvidenceIssuerContext({
                                title: item.title,
                                claim: item.claim,
                                corp_name: item.corp_name ?? null,
                                affected_codes: item.affected_codes || [],
                                matched_company_aliases: item.matched_company_aliases || [],
                              })}
                            </span>
                          ) : null}
                        </td>
                        <td>
                          <strong>{item.source_name || "--"}</strong>
                          <span>{displaySourceTierLabel(item.source_tier)}</span>
                          {!String(item.news_topic_id || "").trim() ? <span>topic restored from source-name/url fallback</span> : null}
                          {item.source_url ? (
                            <a href={item.source_url} target="_blank" rel="noreferrer">
                              Open source
                            </a>
                          ) : null}
                        </td>
                        <td>
                          <strong>{issuerClearTopicShortLabel(deriveIssueQueueEvidenceTopicKey(item))}</strong>
                          <span>{item.bridge_audit_scope || "issuer-clear official update"}</span>
                        </td>
                        <td>
                          <strong>{item.mapping_method || "--"}</strong>
                          <span>{item.review_required ? "review required" : "audit only"}</span>
                          <span>{renderEvidenceBridgeContext(item) || "no bridge provenance visible"}</span>
                        </td>
                        <td>{formatDateTime(item.published_at)}</td>
                        <td>
                          <Link to={buildResearchLabFastPathAuditHref(item.title || item.claim || null)}>Audit in ResearchLab</Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : null}
          <div className="table-shell longterm-table-shell">
            <table className="longterm-table longterm-evidence-table">
              <thead>
                <tr>
                  <th>Source</th>
                  <th>Scope</th>
                  <th>Taxonomy target</th>
                  <th>Code rule</th>
                  <th>Next action</th>
                </tr>
              </thead>
              <tbody>
                {priorityMappingRows.slice(0, 5).map((item, index) => (
                  <tr key={`priority-mapping-${item.evidence_id || item.source_url}-${index}`}>
                    {(() => {
                      const fallback = deriveOfficialBridgeContract(item);
                      const scope = item.bridge_audit_scope || fallback?.auditScope || "--";
                      const priority = item.bridge_scope_priority || fallback?.scopePriority || "--";
                      const taxonomyTarget = item.bridge_taxonomy_target || fallback?.taxonomyTarget || item.bridge_seed_target || fallback?.seedTarget || "--";
                      const codeRule = item.bridge_code_rule || fallback?.codeRule || item.bridge_seed_followup || fallback?.seedFollowup || "--";
                      const nextAction = item.bridge_upgrade_next_action || fallback?.nextAction || item.bridge_upgrade_template || fallback?.template || "Open mapping audit";
                      return (
                        <>
                    <td>
                      <strong>{item.source_name || item.source_domain || item.title || "Official source"}</strong>
                      <span>{displaySourceTierLabel(item.source_tier)}</span>
                      {renderEvidenceClaimContext(item) ? <span>{renderEvidenceClaimContext(item)}</span> : null}
                      {renderEvidenceIssuerContext(item) ? <span>{renderEvidenceIssuerContext(item)}</span> : null}
                      {usesLegacyOfficialBridgeFallback(item) ? <span>bridge hints restored from source-name/url fallback</span> : null}
                      {usesLegacyOfficialTopicFallback(item) ? <span>official topic restored from source-name/url fallback</span> : null}
                    </td>
                    <td>
                      <strong>{scope}</strong>
                      <span>{priority}</span>
                    </td>
                    <td>{taxonomyTarget}</td>
                    <td>{codeRule}</td>
                    <td>{nextAction}</td>
                        </>
                      );
                    })()}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : null}

      <div className="longterm-source-registry">
        {sourceRegistry.map((source) => (
          <a key={source.url} href={source.url} target="_blank" rel="noreferrer">
            <strong>{source.name}</strong>
            <span>{displaySourceTierLabel(source.source_tier)}</span>
          </a>
        ))}
      </div>

      <div className="table-shell longterm-table-shell">
        <table className="longterm-table longterm-evidence-table">
          <thead>
            <tr>
              <th>Claim</th>
              <th>Source</th>
              <th>Published</th>
              <th>Affected scope</th>
              <th>Confidence</th>
              <th>Score usage</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((item, index) => (
              <tr key={`${item.source_url}-${index}`}>
                <td>
                  <strong>{item.claim || "No claim text"}</strong>
                  {renderEvidenceIssuerContext(item) ? <span>{renderEvidenceIssuerContext(item)}</span> : null}
                  {renderEvidenceBridgeContext(item) ? <span>{renderEvidenceBridgeContext(item)}</span> : null}
                  {item.research_note ? <span>{item.research_note}</span> : null}
                </td>
                <td>
                  <StatusBadge tone={sourceTone(item)}>{displaySourceTierLabel(item.source_tier)}</StatusBadge>
                  {deriveEvidenceTopicKey(item) !== "unknown_topic" ? (
                    <span>{`official topic ${issuerClearTopicShortLabel(deriveEvidenceTopicKey(item))}`}</span>
                  ) : null}
                  {usesLegacyOfficialBridgeFallback(item) ? (
                    <span>fallback-derived bridge hints restored from source-name/url</span>
                  ) : null}
                  {usesLegacyOfficialTopicFallback(item) ? <span>official topic restored from source-name/url fallback</span> : null}
                  {item.source_url ? (
                    <a href={item.source_url} target="_blank" rel="noreferrer">
                      Open source
                    </a>
                  ) : null}
                </td>
                <td>{formatDateTime(item.published_at)}</td>
                <td>
                  <span>{displayIndustryLabel(item.affected_sector)}</span>
                  <span>{item.affected_codes.length ? item.affected_codes.join(", ") : "--"}</span>
                </td>
                <td>{item.confidence === null || item.confidence === undefined ? "--" : `${formatNumber(item.confidence * 100, 0)}%`}</td>
                <td>
                  <StatusBadge tone={item.score_input_ready ? "positive" : item.score_eligible ? "warning" : "muted"}>
                    {item.score_input_ready ? themeStatusLabel.score_input_ready : item.score_eligible ? themeStatusLabel.official_but_not_ready : themeStatusLabel.watch_only}
                  </StatusBadge>
                  <span>
                    {item.score_eligible && !item.score_input_ready
                      ? "Open mapping audit before score promotion."
                      : item.blocked_reasons?.length
                      ? joinReasonCodes(item.blocked_reasons)
                      : item.score_input_ready
                        ? "Official source, published date, and mapping all passed"
                        : labelReasonCode(item.score_block_reason || "watch_only_source")}
                  </span>
                </td>
              </tr>
            ))}
            {!sorted.length ? (
              <tr>
                <td colSpan={6}>
                  <EmptyLine title="No usable AI / research evidence yet." detail="Collect official material or refresh the evidence board." />
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
    </section>
  );
}
