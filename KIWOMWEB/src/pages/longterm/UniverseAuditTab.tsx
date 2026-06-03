import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { StatusBadge } from "../../components/common/StatusBadge";
import { logLongTermExpansionBatchExport } from "../../api/longtermApi";
import type { LongTermUniverseAudit } from "../../types/longterm";
import {
  LONGTERM_EXPANSION_WEEKLY_STEPS,
  displayAuditSourceFileLabel,
  displayBackfillActionLabel,
  displayDailyCacheReasonLabel,
  displayExpansionRequirementLabel,
  displayIndustryLabel,
  displayListingTypeLabel,
  displayUniverseGroupLabel,
} from "./longtermLabels";
import { formatInteger } from "./longtermFormatters";
import { EmptyLine, ScoreBar } from "./LongTermSharedUi";

function formatAuditPct(value?: number | null) {
  if (typeof value !== "number") return "--";
  return `${Math.round(value * 100)}%`;
}

function formatAuditDelta(value?: number | null) {
  if (typeof value !== "number") return "--";
  const pct = Math.round(value * 100);
  return `${pct >= 0 ? "+" : ""}${pct}%`;
}

function formatAuditTime(value?: string | null) {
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

function mappingAuditLabel(value?: string | null) {
  switch (value) {
    case "confirmed_match":
      return "Mapping confirmed";
    case "rejected_match":
      return "Rejected";
    case "needs_taxonomy_update":
      return "Needs taxonomy update";
    default:
      return value || "Pending";
  }
}

function mappingSuggestionLabel(value?: string | null) {
  switch (value) {
    case "entity_alias_update":
      return "Entity alias";
    case "news_topic_alias_update":
      return "News-topic alias";
    case "industry_override_update":
      return "Industry override";
    case "manual_mapping_review":
      return "Manual review";
    default:
      return value || "Unknown";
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
    case "unclassified":
      return "not classified";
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

function pipelineFitTone(value?: string | null): "positive" | "warning" | "danger" | "muted" | "info" {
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

function recommendedBatchLabel(value?: string | null) {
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

function taxonomyResolutionMethodLabel(value?: string | null) {
  switch (value) {
    case "raw_group_key":
      return "raw group";
    case "name_code_heuristic":
      return "name/code heuristic";
    case "kind_corp_bridge":
      return "KIND bridge";
    case "unresolved":
      return "unresolved";
    default:
      return value || "--";
  }
}

function taxonomyResolutionSourceLabel(value?: string | null) {
  switch (value) {
    case "all_stocks":
      return "all_stocks";
    case "universe_kr_template":
      return "universe template";
    case "kind_corp_list":
      return "KIND corp list";
    case "none":
      return "manual review";
    default:
      return value || "--";
  }
}

function mappingFocusLabel(value?: string | null) {
  switch (value) {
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
    case "stalled":
      return "warning";
    case "regressing":
      return "danger";
    case "insufficient_history":
      return "muted";
    default:
      return "info";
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

function lanePaceStatusTone(value?: string | null): "positive" | "warning" | "danger" | "muted" | "info" {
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

function laneDeltaStatusTone(value?: string | null): "positive" | "warning" | "danger" | "muted" | "info" {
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

function buildResearchLabMappingLaneKey(laneType?: string | null, laneLabel?: string | null) {
  const normalizedLabel = String(laneLabel || "").trim();
  if (!normalizedLabel) return null;
  const normalizedType = String(laneType || "").trim() || "lane";
  return `${normalizedType}::${normalizedLabel}`;
}

function buildResearchLabMappingLaneHref(laneType?: string | null, laneLabel?: string | null) {
  const laneKey = buildResearchLabMappingLaneKey(laneType, laneLabel);
  if (!laneKey) return "/research-lab?tab=mapping&mapping_section=phase1500";
  const params = new URLSearchParams();
  params.set("tab", "mapping");
  params.set("mapping_section", "phase1500");
  params.set("mapping_lane", laneKey);
  return `/research-lab?${params.toString()}`;
}

function buildUniverseAuditLaneDomId(laneKey?: string | null) {
  const normalized = String(laneKey || "").trim();
  return normalized ? `longterm-universe-audit-lane-${normalized.replace(/[^a-zA-Z0-9_-]+/g, "-")}` : "longterm-universe-audit-lane";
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

function exportExpansionBatchCsv(
  batchName: string,
  rows: Array<{
    code: string;
    name: string;
    group_key?: string;
    industry?: string | null;
    sub_industry?: string | null;
    taxonomy_ready?: boolean;
    taxonomy_resolution_method?: string;
    taxonomy_resolution_source?: string;
    taxonomy_resolution_source_tier?: string;
    taxonomy_resolution_source_url?: string | null;
    taxonomy_resolution_review_required?: boolean;
    bar_count: number;
    reason: string;
    score_entry_blockers?: string[];
    readiness_status?: string;
    next_action?: string;
  }>,
) {
  if (!rows.length) return;
  const header = [
    "code",
    "name",
    "group_key",
    "industry",
    "sub_industry",
    "taxonomy_ready",
    "taxonomy_resolution_method",
    "taxonomy_resolution_source",
    "taxonomy_resolution_source_tier",
    "taxonomy_resolution_review_required",
    "bar_count",
    "reason",
    "readiness_status",
    "next_action",
    "score_entry_blockers",
  ];
  const csvRows = rows.map((row) =>
    [
      row.code,
      row.name,
      row.group_key || "",
      row.industry || "",
      row.sub_industry || "",
      row.taxonomy_ready ? "true" : "false",
      row.taxonomy_resolution_method || "",
      row.taxonomy_resolution_source || "",
      row.taxonomy_resolution_source_tier || "",
      row.taxonomy_resolution_review_required ? "true" : "false",
      String(row.bar_count ?? 0),
      row.reason || "",
      row.readiness_status || "",
      row.next_action || "",
      (row.score_entry_blockers || []).join("|"),
    ]
      .map((value) => `"${String(value).replace(/"/g, '""')}"`)
      .join(","),
  );
  const csv = [header.join(","), ...csvRows].join("\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const link = document.createElement("a");
  const url = URL.createObjectURL(blob);
  link.href = url;
  link.download = `longterm-${batchName}-batch.csv`;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

export function UniverseAuditTab({
  audit,
  error,
  focusedLaneKey,
  joinReasonCodes,
  loading,
}: {
  audit?: LongTermUniverseAudit;
  error?: unknown;
  focusedLaneKey?: string | null;
  joinReasonCodes: (codes?: string[] | null, emptyLabel?: string) => string;
  loading: boolean;
}) {
  const queryClient = useQueryClient();
  const logBatchExportMutation = useMutation({
    mutationFn: logLongTermExpansionBatchExport,
    onSuccess: (payload) => {
      queryClient.setQueryData(["longterm", "universe-audit"], payload);
    },
  });

  if (loading) {
    return <EmptyLine title="Loading universe audit" detail="Checking taxonomy readiness, daily-cache readiness, and expansion queue state." />;
  }
  if (error) {
    return <EmptyLine title="Failed to load universe audit" detail={(error as Error).message} />;
  }
  if (!audit) {
    return <EmptyLine title="No universe audit available" detail="Prepare the audit cache before using the expansion diagnostics." />;
  }

  const listingRows = Object.entries(audit.all_stocks.listing_type_counts || {});
  const missingGroups = Object.entries(audit.current_universe.missing_group_keys || {}).slice(0, 12);
  const sampleCandidates = audit.expansion_review.sample_candidates.slice(0, 12);
  const correctionSamples = (audit.current_universe.sample_industry_keyword_corrections || []).slice(0, 8);
  const taxonomyCoverage = audit.current_universe.taxonomy_alias_coverage_pct;
  const target = audit.expansion_review.target_after_filters;
  const raw = audit.all_stocks.raw_count;
  const currentDaily = audit.current_universe.daily_cache_readiness;
  const expansionDaily = audit.expansion_review.daily_cache_readiness;
  const backfillPlan = audit.expansion_review.daily_cache_backfill_plan;
  const currentDailyReasons = Object.entries(currentDaily?.reason_counts || {}).filter(([key]) => key !== "ready");
  const currentDailyUnready = (currentDaily?.sample_unready || []).slice(0, 8);
  const nextBackfillSample = (backfillPlan?.next_batch_sample || []).slice(0, 12);
  const dailyReadyTone: "good" | "default" | "warn" =
    (currentDaily?.ready_pct || 0) >= 95 ? "good" : (currentDaily?.ready_pct || 0) >= 80 ? "default" : "warn";
  const phase1500 = audit.phase_target_1500;
  const readyNowSample = (phase1500?.ready_now_sample || []).slice(0, 8);
  const taxonomyReviewSample = (phase1500?.taxonomy_review_sample || []).slice(0, 8);
  const dailyCachePrepSample = (phase1500?.daily_cache_prep_sample || []).slice(0, 8);
  const readyNowBatch = phase1500?.ready_now_batch || [];
  const taxonomyReviewBatch = phase1500?.taxonomy_review_batch || [];
  const dailyCachePrepBatch = phase1500?.daily_cache_prep_batch || [];
  const remainingTaxonomyUnresolvedCount =
    phase1500?.remaining_unresolved_taxonomy_count ??
    taxonomyReviewBatch.filter((item) => item.taxonomy_resolution_method === "unresolved").length;
  const remainingTaxonomyUnresolvedCodes =
    phase1500?.remaining_unresolved_taxonomy_codes ||
    taxonomyReviewBatch
      .filter((item) => item.taxonomy_resolution_method === "unresolved")
      .map((item) => item.code)
      .filter(Boolean);
  const dailyCachePrepReviewRequiredCount =
    phase1500?.review_required_daily_cache_count ??
    dailyCachePrepBatch.filter((item) => item.taxonomy_resolution_review_required).length;
  const readyNowReviewRequiredCount =
    phase1500?.review_required_ready_now_count ??
    readyNowBatch.filter((item) => item.taxonomy_resolution_review_required).length;
  const kindBackedDailyCacheCount =
    phase1500?.kind_bridge_daily_cache_count ??
    dailyCachePrepBatch.filter((item) => String(item.taxonomy_resolution_method || "").startsWith("kind_")).length;
  const heuristicDailyCacheCount =
    phase1500?.heuristic_daily_cache_count ??
    dailyCachePrepBatch.filter((item) => item.taxonomy_resolution_method === "name_code_heuristic").length;
  const dailyCacheBlockReasonCounts =
    phase1500?.daily_cache_block_reason_counts ||
    dailyCachePrepBatch.reduce<Record<string, number>>((acc, item) => {
      const key = String(item.reason || "unknown");
      acc[key] = (acc[key] || 0) + 1;
      return acc;
    }, {});
  const dominantDailyCacheBlockReasonEntry: [string, number] | undefined =
    phase1500?.dominant_daily_cache_block_reason && phase1500?.dominant_daily_cache_block_reason_count
      ? [phase1500.dominant_daily_cache_block_reason, phase1500.dominant_daily_cache_block_reason_count]
      : (Object.entries(dailyCacheBlockReasonCounts).sort((a, b) => b[1] - a[1])[0] as [string, number] | undefined);
  const dailyCacheBridgeMethodCounts =
    phase1500?.daily_cache_bridge_method_counts ||
    dailyCachePrepBatch.reduce<Record<string, number>>((acc, item) => {
      const key = String(item.taxonomy_resolution_method || "unresolved");
      acc[key] = (acc[key] || 0) + 1;
      return acc;
    }, {});
  const dominantDailyCacheBridgeEntry: [string, number] | undefined =
    phase1500?.dominant_daily_cache_bridge_method && phase1500?.dominant_daily_cache_bridge_count
      ? [phase1500.dominant_daily_cache_bridge_method, phase1500.dominant_daily_cache_bridge_count]
      : (Object.entries(dailyCacheBridgeMethodCounts).sort((a, b) => b[1] - a[1])[0] as [string, number] | undefined);
  const dailyCachePriorityLanes = (
    phase1500?.daily_cache_priority_lanes ||
    (audit.phase_target_1500 ? audit.phase_target_1500.daily_cache_priority_lanes : undefined) ||
    []
  ).slice(0, 4);
  const mappingLinkage = audit.mapping_expansion_linkage;
  const projection = mappingLinkage?.mapping_audit_projection_summary;
  const workloop = mappingLinkage?.operator_workloop_summary;
  const weeklyMix = mappingLinkage?.operator_weekly_mix_summary;
  const weeklyScorecard = mappingLinkage?.operator_weekly_scorecard;
  const comboLeaderboard = mappingLinkage?.operator_weekly_combo_leaderboard;
  const playbook = mappingLinkage?.operator_weekly_playbook_summary;
  const playbookCalibration = mappingLinkage?.operator_weekly_playbook_calibration_summary;
  const pipelineSummary = mappingLinkage?.operator_pipeline_summary;
  const pipelineLeaderboard = mappingLinkage?.operator_weekly_pipeline_leaderboard;
  const pipelineComboLeaderboard = mappingLinkage?.operator_weekly_pipeline_combo_leaderboard;
  const pipelineComboPlaybook = mappingLinkage?.operator_weekly_pipeline_combo_playbook_summary;
  const pipelineComboCalibration = mappingLinkage?.operator_weekly_pipeline_combo_calibration_rollup;
  const pipelineComboPlaybookCalibration = mappingLinkage?.operator_weekly_pipeline_combo_playbook_calibration_summary;
  const mappingApplySummary = mappingLinkage?.mapping_apply_impact_summary;
  const batchExportSummary = mappingLinkage?.phase1500_batch_export_summary;
  const lanePaceRollup = batchExportSummary?.lane_pace_rollup;
  const laneDeltaRollup = batchExportSummary?.lane_delta_rollup;
  const batchExportHistory = (mappingLinkage?.phase1500_batch_export_history || []).slice(0, 5);
  const recentMappingApplyHistory = (mappingLinkage?.recent_mapping_apply_history || []).slice(0, 5);
  const pipelineBreakdown = mappingLinkage?.pipeline_breakdown || [];
  const recommendedBatchRows =
    phase1500?.recommended_batch_key === "ready_now"
      ? readyNowBatch
      : phase1500?.recommended_batch_key === "taxonomy_review"
          ? taxonomyReviewBatch
          : phase1500?.recommended_batch_key === "daily_cache_prep"
            ? dailyCachePrepBatch
            : [];

  const handleBatchExport = async (
    batchName: string,
    rows: Array<{
      code: string;
      name: string;
      group_key?: string;
      industry?: string | null;
      sub_industry?: string | null;
      taxonomy_ready?: boolean;
      taxonomy_resolution_method?: string;
      taxonomy_resolution_source?: string;
      taxonomy_resolution_source_tier?: string;
      taxonomy_resolution_source_url?: string | null;
      taxonomy_resolution_review_required?: boolean;
      bar_count: number;
      reason: string;
      score_entry_blockers?: string[];
      readiness_status?: string;
      next_action?: string;
    }>,
    source?: string,
  ) => {
    if (!rows.length) return;
    try {
      await logBatchExportMutation.mutateAsync({
        batch_key: batchName,
        row_count: rows.length,
        codes: rows.slice(0, 20).map((row) => row.code),
        source,
      });
    } catch {
      // Keep CSV export usable even when tracking write fails.
    }
    exportExpansionBatchCsv(batchName, rows);
  };

  return (
    <section className="longterm-tab-panel">
      <div className="longterm-policy-line">
        <StatusBadge tone="warning">Do not blindly expand to 3,000 names</StatusBadge>
        <span>Only names with both 12-month daily readiness and taxonomy readiness can move into score-input review.</span>
        <span>{audit.universe_policy || "Check the current universe policy."}</span>
        <span>{backfillPlan?.purpose || "Keep names score-blocked until daily cache and taxonomy preparation are complete."}</span>
      </div>

      <div className="longterm-review-grid">
        <section className="longterm-review-section">
          <h3>Weekly operating rhythm</h3>
          <ol className="longterm-action-list">
            {LONGTERM_EXPANSION_WEEKLY_STEPS.map((step) => (
              <li key={step.day}>
                <strong>{`${step.day} - ${step.title}`}</strong>
                <span>{step.detail}</span>
              </li>
            ))}
          </ol>
        </section>

        <section className="longterm-review-section">
          <h3>Current universe</h3>
          <div className="longterm-focus-metric">
            <strong>{formatInteger(audit.current_universe.count)}</strong>
            <span>{`Mapped groups ${formatInteger(audit.current_universe.group_key_count)} - missing sub-industry ${formatInteger(audit.current_universe.sub_industry_null_count)}`}</span>
            <ScoreBar value={taxonomyCoverage} tone={taxonomyCoverage >= 95 ? "good" : "warn"} />
          </div>
        </section>

        <section className="longterm-review-section">
          <h3>12-month daily readiness</h3>
          <div className="longterm-focus-metric">
            <strong>{`${formatInteger(currentDaily?.ready_count)} / ${formatInteger(currentDaily?.total_count)}`}</strong>
            <span>{`Unready ${formatInteger(currentDaily?.unready_count)} - minimum bars ${formatInteger(currentDaily?.min_12m_bars)}`}</span>
            <ScoreBar value={currentDaily?.ready_pct} tone={dailyReadyTone} />
          </div>
        </section>

        <section className="longterm-review-section">
          <h3>Filtered universe ceiling</h3>
          <div className="longterm-focus-metric">
            <strong>{formatInteger(target)}</strong>
            <span>{`From raw ${formatInteger(raw)} after excluding ETF / ETN / SPAC / preferred / REIT names.`}</span>
            <ScoreBar value={raw ? (target / raw) * 100 : 0} tone="default" />
          </div>
        </section>

        <section className="longterm-review-section">
          <h3>Phase-1 target 1500</h3>
          <div className="longterm-focus-metric">
            <strong>{phase1500 ? `${formatInteger(phase1500.current_count)} / ${formatInteger(phase1500.target_count)}` : "--"}</strong>
            <span>{phase1500 ? `Gap ${formatInteger(phase1500.target_gap)} - ready now ${formatInteger(phase1500.ready_now_count)}` : "Track staged expansion before aiming for the full ceiling."}</span>
            <ScoreBar value={phase1500?.current_progress_pct} tone={(phase1500?.current_progress_pct || 0) >= 90 ? "good" : "default"} />
          </div>
        </section>

        <section className="longterm-review-section">
          <h3>Expansion daily readiness</h3>
          <div className="longterm-focus-metric">
            <strong>{`${formatInteger(expansionDaily?.ready_count)} / ${formatInteger(expansionDaily?.total_count)}`}</strong>
            <span>{`Missing cache ${formatInteger(expansionDaily?.missing_count)} - short history ${formatInteger(expansionDaily?.short_history_count)}`}</span>
            <ScoreBar value={expansionDaily?.ready_pct} tone={(expansionDaily?.ready_pct || 0) >= 80 ? "good" : "warn"} />
          </div>
        </section>

        <section className="longterm-review-section">
          <h3>Additional common-equity candidates</h3>
          <div className="longterm-focus-metric">
            <strong>{formatInteger(audit.expansion_review.additional_common_equity_candidates)}</strong>
            <span>Potential additions outside the current long-term universe.</span>
            <StatusBadge tone="info">Taxonomy-gated</StatusBadge>
          </div>
        </section>

        <section className="longterm-review-section">
          <h3>Backfill queue</h3>
          <div className="longterm-focus-metric">
            <strong>{formatInteger(backfillPlan?.pending_count)}</strong>
            <span>{`${formatInteger(backfillPlan?.batch_count)} batches - ${formatInteger(backfillPlan?.batch_size)} names each`}</span>
            <StatusBadge tone={backfillPlan?.pending_count ? "warning" : "positive"}>
              {backfillPlan?.score_blocked_until_ready ? "Score-blocked until ready" : "Preparation complete"}
            </StatusBadge>
            {backfillPlan?.sample_taxonomy_missing_count ? (
              <StatusBadge tone="warning">{`Taxonomy review ${formatInteger(backfillPlan.sample_taxonomy_missing_count)}`}</StatusBadge>
            ) : null}
          </div>
        </section>

        <section className="longterm-review-section">
          <h3>Industry-keyword overrides</h3>
          <div className="longterm-focus-metric">
            <strong>{formatInteger(audit.current_universe.industry_keyword_override_count || 0)}</strong>
            <span>Tracks names whose raw labels needed keyword-level industry correction.</span>
            <StatusBadge tone={(audit.current_universe.industry_keyword_override_count || 0) ? "warning" : "positive"}>Override watch</StatusBadge>
          </div>
        </section>

        <section className="longterm-review-section">
          <h3>Source files</h3>
          <div className="longterm-count-list">
            {Object.entries(audit.source_file_status || {}).map(([key, ok]) => (
              <div key={key} className="longterm-count-row is-wide-label">
                <span>{displayAuditSourceFileLabel(key)}</span>
                <strong>{ok ? "ready" : "missing"}</strong>
              </div>
            ))}
          </div>
        </section>

        <section className="longterm-review-section">
          <h3>{"Mapping -> expansion linkage"}</h3>
          {mappingLinkage ? (
            <>
              <div className="longterm-count-list">
                <div className="longterm-count-row is-wide-label">
                  <span>Audited match rate</span>
                  <strong>{formatAuditPct(mappingLinkage.audited_match_rate)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Delta vs previous</span>
                  <strong>{formatAuditDelta(mappingLinkage.audited_match_rate_delta)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Blocked-code overlap</span>
                  <strong>{`${formatInteger(mappingLinkage.blocked_code_overlap_count)} / ${formatInteger(mappingLinkage.blocked_taxonomy_count)}`}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Overlap coverage</span>
                  <strong>{`${formatInteger(Math.round(mappingLinkage.blocked_code_overlap_pct || 0))}%`}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Blocked names without queue coverage</span>
                  <strong>{formatInteger(mappingLinkage.blocked_codes_without_queue_coverage)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Queue items touching blocked codes</span>
                  <strong>{formatInteger(mappingLinkage.queue_items_touching_blocked_codes)}</strong>
                </div>
              </div>
              {pipelineBreakdown.length ? (
                <>
                  <div className="longterm-policy-line">
                    <StatusBadge tone="info">Pipeline scorecard</StatusBadge>
                    <span>Track which collect/classify path is actually improving audited match before widening the next batch.</span>
                  </div>
                  <div className="longterm-mini-list">
                    {pipelineBreakdown.slice(0, 4).map((row) => (
                      <div key={`pipeline-${row.pipeline_key}`} className="longterm-mini-row">
                        <strong>{row.pipeline_key}</strong>
                        <span>{`${collectorModeLabel(row.collector_mode)} / ${classifierModeLabel(row.classifier_mode)}`}</span>
                        <span>{`reviewed ${formatInteger(row.reviewed_count)} / match ${formatInteger(row.confirmed_count)} / rejected ${formatInteger(row.rejected_count)}`}</span>
                        <span>{`audited ${typeof row.audited_match_rate === "number" ? `${Math.round(row.audited_match_rate * 100)}%` : "--"}`}</span>
                      </div>
                    ))}
                  </div>
                </>
              ) : null}
              {pipelineSummary ? (
                <>
                  <div className="longterm-policy-line">
                    <StatusBadge tone={pipelineFitTone(pipelineSummary.recommended_pipeline_status)}>Pipeline operator summary</StatusBadge>
                    <span>{pipelineSummary.recommended_reason}</span>
                  </div>
                  <div className="longterm-count-list">
                    <div className="longterm-count-row is-wide-label">
                      <span>Recommended pipeline</span>
                      <strong>{pipelineSummary.recommended_pipeline_key || "--"}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Best match pipeline</span>
                      <strong>{pipelineSummary.best_match_pipeline_key || "--"}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Review debt pipeline</span>
                      <strong>{pipelineSummary.highest_review_debt_pipeline_key || "--"}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Taxonomy pressure</span>
                      <strong>{pipelineSummary.highest_taxonomy_pressure_pipeline_key || "--"}</strong>
                    </div>
                  </div>
                  <div className="longterm-mini-list">
                    {pipelineSummary.pipelines.slice(0, 4).map((row) => (
                      <div key={`pipeline-summary-${row.pipeline_key}`} className="longterm-mini-row">
                        <strong>{row.pipeline_key}</strong>
                        <span>
                          <StatusBadge tone={pipelineFitTone(row.fit_status)}>{pipelineFitLabel(row.fit_status)}</StatusBadge>
                        </span>
                        <span>{`${collectorModeLabel(row.collector_mode)} / ${classifierModeLabel(row.classifier_mode)}`}</span>
                        <span>{`coverage ${typeof row.reviewed_coverage_rate === "number" ? `${Math.round(row.reviewed_coverage_rate * 100)}%` : "--"} / reviewed ${formatInteger(row.reviewed_count)} / unreviewed ${formatInteger(row.unreviewed_count)}`}</span>
                        <span>{`reject ${typeof row.rejection_rate === "number" ? `${Math.round(row.rejection_rate * 100)}%` : "--"} / taxonomy ${typeof row.taxonomy_update_rate === "number" ? `${Math.round(row.taxonomy_update_rate * 100)}%` : "--"} / score ${formatInteger(row.priority_score)}`}</span>
                      </div>
                    ))}
                  </div>
                </>
              ) : null}
              {pipelineLeaderboard ? (
                <>
                  <div className="longterm-policy-line">
                    <StatusBadge tone="info">Pipeline weekly leaderboard</StatusBadge>
                    <span>{`${formatInteger(pipelineLeaderboard.tracked_week_count)} tracked weeks / ${formatInteger(pipelineLeaderboard.pipeline_count)} pipelines`}</span>
                    <span>{pipelineLeaderboard.recommended_reason}</span>
                  </div>
                  <div className="longterm-count-list">
                    <div className="longterm-count-row is-wide-label">
                      <span>Recommended pipeline</span>
                      <strong>{pipelineLeaderboard.recommended_pipeline_key || "--"}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Best match pipeline</span>
                      <strong>{pipelineLeaderboard.best_match_pipeline_key || "--"}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Coverage leader</span>
                      <strong>{pipelineLeaderboard.highest_coverage_pipeline_key || "--"}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Review debt / taxonomy</span>
                      <strong>{`${pipelineLeaderboard.highest_review_debt_pipeline_key || "--"} / ${pipelineLeaderboard.highest_taxonomy_pressure_pipeline_key || "--"}`}</strong>
                    </div>
                  </div>
                  <div className="longterm-mini-list">
                    {pipelineLeaderboard.pipelines.slice(0, 4).map((row) => (
                      <div key={`pipeline-leaderboard-${row.pipeline_key}`} className="longterm-mini-row">
                        <strong>{row.pipeline_key}</strong>
                        <span>
                          <StatusBadge tone={pipelineFitTone(row.fit_status)}>{pipelineFitLabel(row.fit_status)}</StatusBadge>
                        </span>
                        <span>{`${collectorModeLabel(row.collector_mode)} / ${classifierModeLabel(row.classifier_mode)}`}</span>
                        <span>{`weeks ${formatInteger(row.week_count)} / audited ${typeof row.avg_audited_match_rate === "number" ? `${Math.round(row.avg_audited_match_rate * 100)}%` : "--"} / coverage ${typeof row.reviewed_coverage_rate === "number" ? `${Math.round(row.reviewed_coverage_rate * 100)}%` : "--"}`}</span>
                        <span>{`reject ${typeof row.rejection_rate === "number" ? `${Math.round(row.rejection_rate * 100)}%` : "--"} / taxonomy ${typeof row.taxonomy_update_rate === "number" ? `${Math.round(row.taxonomy_update_rate * 100)}%` : "--"} / avg unreviewed ${row.avg_unreviewed_count}`}</span>
                      </div>
                    ))}
                  </div>
                </>
              ) : null}
              {pipelineComboLeaderboard ? (
                <>
                  <div className="longterm-policy-line">
                    <StatusBadge tone="info">Pipeline-combo leaderboard</StatusBadge>
                    <span>{`${formatInteger(pipelineComboLeaderboard.tracked_week_count)} tracked weeks / ${formatInteger(pipelineComboLeaderboard.pair_count)} pairs`}</span>
                    <span>{pipelineComboLeaderboard.recommended_reason}</span>
                  </div>
                  <div className="longterm-count-list">
                    <div className="longterm-count-row is-wide-label">
                      <span>Recommended pair</span>
                      <strong>{pipelineComboLeaderboard.recommended_combo_pipeline_key || "--"}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Best match pair</span>
                      <strong>{pipelineComboLeaderboard.best_match_combo_pipeline_key || "--"}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Review debt pair</span>
                      <strong>{pipelineComboLeaderboard.highest_review_debt_combo_pipeline_key || "--"}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Taxonomy pressure pair</span>
                      <strong>{pipelineComboLeaderboard.highest_taxonomy_pressure_combo_pipeline_key || "--"}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Selection mode</span>
                      <strong>{pipelineComboSelectionLabel(pipelineComboLeaderboard.selection_mode)}</strong>
                    </div>
                  </div>
                  <div className="longterm-mini-list">
                    {pipelineComboLeaderboard.pairs.slice(0, 4).map((row) => (
                      <div key={`pipeline-combo-${row.combo_pipeline_key}`} className="longterm-mini-row">
                        <strong>{row.combo_pipeline_key}</strong>
                        <span>{`${row.effective_calibration_source === "pair" ? "pair" : "combo"} ${row.effective_calibration_status ? playbookCalibrationStatusLabel(row.effective_calibration_status) : "--"} / active ${formatInteger(row.effective_calibration_score)}`}</span>
                        <span>{`${collectorModeLabel(row.collector_mode)} / ${classifierModeLabel(row.classifier_mode)} / weeks ${formatInteger(row.week_count)}`}</span>
                        <span>{`audited ${typeof row.avg_audited_match_rate === "number" ? `${Math.round(row.avg_audited_match_rate * 100)}%` : "--"} / coverage ${typeof row.reviewed_coverage_rate === "number" ? `${Math.round(row.reviewed_coverage_rate * 100)}%` : "--"}`}</span>
                        <span>{`reject ${typeof row.rejection_rate === "number" ? `${Math.round(row.rejection_rate * 100)}%` : "--"} / taxonomy ${typeof row.taxonomy_update_rate === "number" ? `${Math.round(row.taxonomy_update_rate * 100)}%` : "--"} / avg unreviewed ${row.avg_unreviewed_count}`}</span>
                      </div>
                    ))}
                  </div>
                </>
              ) : (
                <div className="longterm-policy-line">
                  <StatusBadge tone="muted">Pipeline-combo leaderboard</StatusBadge>
                  <span>No pipeline-combo leaderboard is available yet.</span>
                  <span>Selection mode will appear after at least one combo-pipeline pair is tracked.</span>
                </div>
              )}
              {pipelineComboPlaybook ? (
                <>
                  <div className="longterm-policy-line">
                    <StatusBadge tone={playbookStatusTone(pipelineComboPlaybook.playbook_status)}>Pipeline-combo playbook</StatusBadge>
                    <span>{pipelineComboPlaybook.recommended_reason}</span>
                  </div>
                  <div className="longterm-count-list">
                    <div className="longterm-count-row is-wide-label">
                      <span>Recommended pair</span>
                      <strong>{pipelineComboPlaybook.recommended_combo_pipeline_key || "--"}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Pipeline lane</span>
                      <strong>{`${collectorModeLabel(pipelineComboPlaybook.target_collector_mode)} / ${classifierModeLabel(pipelineComboPlaybook.target_classifier_mode)}`}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Expected combo effect</span>
                      <strong>{typeof pipelineComboPlaybook.expected_audited_match_rate_delta_avg === "number" ? `${Math.round(pipelineComboPlaybook.expected_audited_match_rate_delta_avg * 100)}%` : "--"}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Expected pipeline quality</span>
                      <strong>{typeof pipelineComboPlaybook.expected_pipeline_audited_match_rate === "number" ? `${Math.round(pipelineComboPlaybook.expected_pipeline_audited_match_rate * 100)}%` : "--"}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Calibration note</span>
                      <strong>{pipelineComboPlaybook.calibration_status ? playbookCalibrationStatusLabel(pipelineComboPlaybook.calibration_status) : "--"}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Selection mode</span>
                      <strong>{pipelineComboSelectionLabel(pipelineComboPlaybook.selection_mode)}</strong>
                    </div>
                  </div>
                  <div className="longterm-policy-line">
                    <StatusBadge tone={pipelineComboSelectionTone(pipelineComboPlaybook.selection_mode)}>{pipelineComboSelectionLabel(pipelineComboPlaybook.selection_mode)}</StatusBadge>
                    <span>{pipelineComboPlaybook.selection_reason}</span>
                  </div>
                  <div className="longterm-mini-list">
                    {pipelineComboPlaybook.playbook_steps.map((step, index) => (
                      <div key={`pipeline-combo-playbook-${index}`} className="longterm-mini-row">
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
              {pipelineComboPlaybookCalibration ? (
                <>
                  <div className="longterm-policy-line">
                    <StatusBadge tone={playbookCalibrationStatusTone(pipelineComboPlaybookCalibration.status)}>Pipeline-combo playbook calibration</StatusBadge>
                    <span>{pipelineComboPlaybookCalibration.baseline_combo_pipeline_key || "--"}</span>
                  </div>
                  <div className="longterm-count-list">
                    <div className="longterm-count-row is-wide-label">
                      <span>Status</span>
                      <strong>{playbookCalibrationStatusLabel(pipelineComboPlaybookCalibration.status)}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Pair present</span>
                      <strong>{pipelineComboPlaybookCalibration.pair_present_in_comparison ? "yes" : "no"}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Combo delta</span>
                      <strong>{`${pipelineComboPlaybookCalibration.actual_ready_now_delta ?? "--"} / ${pipelineComboPlaybookCalibration.actual_blocked_taxonomy_delta ?? "--"}`}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Pipeline audited / coverage</span>
                      <strong>{`${typeof pipelineComboPlaybookCalibration.actual_pipeline_audited_match_rate === "number" ? `${Math.round(pipelineComboPlaybookCalibration.actual_pipeline_audited_match_rate * 100)}%` : "--"} / ${typeof pipelineComboPlaybookCalibration.actual_pipeline_reviewed_coverage_rate === "number" ? `${Math.round(pipelineComboPlaybookCalibration.actual_pipeline_reviewed_coverage_rate * 100)}%` : "--"}`}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Pipeline reject / taxonomy</span>
                      <strong>{`${typeof pipelineComboPlaybookCalibration.actual_pipeline_rejection_rate === "number" ? `${Math.round(pipelineComboPlaybookCalibration.actual_pipeline_rejection_rate * 100)}%` : "--"} / ${typeof pipelineComboPlaybookCalibration.actual_pipeline_taxonomy_update_rate === "number" ? `${Math.round(pipelineComboPlaybookCalibration.actual_pipeline_taxonomy_update_rate * 100)}%` : "--"}`}</strong>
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
                    <span>{`${formatInteger(pipelineComboCalibration.pair_count)} calibrated pairs`}</span>
                    <span>{pipelineComboCalibration.best_calibrated_combo_pipeline_key || "No best pair yet"}</span>
                  </div>
                  <div className="longterm-count-list">
                    <div className="longterm-count-row is-wide-label">
                      <span>Best pair</span>
                      <strong>{pipelineComboCalibration.best_calibrated_combo_pipeline_key || "--"}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Worst pair</span>
                      <strong>{pipelineComboCalibration.worst_calibrated_combo_pipeline_key || "--"}</strong>
                    </div>
                  </div>
                  <div className="longterm-mini-list">
                    {pipelineComboCalibration.pairs.slice(0, 4).map((row) => (
                      <div key={`pair-calibration-${row.combo_pipeline_key}`} className="longterm-mini-row">
                        <strong>{row.combo_pipeline_key}</strong>
                        <span>{`${row.latest_calibration_status ? row.latest_calibration_status : "--"} / runs ${formatInteger(row.calibration_run_count)} / score ${formatInteger(row.calibration_score)}`}</span>
                        <span>{`aligned ${formatInteger(row.aligned_count)} / ahead ${formatInteger(row.ahead_count)} / slow ${formatInteger(row.slow_count)} / missed ${formatInteger(row.missed_count)}`}</span>
                      </div>
                    ))}
                  </div>
                </>
              ) : null}
              {mappingApplySummary ? (
                <>
                  <div className="longterm-policy-line">
                    <StatusBadge tone="info">Recent mapping apply effect</StatusBadge>
                    <span>{`Last ${formatInteger(mappingApplySummary.recent_window_count)} applies - latest ${formatAuditTime(mappingApplySummary.latest_applied_at)}`}</span>
                    <span>Use this rollup to verify whether alias or taxonomy maintenance is actually shrinking the staged 1500 backlog.</span>
                  </div>
                  <div className="longterm-count-list">
                    <div className="longterm-count-row is-wide-label">
                      <span>Ready-now delta</span>
                      <strong>{formatInteger(mappingApplySummary.total_ready_now_delta)}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Taxonomy delta</span>
                      <strong>{formatInteger(mappingApplySummary.total_blocked_taxonomy_delta)}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Overlap delta</span>
                      <strong>{formatInteger(mappingApplySummary.total_blocked_overlap_delta)}</strong>
                    </div>
                    <div className="longterm-count-row is-wide-label">
                      <span>Queue-touch delta</span>
                      <strong>{formatInteger(mappingApplySummary.total_queue_touch_delta)}</strong>
                    </div>
                  </div>
                </>
              ) : null}
            </>
          ) : (
            <div className="longterm-mini-row">
              <span>No mapping-expansion linkage summary is available.</span>
            </div>
          )}
        </section>
      </div>

      <div className="longterm-review-grid is-wide">
        <section className="longterm-review-section">
          <h3>Listing composition</h3>
          <div className="longterm-count-list">
            {listingRows.map(([key, value]) => (
              <div key={key} className="longterm-count-row is-wide-label">
                <span>{displayListingTypeLabel(key)}</span>
                <ScoreBar value={raw ? (value / raw) * 100 : 0} tone={key === "common_equity" ? "good" : "warn"} />
                <strong>{formatInteger(value)}</strong>
              </div>
            ))}
          </div>
        </section>

        <section className="longterm-review-section">
          <h3>Operator workloop</h3>
          {workloop ? (
            <>
              <div className="longterm-policy-line">
                <StatusBadge tone={workloopStatusTone(workloop.coordination_status)}>{workloopStatusLabel(workloop.coordination_status)}</StatusBadge>
                <span>{workloop.coordination_reason}</span>
              </div>
              <div className="longterm-count-list">
                <div className="longterm-count-row is-wide-label">
                  <span>Mapping focus</span>
                  <strong>{mappingFocusLabel(workloop.current_focus)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Primary metric</span>
                  <strong>{workloopMetricLabel(workloop.primary_metric)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Primary lever</span>
                  <strong>{workloop.primary_suggestion_type ? mappingSuggestionLabel(workloop.primary_suggestion_type) : "--"}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Lever effect</span>
                  <strong>{formatWorkloopEffect(workloop.primary_metric, workloop.primary_suggestion_effect)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Phase-1 batch</span>
                  <strong>{recommendedBatchLabel(workloop.recommended_batch_key)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Batch size now</span>
                  <strong>{formatInteger(workloop.recommended_batch_count)}</strong>
                </div>
              </div>
              <div className="longterm-mini-list">
                <div className="longterm-mini-row">
                  <strong>Focus reason</strong>
                  <span>{workloop.current_focus_reason}</span>
                </div>
                <div className="longterm-mini-row">
                  <strong>Batch reason</strong>
                  <span>{workloop.recommended_batch_reason}</span>
                </div>
                {workloop.next_steps.map((step, index) => (
                  <div key={`workloop-step-${index}`} className="longterm-mini-row">
                    <strong>{`Step ${index + 1}`}</strong>
                    <span>{step}</span>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <div className="longterm-mini-row">
              <span>No operator workloop summary is available yet.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Projection</h3>
          {projection ? (
            <>
              <div className="longterm-policy-line">
                <StatusBadge tone={projectionStatusTone(projection.match_target_status)}>{projectionStatusLabel(projection.match_target_status)}</StatusBadge>
                <span>{`90% target gap ${typeof projection.audited_gap_to_target === "number" ? `${Math.round(projection.audited_gap_to_target * 100)}%` : "--"}`}</span>
                <span>{`ready-gap pace ${projection.remaining_gap_delta_per_checkpoint >= 0 ? "+" : ""}${projection.remaining_gap_delta_per_checkpoint} / checkpoint`}</span>
              </div>
              <div className="longterm-count-list">
                <div className="longterm-count-row is-wide-label">
                  <span>Match target</span>
                  <strong>{formatCheckpointEstimate(projection.estimated_checkpoints_to_match_target)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Taxonomy clearance</span>
                  <strong>{formatCheckpointEstimate(projection.estimated_checkpoints_to_clear_taxonomy)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>1500 ready gap</span>
                  <strong>{formatCheckpointEstimate(projection.estimated_checkpoints_to_close_ready_gap)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Match pace</span>
                  <strong>{typeof projection.audited_delta_per_checkpoint === "number" ? `${Math.round(projection.audited_delta_per_checkpoint * 100)}%` : "--"}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Taxonomy pace</span>
                  <strong>{`${projection.blocked_taxonomy_delta_per_checkpoint >= 0 ? "+" : ""}${projection.blocked_taxonomy_delta_per_checkpoint}`}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Gap pace</span>
                  <strong>{`${projection.remaining_gap_delta_per_checkpoint >= 0 ? "+" : ""}${projection.remaining_gap_delta_per_checkpoint}`}</strong>
                </div>
              </div>
              <div className="longterm-mini-list">
                <div className="longterm-mini-row">
                  <strong>Match status</strong>
                  <span>{projectionStatusLabel(projection.match_target_status)}</span>
                </div>
                <div className="longterm-mini-row">
                  <strong>Taxonomy status</strong>
                  <span>{projectionStatusLabel(projection.taxonomy_clearance_status)}</span>
                </div>
                <div className="longterm-mini-row">
                  <strong>1500 gap status</strong>
                  <span>{projectionStatusLabel(projection.phase1500_gap_status)}</span>
                </div>
              </div>
            </>
          ) : (
            <div className="longterm-mini-row">
              <span>No projection summary is available yet.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Weekly scorecard</h3>
          {weeklyScorecard ? (
            <>
              <div className="longterm-policy-line">
                <StatusBadge tone="info">Tracked weeks</StatusBadge>
                <span>{`${formatInteger(weeklyScorecard.recent_week_count)} weeks`}</span>
                <span>{`busy ${weeklyScorecard.busiest_week_key || "--"} / ready ${weeklyScorecard.strongest_ready_week_key || "--"} / match ${weeklyScorecard.strongest_match_week_key || "--"}`}</span>
              </div>
              <div className="longterm-mini-list">
                {weeklyScorecard.weeks.map((row) => (
                  <div key={`weekly-${row.week_key}`} className="longterm-mini-row">
                    <strong>{row.week_key}</strong>
                    <span>
                      <StatusBadge tone={weeklyStatusTone(row.status)}>{weeklyStatusLabel(row.status)}</StatusBadge>
                    </span>
                    <span>{`apply ${formatInteger(row.mapping_apply_count)} / batch ${formatInteger(row.batch_export_count)} / rows ${formatInteger(row.exported_row_count)}`}</span>
                    <span>{`ready ${formatInteger(row.ready_now_delta_sum)} / taxonomy ${formatInteger(row.blocked_taxonomy_delta_sum)} / audited ${typeof row.audited_match_rate_delta_avg === "number" ? `${Math.round(row.audited_match_rate_delta_avg * 100)}%` : "--"}`}</span>
                    <span>{`${row.top_suggestion_type ? mappingSuggestionLabel(row.top_suggestion_type) : "--"} / ${row.top_batch_key ? recommendedBatchLabel(row.top_batch_key) : "--"}`}</span>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <div className="longterm-mini-row">
              <span>No weekly scorecard is available yet.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Weekly combo leaderboard</h3>
          {comboLeaderboard ? (
            <>
              <div className="longterm-policy-line">
                <StatusBadge tone="info">Tracked combos</StatusBadge>
                <span>{`${formatInteger(comboLeaderboard.leader_count)} combos`}</span>
                <span>{`ready ${comboLeaderboard.strongest_ready_combo_key || "--"} / taxonomy ${comboLeaderboard.strongest_taxonomy_combo_key || "--"} / match ${comboLeaderboard.strongest_match_combo_key || "--"}`}</span>
              </div>
              <div className="longterm-count-list">
                <div className="longterm-count-row is-wide-label">
                  <span>Recommended combo</span>
                  <strong>{comboLeaderboard.recommended_combo_key || "--"}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Reason</span>
                  <strong>{comboLeaderboard.recommended_combo_reason}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Best calibrated</span>
                  <strong>{comboLeaderboard.best_calibrated_combo_key || "--"}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Worst calibrated</span>
                  <strong>{comboLeaderboard.worst_calibrated_combo_key || "--"}</strong>
                </div>
              </div>
              <div className="longterm-mini-list">
                {comboLeaderboard.combos.map((row) => (
                  <div key={`combo-${row.combo_key}`} className="longterm-mini-row">
                    <strong>{row.combo_key}</strong>
                    <span>
                      <StatusBadge tone={weeklyStatusTone(row.status)}>{weeklyStatusLabel(row.status)}</StatusBadge>
                    </span>
                    <span>{`${row.suggestion_type ? mappingSuggestionLabel(row.suggestion_type) : "--"} / ${row.batch_key ? recommendedBatchLabel(row.batch_key) : "--"}`}</span>
                    <span>{`weeks ${formatInteger(row.week_count)} / activity ${formatInteger(row.activity_count)}`}</span>
                    <span>{`calibration ${row.latest_calibration_status || "--"} / score ${formatInteger(row.calibration_score)}`}</span>
                    <span>{`ready ${formatInteger(row.ready_now_delta_sum)} / taxonomy ${formatInteger(row.blocked_taxonomy_delta_sum)} / audited ${typeof row.audited_match_rate_delta_avg === "number" ? `${Math.round(row.audited_match_rate_delta_avg * 100)}%` : "--"}`}</span>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <div className="longterm-mini-row">
              <span>No weekly combo leaderboard is available yet.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Weekly operating mix</h3>
          {weeklyMix ? (
            <>
              <div className="longterm-policy-line">
                <StatusBadge tone={weeklyMixStatusTone(weeklyMix.combo_status)}>{weeklyMixStatusLabel(weeklyMix.combo_status)}</StatusBadge>
                <span>{weeklyMix.rationale}</span>
              </div>
              <div className="longterm-count-list">
                <div className="longterm-count-row is-wide-label">
                  <span>Source week</span>
                  <strong>{weeklyMix.source_week_key || "--"}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Suggestion mix</span>
                  <strong>{weeklyMix.recommended_suggestion_type ? mappingSuggestionLabel(weeklyMix.recommended_suggestion_type) : "--"}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Batch mix</span>
                  <strong>{weeklyMix.recommended_batch_key ? recommendedBatchLabel(weeklyMix.recommended_batch_key) : "--"}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Activity count</span>
                  <strong>{formatInteger(weeklyMix.activity_count)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Ready delta</span>
                  <strong>{formatInteger(weeklyMix.ready_now_delta_sum)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Taxonomy delta</span>
                  <strong>{formatInteger(weeklyMix.blocked_taxonomy_delta_sum)}</strong>
                </div>
              </div>
            </>
          ) : (
            <div className="longterm-mini-row">
              <span>No weekly operating mix is available yet.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Weekly playbook</h3>
          {playbook ? (
            <>
              <div className="longterm-policy-line">
                <StatusBadge tone={playbookStatusTone(playbook.playbook_status)}>{playbookStatusLabel(playbook.playbook_status)}</StatusBadge>
                <span>{playbook.recommended_combo_reason}</span>
              </div>
              <div className="longterm-count-list">
                <div className="longterm-count-row is-wide-label">
                  <span>Recommended combo</span>
                  <strong>{playbook.recommended_combo_key || "--"}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Suggested volume</span>
                  <strong>{`apply ${formatInteger(playbook.target_mapping_apply_count)} / batch ${formatInteger(playbook.target_batch_export_count)}`}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Batch key</span>
                  <strong>{playbook.target_batch_key ? recommendedBatchLabel(playbook.target_batch_key) : "--"}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Rows</span>
                  <strong>{formatInteger(playbook.target_exported_row_count)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Expected audited</span>
                  <strong>{typeof playbook.expected_audited_match_rate_delta_avg === "number" ? `${Math.round(playbook.expected_audited_match_rate_delta_avg * 100)}%` : "--"}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Calibration note</span>
                  <strong>{playbook.calibration_status ? playbookCalibrationStatusLabel(playbook.calibration_status) : "--"}</strong>
                </div>
              </div>
              <div className="longterm-mini-list">
                <div className="longterm-mini-row">
                  <strong>Calibration</strong>
                  <span>{playbook.calibration_note}</span>
                </div>
                {playbook.playbook_steps.map((step, index) => (
                  <div key={`playbook-${index}`} className="longterm-mini-row">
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
        </section>

        <section className="longterm-review-section">
          <h3>Playbook calibration</h3>
          {playbookCalibration ? (
            <>
              <div className="longterm-policy-line">
                <StatusBadge tone={playbookCalibrationStatusTone(playbookCalibration.status)}>{playbookCalibrationStatusLabel(playbookCalibration.status)}</StatusBadge>
                <span>{`${formatAuditTime(playbookCalibration.baseline_snapshot_at)} -> ${formatAuditTime(playbookCalibration.comparison_snapshot_at)}`}</span>
                <span>{`baseline ${playbookCalibration.baseline_combo_key || "--"}`}</span>
              </div>
              <div className="longterm-count-list">
                <div className="longterm-count-row is-wide-label">
                  <span>Status</span>
                  <strong>{playbookCalibrationStatusLabel(playbookCalibration.status)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Ready delta</span>
                  <strong>{typeof playbookCalibration.actual_ready_now_delta === "number" ? `${playbookCalibration.actual_ready_now_delta >= 0 ? "+" : ""}${playbookCalibration.actual_ready_now_delta}` : "--"}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Expected ready</span>
                  <strong>{typeof playbookCalibration.expected_ready_now_delta === "number" ? `${playbookCalibration.expected_ready_now_delta >= 0 ? "+" : ""}${playbookCalibration.expected_ready_now_delta}` : "--"}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Taxonomy delta</span>
                  <strong>{typeof playbookCalibration.actual_blocked_taxonomy_delta === "number" ? `${playbookCalibration.actual_blocked_taxonomy_delta >= 0 ? "+" : ""}${playbookCalibration.actual_blocked_taxonomy_delta}` : "--"}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Expected taxonomy</span>
                  <strong>{typeof playbookCalibration.expected_blocked_taxonomy_delta === "number" ? `${playbookCalibration.expected_blocked_taxonomy_delta >= 0 ? "+" : ""}${playbookCalibration.expected_blocked_taxonomy_delta}` : "--"}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Audited delta</span>
                  <strong>{typeof playbookCalibration.actual_audited_match_rate_delta === "number" ? `${playbookCalibration.actual_audited_match_rate_delta >= 0 ? "+" : ""}${Math.round(playbookCalibration.actual_audited_match_rate_delta * 100)}%` : "--"}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Expected audited</span>
                  <strong>{typeof playbookCalibration.expected_audited_match_rate_delta === "number" ? `${playbookCalibration.expected_audited_match_rate_delta >= 0 ? "+" : ""}${Math.round(playbookCalibration.expected_audited_match_rate_delta * 100)}%` : "--"}</strong>
                </div>
              </div>
            </>
          ) : (
            <div className="longterm-mini-row">
              <span>No playbook calibration is available yet.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>1500 target readiness</h3>
          {phase1500 ? (
            <>
              <div className="longterm-policy-line">
                <StatusBadge tone={phase1500.recommended_batch_key === "ready_now" ? "positive" : phase1500.recommended_batch_key === "monitor" ? "muted" : "warning"}>
                  {recommendedBatchLabel(phase1500.recommended_batch_key)}
                </StatusBadge>
                <span>{phase1500.recommended_batch_reason}</span>
                <span>{`batch ${formatInteger(phase1500.recommended_batch_count)} / size ${formatInteger(phase1500.batch_size)}`}</span>
                {recommendedBatchRows.length ? (
                  <button
                    type="button"
                    className="soft-button"
                    onClick={() => handleBatchExport(String(phase1500.recommended_batch_key || "phase1-focus"), recommendedBatchRows)}
                  >
                    Export recommended batch CSV
                  </button>
                ) : null}
              </div>
              <div className="longterm-count-list">
                <div className="longterm-count-row is-wide-label">
                  <span>Ready now</span>
                  <strong>{formatInteger(phase1500.ready_now_count)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Remaining gap</span>
                  <strong>{formatInteger(phase1500.remaining_gap_after_ready_now)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Taxonomy blocked</span>
                  <strong>{formatInteger(phase1500.blocked_taxonomy_count)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Daily-cache blocked</span>
                  <strong>{formatInteger(phase1500.blocked_daily_cache_count)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Ready for daily cache</span>
                  <strong>{formatInteger(phase1500.ready_for_daily_cache_count)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>{`${formatInteger(phase1500.batch_size)}-name batches`}</span>
                  <strong>{formatInteger(phase1500.estimated_batches_to_target)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Ready-now batch</span>
                  <strong>{formatInteger(phase1500.ready_now_batch_count)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Taxonomy-review batch</span>
                  <strong>{formatInteger(phase1500.taxonomy_review_batch_count)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Daily-cache batch</span>
                  <strong>{formatInteger(phase1500.daily_cache_prep_batch_count)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Review-required daily-cache lane</span>
                  <strong>{formatInteger(dailyCachePrepReviewRequiredCount)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Top cache blocker</span>
                  <strong>
                    {dominantDailyCacheBlockReasonEntry
                      ? `${displayDailyCacheReasonLabel(dominantDailyCacheBlockReasonEntry[0])} (${formatInteger(dominantDailyCacheBlockReasonEntry[1])})`
                      : "--"}
                  </strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Remaining unresolved blockers</span>
                  <strong>{formatInteger(remainingTaxonomyUnresolvedCount)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Review-required ready-now lane</span>
                  <strong>{formatInteger(readyNowReviewRequiredCount)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Dominant bridge</span>
                  <strong>{dominantDailyCacheBridgeEntry ? `${taxonomyResolutionMethodLabel(dominantDailyCacheBridgeEntry[0])} (${formatInteger(dominantDailyCacheBridgeEntry[1])})` : "--"}</strong>
                </div>
              </div>
            </>
          ) : (
            <div className="longterm-mini-row">
              <span>No staged 1500-target summary is available.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Bridge audit load</h3>
          {phase1500 ? (
            <>
              <div className="longterm-policy-line">
                <StatusBadge tone={remainingTaxonomyUnresolvedCount ? "warning" : "positive"}>
                  {remainingTaxonomyUnresolvedCount ? "Unresolved taxonomy remains" : "Taxonomy bridge is almost clear"}
                </StatusBadge>
                <span>{`${formatInteger(dailyCachePrepReviewRequiredCount)} daily-cache names still carry review-required bridge traces.`}</span>
                <span>{`${formatInteger(kindBackedDailyCacheCount)} names are KIND-backed and ${formatInteger(heuristicDailyCacheCount)} still depend on internal heuristics.`}</span>
                <span>
                  {dominantDailyCacheBlockReasonEntry
                    ? `${displayDailyCacheReasonLabel(dominantDailyCacheBlockReasonEntry[0])} is the top cache blocker across ${formatInteger(Object.keys(dailyCacheBlockReasonCounts).length)} blocker types.`
                    : "Daily-cache blocker reasons will appear once the staged prep queue is available."}
                </span>
              </div>
              {remainingTaxonomyUnresolvedCount ? (
                <div className="longterm-mini-list">
                  {remainingTaxonomyUnresolvedCodes.slice(0, 6).map((code) => (
                    <div key={`${code}-remaining-taxonomy`} className="longterm-mini-row">
                      <strong>{code}</strong>
                      <span>{`${code} - Manual taxonomy review required before daily-cache prep.`}</span>
                      <span>Source unresolved / taxonomy bridge still missing.</span>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="longterm-mini-row">
                  <span>Only the daily-cache lane remains the main operator workload in the current source audit.</span>
                </div>
              )}
              {dailyCachePriorityLanes.length ? (
                <>
                  <div className="longterm-mini-row">
                    <strong>Daily-cache priority lanes</strong>
                    <span>Group the staged 1500 cache backlog by internal sector lanes.</span>
                  </div>
                  <div className="longterm-mini-list">
                    {dailyCachePriorityLanes.map((lane) => {
                      const laneKey = buildResearchLabMappingLaneKey(lane.lane_type, lane.lane_label);
                      const isFocusedLane = Boolean(focusedLaneKey && laneKey && focusedLaneKey === laneKey);
                      return (
                      <div
                        key={`${lane.lane_type}:${lane.lane_label}`}
                        id={buildUniverseAuditLaneDomId(laneKey)}
                        className="longterm-mini-row"
                      >
                        <strong>{lane.lane_label}</strong>
                        <span>{`${formatInteger(lane.count)} names / review ${formatInteger(lane.review_required_count)}`}</span>
                        <span>{`batch ${formatInteger(lane.batch_row_count)} / remain ${formatInteger(lane.remaining_after_batch_count)}`}</span>
                        <span>{`reason ${displayDailyCacheReasonLabel(lane.dominant_reason)} / bridge ${taxonomyResolutionMethodLabel(lane.dominant_bridge_method)}`}</span>
                        <span>{`samples ${(lane.sample_names || []).slice(0, 2).join(", ") || (lane.sample_codes || []).slice(0, 2).join(", ") || "--"}`}</span>
                        {isFocusedLane ? <StatusBadge tone="info">Focused from ResearchLab</StatusBadge> : null}
                        <Link className="soft-button" to={buildResearchLabMappingLaneHref(lane.lane_type, lane.lane_label)}>
                          Open in mapping audit
                        </Link>
                        {lane.batch_rows?.length ? (
                          <button
                            type="button"
                            className="soft-button"
                            onClick={() =>
                              handleBatchExport(
                                String(lane.batch_key || "daily_cache_prep"),
                                lane.batch_rows,
                                `ui_export:lane:${lane.lane_type}:${lane.lane_label}`,
                              )
                            }
                          >
                            Export lane batch CSV
                          </button>
                        ) : null}
                      </div>
                    )})}
                  </div>
                </>
              ) : null}
            </>
          ) : (
            <div className="longterm-mini-row">
              <span>No bridge audit load summary is available.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Batch export tracking</h3>
          {batchExportSummary ? (
            <>
              <div className="longterm-policy-line">
                <StatusBadge tone="info">Tracked exports</StatusBadge>
                <span>{`${formatInteger(batchExportSummary.recent_window_count)} recent exports`}</span>
                <span>{batchExportSummary.last_exported_at ? `latest ${formatAuditTime(batchExportSummary.last_exported_at)}` : "No export timestamp"}</span>
              </div>
              <div className="longterm-count-list">
                <div className="longterm-count-row is-wide-label">
                  <span>Last batch</span>
                  <strong>{recommendedBatchLabel(batchExportSummary.last_batch_key)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Last lane</span>
                  <strong>{batchExportSummary.last_lane_label || "--"}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Ready-now delta</span>
                  <strong>{formatInteger(batchExportSummary.since_last_export?.ready_now_count || 0)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Taxonomy delta</span>
                  <strong>{formatInteger(batchExportSummary.since_last_export?.blocked_taxonomy_count || 0)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>1500 gap delta</span>
                  <strong>{formatInteger(batchExportSummary.since_last_export?.remaining_gap_after_ready_now || 0)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Audited delta</span>
                  <strong>{formatAuditDelta(batchExportSummary.since_last_export?.audited_match_rate)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Coverage delta</span>
                  <strong>{formatAuditDelta(batchExportSummary.since_last_export?.reviewed_coverage_rate)}</strong>
                </div>
              </div>
              {batchExportSummary.by_batch_key.length ? (
                <div className="longterm-mini-list">
                  {batchExportSummary.by_batch_key.map((row) => (
                    <div key={`batch-summary-${row.batch_key}`} className="longterm-mini-row">
                      <strong>{recommendedBatchLabel(row.batch_key)}</strong>
                      <span>{`export ${formatInteger(row.export_count)} / rows ${formatInteger(row.total_rows)}`}</span>
                      <span>{`${row.latest_exported_at ? formatAuditTime(row.latest_exported_at) : "--"} / recommended ${recommendedBatchLabel(row.latest_recommended_batch_key)}`}</span>
                    </div>
                  ))}
                </div>
              ) : null}
              {batchExportSummary.by_lane.length ? (
                <div className="longterm-mini-list">
                  {batchExportSummary.by_lane.map((row) => (
                    <div key={`lane-summary-${row.lane_key}`} className="longterm-mini-row">
                      <strong>{row.lane_label || row.lane_key}</strong>
                      <span>{`export ${formatInteger(row.export_count)} / rows ${formatInteger(row.total_rows)}`}</span>
                      <span>{`${row.latest_exported_at ? formatAuditTime(row.latest_exported_at) : "--"} / batch ${recommendedBatchLabel(row.latest_batch_key)}`}</span>
                    </div>
                  ))}
                </div>
              ) : null}
              {lanePaceRollup ? (
                <div className="longterm-count-list">
                  <div className="longterm-count-row is-wide-label">
                    <span>Stalled lanes</span>
                    <strong>{formatInteger(lanePaceRollup.stalled_lane_count)}</strong>
                  </div>
                  <div className="longterm-count-row is-wide-label">
                    <span>Warming lanes</span>
                    <strong>{formatInteger(lanePaceRollup.warming_lane_count)}</strong>
                  </div>
                  <div className="longterm-count-row is-wide-label">
                    <span>Active lanes</span>
                    <strong>{formatInteger(lanePaceRollup.active_lane_count)}</strong>
                  </div>
                  <div className="longterm-count-row is-wide-label">
                    <span>Covered lanes</span>
                    <strong>{formatInteger(lanePaceRollup.covered_lane_count)}</strong>
                  </div>
                  <div className="longterm-count-row is-wide-label">
                    <span>Top stalled lane</span>
                    <strong>
                      {lanePaceRollup.largest_stalled_lane_label
                        ? `${lanePaceRollup.largest_stalled_lane_label} (${formatInteger(lanePaceRollup.largest_stalled_lane_gap_count || 0)})`
                        : "--"}
                    </strong>
                  </div>
                  <div className="longterm-count-row is-wide-label">
                    <span>Fastest lane</span>
                    <strong>
                      {lanePaceRollup.fastest_lane_label
                        ? `${lanePaceRollup.fastest_lane_label} (${Math.round(lanePaceRollup.fastest_lane_coverage_pct || 0)}%)`
                        : "--"}
                    </strong>
                  </div>
                </div>
              ) : null}
              {laneDeltaRollup ? (
                <div className="longterm-count-list">
                  <div className="longterm-count-row is-wide-label">
                    <span>Reduced lanes</span>
                    <strong>{formatInteger(laneDeltaRollup.reduced_lane_count)}</strong>
                  </div>
                  <div className="longterm-count-row is-wide-label">
                    <span>Flat lanes</span>
                    <strong>{formatInteger(laneDeltaRollup.flat_lane_count)}</strong>
                  </div>
                  <div className="longterm-count-row is-wide-label">
                    <span>Regressed lanes</span>
                    <strong>{formatInteger(laneDeltaRollup.grew_lane_count)}</strong>
                  </div>
                  <div className="longterm-count-row is-wide-label">
                    <span>No-baseline lanes</span>
                    <strong>{formatInteger(laneDeltaRollup.unknown_lane_count)}</strong>
                  </div>
                  <div className="longterm-count-row is-wide-label">
                    <span>Top reduced lane</span>
                    <strong>
                      {laneDeltaRollup.top_reduced_lane_label
                        ? `${laneDeltaRollup.top_reduced_lane_label} (${formatInteger(laneDeltaRollup.top_reduced_lane_count || 0)})`
                        : "--"}
                    </strong>
                  </div>
                  <div className="longterm-count-row is-wide-label">
                    <span>Top regressed lane</span>
                    <strong>
                      {laneDeltaRollup.top_regressed_lane_label
                        ? `${laneDeltaRollup.top_regressed_lane_label} (+${laneDeltaRollup.top_regressed_lane_count || 0})`
                        : "--"}
                    </strong>
                  </div>
                </div>
              ) : null}
              {!laneDeltaRollup ? (
                <div className="longterm-mini-list">
                  <div className="longterm-mini-row">
                    <strong>Lane delta baseline pending</strong>
                    <span>No lane-aware export snapshot in the current summary window yet.</span>
                  </div>
                  <div className="longterm-mini-row">
                    <strong>Operator note</strong>
                    <span>Do not treat exported row counts as actual backlog reduction until the lane snapshot baseline is present.</span>
                  </div>
                </div>
              ) : null}
              {batchExportSummary.current_lane_progress.length ? (
                <div className="longterm-mini-list">
                  {batchExportSummary.current_lane_progress.map((row) => (
                    <div key={`lane-progress-${row.lane_key}`} className="longterm-mini-row">
                      <strong>{row.lane_label || row.lane_key}</strong>
                      <StatusBadge tone={lanePaceStatusTone(row.recent_export_pace_status)}>{lanePaceStatusLabel(row.recent_export_pace_status)}</StatusBadge>
                      <StatusBadge tone={laneDeltaStatusTone(row.lane_delta_status)}>{laneDeltaStatusLabel(row.lane_delta_status)}</StatusBadge>
                      <span>{`current ${formatInteger(row.current_count)} / batch ${formatInteger(row.current_batch_row_count)} / remain ${formatInteger(row.current_remaining_after_batch_count)}`}</span>
                      <span>{`recent export ${formatInteger(row.recent_exported_rows)} rows (${Math.round(row.recent_export_coverage_pct)}%) / gap ${formatInteger(row.recent_export_gap_count)}`}</span>
                      <span>{`batch pace ${Math.round(row.recent_export_vs_batch_pct || 0)}% / eta ${typeof row.estimated_windows_to_clear_gap === "number" ? formatInteger(row.estimated_windows_to_clear_gap) : "--"} windows`}</span>
                      <span>{laneDeltaDetailLabel(row)}</span>
                      <span>{`${row.latest_exported_at ? formatAuditTime(row.latest_exported_at) : "--"} / ${recommendedBatchLabel(row.latest_batch_key)} / ${taxonomyResolutionMethodLabel(row.dominant_bridge_method)} / ${displayDailyCacheReasonLabel(row.dominant_reason)}`}</span>
                    </div>
                  ))}
                </div>
              ) : null}
              {batchExportHistory.length ? (
                <div className="longterm-mini-list">
                  {batchExportHistory
                    .slice()
                    .reverse()
                    .map((row, index) => (
                      <div key={`${row.exported_at || "batch"}-${row.batch_key}-${index}`} className="longterm-mini-row">
                        <strong>{recommendedBatchLabel(row.batch_key)}</strong>
                        <span>{`${formatAuditTime(row.exported_at)} / rows ${formatInteger(row.row_count)} / source ${row.source || "ui_export"}`}</span>
                        <span>{`${row.lane_label || "--"} / ${row.sample_codes.slice(0, 4).join(", ") || "--"} / ready ${formatInteger(row.snapshot_before_export.ready_now_count)} / taxonomy ${formatInteger(row.snapshot_before_export.blocked_taxonomy_count)}`}</span>
                      </div>
                    ))}
                </div>
              ) : null}
            </>
          ) : (
            <div className="longterm-mini-list">
              <div className="longterm-mini-row">
                <strong>No batch export history has been tracked yet.</strong>
                <span>The current live summary window does not expose a lane-aware export baseline yet.</span>
              </div>
              <div className="longterm-mini-row">
                <strong>Lane delta baseline pending</strong>
                <span>Do not treat exported row counts as actual backlog reduction until the first lane snapshot is logged.</span>
              </div>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Queue coverage on taxonomy backlog</h3>
          {mappingLinkage ? (
            <>
              <div className="longterm-count-list">
                <div className="longterm-count-row is-wide-label">
                  <span>Reviewed queue items</span>
                  <strong>{formatInteger(mappingLinkage.mapping_reviewed_count)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Unreviewed queue items</span>
                  <strong>{formatInteger(mappingLinkage.mapping_unreviewed_count)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Rejected mappings</span>
                  <strong>{formatInteger(mappingLinkage.mapping_rejected_count)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Needs taxonomy update</span>
                  <strong>{formatInteger(mappingLinkage.mapping_needs_taxonomy_update_count)}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Coverage checkpoint</span>
                  <strong>{mappingLinkage.latest_snapshot_at ? formatAuditTime(mappingLinkage.latest_snapshot_at) : "--"}</strong>
                </div>
                <div className="longterm-mini-row">
                  <span>{mappingLinkage.coverage_note || "Only code-linked overlap is counted here."}</span>
                </div>
              </div>
              {mappingApplySummary?.by_suggestion_type?.length ? (
                <div className="longterm-mini-list">
                  {mappingApplySummary.by_suggestion_type.map((row) => (
                    <div key={`apply-${row.suggestion_type}`} className="longterm-mini-row">
                      <strong>{mappingSuggestionLabel(row.suggestion_type)}</strong>
                      <span>{`apply ${formatInteger(row.apply_count)} - ready ${formatInteger(row.ready_now_delta_sum)} - taxonomy ${formatInteger(row.blocked_taxonomy_delta_sum)} - overlap ${formatInteger(row.blocked_overlap_delta_sum)}`}</span>
                      <span>{`audited ${formatAuditDelta(row.audited_match_rate_delta_avg)} - coverage ${formatAuditDelta(row.reviewed_coverage_rate_delta_avg)}`}</span>
                    </div>
                  ))}
                </div>
              ) : null}
              {recentMappingApplyHistory.length ? (
                <div className="longterm-mini-list">
                  {recentMappingApplyHistory.map((row, index) => (
                    <div key={`${row.applied_at || "apply"}-${row.suggestion_type}-${row.target_key}-${index}`} className="longterm-mini-row">
                      <strong>{`${mappingSuggestionLabel(row.suggestion_type)} - ${row.target_key}`}</strong>
                      <span>{`${formatAuditTime(row.applied_at)} - ${row.impact_label}`}</span>
                      <span>{`ready ${formatInteger(row.delta.ready_now_count || 0)} / taxonomy ${formatInteger(row.delta.blocked_taxonomy_count || 0)} / overlap ${formatInteger(row.delta.blocked_code_overlap_count || 0)}`}</span>
                    </div>
                  ))}
                </div>
              ) : null}
            </>
          ) : (
            <div className="longterm-mini-row">
              <span>No queue coverage summary is available.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Ready-now sample</h3>
          {readyNowBatch.length ? (
            <div className="longterm-mini-row">
              <span>{`Phase-1 batch ${formatInteger(readyNowBatch.length)} names ready for score-input review.`}</span>
              <button type="button" className="soft-button" onClick={() => handleBatchExport("ready-now", readyNowBatch)}>
                Export ready-now batch CSV
              </button>
            </div>
          ) : null}
          {readyNowSample.length ? (
            <div className="longterm-mini-list">
              {readyNowSample.map((item) => (
                <div key={`${item.code}-ready`} className="longterm-mini-row">
                  <strong>{item.name || item.code}</strong>
                  <span>{`${item.code} - bars ${formatInteger(item.bar_count)} - ${displayBackfillActionLabel(item.next_action || item.readiness_status)}`}</span>
                  <span>{`Resolved by ${taxonomyResolutionMethodLabel(item.taxonomy_resolution_method)} via ${taxonomyResolutionSourceLabel(item.taxonomy_resolution_source)}`}</span>
                  {item.taxonomy_resolution_review_required ? <span>Operator audit still recommended before promotion.</span> : null}
                </div>
              ))}
            </div>
          ) : (
            <div className="longterm-mini-row">
              <span>No immediately promotable names in the sampled expansion set.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Taxonomy review queue</h3>
          {taxonomyReviewBatch.length ? (
            <div className="longterm-mini-row">
              <span>{`Phase-1 batch ${formatInteger(taxonomyReviewBatch.length)} names still need taxonomy work.`}</span>
              <button type="button" className="soft-button" onClick={() => handleBatchExport("taxonomy-review", taxonomyReviewBatch)}>
                Export taxonomy-review batch CSV
              </button>
            </div>
          ) : null}
          {taxonomyReviewSample.length ? (
            <div className="longterm-mini-list">
              {taxonomyReviewSample.map((item) => (
                <div key={`${item.code}-taxonomy`} className="longterm-mini-row">
                  <strong>{item.name || item.code}</strong>
                  <span>{`${item.code} - ${item.group_key || "UNSET"} - ${displayBackfillActionLabel(item.next_action || item.readiness_status)}`}</span>
                  <span>{`Resolution ${taxonomyResolutionMethodLabel(item.taxonomy_resolution_method)} / source ${taxonomyResolutionSourceLabel(item.taxonomy_resolution_source)}`}</span>
                  {item.score_entry_blockers?.length ? <span>{joinReasonCodes(item.score_entry_blockers)}</span> : null}
                </div>
              ))}
            </div>
          ) : (
            <div className="longterm-mini-row">
              <span>No taxonomy-review sample names.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Blocked-code overlap sample</h3>
          {mappingLinkage?.overlap_sample?.length ? (
            <div className="longterm-mini-list">
              {mappingLinkage.overlap_sample.map((item) => (
                <div key={`${item.issue_id}-${item.matched_codes.join("-")}`} className="longterm-mini-row">
                  <strong>{item.title || item.issue_id}</strong>
                  <span>{`${item.matched_codes.join(", ")} - ${item.mapping_method}`}</span>
                  <span>{`${mappingAuditLabel(item.mapping_audit_status)} / ${item.review_status || "pending"} / ${
                    typeof item.mapping_confidence === "number" ? `${Math.round(item.mapping_confidence * 100)}%` : "--"
                  }`}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="longterm-mini-row">
              <span>No code-linked issue queue items are currently touching taxonomy-blocked expansion names.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Daily-cache prep queue</h3>
          {dailyCachePrepBatch.length ? (
            <div className="longterm-mini-row">
              <span>{`Phase-1 batch ${formatInteger(dailyCachePrepBatch.length)} names need 12-month daily cache prep.`}</span>
              <span>{`${formatInteger(dailyCachePrepReviewRequiredCount)} names still need operator bridge audit while the cache is prepared.`}</span>
              <button type="button" className="soft-button" onClick={() => handleBatchExport("daily-cache-prep", dailyCachePrepBatch)}>
                Export daily-cache batch CSV
              </button>
            </div>
          ) : null}
          {dailyCachePrepSample.length ? (
            <div className="longterm-mini-list">
              {dailyCachePrepSample.map((item) => (
                <div key={`${item.code}-daily`} className="longterm-mini-row">
                  <strong>{item.name || item.code}</strong>
                  <span>{`${item.code} - ${displayDailyCacheReasonLabel(item.reason)} - bars ${formatInteger(item.bar_count)}`}</span>
                  <span>{`Resolved by ${taxonomyResolutionMethodLabel(item.taxonomy_resolution_method)} via ${taxonomyResolutionSourceLabel(item.taxonomy_resolution_source)}`}</span>
                  {item.taxonomy_resolution_review_required ? <span>Keep this taxonomy mapping in the audit loop.</span> : null}
                  {item.score_entry_blockers?.length ? <span>{joinReasonCodes(item.score_entry_blockers)}</span> : null}
                </div>
              ))}
            </div>
          ) : (
            <div className="longterm-mini-row">
              <span>No daily-cache prep sample names.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Required before expansion</h3>
          {audit.expansion_review.required_before_expansion.length ? (
            <div className="longterm-count-list">
              {audit.expansion_review.required_before_expansion.map((key) => (
                <div key={key} className="longterm-count-row is-wide-label">
                  <span>{displayExpansionRequirementLabel(key)}</span>
                  <strong>required</strong>
                </div>
              ))}
            </div>
          ) : (
            <div className="longterm-mini-row">
              <span>No additional expansion requirements remain.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Missing taxonomy groups</h3>
          {missingGroups.length ? (
            <div className="longterm-mini-list">
              {missingGroups.map(([key, value]) => (
                <div key={key} className="longterm-mini-row">
                  <strong>{displayUniverseGroupLabel(key)}</strong>
                  <span>{`Raw group ${key} - ${formatInteger(value)} names`}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="longterm-mini-row">
              <span>No unresolved taxonomy groups in the sampled audit output.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Why current names are unready</h3>
          {currentDailyReasons.length ? (
            <div className="longterm-count-list">
              {currentDailyReasons.map(([key, value]) => (
                <div key={key} className="longterm-count-row is-wide-label">
                  <span>{displayDailyCacheReasonLabel(key)}</span>
                  <ScoreBar value={currentDaily?.total_count ? (value / currentDaily.total_count) * 100 : 0} tone="warn" />
                  <strong>{formatInteger(value)}</strong>
                </div>
              ))}
            </div>
          ) : (
            <div className="longterm-mini-row">
              <span>Current universe daily-cache readiness is complete.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Current-universe unready samples</h3>
          {currentDailyUnready.length ? (
            <div className="longterm-mini-list">
              {currentDailyUnready.map((item) => (
                <div key={`${item.code}-${item.reason}`} className="longterm-mini-row">
                  <strong>{item.name || item.code}</strong>
                  <span>{`${item.code} - ${displayDailyCacheReasonLabel(item.reason)} - bars ${formatInteger(item.bar_count)}`}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="longterm-mini-row">
              <span>No current-universe unready samples.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Expansion sample candidates</h3>
          {sampleCandidates.length ? (
            <div className="longterm-mini-list">
              {sampleCandidates.map((item) => (
                <div key={item.code} className="longterm-mini-row">
                  <strong>{item.name}</strong>
                  <span>{item.code}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="longterm-mini-row">
              <span>No expansion sample candidates.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Next preparation batch</h3>
          {nextBackfillSample.length ? (
            <div className="longterm-mini-list">
              {nextBackfillSample.map((item) => (
                <div key={`${item.code}-${item.reason}`} className="longterm-mini-row">
                  <strong>{item.name || item.code}</strong>
                  <span>{`${item.code} - ${displayDailyCacheReasonLabel(item.reason)} - ${item.taxonomy_ready ? "taxonomy ready" : "taxonomy review needed"}`}</span>
                  {item.readiness_status || item.next_action ? <span>{displayBackfillActionLabel(item.next_action || item.readiness_status)}</span> : null}
                  {item.score_entry_blockers?.length ? <span>{joinReasonCodes(item.score_entry_blockers)}</span> : null}
                </div>
              ))}
            </div>
          ) : (
            <div className="longterm-mini-row">
              <span>No queued backfill samples.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Keyword-correction samples</h3>
          {correctionSamples.length ? (
            <div className="longterm-mini-list">
              {correctionSamples.map((item) => (
                <div key={item.code} className="longterm-mini-row">
                  <strong>{item.name}</strong>
                  <span>{`Raw group ${item.raw_group} - corrected sector ${displayIndustryLabel(item.corrected_sector)}`}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="longterm-mini-row">
              <span>No keyword-correction samples.</span>
            </div>
          )}
        </section>
      </div>
    </section>
  );
}
