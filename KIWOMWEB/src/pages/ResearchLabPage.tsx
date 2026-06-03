import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { useState } from "react";
import { fetchWorkspaceHealth, fetchWorkspaceSignature } from "../api/runtimeApi";
import { Link, useSearchParams } from "react-router-dom";
import { applyLongTermMappingSuggestion, fetchLongTermIssueQueue, fetchLongTermUniverseAudit, promoteLongTermIssueQueueItems, updateLongTermIssueOperatorState } from "../api/longtermApi";
import { fetchResearchLabSummary } from "../api/researchLabApi";
import { EmptyState } from "../components/common/EmptyState";
import { Panel } from "../components/common/Panel";
import { StatusBadge } from "../components/common/StatusBadge";
import { WorkspaceRuntimeStrip } from "../components/common/WorkspaceRuntimeStrip";
import type { LongTermIssueQueue, LongTermIssueQueueItem, LongTermUniverseAudit, OfficialSourceReadiness } from "../types/longterm";
import type { ResearchLabModuleStatus, ResearchLabRecentItem, ResearchLabStatusItem, ResearchLabSummary } from "../types/researchLab";

type ResearchLabTabKey = "latest" | "review" | "mapping" | "promoted" | "hidden" | "guide";
type ResearchLabMappingSectionKey = "phase1500" | "pipeline-scorecard" | "pipeline-combo" | "pipeline-playbook" | "pipeline-calibration";
type Phase1500Lane = NonNullable<NonNullable<LongTermUniverseAudit["phase_target_1500"]>["daily_cache_priority_lanes"]>[number];
type IssuerClearTopicBreakdown = Record<string, { visible: number; exact_code: number; alias_match: number; still_review: number }>;
type IssuerClearFastPathPendingTopicBreakdown = Record<string, { exact_code: number; alias_match: number; total: number }>;

const RESEARCH_LAB_TABS: Array<{ key: ResearchLabTabKey; label: string }> = [
  { key: "latest", label: "최신 이슈" },
  { key: "review", label: "검토 대기" },
  { key: "mapping", label: "매핑 감사" },
  { key: "promoted", label: "승격 완료" },
  { key: "hidden", label: "숨김/본 이슈" },
  { key: "guide", label: "가이드" },
];

const RESEARCH_LAB_MAPPING_SECTIONS: Array<{ key: ResearchLabMappingSectionKey; label: string }> = [
  { key: "phase1500", label: "1500 readiness" },
  { key: "pipeline-scorecard", label: "Pipeline scorecard" },
  { key: "pipeline-combo", label: "Combo selection" },
  { key: "pipeline-playbook", label: "Pair playbook" },
  { key: "pipeline-calibration", label: "Pair calibration" },
];

function parseResearchLabTab(value: string | null): ResearchLabTabKey {
  return value === "review" || value === "mapping" || value === "promoted" || value === "hidden" || value === "guide" ? value : "latest";
}

function parseResearchLabMappingSection(value: string | null): ResearchLabMappingSectionKey | null {
  return value === "phase1500" ||
    value === "pipeline-scorecard" ||
    value === "pipeline-combo" ||
    value === "pipeline-playbook" ||
    value === "pipeline-calibration"
    ? value
    : null;
}

function parseResearchLabMappingLane(value: string | null): string | null {
  const normalized = String(value || "").trim();
  return normalized ? normalized : null;
}

function parseResearchLabFastPathTitle(value: string | null): string | null {
  const normalized = String(value || "").trim();
  return normalized ? normalized : null;
}

function researchLabTabLabel(value: ResearchLabTabKey) {
  return RESEARCH_LAB_TABS.find((tab) => tab.key === value)?.label || "최신 이슈";
}

function researchLabMappingSectionLabel(value: ResearchLabMappingSectionKey | null) {
  if (!value) return null;
  return RESEARCH_LAB_MAPPING_SECTIONS.find((section) => section.key === value)?.label || null;
}

function buildResearchLabMappingLaneKey(laneType?: string | null, laneLabel?: string | null) {
  const normalizedLabel = String(laneLabel || "").trim();
  if (!normalizedLabel) return null;
  const normalizedType = String(laneType || "").trim() || "lane";
  return `${normalizedType}::${normalizedLabel}`;
}

function buildLongTermUniverseAuditLaneHref(laneType?: string | null, laneLabel?: string | null) {
  const laneKey = buildResearchLabMappingLaneKey(laneType, laneLabel);
  const params = new URLSearchParams();
  params.set("diag", "1");
  params.set("diag_section", "universe-audit");
  if (laneKey) params.set("audit_lane", laneKey);
  return `/longterm?${params.toString()}`;
}

function formatDateTime(value?: string | null) {
  if (!value) return "--";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("ko-KR", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}

function formatInteger(value?: number | null) {
  if (typeof value !== "number" || !Number.isFinite(value)) return "--";
  return new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 0 }).format(value);
}

function formatTrendPctDelta(value?: number | null) {
  return typeof value === "number" ? `${value >= 0 ? "+" : ""}${Math.round(value * 100)}%` : "--";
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

function formatIssuerClearTopicMix(
  breakdown?: IssuerClearTopicBreakdown | null,
) {
  const rows = Object.entries(breakdown || {})
    .filter(([, value]) => value && typeof value.visible === "number" && value.visible > 0)
    .sort((left, right) => right[1].visible - left[1].visible || left[0].localeCompare(right[0]))
    .slice(0, 3);
  if (!rows.length) return "";
  return rows
    .map(([topicKey, value]) => `${issuerClearTopicShortLabel(topicKey)} ${value.exact_code}/${value.alias_match}/${value.still_review}`)
    .join(" / ");
}

function formatIssuerClearTopicTrendDelta(
  breakdown?: IssuerClearTopicBreakdown | null,
) {
  const rows = Object.entries(breakdown || {})
    .filter(([, value]) =>
      value &&
      typeof value.visible === "number" &&
      (value.visible !== 0 || value.exact_code !== 0 || value.alias_match !== 0 || value.still_review !== 0),
    )
    .sort((left, right) => {
      const leftMagnitude = Math.abs(left[1].visible) + Math.abs(left[1].exact_code) + Math.abs(left[1].alias_match) + Math.abs(left[1].still_review);
      const rightMagnitude = Math.abs(right[1].visible) + Math.abs(right[1].exact_code) + Math.abs(right[1].alias_match) + Math.abs(right[1].still_review);
      return rightMagnitude - leftMagnitude || left[0].localeCompare(right[0]);
    })
    .slice(0, 2);
  if (!rows.length) return "";
  return rows
    .map(([topicKey, value]) => {
      const parts = [
        `vis ${formatSignedInteger(value.visible)}`,
        `exact ${formatSignedInteger(value.exact_code)}`,
        `alias ${formatSignedInteger(value.alias_match)}`,
        `review ${formatSignedInteger(value.still_review)}`,
      ];
      return `${issuerClearTopicShortLabel(topicKey)} ${parts.join(" / ")}`;
    })
    .join(" / ");
}

function rankIssuerClearTopics(
  currentBreakdown?: IssuerClearTopicBreakdown | null,
  collectBreakdown?: IssuerClearTopicBreakdown | null,
  trendBreakdown?: IssuerClearTopicBreakdown | null,
) {
  const topicKeys = Array.from(
    new Set([
      ...Object.keys(currentBreakdown || {}),
      ...Object.keys(collectBreakdown || {}),
      ...Object.keys(trendBreakdown || {}),
    ]),
  );
  return topicKeys
    .map((topicKey) => {
      const current = currentBreakdown?.[topicKey] || { visible: 0, exact_code: 0, alias_match: 0, still_review: 0 };
      const collect = collectBreakdown?.[topicKey] || { visible: 0, exact_code: 0, alias_match: 0, still_review: 0 };
      const trend = trendBreakdown?.[topicKey] || { visible: 0, exact_code: 0, alias_match: 0, still_review: 0 };
      const unbridgedCurrent = Math.max(0, current.visible - current.exact_code - current.alias_match);
      const score =
        current.still_review * 1000 +
        collect.still_review * 250 +
        Math.max(0, trend.still_review) * 100 +
        unbridgedCurrent * 25 +
        collect.visible * 10 +
        current.visible;
      return { topicKey, current, collect, trend, score, unbridgedCurrent };
    })
    .sort((left, right) => right.score - left.score || left.topicKey.localeCompare(right.topicKey));
}

function formatIssuerClearTopicFocusLabel(
  currentBreakdown?: IssuerClearTopicBreakdown | null,
  collectBreakdown?: IssuerClearTopicBreakdown | null,
  trendBreakdown?: IssuerClearTopicBreakdown | null,
) {
  const ranked = rankIssuerClearTopics(currentBreakdown, collectBreakdown, trendBreakdown);
  const top = ranked[0];
  if (!top || top.score <= 0) return "";
  return `focus ${issuerClearTopicShortLabel(top.topicKey)} next: current ${top.current.exact_code}/${top.current.alias_match}/${top.current.still_review} / collect ${top.collect.exact_code}/${top.collect.alias_match}/${top.collect.still_review} / trend review ${formatSignedInteger(top.trend.still_review)}`;
}

function formatIssuerClearTopicFocusReason(
  currentBreakdown?: IssuerClearTopicBreakdown | null,
  collectBreakdown?: IssuerClearTopicBreakdown | null,
  trendBreakdown?: IssuerClearTopicBreakdown | null,
) {
  const top = rankIssuerClearTopics(currentBreakdown, collectBreakdown, trendBreakdown)[0];
  if (!top || top.score <= 0) return "";
  const reasons = [
    top.current.still_review > 0 ? `current review ${top.current.still_review}` : "",
    top.collect.visible > 0 ? `last collect visible ${top.collect.visible}` : "",
    top.unbridgedCurrent > 0 ? `bridge gap ${top.unbridgedCurrent}` : "",
    top.trend.still_review !== 0 ? `trend review ${formatSignedInteger(top.trend.still_review)}` : "",
  ].filter(Boolean);
  if (!reasons.length) return "";
  return `why ${issuerClearTopicShortLabel(top.topicKey)}: ${reasons.join(" / ")}`;
}

function formatIssuerClearTopicCollectImpactLabel(
  currentBreakdown?: IssuerClearTopicBreakdown | null,
  collectBreakdown?: IssuerClearTopicBreakdown | null,
  trendBreakdown?: IssuerClearTopicBreakdown | null,
) {
  const top = rankIssuerClearTopics(currentBreakdown, collectBreakdown, trendBreakdown)[0];
  if (!top || top.score <= 0) return "";
  const hasCollect = top.collect.visible > 0;
  const hasTrend =
    top.trend.visible !== 0 ||
    top.trend.exact_code !== 0 ||
    top.trend.alias_match !== 0 ||
    top.trend.still_review !== 0;
  if (!hasCollect && !hasTrend) return "";
  const parts = [
    hasCollect ? `latest collect ${top.collect.exact_code}/${top.collect.alias_match}/${top.collect.still_review}` : "",
    hasTrend
      ? `trend exact ${formatSignedInteger(top.trend.exact_code)} / alias ${formatSignedInteger(top.trend.alias_match)} / review ${formatSignedInteger(top.trend.still_review)}`
      : "",
  ].filter(Boolean);
  return `collect impact ${issuerClearTopicShortLabel(top.topicKey)}: ${parts.join(" / ")}`;
}

function formatIssuerClearTopicBacklogVsProgressLabel(
  currentBreakdown?: IssuerClearTopicBreakdown | null,
  collectBreakdown?: IssuerClearTopicBreakdown | null,
  trendBreakdown?: IssuerClearTopicBreakdown | null,
) {
  const top = rankIssuerClearTopics(currentBreakdown, collectBreakdown, trendBreakdown)[0];
  if (!top || top.score <= 0) return "";
  const collectPressure = top.collect.still_review;
  const exactGain = Math.max(0, top.trend.exact_code);
  const aliasGain = Math.max(0, top.trend.alias_match);
  const reviewDrop = Math.max(0, -top.trend.still_review);
  if (collectPressure <= 0 && exactGain <= 0 && aliasGain <= 0 && reviewDrop <= 0) return "";
  return `backlog vs progress ${issuerClearTopicShortLabel(top.topicKey)}: collect review ${collectPressure} / exact gain ${exactGain} / alias gain ${aliasGain} / review drop ${reviewDrop}`;
}

function formatIssuerClearTopicStalledLabel(
  currentBreakdown?: IssuerClearTopicBreakdown | null,
  collectBreakdown?: IssuerClearTopicBreakdown | null,
  trendBreakdown?: IssuerClearTopicBreakdown | null,
) {
  const top = rankIssuerClearTopics(currentBreakdown, collectBreakdown, trendBreakdown)[0];
  if (!top || top.score <= 0) return "";
  const collectPressure = top.collect.still_review;
  const exactGain = Math.max(0, top.trend.exact_code);
  const aliasGain = Math.max(0, top.trend.alias_match);
  const reviewDrop = Math.max(0, -top.trend.still_review);
  if (collectPressure <= 0 || exactGain > 0 || aliasGain > 0 || reviewDrop > 0) return "";
  return `stalled ${issuerClearTopicShortLabel(top.topicKey)}: current review ${top.current.still_review} of visible ${top.current.visible} / collect review ${collectPressure} with no exact/alias gain yet`;
}

function formatIssuerClearTopicPromotionPaceLabel(
  currentBreakdown?: IssuerClearTopicBreakdown | null,
  collectBreakdown?: IssuerClearTopicBreakdown | null,
  trendBreakdown?: IssuerClearTopicBreakdown | null,
) {
  const top = rankIssuerClearTopics(currentBreakdown, collectBreakdown, trendBreakdown)[0];
  if (!top || top.score <= 0) return "";
  const currentBridged = top.current.exact_code + top.current.alias_match;
  const collectPromoted = top.collect.exact_code + top.collect.alias_match;
  const trendPromoted = Math.max(0, top.trend.exact_code) + Math.max(0, top.trend.alias_match);
  if (top.current.still_review <= 0 && collectPromoted <= 0 && trendPromoted <= 0) return "";
  return `promotion pace ${issuerClearTopicShortLabel(top.topicKey)}: current bridged ${currentBridged} / review ${top.current.still_review} / latest collect promoted ${collectPromoted} / trend promoted +${trendPromoted}`;
}

function formatIssuerClearTopicOutpacedLabel(
  currentBreakdown?: IssuerClearTopicBreakdown | null,
  collectBreakdown?: IssuerClearTopicBreakdown | null,
  trendBreakdown?: IssuerClearTopicBreakdown | null,
) {
  const top = rankIssuerClearTopics(currentBreakdown, collectBreakdown, trendBreakdown)[0];
  if (!top || top.score <= 0) return "";
  const currentBridged = top.current.exact_code + top.current.alias_match;
  const trendPromoted = Math.max(0, top.trend.exact_code) + Math.max(0, top.trend.alias_match);
  if (top.current.still_review <= currentBridged + trendPromoted) return "";
  return `outpaced ${issuerClearTopicShortLabel(top.topicKey)}: review ${top.current.still_review} > bridged ${currentBridged} + trend gain ${trendPromoted}`;
}

function formatIssuerClearTopicPromotionDeficitLabel(
  currentBreakdown?: IssuerClearTopicBreakdown | null,
  collectBreakdown?: IssuerClearTopicBreakdown | null,
  trendBreakdown?: IssuerClearTopicBreakdown | null,
) {
  const top = rankIssuerClearTopics(currentBreakdown, collectBreakdown, trendBreakdown)[0];
  if (!top || top.score <= 0) return "";
  const currentBridged = top.current.exact_code + top.current.alias_match;
  const collectPromoted = top.collect.exact_code + top.collect.alias_match;
  const trendPromoted = Math.max(0, top.trend.exact_code) + Math.max(0, top.trend.alias_match);
  const deficit = top.current.still_review - (currentBridged + trendPromoted);
  if (deficit <= 0) return "";
  return `promotion deficit ${issuerClearTopicShortLabel(top.topicKey)}: behind by ${deficit} rows / review ${top.current.still_review} vs bridged ${currentBridged} + trend gain ${trendPromoted} / latest collect promoted ${collectPromoted}`;
}

function formatIssuerClearFastPathTopicLabel(
  breakdown?: IssuerClearFastPathPendingTopicBreakdown | null,
) {
  const rows = Object.entries(breakdown || {})
    .filter(([, value]) => value && typeof value.total === "number" && value.total > 0)
    .sort((left, right) => right[1].total - left[1].total || left[0].localeCompare(right[0]))
    .slice(0, 1);
  if (!rows.length) return "";
  const [topicKey, value] = rows[0];
  return `fast-path focus ${issuerClearTopicShortLabel(topicKey)}: exact ${value.exact_code} / alias ${value.alias_match} / pending audit ${value.total}`;
}

function formatIssuerClearFastPathReasonLabel(
  breakdown?: IssuerClearFastPathPendingTopicBreakdown | null,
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

function formatIssuerClearFastPathConversionLabel(
  pendingBreakdown?: IssuerClearFastPathPendingTopicBreakdown | null,
  confirmedBreakdown?: IssuerClearFastPathPendingTopicBreakdown | null,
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

function formatIssuerClearFastPathLiftLabel(
  breakdown?: IssuerClearFastPathPendingTopicBreakdown | null,
  reviewedCount?: number | null,
  visibleCount?: number | null,
) {
  const rows = Object.entries(breakdown || {})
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

function formatIssuerClearFastPathProjectionLabel(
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

function formatIssuerClearFastPathCompletionLabel(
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

function formatIssuerClearFastPathConcentrationLabel(
  breakdown?: IssuerClearFastPathPendingTopicBreakdown | null,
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

function formatIssuerClearFastPathTitleMixLabel(items: ResearchLabRecentItem[]) {
  const titles = items
    .filter((item) => !item.hidden && itemMatchesFastPathPendingAudit(item))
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

function formatIssuerClearFastPathTitleProgressLabel(items: ResearchLabRecentItem[]) {
  const rows = items.reduce<Map<string, { confirmed: number; total: number }>>((acc, item) => {
    if (item.hidden) return acc;
    const isPending = itemMatchesFastPathPendingAudit(item);
    const isConfirmed = itemMatchesFastPathConfirmedAudit(item);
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

function formatIssuerClearFastPathTitleFocusLabel(items: ResearchLabRecentItem[]) {
  const rows = items.reduce<Map<string, { pending: number; confirmed: number; total: number }>>((acc, item) => {
    if (item.hidden) return acc;
    const isPending = itemMatchesFastPathPendingAudit(item);
    const isConfirmed = itemMatchesFastPathConfirmedAudit(item);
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

function formatIssuerClearFastPathTitleLeaderboardLabel(items: ResearchLabRecentItem[]) {
  const rows = items.reduce<Map<string, { pending: number; confirmed: number; total: number }>>((acc, item) => {
    if (item.hidden) return acc;
    const isPending = itemMatchesFastPathPendingAudit(item);
    const isConfirmed = itemMatchesFastPathConfirmedAudit(item);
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

function buildIssuerClearFastPathTitleFamilies(items: ResearchLabRecentItem[]) {
  const rows = items.reduce<Map<string, { pending: number; confirmed: number; total: number }>>((acc, item) => {
    if (item.hidden) return acc;
    const isPending = itemMatchesFastPathPendingAudit(item);
    const isConfirmed = itemMatchesFastPathConfirmedAudit(item);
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

function formatIssuerClearFastPathTitleFamilyLiftLabel(
  family: { pending: number; confirmed: number; remaining: number },
  visibleCount?: number | null,
) {
  if (family.pending <= 0) return "";
  const scopedCoverage =
    (visibleCount ?? 0) > 0 ? ` / up to ${Math.round((family.pending / Math.max(1, visibleCount || 0)) * 100)}% of current scoped rows` : "";
  return `family lift +${family.pending} reviewed / +${family.pending} confirmed if this family confirms${scopedCoverage}`;
}

function formatIssuerClearIntakeGapLabel(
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

function deriveQueueIntakeGuidance(
  issueQueue: Pick<LongTermIssueQueue, "counts" | "items" | "last_collect_summary">,
) {
  const issuerClearVisible = issueQueue.counts?.issuer_clear_visible ?? 0;
  const itemCount = issueQueue.counts?.total ?? issueQueue.items.length;
  const collectedCount = issueQueue.last_collect_summary?.collected_count ?? 0;
  const collectedIssuerClear = issueQueue.last_collect_summary?.issuer_clear_visible_count ?? 0;
  if (issuerClearVisible > 0) {
    return {
      focus: "issuer_clear_visible",
      reason: `Live queue already carries ${issuerClearVisible} issuer-clear official rows, so audit can proceed before another collect.`,
      nextStep: "Audit the visible issuer-clear rows first, then return to bridge promotion.",
    };
  }
  if (collectedCount > 0 && collectedIssuerClear <= 0) {
    return {
      focus: "collect_no_issuer_clear",
      reason: `Latest scoped collect captured ${collectedCount} rows, but none were issuer-clear official rows yet.`,
      nextStep: "Tighten code scope or official-source targeting, then rerun scoped collect.",
    };
  }
  if (collectedIssuerClear > 0) {
    return {
      focus: "collect_has_issuer_clear_window_empty",
      reason: `Latest scoped collect found ${collectedIssuerClear} issuer-clear official rows, but none are visible in the current audit window.`,
      nextStep: "Check queue filters, promoted evidence state, or current audit window coverage.",
    };
  }
  if (itemCount > 0) {
    return {
      focus: "queue_present_collect_missing",
      reason: `Live raw queue has ${itemCount} rows, but no scoped issuer-clear collect snapshot is visible yet.`,
      nextStep: "Capture a fresh scoped collect on codes before judging issuer-clear bridge progress.",
    };
  }
  return {
    focus: "queue_empty_collect_missing",
    reason: "No live raw queue rows or scoped issuer-clear collect snapshot are visible yet.",
    nextStep: "Run a scoped collect on explicit codes or let weekly sync seed KIND/OpenDART intake first.",
  };
}

function formatOfficialSourceReadinessStatusLabel(status?: string | null) {
  const normalized = String(status || "").trim();
  if (!normalized) return "--";
  return normalized.replace(/_/g, " ");
}

function formatOfficialIntakeFocusLabel(value?: string | null) {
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

function buildOfficialSourceReadinessRows(sourceReadiness?: OfficialSourceReadiness | null) {
  return Object.entries(sourceReadiness || {})
    .map(([key, value]) => ({
      key,
      sourceName: String(value?.source_name || key).trim() || key,
      topicKey: String(value?.topic_key || "").trim(),
      enabled: Boolean(value?.enabled),
      status: String(value?.status || "").trim(),
      message: String(value?.message || "").trim(),
    }))
    .sort((left, right) => {
      const leftRank = left.enabled && left.status === "ready" ? 1 : 0;
      const rightRank = right.enabled && right.status === "ready" ? 1 : 0;
      return leftRank - rightRank || left.sourceName.localeCompare(right.sourceName);
    });
}

function deriveOfficialFilingSourceRow(
  rows: Array<{ key: string; sourceName: string; topicKey: string; enabled: boolean; status: string; message: string }>,
) {
  return rows.find((row) => row.topicKey === "issuer_filing_official" || row.key.includes("opendart") || /opendart/i.test(row.sourceName)) || null;
}

function formatOfficialFilingBlockerLabel(
  actionSummary?: ResearchLabSummary["mapping_audit_action_summary"] | null,
  filingRow?: { sourceName: string; status: string } | null,
) {
  if (actionSummary?.intake_focus === "issuer_filing_source_unavailable") {
    if (filingRow?.status) {
      return `${filingRow.sourceName} filing blocked: ${formatOfficialSourceReadinessStatusLabel(filingRow.status)}`;
    }
    return "OpenDART filing intake is blocked";
  }
  if (filingRow?.status === "ready") {
    return `${filingRow.sourceName} filing source ready`;
  }
  return "No filing-source blocker is visible yet";
}

function formatOfficialNextWorkbenchLabel(
  actionSummary?: ResearchLabSummary["mapping_audit_action_summary"] | null,
) {
  if (actionSummary?.intake_focus === "issuer_filing_source_unavailable") {
    return "Next workbench: seed issuer_filing_official intake, not more notice review";
  }
  if (actionSummary?.current_focus === "fast_path_audit_first") {
    return "Next workbench: fast-path issuer-clear audit";
  }
  if (actionSummary?.current_focus === "issuer_clear_scope_complete") {
    return "Next workbench: move past notice lane or seed filing intake";
  }
  return "Next workbench: follow the current issuer-clear focus";
}

function formatOfficialLaneStatusLabel(status?: string | null) {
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

type OfficialLaneStatusRow = {
  topic_key: string;
  topic_label: string;
  status: string;
  visible_count: number;
  confirmed_count: number;
  next_step?: string | null;
};

function formatOfficialLaneStatusSummary(
  lanes?: OfficialLaneStatusRow[] | null,
) {
  if (!Array.isArray(lanes) || !lanes.length) return "";
  return lanes
    .slice(0, 2)
    .map((lane) => `${lane.topic_label || lane.topic_key} ${formatOfficialLaneStatusLabel(lane.status)} ${lane.confirmed_count}/${lane.visible_count || 0}`)
    .join(" / ");
}

function formatOfficialLaneNextStepSummary(
  lanes?: OfficialLaneStatusRow[] | null,
) {
  if (!Array.isArray(lanes) || !lanes.length) return "";
  const blockedLane = lanes.find((lane) => lane.status === "source_blocked");
  if (blockedLane?.next_step) return `${blockedLane.topic_label || blockedLane.topic_key}: ${blockedLane.next_step}`;
  const pendingLane = lanes.find((lane) => lane.status === "audit_pending");
  if (pendingLane?.next_step) return `${pendingLane.topic_label || pendingLane.topic_key}: ${pendingLane.next_step}`;
  return lanes[0]?.next_step || "";
}

function formatOfficialExternalGateStatusLabel(status?: string | null) {
  switch (String(status || "").trim()) {
    case "missing":
      return "missing";
    case "ready":
      return "ready";
    default:
      return String(status || "").trim().replace(/_/g, " ") || "--";
  }
}

function formatOfficialWorkbenchScopeLabel(value?: string | null) {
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

function formatSavedRawQueueRepairStatusLabel(
  status?: ResearchLabSummary["saved_raw_queue_repair_status"] | LongTermIssueQueue["saved_raw_queue_repair_status"] | null,
) {
  if (!status) {
    return "--";
  }
  return `${status.label} / rows ${status.repair_needed_count} / runtime repaired ${status.runtime_repaired_count}`;
}

function formatSavedRawQueueRepairReason(
  status?: ResearchLabSummary["saved_raw_queue_repair_status"] | LongTermIssueQueue["saved_raw_queue_repair_status"] | null,
) {
  if (!status) {
    return "No saved raw queue repair status is visible yet.";
  }
  return `${status.reason} ${status.next_step}`.trim();
}

function formatSavedEvidenceRepairStatusLabel(
  status?: ResearchLabSummary["saved_evidence_repair_status"] | null,
) {
  if (!status) {
    return "--";
  }
  return `${status.label} / rows ${status.repair_needed_count} / runtime repaired ${status.runtime_repaired_count}`;
}

function formatSavedEvidenceRepairReason(
  status?: ResearchLabSummary["saved_evidence_repair_status"] | null,
) {
  if (!status) {
    return "No saved official evidence repair status is visible yet.";
  }
  return `${status.reason} ${status.next_step}`.trim();
}

function deriveResearchLabFastPathTopicKey(
  item: Pick<
    ResearchLabRecentItem,
    "news_topic_id" | "bridge_taxonomy_target" | "bridge_seed_target" | "source_name" | "source_url" | "title" | "published_at" | "affected_codes" | "bridge_audit_scope"
  >,
) {
  const topicKey = String(item.news_topic_id || "").trim();
  if (topicKey) return topicKey;
  const fallback = deriveOfficialBridgeContract({
    item_id: "topic-fallback",
    item_kind: "issue",
    title: item.title,
    source_name: item.source_name || null,
    source_url: item.source_url || "",
    source_tier: "official",
    published_at: item.published_at || null,
    classification: "queued",
    watch_only: true,
    bridge_seed_target: item.bridge_seed_target || null,
    bridge_audit_scope: item.bridge_audit_scope || null,
    bridge_taxonomy_target: item.bridge_taxonomy_target || null,
    affected_codes: item.affected_codes || [],
  });
  const taxonomyTarget = String(
    item.bridge_taxonomy_target || fallback?.taxonomyTarget || item.bridge_seed_target || fallback?.seedTarget || "",
  )
    .trim()
    .toLowerCase();
  if (taxonomyTarget.includes("filing")) return "issuer_filing_official";
  if (taxonomyTarget.includes("issuer notice")) return "issuer_notice_official";
  if (taxonomyTarget.includes("market breadth")) return "market_breadth_official";
  return "unknown_topic";
}

function buildResearchLabFastPathTopicBreakdown(
  items: ResearchLabRecentItem[],
  matcher: (item: ResearchLabRecentItem) => boolean,
) {
  return items.reduce<IssuerClearFastPathPendingTopicBreakdown>((acc, item) => {
    if (item.hidden || !matcher(item)) return acc;
    const topicKey = deriveResearchLabFastPathTopicKey(item);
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

function countFastPathAuditRows(
  items: ResearchLabRecentItem[],
  matcher: (item: ResearchLabRecentItem) => boolean,
) {
  return items.reduce((count, item) => (item.hidden || !matcher(item) ? count : count + 1), 0);
}

function deriveEffectiveQueueActionSummary(
  issueQueue: Pick<LongTermIssueQueue, "items" | "counts" | "mapping_audit" | "mapping_audit_action_summary">,
  queueItems?: ResearchLabRecentItem[],
  summaryActionSummary?: ResearchLabSummary["mapping_audit_action_summary"] | null,
) {
  const actionSummary = issueQueue.mapping_audit_action_summary || summaryActionSummary || null;
  if (actionSummary?.current_focus === "issuer_clear_scope_complete") {
    return actionSummary;
  }
  if (actionSummary?.current_focus === "fast_path_audit_first" && actionSummary.fast_path_audit_focus) {
    return actionSummary;
  }
  const normalizedQueueItems = queueItems || (issueQueue.items || []).map(issueQueueItemToResearchItem);
  const confirmedFastPathCount = countFastPathAuditRows(normalizedQueueItems, itemMatchesFastPathConfirmedAudit);
  const visibleIssuerClearCount = issueQueue.mapping_audit?.issuer_clear_visible_count ?? issueQueue.counts?.issuer_clear_visible ?? 0;
  const breakdown = buildResearchLabFastPathTopicBreakdown(normalizedQueueItems, itemMatchesFastPathPendingAudit);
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
    formatIssuerClearFastPathReasonLabel(
      breakdown,
      issueQueue.mapping_audit?.reviewed_count ?? null,
      issueQueue.mapping_audit?.reviewed_coverage_rate ?? null,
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

function sourceTierLabel(value?: string) {
  switch (value) {
    case "official":
      return "공식";
    case "government":
      return "정부";
    case "exchange":
      return "거래소";
    case "disclosure":
      return "공시";
    case "semi_official":
      return "준공식";
    case "major_news":
      return "주요 뉴스";
    default:
      return value || "기타";
  }
}

function classificationLabel(value?: string) {
  switch (value) {
    case "score_input_ready":
      return "점수 입력 가능";
    case "official_but_not_ready":
      return "공식 근거, 보강 필요";
    case "watch_only":
      return "관찰 전용";
    case "queued":
      return "대기 중";
    case "pending":
      return "검토 전";
    case "ai_draft":
      return "AI draft";
    case "operator_review":
      return "검토 완료";
    case "promoted":
      return "승격 완료";
    default:
      return value || "--";
  }
}

function mappingMethodLabel(value?: string | null) {
  switch (value) {
    case "exact_code":
      return "exact code";
    case "alias_match":
      return "alias match";
    case "sub_industry_bridge":
      return "sub-industry bridge";
    case "industry_bridge":
      return "industry bridge";
    case "theme_bridge":
      return "theme bridge";
    case "sector_bridge":
      return "sector bridge";
    case "weak_signal":
      return "weak signal";
    default:
      return value || "--";
  }
}

function taxonomyResolutionMethodLabel(value?: string | null) {
  switch (value) {
    case "raw_group_key":
      return "raw group";
    case "name_code_heuristic":
      return "name/code heuristic";
    case "kind_corp_bridge":
      return "KIND bridge";
    case "kind_industry_keyword_bridge":
      return "KIND keyword bridge";
    case "industry_keyword_bridge":
      return "industry keyword bridge";
    case "manual_code_override":
      return "manual code override";
    case "unresolved":
      return "unresolved";
    default:
      return value || "--";
  }
}

function dailyCacheReasonLabel(value?: string | null) {
  switch (value) {
    case "daily_cache_missing":
      return "cache missing";
    case "insufficient_12m_history":
      return "insufficient 12m history";
    case "daily_cache_unreadable":
      return "cache unreadable";
    case "daily_cache_close_missing":
      return "close column missing";
    case "daily_cache_empty":
      return "empty cache";
    case "daily_cache_not_dataframe":
      return "invalid cache shape";
    case "daily_cache_dir_not_configured":
      return "cache dir not configured";
    default:
      return value || "--";
  }
}

function lanePaceStatusLabel(value?: string | null) {
  switch (value) {
    case "covered":
      return "Covered";
    case "active":
      return "Active";
    case "warming":
      return "Warming";
    case "stalled":
      return "Stalled";
    default:
      return value || "--";
  }
}

function lanePaceStatusTone(value?: string | null) {
  switch (value) {
    case "covered":
      return "positive";
    case "active":
      return "info";
    case "warming":
      return "warning";
    case "stalled":
      return "danger";
    default:
      return "muted";
  }
}

function laneDeltaStatusLabel(value?: string | null) {
  switch (value) {
    case "reduced":
      return "Reduced";
    case "flat":
      return "Flat";
    case "grew":
      return "Grew";
    case "unknown":
      return "No baseline";
    default:
      return value || "--";
  }
}

function laneDeltaStatusTone(value?: string | null) {
  switch (value) {
    case "reduced":
      return "positive";
    case "flat":
      return "muted";
    case "grew":
      return "danger";
    case "unknown":
      return "warning";
    default:
      return "muted";
  }
}

function formatSignedInteger(value?: number | null) {
  if (typeof value !== "number") return "--";
  return `${value >= 0 ? "+" : ""}${value}`;
}

function laneDeltaDetailLabel(row?: {
  lane_count_delta_since_last_export?: number | null;
  remaining_after_batch_delta_since_last_export?: number | null;
  actual_lane_reduction_pct?: number | null;
}) {
  if (!row || typeof row.lane_count_delta_since_last_export !== "number") {
    return "No last export snapshot for this lane yet.";
  }
  const laneDelta = row.lane_count_delta_since_last_export;
  const remainDelta = typeof row.remaining_after_batch_delta_since_last_export === "number" ? row.remaining_after_batch_delta_since_last_export : null;
  const baseLabel =
    laneDelta < 0
      ? `actual delta -${Math.abs(laneDelta)} names`
      : laneDelta > 0
        ? `actual delta +${laneDelta} names`
        : "actual delta 0 names";
  const pctLabel = laneDelta < 0 && typeof row.actual_lane_reduction_pct === "number" ? ` (${Math.round(row.actual_lane_reduction_pct)}% reduced)` : "";
  const remainLabel = remainDelta !== null ? ` / remain ${formatSignedInteger(remainDelta)}` : "";
  return `${baseLabel}${pctLabel}${remainLabel}`;
}

function laneAuditTone(reviewedCount: number, auditedMatchRate: number | null) {
  if (reviewedCount <= 0 || auditedMatchRate === null) return "muted";
  if (auditedMatchRate >= 0.9) return "positive";
  if (auditedMatchRate >= 0.75) return "warning";
  return "danger";
}

function lanePriorityActionLabel({
  reviewedCount,
  auditedMatchRate,
  paceStatus,
}: {
  reviewedCount: number;
  auditedMatchRate: number | null;
  paceStatus?: string | null;
}) {
  if (reviewedCount <= 0 || auditedMatchRate === null) return "Review first";
  if (auditedMatchRate < 0.9) return "Raise match";
  if (paceStatus === "stalled") return "Kick export";
  if (paceStatus === "warming") return "Keep warming";
  if (paceStatus === "active") return "Keep active";
  if (paceStatus === "covered") return "Monitor";
  return "Monitor";
}

function lanePriorityReasonLabel({
  reviewedCount,
  auditedMatchRate,
  paceStatus,
  estimatedWindowsToClearGap,
}: {
  reviewedCount: number;
  auditedMatchRate: number | null;
  paceStatus?: string | null;
  estimatedWindowsToClearGap?: number | null;
}) {
  if (reviewedCount <= 0 || auditedMatchRate === null) return "No reviewed mapping evidence yet.";
  if (auditedMatchRate < 0.9) return "Below the 90% audited-match target.";
  if (paceStatus === "stalled") return "Gap remains but recent exports did not move this lane.";
  if (paceStatus === "warming") {
    return typeof estimatedWindowsToClearGap === "number"
      ? `Lane is moving slowly and still needs about ${estimatedWindowsToClearGap} similar windows.`
      : "Lane is moving slowly and still needs more export coverage.";
  }
  if (paceStatus === "active") return "Lane is moving, but still needs follow-through to clear the visible gap.";
  if (paceStatus === "covered") return "Current tracked window already covers the visible lane gap.";
  return "Monitor the next mapping and export window.";
}

function lanePriorityReasonBucket({
  reviewedCount,
  auditedMatchRate,
  paceStatus,
}: {
  reviewedCount: number;
  auditedMatchRate: number | null;
  paceStatus?: string | null;
}) {
  if (reviewedCount <= 0 || auditedMatchRate === null) return "missing_review";
  if (auditedMatchRate < 0.9) return "below_target";
  if (paceStatus === "stalled") return "stalled_gap";
  if (paceStatus === "warming") return "slow_progress";
  return "monitor";
}

function lanePriorityReasonBucketLabel(value: string) {
  switch (value) {
    case "missing_review":
      return "Need reviewed evidence";
    case "below_target":
      return "Below 90% match";
    case "stalled_gap":
      return "Gap not moving";
    case "slow_progress":
      return "Slow progress";
    default:
      return "Monitor";
  }
}

function lanePacePriorityRank(value?: string | null) {
  switch (value) {
    case "stalled":
      return 0;
    case "warming":
      return 1;
    case "active":
      return 2;
    case "covered":
      return 3;
    default:
      return 4;
  }
}

function collectorModeLabel(value?: string | null) {
  switch (value) {
    case "rule_based":
      return "rule-based collect";
    default:
      return value || "--";
  }
}

function classifierModeLabel(value?: string | null) {
  switch (value) {
    case "heuristic":
      return "heuristic classify";
    case "openai_compatible":
      return "LLM draft classify";
    default:
      return value || "--";
  }
}

function pipelineFitLabel(value?: string | null) {
  switch (value) {
    case "trusted":
      return "trusted";
    case "under_review":
      return "under review";
    case "taxonomy_heavy":
      return "taxonomy heavy";
    case "needs_review":
      return "needs review";
    case "watch":
      return "watch";
    default:
      return value || "--";
  }
}

function pipelineFitTone(value?: string | null) {
  switch (value) {
    case "trusted":
      return "positive";
    case "taxonomy_heavy":
      return "warning";
    case "needs_review":
      return "danger";
    case "under_review":
      return "info";
    default:
      return "muted";
  }
}

function mappingAuditLabel(value?: string | null) {
  switch (value) {
    case "confirmed_match":
      return "매핑 맞음";
    case "rejected_match":
      return "매핑 오류";
    case "needs_taxonomy_update":
      return "분류 보강";
    default:
      return "미감사";
  }
}

function mappingSuggestionTypeLabel(value?: string | null) {
  switch (value) {
    case "entity_alias_update":
      return "entity alias";
    case "news_topic_alias_update":
      return "news-topic alias";
    case "industry_override_update":
      return "industry override";
    case "manual_mapping_review":
      return "manual review";
    default:
      return value || "--";
  }
}

function mappingFocusLabel(value?: string | null) {
  switch (value) {
    case "issuer_clear_scope_complete":
      return "Issuer-clear scope complete";
    case "fast_path_audit_first":
      return "Fast-path audit first";
    case "review_queue_first":
      return "Review queue first";
    case "raise_match_rate":
      return "Raise match rate";
    case "reduce_taxonomy_backlog":
      return "Reduce taxonomy backlog";
    case "grow_ready_now":
      return "Grow ready-now names";
    case "maintain_and_monitor":
      return "Maintain and monitor";
    default:
      return value || "Focus";
  }
}

function mappingFocusTone(value?: string | null): "positive" | "warning" | "danger" | "muted" | "info" {
  switch (value) {
    case "issuer_clear_scope_complete":
      return "positive";
    case "fast_path_audit_first":
      return "positive";
    case "review_queue_first":
      return "warning";
    case "raise_match_rate":
      return "warning";
    case "reduce_taxonomy_backlog":
      return "info";
    case "grow_ready_now":
      return "positive";
    case "maintain_and_monitor":
      return "muted";
    default:
      return "info";
  }
}

function phase1500BatchLabel(value?: string | null) {
  switch (value) {
    case "ready_now":
      return "Promote ready-now batch";
    case "taxonomy_review":
      return "Run taxonomy-review batch";
    case "daily_cache_prep":
      return "Run daily-cache batch";
    case "monitor":
      return "Monitor only";
    default:
      return value || "Phase-1 next move";
  }
}

function workloopStatusLabel(value?: string | null) {
  switch (value) {
    case "review_first":
      return "Review first";
    case "same_track":
      return "Same track";
    case "parallel_tracks":
      return "Parallel tracks";
    case "focus_only":
      return "Focus only";
    case "monitor":
      return "Monitor";
    default:
      return value || "Workloop";
  }
}

function workloopStatusTone(value?: string | null): "positive" | "warning" | "danger" | "muted" | "info" {
  switch (value) {
    case "review_first":
      return "warning";
    case "same_track":
      return "positive";
    case "parallel_tracks":
      return "info";
    case "focus_only":
      return "warning";
    case "monitor":
      return "muted";
    default:
      return "info";
  }
}

function workloopMetricLabel(value?: string | null) {
  switch (value) {
    case "reviewed_coverage_rate":
      return "Reviewed coverage";
    case "audited_match_rate":
      return "Audited match";
    case "blocked_taxonomy_count":
      return "Taxonomy blockers";
    case "ready_now_count":
      return "Ready-now count";
    default:
      return value || "Primary metric";
  }
}

function formatWorkloopEffect(metric?: string | null, value?: number | null) {
  if (typeof value !== "number") return "--";
  if (metric === "audited_match_rate" || metric === "reviewed_coverage_rate") {
    return `${value >= 0 ? "+" : ""}${Math.round(value * 100)}%`;
  }
  return `${value >= 0 ? "+" : ""}${Math.round(value)}`;
}

function projectionStatusLabel(value?: string | null) {
  switch (value) {
    case "met":
      return "Target met";
    case "cleared":
      return "Cleared";
    case "covered":
      return "Gap covered";
    case "on_track":
      return "On track";
    case "slow":
      return "Slow";
    case "stalled":
      return "Stalled";
    case "regressing":
      return "Regressing";
    case "insufficient_history":
      return "Need more history";
    default:
      return value || "--";
  }
}

function projectionStatusTone(value?: string | null): "positive" | "warning" | "danger" | "muted" | "info" {
  switch (value) {
    case "met":
    case "cleared":
    case "covered":
    case "on_track":
      return "positive";
    case "slow":
      return "warning";
    case "regressing":
      return "danger";
    case "stalled":
      return "warning";
    case "insufficient_history":
      return "muted";
    default:
      return "info";
  }
}

function formatCheckpointEstimate(value?: number | null) {
  if (typeof value !== "number") return "--";
  return value === 0 ? "now" : `${value} checkpoints`;
}

function weeklyStatusTone(value?: string | null): "positive" | "warning" | "danger" | "muted" | "info" {
  switch (value) {
    case "improving":
      return "positive";
    case "mixed":
      return "warning";
    case "worsening":
      return "danger";
    case "flat":
      return "muted";
    default:
      return "info";
  }
}

function weeklyStatusLabel(value?: string | null) {
  switch (value) {
    case "improving":
      return "Improving";
    case "mixed":
      return "Mixed";
    case "worsening":
      return "Worsening";
    case "flat":
      return "Flat";
    default:
      return value || "--";
  }
}

function weeklyMixStatusLabel(value?: string | null) {
  switch (value) {
    case "suggestion_and_batch":
      return "Suggestion + batch";
    case "suggestion_only":
      return "Suggestion only";
    case "batch_only":
      return "Batch only";
    case "insufficient_history":
      return "Need more history";
    default:
      return value || "--";
  }
}

function weeklyMixStatusTone(value?: string | null): "positive" | "warning" | "danger" | "muted" | "info" {
  switch (value) {
    case "suggestion_and_batch":
      return "positive";
    case "suggestion_only":
    case "batch_only":
      return "info";
    case "insufficient_history":
      return "muted";
    default:
      return "warning";
  }
}

function playbookStatusLabel(value?: string | null) {
  switch (value) {
    case "combo_ready":
      return "Combo ready";
    case "suggestion_first":
      return "Suggestion first";
    case "batch_first":
      return "Batch first";
    case "monitor_only":
      return "Monitor only";
    default:
      return value || "--";
  }
}

function playbookStatusTone(value?: string | null): "positive" | "warning" | "danger" | "muted" | "info" {
  switch (value) {
    case "combo_ready":
      return "positive";
    case "suggestion_first":
    case "batch_first":
      return "warning";
    case "monitor_only":
      return "muted";
    default:
      return "info";
  }
}

function playbookCalibrationStatusLabel(value?: string | null) {
  switch (value) {
    case "aligned":
      return "Aligned";
    case "ahead":
      return "Ahead";
    case "slow":
      return "Slow";
    case "missed":
      return "Missed";
    case "insufficient_history":
      return "Need more history";
    default:
      return value || "--";
  }
}

function playbookCalibrationStatusTone(value?: string | null): "positive" | "warning" | "danger" | "muted" | "info" {
  switch (value) {
    case "aligned":
      return "positive";
    case "ahead":
      return "info";
    case "slow":
      return "warning";
    case "missed":
      return "danger";
    case "insufficient_history":
      return "muted";
    default:
      return "info";
  }
}

function pipelineComboSelectionLabel(value?: string | null) {
  switch (value) {
    case "focus_priority":
      return "Focus priority";
    case "calibration_override":
      return "Calibration override";
    case "calibration_fallback":
      return "Calibration fallback";
    default:
      return value || "--";
  }
}

function pipelineComboSelectionTone(value?: string | null): "positive" | "warning" | "danger" | "muted" | "info" {
  switch (value) {
    case "focus_priority":
      return "info";
    case "calibration_override":
      return "positive";
    case "calibration_fallback":
      return "warning";
    default:
      return "muted";
  }
}

function moduleTone(status?: string): "positive" | "warning" | "danger" | "muted" | "info" {
  switch (status) {
    case "ready":
      return "positive";
    case "defer":
      return "warning";
    case "blocked":
      return "danger";
    default:
      return "muted";
  }
}

function itemTone(item: Pick<ResearchLabRecentItem, "review_required" | "watch_only" | "item_kind" | "promoted_at">): "positive" | "warning" | "danger" | "muted" | "info" {
  if (item.promoted_at || item.item_kind === "evidence") return "positive";
  if (item.review_required) return "warning";
  if (item.watch_only) return "info";
  return "muted";
}

function mappingTone(value?: number | null): "positive" | "warning" | "danger" | "muted" | "info" {
  if (typeof value !== "number") return "muted";
  if (value >= 0.85) return "positive";
  if (value >= 0.65) return "warning";
  return "danger";
}

function mappingAuditTone(value?: string | null): "positive" | "warning" | "danger" | "muted" | "info" {
  switch (value) {
    case "confirmed_match":
      return "positive";
    case "rejected_match":
      return "danger";
    case "needs_taxonomy_update":
      return "warning";
    default:
      return "muted";
  }
}

function boolTone(value: boolean): "positive" | "muted" {
  return value ? "positive" : "muted";
}

function itemKey(item: ResearchLabRecentItem) {
  return `${item.item_kind}:${item.item_id}:${item.code || ""}`;
}

function safeArray(values?: string[]) {
  return (values || []).filter(Boolean);
}

function renderLinkTargets(item: ResearchLabRecentItem) {
  const codes = safeArray(item.affected_codes);
  const subIndustries = safeArray(item.affected_sub_industries);
  const industries = safeArray(item.affected_industries);
  return [
    codes.length ? `codes ${codes.slice(0, 3).join(", ")}` : "",
    subIndustries.length ? `sub ${subIndustries.slice(0, 2).join(", ")}` : "",
    industries.length ? `industry ${industries.slice(0, 2).join(", ")}` : "",
  ]
    .filter(Boolean)
    .join(" / ");
}

function renderIssuerContext(item: ResearchLabRecentItem) {
  const corpName = String(item.corp_name || "").trim();
  const title = String(item.title || "").trim();
  const companyAliases = safeArray(item.matched_company_aliases);
  const codes = safeArray(item.affected_codes);
  const parts = [
    corpName && !title.includes(corpName) ? `issuer ${corpName}` : "",
    !corpName && companyAliases.length ? `issuer ${companyAliases.slice(0, 2).join(", ")}` : "",
    codes.length ? `codes ${codes.slice(0, 2).join(", ")}` : "",
  ];
  return parts.filter(Boolean).join(" / ");
}

function renderClaimContext(item: Pick<ResearchLabRecentItem, "claim" | "title">) {
  const claim = String(item.claim || "").trim();
  const title = String(item.title || "").trim();
  if (!claim || claim === title) return "";
  return claim;
}

function renderBridgeContext(item: ResearchLabRecentItem) {
  const aliases = safeArray(item.matched_aliases);
  const bridgePath = safeArray(item.bridge_path);
  const companyAliases = safeArray(item.matched_company_aliases);
  const fallback = deriveOfficialBridgeContract(item);
  const bridgeSeedTarget = String(item.bridge_seed_target || fallback?.seedTarget || "").trim();
  const bridgeSeedFollowup = String(item.bridge_seed_followup || fallback?.seedFollowup || "").trim();
  const bridgeNextAction = String(item.bridge_upgrade_next_action || fallback?.nextAction || "").trim();
  const bridgeTaxonomyTarget = String(item.bridge_taxonomy_target || fallback?.taxonomyTarget || "").trim();
  const bridgeCodeRule = String(item.bridge_code_rule || fallback?.codeRule || "").trim();
  const bridgeTopic = String(item.news_topic_name || item.news_topic_id || fallback?.newsTopic || "").trim();
  const bridgeAuditScope = String(item.bridge_audit_scope || fallback?.auditScope || "").trim();
  const bridgeScopePriority = String(item.bridge_scope_priority || fallback?.scopePriority || "").trim();
  return [
    bridgeTopic ? `topic ${bridgeTopic}` : "",
    aliases.length ? `aliases ${aliases.slice(0, 2).join(", ")}` : "",
    companyAliases.length ? `issuer ${companyAliases.slice(0, 2).join(", ")}` : "",
    item.entity_match_method ? `entity ${item.entity_match_method}` : "",
    bridgePath.length ? `path ${bridgePath.join(" -> ")}` : "",
    bridgeAuditScope ? `scope ${bridgeAuditScope}` : "",
    bridgeScopePriority ? `fit ${bridgeScopePriority}` : "",
    bridgeTaxonomyTarget ? `taxonomy ${bridgeTaxonomyTarget}` : "",
    bridgeCodeRule ? `code-rule ${bridgeCodeRule}` : "",
    bridgeNextAction ? `next ${bridgeNextAction}` : "",
    bridgeSeedTarget ? `seed ${bridgeSeedTarget}` : "",
    bridgeSeedFollowup ? `follow-up ${bridgeSeedFollowup}` : "",
  ]
    .filter(Boolean)
    .join(" / ");
}

function renderMappingProvenanceContext(item: ResearchLabRecentItem) {
  const companyAliases = safeArray(item.matched_company_aliases);
  return [
    item.mapping_method ? `match ${item.mapping_method}` : "",
    item.entity_match_method ? `entity ${item.entity_match_method}` : "",
    companyAliases.length ? `issuer aliases ${companyAliases.slice(0, 2).join(", ")}` : "",
  ]
    .filter(Boolean)
    .join(" / ");
}

function renderPipelineContext(item: ResearchLabRecentItem) {
  const rationale = String(item.classification_rationale || "").trim();
  return [
    item.collector_mode ? `collect ${collectorModeLabel(item.collector_mode)}` : "",
    item.collected_at ? `at ${formatDateTime(item.collected_at)}` : "",
    item.classifier_mode ? `classify ${classifierModeLabel(item.classifier_mode)}` : "",
    item.classified_at ? `at ${formatDateTime(item.classified_at)}` : "",
    rationale ? `why ${rationale.slice(0, 96)}` : "",
  ]
    .filter(Boolean)
    .join(" / ");
}

function normalizedResearchValue(value?: string | null) {
  return String(value || "").trim().toLowerCase();
}

function deriveOfficialBridgeContract(item: ResearchLabRecentItem) {
  const sourceName = normalizedResearchValue(item.source_name);
  const sourceUrl = normalizedResearchValue(item.source_url);
  if (sourceName.includes("data.krx") || sourceUrl.includes("data.krx")) {
    return {
      newsTopicId: "market_breadth_official",
      newsTopic: "Market breadth / trading value",
      template: "exchange bridge",
      nextAction: "news-topic alias first",
      seedTarget: "seed market-breadth topic + exchange taxonomy",
      seedFollowup: "attach code only after company-level follow-on evidence",
      auditScope: "market-wide official context",
      scopePriority: "outside initial 90% target",
      taxonomyTarget: "exchange > market breadth",
      codeRule: "wait for issuer-linked follow-on evidence before attaching a stock code",
    };
  }
  if (sourceName.includes("kind") || sourceUrl.includes("kind.krx")) {
    return {
      newsTopicId: "issuer_notice_official",
      newsTopic: "Issuer notice / exchange disclosure",
      template: "exchange bridge",
      nextAction: "news-topic alias first",
      seedTarget: "seed issuer-notice topic + disclosure taxonomy",
      seedFollowup: "attach issuer code from the single-company exchange notice",
      auditScope: "issuer-clear official update",
      scopePriority: "inside initial 90% target",
      taxonomyTarget: "disclosure > issuer notice",
      codeRule: "single-company exchange notice should attach the issuer code",
    };
  }
  if (sourceName.includes("opendart") || sourceUrl.includes("opendart")) {
    return {
      newsTopicId: "issuer_filing_official",
      newsTopic: "Issuer filing / disclosure",
      template: "disclosure bridge",
      nextAction: "news-topic alias first",
      seedTarget: "seed filing topic + disclosure taxonomy",
      seedFollowup: "attach issuer code from the filing company",
      auditScope: "issuer-clear official update",
      scopePriority: "inside initial 90% target",
      taxonomyTarget: "disclosure > filing",
      codeRule: "filing company should attach the issuer code",
    };
  }
  return null;
}

function bridgeUpgradeTopicKey(item: ResearchLabRecentItem) {
  return String(item.news_topic_id || deriveOfficialBridgeContract(item)?.newsTopicId || "").trim();
}

function bridgeUpgradeTopicLabel(item: ResearchLabRecentItem) {
  return String(item.news_topic_name || deriveOfficialBridgeContract(item)?.newsTopic || bridgeUpgradeTopicKey(item) || "--").trim() || "--";
}

function usesLegacyOfficialBridgeFallback(item: ResearchLabRecentItem) {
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

function itemHasIssuerClearOfficialScope(item: ResearchLabRecentItem) {
  return String(item.bridge_audit_scope || deriveOfficialBridgeContract(item)?.auditScope || "").trim() === "issuer-clear official update";
}

function itemIsGenericOfficialDirectoryContext(
  item: Pick<ResearchLabRecentItem, "title" | "source_name" | "source_url" | "published_at" | "affected_codes">,
) {
  if (!deriveOfficialBridgeContract(item as ResearchLabRecentItem)) return false;
  if (String(item.published_at || "").trim()) return false;
  if (safeArray(item.affected_codes).some((code) => String(code || "").trim())) return false;
  const normalizedTitle = normalizedResearchValue(item.title);
  return (
    normalizedTitle.includes("공식 채널입니다") ||
    normalizedTitle.includes("공식 출처입니다") ||
    normalizedTitle.includes("메타데이터와 원문 문서를 제공합니다")
  );
}

function researchArrayHasValue(values: string[] | undefined, target?: string | null) {
  const normalizedTarget = normalizedResearchValue(target);
  if (!normalizedTarget) return false;
  return safeArray(values).some((value) => normalizedResearchValue(value) === normalizedTarget);
}

function itemHasDirectBridgeContext(item: ResearchLabRecentItem) {
  if (String(item.code || "").trim()) return true;
  if (safeArray(item.affected_codes).some((code) => String(code || "").trim())) return true;
  if (safeArray(item.affected_sub_industries).some((value) => normalizedResearchValue(value))) return true;
  if (safeArray(item.affected_industries).some((value) => normalizedResearchValue(value))) return true;
  if (normalizedResearchValue(item.affected_sector)) return true;
  if (normalizedResearchValue(item.news_topic_name) || normalizedResearchValue(item.news_topic_id)) return true;
  if (normalizedResearchValue(item.theme_name) || normalizedResearchValue(item.theme_id)) return true;
  return false;
}

function itemIsOfficialResearchContext(item: ResearchLabRecentItem) {
  const tier = normalizedResearchValue(item.source_tier);
  return tier === "official" ||
    tier === "government" ||
    tier === "exchange" ||
    tier === "disclosure" ||
    tier === "semi_official";
}

function formatSourceTierMix(items: ResearchLabRecentItem[]) {
  const counts = new Map<string, number>();
  items.forEach((item) => {
    const tier = normalizedResearchValue(item.source_tier) || "other";
    counts.set(tier, (counts.get(tier) || 0) + 1);
  });
  return Array.from(counts.entries())
    .sort((left, right) => right[1] - left[1] || left[0].localeCompare(right[0]))
    .map(([tier, count]) => `${sourceTierLabel(tier) || tier} ${count}`)
    .join(" / ");
}

function bridgeUpgradeTemplateLabel(item: ResearchLabRecentItem) {
  const fallback = deriveOfficialBridgeContract(item);
  const seededTemplate = String(item.bridge_upgrade_template || fallback?.template || "").trim();
  if (seededTemplate) return seededTemplate;
  const tier = normalizedResearchValue(item.source_tier);
  if (tier === "exchange") return "exchange bridge";
  if (tier === "disclosure") return "disclosure bridge";
  if (tier === "government" || tier === "official" || tier === "semi_official") return "policy bridge";
  return "official bridge";
}

function formatBridgeUpgradeTemplateMix(items: ResearchLabRecentItem[]) {
  const counts = new Map<string, number>();
  items.forEach((item) => {
    const template = bridgeUpgradeTemplateLabel(item);
    counts.set(template, (counts.get(template) || 0) + 1);
  });
  return Array.from(counts.entries())
    .sort((left, right) => right[1] - left[1] || left[0].localeCompare(right[0]))
    .map(([template, count]) => `${template} ${count}`)
    .join(" / ");
}

function formatBridgeUpgradeScopeMix(items: ResearchLabRecentItem[]) {
  const counts = new Map<string, number>();
  items.forEach((item) => {
    const fallback = deriveOfficialBridgeContract(item);
    const scope = String(item.bridge_audit_scope || fallback?.auditScope || "").trim();
    if (!scope) return;
    counts.set(scope, (counts.get(scope) || 0) + 1);
  });
  return Array.from(counts.entries())
    .sort((left, right) => right[1] - left[1] || left[0].localeCompare(right[0]))
    .map(([scope, count]) => `${scope} ${count}`)
    .join(" / ");
}

function formatBridgeUpgradePriorityMix(items: ResearchLabRecentItem[]) {
  const counts = new Map<string, number>();
  items.forEach((item) => {
    const fallback = deriveOfficialBridgeContract(item);
    const priority = String(item.bridge_scope_priority || fallback?.scopePriority || "").trim();
    if (!priority) return;
    counts.set(priority, (counts.get(priority) || 0) + 1);
  });
  return Array.from(counts.entries())
    .sort((left, right) => right[1] - left[1] || left[0].localeCompare(right[0]))
    .map(([priority, count]) => `${priority} ${count}`)
    .join(" / ");
}

function bridgeUpgradeScopePriorityRank(item: ResearchLabRecentItem) {
  const fallback = deriveOfficialBridgeContract(item);
  const priority = String(item.bridge_scope_priority || fallback?.scopePriority || "").trim().toLowerCase();
  if (priority === "inside initial 90% target") return 0;
  if (priority === "outside initial 90% target") return 1;
  return 2;
}

function bridgeUpgradeMissingFieldsLabel(item: ResearchLabRecentItem) {
  const fallback = deriveOfficialBridgeContract(item);
  const effectiveNewsTopic = String(item.news_topic_name || item.news_topic_id || fallback?.newsTopic || "").trim();
  const effectiveTaxonomyTarget = String(item.bridge_taxonomy_target || fallback?.taxonomyTarget || "").trim();
  const gaps: string[] = [];
  if (!normalizedResearchValue(effectiveNewsTopic)) {
    gaps.push("news-topic");
  }
  if (
    !normalizedResearchValue(item.theme_name) &&
    !normalizedResearchValue(item.theme_id) &&
    !normalizedResearchValue(effectiveTaxonomyTarget) &&
    !normalizedResearchValue(item.affected_sector) &&
    safeArray(item.affected_industries).length <= 0 &&
    safeArray(item.affected_sub_industries).length <= 0
  ) {
    gaps.push("taxonomy");
  }
  if (!String(item.code || "").trim() && safeArray(item.affected_codes).filter((code) => String(code || "").trim()).length <= 0) {
    gaps.push("code");
  }
  return gaps.join(", ") || "ready to review";
}

function bridgeUpgradeNextActionLabel(item: ResearchLabRecentItem) {
  const fallback = deriveOfficialBridgeContract(item);
  const seededAction = String(item.bridge_upgrade_next_action || fallback?.nextAction || "").trim();
  if (seededAction) return seededAction;
  const needsNewsTopic = !normalizedResearchValue(item.news_topic_name) && !normalizedResearchValue(item.news_topic_id);
  const needsTaxonomy =
    !normalizedResearchValue(item.theme_name) &&
    !normalizedResearchValue(item.theme_id) &&
    !normalizedResearchValue(item.affected_sector) &&
    safeArray(item.affected_industries).length <= 0 &&
    safeArray(item.affected_sub_industries).length <= 0;
  const needsCode =
    !String(item.code || "").trim() &&
    safeArray(item.affected_codes).filter((code) => String(code || "").trim()).length <= 0;

  if (needsNewsTopic) return "news-topic alias first";
  if (needsTaxonomy) return "taxonomy bridge first";
  if (needsCode) return "code attachment first";
  return "review bridge fit";
}

function bridgeUpgradeSeedTargetLabel(item: ResearchLabRecentItem) {
  const fallback = deriveOfficialBridgeContract(item);
  const seededTarget = String(item.bridge_seed_target || fallback?.seedTarget || "").trim();
  const seededFollowup = String(item.bridge_seed_followup || fallback?.seedFollowup || "").trim();
  if (seededTarget || seededFollowup) {
    return [seededTarget, seededFollowup].filter(Boolean).join(" · ");
  }
  const sourceName = normalizedResearchValue(item.source_name);
  const sourceUrl = normalizedResearchValue(item.source_url);
  const template = bridgeUpgradeTemplateLabel(item);
  if (sourceName.includes("data.krx") || sourceUrl.includes("data.krx")) {
    return "seed market-breadth topic + exchange taxonomy";
  }
  if (sourceName.includes("kind") || sourceUrl.includes("kind.krx")) {
    return "seed issuer-notice topic + disclosure taxonomy";
  }
  if (sourceName.includes("opendart") || sourceUrl.includes("opendart")) {
    return "seed filing topic + disclosure taxonomy";
  }
  if (template === "exchange bridge") {
    return "seed exchange topic + market taxonomy";
  }
  if (template === "disclosure bridge") {
    return "seed filing topic + disclosure taxonomy";
  }
  if (template === "policy bridge") {
    return "seed policy topic + policy taxonomy";
  }
  return "seed bridge topic + taxonomy";
}

function bridgeUpgradeTaxonomyTargetLabel(item: ResearchLabRecentItem) {
  const fallback = deriveOfficialBridgeContract(item);
  const taxonomyTarget = String(item.bridge_taxonomy_target || fallback?.taxonomyTarget || "").trim();
  const codeRule = String(item.bridge_code_rule || fallback?.codeRule || "").trim();
  return [taxonomyTarget, codeRule].filter(Boolean).join(" · ") || "--";
}

function bridgeUpgradeSampleMatchStatusLabel(item: Pick<ResearchLabRecentItem, "mapping_method" | "review_required">) {
  if (item.review_required) return "sample still-review";
  if (item.mapping_method === "exact_code") return "sample exact-code";
  if (item.mapping_method === "alias_match") return "sample alias-match";
  const methodLabel = mappingMethodLabel(item.mapping_method);
  return methodLabel && methodLabel !== "--" ? `sample ${methodLabel}` : "sample unmapped";
}

function formatBridgeUpgradeActionMix(items: ResearchLabRecentItem[]) {
  const counts = new Map<string, number>();
  items.forEach((item) => {
    const action = bridgeUpgradeNextActionLabel(item);
    counts.set(action, (counts.get(action) || 0) + 1);
  });
  return Array.from(counts.entries())
    .sort((left, right) => right[1] - left[1] || left[0].localeCompare(right[0]))
    .map(([action, count]) => `${action} ${count}`)
    .join(" / ");
}

function formatBridgeUpgradeGapMix(items: ResearchLabRecentItem[]) {
  const counts = new Map<string, number>();
  const preferredOrder = new Map<string, number>([
    ["news-topic", 0],
    ["taxonomy", 1],
    ["code", 2],
  ]);
  items.forEach((item) => {
    const missing = bridgeUpgradeMissingFieldsLabel(item);
    if (!missing || missing === "ready to review") return;
    missing.split(",").map((part) => part.trim()).filter(Boolean).forEach((gap) => {
      counts.set(gap, (counts.get(gap) || 0) + 1);
    });
  });
  return Array.from(counts.entries())
    .sort((left, right) =>
      right[1] - left[1] ||
      (preferredOrder.get(left[0]) ?? 99) - (preferredOrder.get(right[0]) ?? 99) ||
      left[0].localeCompare(right[0]))
    .map(([gap, count]) => `${gap} ${count}`)
    .join(" / ");
}

function itemTouchesFocusedLane(
  item: ResearchLabRecentItem,
  lane?: Phase1500Lane | null,
) {
  if (!lane) return false;
  const laneCodes = new Set((lane.batch_rows || []).map((row: Phase1500Lane["batch_rows"][number]) => String(row.code || "").trim()).filter(Boolean));
  const itemCode = String(item.code || "").trim();
  if (itemCode && laneCodes.has(itemCode)) return true;
  if (safeArray(item.affected_codes).some((code) => laneCodes.has(String(code || "").trim()))) return true;
  if (researchArrayHasValue(item.affected_sub_industries, lane.sub_industry || lane.lane_label)) return true;
  if (researchArrayHasValue(item.affected_industries, lane.industry || lane.lane_label)) return true;
  if (normalizedResearchValue(item.affected_sector) && normalizedResearchValue(item.affected_sector) === normalizedResearchValue(lane.group_key || lane.lane_label)) {
    return true;
  }
  return false;
}

function suggestionTouchesFocusedLane(
  suggestion: NonNullable<LongTermIssueQueue["mapping_improvement_suggestions"]>[number],
  lane?: Phase1500Lane | null,
) {
  if (!lane) return false;
  const laneCodes = new Set((lane.batch_rows || []).map((row: Phase1500Lane["batch_rows"][number]) => String(row.code || "").trim()).filter(Boolean));
  if ((suggestion.sample_codes || []).some((code) => laneCodes.has(String(code || "").trim()))) return true;
  if (researchArrayHasValue(suggestion.affected_sub_industries, lane.sub_industry || lane.lane_label)) return true;
  if (researchArrayHasValue(suggestion.affected_industries, lane.industry || lane.lane_label)) return true;
  return false;
}

function itemMatchesReviewQueue(item: ResearchLabRecentItem) {
  return Boolean(item.review_required) || ["pending", "queued", "ai_draft"].includes(String(item.review_status || item.classification || ""));
}

function itemMatchesPromoted(item: ResearchLabRecentItem) {
  return item.item_kind === "evidence" || Boolean(item.promoted_at);
}

function itemMatchesFastPathPendingAudit(item: ResearchLabRecentItem) {
  return (
    item.item_kind === "issue" &&
    itemHasIssuerClearOfficialScope(item) &&
    !itemIsGenericOfficialDirectoryContext(item) &&
    !item.review_required &&
    ["exact_code", "alias_match"].includes(String(item.mapping_method || "")) &&
    !String(item.mapping_audit_status || "").trim()
  );
}

function itemMatchesFastPathConfirmedAudit(item: ResearchLabRecentItem) {
  return (
    item.item_kind === "issue" &&
    itemHasIssuerClearOfficialScope(item) &&
    !itemIsGenericOfficialDirectoryContext(item) &&
    !item.review_required &&
    ["exact_code", "alias_match"].includes(String(item.mapping_method || "")) &&
    item.mapping_audit_status === "confirmed_match"
  );
}

function issueQueueItemToResearchItem(item: LongTermIssueQueueItem): ResearchLabRecentItem {
  return {
    item_id: item.item_id || item.issue_id,
    item_kind: "issue",
    title: item.title,
    claim: item.claim ?? item.title,
    code: item.code ?? item.affected_codes?.[0] ?? null,
    corp_name: item.corp_name ?? null,
    source_name: item.source_name ?? null,
    source_url: item.source_url ?? null,
    source_tier: item.source_tier,
    collector_mode: item.collector_mode ?? null,
    collected_at: item.collected_at ?? null,
    published_at: item.published_at ?? null,
    theme_id: item.theme_id ?? null,
    theme_name: item.theme_name ?? null,
    news_topic_id: item.news_topic_id ?? null,
    news_topic_name: item.news_topic_name ?? null,
    entity_match_method: item.entity_match_method ?? null,
    classifier_mode: item.classifier_mode ?? null,
    classification_rationale: item.classification_rationale ?? null,
    classification: item.review_status || "queued",
    watch_only: true,
    review_status: item.review_status,
    mapping_method: item.mapping_method ?? null,
    mapping_confidence: item.mapping_confidence ?? null,
    review_required: item.review_required ?? false,
    classified_at: item.classified_at ?? null,
    mapping_audit_status: item.mapping_audit_status ?? null,
    mapping_audited_at: item.mapping_audited_at ?? null,
    promoted_at: item.promoted_at ?? null,
    seen: item.seen ?? false,
    hidden: item.hidden ?? false,
    matched_aliases: item.matched_aliases ?? [],
    bridge_path: item.bridge_path ?? [],
    matched_company_aliases: item.matched_company_aliases ?? [],
    affected_sector: item.affected_sector ?? null,
    affected_industries: item.affected_industries ?? [],
    affected_sub_industries: item.affected_sub_industries ?? [],
    affected_codes: item.affected_codes ?? [],
  };
}

function ResearchLabItemTable({
  items,
  emptyTitle,
  emptyDescription,
  onToggleHidden,
  onToggleSeen,
  onToggleReviewStatus,
  onSetMappingAuditStatus,
  showOperatorActions = true,
  showMappingAuditActions = false,
}: {
  items: ResearchLabRecentItem[];
  emptyTitle: string;
  emptyDescription: string;
  onToggleHidden: (item: ResearchLabRecentItem) => void;
  onToggleSeen: (item: ResearchLabRecentItem) => void;
  onToggleReviewStatus: (item: ResearchLabRecentItem) => void;
  onSetMappingAuditStatus?: (item: ResearchLabRecentItem, status: string) => void;
  showOperatorActions?: boolean;
  showMappingAuditActions?: boolean;
}) {
  if (!items.length) {
    return <EmptyState title={emptyTitle} description={emptyDescription} />;
  }

  return (
    <div className="table-shell research-lab-table-shell">
      <table className="longterm-table">
        <thead>
          <tr>
            <th>Time</th>
            <th>Item</th>
            <th>Source</th>
            <th>Links</th>
            <th>Mapping</th>
            <th>Pipeline</th>
            <th>Status</th>
            {showOperatorActions ? <th>Operator</th> : null}
          </tr>
        </thead>
        <tbody>
          {items.map((item) => {
            const issuerContext = renderIssuerContext(item);
            const claimContext = renderClaimContext(item);
            return (
            <tr key={itemKey(item)}>
              <td>{formatDateTime(item.published_at)}</td>
              <td>
                <div className="research-lab-item-title">
                  <strong>{item.title}</strong>
                  <div className="research-lab-flag-row">
                    <StatusBadge tone={itemTone(item)}>{item.item_kind === "issue" ? "raw issue" : "evidence"}</StatusBadge>
                    <StatusBadge tone={mappingTone(item.mapping_confidence)}>{classificationLabel(item.classification)}</StatusBadge>
                    {usesLegacyOfficialBridgeFallback(item) ? (
                      <StatusBadge tone="info">fallback-derived bridge</StatusBadge>
                    ) : null}
                    {item.mapping_audit_status ? (
                      <StatusBadge tone={mappingAuditTone(item.mapping_audit_status)}>{mappingAuditLabel(item.mapping_audit_status)}</StatusBadge>
                    ) : null}
                    {item.hidden ? <StatusBadge tone="muted">hidden</StatusBadge> : null}
                    {item.seen ? <StatusBadge tone="info">seen</StatusBadge> : null}
                  </div>
                  {issuerContext ? <span>{issuerContext}</span> : null}
                  {claimContext ? <span>{claimContext}</span> : null}
                </div>
              </td>
              <td>
                <div className="research-lab-item-title">
                  <span>{sourceTierLabel(item.source_tier)}</span>
                  <span>{item.source_name || item.source_url || "--"}</span>
                  {usesLegacyOfficialBridgeFallback(item) ? <span>bridge hints restored from source-name/url fallback</span> : null}
                </div>
              </td>
              <td>
                <div className="research-lab-item-title">
                  <span>{item.news_topic_name || item.news_topic_id || item.theme_name || item.theme_id || item.affected_sector || "--"}</span>
                  <span>{renderBridgeContext(item) || renderLinkTargets(item) || item.code || "--"}</span>
                </div>
              </td>
              <td>
                <div className="research-lab-item-title">
                  <span>{mappingMethodLabel(item.mapping_method)}</span>
                  <span>{typeof item.mapping_confidence === "number" ? `${Math.round(item.mapping_confidence * 100)}%` : "--"}</span>
                  <span>{renderMappingProvenanceContext(item) || "no mapping provenance visible"}</span>
                </div>
              </td>
              <td>
                <div className="research-lab-item-title">
                  <span>{item.classifier_mode ? classifierModeLabel(item.classifier_mode) : item.collector_mode ? collectorModeLabel(item.collector_mode) : "--"}</span>
                  <span>{renderPipelineContext(item) || "--"}</span>
                </div>
              </td>
              <td>
                <div className="research-lab-item-title">
                  <span>{classificationLabel(item.review_status || item.classification)}</span>
                  <span>
                    {item.mapping_audit_status
                      ? `${mappingAuditLabel(item.mapping_audit_status)}${item.mapping_audited_at ? ` · ${formatDateTime(item.mapping_audited_at)}` : ""}`
                      : item.promoted_at
                        ? `promoted ${formatDateTime(item.promoted_at)}`
                        : item.review_required
                          ? "review required"
                          : "stable"}
                  </span>
                </div>
              </td>
              {showOperatorActions ? (
                <td>
                  {item.item_kind === "issue" ? (
                    <div className="research-lab-actions">
                      <button type="button" className="soft-button" onClick={() => onToggleReviewStatus(item)}>
                        {item.review_status === "operator_review" ? "검토 대기" : "검토 완료"}
                      </button>
                      <button type="button" className="soft-button" onClick={() => onToggleSeen(item)}>
                        {item.seen ? "본 표시 해제" : "본 것으로"}
                      </button>
                      <button type="button" className="soft-button" onClick={() => onToggleHidden(item)}>
                        {item.hidden ? "숨김 해제" : "숨기기"}
                      </button>
                      {showMappingAuditActions && onSetMappingAuditStatus ? (
                        <>
                          <button type="button" className="soft-button" onClick={() => onSetMappingAuditStatus(item, item.mapping_audit_status === "confirmed_match" ? "" : "confirmed_match")}>
                            {item.mapping_audit_status === "confirmed_match" ? "매핑 확인 해제" : "매핑 맞음"}
                          </button>
                          <button type="button" className="soft-button" onClick={() => onSetMappingAuditStatus(item, item.mapping_audit_status === "rejected_match" ? "" : "rejected_match")}>
                            {item.mapping_audit_status === "rejected_match" ? "오류 해제" : "매핑 오류"}
                          </button>
                          <button type="button" className="soft-button" onClick={() => onSetMappingAuditStatus(item, item.mapping_audit_status === "needs_taxonomy_update" ? "" : "needs_taxonomy_update")}>
                            {item.mapping_audit_status === "needs_taxonomy_update" ? "보강 해제" : "분류 보강"}
                          </button>
                        </>
                      ) : null}
                    </div>
                  ) : (
                    <span>승격 후 원장 관리</span>
                  )}
                </td>
              ) : null}
            </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function GuideStatusList({ items, title }: { items: ResearchLabStatusItem[]; title: string }) {
  return (
    <div className="longterm-count-list">
      <strong>{title}</strong>
      {items.map((item) => (
        <div key={item.code} className="longterm-mini-row">
          <span>{item.title}</span>
          <span>{item.current_state || item.detail}</span>
        </div>
      ))}
    </div>
  );
}

function ModuleTable({ modules }: { modules: ResearchLabModuleStatus[] }) {
  return (
    <div className="table-shell research-lab-table-shell">
      <table className="longterm-table">
        <thead>
          <tr>
            <th>Module</th>
            <th>Status</th>
            <th>Role</th>
            <th>Reads / Produces</th>
          </tr>
        </thead>
        <tbody>
          {modules.map((module) => (
            <tr key={module.id}>
              <td>
                <div className="research-lab-item-title">
                  <strong>{module.name}</strong>
                  <span>{module.summary}</span>
                </div>
              </td>
              <td>
                <StatusBadge tone={moduleTone(module.status)}>{module.status}</StatusBadge>
              </td>
              <td>
                <div className="research-lab-item-title">
                  <span>{module.recommended_role}</span>
                  <span>{module.ui_target}</span>
                </div>
              </td>
              <td>
                <div className="research-lab-item-title">
                  <span>{(module.reads || []).join(", ") || "--"}</span>
                  <span>{(module.produces || []).join(", ") || "--"}</span>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function MappingAuditScorecard({
  issueQueue,
  savedEvidenceRepairStatus,
  summaryActionSummary,
  phase1500,
  mappingExpansionLinkage,
  mappingLane,
  mappingAuditItems,
  onMappingLaneChange,
}: {
  issueQueue: LongTermIssueQueue;
  savedEvidenceRepairStatus?: ResearchLabSummary["saved_evidence_repair_status"] | null;
  summaryActionSummary?: ResearchLabSummary["mapping_audit_action_summary"] | null;
  phase1500?: LongTermUniverseAudit["phase_target_1500"];
  mappingExpansionLinkage?: LongTermUniverseAudit["mapping_expansion_linkage"];
  mappingLane?: string | null;
  mappingAuditItems: ResearchLabRecentItem[];
  onMappingLaneChange: (laneKey?: string | null) => void;
}) {
  const audit = issueQueue.mapping_audit;
  const auditHistory = issueQueue.mapping_audit_history || [];
  const trend = issueQueue.mapping_audit_trend_summary;
  const projection = issueQueue.mapping_audit_projection_summary;
  const effectiveActionSummary = deriveEffectiveQueueActionSummary(issueQueue, undefined, summaryActionSummary);
  const sourceReadinessRows = buildOfficialSourceReadinessRows(
    issueQueue.last_collect_summary?.source_readiness || undefined,
  );
  const sourceReadinessLead = sourceReadinessRows[0] || null;
  const filingSourceReadiness = deriveOfficialFilingSourceRow(sourceReadinessRows);
  const sourceReadinessSummary = sourceReadinessRows.length
    ? sourceReadinessRows
        .map((row) => {
          const topicLabel = row.topicKey ? issuerClearTopicShortLabel(row.topicKey) : "official source";
          return `${row.sourceName} ${topicLabel}: ${formatOfficialSourceReadinessStatusLabel(row.status)}`;
        })
        .join(" / ")
    : "No official source readiness snapshot yet";
  const officialFilingBlockerLabel =
    effectiveActionSummary?.intake_blocker_label || formatOfficialFilingBlockerLabel(effectiveActionSummary, filingSourceReadiness);
  const officialNextWorkbenchLabel =
    effectiveActionSummary?.next_workbench_label || formatOfficialNextWorkbenchLabel(effectiveActionSummary);
  const officialExternalGateLabel = effectiveActionSummary?.external_gate_label || "";
  const officialExternalGateStatus = effectiveActionSummary?.external_gate_status || "";
  const officialExternalGateReason = effectiveActionSummary?.external_gate_reason || "";
  const officialExternalGateNextStep = effectiveActionSummary?.external_gate_next_step || "";
  const officialWorkbenchScope = effectiveActionSummary?.next_workbench_scope || "";
  const officialWorkbenchSurfaceLabel = effectiveActionSummary?.next_workbench_surface_label || "";
  const officialWorkbenchRoute = effectiveActionSummary?.next_workbench_route || "";
  const savedRawQueueRepairStatus = issueQueue.saved_raw_queue_repair_status || null;
  const officialLaneStatusSummary = formatOfficialLaneStatusSummary(effectiveActionSummary?.lane_statuses);
  const officialLaneNextStepSummary = formatOfficialLaneNextStepSummary(effectiveActionSummary?.lane_statuses);
  const pipelineSummary = issueQueue.operator_pipeline_summary;
  const pipelineLeaderboard = issueQueue.operator_weekly_pipeline_leaderboard;
  const pipelineComboLeaderboard = issueQueue.operator_weekly_pipeline_combo_leaderboard;
  const pipelineComboPlaybook = issueQueue.operator_weekly_pipeline_combo_playbook_summary;
  const pipelineComboCalibration = issueQueue.operator_weekly_pipeline_combo_calibration_rollup;
  const pipelineComboPlaybookCalibration = issueQueue.operator_weekly_pipeline_combo_playbook_calibration_summary;
  const workloop = issueQueue.operator_workloop_summary;
  const weeklyMix = issueQueue.operator_weekly_mix_summary;
  const batchExportSummary = mappingExpansionLinkage?.phase1500_batch_export_summary;
  const lanePaceRollup = batchExportSummary?.lane_pace_rollup;
  const laneDeltaRollup = batchExportSummary?.lane_delta_rollup;
  const batchExportHistory = mappingExpansionLinkage?.phase1500_batch_export_history || [];
  const weeklyScorecard = issueQueue.operator_weekly_scorecard;
  const comboLeaderboard = issueQueue.operator_weekly_combo_leaderboard;
  const playbook = issueQueue.operator_weekly_playbook_summary;
  const playbookCalibration = issueQueue.operator_weekly_playbook_calibration_summary;
  const fallbackIntakeGuidance = deriveQueueIntakeGuidance(issueQueue);
  const fallbackFocusedLane =
    mappingLane && phase1500
      ? (phase1500.daily_cache_priority_lanes || []).find(
          (lane) => buildResearchLabMappingLaneKey(lane.lane_type, lane.lane_label) === mappingLane,
        ) || null
      : null;
  const fallbackFocusedLaneAuditItems = fallbackFocusedLane
    ? mappingAuditItems.filter((item) => itemTouchesFocusedLane(item, fallbackFocusedLane))
    : [];
  const fallbackFocusedLaneRawIssueCount = fallbackFocusedLaneAuditItems.filter((item) => item.item_kind === "issue").length;
  const fallbackFocusedLaneEvidenceCount = fallbackFocusedLaneAuditItems.filter((item) => item.item_kind === "evidence").length;
  const fallbackFocusedLaneLinkedCount = fallbackFocusedLaneRawIssueCount + fallbackFocusedLaneEvidenceCount;
  if (!audit) {
    if (!phase1500) {
      return (
        <div className="longterm-mini-row">
          <span>No mapping audit summary is available yet.</span>
        </div>
      );
    }
    const fallbackLanes = (phase1500.daily_cache_priority_lanes || []).slice(0, 3);
    const fallbackReasonCounts =
      phase1500.daily_cache_block_reason_counts ||
      (phase1500.daily_cache_prep_sample || []).reduce<Record<string, number>>((acc, row) => {
        const key = String(row.reason || "unknown");
        acc[key] = (acc[key] || 0) + 1;
        return acc;
      }, {});
    const fallbackDominantReasonEntry: [string, number] | undefined =
      phase1500.dominant_daily_cache_block_reason && phase1500.dominant_daily_cache_block_reason_count
        ? [phase1500.dominant_daily_cache_block_reason, phase1500.dominant_daily_cache_block_reason_count]
        : (Object.entries(fallbackReasonCounts).sort((left, right) => right[1] - left[1])[0] as [string, number] | undefined);
    return (
      <div id="research-lab-mapping-phase1500">
        <div className="longterm-policy-line">
          <StatusBadge tone="warning">Queue audit unavailable</StatusBadge>
          <span>The current live queue window does not expose mapping-audit summary rows yet.</span>
          <span>Phase-1500 readiness still renders from the shared long-term audit payload.</span>
        </div>
        <div className="longterm-policy-line">
          <StatusBadge tone="warning">Issuer-clear intake</StatusBadge>
          <span>{fallbackIntakeGuidance.reason}</span>
          <span>{fallbackIntakeGuidance.nextStep}</span>
        </div>
        <div className="longterm-policy-line">
          <StatusBadge tone={phase1500.blocked_taxonomy_count > 0 ? "warning" : "positive"}>1500 readiness lane</StatusBadge>
          <span>
            {phase1500.blocked_taxonomy_count > 0
              ? `${phase1500.blocked_taxonomy_count} taxonomy blockers still need operator review before the staged 1500 lane can fully move into daily-cache prep.`
              : "Taxonomy blockers are cleared in the current staged 1500 payload, so the operator bottleneck has shifted to daily-cache prep."}
          </span>
          <span>{`${phase1500.blocked_daily_cache_count} names remain score-blocked by missing or insufficient daily-cache readiness.`}</span>
        </div>
        <div className="summary-grid">
          <div className="detail-data-card">
            <span>1500 ready-now</span>
            <strong>{phase1500.ready_now_count}</strong>
            <small>{`${phase1500.ready_now_batch_count} in the ready-now batch`}</small>
          </div>
          <div className="detail-data-card">
            <span>Taxonomy blocked</span>
            <strong>{phase1500.blocked_taxonomy_count}</strong>
            <small>{`${phase1500.remaining_unresolved_taxonomy_count ?? phase1500.blocked_taxonomy_count} unresolved in the current payload`}</small>
          </div>
          <div className="detail-data-card">
            <span>Daily-cache blocked</span>
            <strong>{phase1500.blocked_daily_cache_count}</strong>
            <small>{`${phase1500.daily_cache_prep_batch_count} in the current phase-1 batch`}</small>
          </div>
          <div className="detail-data-card">
            <span>Review-required daily-cache</span>
            <strong>{phase1500.review_required_daily_cache_count ?? phase1500.blocked_daily_cache_count}</strong>
            <small>{`${phase1500.kind_bridge_daily_cache_count ?? 0} KIND-backed / ${phase1500.heuristic_daily_cache_count ?? 0} heuristic-backed`}</small>
          </div>
          <div className="detail-data-card">
            <span>Top cache blocker</span>
            <strong>{fallbackDominantReasonEntry?.[0] ? dailyCacheReasonLabel(fallbackDominantReasonEntry[0]) : "--"}</strong>
            <small>{`${fallbackDominantReasonEntry?.[1] ?? 0} names / ${Object.keys(fallbackReasonCounts).length} blocker types`}</small>
          </div>
          <div className="detail-data-card">
            <span>Dominant bridge</span>
            <strong>{phase1500.dominant_daily_cache_bridge_method ? taxonomyResolutionMethodLabel(phase1500.dominant_daily_cache_bridge_method) : "--"}</strong>
            <small>{`${phase1500.dominant_daily_cache_bridge_count ?? 0} names / ${phase1500.recommended_batch_key ? phase1500BatchLabel(phase1500.recommended_batch_key) : "--"}`}</small>
          </div>
          <div className="detail-data-card">
            <span>Issuer-clear intake</span>
            <strong>{fallbackIntakeGuidance.focus.replace(/_/g, " ")}</strong>
            <small>{fallbackIntakeGuidance.nextStep}</small>
          </div>
        </div>
        {fallbackLanes.length ? (
          <>
            <div className="longterm-mini-row">
              <strong>Daily-cache priority lanes</strong>
              <span>Review the biggest internal taxonomy lanes before batch cache prep. Use `?mapping_lane=` to keep one lane in focus.</span>
            </div>
            <div className="longterm-mini-list">
              {fallbackLanes.map((lane) => (
                <div key={`${lane.lane_type}:${lane.lane_label}`} className="longterm-mini-row">
                  <strong>{lane.lane_label}</strong>
                  <span>{`${lane.count} names / review ${lane.review_required_count}`}</span>
                  <span>{`batch ${lane.batch_row_count} / remain ${lane.remaining_after_batch_count}`}</span>
                  <span>{`reason ${dailyCacheReasonLabel(lane.dominant_reason)} / bridge ${taxonomyResolutionMethodLabel(lane.dominant_bridge_method)}`}</span>
                  <button
                    type="button"
                    className="soft-button"
                    aria-pressed={mappingLane === buildResearchLabMappingLaneKey(lane.lane_type, lane.lane_label)}
                    onClick={() =>
                      onMappingLaneChange(
                        mappingLane === buildResearchLabMappingLaneKey(lane.lane_type, lane.lane_label)
                          ? null
                          : buildResearchLabMappingLaneKey(lane.lane_type, lane.lane_label),
                      )
                    }
                  >
                    {mappingLane === buildResearchLabMappingLaneKey(lane.lane_type, lane.lane_label) ? "Clear focus" : "Focus lane"}
                  </button>
                </div>
              ))}
            </div>
          </>
        ) : null}
        <div className="summary-grid">
          <div className="detail-data-card">
            <span>Priority lane worklist</span>
            <strong>Pending</strong>
            <small>No lane-progress rows are available yet in the current summary window.</small>
          </div>
          <div className="detail-data-card">
            <span>Focused lane audit</span>
            <strong>
              {mappingLane
                ? `${fallbackFocusedLaneRawIssueCount} raw / ${fallbackFocusedLaneEvidenceCount} evidence`
                : "Choose a lane"}
            </strong>
            <small>
              {mappingLane
                ? fallbackFocusedLaneLinkedCount > 0
                  ? `queue-backed raw ${fallbackFocusedLaneRawIssueCount} / summary-backed evidence ${fallbackFocusedLaneEvidenceCount} in the current focused lane window.`
                  : mappingAuditItems.length > 0
                    ? `${mappingAuditItems.length} mapping rows are present in the current live window, but none of them directly touch this focused lane yet.`
                    : "No mapping rows are available in the current live window yet."
                : "Use one of the priority lanes above to open raw issues, promoted evidence, and mapping suggestions for the same taxonomy lane."}
            </small>
          </div>
        </div>
        <div className="summary-grid">
          <div className="detail-data-card">
            <span>Lane delta baseline</span>
            <strong>Pending</strong>
            <small>No lane-aware export snapshot in the current summary window yet.</small>
          </div>
          <div className="detail-data-card">
            <span>What this means</span>
            <strong>Export happened != reduction</strong>
            <small>Wait for a lane-aware export snapshot before treating row exports as actual backlog reduction.</small>
          </div>
        </div>
        <div id="research-lab-mapping-pipeline-scorecard">
          <div className="longterm-policy-line">
            <StatusBadge tone="muted">Pipeline scorecard</StatusBadge>
            <span>No pipeline breakdown is available yet.</span>
            <span>The current live queue window has no reviewed pipeline audit rows to score yet.</span>
          </div>
          <div className="longterm-policy-line">
            <StatusBadge tone="muted">Pipeline operator summary</StatusBadge>
            <span>No pipeline operator summary is available yet.</span>
            <span>Need reviewed pipeline audit rows before ranking operator lanes.</span>
          </div>
          <div className="longterm-policy-line">
            <StatusBadge tone="muted">Pipeline weekly leaderboard</StatusBadge>
            <span>No pipeline weekly leaderboard is available yet.</span>
            <span>Track at least one reviewed pipeline checkpoint before comparing weekly lane quality.</span>
          </div>
        </div>
        <div id="research-lab-mapping-pipeline-combo">
          <div className="longterm-policy-line">
            <StatusBadge tone="muted">Pipeline-combo leaderboard</StatusBadge>
            <span>No pipeline-combo leaderboard is available yet.</span>
            <span>Selection mode will appear after at least one combo-pipeline pair is tracked.</span>
          </div>
        </div>
        <div id="research-lab-mapping-pipeline-playbook">
          <div className="longterm-policy-line">
            <StatusBadge tone="muted">Pipeline-combo playbook</StatusBadge>
            <span>No pipeline-combo playbook is available yet.</span>
            <span>Track at least one combo-pipeline pair before turning it into a weekly playbook.</span>
          </div>
        </div>
        <div id="research-lab-mapping-pipeline-calibration">
          <div className="longterm-policy-line">
            <StatusBadge tone="muted">Pipeline-combo playbook calibration</StatusBadge>
            <span>No pipeline-combo playbook calibration is available yet.</span>
            <span>Run at least one saved pair checkpoint before comparing expected vs actual pair behavior.</span>
          </div>
          <div className="longterm-policy-line">
            <StatusBadge tone="muted">Pipeline-combo calibration leaderboard</StatusBadge>
            <span>No calibrated pair leaderboard is available yet.</span>
            <span>Pair calibration rows appear after at least one combo-pipeline checkpoint is saved.</span>
          </div>
        </div>
      </div>
    );
  }

  const auditedRateDeltaLabel =
    typeof audit.audited_match_rate_delta === "number"
      ? `${audit.audited_match_rate_delta >= 0 ? "+" : ""}${Math.round(audit.audited_match_rate_delta * 100)}%`
      : "--";
  const coverageDeltaLabel =
    typeof audit.reviewed_coverage_rate_delta === "number"
      ? `${audit.reviewed_coverage_rate_delta >= 0 ? "+" : ""}${Math.round(audit.reviewed_coverage_rate_delta * 100)}%`
      : "--";
  const trendPctDelta = (value?: number | null) =>
    typeof value === "number" ? `${value >= 0 ? "+" : ""}${Math.round(value * 100)}%` : "--";
  const trendCountDelta = (value?: number | null) => (typeof value === "number" ? `${value >= 0 ? "+" : ""}${value}` : "--");
  const dailyCacheBlockReasonCounts =
    phase1500?.daily_cache_block_reason_counts ||
    (phase1500?.daily_cache_prep_sample || []).reduce<Record<string, number>>((acc, row) => {
      const key = String(row.reason || "unknown");
      acc[key] = (acc[key] || 0) + 1;
      return acc;
    }, {});
  const dominantDailyCacheBlockReasonEntry: [string, number] | undefined =
    phase1500?.dominant_daily_cache_block_reason && phase1500?.dominant_daily_cache_block_reason_count
      ? [phase1500.dominant_daily_cache_block_reason, phase1500.dominant_daily_cache_block_reason_count]
      : (Object.entries(dailyCacheBlockReasonCounts).sort((left, right) => right[1] - left[1])[0] as [string, number] | undefined);
  const allDailyCachePriorityLanes = (
    phase1500?.daily_cache_priority_lanes ||
    (phase1500 ? phase1500.daily_cache_priority_lanes : undefined) ||
    []
  );
  const dailyCachePriorityLanes = allDailyCachePriorityLanes.slice(0, 3);
  const allLaneProgress = batchExportSummary?.current_lane_progress || [];
  const currentLaneProgress = allLaneProgress.slice(0, 3);
  const laneAuditScorecard = allDailyCachePriorityLanes.slice(0, 5).map((lane) => {
    const laneItems = mappingAuditItems.filter((item) => itemTouchesFocusedLane(item, lane));
    const reviewedCount = laneItems.filter((item) => Boolean(item.mapping_audit_status)).length;
    const confirmedCount = laneItems.filter((item) => item.mapping_audit_status === "confirmed_match").length;
    const taxonomyUpdateCount = laneItems.filter((item) => item.mapping_audit_status === "needs_taxonomy_update").length;
    const reviewRequiredCount = laneItems.filter((item) => item.review_required).length;
    const auditedMatchRate = reviewedCount > 0 ? confirmedCount / reviewedCount : null;
    const laneKey = buildResearchLabMappingLaneKey(lane.lane_type, lane.lane_label);
    const pace = allLaneProgress.find((row) => row.lane_key === laneKey) || null;
    return {
      lane,
      laneKey,
      reviewedCount,
      confirmedCount,
      taxonomyUpdateCount,
      reviewRequiredCount,
      auditedMatchRate,
      linkedItemCount: laneItems.length,
      paceStatus: pace?.recent_export_pace_status || null,
      estimatedWindowsToClearGap: pace?.estimated_windows_to_clear_gap ?? null,
    };
  });
  const belowTargetLaneCount = laneAuditScorecard.filter((row) => row.reviewedCount > 0 && row.auditedMatchRate !== null && row.auditedMatchRate < 0.9).length;
  const unreviewedLaneCount = laneAuditScorecard.filter((row) => row.reviewedCount <= 0).length;
  const priorityLaneWorklist = laneAuditScorecard
    .slice()
    .sort((left, right) => {
      const leftTier = left.reviewedCount <= 0 || left.auditedMatchRate === null ? 0 : left.auditedMatchRate < 0.9 ? 1 : 2;
      const rightTier = right.reviewedCount <= 0 || right.auditedMatchRate === null ? 0 : right.auditedMatchRate < 0.9 ? 1 : 2;
      if (leftTier !== rightTier) return leftTier - rightTier;
      const leftPace = lanePacePriorityRank(left.paceStatus);
      const rightPace = lanePacePriorityRank(right.paceStatus);
      if (leftPace !== rightPace) return leftPace - rightPace;
      const leftEta = typeof left.estimatedWindowsToClearGap === "number" ? left.estimatedWindowsToClearGap : -1;
      const rightEta = typeof right.estimatedWindowsToClearGap === "number" ? right.estimatedWindowsToClearGap : -1;
      if (leftEta !== rightEta) return rightEta - leftEta;
      if (left.reviewRequiredCount !== right.reviewRequiredCount) return right.reviewRequiredCount - left.reviewRequiredCount;
      if (left.linkedItemCount !== right.linkedItemCount) return right.linkedItemCount - left.linkedItemCount;
      return String(left.lane.lane_label || "").localeCompare(String(right.lane.lane_label || ""));
    })
    .slice(0, 5);
  const priorityActionCounts = priorityLaneWorklist.reduce<Record<string, number>>((acc, row) => {
    const key = lanePriorityActionLabel(row);
    acc[key] = (acc[key] || 0) + 1;
    return acc;
  }, {});
  const priorityReasonCounts = priorityLaneWorklist.reduce<Record<string, number>>((acc, row) => {
    const key = lanePriorityReasonBucket(row);
    acc[key] = (acc[key] || 0) + 1;
    return acc;
  }, {});
  const focusedLane = mappingLane
    ? allDailyCachePriorityLanes.find((lane) => buildResearchLabMappingLaneKey(lane.lane_type, lane.lane_label) === mappingLane) || null
    : null;
  const focusedLaneProgress = focusedLane
    ? allLaneProgress.find((lane) => lane.lane_key === buildResearchLabMappingLaneKey(focusedLane.lane_type, focusedLane.lane_label)) || null
    : null;
  const focusedLaneExportHistory = focusedLane
    ? batchExportHistory
        .filter((row) => buildResearchLabMappingLaneKey(row.lane_type, row.lane_label) === mappingLane)
        .slice(-4)
        .reverse()
    : [];
  const focusedLaneExportedRows = focusedLaneExportHistory.reduce((sum, row) => sum + row.row_count, 0);
  const focusedLaneLastExport = focusedLaneExportHistory[0];
  const focusedLaneAllAuditItems = focusedLane ? mappingAuditItems.filter((item) => itemTouchesFocusedLane(item, focusedLane)) : [];
  const focusedLaneRawAuditItems = focusedLane ? focusedLaneAllAuditItems.filter((item) => item.item_kind === "issue") : [];
  const focusedLaneEvidenceAuditItems = focusedLane ? focusedLaneAllAuditItems.filter((item) => item.item_kind === "evidence") : [];
  const focusedLaneAuditItems = [...focusedLaneRawAuditItems, ...focusedLaneEvidenceAuditItems].slice(0, 8);
  const focusedLaneRawIssueCount = focusedLaneRawAuditItems.length;
  const focusedLaneEvidenceCount = focusedLaneEvidenceAuditItems.length;
  const focusedLaneLinkedCount = focusedLaneRawIssueCount + focusedLaneEvidenceCount;
  const offLaneEvidenceAuditItems = mappingAuditItems.filter((item) => item.item_kind === "evidence");
  const focusedLaneOffLaneEvidenceItems =
    focusedLane && focusedLaneLinkedCount <= 0
      ? offLaneEvidenceAuditItems.filter((item) => !itemTouchesFocusedLane(item, focusedLane)).slice(0, 3)
      : [];
  const focusedLaneReviewedCount = focusedLaneAllAuditItems.filter((item) => Boolean(item.mapping_audit_status)).length;
  const focusedLaneConfirmedCount = focusedLaneAllAuditItems.filter((item) => item.mapping_audit_status === "confirmed_match").length;
  const focusedLaneRejectedCount = focusedLaneAllAuditItems.filter((item) => item.mapping_audit_status === "rejected_match").length;
  const focusedLaneTaxonomyUpdateCount = focusedLaneAllAuditItems.filter((item) => item.mapping_audit_status === "needs_taxonomy_update").length;
  const focusedLaneReviewRequiredCount = focusedLaneAllAuditItems.filter((item) => item.review_required).length;
  const focusedLaneHighConfidenceCount = focusedLaneAllAuditItems.filter((item) => typeof item.mapping_confidence === "number" && item.mapping_confidence >= 0.85).length;
  const focusedLaneAuditedMatchRate =
    focusedLaneReviewedCount > 0 ? focusedLaneConfirmedCount / focusedLaneReviewedCount : null;
  const trendTone =
    trend?.status === "improving"
      ? "positive"
      : trend?.status === "worsening"
        ? "danger"
        : trend?.status === "mixed"
          ? "warning"
          : "muted";

  return (
    <>
      {workloop ? (
        <>
          <div className="longterm-policy-line">
            <StatusBadge tone={workloopStatusTone(workloop.coordination_status)}>{workloopStatusLabel(workloop.coordination_status)}</StatusBadge>
            <span>{workloop.coordination_reason}</span>
          </div>
          <div className="summary-grid">
            <div className="detail-data-card">
              <span>Primary metric</span>
              <strong>{workloopMetricLabel(workloop.primary_metric)}</strong>
              <small>{mappingFocusLabel(workloop.current_focus)}</small>
            </div>
            <div className="detail-data-card">
              <span>Primary lever</span>
              <strong>{workloop.primary_suggestion_type ? mappingSuggestionTypeLabel(workloop.primary_suggestion_type) : "--"}</strong>
              <small>
                {workloop.primary_suggestion_type
                  ? `apply ${workloop.primary_suggestion_apply_count} / effect ${formatWorkloopEffect(workloop.primary_metric, workloop.primary_suggestion_effect)}`
                  : "No primary suggestion lever yet"}
              </small>
            </div>
            <div className="detail-data-card">
              <span>Phase-1 batch</span>
              <strong>{phase1500BatchLabel(workloop.recommended_batch_key)}</strong>
              <small>{`batch ${workloop.recommended_batch_count} / ${workloop.recommended_batch_reason}`}</small>
            </div>
          </div>
          <div className="longterm-mini-list">
            {workloop.next_steps.map((step, index) => (
              <div key={`workloop-step-${index}`} className="longterm-mini-row">
                <strong>{`Step ${index + 1}`}</strong>
                <span>{step}</span>
              </div>
            ))}
          </div>
        </>
      ) : null}

      {phase1500 ? (
        <div id="research-lab-mapping-phase1500">
          <div className="longterm-policy-line">
            <StatusBadge tone={phase1500.blocked_taxonomy_count > 0 ? "warning" : "positive"}>1500 readiness lane</StatusBadge>
            <span>
              {phase1500.blocked_taxonomy_count > 0
                ? `${phase1500.blocked_taxonomy_count} taxonomy blockers still need operator review before the staged 1500 lane can fully move into daily-cache prep.`
                : "Taxonomy blockers are cleared in the current staged 1500 payload, so the operator bottleneck has shifted to daily-cache prep."}
            </span>
            <span>{`${phase1500.blocked_daily_cache_count} names remain score-blocked by missing or insufficient daily-cache readiness.`}</span>
          </div>
          <div className="summary-grid">
            <div className="detail-data-card">
              <span>1500 ready-now</span>
              <strong>{phase1500.ready_now_count}</strong>
              <small>{`${phase1500.ready_now_batch_count} in the ready-now batch`}</small>
            </div>
            <div className="detail-data-card">
              <span>Taxonomy blocked</span>
              <strong>{phase1500.blocked_taxonomy_count}</strong>
              <small>{`${phase1500.remaining_unresolved_taxonomy_count ?? phase1500.blocked_taxonomy_count} unresolved in the current payload`}</small>
            </div>
            <div className="detail-data-card">
              <span>Daily-cache blocked</span>
              <strong>{phase1500.blocked_daily_cache_count}</strong>
              <small>{`${phase1500.daily_cache_prep_batch_count} in the current phase-1 batch`}</small>
            </div>
            <div className="detail-data-card">
              <span>Review-required daily-cache</span>
              <strong>{phase1500.review_required_daily_cache_count ?? phase1500.blocked_daily_cache_count}</strong>
              <small>{`${phase1500.kind_bridge_daily_cache_count ?? 0} KIND-backed / ${phase1500.heuristic_daily_cache_count ?? 0} heuristic-backed`}</small>
            </div>
            <div className="detail-data-card">
              <span>Top cache blocker</span>
              <strong>
                {dominantDailyCacheBlockReasonEntry?.[0]
                  ? dailyCacheReasonLabel(dominantDailyCacheBlockReasonEntry[0])
                  : "--"}
              </strong>
              <small>{`${dominantDailyCacheBlockReasonEntry?.[1] ?? 0} names / ${Object.keys(dailyCacheBlockReasonCounts).length} blocker types`}</small>
            </div>
            <div className="detail-data-card">
              <span>Dominant bridge</span>
              <strong>
                {phase1500.dominant_daily_cache_bridge_method
                  ? taxonomyResolutionMethodLabel(phase1500.dominant_daily_cache_bridge_method)
                  : "--"}
              </strong>
              <small>{`${phase1500.dominant_daily_cache_bridge_count ?? 0} names / ${phase1500.recommended_batch_key ? phase1500BatchLabel(phase1500.recommended_batch_key) : "--"}`}</small>
            </div>
          </div>
          {dailyCachePriorityLanes.length ? (
            <>
              <div className="longterm-mini-row">
                <strong>Daily-cache priority lanes</strong>
                <span>Review the biggest internal taxonomy lanes before batch cache prep. Use `?mapping_lane=` to keep one lane in focus.</span>
              </div>
              <div className="longterm-mini-list">
                {dailyCachePriorityLanes.map((lane) => (
                  <div key={`${lane.lane_type}:${lane.lane_label}`} className="longterm-mini-row">
                    <strong>{lane.lane_label}</strong>
                    <span>{`${lane.count} names / review ${lane.review_required_count}`}</span>
                    <span>{`batch ${lane.batch_row_count} / remain ${lane.remaining_after_batch_count}`}</span>
                    <span>{`reason ${dailyCacheReasonLabel(lane.dominant_reason)} / bridge ${taxonomyResolutionMethodLabel(lane.dominant_bridge_method)}`}</span>
                    <span>{`samples ${(lane.sample_names || []).slice(0, 2).join(", ") || (lane.sample_codes || []).slice(0, 2).join(", ") || "--"}`}</span>
                    <button
                      type="button"
                      className="soft-button"
                      aria-pressed={mappingLane === buildResearchLabMappingLaneKey(lane.lane_type, lane.lane_label)}
                      onClick={() =>
                        onMappingLaneChange(
                          mappingLane === buildResearchLabMappingLaneKey(lane.lane_type, lane.lane_label)
                            ? null
                            : buildResearchLabMappingLaneKey(lane.lane_type, lane.lane_label),
                        )
                      }
                    >
                      {mappingLane === buildResearchLabMappingLaneKey(lane.lane_type, lane.lane_label) ? "Clear focus" : "Focus lane"}
                    </button>
                  </div>
                ))}
              </div>
            </>
          ) : null}
          {!laneDeltaRollup ? (
            <div className="summary-grid">
              <div className="detail-data-card">
                <span>Lane delta baseline</span>
                <strong>Pending</strong>
                <small>No lane-aware export snapshot in the current summary window yet.</small>
              </div>
              <div className="detail-data-card">
                <span>What this means</span>
                <strong>Export happened != reduction</strong>
                <small>Wait for a lane-aware export snapshot before treating row exports as actual backlog reduction.</small>
              </div>
            </div>
          ) : null}
          {!currentLaneProgress.length ? (
            <div className="summary-grid">
              <div className="detail-data-card">
                <span>Priority lane worklist</span>
                <strong>Pending</strong>
                <small>No lane-progress rows are available yet in the current summary window.</small>
              </div>
              <div className="detail-data-card">
                <span>Focused lane audit</span>
                <strong>
                  {mappingLane
                    ? `${focusedLaneRawIssueCount} raw / ${focusedLaneEvidenceCount} evidence`
                    : "Choose a lane"}
                </strong>
                <small>
                  {mappingLane
                    ? focusedLaneLinkedCount > 0
                      ? `queue-backed raw ${focusedLaneRawIssueCount} / summary-backed evidence ${focusedLaneEvidenceCount} in the current focused lane window.`
                      : mappingAuditItems.length > 0
                        ? `${mappingAuditItems.length} mapping rows are present in the current live window, but none of them directly touch this focused lane yet.`
                        : "No mapping rows are available in the current live window yet."
                    : "Use one of the priority lanes above to open raw issues, promoted evidence, and mapping suggestions for the same taxonomy lane."}
                </small>
              </div>
            </div>
          ) : null}
          {currentLaneProgress.length ? (
            <>
              {laneAuditScorecard.length ? (
                <>
                  <div className="longterm-policy-line">
                    <StatusBadge tone={belowTargetLaneCount > 0 ? "warning" : "positive"}>Priority lane audit quality</StatusBadge>
                    <span>{`${belowTargetLaneCount} lanes are still below the 90% audited-match target.`}</span>
                    <span>{`${unreviewedLaneCount} lanes still lack reviewed mapping evidence in the current scorecard window.`}</span>
                  </div>
                  <div className="summary-grid">
                    <div className="detail-data-card">
                      <span>Review-first lanes</span>
                      <strong>{priorityActionCounts["Review first"] || 0}</strong>
                      <small>No reviewed evidence yet</small>
                    </div>
                    <div className="detail-data-card">
                      <span>Raise-match lanes</span>
                      <strong>{priorityActionCounts["Raise match"] || 0}</strong>
                      <small>Below the 90% audited-match target</small>
                    </div>
                    <div className="detail-data-card">
                      <span>Kick-export lanes</span>
                      <strong>{priorityActionCounts["Kick export"] || 0}</strong>
                      <small>Gap remains but recent export pace is stalled</small>
                    </div>
                    <div className="detail-data-card">
                      <span>Monitor lanes</span>
                      <strong>{priorityActionCounts["Monitor"] || 0}</strong>
                      <small>Already covered in the tracked window</small>
                    </div>
                  </div>
                  <div className="longterm-mini-list">
                    {Object.entries(priorityReasonCounts).map(([key, count]) => (
                      <div key={`priority-reason-${key}`} className="longterm-mini-row">
                        <strong>{lanePriorityReasonBucketLabel(key)}</strong>
                        <span>{`${count} lanes in the current priority window`}</span>
                      </div>
                    ))}
                  </div>
                  <div className="longterm-mini-row">
                    <strong>Priority lane worklist</strong>
                    <span>Review the worst match or slowest-moving lanes first.</span>
                  </div>
                  <div className="longterm-mini-list">
                    {priorityLaneWorklist.map((row) => (
                      <div key={`lane-audit-scorecard-${row.laneKey || row.lane.lane_label}`} className="longterm-mini-row">
                        <strong>{row.lane.lane_label}</strong>
                        <StatusBadge tone={laneAuditTone(row.reviewedCount, row.auditedMatchRate)}>
                          {row.auditedMatchRate !== null ? `${Math.round(row.auditedMatchRate * 100)}% match` : "Need review"}
                        </StatusBadge>
                        <span>{`reviewed ${row.reviewedCount} / linked ${row.linkedItemCount} / taxonomy update ${row.taxonomyUpdateCount}`}</span>
                        <span>{`review-required ${row.reviewRequiredCount} / pace ${lanePaceStatusLabel(row.paceStatus)}`}</span>
                        <span>{`${lanePriorityActionLabel(row)} / eta ${typeof row.estimatedWindowsToClearGap === "number" ? row.estimatedWindowsToClearGap : "--"} windows`}</span>
                        <span>{lanePriorityReasonLabel(row)}</span>
                        <button
                          type="button"
                          className="soft-button"
                          aria-pressed={mappingLane === row.laneKey}
                          onClick={() => onMappingLaneChange(mappingLane === row.laneKey ? null : row.laneKey)}
                        >
                          {mappingLane === row.laneKey ? "Clear focus" : "Focus lane"}
                        </button>
                      </div>
                    ))}
                  </div>
                </>
              ) : null}
              {lanePaceRollup ? (
                <div className="summary-grid">
                  <div className="detail-data-card">
                    <span>Stalled lanes</span>
                    <strong>{lanePaceRollup.stalled_lane_count}</strong>
                    <small>{`${lanePaceRollup.total_lane_count} tracked lanes`}</small>
                  </div>
                  <div className="detail-data-card">
                    <span>Warming lanes</span>
                    <strong>{lanePaceRollup.warming_lane_count}</strong>
                    <small>{`active ${lanePaceRollup.active_lane_count} / covered ${lanePaceRollup.covered_lane_count}`}</small>
                  </div>
                  <div className="detail-data-card">
                    <span>Top stalled lane</span>
                    <strong>{lanePaceRollup.largest_stalled_lane_label || "--"}</strong>
                    <small>
                      {lanePaceRollup.largest_stalled_lane_label
                        ? `gap ${lanePaceRollup.largest_stalled_lane_gap_count || 0}`
                        : "No stalled lane in the current summary window"}
                    </small>
                  </div>
                  <div className="detail-data-card">
                    <span>Fastest lane</span>
                    <strong>{lanePaceRollup.fastest_lane_label || "--"}</strong>
                    <small>
                      {lanePaceRollup.fastest_lane_label
                        ? `${Math.round(lanePaceRollup.fastest_lane_coverage_pct || 0)}% coverage`
                        : "No moving lane in the current summary window"}
                    </small>
                  </div>
                </div>
              ) : null}
              {laneDeltaRollup ? (
                <div className="summary-grid">
                  <div className="detail-data-card">
                    <span>Reduced lanes</span>
                    <strong>{laneDeltaRollup.reduced_lane_count}</strong>
                    <small>{`${laneDeltaRollup.total_lane_count} tracked lanes`}</small>
                  </div>
                  <div className="detail-data-card">
                    <span>Flat lanes</span>
                    <strong>{laneDeltaRollup.flat_lane_count}</strong>
                    <small>{`grew ${laneDeltaRollup.grew_lane_count} / no baseline ${laneDeltaRollup.unknown_lane_count}`}</small>
                  </div>
                  <div className="detail-data-card">
                    <span>Top reduced lane</span>
                    <strong>{laneDeltaRollup.top_reduced_lane_label || "--"}</strong>
                    <small>
                      {laneDeltaRollup.top_reduced_lane_label
                        ? `${laneDeltaRollup.top_reduced_lane_count || 0} names reduced`
                        : "No reduced lane in the current summary window"}
                    </small>
                  </div>
                  <div className="detail-data-card">
                    <span>Top regressed lane</span>
                    <strong>{laneDeltaRollup.top_regressed_lane_label || "--"}</strong>
                    <small>
                      {laneDeltaRollup.top_regressed_lane_label
                        ? `+${laneDeltaRollup.top_regressed_lane_count || 0} names since last export`
                        : "No regressed lane in the current summary window"}
                    </small>
                  </div>
                </div>
              ) : null}
              <div className="longterm-mini-row">
                <strong>Lane export progress</strong>
                <span>Compare current backlog lanes with recent lane-aware batch exports.</span>
              </div>
              <div className="longterm-mini-list">
                {currentLaneProgress.map((lane) => (
                  <div key={`research-lab-lane-progress-${lane.lane_key}`} className="longterm-mini-row">
                    <strong>{lane.lane_label || lane.lane_key}</strong>
                    <StatusBadge tone={lanePaceStatusTone(lane.recent_export_pace_status)}>{lanePaceStatusLabel(lane.recent_export_pace_status)}</StatusBadge>
                    <StatusBadge tone={laneDeltaStatusTone(lane.lane_delta_status)}>{laneDeltaStatusLabel(lane.lane_delta_status)}</StatusBadge>
                    <span>{`current ${lane.current_count} / batch ${lane.current_batch_row_count} / remain ${lane.current_remaining_after_batch_count}`}</span>
                    <span>{`recent export ${lane.recent_exported_rows} rows (${Math.round(lane.recent_export_coverage_pct)}%) / gap ${lane.recent_export_gap_count}`}</span>
                    <span>{`batch pace ${Math.round(lane.recent_export_vs_batch_pct || 0)}% / eta ${typeof lane.estimated_windows_to_clear_gap === "number" ? lane.estimated_windows_to_clear_gap : "--"} windows`}</span>
                    <span>{laneDeltaDetailLabel(lane)}</span>
                    <span>{`${lane.latest_batch_key ? phase1500BatchLabel(lane.latest_batch_key) : "--"} / ${lane.latest_exported_at ? formatDateTime(lane.latest_exported_at) : "--"}`}</span>
                    <span>{`reason ${dailyCacheReasonLabel(lane.dominant_reason)} / bridge ${taxonomyResolutionMethodLabel(lane.dominant_bridge_method)}`}</span>
                  </div>
                ))}
              </div>
            </>
          ) : null}
          {focusedLane ? (
            <>
              <div className="longterm-policy-line">
                <StatusBadge tone="info">Focused lane</StatusBadge>
                <span>{`${focusedLane.lane_label} / ${focusedLane.count} names / review ${focusedLane.review_required_count}`}</span>
                <span>{`Use the lane deep-link to keep this staged 1500 batch in view while reviewing mapping audit evidence.`}</span>
                <Link className="soft-button" to={buildLongTermUniverseAuditLaneHref(focusedLane.lane_type, focusedLane.lane_label)}>
                  Open in Long-Term audit
                </Link>
                {focusedLaneProgress ? (
                  <>
                    <StatusBadge tone={lanePaceStatusTone(focusedLaneProgress.recent_export_pace_status)}>
                      {`${lanePaceStatusLabel(focusedLaneProgress.recent_export_pace_status)} pace`}
                    </StatusBadge>
                    <StatusBadge tone={laneDeltaStatusTone(focusedLaneProgress.lane_delta_status)}>
                      {`${laneDeltaStatusLabel(focusedLaneProgress.lane_delta_status)} delta`}
                    </StatusBadge>
                  </>
                ) : null}
              </div>
              <div className="summary-grid">
                <div className="detail-data-card">
                  <span>Lane batch plan</span>
                  <strong>{`${focusedLane.batch_row_count} rows`}</strong>
                  <small>{`remain ${focusedLane.remaining_after_batch_count} / ${phase1500BatchLabel(focusedLane.batch_key)}`}</small>
                </div>
                <div className="detail-data-card">
                  <span>Lane blocker</span>
                  <strong>{dailyCacheReasonLabel(focusedLane.dominant_reason)}</strong>
                  <small>{`${focusedLane.dominant_reason_count} names / ${taxonomyResolutionMethodLabel(focusedLane.dominant_bridge_method)}`}</small>
                </div>
                <div className="detail-data-card">
                  <span>Recent lane export</span>
                  <strong>{focusedLaneProgress ? `${focusedLaneProgress.recent_exported_rows} rows` : "--"}</strong>
                  <small>
                    {focusedLaneProgress
                      ? `${Math.round(focusedLaneProgress.recent_export_coverage_pct)}% coverage / gap ${focusedLaneProgress.recent_export_gap_count}`
                      : "No recent export in the current summary window"}
                  </small>
                </div>
                <div className="detail-data-card">
                  <span>Lane pace</span>
                  <strong>{focusedLaneProgress ? lanePaceStatusLabel(focusedLaneProgress.recent_export_pace_status) : "--"}</strong>
                  <small>
                    {focusedLaneProgress
                      ? `${focusedLaneProgress.recent_export_count} exports / ${Math.round(focusedLaneProgress.recent_export_coverage_pct)}% coverage`
                      : "No recent pace signal in the current summary window"}
                  </small>
                </div>
                <div className="detail-data-card">
                  <span>Lane ETA</span>
                  <strong>{focusedLaneProgress && typeof focusedLaneProgress.estimated_windows_to_clear_gap === "number" ? focusedLaneProgress.estimated_windows_to_clear_gap : "--"}</strong>
                  <small>
                    {focusedLaneProgress
                      ? `${Math.round(focusedLaneProgress.recent_export_vs_batch_pct || 0)}% of batch pace / ${focusedLaneProgress.recent_export_gap_count} gap`
                      : "No depletion estimate in the current summary window"}
                  </small>
                </div>
                <div className="detail-data-card">
                  <span>Lane delta</span>
                  <strong>{focusedLaneProgress ? laneDeltaStatusLabel(focusedLaneProgress.lane_delta_status) : "--"}</strong>
                  <small>{focusedLaneProgress ? laneDeltaDetailLabel(focusedLaneProgress) : "No last export snapshot in the current summary window"}</small>
                </div>
                <div className="detail-data-card">
                  <span>Lane samples</span>
                  <strong>{(focusedLane.sample_names || []).slice(0, 2).join(", ") || "--"}</strong>
                  <small>{(focusedLane.sample_codes || []).slice(0, 3).join(", ") || "--"}</small>
                </div>
                <div className="detail-data-card">
                  <span>Lane audit items</span>
                  <strong>{focusedLaneAuditItems.length}</strong>
                  <small>{`raw ${focusedLaneRawIssueCount} / evidence ${focusedLaneEvidenceCount}`}</small>
                </div>
                <div className="detail-data-card">
                  <span>Lane exports</span>
                  <strong>{focusedLaneExportHistory.length}</strong>
                  <small>{`${focusedLaneExportedRows} rows / last ${focusedLaneLastExport ? formatDateTime(focusedLaneLastExport.exported_at) : "--"}`}</small>
                </div>
              </div>
              <div className="longterm-policy-line">
                <StatusBadge tone={focusedLaneReviewedCount > 0 && focusedLaneAuditedMatchRate !== null && focusedLaneAuditedMatchRate >= 0.9 ? "positive" : "warning"}>
                  Focused lane quality
                </StatusBadge>
                <span>{`audited ${focusedLaneReviewedCount} / confirmed ${focusedLaneConfirmedCount} / rejected ${focusedLaneRejectedCount} / taxonomy update ${focusedLaneTaxonomyUpdateCount}`}</span>
              </div>
              <div className="summary-grid">
                <div className="detail-data-card">
                  <span>Lane audited match</span>
                  <strong>{focusedLaneAuditedMatchRate !== null ? `${Math.round(focusedLaneAuditedMatchRate * 100)}%` : "--"}</strong>
                  <small>{`${focusedLaneReviewedCount} reviewed items`}</small>
                </div>
                <div className="detail-data-card">
                  <span>Lane review-required</span>
                  <strong>{focusedLaneReviewRequiredCount}</strong>
                  <small>{`${focusedLaneAllAuditItems.length} lane-linked items`}</small>
                </div>
                <div className="detail-data-card">
                  <span>Lane high-confidence</span>
                  <strong>{focusedLaneHighConfidenceCount}</strong>
                  <small>{`>= 85% mapping confidence`}</small>
                </div>
                <div className="detail-data-card">
                  <span>Lane taxonomy updates</span>
                  <strong>{focusedLaneTaxonomyUpdateCount}</strong>
                  <small>{`confirmed ${focusedLaneConfirmedCount} / rejected ${focusedLaneRejectedCount}`}</small>
                </div>
              </div>
              {focusedLaneExportHistory.length ? (
                <>
                  <div className="longterm-policy-line">
                    <StatusBadge tone="info">Focused lane exports</StatusBadge>
                    <span>{`Recent lane-aware exports for ${focusedLane.lane_label}.`}</span>
                  </div>
                  <div className="longterm-mini-list">
                    {focusedLaneExportHistory.map((row, index) => (
                      <div key={`focused-lane-export-${row.exported_at || "export"}-${index}`} className="longterm-mini-row">
                        <strong>{phase1500BatchLabel(row.batch_key)}</strong>
                        <span>{`${formatDateTime(row.exported_at)} / rows ${row.row_count} / source ${row.source || "ui_export"}`}</span>
                        <span>{`${row.sample_codes.slice(0, 4).join(", ") || "--"} / ready ${row.snapshot_before_export.ready_now_count} / taxonomy ${row.snapshot_before_export.blocked_taxonomy_count}`}</span>
                      </div>
                    ))}
                  </div>
                </>
              ) : null}
              <div className="table-shell research-lab-table-shell">
                <table className="longterm-table">
                  <thead>
                    <tr>
                      <th>Code</th>
                      <th>Name</th>
                      <th>Industry</th>
                      <th>Reason</th>
                      <th>Bars</th>
                      <th>Resolution</th>
                      <th>Next action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {focusedLane.batch_rows.slice(0, 8).map((row) => (
                      <tr key={`focused-lane-row-${row.code}`}>
                        <td>{row.code}</td>
                        <td>{row.name}</td>
                        <td>{row.sub_industry || row.industry || row.group_key || "--"}</td>
                        <td>{dailyCacheReasonLabel(row.reason)}</td>
                        <td>{row.bar_count}</td>
                        <td>{taxonomyResolutionMethodLabel(row.taxonomy_resolution_method)}</td>
                        <td>{row.next_action || row.readiness_status || "--"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="longterm-policy-line">
                <StatusBadge tone="info">Focused lane audit items</StatusBadge>
                <span>{`Shows raw issues and promoted evidence that touch ${focusedLane.lane_label} through affected codes or taxonomy fields.`}</span>
              </div>
              <div className="longterm-policy-line">
                <StatusBadge tone="info">Focused lane raw issues</StatusBadge>
                <span>{`raw issues ${focusedLaneRawAuditItems.length}`}</span>
                <span>Queue-backed issue rows stay separate here so the operator can audit unresolved mappings before promotion.</span>
              </div>
              <ResearchLabItemTable
                items={focusedLaneRawAuditItems.slice(0, 8)}
                emptyTitle="No focused-lane raw issues are available."
                emptyDescription="The current queue window does not contain raw issue rows that directly touch this focused taxonomy lane."
                onToggleReviewStatus={() => {}}
                onToggleHidden={() => {}}
                onToggleSeen={() => {}}
                showOperatorActions={false}
              />
              <div className="longterm-policy-line">
                <StatusBadge tone="info">Focused lane promoted evidence</StatusBadge>
                <span>{`promoted evidence ${focusedLaneEvidenceAuditItems.length}`}</span>
                <span>Promoted evidence stays read-only here so the focused lane audit does not mix preserved evidence with raw queue actions.</span>
              </div>
              <ResearchLabItemTable
                items={focusedLaneEvidenceAuditItems.slice(0, 8)}
                emptyTitle="No focused-lane promoted evidence is available."
                emptyDescription="The shared research summary does not currently expose promoted evidence rows that directly touch this focused taxonomy lane."
                onToggleReviewStatus={() => {}}
                onToggleHidden={() => {}}
                onToggleSeen={() => {}}
                showOperatorActions={false}
              />
              {focusedLaneOffLaneEvidenceItems.length ? (
                <>
                  <div className="longterm-policy-line">
                    <StatusBadge tone="muted">Shared evidence outside this lane</StatusBadge>
                    <span>{`${focusedLaneOffLaneEvidenceItems.length} preview rows / ${offLaneEvidenceAuditItems.length} evidence rows still visible in the live mapping window.`}</span>
                    <span>These rows are still present in the current mapping window, but they do not touch this focused lane through code or taxonomy fields.</span>
                  </div>
                  <ResearchLabItemTable
                    items={focusedLaneOffLaneEvidenceItems}
                    emptyTitle="No off-lane shared evidence preview is available."
                    emptyDescription="The live mapping window does not currently expose shared evidence rows outside this focused lane."
                    onToggleReviewStatus={() => {}}
                    onToggleHidden={() => {}}
                    onToggleSeen={() => {}}
                    showOperatorActions={false}
                  />
                </>
              ) : null}
            </>
          ) : null}
        </div>
      ) : null}

      {projection ? (
        <>
          <div className="longterm-policy-line">
            <StatusBadge tone={projectionStatusTone(projection.match_target_status)}>{projectionStatusLabel(projection.match_target_status)}</StatusBadge>
            <span>{`90% target gap ${typeof projection.audited_gap_to_target === "number" ? `${Math.round(projection.audited_gap_to_target * 100)}%` : "--"} / ready-gap pace ${projection.remaining_gap_delta_per_checkpoint >= 0 ? "+" : ""}${projection.remaining_gap_delta_per_checkpoint} per checkpoint`}</span>
          </div>
          <div className="summary-grid">
            <div className="detail-data-card">
              <span>Match projection</span>
              <strong>{formatCheckpointEstimate(projection.estimated_checkpoints_to_match_target)}</strong>
              <small>{`${projectionStatusLabel(projection.match_target_status)} / pace ${typeof projection.audited_delta_per_checkpoint === "number" ? `${Math.round(projection.audited_delta_per_checkpoint * 100)}%` : "--"} per checkpoint`}</small>
            </div>
            <div className="detail-data-card">
              <span>Taxonomy projection</span>
              <strong>{formatCheckpointEstimate(projection.estimated_checkpoints_to_clear_taxonomy)}</strong>
              <small>{`${projectionStatusLabel(projection.taxonomy_clearance_status)} / pace ${projection.blocked_taxonomy_delta_per_checkpoint >= 0 ? "+" : ""}${projection.blocked_taxonomy_delta_per_checkpoint}`}</small>
            </div>
            <div className="detail-data-card">
              <span>1500 gap projection</span>
              <strong>{formatCheckpointEstimate(projection.estimated_checkpoints_to_close_ready_gap)}</strong>
              <small>{`${projectionStatusLabel(projection.phase1500_gap_status)} / pace ${projection.remaining_gap_delta_per_checkpoint >= 0 ? "+" : ""}${projection.remaining_gap_delta_per_checkpoint}`}</small>
            </div>
          </div>
        </>
      ) : null}

      {weeklyScorecard ? (
        <>
          <div className="longterm-policy-line">
            <StatusBadge tone="info">Weekly scorecard</StatusBadge>
            <span>{`${weeklyScorecard.recent_week_count} tracked weeks`}</span>
            <span>{`busy ${weeklyScorecard.busiest_week_key || "--"} / ready ${weeklyScorecard.strongest_ready_week_key || "--"} / taxonomy ${weeklyScorecard.strongest_taxonomy_week_key || "--"}`}</span>
          </div>
          <div className="summary-grid">
            <div className="detail-data-card">
              <span>Busiest week</span>
              <strong>{weeklyScorecard.busiest_week_key || "--"}</strong>
              <small>{`match leader ${weeklyScorecard.strongest_match_week_key || "--"}`}</small>
            </div>
            <div className="detail-data-card">
              <span>Ready leader</span>
              <strong>{weeklyScorecard.strongest_ready_week_key || "--"}</strong>
              <small>{`taxonomy leader ${weeklyScorecard.strongest_taxonomy_week_key || "--"}`}</small>
            </div>
          </div>
          <div className="table-shell research-lab-table-shell">
            <table className="longterm-table">
              <thead>
                <tr>
                  <th>Week</th>
                  <th>Status</th>
                  <th>Applies</th>
                  <th>Batch exports</th>
                  <th>Rows</th>
                  <th>Ready delta</th>
                  <th>Taxonomy delta</th>
                  <th>Audited avg</th>
                  <th>Top suggestion</th>
                  <th>Top batch</th>
                </tr>
              </thead>
              <tbody>
                {weeklyScorecard.weeks.map((row) => (
                  <tr key={row.week_key}>
                    <td>{row.week_key}</td>
                    <td>
                      <StatusBadge tone={weeklyStatusTone(row.status)}>{weeklyStatusLabel(row.status)}</StatusBadge>
                    </td>
                    <td>{row.mapping_apply_count}</td>
                    <td>{row.batch_export_count}</td>
                    <td>{row.exported_row_count}</td>
                    <td>{row.ready_now_delta_sum}</td>
                    <td>{row.blocked_taxonomy_delta_sum}</td>
                    <td>{typeof row.audited_match_rate_delta_avg === "number" ? `${Math.round(row.audited_match_rate_delta_avg * 100)}%` : "--"}</td>
                    <td>{row.top_suggestion_type ? mappingSuggestionTypeLabel(row.top_suggestion_type) : "--"}</td>
                    <td>{row.top_batch_key ? phase1500BatchLabel(row.top_batch_key) : "--"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : null}

      {comboLeaderboard ? (
        <>
          <div className="longterm-policy-line">
            <StatusBadge tone="info">Weekly combo leaderboard</StatusBadge>
            <span>{`${comboLeaderboard.leader_count} tracked combos`}</span>
            <span>{`ready ${comboLeaderboard.strongest_ready_combo_key || "--"} / taxonomy ${comboLeaderboard.strongest_taxonomy_combo_key || "--"} / match ${comboLeaderboard.strongest_match_combo_key || "--"}`}</span>
          </div>
          <div className="summary-grid">
            <div className="detail-data-card">
              <span>Recommended combo</span>
              <strong>{comboLeaderboard.recommended_combo_key || "--"}</strong>
              <small>{comboLeaderboard.recommended_combo_reason}</small>
            </div>
            <div className="detail-data-card">
              <span>Best match combo</span>
              <strong>{comboLeaderboard.strongest_match_combo_key || "--"}</strong>
              <small>{`ready ${comboLeaderboard.strongest_ready_combo_key || "--"}`}</small>
            </div>
            <div className="detail-data-card">
              <span>Calibration leaders</span>
              <strong>{comboLeaderboard.best_calibrated_combo_key || "--"}</strong>
              <small>{`worst ${comboLeaderboard.worst_calibrated_combo_key || "--"}`}</small>
            </div>
          </div>
          <div className="table-shell research-lab-table-shell">
            <table className="longterm-table">
              <thead>
                <tr>
                  <th>Combo</th>
                  <th>Status</th>
                  <th>Calibration</th>
                  <th>Weeks</th>
                  <th>Activity</th>
                  <th>Ready delta</th>
                  <th>Taxonomy delta</th>
                  <th>Audited avg</th>
                </tr>
              </thead>
              <tbody>
                {comboLeaderboard.combos.map((row) => (
                  <tr key={row.combo_key}>
                    <td>
                      <div className="research-lab-item-title">
                        <strong>{row.combo_key}</strong>
                        <span>{`${row.suggestion_type ? mappingSuggestionTypeLabel(row.suggestion_type) : "no suggestion"} / ${
                          row.batch_key ? phase1500BatchLabel(row.batch_key) : "no batch"
                        }`}</span>
                      </div>
                    </td>
                    <td>
                      <StatusBadge tone={weeklyStatusTone(row.status)}>{weeklyStatusLabel(row.status)}</StatusBadge>
                    </td>
                    <td>
                      <div className="research-lab-item-title">
                        <span>{row.latest_calibration_status ? playbookCalibrationStatusLabel(row.latest_calibration_status) : "--"}</span>
                        <span>{`score ${row.calibration_score}`}</span>
                      </div>
                    </td>
                    <td>{row.week_count}</td>
                    <td>{row.activity_count}</td>
                    <td>{row.ready_now_delta_sum}</td>
                    <td>{row.blocked_taxonomy_delta_sum}</td>
                    <td>{typeof row.audited_match_rate_delta_avg === "number" ? `${Math.round(row.audited_match_rate_delta_avg * 100)}%` : "--"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : (
        <div className="longterm-mini-row">
          <span>No weekly combo leaderboard is available yet.</span>
        </div>
      )}

      {playbook ? (
        <>
          <div className="longterm-policy-line">
            <StatusBadge tone={playbookStatusTone(playbook.playbook_status)}>{playbookStatusLabel(playbook.playbook_status)}</StatusBadge>
            <span>{playbook.recommended_combo_reason}</span>
          </div>
          <div className="summary-grid">
            <div className="detail-data-card">
              <span>Weekly playbook</span>
              <strong>{playbook.recommended_combo_key || "--"}</strong>
              <small>{`${playbook.target_suggestion_type ? mappingSuggestionTypeLabel(playbook.target_suggestion_type) : "--"} / ${
                playbook.target_batch_key ? phase1500BatchLabel(playbook.target_batch_key) : "--"
              }`}</small>
            </div>
            <div className="detail-data-card">
              <span>Suggested volume</span>
              <strong>{`apply ${playbook.target_mapping_apply_count} / batch ${playbook.target_batch_export_count}`}</strong>
              <small>{`rows ${playbook.target_exported_row_count}`}</small>
            </div>
            <div className="detail-data-card">
              <span>Expected effect</span>
              <strong>{typeof playbook.expected_audited_match_rate_delta_avg === "number" ? `${Math.round(playbook.expected_audited_match_rate_delta_avg * 100)}%` : "--"}</strong>
              <small>{`ready ${playbook.expected_ready_now_delta_per_week ?? "--"} / taxonomy ${playbook.expected_blocked_taxonomy_delta_per_week ?? "--"}`}</small>
            </div>
            <div className="detail-data-card">
              <span>Calibration note</span>
              <strong>{playbook.calibration_status ? playbookCalibrationStatusLabel(playbook.calibration_status) : "--"}</strong>
              <small>{playbook.calibration_note}</small>
            </div>
          </div>
          <div className="longterm-mini-list">
            {playbook.playbook_steps.map((step, index) => (
              <div key={`playbook-step-${index}`} className="longterm-mini-row">
                <strong>{`Play ${index + 1}`}</strong>
                <span>{step}</span>
              </div>
            ))}
          </div>
        </>
      ) : (
        <div className="longterm-mini-row">
          <span>No weekly playbook is available yet.</span>
        </div>
      )}

      {playbookCalibration ? (
        <>
          <div className="longterm-policy-line">
            <StatusBadge tone={playbookCalibrationStatusTone(playbookCalibration.status)}>{playbookCalibrationStatusLabel(playbookCalibration.status)}</StatusBadge>
            <span>{`Playbook calibration / baseline ${playbookCalibration.baseline_combo_key || "--"} / ${formatDateTime(playbookCalibration.baseline_snapshot_at)}`}</span>
          </div>
          <div className="summary-grid">
            <div className="detail-data-card">
              <span>Playbook calibration</span>
              <strong>{playbookCalibrationStatusLabel(playbookCalibration.status)}</strong>
              <small>{`${formatDateTime(playbookCalibration.baseline_snapshot_at)} -> ${formatDateTime(playbookCalibration.comparison_snapshot_at)}`}</small>
            </div>
            <div className="detail-data-card">
              <span>Ready delta</span>
              <strong>{typeof playbookCalibration.actual_ready_now_delta === "number" ? `${playbookCalibration.actual_ready_now_delta >= 0 ? "+" : ""}${playbookCalibration.actual_ready_now_delta}` : "--"}</strong>
              <small>{`expected ${
                typeof playbookCalibration.expected_ready_now_delta === "number"
                  ? `${playbookCalibration.expected_ready_now_delta >= 0 ? "+" : ""}${playbookCalibration.expected_ready_now_delta}`
                  : "--"
              }`}</small>
            </div>
            <div className="detail-data-card">
              <span>Taxonomy delta</span>
              <strong>{typeof playbookCalibration.actual_blocked_taxonomy_delta === "number" ? `${playbookCalibration.actual_blocked_taxonomy_delta >= 0 ? "+" : ""}${playbookCalibration.actual_blocked_taxonomy_delta}` : "--"}</strong>
              <small>{`expected ${
                typeof playbookCalibration.expected_blocked_taxonomy_delta === "number"
                  ? `${playbookCalibration.expected_blocked_taxonomy_delta >= 0 ? "+" : ""}${playbookCalibration.expected_blocked_taxonomy_delta}`
                  : "--"
              }`}</small>
            </div>
            <div className="detail-data-card">
              <span>Audited delta</span>
              <strong>{typeof playbookCalibration.actual_audited_match_rate_delta === "number" ? `${playbookCalibration.actual_audited_match_rate_delta >= 0 ? "+" : ""}${Math.round(playbookCalibration.actual_audited_match_rate_delta * 100)}%` : "--"}</strong>
              <small>{`expected ${
                typeof playbookCalibration.expected_audited_match_rate_delta === "number"
                  ? `${playbookCalibration.expected_audited_match_rate_delta >= 0 ? "+" : ""}${Math.round(playbookCalibration.expected_audited_match_rate_delta * 100)}%`
                  : "--"
              }`}</small>
            </div>
          </div>
        </>
      ) : (
        <div className="longterm-mini-row">
          <span>No playbook calibration is available yet.</span>
        </div>
      )}

      {weeklyMix ? (
        <>
          <div className="longterm-policy-line">
            <StatusBadge tone="info">Weekly operating mix</StatusBadge>
            <span>최근 주간 이력에서 지금 focus에 가장 잘 맞았던 suggestion/batch 조합만 따로 뽑아 보여줍니다.</span>
          </div>
          <div className="longterm-policy-line">
            <StatusBadge tone={weeklyMixStatusTone(weeklyMix.combo_status)}>{weeklyMixStatusLabel(weeklyMix.combo_status)}</StatusBadge>
            <span>{weeklyMix.rationale}</span>
          </div>
          <div className="summary-grid">
            <div className="detail-data-card">
              <span>Source week</span>
              <strong>{weeklyMix.source_week_key || "--"}</strong>
              <small>{weeklyMix.source_week_status ? weeklyStatusLabel(weeklyMix.source_week_status) : "--"}</small>
            </div>
            <div className="detail-data-card">
              <span>Suggested lever</span>
              <strong>{weeklyMix.recommended_suggestion_type ? mappingSuggestionTypeLabel(weeklyMix.recommended_suggestion_type) : "--"}</strong>
              <small>{`apply ${weeklyMix.mapping_apply_count} / activity ${weeklyMix.activity_count}`}</small>
            </div>
            <div className="detail-data-card">
              <span>Suggested batch</span>
              <strong>{weeklyMix.recommended_batch_key ? phase1500BatchLabel(weeklyMix.recommended_batch_key) : "--"}</strong>
              <small>{`ready ${weeklyMix.ready_now_delta_sum} / taxonomy ${weeklyMix.blocked_taxonomy_delta_sum}`}</small>
            </div>
          </div>
        </>
      ) : null}

      {effectiveActionSummary ? (
        <>
          <div className="longterm-policy-line">
            <StatusBadge tone={mappingFocusTone(effectiveActionSummary.current_focus)}>{mappingFocusLabel(effectiveActionSummary.current_focus)}</StatusBadge>
            <span>{effectiveActionSummary.current_focus_reason}</span>
            <span>{effectiveActionSummary.intake_reason || "no issuer-clear intake blocker is visible yet"}</span>
            <span>{effectiveActionSummary.fast_path_audit_reason || "no issuer-clear fast-path audit reason is visible yet"}</span>
          </div>
          <div className="summary-grid">
            <div className="detail-data-card">
              <span>Issuer-clear intake</span>
              <strong>{effectiveActionSummary.intake_focus_label || formatOfficialIntakeFocusLabel(effectiveActionSummary.intake_focus)}</strong>
              <small>{effectiveActionSummary.intake_next_step || "No issuer-clear intake guidance yet"}</small>
            </div>
            <div className="detail-data-card">
              <span>Next official workbench</span>
              <strong>{officialNextWorkbenchLabel}</strong>
              <small>{officialFilingBlockerLabel}</small>
            </div>
            <div className="detail-data-card">
              <span>Workbench surface</span>
              <strong>{officialWorkbenchSurfaceLabel || "--"}</strong>
              <small>{formatOfficialWorkbenchScopeLabel(officialWorkbenchScope)}</small>
              {officialWorkbenchRoute ? <Link to={officialWorkbenchRoute}>Open workbench</Link> : null}
            </div>
            <div className="detail-data-card">
              <span>Official lanes</span>
              <strong>{officialLaneStatusSummary || "--"}</strong>
              <small>{officialLaneNextStepSummary || "No official lane next step is visible yet"}</small>
            </div>
            <div className="detail-data-card">
              <span>External gate</span>
              <strong>
                {officialExternalGateLabel
                  ? `${officialExternalGateLabel} ${formatOfficialExternalGateStatusLabel(officialExternalGateStatus)}`
                  : "--"}
              </strong>
              <small>{officialExternalGateReason || officialExternalGateNextStep || "No external config gate is visible yet"}</small>
            </div>
              <div className="detail-data-card">
                <span>Official source readiness</span>
                <strong>
                  {sourceReadinessLead
                    ? `${sourceReadinessLead.sourceName} ${formatOfficialSourceReadinessStatusLabel(sourceReadinessLead.status)}`
                    : "--"}
                </strong>
                <small>{sourceReadinessSummary}</small>
              </div>
              <div className="detail-data-card">
                <span>Saved raw queue</span>
                <strong>{formatSavedRawQueueRepairStatusLabel(savedRawQueueRepairStatus)}</strong>
                <small>{formatSavedRawQueueRepairReason(savedRawQueueRepairStatus)}</small>
              </div>
              <div className="detail-data-card">
                <span>Saved official evidence</span>
                <strong>{formatSavedEvidenceRepairStatusLabel(savedEvidenceRepairStatus)}</strong>
                <small>{formatSavedEvidenceRepairReason(savedEvidenceRepairStatus)}</small>
              </div>
              <div className="detail-data-card">
                <span>Fast-path audit</span>
                <strong>{effectiveActionSummary.fast_path_audit_focus ? issuerClearTopicShortLabel(effectiveActionSummary.fast_path_audit_focus.topic_key) : "--"}</strong>
              <small>
                {effectiveActionSummary.fast_path_audit_focus
                  ? `pending ${effectiveActionSummary.fast_path_audit_focus.pending_count} / exact ${effectiveActionSummary.fast_path_audit_focus.exact_count} / alias ${effectiveActionSummary.fast_path_audit_focus.alias_count}`
                  : "No fast-path audit batch yet"}
              </small>
            </div>
            <div className="detail-data-card">
              <span>Best ready-now lever</span>
              <strong>{effectiveActionSummary.best_ready_now_lever ? mappingSuggestionTypeLabel(effectiveActionSummary.best_ready_now_lever.suggestion_type) : "--"}</strong>
              <small>
                {effectiveActionSummary.best_ready_now_lever
                  ? `apply ${effectiveActionSummary.best_ready_now_lever.apply_count} / delta ${effectiveActionSummary.best_ready_now_lever.ready_now_delta_sum ?? 0}`
                  : "No positive ready-now mover yet"}
              </small>
            </div>
            <div className="detail-data-card">
              <span>Best taxonomy reducer</span>
              <strong>{effectiveActionSummary.best_taxonomy_reducer ? mappingSuggestionTypeLabel(effectiveActionSummary.best_taxonomy_reducer.suggestion_type) : "--"}</strong>
              <small>
                {effectiveActionSummary.best_taxonomy_reducer
                  ? `apply ${effectiveActionSummary.best_taxonomy_reducer.apply_count} / delta ${effectiveActionSummary.best_taxonomy_reducer.blocked_taxonomy_delta_sum ?? 0}`
                  : "No taxonomy reducer yet"}
              </small>
            </div>
            <div className="detail-data-card">
              <span>Best audited-gain lever</span>
              <strong>{effectiveActionSummary.best_audited_gain_lever ? mappingSuggestionTypeLabel(effectiveActionSummary.best_audited_gain_lever.suggestion_type) : "--"}</strong>
              <small>
                {effectiveActionSummary.best_audited_gain_lever
                  ? `apply ${effectiveActionSummary.best_audited_gain_lever.apply_count} / delta ${
                      typeof effectiveActionSummary.best_audited_gain_lever.audited_match_rate_delta_avg === "number"
                        ? `${Math.round(effectiveActionSummary.best_audited_gain_lever.audited_match_rate_delta_avg * 100)}%`
                        : "--"
                    }`
                  : "No audited-gain leader yet"}
              </small>
            </div>
          </div>
        </>
      ) : null}

      {trend ? (
        <>
          <div className="longterm-policy-line">
            <StatusBadge tone={trendTone}>{`Trend ${trend.status}`}</StatusBadge>
            <span>{`${trend.checkpoint_count} checkpoints / ${formatDateTime(trend.first_snapshot_at)} -> ${formatDateTime(trend.latest_snapshot_at)}`}</span>
            <span>Read this as the operator trend line for match quality and staged 1500 readiness, not as a live execution signal.</span>
          </div>
          <div className="summary-grid">
            <div className="detail-data-card">
              <span>Audited trend</span>
              <strong>{trendPctDelta(trend.delta.audited_match_rate)}</strong>
              <small>{`${typeof trend.first.audited_match_rate === "number" ? Math.round(trend.first.audited_match_rate * 100) : "--"}% -> ${typeof trend.latest.audited_match_rate === "number" ? Math.round(trend.latest.audited_match_rate * 100) : "--"}%`}</small>
            </div>
            <div className="detail-data-card">
              <span>Coverage trend</span>
              <strong>{trendPctDelta(trend.delta.reviewed_coverage_rate)}</strong>
              <small>{`${typeof trend.first.reviewed_coverage_rate === "number" ? Math.round(trend.first.reviewed_coverage_rate * 100) : "--"}% -> ${typeof trend.latest.reviewed_coverage_rate === "number" ? Math.round(trend.latest.reviewed_coverage_rate * 100) : "--"}%`}</small>
            </div>
            <div className="detail-data-card">
              <span>Issuer-clear bridge trend</span>
              <strong>{trendPctDelta(trend.delta.issuer_clear_bridge_rate)}</strong>
              <small>{`${typeof trend.first.issuer_clear_bridge_rate === "number" ? Math.round(trend.first.issuer_clear_bridge_rate * 100) : "--"}% -> ${typeof trend.latest.issuer_clear_bridge_rate === "number" ? Math.round(trend.latest.issuer_clear_bridge_rate * 100) : "--"}%`}</small>
              <small>{`exact ${trend.first.issuer_clear_exact_code_count} -> ${trend.latest.issuer_clear_exact_code_count} / alias ${trend.first.issuer_clear_alias_match_count} -> ${trend.latest.issuer_clear_alias_match_count} / review ${trend.first.issuer_clear_still_review_count} -> ${trend.latest.issuer_clear_still_review_count}`}</small>
            </div>
            <div className="detail-data-card">
              <span>1500 ready trend</span>
              <strong>{trendCountDelta(trend.delta.phase1500_ready_now_count)}</strong>
              <small>{`${trend.first.phase1500_ready_now_count} -> ${trend.latest.phase1500_ready_now_count}`}</small>
            </div>
            <div className="detail-data-card">
              <span>1500 taxonomy trend</span>
              <strong>{trendCountDelta(trend.delta.phase1500_blocked_taxonomy_count)}</strong>
              <small>{`${trend.first.phase1500_blocked_taxonomy_count} -> ${trend.latest.phase1500_blocked_taxonomy_count}`}</small>
            </div>
            <div className="detail-data-card">
              <span>1500 gap trend</span>
              <strong>{trendCountDelta(trend.delta.phase1500_remaining_gap_after_ready_now)}</strong>
              <small>{`${trend.first.phase1500_remaining_gap_after_ready_now} -> ${trend.latest.phase1500_remaining_gap_after_ready_now}`}</small>
            </div>
            <div className="detail-data-card">
              <span>Target line</span>
              <strong>{`${Math.round(trend.target_match_rate * 100)}%`}</strong>
              <small>{trend.status === "improving" ? "moving in the right direction" : trend.status === "worsening" ? "quality or readiness slipped" : "trend still mixed or flat"}</small>
            </div>
          </div>
        </>
      ) : null}

      <div className="summary-grid">
        <div className="detail-data-card">
          <span>Audited match rate</span>
          <strong>{typeof audit.audited_match_rate === "number" ? `${Math.round(audit.audited_match_rate * 100)}%` : "--"}</strong>
          <small>{`target ${Math.round(audit.target_match_rate * 100)}%`}</small>
        </div>
        <div className="detail-data-card">
          <span>Reviewed coverage</span>
          <strong>{typeof audit.reviewed_coverage_rate === "number" ? `${Math.round(audit.reviewed_coverage_rate * 100)}%` : "--"}</strong>
          <small>{`${audit.reviewed_count} / ${audit.reviewed_count + audit.unreviewed_count}`}</small>
        </div>
        <div className="detail-data-card">
          <span>Previous audited</span>
          <strong>{typeof audit.previous_audited_match_rate === "number" ? `${Math.round(audit.previous_audited_match_rate * 100)}%` : "--"}</strong>
          <small>{audit.previous_snapshot_at ? formatDateTime(audit.previous_snapshot_at) : "No earlier checkpoint"}</small>
        </div>
        <div className="detail-data-card">
          <span>Delta vs prev</span>
          <strong>{auditedRateDeltaLabel}</strong>
          <small>{`coverage ${coverageDeltaLabel}`}</small>
        </div>
        <div className="detail-data-card">
          <span>Confirmed</span>
          <strong>{audit.confirmed_count}</strong>
          <small>{`${audit.confirmed_count_delta && audit.confirmed_count_delta > 0 ? "+" : ""}${audit.confirmed_count_delta ?? 0} vs prev`}</small>
        </div>
        <div className="detail-data-card">
          <span>Rejected</span>
          <strong>{audit.rejected_count}</strong>
          <small>{`${audit.rejected_count_delta && audit.rejected_count_delta > 0 ? "+" : ""}${audit.rejected_count_delta ?? 0} vs prev`}</small>
        </div>
        <div className="detail-data-card">
          <span>Needs taxonomy update</span>
          <strong>{audit.needs_taxonomy_update_count}</strong>
          <small>{`${audit.needs_taxonomy_update_count_delta && audit.needs_taxonomy_update_count_delta > 0 ? "+" : ""}${audit.needs_taxonomy_update_count_delta ?? 0} vs prev`}</small>
        </div>
        <div className="detail-data-card">
          <span>Target</span>
          <strong>{audit.target_met ? "met" : "not met"}</strong>
          <small>{audit.latest_snapshot_at ? `latest ${formatDateTime(audit.latest_snapshot_at)}` : audit.target_met ? "reviewed matches are above threshold" : "operator audit still below goal"}</small>
        </div>
      </div>

      <div className="table-shell research-lab-table-shell">
        <table className="longterm-table">
          <thead>
            <tr>
              <th>Method</th>
              <th>Total</th>
              <th>Reviewed</th>
              <th>Match</th>
              <th>Rejected</th>
              <th>Taxonomy update</th>
              <th>Audited rate</th>
            </tr>
          </thead>
          <tbody>
            {audit.method_breakdown.map((row) => (
              <tr key={row.mapping_method}>
                <td>{mappingMethodLabel(row.mapping_method)}</td>
                <td>{row.total_count}</td>
                <td>{row.reviewed_count}</td>
                <td>{row.confirmed_count}</td>
                <td>{row.rejected_count}</td>
                <td>{row.needs_taxonomy_update_count}</td>
                <td>{typeof row.audited_match_rate === "number" ? `${Math.round(row.audited_match_rate * 100)}%` : "--"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div id="research-lab-mapping-pipeline-scorecard">
        <div className="longterm-policy-line">
          <StatusBadge tone="info">Pipeline scorecard</StatusBadge>
          <span>Compare which collect/classify pipeline is actually helping reviewed match quality.</span>
        </div>
        {audit.pipeline_breakdown.length ? (
          <div className="table-shell research-lab-table-shell">
            <table className="longterm-table">
              <thead>
                <tr>
                  <th>Pipeline</th>
                  <th>Total</th>
                  <th>Reviewed</th>
                  <th>Match</th>
                  <th>Rejected</th>
                  <th>Taxonomy update</th>
                  <th>Audited rate</th>
                </tr>
              </thead>
              <tbody>
                {audit.pipeline_breakdown.map((row) => (
                  <tr key={row.pipeline_key}>
                    <td>
                      <div className="research-lab-item-title">
                        <strong>{row.pipeline_key}</strong>
                        <span>{`${collectorModeLabel(row.collector_mode)} / ${classifierModeLabel(row.classifier_mode)}`}</span>
                      </div>
                    </td>
                    <td>{row.total_count}</td>
                    <td>{row.reviewed_count}</td>
                    <td>{row.confirmed_count}</td>
                    <td>{row.rejected_count}</td>
                    <td>{row.needs_taxonomy_update_count}</td>
                    <td>{typeof row.audited_match_rate === "number" ? `${Math.round(row.audited_match_rate * 100)}%` : "--"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="longterm-policy-line">
            <StatusBadge tone="muted">Pipeline scorecard</StatusBadge>
            <span>No pipeline breakdown is available yet.</span>
            <span>The current live queue window has no reviewed pipeline audit rows to score yet.</span>
          </div>
        )}

        {pipelineSummary ? (
          <>
          <div className="longterm-policy-line">
            <StatusBadge tone={pipelineFitTone(pipelineSummary.recommended_pipeline_status)}>Pipeline operator summary</StatusBadge>
            <span>{pipelineSummary.recommended_reason}</span>
          </div>
          <div className="summary-grid">
            <div className="detail-data-card">
              <span>Recommended pipeline</span>
              <strong>{pipelineSummary.recommended_pipeline_key || "--"}</strong>
              <small>{pipelineFitLabel(pipelineSummary.recommended_pipeline_status)}</small>
            </div>
            <div className="detail-data-card">
              <span>Best match pipeline</span>
              <strong>{pipelineSummary.best_match_pipeline_key || "--"}</strong>
              <small>{pipelineSummary.most_reviewed_pipeline_key ? `most reviewed ${pipelineSummary.most_reviewed_pipeline_key}` : "No reviewed leader yet"}</small>
            </div>
            <div className="detail-data-card">
              <span>Review debt pipeline</span>
              <strong>{pipelineSummary.highest_review_debt_pipeline_key || "--"}</strong>
              <small>{pipelineSummary.highest_review_debt_pipeline_key ? "Largest unreviewed queue" : "No unreviewed debt leader"}</small>
            </div>
            <div className="detail-data-card">
              <span>Taxonomy pressure</span>
              <strong>{pipelineSummary.highest_taxonomy_pressure_pipeline_key || "--"}</strong>
              <small>{mappingFocusLabel(pipelineSummary.current_focus)}</small>
            </div>
          </div>
          <div className="longterm-mini-list">
            {pipelineSummary.pipelines.map((row) => (
              <div key={`pipeline-summary-${row.pipeline_key}`} className="longterm-mini-row">
                <strong>{row.pipeline_key}</strong>
                <span>
                  <StatusBadge tone={pipelineFitTone(row.fit_status)}>{pipelineFitLabel(row.fit_status)}</StatusBadge>
                </span>
                <span>{`${collectorModeLabel(row.collector_mode)} / ${classifierModeLabel(row.classifier_mode)}`}</span>
                <span>{`coverage ${typeof row.reviewed_coverage_rate === "number" ? `${Math.round(row.reviewed_coverage_rate * 100)}%` : "--"} / reviewed ${row.reviewed_count} / unreviewed ${row.unreviewed_count}`}</span>
                <span>{`reject ${typeof row.rejection_rate === "number" ? `${Math.round(row.rejection_rate * 100)}%` : "--"} / taxonomy ${typeof row.taxonomy_update_rate === "number" ? `${Math.round(row.taxonomy_update_rate * 100)}%` : "--"} / score ${row.priority_score}`}</span>
              </div>
            ))}
          </div>
          </>
        ) : (
          <div className="longterm-policy-line">
            <StatusBadge tone="muted">Pipeline operator summary</StatusBadge>
            <span>No pipeline operator summary is available yet.</span>
            <span>Need reviewed pipeline audit rows before ranking operator lanes.</span>
          </div>
        )}

        {pipelineLeaderboard ? (
          <>
          <div className="longterm-policy-line">
            <StatusBadge tone="info">Pipeline weekly leaderboard</StatusBadge>
            <span>{`${pipelineLeaderboard.tracked_week_count} tracked weeks / ${pipelineLeaderboard.pipeline_count} pipelines`}</span>
            <span>{pipelineLeaderboard.recommended_reason}</span>
          </div>
          <div className="summary-grid">
            <div className="detail-data-card">
              <span>Recommended pipeline</span>
              <strong>{pipelineLeaderboard.recommended_pipeline_key || "--"}</strong>
              <small>{pipelineFitLabel(pipelineLeaderboard.recommended_pipeline_status)}</small>
            </div>
            <div className="detail-data-card">
              <span>Best match pipeline</span>
              <strong>{pipelineLeaderboard.best_match_pipeline_key || "--"}</strong>
              <small>{pipelineLeaderboard.highest_coverage_pipeline_key ? `coverage ${pipelineLeaderboard.highest_coverage_pipeline_key}` : "No coverage leader yet"}</small>
            </div>
            <div className="detail-data-card">
              <span>Review debt pipeline</span>
              <strong>{pipelineLeaderboard.highest_review_debt_pipeline_key || "--"}</strong>
              <small>{pipelineLeaderboard.highest_taxonomy_pressure_pipeline_key ? `taxonomy ${pipelineLeaderboard.highest_taxonomy_pressure_pipeline_key}` : "No taxonomy pressure leader"}</small>
            </div>
          </div>
          <div className="table-shell research-lab-table-shell">
            <table className="longterm-table">
              <thead>
                <tr>
                  <th>Pipeline</th>
                  <th>Fit</th>
                  <th>Weeks</th>
                  <th>Avg audited</th>
                  <th>Coverage</th>
                  <th>Reject</th>
                  <th>Taxonomy</th>
                  <th>Avg unreviewed</th>
                </tr>
              </thead>
              <tbody>
                {pipelineLeaderboard.pipelines.map((row) => (
                  <tr key={row.pipeline_key}>
                    <td>
                      <div className="research-lab-item-title">
                        <strong>{row.pipeline_key}</strong>
                        <span>{`${collectorModeLabel(row.collector_mode)} / ${classifierModeLabel(row.classifier_mode)}`}</span>
                      </div>
                    </td>
                    <td>
                      <StatusBadge tone={pipelineFitTone(row.fit_status)}>{pipelineFitLabel(row.fit_status)}</StatusBadge>
                    </td>
                    <td>{row.week_count}</td>
                    <td>{typeof row.avg_audited_match_rate === "number" ? `${Math.round(row.avg_audited_match_rate * 100)}%` : "--"}</td>
                    <td>{typeof row.reviewed_coverage_rate === "number" ? `${Math.round(row.reviewed_coverage_rate * 100)}%` : "--"}</td>
                    <td>{typeof row.rejection_rate === "number" ? `${Math.round(row.rejection_rate * 100)}%` : "--"}</td>
                    <td>{typeof row.taxonomy_update_rate === "number" ? `${Math.round(row.taxonomy_update_rate * 100)}%` : "--"}</td>
                    <td>{row.avg_unreviewed_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          </>
        ) : (
          <div className="longterm-policy-line">
            <StatusBadge tone="muted">Pipeline weekly leaderboard</StatusBadge>
            <span>No pipeline weekly leaderboard is available yet.</span>
            <span>Track at least one reviewed pipeline checkpoint before comparing weekly lane quality.</span>
          </div>
        )}
      </div>

      <div id="research-lab-mapping-pipeline-combo">
        {pipelineComboLeaderboard ? (
          <>
          <div className="longterm-policy-line">
            <StatusBadge tone="info">Pipeline-combo leaderboard</StatusBadge>
            <span>{`${pipelineComboLeaderboard.tracked_week_count} tracked weeks / ${pipelineComboLeaderboard.pair_count} pairs`}</span>
            <span>{pipelineComboLeaderboard.recommended_reason}</span>
          </div>
          <div className="summary-grid">
            <div className="detail-data-card">
              <span>Recommended pair</span>
              <strong>{pipelineComboLeaderboard.recommended_combo_pipeline_key || "--"}</strong>
              <small>{pipelineComboLeaderboard.best_calibrated_combo_pipeline_key ? `best calibrated ${pipelineComboLeaderboard.best_calibrated_combo_pipeline_key}` : "No calibrated pair leader yet"}</small>
            </div>
            <div className="detail-data-card">
              <span>Best match pair</span>
              <strong>{pipelineComboLeaderboard.best_match_combo_pipeline_key || "--"}</strong>
              <small>{pipelineComboLeaderboard.highest_taxonomy_pressure_combo_pipeline_key ? `taxonomy ${pipelineComboLeaderboard.highest_taxonomy_pressure_combo_pipeline_key}` : "No taxonomy pressure pair"}</small>
            </div>
            <div className="detail-data-card">
              <span>Review debt pair</span>
              <strong>{pipelineComboLeaderboard.highest_review_debt_combo_pipeline_key || "--"}</strong>
              <small>{mappingFocusLabel(pipelineComboLeaderboard.current_focus)}</small>
            </div>
            <div className="detail-data-card">
              <span>Selection mode</span>
              <strong>{pipelineComboSelectionLabel(pipelineComboLeaderboard.selection_mode)}</strong>
              <small>{pipelineComboLeaderboard.selection_reason}</small>
            </div>
          </div>
          <div className="table-shell research-lab-table-shell">
            <table className="longterm-table">
              <thead>
                <tr>
                  <th>Pair</th>
                  <th>Calibration</th>
                  <th>Weeks</th>
                  <th>Avg audited</th>
                  <th>Coverage</th>
                  <th>Reject</th>
                  <th>Taxonomy</th>
                  <th>Avg unreviewed</th>
                </tr>
              </thead>
              <tbody>
                {pipelineComboLeaderboard.pairs.map((row) => (
                  <tr key={row.combo_pipeline_key}>
                    <td>
                      <div className="research-lab-item-title">
                        <strong>{row.combo_pipeline_key}</strong>
                        <span>{`${row.combo_key} / ${collectorModeLabel(row.collector_mode)} / ${classifierModeLabel(row.classifier_mode)}`}</span>
                      </div>
                    </td>
                    <td>
                      <div className="research-lab-item-title">
                        <span>{row.effective_calibration_status ? `${row.effective_calibration_source === "pair" ? "pair" : "combo"} ${playbookCalibrationStatusLabel(row.effective_calibration_status)}` : "--"}</span>
                        <span>{`active ${row.effective_calibration_score} / pair ${row.pair_calibration_score} / combo ${row.combo_calibration_score}`}</span>
                      </div>
                    </td>
                    <td>{row.week_count}</td>
                    <td>{typeof row.avg_audited_match_rate === "number" ? `${Math.round(row.avg_audited_match_rate * 100)}%` : "--"}</td>
                    <td>{typeof row.reviewed_coverage_rate === "number" ? `${Math.round(row.reviewed_coverage_rate * 100)}%` : "--"}</td>
                    <td>{typeof row.rejection_rate === "number" ? `${Math.round(row.rejection_rate * 100)}%` : "--"}</td>
                    <td>{typeof row.taxonomy_update_rate === "number" ? `${Math.round(row.taxonomy_update_rate * 100)}%` : "--"}</td>
                    <td>{row.avg_unreviewed_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          </>
        ) : (
          <div className="longterm-policy-line">
            <StatusBadge tone="muted">Pipeline-combo leaderboard</StatusBadge>
            <span>No pipeline-combo leaderboard is available yet.</span>
            <span>Selection mode will appear after at least one combo-pipeline pair is tracked.</span>
          </div>
        )}
      </div>

      <div id="research-lab-mapping-pipeline-playbook">
        {pipelineComboPlaybook ? (
          <>
          <div className="longterm-policy-line">
            <StatusBadge tone={playbookStatusTone(pipelineComboPlaybook.playbook_status)}>Pipeline-combo playbook</StatusBadge>
            <span>{pipelineComboPlaybook.recommended_reason}</span>
          </div>
          <div className="summary-grid">
            <div className="detail-data-card">
              <span>Recommended pair</span>
              <strong>{pipelineComboPlaybook.recommended_combo_pipeline_key || "--"}</strong>
              <small>{`${pipelineComboPlaybook.target_combo_key || "--"} / ${pipelineComboPlaybook.target_pipeline_key || "--"}`}</small>
            </div>
            <div className="detail-data-card">
              <span>Pipeline lane</span>
              <strong>{`${collectorModeLabel(pipelineComboPlaybook.target_collector_mode)} / ${classifierModeLabel(pipelineComboPlaybook.target_classifier_mode)}`}</strong>
              <small>{pipelineComboPlaybook.target_suggestion_type ? `${mappingSuggestionTypeLabel(pipelineComboPlaybook.target_suggestion_type)} / ${pipelineComboPlaybook.target_batch_key ? phase1500BatchLabel(pipelineComboPlaybook.target_batch_key) : "no batch"}` : "research-only lane"}</small>
            </div>
            <div className="detail-data-card">
              <span>Selection mode</span>
              <strong>{pipelineComboSelectionLabel(pipelineComboPlaybook.selection_mode)}</strong>
              <small>{pipelineComboPlaybook.calibration_override_applied ? `focus ${pipelineComboPlaybook.focus_candidate_combo_pipeline_key || "--"} -> calibrated ${pipelineComboPlaybook.calibration_candidate_combo_pipeline_key || "--"}` : pipelineComboPlaybook.selection_reason}</small>
            </div>
            <div className="detail-data-card">
              <span>Expected combo effect</span>
              <strong>{typeof pipelineComboPlaybook.expected_audited_match_rate_delta_avg === "number" ? `${Math.round(pipelineComboPlaybook.expected_audited_match_rate_delta_avg * 100)}%` : "--"}</strong>
              <small>{`ready ${pipelineComboPlaybook.expected_ready_now_delta_per_week ?? "--"} / taxonomy ${pipelineComboPlaybook.expected_blocked_taxonomy_delta_per_week ?? "--"}`}</small>
            </div>
            <div className="detail-data-card">
              <span>Expected pipeline quality</span>
              <strong>{typeof pipelineComboPlaybook.expected_pipeline_audited_match_rate === "number" ? `${Math.round(pipelineComboPlaybook.expected_pipeline_audited_match_rate * 100)}%` : "--"}</strong>
              <small>{`coverage ${typeof pipelineComboPlaybook.expected_pipeline_reviewed_coverage_rate === "number" ? `${Math.round(pipelineComboPlaybook.expected_pipeline_reviewed_coverage_rate * 100)}%` : "--"} / reject ${typeof pipelineComboPlaybook.expected_pipeline_rejection_rate === "number" ? `${Math.round(pipelineComboPlaybook.expected_pipeline_rejection_rate * 100)}%` : "--"}`}</small>
            </div>
            <div className="detail-data-card">
              <span>Calibration note</span>
              <strong>{pipelineComboPlaybook.calibration_status ? playbookCalibrationStatusLabel(pipelineComboPlaybook.calibration_status) : "--"}</strong>
              <small>{pipelineComboPlaybook.calibration_note}</small>
            </div>
          </div>
          <div className="longterm-policy-line">
            <StatusBadge tone={pipelineComboSelectionTone(pipelineComboPlaybook.selection_mode)}>{pipelineComboSelectionLabel(pipelineComboPlaybook.selection_mode)}</StatusBadge>
            <span>{pipelineComboPlaybook.selection_reason}</span>
          </div>
          <div className="longterm-mini-list">
            {pipelineComboPlaybook.playbook_steps.map((step, index) => (
              <div key={`pipeline-combo-play-${index}`} className="longterm-mini-row">
                <strong>{`Pair ${index + 1}`}</strong>
                <span>{step}</span>
              </div>
            ))}
          </div>
          </>
        ) : (
          <div className="longterm-policy-line">
            <StatusBadge tone="muted">Pipeline-combo playbook</StatusBadge>
            <span>No pipeline-combo playbook is available yet.</span>
            <span>Track at least one combo-pipeline pair before turning it into a weekly playbook.</span>
          </div>
        )}
      </div>

      <div id="research-lab-mapping-pipeline-calibration">
        {pipelineComboPlaybookCalibration ? (
          <>
          <div className="longterm-policy-line">
            <StatusBadge tone={playbookCalibrationStatusTone(pipelineComboPlaybookCalibration.status)}>Pipeline-combo playbook calibration</StatusBadge>
            <span>{pipelineComboPlaybookCalibration.baseline_combo_pipeline_key || "--"}</span>
          </div>
          <div className="summary-grid">
            <div className="detail-data-card">
              <span>Status</span>
              <strong>{playbookCalibrationStatusLabel(pipelineComboPlaybookCalibration.status)}</strong>
              <small>{pipelineComboPlaybookCalibration.pair_present_in_comparison ? "pair still present in comparison checkpoint" : "pair missing in comparison checkpoint"}</small>
            </div>
            <div className="detail-data-card">
              <span>Combo effect</span>
              <strong>{`ready ${pipelineComboPlaybookCalibration.actual_ready_now_delta ?? "--"} / taxonomy ${pipelineComboPlaybookCalibration.actual_blocked_taxonomy_delta ?? "--"}`}</strong>
              <small>{`expected ${pipelineComboPlaybookCalibration.expected_ready_now_delta ?? "--"} / ${pipelineComboPlaybookCalibration.expected_blocked_taxonomy_delta ?? "--"}`}</small>
            </div>
            <div className="detail-data-card">
              <span>Pipeline audited / coverage</span>
              <strong>{`${typeof pipelineComboPlaybookCalibration.actual_pipeline_audited_match_rate === "number" ? `${Math.round(pipelineComboPlaybookCalibration.actual_pipeline_audited_match_rate * 100)}%` : "--"} / ${typeof pipelineComboPlaybookCalibration.actual_pipeline_reviewed_coverage_rate === "number" ? `${Math.round(pipelineComboPlaybookCalibration.actual_pipeline_reviewed_coverage_rate * 100)}%` : "--"}`}</strong>
              <small>{`expected ${typeof pipelineComboPlaybookCalibration.expected_pipeline_audited_match_rate === "number" ? `${Math.round(pipelineComboPlaybookCalibration.expected_pipeline_audited_match_rate * 100)}%` : "--"} / ${typeof pipelineComboPlaybookCalibration.expected_pipeline_reviewed_coverage_rate === "number" ? `${Math.round(pipelineComboPlaybookCalibration.expected_pipeline_reviewed_coverage_rate * 100)}%` : "--"}`}</small>
            </div>
            <div className="detail-data-card">
              <span>Pipeline reject / taxonomy</span>
              <strong>{`${typeof pipelineComboPlaybookCalibration.actual_pipeline_rejection_rate === "number" ? `${Math.round(pipelineComboPlaybookCalibration.actual_pipeline_rejection_rate * 100)}%` : "--"} / ${typeof pipelineComboPlaybookCalibration.actual_pipeline_taxonomy_update_rate === "number" ? `${Math.round(pipelineComboPlaybookCalibration.actual_pipeline_taxonomy_update_rate * 100)}%` : "--"}`}</strong>
              <small>{`expected ${typeof pipelineComboPlaybookCalibration.expected_pipeline_rejection_rate === "number" ? `${Math.round(pipelineComboPlaybookCalibration.expected_pipeline_rejection_rate * 100)}%` : "--"} / ${typeof pipelineComboPlaybookCalibration.expected_pipeline_taxonomy_update_rate === "number" ? `${Math.round(pipelineComboPlaybookCalibration.expected_pipeline_taxonomy_update_rate * 100)}%` : "--"}`}</small>
            </div>
            <div className="detail-data-card">
              <span>Checkpoint pair</span>
              <strong>{pipelineComboPlaybookCalibration.baseline_pipeline_key || "--"}</strong>
              <small>{`${pipelineComboPlaybookCalibration.baseline_snapshot_at ? formatDateTime(pipelineComboPlaybookCalibration.baseline_snapshot_at) : "--"} -> ${pipelineComboPlaybookCalibration.comparison_snapshot_at ? formatDateTime(pipelineComboPlaybookCalibration.comparison_snapshot_at) : "--"}`}</small>
            </div>
          </div>
          </>
        ) : (
          <div className="longterm-policy-line">
            <StatusBadge tone="muted">Pipeline-combo playbook calibration</StatusBadge>
            <span>No pipeline-combo playbook calibration is available yet.</span>
            <span>Run at least one saved pair checkpoint before comparing expected vs actual pair behavior.</span>
          </div>
        )}

        {pipelineComboCalibration ? (
          <>
          <div className="longterm-policy-line">
            <StatusBadge tone="info">Pipeline-combo calibration leaderboard</StatusBadge>
            <span>{`${pipelineComboCalibration.pair_count} calibrated pairs`}</span>
            <span>{pipelineComboCalibration.best_calibrated_combo_pipeline_key ? `best ${pipelineComboCalibration.best_calibrated_combo_pipeline_key}` : "No best calibrated pair yet"}</span>
          </div>
          <div className="summary-grid">
            <div className="detail-data-card">
              <span>Best pair</span>
              <strong>{pipelineComboCalibration.best_calibrated_combo_pipeline_key || "--"}</strong>
              <small>{pipelineComboCalibration.worst_calibrated_combo_pipeline_key ? `worst ${pipelineComboCalibration.worst_calibrated_combo_pipeline_key}` : "No weakest pair yet"}</small>
            </div>
          </div>
          <div className="table-shell research-lab-table-shell">
            <table className="longterm-table">
              <thead>
                <tr>
                  <th>Pair</th>
                  <th>Status</th>
                  <th>Runs</th>
                  <th>Aligned / Ahead</th>
                  <th>Slow / Missed</th>
                  <th>Missing</th>
                  <th>Score</th>
                </tr>
              </thead>
              <tbody>
                {pipelineComboCalibration.pairs.map((row) => (
                  <tr key={`pair-cal-${row.combo_pipeline_key}`}>
                    <td>
                      <div className="research-lab-item-title">
                        <strong>{row.combo_pipeline_key}</strong>
                        <span>{row.pipeline_key || "--"}</span>
                      </div>
                    </td>
                    <td>{row.latest_calibration_status ? playbookCalibrationStatusLabel(row.latest_calibration_status) : "--"}</td>
                    <td>{row.calibration_run_count}</td>
                    <td>{`${row.aligned_count} / ${row.ahead_count}`}</td>
                    <td>{`${row.slow_count} / ${row.missed_count}`}</td>
                    <td>{row.pair_missing_count}</td>
                    <td>{row.calibration_score}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          </>
        ) : (
          <div className="longterm-policy-line">
            <StatusBadge tone="muted">Pipeline-combo calibration leaderboard</StatusBadge>
            <span>No calibrated pair leaderboard is available yet.</span>
            <span>Pair calibration rows appear after at least one combo-pipeline checkpoint is saved.</span>
          </div>
        )}
      </div>

      {auditHistory.length ? (
        <div className="table-shell research-lab-table-shell">
          <table className="longterm-table">
            <thead>
              <tr>
                <th>Recent checkpoints</th>
                <th>Trigger</th>
                <th>Audited rate</th>
                <th>Coverage</th>
                <th>1500 ready</th>
                <th>1500 taxonomy</th>
                <th>1500 gap</th>
                <th>Confirmed</th>
                <th>Rejected</th>
                <th>Taxonomy update</th>
                <th>Target</th>
              </tr>
            </thead>
            <tbody>
              {[...auditHistory].reverse().slice(0, 8).map((row, index) => (
                <tr key={`${row.captured_at || "snapshot"}-${row.trigger}-${index}`}>
                  <td>{row.captured_at ? formatDateTime(row.captured_at) : "--"}</td>
                  <td>{row.trigger}</td>
                  <td>{typeof row.audited_match_rate === "number" ? `${Math.round(row.audited_match_rate * 100)}%` : "--"}</td>
                  <td>{typeof row.reviewed_coverage_rate === "number" ? `${Math.round(row.reviewed_coverage_rate * 100)}%` : "--"}</td>
                  <td>{row.phase1500_ready_now_count}</td>
                  <td>{row.phase1500_blocked_taxonomy_count}</td>
                  <td>{row.phase1500_remaining_gap_after_ready_now}</td>
                  <td>{row.confirmed_count}</td>
                  <td>{row.rejected_count}</td>
                  <td>{row.needs_taxonomy_update_count}</td>
                  <td>{row.target_met ? "met" : "open"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </>
  );
}

function MappingImprovementSuggestionTable({
  suggestions,
  title,
  description,
  emptyTitle,
  emptyDescription,
  onApplySuggestion,
  applyingKey,
}: {
  suggestions: NonNullable<LongTermIssueQueue["mapping_improvement_suggestions"]>;
  title?: string | null;
  description?: string | null;
  emptyTitle?: string | null;
  emptyDescription?: string | null;
  onApplySuggestion: (item: NonNullable<LongTermIssueQueue["mapping_improvement_suggestions"]>[number]) => void;
  applyingKey?: string | null;
}) {
  if (!suggestions.length) {
    if (!title && !description && !emptyTitle && !emptyDescription) return null;
    return (
      <div className="longterm-policy-line">
        <StatusBadge tone="muted">{emptyTitle || title || "Improvement suggestions"}</StatusBadge>
        <span>{emptyDescription || description || "No mapping improvement proposals are available yet."}</span>
      </div>
    );
  }

  return (
    <>
      {title || description ? (
        <div className="longterm-policy-line">
          {title ? <StatusBadge tone="info">{title}</StatusBadge> : null}
          {description ? <span>{description}</span> : null}
        </div>
      ) : null}
      <div className="table-shell research-lab-table-shell">
        <table className="longterm-table">
          <thead>
            <tr>
              <th>Suggestion</th>
              <th>Type</th>
              <th>Signals</th>
              <th>Impact</th>
              <th>Action</th>
              <th>Proposed config</th>
            </tr>
          </thead>
          <tbody>
            {suggestions.map((item) => (
              <tr key={`${item.suggestion_type}-${item.target_key}`}>
                <td>
                  <div className="research-lab-item-title">
                    <strong>{item.label}</strong>
                    <span>{item.sample_titles.slice(0, 2).join(" / ") || "--"}</span>
                  </div>
                </td>
                <td>{mappingSuggestionTypeLabel(item.suggestion_type)}</td>
                <td>
                  <div className="research-lab-item-title">
                    <span>{item.aliases.join(", ") || "--"}</span>
                    <span>{item.bridge_path.join(" -> ") || item.sample_codes.join(", ") || "--"}</span>
                  </div>
                </td>
                <td>{`${item.affected_issue_count} issues`}</td>
                <td>
                  <div className="research-lab-item-title">
                    <span>{item.recommended_action}</span>
                    {item.apply_supported ? (
                      <button
                        type="button"
                        className="soft-button"
                        onClick={() => onApplySuggestion(item)}
                        disabled={applyingKey === `${item.suggestion_type}:${item.target_key}`}
                      >
                        {applyingKey === `${item.suggestion_type}:${item.target_key}` ? "Applying..." : "Apply proposal"}
                      </button>
                    ) : (
                      <span>Manual review only</span>
                    )}
                  </div>
                </td>
                <td>
                  <div className="research-lab-item-title">
                    <span>{item.proposal_target_file}</span>
                    <span>{JSON.stringify(item.proposal_payload)}</span>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function MappingApplyImpactPanel({ issueQueue }: { issueQueue: LongTermIssueQueue }) {
  const impact = issueQueue.last_mapping_apply_impact;
  const history = issueQueue.mapping_apply_impact_history || [];
  const summary = issueQueue.mapping_apply_impact_summary;
  if (!impact && !history.length && !summary) return null;

  const pct = (value?: number | null) => (typeof value === "number" ? `${Math.round(value * 100)}%` : "--");
  const countDelta = (value?: number | null) => (typeof value === "number" ? `${value >= 0 ? "+" : ""}${value}` : "--");
  const pctDelta = (value?: number | null) => (typeof value === "number" ? `${value >= 0 ? "+" : ""}${Math.round(value * 100)}%` : "--");

  return (
    <>
      {impact ? (
        <>
          <div className="longterm-policy-line">
            <StatusBadge tone="info">Last apply impact</StatusBadge>
            <span>{`${mappingSuggestionTypeLabel(impact.suggestion_type)} / ${impact.target_key} / ${formatDateTime(impact.applied_at)}`}</span>
            <span>{impact.note || "Applied mapping work can improve queue coverage immediately even when ready-now gains remain blocked by daily-cache readiness."}</span>
          </div>
          <div className="summary-grid">
            <div className="detail-data-card">
              <span>Ready now</span>
              <strong>{`${impact.before.ready_now_count} -> ${impact.after.ready_now_count}`}</strong>
              <small>{`delta ${countDelta(impact.delta.ready_now_count)}`}</small>
            </div>
            <div className="detail-data-card">
              <span>Taxonomy blocked</span>
              <strong>{`${impact.before.blocked_taxonomy_count} -> ${impact.after.blocked_taxonomy_count}`}</strong>
              <small>{`delta ${countDelta(impact.delta.blocked_taxonomy_count)}`}</small>
            </div>
            <div className="detail-data-card">
              <span>Blocked overlap</span>
              <strong>{`${impact.before.blocked_code_overlap_count} -> ${impact.after.blocked_code_overlap_count}`}</strong>
              <small>{`delta ${countDelta(impact.delta.blocked_code_overlap_count)}`}</small>
            </div>
            <div className="detail-data-card">
              <span>Queue touches</span>
              <strong>{`${impact.before.queue_items_touching_blocked_codes} -> ${impact.after.queue_items_touching_blocked_codes}`}</strong>
              <small>{`delta ${countDelta(impact.delta.queue_items_touching_blocked_codes)}`}</small>
            </div>
            <div className="detail-data-card">
              <span>Audited match</span>
              <strong>{`${pct(impact.before.audited_match_rate)} -> ${pct(impact.after.audited_match_rate)}`}</strong>
              <small>{`delta ${pctDelta(impact.delta.audited_match_rate)}`}</small>
            </div>
            <div className="detail-data-card">
              <span>Coverage</span>
              <strong>{`${pct(impact.before.reviewed_coverage_rate)} -> ${pct(impact.after.reviewed_coverage_rate)}`}</strong>
              <small>{`delta ${pctDelta(impact.delta.reviewed_coverage_rate)}`}</small>
            </div>
          </div>
        </>
      ) : null}

      {summary ? (
        <>
          <div className="longterm-policy-line">
            <StatusBadge tone="warning">Recent apply summary</StatusBadge>
            <span>{`last ${summary.recent_window_count} applied proposals / latest ${formatDateTime(summary.latest_applied_at)}`}</span>
            <span>Use this rollup to see which suggestion type actually reduces taxonomy backlog instead of only refreshing queue labels.</span>
          </div>
          <div className="summary-grid">
            <div className="detail-data-card">
              <span>Recent window</span>
              <strong>{summary.recent_window_count}</strong>
              <small>{formatDateTime(summary.latest_applied_at)}</small>
            </div>
            <div className="detail-data-card">
              <span>Ready-now delta</span>
              <strong>{countDelta(summary.total_ready_now_delta)}</strong>
              <small>cumulative recent change</small>
            </div>
            <div className="detail-data-card">
              <span>Taxonomy delta</span>
              <strong>{countDelta(summary.total_blocked_taxonomy_delta)}</strong>
              <small>negative is better</small>
            </div>
            <div className="detail-data-card">
              <span>Overlap delta</span>
              <strong>{countDelta(summary.total_blocked_overlap_delta)}</strong>
              <small>blocked-code coverage shift</small>
            </div>
            <div className="detail-data-card">
              <span>Queue-touch delta</span>
              <strong>{countDelta(summary.total_queue_touch_delta)}</strong>
              <small>queue coverage on blocked names</small>
            </div>
          </div>
          {summary.by_suggestion_type.length ? (
            <div className="table-shell research-lab-table-shell">
              <table className="longterm-table">
                <thead>
                  <tr>
                    <th>Suggestion type</th>
                    <th>Applies</th>
                    <th>Ready-now Δ</th>
                    <th>Taxonomy Δ</th>
                    <th>Overlap Δ</th>
                    <th>Queue-touch Δ</th>
                    <th>Audited Δ avg</th>
                    <th>Coverage Δ avg</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.by_suggestion_type.map((row) => (
                    <tr key={row.suggestion_type}>
                      <td>{mappingSuggestionTypeLabel(row.suggestion_type)}</td>
                      <td>{row.apply_count}</td>
                      <td>{countDelta(row.ready_now_delta_sum)}</td>
                      <td>{countDelta(row.blocked_taxonomy_delta_sum)}</td>
                      <td>{countDelta(row.blocked_overlap_delta_sum)}</td>
                      <td>{countDelta(row.queue_touch_delta_sum)}</td>
                      <td>{pctDelta(row.audited_match_rate_delta_avg)}</td>
                      <td>{pctDelta(row.reviewed_coverage_rate_delta_avg)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </>
      ) : null}

      {history.length ? (
        <div className="table-shell research-lab-table-shell">
          <table className="longterm-table">
            <thead>
              <tr>
                <th>Apply history</th>
                <th>Suggestion</th>
                <th>Target</th>
                <th>Label</th>
                <th>Ready-now Δ</th>
                <th>Taxonomy Δ</th>
                <th>Overlap Δ</th>
                <th>Audited Δ</th>
              </tr>
            </thead>
            <tbody>
              {[...history].reverse().slice(0, 5).map((row, index) => (
                <tr key={`${row.applied_at}-${row.suggestion_type}-${row.target_key}-${index}`}>
                  <td>{formatDateTime(row.applied_at)}</td>
                  <td>{mappingSuggestionTypeLabel(row.suggestion_type)}</td>
                  <td>{row.target_key}</td>
                  <td>{row.impact_label}</td>
                  <td>{countDelta(row.delta.ready_now_count)}</td>
                  <td>{countDelta(row.delta.blocked_taxonomy_count)}</td>
                  <td>{countDelta(row.delta.blocked_code_overlap_count)}</td>
                  <td>{pctDelta(row.delta.audited_match_rate)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </>
  );
}

export function ResearchLabPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const mappingSection = parseResearchLabMappingSection(searchParams.get("mapping_section"));
  const mappingLane = parseResearchLabMappingLane(searchParams.get("mapping_lane"));
  const mappingFastPathTitle = parseResearchLabFastPathTitle(searchParams.get("mapping_fast_path_title"));
  const activeTab = parseResearchLabTab(searchParams.get("tab") ?? (mappingSection || mappingLane || mappingFastPathTitle ? "mapping" : null));
  const activeTabLabel = researchLabTabLabel(activeTab);
  const activeMappingSectionLabel = researchLabMappingSectionLabel(mappingSection);
  const queryClient = useQueryClient();
  const handleTabChange = (nextTab: ResearchLabTabKey) => {
    if (nextTab === activeTab) return;
    const nextSearchParams = new URLSearchParams(searchParams);
    if (nextTab === "latest") {
      nextSearchParams.delete("tab");
    } else {
      nextSearchParams.set("tab", nextTab);
    }
    if (nextTab !== "mapping") {
      nextSearchParams.delete("mapping_section");
      nextSearchParams.delete("mapping_lane");
      nextSearchParams.delete("mapping_fast_path_title");
    }
    setSearchParams(nextSearchParams, { replace: true });
  };
  const handleMappingSectionChange = (nextSection: ResearchLabMappingSectionKey) => {
    if (activeTab === "mapping" && mappingSection === nextSection) return;
    const nextSearchParams = new URLSearchParams(searchParams);
    nextSearchParams.set("tab", "mapping");
    nextSearchParams.set("mapping_section", nextSection);
    if (nextSection !== "phase1500") {
      nextSearchParams.delete("mapping_lane");
    }
    setSearchParams(nextSearchParams, { replace: true });
  };
  const handleMappingLaneChange = (nextLane?: string | null) => {
    const nextSearchParams = new URLSearchParams(searchParams);
    nextSearchParams.set("tab", "mapping");
    nextSearchParams.set("mapping_section", "phase1500");
    if (nextLane) {
      nextSearchParams.set("mapping_lane", nextLane);
    } else {
      nextSearchParams.delete("mapping_lane");
    }
    setSearchParams(nextSearchParams, { replace: true });
  };
  const handleMappingFastPathTitleChange = (nextTitle?: string | null) => {
    const nextSearchParams = new URLSearchParams(searchParams);
    nextSearchParams.set("tab", "mapping");
    if (nextTitle) {
      nextSearchParams.set("mapping_fast_path_title", nextTitle);
    } else {
      nextSearchParams.delete("mapping_fast_path_title");
    }
    setSearchParams(nextSearchParams, { replace: true });
  };

  const summaryQuery = useQuery({
    queryKey: ["research-lab", "summary"],
    queryFn: fetchResearchLabSummary,
    refetchInterval: (query) =>
      (((query.state.data as { freshness_contract?: { summary_refetch_seconds?: number } } | undefined)?.freshness_contract
        ?.summary_refetch_seconds ?? 120) * 1000),
    refetchOnWindowFocus: false,
  });

  const issueQueueQuery = useQuery({
    queryKey: ["longterm", "issues"],
    queryFn: fetchLongTermIssueQueue,
    refetchInterval: 120_000,
    staleTime: 60_000,
    refetchOnWindowFocus: false,
  });

  const universeAuditQuery = useQuery({
    queryKey: ["longterm", "universe-audit"],
    queryFn: fetchLongTermUniverseAudit,
    refetchInterval: 120_000,
    staleTime: 60_000,
    refetchOnWindowFocus: false,
  });
  const workspaceHealthQuery = useQuery({
    queryKey: ["workspace", "health"],
    queryFn: fetchWorkspaceHealth,
    refetchInterval: 60_000,
    staleTime: 30_000,
    refetchOnWindowFocus: false,
  });
  const workspaceSignatureQuery = useQuery({
    queryKey: ["workspace", "signature"],
    queryFn: fetchWorkspaceSignature,
    staleTime: 300_000,
    refetchOnWindowFocus: false,
  });

  const operatorStateMutation = useMutation({
    mutationFn: updateLongTermIssueOperatorState,
    onSuccess: (data) => {
      queryClient.setQueryData(["longterm", "issues"], data);
      queryClient.invalidateQueries({ queryKey: ["research-lab", "summary"] });
    },
  });

  const applyMappingSuggestionMutation = useMutation({
    mutationFn: applyLongTermMappingSuggestion,
    onSuccess: (data) => {
      queryClient.setQueryData(["longterm", "issues"], data.queue);
      queryClient.invalidateQueries({ queryKey: ["research-lab", "summary"] });
      queryClient.invalidateQueries({ queryKey: ["longterm", "taxonomy"] });
      queryClient.invalidateQueries({ queryKey: ["longterm", "universe-audit"] });
    },
  });

  const promoteIssueQueueItemsMutation = useMutation({
    mutationFn: promoteLongTermIssueQueueItems,
    onSuccess: (data) => {
      queryClient.setQueryData(["longterm", "issues"], data.queue);
      queryClient.invalidateQueries({ queryKey: ["research-lab", "summary"] });
      queryClient.invalidateQueries({ queryKey: ["longterm", "summary"] });
      queryClient.invalidateQueries({ queryKey: ["longterm", "evidence"] });
    },
  });

  const summary = summaryQuery.data;
  const issueQueue = issueQueueQuery.data;
  const phase1500 = universeAuditQuery.data?.phase_target_1500;
  const mappingExpansionLinkage = universeAuditQuery.data?.mapping_expansion_linkage;
  const phase1500Lanes = phase1500?.daily_cache_priority_lanes || [];
  const focusedMappingLane =
    mappingLane
      ? phase1500Lanes.find((lane) => buildResearchLabMappingLaneKey(lane.lane_type, lane.lane_label) === mappingLane) || null
      : null;
  const mappingSuggestions = issueQueue?.mapping_improvement_suggestions || [];
  const focusedLaneSuggestions = focusedMappingLane
    ? mappingSuggestions.filter((item) => suggestionTouchesFocusedLane(item, focusedMappingLane))
    : [];
  const runtimeErrorMessage = workspaceHealthQuery.error
    ? (workspaceHealthQuery.error as Error).message
    : workspaceSignatureQuery.error
      ? (workspaceSignatureQuery.error as Error).message
      : null;

  useEffect(() => {
    if (!mappingLane) return;
    if (activeTab === "mapping" && mappingSection === "phase1500") return;
    const nextSearchParams = new URLSearchParams(searchParams);
    nextSearchParams.set("tab", "mapping");
    nextSearchParams.set("mapping_section", "phase1500");
    setSearchParams(nextSearchParams, { replace: true });
  }, [activeTab, mappingLane, mappingSection, searchParams, setSearchParams]);

  useEffect(() => {
    if (!mappingSection) return;
    if (searchParams.get("tab") === "mapping") return;
    const nextSearchParams = new URLSearchParams(searchParams);
    nextSearchParams.set("tab", "mapping");
    setSearchParams(nextSearchParams, { replace: true });
  }, [mappingSection, searchParams, setSearchParams]);

  useEffect(() => {
    if (activeTab !== "mapping") return;
    if (mappingSection || mappingLane) return;
    const nextSearchParams = new URLSearchParams(searchParams);
    nextSearchParams.set("mapping_section", "phase1500");
    setSearchParams(nextSearchParams, { replace: true });
  }, [activeTab, mappingLane, mappingSection, searchParams, setSearchParams]);

  useEffect(() => {
    if (activeTab !== "mapping" || !mappingSection) return;
    const target = document.getElementById(`research-lab-mapping-${mappingSection}`);
    if (!target) return;
    const scrollToTarget = () => {
      const top = target.getBoundingClientRect().top + window.scrollY - 16;
      window.scrollTo({ top, behavior: "auto" });
    };
    const frameId = window.requestAnimationFrame(scrollToTarget);
    const timeoutId = window.setTimeout(scrollToTarget, 180);
    return () => {
      window.cancelAnimationFrame(frameId);
      window.clearTimeout(timeoutId);
    };
  }, [activeTab, mappingSection, issueQueue, phase1500]);

  if (summaryQuery.isError || issueQueueQuery.isError) {
    return <EmptyState title="AI Research Lab 데이터를 불러오지 못했습니다." description="research-only summary 또는 issue queue 응답을 다시 확인해 주세요." />;
  }

  if (!summary || !issueQueue) {
    const loadingTitle = activeTab === "mapping" ? "매핑 감사 여는 중" : `${activeTabLabel} 여는 중`;
    const loadingDescription =
      activeTab === "mapping"
        ? activeMappingSectionLabel
          ? `요청한 ${activeMappingSectionLabel} 작업면을 유지한 채 research-only summary와 queue를 불러오고 있습니다.`
          : "공용 research state와 AI 설명 레이어를 준비하는 동안 매핑 감사 작업면을 먼저 엽니다."
        : `요청한 ${activeTabLabel} 작업면을 유지한 채 공용 research state와 AI 설명 레이어를 준비하고 있습니다.`;
    return <EmptyState title={loadingTitle} description={loadingDescription} />;
  }

  const recent_research_items = summary.recent_research_items ?? [];
  const operator_views = summary.operator_views ?? [];
  const freshness_contract = summary.freshness_contract;
  const guardrail_items = summary.guardrail_items ?? [];
  const blocker_items = summary.blocker_items ?? [];
  const queueItems = (issueQueue.items || []).map(issueQueueItemToResearchItem);
  const effectiveQueueActionSummary = deriveEffectiveQueueActionSummary(issueQueue, queueItems);
  const summaryIssuerClearItems = recent_research_items.filter(
    (item) => itemHasIssuerClearOfficialScope(item) && !itemIsGenericOfficialDirectoryContext(item),
  );
  const summaryGenericOfficialItems = recent_research_items.filter((item) => itemIsGenericOfficialDirectoryContext(item));
  const evidenceItems = recent_research_items.filter((item) => item.item_kind === "evidence");
  const queueAuditWindowEmpty =
    issueQueue.items.length <= 0 &&
    (issueQueue.mapping_improvement_suggestions?.length ?? 0) <= 0 &&
    (issueQueue.mapping_audit?.reviewed_count ?? 0) <= 0;
  const summaryBackfillAvailable =
    recent_research_items.length > 0 ||
    (summary.promoted_item_count ?? 0) > 0 ||
    (summary.pending_review_count ?? 0) > 0 ||
    (summary.mapping_review_required_count ?? 0) > 0;
  const latestItems = queueItems
    .filter((item) => item.item_kind === "issue" && !item.hidden)
    .sort((left, right) => String(right.published_at || "").localeCompare(String(left.published_at || "")));
  const reviewQueueItems = queueItems.filter((item) => item.item_kind === "issue" && itemMatchesReviewQueue(item) && !item.hidden);
  const mappingIssueAuditItems = queueItems
    .filter((item) => !item.hidden)
    .sort((left, right) => (left.mapping_confidence ?? 0) - (right.mapping_confidence ?? 0));
  const mappingFastPathIssueAuditItems = queueItems
    .filter((item) => !item.hidden && itemMatchesFastPathPendingAudit(item))
    .sort((left, right) => {
      const leftMethodRank = left.mapping_method === "exact_code" ? 0 : left.mapping_method === "alias_match" ? 1 : 2;
      const rightMethodRank = right.mapping_method === "exact_code" ? 0 : right.mapping_method === "alias_match" ? 1 : 2;
      if (leftMethodRank !== rightMethodRank) return leftMethodRank - rightMethodRank;
      const leftTopic = String(left.news_topic_id || "");
      const rightTopic = String(right.news_topic_id || "");
      if (leftTopic !== rightTopic) return leftTopic.localeCompare(rightTopic);
      return String(right.published_at || "").localeCompare(String(left.published_at || ""));
    });
  const filteredMappingFastPathIssueAuditItems = mappingFastPathTitle
    ? mappingFastPathIssueAuditItems.filter((item) => String(item.title || item.claim || "").trim() === mappingFastPathTitle)
    : mappingFastPathIssueAuditItems;
  const focusedMappingFastPathConfirmedItems = mappingFastPathTitle
    ? queueItems
      .filter(
        (item) =>
          !item.hidden &&
          itemMatchesFastPathConfirmedAudit(item) &&
          String(item.title || item.claim || "").trim() === mappingFastPathTitle,
      )
      .sort((left, right) => String(right.published_at || "").localeCompare(String(left.published_at || "")))
    : [];
  const queueFastPathPendingTopicBreakdown = buildResearchLabFastPathTopicBreakdown(queueItems, itemMatchesFastPathPendingAudit);
  const queueFastPathConfirmedTopicBreakdown = buildResearchLabFastPathTopicBreakdown(queueItems, itemMatchesFastPathConfirmedAudit);
  const queueFastPathTitleMixLabel = formatIssuerClearFastPathTitleMixLabel(queueItems);
  const queueFastPathTitleProgressLabel = formatIssuerClearFastPathTitleProgressLabel(queueItems);
  const queueFastPathTitleFocusLabel = formatIssuerClearFastPathTitleFocusLabel(queueItems);
  const queueFastPathTitleLeaderboardLabel = formatIssuerClearFastPathTitleLeaderboardLabel(queueItems);
  const queueFastPathTitleFamilies = buildIssuerClearFastPathTitleFamilies(queueItems);
  const queueFastPathPendingCount = mappingFastPathIssueAuditItems.length;
  const queueFastPathPendingExactCount = mappingFastPathIssueAuditItems.filter((item) => item.mapping_method === "exact_code").length;
  const queueFastPathPendingAliasCount = mappingFastPathIssueAuditItems.filter((item) => item.mapping_method === "alias_match").length;
  const queueFastPathConfirmedCount = Object.values(queueFastPathConfirmedTopicBreakdown).reduce((total, bucket) => total + bucket.total, 0);
  const queueFastPathConfirmedExactCount = Object.values(queueFastPathConfirmedTopicBreakdown).reduce(
    (total, bucket) => total + bucket.exact_code,
    0,
  );
  const queueFastPathConfirmedAliasCount = Object.values(queueFastPathConfirmedTopicBreakdown).reduce(
    (total, bucket) => total + bucket.alias_match,
    0,
  );
  const mappingEvidenceAuditItems = evidenceItems
    .filter((item) => !item.hidden)
    .sort((left, right) => (left.mapping_confidence ?? 0) - (right.mapping_confidence ?? 0));
  const mappingBridgeEvidenceAuditItems = mappingEvidenceAuditItems.filter((item) => itemHasDirectBridgeContext(item));
  const mappingReferenceEvidenceItems = mappingEvidenceAuditItems.filter((item) => !itemHasDirectBridgeContext(item));
  const sharedOfficialEvidenceItems = mappingReferenceEvidenceItems
    .filter((item) => itemIsOfficialResearchContext(item))
    .slice()
    .sort((left, right) => {
      const leftPriority = bridgeUpgradeScopePriorityRank(left);
      const rightPriority = bridgeUpgradeScopePriorityRank(right);
      if (leftPriority !== rightPriority) return leftPriority - rightPriority;
      const leftAction = bridgeUpgradeNextActionLabel(left);
      const rightAction = bridgeUpgradeNextActionLabel(right);
      if (leftAction !== rightAction) return leftAction.localeCompare(rightAction);
      return String(left.source_name || left.title).localeCompare(String(right.source_name || right.title));
    });
  const sharedMethodologyEvidenceItems = mappingReferenceEvidenceItems.filter((item) => !itemIsOfficialResearchContext(item));
  const mappingAuditItems = [
    ...mappingIssueAuditItems,
    ...mappingBridgeEvidenceAuditItems,
    ...sharedOfficialEvidenceItems,
    ...sharedMethodologyEvidenceItems,
  ];
  const promotedItems = evidenceItems.filter((item) => itemMatchesPromoted(item) && !item.hidden);
  const summaryReviewEvidenceItems = evidenceItems.filter((item) => item.review_required && !item.hidden);
  const summaryBridgeReviewEvidenceItems = summaryReviewEvidenceItems.filter((item) => itemHasDirectBridgeContext(item));
  const summarySharedReviewEvidenceItems = summaryReviewEvidenceItems.filter((item) => !itemHasDirectBridgeContext(item));
  const hiddenSeenItems = queueItems.filter((item) => item.hidden || item.seen);
  const reviewQueueSummaryCount = summary.pending_review_count ?? 0;
  const reviewQueueWindowEmpty = reviewQueueItems.length <= 0 && reviewQueueSummaryCount > 0;
  const reviewTabCount = reviewQueueItems.length > 0 ? reviewQueueItems.length : reviewQueueSummaryCount;
  const reviewQueueDisplayCount = reviewQueueWindowEmpty
    ? reviewQueueSummaryCount
    : (issueQueue.counts?.pending_review ?? reviewQueueItems.length);
  const liveQueueCount = issueQueue.counts?.total ?? issueQueue.items.length;
  const queueMismatchActive = queueAuditWindowEmpty || reviewQueueWindowEmpty;
  const bridgeReviewDisplayCount = summaryBridgeReviewEvidenceItems.length;
  const sharedReviewDisplayCount = summarySharedReviewEvidenceItems.length;
  const bridgeEvidenceDisplayCount = mappingBridgeEvidenceAuditItems.length;
  const sharedEvidenceDisplayCount = mappingReferenceEvidenceItems.length;
  const sharedOfficialEvidenceDisplayCount = sharedOfficialEvidenceItems.length;
  const sharedMethodologyEvidenceDisplayCount = sharedMethodologyEvidenceItems.length;
  const bridgeUpgradeCandidateCount = sharedOfficialEvidenceDisplayCount;
  const bridgeUpgradeSourceMix = formatSourceTierMix(sharedOfficialEvidenceItems);
  const bridgeUpgradeTemplateMix = formatBridgeUpgradeTemplateMix(sharedOfficialEvidenceItems);
  const bridgeUpgradeScopeMix = formatBridgeUpgradeScopeMix(sharedOfficialEvidenceItems);
  const bridgeUpgradePriorityMix = formatBridgeUpgradePriorityMix(sharedOfficialEvidenceItems);
  const bridgeUpgradeActionMix = formatBridgeUpgradeActionMix(sharedOfficialEvidenceItems);
  const bridgeUpgradeGapMix = formatBridgeUpgradeGapMix(sharedOfficialEvidenceItems);
  const bridgeUpgradeInScopeCount = sharedOfficialEvidenceItems.filter(
    (item) => String(item.bridge_scope_priority || deriveOfficialBridgeContract(item)?.scopePriority || "").trim() === "inside initial 90% target",
  ).length;
  const bridgeUpgradeOutOfScopeCount = sharedOfficialEvidenceItems.filter(
    (item) => String(item.bridge_scope_priority || deriveOfficialBridgeContract(item)?.scopePriority || "").trim() === "outside initial 90% target",
  ).length;
  const bridgeUpgradeFallbackCount = sharedOfficialEvidenceItems.filter((item) => usesLegacyOfficialBridgeFallback(item)).length;
  const genericOfficialDirectoryCount = sharedOfficialEvidenceItems.filter((item) => itemIsGenericOfficialDirectoryContext(item)).length;
  const issuerClearOfficialEvidenceItems = evidenceItems.filter(
    (item) => itemHasIssuerClearOfficialScope(item) && !itemIsGenericOfficialDirectoryContext(item),
  );
  const issuerClearOfficialVisibleCount = issuerClearOfficialEvidenceItems.length;
  const issuerClearOfficialExactCodeCount = issuerClearOfficialEvidenceItems.filter((item) => item.mapping_method === "exact_code").length;
  const issuerClearOfficialAliasMatchCount = issuerClearOfficialEvidenceItems.filter((item) => item.mapping_method === "alias_match").length;
  const issuerClearOfficialReviewRequiredCount = issuerClearOfficialEvidenceItems.filter((item) => item.review_required).length;
  const queueIssuerClearVisibleCount = issueQueue.counts?.issuer_clear_visible;
  const queueIssuerClearExactCodeCount = issueQueue.counts?.issuer_clear_exact_code;
  const queueIssuerClearAliasMatchCount = issueQueue.counts?.issuer_clear_alias_match;
  const queueIssuerClearStillReviewCount = issueQueue.counts?.issuer_clear_still_review;
  const queueGenericOfficialDirectoryCount = issueQueue.counts?.generic_official;
  const sharedSummaryIssuerClearVisibleCount = summary.issuer_clear_visible_count ?? summaryIssuerClearItems.length;
  const sharedSummaryIssuerClearExactCodeCount =
    summary.issuer_clear_exact_code_count ?? summaryIssuerClearItems.filter((item) => item.mapping_method === "exact_code").length;
  const summaryIssuerClearVisibleCount =
    liveQueueCount > 0 && typeof queueIssuerClearVisibleCount === "number"
      ? queueIssuerClearVisibleCount
      : sharedSummaryIssuerClearVisibleCount;
  const summaryIssuerClearExactCodeCount =
    liveQueueCount > 0 && typeof queueIssuerClearExactCodeCount === "number"
      ? queueIssuerClearExactCodeCount
      : sharedSummaryIssuerClearExactCodeCount;
  const summaryIssuerClearAliasMatchCount =
    liveQueueCount > 0 && typeof queueIssuerClearAliasMatchCount === "number"
      ? queueIssuerClearAliasMatchCount
      : (summary.issuer_clear_alias_match_count ?? summaryIssuerClearItems.filter((item) => item.mapping_method === "alias_match").length);
  const summaryIssuerClearStillReviewCount =
    liveQueueCount > 0 && typeof queueIssuerClearStillReviewCount === "number"
      ? queueIssuerClearStillReviewCount
      : (
        summary.issuer_clear_still_review_count ??
        summaryIssuerClearItems.filter(
          (item) => item.review_required && item.mapping_method !== "exact_code" && item.mapping_method !== "alias_match",
        ).length
      );
  const summaryIssuerClearFastPathPendingCount =
    summary.issuer_clear_fast_path_pending_count ??
    issueQueue.mapping_audit?.issuer_clear_fast_path_pending_count ??
    queueFastPathPendingCount;
  const summaryIssuerClearFastPathPendingExactCount =
    summary.issuer_clear_fast_path_pending_exact_count ??
    issueQueue.mapping_audit?.issuer_clear_fast_path_pending_exact_count ??
    queueFastPathPendingExactCount;
  const summaryIssuerClearFastPathPendingAliasCount =
    summary.issuer_clear_fast_path_pending_alias_count ??
    issueQueue.mapping_audit?.issuer_clear_fast_path_pending_alias_count ??
    queueFastPathPendingAliasCount;
  const summaryIssuerClearFastPathPendingTopicBreakdown =
    summary.issuer_clear_fast_path_pending_topic_breakdown ||
    issueQueue.mapping_audit?.issuer_clear_fast_path_pending_topic_breakdown ||
    issueQueue.last_collect_summary?.issuer_clear_fast_path_pending_topic_breakdown ||
    queueFastPathPendingTopicBreakdown;
  const summaryIssuerClearFastPathConfirmedCount =
    summary.issuer_clear_fast_path_confirmed_count ??
    issueQueue.mapping_audit?.issuer_clear_fast_path_confirmed_count ??
    queueFastPathConfirmedCount;
  const summaryIssuerClearFastPathConfirmedExactCount =
    summary.issuer_clear_fast_path_confirmed_exact_count ??
    issueQueue.mapping_audit?.issuer_clear_fast_path_confirmed_exact_count ??
    queueFastPathConfirmedExactCount;
  const summaryIssuerClearFastPathConfirmedAliasCount =
    summary.issuer_clear_fast_path_confirmed_alias_count ??
    issueQueue.mapping_audit?.issuer_clear_fast_path_confirmed_alias_count ??
    queueFastPathConfirmedAliasCount;
  const summaryIssuerClearFastPathConfirmedTopicBreakdown =
    summary.issuer_clear_fast_path_confirmed_topic_breakdown ||
    issueQueue.mapping_audit?.issuer_clear_fast_path_confirmed_topic_breakdown ||
    queueFastPathConfirmedTopicBreakdown;
  const summaryIssuerClearFastPathTopicLabel = formatIssuerClearFastPathTopicLabel(summaryIssuerClearFastPathPendingTopicBreakdown);
  const summaryIssuerClearFastPathReasonLabel = formatIssuerClearFastPathReasonLabel(
    summaryIssuerClearFastPathPendingTopicBreakdown,
    issueQueue.mapping_audit?.reviewed_count ?? summary.mapping_reviewed_count ?? 0,
    issueQueue.mapping_audit?.reviewed_coverage_rate ?? null,
  );
  const summaryIssuerClearFastPathConfirmedTopicLabel = formatIssuerClearFastPathTopicLabel(summaryIssuerClearFastPathConfirmedTopicBreakdown);
  const summaryIssuerClearFastPathConversionLabel = formatIssuerClearFastPathConversionLabel(
    summaryIssuerClearFastPathPendingTopicBreakdown,
    summaryIssuerClearFastPathConfirmedTopicBreakdown,
  );
  const summaryIssuerClearFastPathLiftLabel = formatIssuerClearFastPathLiftLabel(
    summaryIssuerClearFastPathPendingTopicBreakdown,
    issueQueue.mapping_audit?.reviewed_count ?? summary.mapping_reviewed_count ?? 0,
    summaryIssuerClearVisibleCount,
  );
  const summaryIssuerClearFastPathProjectionLabel = formatIssuerClearFastPathProjectionLabel(
    summaryIssuerClearFastPathPendingCount,
    issueQueue.mapping_audit?.reviewed_count ?? summary.mapping_reviewed_count ?? 0,
    issueQueue.mapping_audit?.confirmed_count ?? 0,
    summaryIssuerClearVisibleCount,
  );
  const summaryIssuerClearFastPathCompletionLabel = formatIssuerClearFastPathCompletionLabel(
    summaryIssuerClearFastPathPendingCount,
    issueQueue.mapping_audit?.reviewed_count ?? summary.mapping_reviewed_count ?? 0,
    issueQueue.mapping_audit?.confirmed_count ?? 0,
    summaryIssuerClearVisibleCount,
    summaryIssuerClearExactCodeCount + summaryIssuerClearAliasMatchCount,
  );
  const summaryIssuerClearFastPathConcentrationLabel = formatIssuerClearFastPathConcentrationLabel(
    summaryIssuerClearFastPathPendingTopicBreakdown,
  );
  const summaryGenericOfficialDirectoryCount =
    liveQueueCount > 0 && typeof queueGenericOfficialDirectoryCount === "number"
      ? queueGenericOfficialDirectoryCount
      : (summary.generic_official_directory_count ?? summaryGenericOfficialItems.length);
  const summaryIssuerClearBridgeRate =
    typeof summary.issuer_clear_bridge_rate === "number"
      ? summary.issuer_clear_bridge_rate
      : summaryIssuerClearVisibleCount > 0
        ? (summaryIssuerClearExactCodeCount + summaryIssuerClearAliasMatchCount) / summaryIssuerClearVisibleCount
        : null;
  const summaryIssuerClearBridgeRateLabel =
    typeof summaryIssuerClearBridgeRate === "number"
      ? `${Math.round(summaryIssuerClearBridgeRate * 100)}% auto-bridged in the scoped official window`
      : summaryGenericOfficialDirectoryCount > 0
        ? "generic directory context is still visible in the shared summary"
        : "no issuer-clear official row is visible in the shared summary yet";
  const summaryIssuerClearScopeStatusLabel =
    summaryIssuerClearVisibleCount > 0
      ? summaryIssuerClearFastPathPendingCount > 0
        ? "live issuer-clear notices or filings are visible and still need scoped audit work"
        : summaryIssuerClearFastPathConfirmedCount >= summaryIssuerClearVisibleCount
          ? "current narrowed issuer-clear official window is already confirmed in the live queue"
          : "live issuer-clear notices or filings are visible in the current window"
      : "Current live official rows are still source-directory context, not issuer-clear notices or filings yet.";
  const summaryIssuerClearScopedConfirmedRate =
    summaryIssuerClearVisibleCount > 0 ? summaryIssuerClearFastPathConfirmedCount / summaryIssuerClearVisibleCount : 0;
  const summaryIssuerClearScopedOutsideBacklogCount = Math.max(0, liveQueueCount - summaryIssuerClearVisibleCount);
  const summaryIssuerClearVisibleMismatchCount =
    liveQueueCount > 0 && typeof queueIssuerClearVisibleCount === "number"
      ? Math.max(0, sharedSummaryIssuerClearVisibleCount - queueIssuerClearVisibleCount)
      : 0;
  const summaryIssuerClearExactMismatchCount =
    liveQueueCount > 0 && typeof queueIssuerClearExactCodeCount === "number"
      ? Math.max(0, sharedSummaryIssuerClearExactCodeCount - queueIssuerClearExactCodeCount)
      : 0;
  const summaryIssuerClearTrend = summary.issuer_clear_trend_summary
    ? summary.issuer_clear_trend_summary
    : issueQueue.mapping_audit_trend_summary
      ? {
          checkpoint_count: issueQueue.mapping_audit_trend_summary.checkpoint_count,
          first_snapshot_at: issueQueue.mapping_audit_trend_summary.first_snapshot_at,
          latest_snapshot_at: issueQueue.mapping_audit_trend_summary.latest_snapshot_at,
          first: {
            issuer_clear_visible_count: issueQueue.mapping_audit_trend_summary.first.issuer_clear_visible_count,
            issuer_clear_exact_code_count: issueQueue.mapping_audit_trend_summary.first.issuer_clear_exact_code_count,
            issuer_clear_alias_match_count: issueQueue.mapping_audit_trend_summary.first.issuer_clear_alias_match_count,
            issuer_clear_fast_path_confirmed_count: issueQueue.mapping_audit_trend_summary.first.issuer_clear_fast_path_confirmed_count,
            issuer_clear_fast_path_confirmed_exact_count: issueQueue.mapping_audit_trend_summary.first.issuer_clear_fast_path_confirmed_exact_count,
            issuer_clear_fast_path_confirmed_alias_count: issueQueue.mapping_audit_trend_summary.first.issuer_clear_fast_path_confirmed_alias_count,
            issuer_clear_fast_path_confirmed_topic_breakdown: issueQueue.mapping_audit_trend_summary.first.issuer_clear_fast_path_confirmed_topic_breakdown,
            issuer_clear_still_review_count: issueQueue.mapping_audit_trend_summary.first.issuer_clear_still_review_count,
            generic_official_count: issueQueue.mapping_audit_trend_summary.first.generic_official_count,
            issuer_clear_bridge_rate: issueQueue.mapping_audit_trend_summary.first.issuer_clear_bridge_rate,
            issuer_clear_topic_breakdown: issueQueue.mapping_audit_trend_summary.first.issuer_clear_topic_breakdown,
          },
          latest: {
            issuer_clear_visible_count: issueQueue.mapping_audit_trend_summary.latest.issuer_clear_visible_count,
            issuer_clear_exact_code_count: issueQueue.mapping_audit_trend_summary.latest.issuer_clear_exact_code_count,
            issuer_clear_alias_match_count: issueQueue.mapping_audit_trend_summary.latest.issuer_clear_alias_match_count,
            issuer_clear_fast_path_confirmed_count: issueQueue.mapping_audit_trend_summary.latest.issuer_clear_fast_path_confirmed_count,
            issuer_clear_fast_path_confirmed_exact_count: issueQueue.mapping_audit_trend_summary.latest.issuer_clear_fast_path_confirmed_exact_count,
            issuer_clear_fast_path_confirmed_alias_count: issueQueue.mapping_audit_trend_summary.latest.issuer_clear_fast_path_confirmed_alias_count,
            issuer_clear_fast_path_confirmed_topic_breakdown: issueQueue.mapping_audit_trend_summary.latest.issuer_clear_fast_path_confirmed_topic_breakdown,
            issuer_clear_still_review_count: issueQueue.mapping_audit_trend_summary.latest.issuer_clear_still_review_count,
            generic_official_count: issueQueue.mapping_audit_trend_summary.latest.generic_official_count,
            issuer_clear_bridge_rate: issueQueue.mapping_audit_trend_summary.latest.issuer_clear_bridge_rate,
            issuer_clear_topic_breakdown: issueQueue.mapping_audit_trend_summary.latest.issuer_clear_topic_breakdown,
          },
          delta: {
            issuer_clear_visible_count: issueQueue.mapping_audit_trend_summary.delta.issuer_clear_visible_count,
            issuer_clear_exact_code_count: issueQueue.mapping_audit_trend_summary.delta.issuer_clear_exact_code_count,
            issuer_clear_alias_match_count: issueQueue.mapping_audit_trend_summary.delta.issuer_clear_alias_match_count,
            issuer_clear_fast_path_confirmed_count: issueQueue.mapping_audit_trend_summary.delta.issuer_clear_fast_path_confirmed_count,
            issuer_clear_fast_path_confirmed_exact_count: issueQueue.mapping_audit_trend_summary.delta.issuer_clear_fast_path_confirmed_exact_count,
            issuer_clear_fast_path_confirmed_alias_count: issueQueue.mapping_audit_trend_summary.delta.issuer_clear_fast_path_confirmed_alias_count,
            issuer_clear_fast_path_confirmed_topic_breakdown: issueQueue.mapping_audit_trend_summary.delta.issuer_clear_fast_path_confirmed_topic_breakdown,
            issuer_clear_still_review_count: issueQueue.mapping_audit_trend_summary.delta.issuer_clear_still_review_count,
            generic_official_count: issueQueue.mapping_audit_trend_summary.delta.generic_official_count,
            issuer_clear_bridge_rate: issueQueue.mapping_audit_trend_summary.delta.issuer_clear_bridge_rate,
            issuer_clear_topic_breakdown: issueQueue.mapping_audit_trend_summary.delta.issuer_clear_topic_breakdown,
          },
        }
      : null;
  const summaryIssuerClearTrendRateLabel = summaryIssuerClearTrend
    ? `${typeof summaryIssuerClearTrend.first.issuer_clear_bridge_rate === "number" ? Math.round(summaryIssuerClearTrend.first.issuer_clear_bridge_rate * 100) : "--"}% -> ${typeof summaryIssuerClearTrend.latest.issuer_clear_bridge_rate === "number" ? Math.round(summaryIssuerClearTrend.latest.issuer_clear_bridge_rate * 100) : "--"}% across ${summaryIssuerClearTrend.checkpoint_count} checkpoints`
    : "no issuer-clear audit checkpoint is visible in the shared summary yet";
  const summaryIssuerClearTrendSourceLabel = summary.issuer_clear_trend_summary
    ? "summary-backed issuer-clear trend"
    : issueQueue.mapping_audit_trend_summary
      ? "queue-backed issuer-clear trend fallback"
      : "no issuer-clear trend snapshot yet";
  const summaryIssuerClearTrendTopicDelta = formatIssuerClearTopicTrendDelta(
    summaryIssuerClearTrend?.delta?.issuer_clear_topic_breakdown,
  );
  const summaryIssuerClearLastCollect = summary.issuer_clear_last_collect_summary
    ? summary.issuer_clear_last_collect_summary
    : issueQueue.last_collect_summary
      ? {
          captured_at: issueQueue.last_collect_summary.captured_at,
          collector_mode: issueQueue.last_collect_summary.collector_mode,
          collected_count: issueQueue.last_collect_summary.collected_count,
          classified_count: issueQueue.last_collect_summary.classified_count,
          issuer_clear_visible_count: issueQueue.last_collect_summary.issuer_clear_visible_count,
          issuer_clear_exact_code_count: issueQueue.last_collect_summary.issuer_clear_exact_code_count,
          issuer_clear_alias_match_count: issueQueue.last_collect_summary.issuer_clear_alias_match_count,
          issuer_clear_fast_path_pending_count: issueQueue.last_collect_summary.issuer_clear_fast_path_pending_count,
          issuer_clear_fast_path_pending_exact_count: issueQueue.last_collect_summary.issuer_clear_fast_path_pending_exact_count,
          issuer_clear_fast_path_pending_alias_count: issueQueue.last_collect_summary.issuer_clear_fast_path_pending_alias_count,
          issuer_clear_fast_path_pending_topic_breakdown: issueQueue.last_collect_summary.issuer_clear_fast_path_pending_topic_breakdown,
          issuer_clear_still_review_count: issueQueue.last_collect_summary.issuer_clear_still_review_count,
          generic_official_count: issueQueue.last_collect_summary.generic_official_count,
          issuer_clear_bridge_rate: issueQueue.last_collect_summary.issuer_clear_bridge_rate,
          mapping_method_counts: issueQueue.last_collect_summary.mapping_method_counts,
          source_counts: issueQueue.last_collect_summary.source_counts,
          issuer_clear_topic_breakdown: issueQueue.last_collect_summary.issuer_clear_topic_breakdown,
        }
      : null;
  const summaryIssuerClearCurrentTopicBreakdown =
    summary.issuer_clear_topic_breakdown ||
    issueQueue.mapping_audit?.issuer_clear_topic_breakdown ||
    summaryIssuerClearTrend?.latest?.issuer_clear_topic_breakdown ||
    null;
  const summaryIssuerClearTopicMix = formatIssuerClearTopicMix(summaryIssuerClearCurrentTopicBreakdown);
  const summaryIssuerClearLastCollectTopicMix = formatIssuerClearTopicMix(summaryIssuerClearLastCollect?.issuer_clear_topic_breakdown);
  const summaryIssuerClearTopicFocusLabel = formatIssuerClearTopicFocusLabel(
    summaryIssuerClearCurrentTopicBreakdown,
    summaryIssuerClearLastCollect?.issuer_clear_topic_breakdown,
    summaryIssuerClearTrend?.delta?.issuer_clear_topic_breakdown,
  );
  const summaryIssuerClearTopicFocusReason = formatIssuerClearTopicFocusReason(
    summaryIssuerClearCurrentTopicBreakdown,
    summaryIssuerClearLastCollect?.issuer_clear_topic_breakdown,
    summaryIssuerClearTrend?.delta?.issuer_clear_topic_breakdown,
  );
  const summaryIssuerClearTopicCollectImpactLabel = formatIssuerClearTopicCollectImpactLabel(
    summaryIssuerClearCurrentTopicBreakdown,
    summaryIssuerClearLastCollect?.issuer_clear_topic_breakdown,
    summaryIssuerClearTrend?.delta?.issuer_clear_topic_breakdown,
  );
  const summaryIssuerClearBacklogVsProgressLabel = formatIssuerClearTopicBacklogVsProgressLabel(
    summaryIssuerClearCurrentTopicBreakdown,
    summaryIssuerClearLastCollect?.issuer_clear_topic_breakdown,
    summaryIssuerClearTrend?.delta?.issuer_clear_topic_breakdown,
  );
  const summaryIssuerClearStalledLabel = formatIssuerClearTopicStalledLabel(
    summaryIssuerClearCurrentTopicBreakdown,
    summaryIssuerClearLastCollect?.issuer_clear_topic_breakdown,
    summaryIssuerClearTrend?.delta?.issuer_clear_topic_breakdown,
  );
  const summaryIssuerClearPromotionPaceLabel = formatIssuerClearTopicPromotionPaceLabel(
    summaryIssuerClearCurrentTopicBreakdown,
    summaryIssuerClearLastCollect?.issuer_clear_topic_breakdown,
    summaryIssuerClearTrend?.delta?.issuer_clear_topic_breakdown,
  );
  const summaryIssuerClearOutpacedLabel = formatIssuerClearTopicOutpacedLabel(
    summaryIssuerClearCurrentTopicBreakdown,
    summaryIssuerClearLastCollect?.issuer_clear_topic_breakdown,
    summaryIssuerClearTrend?.delta?.issuer_clear_topic_breakdown,
  );
  const summaryIssuerClearPromotionDeficitLabel = formatIssuerClearTopicPromotionDeficitLabel(
    summaryIssuerClearCurrentTopicBreakdown,
    summaryIssuerClearLastCollect?.issuer_clear_topic_breakdown,
    summaryIssuerClearTrend?.delta?.issuer_clear_topic_breakdown,
  );
  const summaryIssuerClearIntakeGapLabel = formatIssuerClearIntakeGapLabel(
    summaryIssuerClearVisibleCount,
    summaryIssuerClearLastCollect,
    summary.issue_queue_count ?? liveQueueCount,
  );
  const summaryIssuerClearLastCollectRateLabel = summaryIssuerClearLastCollect
    ? `${typeof summaryIssuerClearLastCollect.issuer_clear_bridge_rate === "number" ? Math.round(summaryIssuerClearLastCollect.issuer_clear_bridge_rate * 100) : "--"}% auto-bridged in the latest issuer-clear collect`
    : "no issuer-clear collect snapshot is visible yet";
  const summaryIssuerClearLastCollectSourceLabel = summary.issuer_clear_last_collect_summary
    ? "summary-backed issuer-clear collect snapshot"
    : issueQueue.last_collect_summary
      ? "queue-backed issuer-clear collect fallback"
      : "no issuer-clear collect snapshot yet";
  const bridgeUpgradeTopicRollup = Array.from(
    sharedOfficialEvidenceItems.reduce((map, item) => {
      const key = bridgeUpgradeTopicKey(item) || String(item.source_name || item.title || "official_bridge").trim();
      const itemInScope = String(item.bridge_scope_priority || deriveOfficialBridgeContract(item)?.scopePriority || "").trim() === "inside initial 90% target";
      const existing = map.get(key) || {
        key,
        label: bridgeUpgradeTopicLabel(item),
        count: 0,
        inScopeCount: 0,
        fallbackCount: 0,
        taxonomyTarget: bridgeUpgradeTaxonomyTargetLabel(item),
        nextAction: bridgeUpgradeNextActionLabel(item),
        sampleClaimContext: "",
        sampleIssuerContext: "",
        sampleSourceName: "",
        sampleInScope: false,
        sampleMatchStatus: "",
      };
      existing.count += 1;
      if (itemInScope) {
        existing.inScopeCount += 1;
      }
      if (usesLegacyOfficialBridgeFallback(item)) {
        existing.fallbackCount += 1;
      }
      if (!existing.sampleClaimContext || (itemInScope && !existing.sampleInScope)) {
        existing.sampleClaimContext = renderClaimContext(item);
        existing.sampleIssuerContext = renderIssuerContext(item);
        existing.sampleSourceName = String(item.source_name || item.title || "--").trim() || "--";
        existing.sampleInScope = itemInScope;
        existing.sampleMatchStatus = bridgeUpgradeSampleMatchStatusLabel(item);
      }
      map.set(key, existing);
      return map;
    }, new Map<string, {
      key: string;
      label: string;
      count: number;
      inScopeCount: number;
      fallbackCount: number;
      taxonomyTarget: string;
      nextAction: string;
      sampleClaimContext: string;
      sampleIssuerContext: string;
      sampleSourceName: string;
      sampleInScope: boolean;
      sampleMatchStatus: string;
    }>()),
  )
    .map(([, value]) => value)
    .sort((left, right) => right.inScopeCount - left.inScopeCount || right.count - left.count || left.label.localeCompare(right.label));
  const bridgeEvidenceCoveragePct =
    evidenceItems.length > 0 ? Math.round((bridgeEvidenceDisplayCount / evidenceItems.length) * 100) : null;
  const bridgeUpgradeCandidatePct =
    sharedEvidenceDisplayCount > 0 ? Math.round((bridgeUpgradeCandidateCount / sharedEvidenceDisplayCount) * 100) : null;
  const promotedDisplayCount = summary.promoted_item_count ?? promotedItems.length;
  const mappingReviewDisplayCount = summary.mapping_review_required_count ?? mappingAuditItems.filter((item) => item.review_required).length;
  const mappingEvidenceOnlyWindow = queueAuditWindowEmpty && queueItems.length <= 0 && evidenceItems.length > 0;
  const [bulkFastPathFamilyPending, setBulkFastPathFamilyPending] = useState<string | null>(null);
  const [bulkPromoteFastPathFamilyPending, setBulkPromoteFastPathFamilyPending] = useState<string | null>(null);

  const setIssueOperatorState = (
    item: ResearchLabRecentItem,
    patch: { seen?: boolean; hidden?: boolean; review_status?: string; mapping_audit_status?: string },
  ) => {
    operatorStateMutation.mutate({
      issue_id: item.item_id,
      ...patch,
    });
  };

  const toggleReviewStatus = (item: ResearchLabRecentItem) => {
    setIssueOperatorState(item, {
      review_status: item.review_status === "operator_review" ? "pending" : "operator_review",
    });
  };

  const setMappingAuditStatus = (item: ResearchLabRecentItem, status: string) => {
    setIssueOperatorState(item, {
      mapping_audit_status: status,
      review_status: status === "confirmed_match" ? "operator_review" : item.review_status ?? "operator_review",
    });
  };

  const confirmFocusedFastPathFamilyBatch = async () => {
    if (!mappingFastPathTitle || filteredMappingFastPathIssueAuditItems.length <= 0) return;
    const pendingItems = filteredMappingFastPathIssueAuditItems.filter((item) => item.mapping_audit_status !== "confirmed_match");
    if (pendingItems.length <= 0) return;
    setBulkFastPathFamilyPending(mappingFastPathTitle);
    try {
      for (const item of pendingItems) {
        await operatorStateMutation.mutateAsync({
          issue_id: item.item_id,
          mapping_audit_status: "confirmed_match",
          review_status: "operator_review",
        });
      }
      await issueQueueQuery.refetch();
      await summaryQuery.refetch();
    } finally {
      setBulkFastPathFamilyPending(null);
    }
  };

  const promoteFocusedConfirmedFamilyBatch = async () => {
    if (!mappingFastPathTitle || focusedMappingFastPathConfirmedItems.length <= 0) return;
    setBulkPromoteFastPathFamilyPending(mappingFastPathTitle);
    try {
      await promoteIssueQueueItemsMutation.mutateAsync({
        issue_ids: focusedMappingFastPathConfirmedItems.map((item) => item.item_id),
        approve_before_promote: true,
      });
      await issueQueueQuery.refetch();
      await summaryQuery.refetch();
    } finally {
      setBulkPromoteFastPathFamilyPending(null);
    }
  };

  const applySuggestion = (item: NonNullable<LongTermIssueQueue["mapping_improvement_suggestions"]>[number]) => {
    applyMappingSuggestionMutation.mutate({
      suggestion_type: item.suggestion_type,
      target_key: item.target_key,
      issue_ids: item.issue_ids,
    });
  };

  return (
    <div className="page-grid research-lab-grid">
      <Panel
        title="AI Research Lab"
        eyebrow="paper-only 운영 워크플로"
        className="page-main page-main-wide detail-events-panel"
        actions={
          <div className="research-lab-actions">
            <button
              type="button"
              className="soft-button"
              onClick={() => {
                void summaryQuery.refetch();
                void issueQueueQuery.refetch();
              }}
              disabled={summaryQuery.isFetching || issueQueueQuery.isFetching}
            >
              {summaryQuery.isFetching || issueQueueQuery.isFetching ? "새로고침 중..." : "데이터 새로고침"}
            </button>
            <Link to="/longterm" className="link-button">
              장기 리서치 보기
            </Link>
          </div>
        }
      >
        <div className="research-lab-hero">
          <div className="detail-note">
            <strong>수집은 AI Research, 점수 반영은 Long-Term</strong>
            <p>여기는 최신 뉴스와 공시를 넓게 모아 분류와 매핑 상태를 보는 화면입니다. 실주문 권한은 없고, 승인된 근거만 Long-Term으로 넘어갑니다.</p>
          </div>
          <div className="summary-grid">
            <div className="detail-data-card">
              <span>Scope</span>
              <strong>{summary.scope}</strong>
              <small>{`paper_only=${String(summary.paper_only)}`}</small>
            </div>
            <div className="detail-data-card">
              <span>Latest raw issues</span>
              <strong>{latestItems.length}</strong>
            </div>
            <div className="detail-data-card">
              <span>Review queue</span>
              <strong>{reviewQueueDisplayCount}</strong>
              <small>{reviewQueueWindowEmpty ? "summary-backed backlog" : "live queue backlog"}</small>
            </div>
            <div className="detail-data-card">
              <span>Promoted</span>
              <strong>{promotedDisplayCount}</strong>
              <small>
                {queueMismatchActive
                  ? `${bridgeEvidenceDisplayCount} bridge / ${sharedEvidenceDisplayCount} shared`
                  : "summary-aligned evidence"}
              </small>
            </div>
            <div className="detail-data-card">
              <span>Bridge evidence</span>
              <strong>{bridgeEvidenceDisplayCount}</strong>
              <small>
                {bridgeEvidenceCoveragePct === null
                  ? "no evidence window"
                  : `${bridgeEvidenceCoveragePct}% of visible evidence carries direct bridge context`}
              </small>
            </div>
            <div className="detail-data-card">
              <span>Shared evidence</span>
              <strong>{sharedEvidenceDisplayCount}</strong>
              <small>
                {queueMismatchActive
                  ? `${sharedOfficialEvidenceDisplayCount} official / ${sharedMethodologyEvidenceDisplayCount} methodology`
                  : "shared research context"}
              </small>
            </div>
            <div className="detail-data-card">
              <span>Bridge upgrade</span>
              <strong>{bridgeUpgradeCandidateCount}</strong>
              <small>
                {bridgeUpgradeCandidatePct === null
                  ? "no shared evidence window"
                  : `${bridgeUpgradeCandidatePct}% of shared evidence is official context and closest to bridge promotion${bridgeUpgradeSourceMix ? ` (${bridgeUpgradeSourceMix})` : ""}`}
              </small>
              <small>{bridgeUpgradeTemplateMix || "no bridge-upgrade template mix"}</small>
              <small>{bridgeUpgradeActionMix || "no bridge-upgrade action mix"}</small>
              <small>{bridgeUpgradeGapMix || "no bridge-upgrade field gaps"}</small>
              <small>
                {bridgeUpgradeFallbackCount > 0
                  ? `fallback-derived ${bridgeUpgradeFallbackCount} legacy official rows restored from source-name/url hints`
                  : "live rows already carry explicit bridge guidance"}
              </small>
            </div>
            <div className="detail-data-card">
              <span>Issuer-clear official</span>
              <strong>{summaryIssuerClearVisibleCount}</strong>
              <small>{`summary issuer-clear exact ${summaryIssuerClearExactCodeCount} / alias ${summaryIssuerClearAliasMatchCount} / review ${summaryIssuerClearStillReviewCount}`}</small>
              <small>{`summary issuer-clear visible ${summaryIssuerClearVisibleCount} / generic official ${summaryGenericOfficialDirectoryCount}`}</small>
              <small>
                {summaryIssuerClearFastPathPendingCount > 0
                  ? `fast-path pending exact ${summaryIssuerClearFastPathPendingExactCount} / alias ${summaryIssuerClearFastPathPendingAliasCount} / total ${summaryIssuerClearFastPathPendingCount}`
                  : "no issuer-clear fast-path audit batch is visible yet"}
              </small>
              <small>
                {summaryIssuerClearFastPathConfirmedCount > 0
                  ? `fast-path confirmed exact ${summaryIssuerClearFastPathConfirmedExactCount} / alias ${summaryIssuerClearFastPathConfirmedAliasCount} / total ${summaryIssuerClearFastPathConfirmedCount}`
                  : "no issuer-clear fast-path confirmation is visible yet"}
              </small>
              <small>{summaryIssuerClearFastPathTopicLabel || "no issuer-clear fast-path topic focus is visible yet"}</small>
              <small>{summaryIssuerClearFastPathReasonLabel || "no issuer-clear fast-path audit reason is visible yet"}</small>
              <small>{summaryIssuerClearFastPathConfirmedTopicLabel || "no issuer-clear fast-path confirmed topic is visible yet"}</small>
              <small>{summaryIssuerClearFastPathConversionLabel || "no issuer-clear fast-path conversion is visible yet"}</small>
              <small>{summaryIssuerClearFastPathLiftLabel || "no issuer-clear fast-path audit lift is visible yet"}</small>
              <small>{summaryIssuerClearFastPathProjectionLabel || "no issuer-clear fast-path audit projection is visible yet"}</small>
              <small>{summaryIssuerClearFastPathCompletionLabel || "no issuer-clear fast-path completion signal is visible yet"}</small>
              <small>{summaryIssuerClearFastPathConcentrationLabel || "no issuer-clear fast-path concentration is visible yet"}</small>
              <small>{`scoped official audited ${Math.round(summaryIssuerClearScopedConfirmedRate * 100)}% / confirmed ${summaryIssuerClearFastPathConfirmedCount} / visible ${summaryIssuerClearVisibleCount}`}</small>
              <small>{`remaining queue outside narrowed official scope ${summaryIssuerClearScopedOutsideBacklogCount}`}</small>
              {summaryIssuerClearVisibleMismatchCount > 0 || summaryIssuerClearExactMismatchCount > 0 ? (
                <>
                  <small>{`summary-vs-live mismatch visible +${summaryIssuerClearVisibleMismatchCount} / exact +${summaryIssuerClearExactMismatchCount}`}</small>
                  <small>shared summary still overstates current issuer-clear official progress because promoted evidence is riding along with the raw queue window.</small>
                </>
              ) : null}
              <small>{queueFastPathTitleMixLabel || "no issuer-clear fast-path title mix is visible yet"}</small>
              <small>{queueFastPathTitleProgressLabel || "no issuer-clear fast-path title progress is visible yet"}</small>
              <small>{queueFastPathTitleFocusLabel || "no issuer-clear fast-path title focus is visible yet"}</small>
              <small>{queueFastPathTitleLeaderboardLabel || "no issuer-clear fast-path title leaderboard is visible yet"}</small>
              <small>
                {summaryIssuerClearTrend
                  ? `fast-path confirmed trend ${(summaryIssuerClearTrend.delta.issuer_clear_fast_path_confirmed_count ?? 0) >= 0 ? "+" : ""}${summaryIssuerClearTrend.delta.issuer_clear_fast_path_confirmed_count ?? 0} / exact ${(summaryIssuerClearTrend.delta.issuer_clear_fast_path_confirmed_exact_count ?? 0) >= 0 ? "+" : ""}${summaryIssuerClearTrend.delta.issuer_clear_fast_path_confirmed_exact_count ?? 0} / alias ${(summaryIssuerClearTrend.delta.issuer_clear_fast_path_confirmed_alias_count ?? 0) >= 0 ? "+" : ""}${summaryIssuerClearTrend.delta.issuer_clear_fast_path_confirmed_alias_count ?? 0}`
                  : "no issuer-clear fast-path confirmed trend is visible yet"}
              </small>
              <small>{summaryIssuerClearTopicMix || "no issuer-clear topic mix is visible in the shared summary yet"}</small>
              <small>{summaryIssuerClearTopicFocusLabel || "no issuer-clear topic focus is visible yet"}</small>
              <small>{summaryIssuerClearTopicFocusReason || "no issuer-clear topic focus reason is visible yet"}</small>
              <small>{summaryIssuerClearTopicCollectImpactLabel || "no issuer-clear collect impact is visible yet"}</small>
              <small>{summaryIssuerClearBacklogVsProgressLabel || "no issuer-clear backlog-vs-progress signal is visible yet"}</small>
              <small>{summaryIssuerClearStalledLabel || "no stalled issuer-clear topic is visible yet"}</small>
              <small>{summaryIssuerClearPromotionPaceLabel || "no issuer-clear promotion pace signal is visible yet"}</small>
              <small>{summaryIssuerClearOutpacedLabel || "no issuer-clear outpaced signal is visible yet"}</small>
              <small>{summaryIssuerClearPromotionDeficitLabel || "no issuer-clear promotion deficit is visible yet"}</small>
              <small>{summaryIssuerClearIntakeGapLabel || "live issuer-clear official intake is visible"}</small>
              <small>{summaryIssuerClearBridgeRateLabel}</small>
            </div>
            <div className="detail-data-card">
              <span>Issuer-clear trend</span>
              <strong>{summaryIssuerClearTrend ? formatTrendPctDelta(summaryIssuerClearTrend.delta.issuer_clear_bridge_rate) : "--"}</strong>
              <small>{summaryIssuerClearTrendRateLabel}</small>
              <small>
                {summaryIssuerClearTrend
                  ? `exact ${summaryIssuerClearTrend.first.issuer_clear_exact_code_count} -> ${summaryIssuerClearTrend.latest.issuer_clear_exact_code_count} / alias ${summaryIssuerClearTrend.first.issuer_clear_alias_match_count} -> ${summaryIssuerClearTrend.latest.issuer_clear_alias_match_count} / review ${summaryIssuerClearTrend.first.issuer_clear_still_review_count} -> ${summaryIssuerClearTrend.latest.issuer_clear_still_review_count}`
                  : "no issuer-clear count trend is visible yet"}
              </small>
              <small>{summaryIssuerClearTrendTopicDelta || "no issuer-clear topic trend delta is visible yet"}</small>
              <small>{summaryIssuerClearTrendSourceLabel}</small>
            </div>
            <div className="detail-data-card">
              <span>Last issuer-clear collect</span>
              <strong>{summaryIssuerClearLastCollect ? formatTrendPctDelta(summaryIssuerClearLastCollect.issuer_clear_bridge_rate) : "--"}</strong>
              <small>
                {summaryIssuerClearLastCollect
                  ? `latest collect exact ${summaryIssuerClearLastCollect.issuer_clear_exact_code_count} / alias ${summaryIssuerClearLastCollect.issuer_clear_alias_match_count} / review ${summaryIssuerClearLastCollect.issuer_clear_still_review_count}`
                  : "no issuer-clear collect snapshot is visible yet"}
              </small>
              <small>
                {summaryIssuerClearLastCollect
                  ? `latest collect visible ${summaryIssuerClearLastCollect.issuer_clear_visible_count} / generic official ${summaryIssuerClearLastCollect.generic_official_count} / classified ${summaryIssuerClearLastCollect.classified_count} of ${summaryIssuerClearLastCollect.collected_count}`
                  : "run a scoped collect to capture issuer-clear official intake"}
              </small>
              <small>{summaryIssuerClearLastCollectTopicMix || "no issuer-clear topic mix is visible in the latest collect snapshot yet"}</small>
              <small>{summaryIssuerClearLastCollectRateLabel}</small>
              <small>{summaryIssuerClearLastCollectSourceLabel}</small>
            </div>
            <div className="detail-data-card">
              <span>Mapping review</span>
              <strong>{mappingReviewDisplayCount}</strong>
              <small>
                {queueAuditWindowEmpty
                  ? `${bridgeReviewDisplayCount} bridge / ${sharedReviewDisplayCount} shared`
                  : "queue-backed mapping review count"}
              </small>
            </div>
            <div className="detail-data-card">
              <span>Bridge review</span>
              <strong>{bridgeReviewDisplayCount}</strong>
              <small>{queueAuditWindowEmpty ? "direct bridge context" : "live bridge review rows"}</small>
            </div>
            <div className="detail-data-card">
              <span>Shared review</span>
              <strong>{sharedReviewDisplayCount}</strong>
              <small>{queueAuditWindowEmpty ? "methodology/policy context" : "live shared review rows"}</small>
            </div>
            <div className="detail-data-card">
              <span>Audited match rate</span>
              <strong>
                {typeof issueQueue.mapping_audit?.audited_match_rate === "number"
                  ? `${Math.round(issueQueue.mapping_audit.audited_match_rate * 100)}%`
                  : "--"}
              </strong>
              <small>{`target ${Math.round((issueQueue.mapping_audit?.target_match_rate ?? 0.9) * 100)}%`}</small>
            </div>
            <div className="detail-data-card">
              <span>Reviewed mappings</span>
              <strong>{issueQueue.mapping_audit?.reviewed_count ?? summary.mapping_reviewed_count ?? 0}</strong>
            </div>
            <div className="detail-data-card">
              <span>Hidden / seen</span>
              <strong>{`${issueQueue.counts?.hidden ?? summary.hidden_item_count ?? hiddenSeenItems.filter((item) => item.hidden).length} / ${issueQueue.counts?.seen ?? summary.seen_item_count ?? hiddenSeenItems.filter((item) => item.seen).length}`}</strong>
            </div>
            <div className="detail-data-card">
              <span>Issue queue</span>
              <strong>{liveQueueCount}</strong>
              <small>{queueMismatchActive ? "live queue window" : "live queue aligned"}</small>
            </div>
            <div className="detail-data-card">
              <span>Queue vs summary</span>
              <strong>{`${liveQueueCount} live / ${reviewQueueDisplayCount} backlog`}</strong>
              <small>
                {queueMismatchActive
                  ? `${summary.promoted_item_count ?? 0} promoted / ${recent_research_items.length} research items still visible in shared summary`
                  : "live queue and shared summary are aligned in the current window"}
              </small>
            </div>
            <div className="detail-data-card">
              <span>Evidence</span>
              <strong>{summary.evidence_item_count ?? 0}</strong>
            </div>
            <div className="detail-data-card">
              <span>Event cache</span>
              <strong>{summary.event_cache_count}</strong>
              <small>{freshness_contract ? `${freshness_contract.stock_event_cache_max_age_minutes}m window` : "--"}</small>
            </div>
            <div className="detail-data-card">
              <span>Generated</span>
              <strong>{formatDateTime(summary.generated_at)}</strong>
            </div>
          </div>
          <div className="longterm-policy-line">
            <StatusBadge tone={boolTone(summary.paper_only)}>paper-only</StatusBadge>
            <StatusBadge tone={summary.live_ordering_enabled ? "danger" : "muted"}>
              {summary.live_ordering_enabled ? "live linked" : "live disconnected"}
            </StatusBadge>
            <span>{`recent_research_items ${recent_research_items.length}`}</span>
            <span>{`issue_queue_items ${issueQueue.items.length}`}</span>
            <span>{`operator_views ${operator_views.length}`}</span>
            <span>{`freshness_contract ${freshness_contract ? "ready" : "missing"}`}</span>
            <span>{`guardrail_items ${guardrail_items.length}`}</span>
          </div>
          <WorkspaceRuntimeStrip
            health={workspaceHealthQuery.data}
            signature={workspaceSignatureQuery.data}
            loading={workspaceHealthQuery.isLoading || workspaceSignatureQuery.isLoading}
            errorMessage={runtimeErrorMessage}
          />
        </div>
      </Panel>

      <nav className="tab-row compact research-lab-tabs" aria-label="AI Research workflow tabs">
        {RESEARCH_LAB_TABS.map((tab) => (
          <button
            key={tab.key}
            type="button"
            className={`tab-button${activeTab === tab.key ? " active" : ""}`}
            onClick={() => handleTabChange(tab.key)}
          >
            {tab.label}
            <span>
              {tab.key === "latest"
                ? latestItems.length
                : tab.key === "review"
                  ? reviewTabCount
                  : tab.key === "mapping"
                    ? mappingAuditItems.length
                    : tab.key === "promoted"
                      ? promotedItems.length
                      : tab.key === "hidden"
                        ? hiddenSeenItems.length
                        : operator_views.length + summary.modules.length}
            </span>
          </button>
        ))}
      </nav>

      {activeTab === "latest" ? (
        <Panel title="최신 이슈" eyebrow="raw issue feed" className="page-main page-main-wide detail-events-panel">
          <div className="longterm-policy-line">
            <StatusBadge tone="info">Raw issues only</StatusBadge>
            <span>여기서는 아직 승격되지 않은 최신 뉴스/공시 큐만 봅니다.</span>
          </div>
          <ResearchLabItemTable
            items={latestItems}
            emptyTitle="최신 raw issue가 없습니다."
            emptyDescription="issue queue를 먼저 collect/classify 해야 합니다."
            onToggleReviewStatus={toggleReviewStatus}
            onToggleHidden={(item) => setIssueOperatorState(item, { hidden: !item.hidden })}
            onToggleSeen={(item) => setIssueOperatorState(item, { seen: !item.seen })}
          />
        </Panel>
      ) : null}

      {activeTab === "review" ? (
        <Panel title="검토 대기" eyebrow="high-risk / low-confidence review queue" className="page-main page-main-wide detail-events-panel">
          <div className="longterm-policy-line">
            <StatusBadge tone="warning">Review queue</StatusBadge>
            <span>exact code가 아니거나 confidence가 낮으면 여기로 남깁니다.</span>
          </div>
          {reviewQueueWindowEmpty ? (
            <div className="longterm-policy-line">
              <StatusBadge tone="warning">Summary review backlog</StatusBadge>
              <span>{`pending review ${reviewQueueSummaryCount}`}</span>
              <span>The current live issue queue window is empty, but the shared summary still reports review backlog that needs a fresh collect/classify pass.</span>
            </div>
          ) : null}
          {reviewQueueWindowEmpty && summaryReviewEvidenceItems.length ? (
            <>
              <div className="longterm-policy-line">
                <StatusBadge tone="info">Summary-backed bridge review</StatusBadge>
                <span>{`bridge review candidates ${summaryBridgeReviewEvidenceItems.length}`}</span>
                <span>
                  {summaryBridgeReviewEvidenceItems.length > 0
                    ? "These promoted evidence rows still carry direct bridge fields even though the raw queue window is empty."
                    : "No review-required summary rows currently carry direct bridge fields, so the remaining backlog is shared research context only."}
                </span>
              </div>
              {summaryBridgeReviewEvidenceItems.length <= 0 ? (
                <div className="longterm-policy-line">
                  <StatusBadge tone="muted">Direct bridge backlog</StatusBadge>
                  <span>No review-required summary rows currently carry direct bridge fields.</span>
                </div>
              ) : null}
              <ResearchLabItemTable
                items={summaryBridgeReviewEvidenceItems.slice(0, 3)}
                emptyTitle="summary-backed evidence review媛 ?놁뒿?덈떎."
                emptyDescription="review-required濡? ??몄뒪?덈맂 promoted evidence媛 ?놁쓣 ?뚯뿉留??댁뒗 fallback section??鍮꾩뼱 ?덉뒿?덈떎."
                onToggleReviewStatus={() => {}}
                onToggleHidden={() => {}}
                onToggleSeen={() => {}}
                showOperatorActions={false}
              />
            </>
          ) : null}
          {reviewQueueWindowEmpty && summarySharedReviewEvidenceItems.length ? (
            <>
              <div className="longterm-policy-line">
                <StatusBadge tone="muted">Shared research review</StatusBadge>
                <span>{`shared review context ${summarySharedReviewEvidenceItems.length}`}</span>
                <span>These summary-backed methodology or policy rows still need review, but they do not carry direct bridge fields for mapping actions.</span>
              </div>
              <ResearchLabItemTable
                items={summarySharedReviewEvidenceItems.slice(0, 3)}
                emptyTitle="No shared research review rows are available."
                emptyDescription="Shared review context appears only when promoted evidence still needs operator review without direct bridge fields."
                onToggleReviewStatus={() => {}}
                onToggleHidden={() => {}}
                onToggleSeen={() => {}}
                showOperatorActions={false}
              />
            </>
          ) : null}
          <ResearchLabItemTable
            items={reviewQueueItems}
            emptyTitle="검토 대기 이슈가 없습니다."
            emptyDescription="현재 summary 범위에서는 추가 검토가 필요한 raw issue가 없습니다."
            onToggleReviewStatus={toggleReviewStatus}
            onToggleHidden={(item) => setIssueOperatorState(item, { hidden: !item.hidden })}
            onToggleSeen={(item) => setIssueOperatorState(item, { seen: !item.seen })}
          />
        </Panel>
      ) : null}

      {activeTab === "mapping" ? (
        <Panel title="매핑 감사" eyebrow="news-topic -> internal taxonomy bridge" className="page-main page-main-wide detail-events-panel">
          <div className="longterm-policy-line">
            <StatusBadge tone={issueQueue.mapping_audit?.target_met ? "positive" : "warning"}>90% match target</StatusBadge>
            <span>{`exact/alias ${issueQueue.counts?.exact_or_alias ?? 0}`}</span>
            <span>{`high-confidence ${issueQueue.counts?.high_confidence ?? 0}`}</span>
            <span>{`queue issuer-clear exact ${issueQueue.counts?.issuer_clear_exact_code ?? 0} / alias ${issueQueue.counts?.issuer_clear_alias_match ?? 0} / review ${issueQueue.counts?.issuer_clear_still_review ?? 0}`}</span>
            <span>{`queue issuer-clear visible ${issueQueue.counts?.issuer_clear_visible ?? 0} / generic official ${issueQueue.counts?.generic_official ?? 0}`}</span>
            <span>뉴스 표현과 내부 분류가 실제로 어떻게 연결됐는지, 운영자가 맞음/오류/분류 보강으로 직접 판정하는 감사판입니다.</span>
          </div>
          <div className="longterm-policy-line">
            <StatusBadge tone="info">Scoped audit scope</StatusBadge>
            <span>Target the first audited 90% on disclosures, repeatable issuer events, and issuer-clear official updates.</span>
            <span>Issuer-clear bridge progress</span>
            <span>{`exact-code ${formatInteger(issuerClearOfficialExactCodeCount)} / alias-match ${formatInteger(issuerClearOfficialAliasMatchCount)} / still-review ${formatInteger(issuerClearOfficialReviewRequiredCount)}`}</span>
            <span>{`issuer-clear visible ${formatInteger(issuerClearOfficialVisibleCount)} / generic official ${formatInteger(genericOfficialDirectoryCount)}`}</span>
            <span>{summaryIssuerClearScopeStatusLabel}</span>
            <span>Use this narrowed official scope to decide whether bridge coverage is really improving before talking about broader article matching.</span>
            <span>Keep mixed-issuer narrative articles, methodology references, and weak-signal rows in review-first lanes until bridge evidence is stronger.</span>
            <span>Promote official bridge candidates before claiming broad article coverage.</span>
          </div>
          <div className="longterm-policy-line">
            <StatusBadge tone="info">Promoted bridge coverage</StatusBadge>
            <span>{`bridge-linked ${bridgeEvidenceDisplayCount} / official ${sharedOfficialEvidenceDisplayCount} / methodology ${sharedMethodologyEvidenceDisplayCount}`}</span>
            <span>
              {bridgeEvidenceCoveragePct === null
                ? "No promoted evidence is visible in the current window yet."
                : `${bridgeEvidenceCoveragePct}% of visible promoted evidence carries direct bridge context for mapping actions.`}
            </span>
          </div>
          <div className="longterm-policy-line">
            <StatusBadge tone="warning">Bridge-upgrade queue</StatusBadge>
            <span>{`official context ${bridgeUpgradeCandidateCount} / methodology ${sharedMethodologyEvidenceDisplayCount}`}</span>
            <span>{bridgeUpgradeSourceMix || "No official source-tier mix is available in the current window."}</span>
            <span>{bridgeUpgradeTemplateMix || "No bridge-upgrade template mix is available in the current window."}</span>
            <span>{bridgeUpgradeScopeMix || "No bridge-upgrade audit scope mix is available in the current window."}</span>
            <span>{bridgeUpgradePriorityMix || "No bridge-upgrade scope-fit mix is available in the current window."}</span>
            <span>{`in-scope ${bridgeUpgradeInScopeCount} / out-of-scope ${bridgeUpgradeOutOfScopeCount}`}</span>
            <span>{bridgeUpgradeActionMix || "No bridge-upgrade action mix is available in the current window."}</span>
            <span>{bridgeUpgradeGapMix || "No bridge-upgrade field-gap mix is available in the current window."}</span>
            <span>
              {bridgeUpgradeFallbackCount > 0
                ? `fallback-derived ${bridgeUpgradeFallbackCount} legacy official rows restored from source-name/url hints`
                : "Live rows already carry explicit bridge guidance."}
            </span>
            <span>
              {bridgeUpgradeCandidateCount > 0
                ? "Official market or disclosure context is the nearest next target for alias/news-topic/taxonomy bridge upgrades."
                : "No official shared context is waiting for bridge-upgrade work in the current window."}
            </span>
          </div>
          {queueAuditWindowEmpty && summaryBackfillAvailable ? (
            <div className="longterm-policy-line">
              <StatusBadge tone="warning">Queue snapshot empty</StatusBadge>
              <span>{`summary-backed research items ${recent_research_items.length}`}</span>
              <span>{`promoted ${summary.promoted_item_count ?? 0} / pending review ${summary.pending_review_count ?? 0}`}</span>
              <span>The current live queue window is empty, but the shared summary still carries promoted evidence and review counts for operator context.</span>
            </div>
          ) : null}
          <div className="longterm-policy-line">
            <StatusBadge tone="info">Mapping sections</StatusBadge>
            <span>Use `?mapping_section=` to jump straight into combo selection or calibration QA.</span>
            {RESEARCH_LAB_MAPPING_SECTIONS.map((section) => (
              <button
                key={section.key}
                type="button"
                className="soft-button"
                aria-pressed={mappingSection === section.key}
                onClick={() => handleMappingSectionChange(section.key)}
              >
                {section.label}
              </button>
            ))}
          </div>
          <MappingAuditScorecard
            issueQueue={issueQueue}
            savedEvidenceRepairStatus={summary.saved_evidence_repair_status}
            summaryActionSummary={summary.mapping_audit_action_summary}
            phase1500={phase1500}
            mappingExpansionLinkage={mappingExpansionLinkage}
            mappingLane={mappingLane}
            mappingAuditItems={mappingAuditItems}
            onMappingLaneChange={handleMappingLaneChange}
          />
          <MappingApplyImpactPanel issueQueue={issueQueue} />
          {focusedMappingLane && focusedLaneSuggestions.length ? (
            <MappingImprovementSuggestionTable
              suggestions={focusedLaneSuggestions}
              title="Focused lane suggestions"
              description={`Shows alias/news-topic/taxonomy proposals that directly touch ${focusedMappingLane.lane_label}.`}
              onApplySuggestion={applySuggestion}
              applyingKey={
                applyMappingSuggestionMutation.isPending && applyMappingSuggestionMutation.variables
                  ? `${applyMappingSuggestionMutation.variables.suggestion_type}:${applyMappingSuggestionMutation.variables.target_key}`
                  : null
              }
            />
          ) : focusedMappingLane ? (
            <div className="longterm-policy-line">
              <StatusBadge tone="muted">Focused lane suggestions</StatusBadge>
              <span>No alias/news-topic/taxonomy proposals directly touch this focused lane yet.</span>
              <span>Keep collecting reviewed mapping evidence or switch lanes if the staged backlog is moving faster elsewhere.</span>
            </div>
          ) : null}
          <MappingImprovementSuggestionTable
            suggestions={mappingSuggestions}
            title="Improvement suggestions"
            emptyTitle="Improvement suggestions"
            emptyDescription="No reviewed alias/news-topic/taxonomy proposals are available yet. Apply or collect reviewed mapping evidence before expecting automated bridge suggestions here."
            description="reviewed issue에서 entity alias, news-topic alias, industry override 보강 후보를 다시 뽑습니다."
            onApplySuggestion={applySuggestion}
            applyingKey={
              applyMappingSuggestionMutation.isPending && applyMappingSuggestionMutation.variables
                ? `${applyMappingSuggestionMutation.variables.suggestion_type}:${applyMappingSuggestionMutation.variables.target_key}`
                : null
            }
          />
          {mappingEvidenceOnlyWindow && summaryReviewEvidenceItems.length ? (
            <>
              <div className="longterm-policy-line">
                <StatusBadge tone="info">Summary-backed bridge mapping review</StatusBadge>
                <span>{`bridge review candidates ${summaryBridgeReviewEvidenceItems.length}`}</span>
                <span>
                  {summaryBridgeReviewEvidenceItems.length > 0
                    ? "These promoted evidence rows still need mapping audit attention because they carry direct bridge fields even though the live raw queue window is empty."
                    : "No review-required summary rows currently carry direct bridge fields for mapping actions, so the remaining backlog is shared review context only."}
                </span>
              </div>
              {summaryBridgeReviewEvidenceItems.length <= 0 ? (
                <div className="longterm-policy-line">
                  <StatusBadge tone="muted">Direct bridge backlog</StatusBadge>
                  <span>No review-required summary rows currently carry direct bridge fields for mapping actions.</span>
                </div>
              ) : null}
              <ResearchLabItemTable
                items={summaryBridgeReviewEvidenceItems.slice(0, 3)}
                emptyTitle="summary-backed bridge mapping review rows are not available."
                emptyDescription="The mapping review fallback only appears when promoted evidence still carries review-required direct bridge context."
                onToggleReviewStatus={() => {}}
                onToggleHidden={() => {}}
                onToggleSeen={() => {}}
                showOperatorActions={false}
              />
            </>
          ) : null}
          {mappingEvidenceOnlyWindow && summarySharedReviewEvidenceItems.length ? (
            <>
              <div className="longterm-policy-line">
                <StatusBadge tone="muted">Shared review context</StatusBadge>
                <span>{`shared review context ${summarySharedReviewEvidenceItems.length}`}</span>
                <span>These review-required summary rows still help with methodology context, but they do not carry direct bridge fields for mapping actions.</span>
              </div>
              <ResearchLabItemTable
                items={summarySharedReviewEvidenceItems.slice(0, 3)}
                emptyTitle="No shared review context rows are available."
                emptyDescription="Shared review context appears only when review-required summary evidence is generic methodology or policy context."
                onToggleReviewStatus={() => {}}
                onToggleHidden={() => {}}
                onToggleSeen={() => {}}
                showOperatorActions={false}
              />
            </>
          ) : null}
          {mappingEvidenceOnlyWindow ? (
            <div className="longterm-policy-line">
              <StatusBadge tone="info">Summary-backed mapping rows</StatusBadge>
              <span>{`evidence only ${evidenceItems.length} / raw issues ${queueItems.length}`}</span>
              <span>The current mapping table is populated from shared summary evidence because the live raw queue window is empty.</span>
            </div>
          ) : null}
          <div id="research-lab-mapping-fast-path-audit">
            <div className="longterm-policy-line">
              <StatusBadge tone={mappingFastPathIssueAuditItems.length > 0 ? "positive" : "muted"}>Fast-path issuer-clear audit</StatusBadge>
              <span>{`raw fast-path issues ${mappingFastPathIssueAuditItems.length}`}</span>
              <span>
                {effectiveQueueActionSummary?.fast_path_audit_focus
                  ? `focus ${issuerClearTopicShortLabel(effectiveQueueActionSummary.fast_path_audit_focus.topic_key)} / pending ${effectiveQueueActionSummary.fast_path_audit_focus.pending_count} / exact ${effectiveQueueActionSummary.fast_path_audit_focus.exact_count} / alias ${effectiveQueueActionSummary.fast_path_audit_focus.alias_count}`
                  : "No issuer-clear fast-path batch is visible in the live raw queue window."}
              </span>
              <span>{effectiveQueueActionSummary?.fast_path_audit_reason || "These are issuer-clear official rows that already have direct exact/alias mapping and only need operator confirmation."}</span>
              <span>
                {formatIssuerClearFastPathProjectionLabel(
                  mappingFastPathIssueAuditItems.length,
                  issueQueue.mapping_audit?.reviewed_count ?? summary.mapping_reviewed_count ?? 0,
                  issueQueue.mapping_audit?.confirmed_count ?? 0,
                  issueQueue.mapping_audit?.issuer_clear_visible_count ?? summaryIssuerClearVisibleCount,
                ) || "No issuer-clear fast-path audit projection is visible yet."}
              </span>
              <span>
                {formatIssuerClearFastPathCompletionLabel(
                  mappingFastPathIssueAuditItems.length,
                  issueQueue.mapping_audit?.reviewed_count ?? summary.mapping_reviewed_count ?? 0,
                  issueQueue.mapping_audit?.confirmed_count ?? 0,
                  issueQueue.mapping_audit?.issuer_clear_visible_count ?? summaryIssuerClearVisibleCount,
                  (issueQueue.mapping_audit?.issuer_clear_exact_code_count ?? summaryIssuerClearExactCodeCount) +
                    (issueQueue.mapping_audit?.issuer_clear_alias_match_count ?? summaryIssuerClearAliasMatchCount),
                  ) || "No issuer-clear fast-path completion signal is visible yet."}
              </span>
              <span>
                {formatIssuerClearFastPathConcentrationLabel(queueFastPathPendingTopicBreakdown) ||
                  "No issuer-clear fast-path concentration is visible yet."}
              </span>
              <span>{queueFastPathTitleMixLabel || "No issuer-clear fast-path title mix is visible yet."}</span>
              <span>{queueFastPathTitleProgressLabel || "No issuer-clear fast-path title progress is visible yet."}</span>
              <span>{queueFastPathTitleFocusLabel || "No issuer-clear fast-path title focus is visible yet."}</span>
              <span>{queueFastPathTitleLeaderboardLabel || "No issuer-clear fast-path title leaderboard is visible yet."}</span>
              {mappingFastPathTitle ? (
                <>
                  <span>{`focused title family ${mappingFastPathTitle} / rows ${filteredMappingFastPathIssueAuditItems.length}`}</span>
                  <span>{`focused confirmed family rows ${focusedMappingFastPathConfirmedItems.length}`}</span>
                  <button
                    type="button"
                    className="soft-button"
                    onClick={() => void confirmFocusedFastPathFamilyBatch()}
                    disabled={bulkFastPathFamilyPending === mappingFastPathTitle || filteredMappingFastPathIssueAuditItems.length <= 0}
                  >
                    {bulkFastPathFamilyPending === mappingFastPathTitle ? "Confirming family batch..." : "Confirm focused family batch"}
                  </button>
                  <button
                    type="button"
                    className="soft-button"
                    onClick={() => void promoteFocusedConfirmedFamilyBatch()}
                    disabled={bulkPromoteFastPathFamilyPending === mappingFastPathTitle || focusedMappingFastPathConfirmedItems.length <= 0}
                  >
                    {bulkPromoteFastPathFamilyPending === mappingFastPathTitle ? "Promoting confirmed family..." : "Promote focused confirmed family"}
                  </button>
                  <button type="button" className="soft-button" onClick={() => handleMappingFastPathTitleChange(null)}>
                    Clear family focus
                  </button>
                </>
              ) : null}
            </div>
            {queueFastPathTitleFamilies.length ? (
              <div className="longterm-mini-list">
                {queueFastPathTitleFamilies.map((family) => (
                  <div key={`fast-path-family-${family.title}`} className="longterm-mini-row">
                    <strong>{family.title}</strong>
                    <span>{`pending ${family.pending} / confirmed ${family.confirmed} / remaining ${family.remaining}`}</span>
                    <span>{formatIssuerClearFastPathTitleFamilyLiftLabel(family, issueQueue.counts?.issuer_clear_visible ?? 0)}</span>
                    <button type="button" className="soft-button" onClick={() => handleMappingFastPathTitleChange(family.title)}>
                      Focus family
                    </button>
                  </div>
                ))}
              </div>
            ) : null}
            <ResearchLabItemTable
              items={filteredMappingFastPathIssueAuditItems}
              emptyTitle="No fast-path issuer-clear audit rows are available."
              emptyDescription={
                mappingFastPathTitle
                  ? "The focused title family is not visible in the current live raw queue window."
                  : "The live raw queue window does not currently carry issuer-clear official rows that already have exact or alias mapping and only need audit confirmation."
              }
              onToggleReviewStatus={toggleReviewStatus}
              onToggleHidden={(item) => setIssueOperatorState(item, { hidden: !item.hidden })}
              onToggleSeen={(item) => setIssueOperatorState(item, { seen: !item.seen })}
              onSetMappingAuditStatus={setMappingAuditStatus}
              showMappingAuditActions
            />
          </div>
          <div className="longterm-policy-line">
            <StatusBadge tone="info">Raw issue mapping queue</StatusBadge>
            <span>{`raw issues ${mappingIssueAuditItems.length}`}</span>
            <span>Use this section for low-confidence queue rows that still need operator mapping decisions before promotion.</span>
          </div>
          <ResearchLabItemTable
            items={mappingIssueAuditItems}
            emptyTitle="No raw mapping audit rows are available."
            emptyDescription="The live raw queue window does not currently carry mapping-audit issue rows."
            onToggleReviewStatus={toggleReviewStatus}
            onToggleHidden={(item) => setIssueOperatorState(item, { hidden: !item.hidden })}
            onToggleSeen={(item) => setIssueOperatorState(item, { seen: !item.seen })}
            onSetMappingAuditStatus={setMappingAuditStatus}
            showMappingAuditActions
          />
          <div className="longterm-policy-line">
            <StatusBadge tone="info">Promoted evidence mapping</StatusBadge>
            <span>{`promoted evidence ${mappingBridgeEvidenceAuditItems.length}`}</span>
            <span>Bridge-linked promoted evidence stays read-only here so raw queue audit and evidence review do not get mixed together.</span>
          </div>
          <ResearchLabItemTable
            items={mappingBridgeEvidenceAuditItems}
            emptyTitle="No promoted evidence mapping rows are available."
            emptyDescription="No promoted evidence rows with direct bridge context are available in the current shared research summary."
            onToggleReviewStatus={() => {}}
            onToggleHidden={() => {}}
            onToggleSeen={() => {}}
            showOperatorActions={false}
          />
          <div className="longterm-policy-line">
            <StatusBadge tone="warning">Bridge-upgrade candidates</StatusBadge>
            <span>{`official candidates ${sharedOfficialEvidenceItems.length}`}</span>
            <span>{bridgeUpgradeTemplateMix || "No bridge-upgrade template mix is available in the current window."}</span>
            <span>{bridgeUpgradeScopeMix || "No bridge-upgrade audit scope mix is available in the current window."}</span>
            <span>{bridgeUpgradePriorityMix || "No bridge-upgrade scope-fit mix is available in the current window."}</span>
            <span>{`in-scope ${bridgeUpgradeInScopeCount} / out-of-scope ${bridgeUpgradeOutOfScopeCount}`}</span>
            <span>
              {bridgeUpgradeFallbackCount > 0
                ? `fallback-derived ${bridgeUpgradeFallbackCount} legacy official rows restored from source-name/url hints`
                : "Live rows already carry explicit bridge guidance."}
            </span>
            <span>Seed target hints attach a provisional news-topic/taxonomy starting point without auto-promoting the row.</span>
            <span>These official market or disclosure rows are the nearest next candidates for alias/news-topic/taxonomy bridge upgrades.</span>
          </div>
          <ResearchLabItemTable
            items={sharedOfficialEvidenceItems}
            emptyTitle="No bridge-upgrade candidate rows are available."
            emptyDescription="The current shared research summary does not carry official market or disclosure rows that can be reviewed as the next bridge-upgrade candidates."
            onToggleReviewStatus={() => {}}
            onToggleHidden={() => {}}
            onToggleSeen={() => {}}
            showOperatorActions={false}
          />
          {bridgeUpgradeTopicRollup.length ? (
            <div className="table-shell research-lab-table-shell">
              <div className="longterm-policy-line">
                <StatusBadge tone="info">Official topic rollup</StatusBadge>
                <span>Use this rollup to decide which registered official topic should receive the next bridge promotion pass first.</span>
              </div>
              <table className="longterm-table">
                <thead>
                  <tr>
                    <th>Official topic</th>
                    <th>Rows</th>
                    <th>Scope fit</th>
                    <th>Sample match</th>
                    <th>Taxonomy target</th>
                    <th>Next action</th>
                  </tr>
                </thead>
                <tbody>
                  {bridgeUpgradeTopicRollup.map((row) => (
                    <tr key={`bridge-upgrade-topic-${row.key}`}>
                      <td>
                        <div className="research-lab-item-title">
                          <strong>{row.label}</strong>
                          <span>{row.key || "--"}</span>
                          {row.sampleClaimContext ? <span>{row.sampleClaimContext}</span> : null}
                          {row.sampleIssuerContext ? <span>{row.sampleIssuerContext}</span> : null}
                          {!row.sampleClaimContext && !row.sampleIssuerContext ? <span>{row.sampleSourceName || "--"}</span> : null}
                        </div>
                      </td>
                      <td>{formatInteger(row.count)}</td>
                      <td>
                        <div className="research-lab-item-title">
                          <strong>{`in-scope ${formatInteger(row.inScopeCount)} / total ${formatInteger(row.count)}`}</strong>
                          <span>
                            {row.fallbackCount > 0
                              ? `fallback-derived ${formatInteger(row.fallbackCount)}`
                              : "explicit bridge guidance"}
                          </span>
                        </div>
                      </td>
                      <td>{row.sampleMatchStatus || "--"}</td>
                      <td>{row.taxonomyTarget || "--"}</td>
                      <td>{row.nextAction || "--"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
          {sharedOfficialEvidenceItems.length ? (
            <div className="table-shell research-lab-table-shell">
              <table className="longterm-table">
                <thead>
                  <tr>
                    <th>Source</th>
                    <th>Template</th>
                    <th>Scope</th>
                    <th>Taxonomy target</th>
                    <th>Missing fields</th>
                    <th>Next action</th>
                    <th>Seed target</th>
                  </tr>
                </thead>
                <tbody>
                  {sharedOfficialEvidenceItems.slice(0, 5).map((item) => (
                    <tr key={`bridge-upgrade-hint-${item.item_id}`}>
                      <td>
                        <div className="research-lab-item-title">
                          <strong>{item.source_name || item.title}</strong>
                          <span>{sourceTierLabel(item.source_tier)}</span>
                          {renderClaimContext(item) ? <span>{renderClaimContext(item)}</span> : null}
                          {renderIssuerContext(item) ? <span>{renderIssuerContext(item)}</span> : null}
                          {usesLegacyOfficialBridgeFallback(item) ? <span>bridge hints restored from source-name/url fallback</span> : null}
                        </div>
                      </td>
                      <td>{bridgeUpgradeTemplateLabel(item)}</td>
                      <td>
                        <div className="research-lab-item-title">
                          <strong>{item.bridge_audit_scope || deriveOfficialBridgeContract(item)?.auditScope || "--"}</strong>
                          <span>{item.bridge_scope_priority || deriveOfficialBridgeContract(item)?.scopePriority || "--"}</span>
                        </div>
                      </td>
                      <td>{bridgeUpgradeTaxonomyTargetLabel(item)}</td>
                      <td>{bridgeUpgradeMissingFieldsLabel(item)}</td>
                      <td>{bridgeUpgradeNextActionLabel(item)}</td>
                      <td>{bridgeUpgradeSeedTargetLabel(item)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
          <div className="longterm-policy-line">
            <StatusBadge tone="muted">Methodology evidence</StatusBadge>
            <span>{`methodology ${sharedMethodologyEvidenceItems.length}`}</span>
            <span>These summary-backed methodology rows are useful research context, but they are not direct bridge evidence for operator mapping actions.</span>
          </div>
          <ResearchLabItemTable
            items={sharedMethodologyEvidenceItems}
            emptyTitle="No methodology evidence rows are available."
            emptyDescription="The current shared research summary does not carry extra methodology context outside the direct bridge rows."
            onToggleReviewStatus={() => {}}
            onToggleHidden={() => {}}
            onToggleSeen={() => {}}
            showOperatorActions={false}
          />
        </Panel>
      ) : null}

      {activeTab === "promoted" ? (
        <Panel title="승격 완료" eyebrow="evidence ledger" className="page-main page-main-wide detail-events-panel">
          <div className="longterm-policy-line">
            <StatusBadge tone="positive">Evidence only</StatusBadge>
            <span>이 탭은 Long-Term 보드로 넘어간 근거만 따로 분리합니다. 최신 raw issue와 섞지 않습니다.</span>
          </div>
          <ResearchLabItemTable
            items={promotedItems}
            emptyTitle="승격된 근거가 없습니다."
            emptyDescription="approved/promoted evidence가 summary에 들어오면 이 탭으로 분리됩니다."
            onToggleReviewStatus={() => {}}
            onToggleHidden={() => {}}
            onToggleSeen={() => {}}
            showOperatorActions={false}
          />
        </Panel>
      ) : null}

      {activeTab === "hidden" ? (
        <Panel title="숨김/본 이슈" eyebrow="operator memory" className="page-main page-main-wide detail-events-panel">
          <div className="longterm-policy-line">
            <StatusBadge tone="info">Queue-backed operator state</StatusBadge>
            <span>숨김/본 상태는 issue queue store에 저장됩니다. 브라우저만의 임시 기억이 아니라 research workflow 상태입니다.</span>
          </div>
          <ResearchLabItemTable
            items={hiddenSeenItems}
            emptyTitle="숨김 또는 본 것으로 처리한 이슈가 없습니다."
            emptyDescription="최신 이슈 탭에서 본 것으로 처리하거나 숨기면 issue queue 상태에 저장되어 여기에 모입니다."
            onToggleReviewStatus={toggleReviewStatus}
            onToggleHidden={(item) => setIssueOperatorState(item, { hidden: !item.hidden })}
            onToggleSeen={(item) => setIssueOperatorState(item, { seen: !item.seen })}
          />
        </Panel>
      ) : null}

      {activeTab === "guide" ? (
        <>
          <Panel title="실제 입력 경로" eyebrow="API · 함수 · 주기" className="page-main page-main-wide detail-events-panel">
            <div className="table-shell research-lab-table-shell">
              <table className="longterm-table">
                <thead>
                  <tr>
                    <th>View</th>
                    <th>API</th>
                    <th>shared loader:</th>
                    <th>Key fields</th>
                  </tr>
                </thead>
                <tbody>
                  {operator_views.map((view) => (
                    <tr key={view.id}>
                      <td>
                        <div className="research-lab-item-title">
                          <strong>{view.title}</strong>
                          <span>{view.target_scope}</span>
                        </div>
                      </td>
                      <td>{view.api_path}</td>
                      <td>{view.shared_loader}</td>
                      <td>{view.key_fields.join(", ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>

          <Panel title="실제 연구 항목" eyebrow="summary state" className="page-main page-main-wide detail-events-panel">
            <div className="longterm-review-grid is-wide">
              <div className="detail-note">
                <strong>recent_research_items</strong>
                <p>이 배열을 기준으로 최신 이슈, 검토 대기, 매핑 감사, 승격 완료를 나눕니다. raw issue와 evidence를 함께 들고 오되 탭에서 분리해서 보여줍니다.</p>
              </div>
              <div className="longterm-count-list">
                <div className="longterm-mini-row">
                  <span>issue_queue_count</span>
                  <span>{summary.issue_queue_count ?? 0}</span>
                </div>
                <div className="longterm-mini-row">
                  <span>evidence_item_count</span>
                  <span>{summary.evidence_item_count ?? 0}</span>
                </div>
                <div className="longterm-mini-row">
                  <span>mapping_review_required_count</span>
                  <span>{summary.mapping_review_required_count ?? 0}</span>
                </div>
                <div className="longterm-mini-row">
                  <span>seen / hidden</span>
                  <span>{`${summary.seen_item_count ?? 0} / ${summary.hidden_item_count ?? 0}`}</span>
                </div>
              </div>
            </div>
          </Panel>

          <Panel title="원본 저장소 현황" eyebrow="upstream snapshot" className="page-main page-main-wide detail-events-panel">
            <div className="table-shell research-lab-table-shell">
              <table className="longterm-table">
                <thead>
                  <tr>
                    <th>Repo</th>
                    <th>Available</th>
                    <th>upstream_commit</th>
                    <th>Samples</th>
                  </tr>
                </thead>
                <tbody>
                  {(summary.upstream_repos || []).map((repo) => (
                    <tr key={repo.repo}>
                      <td>{repo.repo}</td>
                      <td>
                        <StatusBadge tone={boolTone(Boolean(repo.available))}>{repo.available ? "ready" : "missing"}</StatusBadge>
                      </td>
                      <td>{repo.commit_short || repo.commit || "--"}</td>
                      <td>
                        {(repo.news_collectors || repo.benchmark_tasks || repo.strategy_modules || repo.adaptive_rotation_modules || []).slice(0, 3).join(", ") ||
                          "--"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>

          <Panel title="모듈 상태" eyebrow="FinNLP / FinGPT / FinRL" className="page-main page-main-wide detail-events-panel">
            <ModuleTable modules={summary.modules} />
          </Panel>

          <Panel title="실행 경계 증명" eyebrow="payload safety" className="page-main page-main-wide detail-events-panel">
            <div className="longterm-review-grid is-wide">
              <GuideStatusList items={guardrail_items} title="guardrail_items" />
              <GuideStatusList items={blocker_items} title="blocker_items" />
            </div>
          </Panel>
        </>
      ) : null}
    </div>
  );
}
