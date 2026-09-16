import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { connectAccountApi, fetchAccountAuthStatus, logoutAccountSession, openAccountWindow, prepareAccountSession, refreshAccountOverview, resetAccountSession } from "../../api/accountApi";
import { fetchAutoTradeControlState, fetchAutoTradeSummary, refreshAutoTradeScan, setContextBrakeEnabled, startAutoTrade, stopAutoTrade } from "../../api/autotradeApi";
import { configureGatewayLiveOrders, fetchGatewayStatus } from "../../api/gatewayApi";
import { fetchLongTermBoard } from "../../api/longtermApi";
import { fetchLongTermEngineState, runLongTermCloseCycle, runLongTermNextSessionOrders, startLongTermEngine, stopLongTermEngine } from "../../api/longtermApi";
import { WorkspaceMetaPanel } from "@shared/components/WorkspaceMetaPanel";
import { ScannerResultsTable } from "@shared/components/ScannerResultsTable";
import { WorkspaceSection } from "@shared/components/WorkspaceSection";
import { WorkspaceSectionHeader } from "@shared/components/WorkspaceSectionHeader";
import { WorkspaceTabBar } from "@shared/components/WorkspaceTabBar";
import { DAILY_LEAD_LAG_SCORE_VERSION } from "@shared/utils/dailyLeadLagScore";
import { EmptyState } from "../../components/common/EmptyState";
import { Panel } from "../../components/common/Panel";
import { StatusBadge } from "../../components/common/StatusBadge";
import type { AccountOverview } from "../../types/account";
import type {
  AutoTradeAnomalyRiskWeights,
  AutoTradeCandidate,
  AutoTradeMode,
  AutoTradePublicWebRefresh,
  AutoTradeScanPublishMode,
  AutoTradeScanRefreshDetail,
  AutoTradeScoreWeights,
  AutoTradeSummary,
  AutoTradeState,
  OrderRow,
  PositionRow,
} from "../../types/autotrade";
import type { GatewayStatus } from "../../types/gateway";
import type { LongTermBoard, LongTermEngineState } from "../../types/longterm";
import { compactAccountRef } from "../../utils/autotradeAccountRef";
import { getAutoTradeOperatorSummary } from "../../utils/autotradeOperatorSummary";
import { getAutoTradeScanStatusMeta } from "../../utils/autotradeScanStatus";
import { localizeSystemReason } from "../../utils/localizeSystemReason";
import { LongTermEnginePanel } from "./LongTermEnginePanel";
import { PortfolioFundingOverview } from "./PortfolioFundingOverview";

type AutoTradeTab = "watch" | "recommendations" | "buyReview" | "blocked" | "positions" | "orders";
type BusyAction = "connect" | "prepare" | "window" | "refresh" | "reset" | "logout" | "scan" | "start" | "stop" | "liveOrders" | "longtermStart" | "longtermStop" | "longtermClose" | "longtermOrders";
type ManualStatusAction = "account" | "all";
type BadgeTone = "danger" | "warning" | "positive" | "muted" | "info";
type ControlMode = "real";
type CandidateTier = "ready" | "priority" | "monitor" | "blocked";
type WatchLevel = "entry-window" | "near-entry" | "active" | "tight" | "exit" | "passive" | "blocked";
type ScanPublishMode = "append" | "replace";
const ACTIVE_ENGINE_STATES = new Set(["INIT_DATA_LOADING", "ACCOUNT_SYNCING", "BUILDING_SNAPSHOT", "PRICE_WARMUP", "READY", "RUNNING", "PAUSED"]);
const AUTOTRADE_BUSY_POLL_MS = 1_500;
const AUTOTRADE_HEARTBEAT_ACTIVE_POLL_MS = 2_500;
const AUTOTRADE_SUMMARY_BUSY_POLL_MS = 5_000;
const AUTOTRADE_SUMMARY_ACTIVE_POLL_MS = 30_000;
const AUTOTRADE_IDLE_POLL_MS = 10_000;
const AUTOTRADE_SUMMARY_IDLE_POLL_MS = 90_000;
const AUTOTRADE_CONTROL_STATE_FIELDS = [
  "generated_at",
  "engine_state",
  "is_engine_active",
  "mode",
  "last_updated_at",
  "cycle_count",
  "context_brake_enabled",
  "live_watch_set",
  "context_feed_status",
  "context_feed_reason",
  "context_watch_count",
  "context_live_count",
  "last_cycle_status",
  "last_cycle_at",
  "last_cycle_error",
  "cycle_stalled",
  "cycle_stalled_reason",
  "cycle_stalled_for_seconds",
  "cycle_stall_threshold_seconds",
  "new_buys_paused",
  "sell_only",
  "new_buys_paused_reason",
  "new_buys_paused_updated_at",
  "new_buys_paused_updated_by",
] as const satisfies ReadonlyArray<keyof AutoTradeState>;
const DEFAULT_CANDIDATE_SCORE_WEIGHTS: AutoTradeScoreWeights = {
  lead_lag: 45,
  chart_type: 10,
  trend_structure: 30,
  quality: 15,
};
const DEFAULT_ANOMALY_RISK_WEIGHTS: AutoTradeAnomalyRiskWeights = {
  max_penalty: 10,
};

type DerivedCandidate = AutoTradeCandidate & {
  tier: CandidateTier;
  tierLabel: string;
  tierTone: BadgeTone;
  watchLevel: WatchLevel;
  watchLabel: string;
  watchTone: BadgeTone;
  inEntryWindow: boolean;
  nearEntryWindow: boolean;
  actionable: boolean;
  currentGapPct: number | null;
};

type ControlButtonState = {
  enabled: boolean;
  reason: string;
};

type ControlSurfaceState = {
  label: string;
  summary: string;
  start: ControlButtonState;
  stop: ControlButtonState;
  safetyMessages: string[];
};

type StageCard = {
  label: string;
  value: string;
  tone: BadgeTone;
  detail: string;
  chips?: Array<{ label: string; tone: BadgeTone }>;
  actionKey?: "connection" | "account" | "scan" | "liveOrders";
};

type AccountFlowStage = StageCard & {
  blocking: boolean;
};

type ContextRiskSummary = {
  label: string;
  tone: BadgeTone;
  headline: string;
  helperText: string;
  maxScore: number | null;
  averageScore: number | null;
  tightCount: number;
  exitCount: number;
  precloseReadyCount: number;
  candidateCount: number;
  scoredCount: number;
  leaderScore: number | null;
  breadthScore: number | null;
  marketScore: number | null;
  topRiskName: string;
  stale: boolean;
  enabled: boolean;
};

type ScanRefreshScope = "skip" | "partial" | "full";

const DEFAULT_GATEWAY_MAX_ORDER_QTY = 10_000;
const DEFAULT_GATEWAY_MAX_ORDER_VALUE = 1_500_000;
const LIVE_ORDER_GATEWAY_BLOCKER = "External Kiwoom Gateway live order submission is not enabled.";

function normalizeScoreWeights(value?: Partial<AutoTradeScoreWeights> | null): AutoTradeScoreWeights {
  const next = {
    lead_lag: Number.isFinite(value?.lead_lag) ? Number(value?.lead_lag) : DEFAULT_CANDIDATE_SCORE_WEIGHTS.lead_lag,
    chart_type: Number.isFinite(value?.chart_type) ? Number(value?.chart_type) : DEFAULT_CANDIDATE_SCORE_WEIGHTS.chart_type,
    trend_structure: Number.isFinite(value?.trend_structure) ? Number(value?.trend_structure) : DEFAULT_CANDIDATE_SCORE_WEIGHTS.trend_structure,
    quality: Number.isFinite(value?.quality) ? Number(value?.quality) : DEFAULT_CANDIDATE_SCORE_WEIGHTS.quality,
  };
  return {
    lead_lag: Math.max(0, Math.min(100, Math.round(next.lead_lag))),
    chart_type: Math.max(0, Math.min(100, Math.round(next.chart_type))),
    trend_structure: Math.max(0, Math.min(100, Math.round(next.trend_structure))),
    quality: Math.max(0, Math.min(100, Math.round(next.quality))),
  };
}

function normalizeAnomalyRiskWeights(value?: Partial<AutoTradeAnomalyRiskWeights> | null): AutoTradeAnomalyRiskWeights {
  return {
    max_penalty: Math.max(0, Math.min(10, Number(value?.max_penalty ?? 10))),
  };
}

function anomalyWeightsKey(weights?: Partial<AutoTradeAnomalyRiskWeights> | null) {
  const safe = normalizeAnomalyRiskWeights(weights);
  return safe.max_penalty.toFixed(1);
}

function premarketPolicyStatusLabel(status?: string | null, fallbackUsed = false) {
  if (fallbackUsed || status === "fallback_ready" || status === "fallback_preview") return "안전 기본값 준비";
  if (status === "ready") return "엔진 적용 확인 중";
  if (status === "automatic_preview") return "장전 자동 설정 미리보기";
  if (status === "blocked_readiness") return "계좌·시장 준비 대기";
  if (status === "config_error") return "설정 검증 실패";
  return "상태 확인 중";
}

function weightOptimizationStatusLabel(status?: string | null, runtimeApplied = false) {
  if (
    status === "runtime_profile_applied"
    || status === "already_active_profile"
    || status === "runtime_consumers_restored"
  ) return runtimeApplied ? "런타임 프로필 적용 완료" : "엔진 적용 확인 중";
  if (status === "ok") return "검증 완료";
  if (status === "running") return "시뮬레이션 실행 중";
  if (status === "staged") return "다음 장 적용 대기";
  if (status === "held_fixed") return "안전 기준 유지";
  if (status === "failed") return "시뮬레이션 실패";
  return "실행 기록 대기";
}

function weightOptimizationReasonLabel(reason?: string | null) {
  const labels: Record<string, string> = {
    simulation_not_eligible_for_live_weight_promotion: "검증 기준 미충족",
    simulation_weight_optimization_failed: "시뮬레이션 오류",
    auto_simulation_provenance_not_live_eligible: "검증 출처 미충족",
  };
  return reason ? labels[reason] || localizeReason(reason) : "";
}

function premarketFallbackReasonLabel(reason: string) {
  const labels: Record<string, string> = {
    profile_fresh: "주간 프로필 최신성",
    market_data_fresh: "시장 데이터 최신성",
    account_equity_ready: "계좌 기준금액",
    position_snapshot_ready: "보유현황",
  };
  return labels[reason] || localizeReason(reason);
}

function regimeLabel(value?: string | null) {
  if (value === "risk_off") return "신규매수 중단";
  if (value === "good") return "강한 운용";
  if (value === "neutral") return "중립 운용";
  return "방어 운용";
}

function longtermRebalanceLabel(value?: string | null) {
  const normalized = String(value || "").trim().toLowerCase();
  if (normalized.includes("daily_close_review_next_session_execution")) return "매일 종가 점검";
  if (normalized.includes("daily_close_watch_only")) return "매일 종가 관찰";
  if (normalized.includes("monthly")) return "월간 종가";
  if (normalized.includes("quarterly")) return "분기 종가";
  return normalized ? normalized.replace(/_/g, " ") : "종가 재평가형";
}

function weightsLabel(weights?: Partial<AutoTradeScoreWeights> | null) {
  const safe = normalizeScoreWeights(weights);
  return `선행·후행 ${safe.lead_lag} · 차트 ${safe.chart_type} · 추세·위치 ${safe.trend_structure} · 품질 ${safe.quality}`;
}

function formatNumber(value?: number | null, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  return new Intl.NumberFormat("ko-KR", { maximumFractionDigits: digits }).format(value);
}

function mergeAutoTradeControlState(summaryState: AutoTradeState, controlState: AutoTradeState | null) {
  if (!controlState) return summaryState;
  const controlOverlay = Object.fromEntries(
    AUTOTRADE_CONTROL_STATE_FIELDS.flatMap((field) => (
      controlState[field] === undefined ? [] : [[field, controlState[field]]]
    )),
  ) as Partial<AutoTradeState>;
  return { ...summaryState, ...controlOverlay };
}

function formatSignedNumber(value?: number | null, digits = 0) {
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  const prefix = value > 0 ? "+" : "";
  return `${prefix}${formatNumber(value, digits)}`;
}

function normalizedPositionPercent(row: PositionRow) {
  const raw = row.unrealized_pct;
  if (raw === null || raw === undefined || Number.isNaN(raw)) return null;
  const derived =
    row.current_price !== null && row.current_price !== undefined && row.avg_price > 0
      ? ((row.current_price - row.avg_price) / row.avg_price) * 100
      : null;
  const scaled = raw / 100;
  if (
    derived !== null &&
    Math.abs(raw) > 100 &&
    Math.abs(scaled - derived) <= Math.max(1.5, Math.abs(derived) * 0.3)
  ) {
    return scaled;
  }
  if (derived !== null && Math.abs(raw) > 300) return derived;
  return raw;
}

function formatPositionPercent(row: PositionRow) {
  const value = normalizedPositionPercent(row);
  return value === null ? "--" : `${formatSignedNumber(value, 2)}%`;
}

function positionProfitSummary(row: PositionRow) {
  const percent = formatPositionPercent(row);
  const profit = formatSignedNumber(row.unrealized_pnl, 0);
  const parts = [percent, profit].filter((value) => value !== "--");
  return parts.length ? parts.join(" · ") : "--";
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

function scanRefreshScopeLabel(scope?: ScanRefreshScope | null) {
  switch (scope) {
    case "skip":
      return null;
    case "partial":
      return "부분 스캔";
    case "full":
      return "전체 스캔";
    default:
      return null;
  }
}

function scanRefreshScopeHeadline(scope?: ScanRefreshScope | null) {
  if (scope === "skip") {
    return null;
  }
  return scanRefreshScopeLabel(scope);
}

function scanRefreshReasonLabel(reason?: string | null) {
  switch (reason) {
    case "fresh_snapshot":
      return null;
    case "target_is_subset_of_full_universe":
      return "부분 스캔";
    case "target_matches_full_universe":
      return "전체 스캔";
    default:
      return null;
  }
}

function normalizeScanPublishMode(mode?: AutoTradeScanPublishMode | null): ScanPublishMode | null {
  if (mode === "append" || mode === "replace") return mode;
  return null;
}

function scanRefreshPublishModeLabel(mode?: AutoTradeScanPublishMode | null, scope?: ScanRefreshScope | null) {
  const normalized = normalizeScanPublishMode(mode);
  if (normalized === "append") return "append 반영";
  if (normalized === "replace") {
    return scope === "full" ? "풀 재구성" : "스냅샷 교체";
  }
  return null;
}

function scanPublicWebRefreshLabel(refresh?: AutoTradePublicWebRefresh | null) {
  switch (refresh?.status) {
    case "ok":
      return "웹 반영 완료";
    case "failed":
      return "웹 반영 실패";
    case "deferred":
      return "publish delayed";
    case "disabled":
      return "웹 반영 꺼짐";
    default:
      return null;
  }
}

function scanPublicWebRefreshTone(refresh?: AutoTradePublicWebRefresh | null): BadgeTone | null {
  switch (refresh?.status) {
    case "ok":
      return "positive";
    case "failed":
      return "danger";
    case "deferred":
      return "warning";
    case "disabled":
      return "muted";
    default:
      return null;
  }
}

function formatScanRefreshTarget(scope?: ScanRefreshScope | null, targetCount?: number | null, fullCount?: number | null) {
  if (targetCount === null || targetCount === undefined || Number.isNaN(targetCount) || targetCount <= 0) return null;
  if (
    scope === "partial" &&
    fullCount !== null &&
    fullCount !== undefined &&
    Number.isFinite(fullCount) &&
    fullCount > targetCount
  ) {
    return `대상 ${formatNumber(targetCount, 0)} / ${formatNumber(fullCount, 0)}종목`;
  }
  return `대상 ${formatNumber(targetCount, 0)}종목`;
}

function formatScanRefreshCounts(cachedCount?: number | null, requeryCount?: number | null) {
  const parts: string[] = [];
  if (cachedCount !== null && cachedCount !== undefined && Number.isFinite(cachedCount) && cachedCount > 0) {
    parts.push(`신선 캐시 ${formatNumber(cachedCount, 0)}종목`);
  }
  if (requeryCount !== null && requeryCount !== undefined && Number.isFinite(requeryCount) && requeryCount > 0) {
    parts.push(`재조회 ${formatNumber(requeryCount, 0)}종목`);
  }
  return parts.length ? parts.join(" · ") : null;
}

function scanRefreshIssueLabel(reason?: string | null) {
  switch (reason) {
    case "scan_refresh_blocked_engine_active":
      return "갱신 차단";
    case "start_scan_refresh_cooldown":
      return "갱신 대기";
    case "start_scan_refresh_in_progress":
      return "갱신 진행";
    case "start_scan_refresh_interrupted":
      return "갱신 중단";
    case "start_scan_refresh_failed":
      return "갱신 실패";
    case "start_scan_refresh_still_stale":
      return "갱신 확인";
    default:
      return null;
  }
}

function scanRefreshIssueDetail(result?: AutoTradeScanRefreshDetail | null, fallbackError?: string | null) {
  const reason = typeof result?.reason === "string" ? result.reason : null;
  const label = scanRefreshIssueLabel(reason);
  if (!label) return null;
  const detailSource =
    result?.error ||
    (reason === "start_scan_refresh_still_stale" ? result?.scan_blocker : null) ||
    fallbackError ||
    reason;
  const detail = localizeSystemReason(detailSource);
  const reasonText = localizeSystemReason(reason);
  if (detail && detail !== reasonText) return `${label}: ${detail}`;
  return `${label}: ${reasonText || label}`;
}

function localizeReason(value?: string | null) {
  value = value ?? "";
  const localized = localizeSystemReason(value);
  const normalized = (localized || value).trim();
  if (normalized === "Kiwoom real backend is unavailable in this runtime.") return "실거래 백엔드 미연결";
  if (normalized === "Stop loss is required.") return "손절 기준 필요";
  if (normalized === "Stop loss must be below the current price.") return "손절가가 현재가보다 낮아야 합니다.";
  return localized;
}

function normalizeMode(mode?: string | null): AutoTradeMode {
  if (mode === "real") return "real";
  if (mode === "paper") return "real";
  return "readonly";
}

function firstBoolean(...values: Array<unknown>): boolean | undefined {
  for (const value of values) {
    if (typeof value === "boolean") return value;
  }
  return undefined;
}

function firstText(...values: Array<unknown>): string | undefined {
  for (const value of values) {
    if (typeof value === "string" && value.trim()) return value.trim();
  }
  return undefined;
}

function compactReason(value?: string | null, fallback = "조건 확인 중") {
  const localized = localizeReason(value) || fallback;
  const primary = localized
    .split(/\s*\/\s*/)
    .map((part) => part.trim())
    .filter(Boolean)[0];
  const text = primary || fallback;
  return text.length > 86 ? `${text.slice(0, 83)}...` : text;
}

function getErrorMessage(error: unknown) {
  if (typeof error === "string" && error.trim()) return error;
  if (error instanceof Error && error.message) return error.message;
  return "요청 처리에 실패했습니다.";
}

function isExternalGatewayDisconnected(account?: AccountOverview | null) {
  return account?.source === "external_session_gateway" && account?.auth_status === "disconnected";
}

function disconnectedAccountLabel(account?: AccountOverview | null) {
  return isExternalGatewayDisconnected(account) ? "Gateway 연결 끊김" : "로그인 필요";
}

function disconnectedAccountDetail(account?: AccountOverview | null) {
  return isExternalGatewayDisconnected(account) ? "Gateway 상태 확인" : "키움 로그인";
}

function accountSummary(account?: AccountOverview | null) {
  switch (account?.auth_status) {
    case "ready":
      return "준비 완료";
    case "simulation":
      return "모의 차단";
    case "connected":
      return "계좌";
    case "needs_password":
      return "비번 입력";
    case "error":
      return localizeReason(account?.last_error) || "인증 오류";
    default:
      return disconnectedAccountLabel(account);
  }
}

function credentialSourceLabel(account?: AccountOverview | null) {
  if (!account) return "--";
  if (account.credential_source === "runtime") return "임시 적용";
  if (account.credential_source === "env") return "환경 변수";
  return "없음";
}

function modeLabel(mode: AutoTradeMode) {
  if (mode === "real") return "실거래";
  return "조회 전용";
}

function normalizeCandidateTier(row: AutoTradeCandidate, inEntryWindow: boolean): CandidateTier {
  const value = row.candidate_tier?.toLowerCase().replace(/_/g, "-");
  if (value === "ready" || value === "priority" || value === "monitor" || value === "blocked") return value;
  if (row.block_reason) return "blocked";
  const runtimeNow = (row.runtime_execution_status || row.execution_status) === "now";
  const actionable = row.actionable ?? (Boolean(row.preflight_ready) && runtimeNow);
  if (actionable || (Boolean(row.preflight_ready) && inEntryWindow)) return "ready";
  if (runtimeNow || inEntryWindow || Boolean(row.preflight_ready) || (row.total_score ?? 0) >= 70 || (row.risk_reward_1 ?? 0) >= 2) {
    return "priority";
  }
  return "monitor";
}

function normalizeWatchLevel(row: AutoTradeCandidate, nearEntryWindow: boolean, inEntryWindow: boolean, tier: CandidateTier): WatchLevel {
  const value = row.watch_level?.toLowerCase().replace(/_/g, "-");
  if (value === "fast") return "entry-window";
  if (value === "medium") return "active";
  if (value === "slow") return nearEntryWindow ? "near-entry" : "passive";
  if (value === "watch-tight" || value === "tight") return "tight";
  if (value === "watch-exit" || value === "exit") return "exit";
  if (value === "none") return tier === "blocked" ? "blocked" : "passive";
  if (value === "entry-window" || value === "near-entry" || value === "active" || value === "passive" || value === "blocked") return value;
  if (tier === "blocked") return "blocked";
  if (inEntryWindow) return "entry-window";
  if (nearEntryWindow) return "near-entry";
  if (tier === "ready" || tier === "priority") return "active";
  return "passive";
}

function tierMeta(tier: CandidateTier): Pick<DerivedCandidate, "tierLabel" | "tierTone"> {
  switch (tier) {
    case "ready":
      return { tierLabel: "엔진 통과", tierTone: "positive" };
    case "priority":
      return { tierLabel: "감시", tierTone: "info" };
    case "blocked":
      return { tierLabel: "차단", tierTone: "danger" };
    default:
      return { tierLabel: "감시", tierTone: "muted" };
  }
}

function watchMeta(level: WatchLevel): Pick<DerivedCandidate, "watchLabel" | "watchTone"> {
  switch (level) {
    case "entry-window":
      return { watchLabel: "진입", watchTone: "positive" };
    case "near-entry":
      return { watchLabel: "근처", watchTone: "warning" };
    case "active":
      return { watchLabel: "집중", watchTone: "info" };
    case "tight":
      return { watchLabel: "추격", watchTone: "warning" };
    case "exit":
      return { watchLabel: "익절", watchTone: "danger" };
    case "blocked":
      return { watchLabel: "제외", watchTone: "danger" };
    default:
      return { watchLabel: "기본", watchTone: "muted" };
  }
}

function tradeSetupLabel(value?: string | null) {
  switch (value) {
    case "breakout":
      return "돌파";
    case "pullback":
      return "눌림";
    case "rebound":
      return "반등";
    case "breakdown_follow":
      return "이탈";
    default:
      return value || "";
  }
}

function executionStateLabel(value?: string | null) {
  switch (value) {
    case "now":
      return "검토";
    case "wait":
      return "대기";
    case "chase_forbidden":
      return "추격 금지";
    default:
      return value || "--";
  }
}

function candidatePriceSourceLabel(row: DerivedCandidate) {
  switch (String(row.price_source || "").toLowerCase()) {
    case "live":
      return "LIVE";
    case "snapshot":
      return "SNAPSHOT";
    case "position_cache":
      return "POSITION";
    default:
      return "가격";
  }
}

function candidateWhy(row: DerivedCandidate) {
  const executionReason = (row as DerivedCandidate & { trade_plan?: { execution_reason?: string | null } }).trade_plan?.execution_reason;
  return compactReason(executionReason || row.watch_reason || row.reason || row.warning_text || row.block_reason, "근거");
}

function candidateRestriction(row: DerivedCandidate) {
  if (row.block_reason) return localizeReason(row.block_reason);
  if (row.preflight_blockers?.length) return localizeReason(row.preflight_blockers[0]);
  if (row.warning_text) return localizeReason(row.warning_text);
  if (!row.actionable && row.execution_status === "wait") return "대기";
  if (!row.actionable && row.execution_status === "chase_forbidden") return "추격 금지";
  if (row.actionable) return "제한 없음";
  return "감시";
}

function candidatePrecloseLabel(row: DerivedCandidate) {
  const score = row.preclose_entry_score != null ? ` ${formatNumber(row.preclose_entry_score, 0)}점` : "";
  if (row.preclose_entry_ready) return `막판${score}`;
  if (row.preclose_entry_score != null) return `막판${score}`;
  return "";
}

function candidateEntrySummary(row: DerivedCandidate) {
  return `${formatNumber(row.suggested_position_pct, 1)}% · RR ${formatNumber(row.risk_reward_1, 2)}`;
}

function candidateTargetSummary(row: DerivedCandidate) {
  const target1 = row.target_1 != null ? formatNumber(row.target_1, 0) : null;
  const target2 = row.target_2 != null ? formatNumber(row.target_2, 0) : null;
  if (target1 && target2) return `익절 ${target1}/${target2}`;
  if (target1) return `익절 ${target1}`;
  if (target2) return `익절 ${target2}`;
  return "";
}

function candidateStatusSummary(row: DerivedCandidate) {
  const price = row.current_price != null && !Number.isNaN(row.current_price) ? formatNumber(row.current_price, 0) : null;
  const gap = row.currentGapPct != null && !Number.isNaN(row.currentGapPct)
    ? `${formatSignedNumber(row.currentGapPct, 2)}%`
    : null;
  return [price, gap].filter((value): value is string => Boolean(value) && value !== "--").join(" · ");
}

function candidateGroupLiveLabel(row: DerivedCandidate) {
  switch (String(row.group_live_signal || "").toUpperCase()) {
    case "GROUP_SURGE":
      return "그룹 급등";
    case "GROUP_BUILDING":
      return "그룹 강화";
    case "GROUP_BREAKDOWN":
      return "그룹 붕괴";
    case "GROUP_WEAKENING":
      return "그룹 약화";
    default:
      return "";
  }
}

function candidateGroupExposureSummary(row: DerivedCandidate) {
  const total = row.current_group_count;
  const pending = row.pending_buy_group_count;
  if ((total == null || Number.isNaN(total)) && (pending == null || Number.isNaN(pending))) return "";
  const totalLabel = total != null && !Number.isNaN(total) ? `그룹 노출 ${formatNumber(total, 0)}` : "";
  const pendingLabel = pending != null && !Number.isNaN(pending) && pending > 0 ? `예정 ${formatNumber(pending, 0)}` : "";
  return [totalLabel, pendingLabel].filter(Boolean).join(" · ");
}

function candidateWatchReason(row: DerivedCandidate) {
  if (!row.watch_reason) return "";
  const watchReason = compactReason(row.watch_reason, "");
  if (!watchReason) return "";
  return watchReason === candidateWhy(row) ? "" : watchReason;
}

function candidateReasonLine(row: DerivedCandidate) {
  const why = candidateWhy(row);
  const watchReason = candidateWatchReason(row);
  const groupExposure = candidateGroupExposureSummary(row);
  return [why, watchReason, groupExposure].filter(Boolean).join(" · ");
}

function candidateReasonDetail(row: DerivedCandidate) {
  const anomalyPenalty = typeof row.anomaly_risk_penalty === "number" && Number.isFinite(row.anomaly_risk_penalty)
    ? `공매도·대차 감점 -${formatNumber(row.anomaly_risk_penalty, 1)}점`
    : null;
  return joinDistinctLabels(candidateReasonLine(row), compactReason(row.group_live_reason, ""), anomalyPenalty);
}

function candidateReasonSummary(row: DerivedCandidate) {
  return joinDistinctLabels(
    row.tierLabel,
    row.watchLabel !== row.tierLabel ? row.watchLabel : null,
    candidateGroupLiveLabel(row),
    candidatePriceSourceLabel(row) !== "LIVE" ? candidatePriceSourceLabel(row) : null,
  );
}

function candidateEntryDetail(row: DerivedCandidate) {
  return joinDistinctLabels(candidatePrecloseLabel(row), candidateEntrySummary(row));
}

function averageMetric(rows: DerivedCandidate[], key: keyof DerivedCandidate) {
  const values = rows.map((row) => row[key]).filter((value): value is number => typeof value === "number" && Number.isFinite(value));
  if (!values.length) return null;
  return values.reduce((sum, value) => sum + value, 0) / values.length;
}

function summarizeContextRisk(rows: DerivedCandidate[], stale: boolean, enabled: boolean): ContextRiskSummary {
  const scoredRows = rows.filter((row) => typeof row.context_weakening_score === "number" && Number.isFinite(row.context_weakening_score));
  const maxRow = scoredRows.reduce<DerivedCandidate | null>((current, row) => {
    if (!current) return row;
    return (row.context_weakening_score ?? 0) > (current.context_weakening_score ?? 0) ? row : current;
  }, null);
  const maxScore = maxRow?.context_weakening_score ?? null;
  const averageScore = scoredRows.length ? scoredRows.reduce((sum, row) => sum + (row.context_weakening_score ?? 0), 0) / scoredRows.length : null;
  const tightCount = rows.filter((row) => row.watchLevel === "tight").length;
  const exitCount = rows.filter((row) => row.watchLevel === "exit").length;
  const precloseReadyCount = rows.filter((row) => row.preclose_entry_ready).length;

  if (!enabled) {
    return {
      label: "OFF",
      tone: "muted",
      headline: "방어 비활성",
      helperText: "점수",
      maxScore,
      averageScore,
      tightCount,
      exitCount,
      precloseReadyCount,
      candidateCount: rows.length,
      scoredCount: scoredRows.length,
      leaderScore: averageMetric(scoredRows, "group_leader_weakness_score"),
      breadthScore: averageMetric(scoredRows, "group_breadth_weakness_score"),
      marketScore: averageMetric(scoredRows, "market_risk_off_score"),
      topRiskName: maxRow?.name || maxRow?.code || "--",
      stale,
      enabled,
    };
  }

  if (stale) {
    const missingCtx = rows.length > 0 && scoredRows.length === 0;
    return {
      label: missingCtx ? "대기" : "보류",
      tone: "warning",
      headline: missingCtx ? "점수" : "참고",
      helperText: missingCtx
        ? "집계"
        : "참고",
      maxScore,
      averageScore,
      tightCount,
      exitCount,
      precloseReadyCount,
      candidateCount: rows.length,
      scoredCount: scoredRows.length,
      leaderScore: averageMetric(scoredRows, "group_leader_weakness_score"),
      breadthScore: averageMetric(scoredRows, "group_breadth_weakness_score"),
      marketScore: averageMetric(scoredRows, "market_risk_off_score"),
      topRiskName: maxRow?.name || maxRow?.code || "--",
      stale,
      enabled,
    };
  }

  if (!rows.length || maxScore === null) {
    return {
      label: "데이터 대기",
      tone: "muted",
      headline: "위험 대기",
      helperText: "집계",
      maxScore,
      averageScore,
      tightCount,
      exitCount,
      precloseReadyCount,
      candidateCount: rows.length,
      scoredCount: scoredRows.length,
      leaderScore: null,
      breadthScore: null,
      marketScore: null,
      topRiskName: "--",
      stale,
      enabled,
    };
  }

  if (maxScore >= 70 || exitCount > 0) {
    return {
      label: "익절",
      tone: "danger",
      headline: "위험",
      helperText: "보유",
      maxScore,
      averageScore,
      tightCount,
      exitCount,
      precloseReadyCount,
      candidateCount: rows.length,
      scoredCount: scoredRows.length,
      leaderScore: averageMetric(scoredRows, "group_leader_weakness_score"),
      breadthScore: averageMetric(scoredRows, "group_breadth_weakness_score"),
      marketScore: averageMetric(scoredRows, "market_risk_off_score"),
      topRiskName: maxRow?.name || maxRow?.code || "--",
      stale,
      enabled,
    };
  }

  if (maxScore >= 50 || tightCount > 0) {
    return {
      label: "추격",
      tone: "warning",
      headline: "신규위험",
      helperText: "신규",
      maxScore,
      averageScore,
      tightCount,
      exitCount,
      precloseReadyCount,
      candidateCount: rows.length,
      scoredCount: scoredRows.length,
      leaderScore: averageMetric(scoredRows, "group_leader_weakness_score"),
      breadthScore: averageMetric(scoredRows, "group_breadth_weakness_score"),
      marketScore: averageMetric(scoredRows, "market_risk_off_score"),
      topRiskName: maxRow?.name || maxRow?.code || "--",
      stale,
      enabled,
    };
  }

  return {
    label: "정상",
    tone: "positive",
    headline: "안정",
      helperText: "낮음",
    maxScore,
    averageScore,
    tightCount,
    exitCount,
    precloseReadyCount,
    candidateCount: rows.length,
    scoredCount: scoredRows.length,
    leaderScore: averageMetric(scoredRows, "group_leader_weakness_score"),
    breadthScore: averageMetric(scoredRows, "group_breadth_weakness_score"),
    marketScore: averageMetric(scoredRows, "market_risk_off_score"),
    topRiskName: maxRow?.name || maxRow?.code || "--",
    stale,
    enabled,
  };
}

function positionExitPlan(row: PositionRow) {
  if (row.current_price != null && row.stop_loss != null && row.current_price <= row.stop_loss) {
    return "손절";
  }
  if (row.current_price != null && row.target_2 != null && row.current_price >= row.target_2) {
    return "익절2";
  }
  if (!row.partial_taken && row.current_price != null && row.target_1 != null && row.current_price >= row.target_1) {
    return "익절1";
  }
  return "보유";
}

function positionExitPlanDetail(row: PositionRow) {
  const plan = positionExitPlan(row);
  const stopLoss = formatNumber(row.stop_loss, 0);
  const target1 = formatNumber(row.target_1, 0);
  const target2 = formatNumber(row.target_2, 0);

  if (plan === "손절") {
    return `익절 ${target1}/${target2}`;
  }

  if (plan === "익절1") {
    return `손절 ${stopLoss} · 익절2 ${target2}`;
  }

  if (plan === "익절2") {
    return `손절 ${stopLoss}`;
  }

  return `손절 ${stopLoss} · 익절 ${target1}/${target2}`;
}

function positionHoldingSummary(row: PositionRow) {
  const qty = typeof row.qty === "number" && Number.isFinite(row.qty) ? row.qty : null;
  const sellableQty =
    typeof row.sellable_qty === "number" && Number.isFinite(row.sellable_qty) ? row.sellable_qty : qty;
  const avgPrice = formatNumber(row.avg_price, 0);

  if (qty !== null && sellableQty !== null && sellableQty === qty) {
    return `평단 ${avgPrice}`;
  }

  return `가능 ${formatNumber(sellableQty, 0)} · 평단 ${avgPrice}`;
}

function compactOrderRef(value: string | null | undefined) {
  if (!value) return "";
  const trimmed = value.trim();
  if (!trimmed) return "";
  return trimmed.length > 8 ? trimmed.slice(-8) : trimmed;
}

function compactActionLabel(label: string) {
  const normalized = label.trim();
  switch (normalized) {
    case "실주문 활성화":
      return "활성화";
    case "실주문 비활성화":
      return "비활성화";
    case "실주문 활성화 중...":
      return "활성...";
    case "실주문 비활성화 중...":
      return "비활성...";
    case "실서버 전환":
      return "전환";
    case "실서버 로그인":
    case "키움 로그인":
    case "다시 로그인":
      return "로그인";
    case "Gateway 콘솔 열기":
      return "열기";
    case "Gateway 확인":
    case "Gateway 상태 확인":
      return "확인";
    case "현금 조회":
    case "로그인 후 현금":
      return "조회";
    case "현금 조회...":
      return "조회...";
    case "스캔 갱신":
      return "갱신";
    case "스캔 갱신 중...":
      return "갱신...";
    case "세션 초기화":
      return "초기화";
    case "초기화...":
      return "초기화...";
    case "비번 수정":
      return "수정";
    case "비번 창":
      return "창";
    default:
      return normalized;
  }
}

function candidateSignalState(row: DerivedCandidate): string {
  if (row.signal_state) return row.signal_state;
  if (row.tier === "blocked") return "BREAKDOWN";
  if (row.tier === "ready" || row.tier === "priority") return "BULLISH_CANDIDATE";
  return "NEUTRAL";
}

function renderResponsiveActionLabel(label: string) {
  const compact = compactActionLabel(label);
  if (!compact || compact === label) return <span className="matrix-action-label-fallback">{label}</span>;
  return (
    <>
      <span className="matrix-action-label-full">{label}</span>
      <span className="matrix-action-label-short" aria-hidden="true">
        {compact}
      </span>
    </>
  );
}

function orderReferenceLabel(row: OrderRow) {
  if (row.original_order_no && row.original_order_no !== row.order_no && row.original_order_no !== row.order_id) {
    return `원주문 ${compactOrderRef(row.original_order_no)}`;
  }
  const ref = row.order_id || row.order_no || row.original_order_no || "";
  return ref ? `주문 ${compactOrderRef(ref)}` : "";
}

function orderFillSummary(row: OrderRow) {
  const qty = typeof row.qty === "number" && Number.isFinite(row.qty) ? row.qty : null;
  const filledQty =
    typeof row.filled_qty === "number" && Number.isFinite(row.filled_qty)
      ? row.filled_qty
      : typeof row.last_fill_qty === "number" && Number.isFinite(row.last_fill_qty)
        ? row.last_fill_qty
        : null;
  const remainingQty =
    typeof row.remaining_qty === "number" && Number.isFinite(row.remaining_qty) ? row.remaining_qty : null;

  if (qty !== null && filledQty !== null && remainingQty !== null && qty > 0 && filledQty >= qty && remainingQty <= 0) {
    return `${formatNumber(qty, 0)}주 · 완료`;
  }

  if (remainingQty !== null && remainingQty > 0) {
    return `${formatNumber(row.filled_qty ?? row.last_fill_qty, 0)}주 · 잔량 ${formatNumber(remainingQty, 0)}`;
  }

  return `${formatNumber(row.filled_qty ?? row.last_fill_qty, 0)}주 체결`;
}

function positionActionSummary(row: PositionRow) {
  if (row.current_price != null && row.stop_loss != null && row.current_price <= row.stop_loss) {
    return "손절";
  }
  if (row.current_price != null && row.target_2 != null && row.current_price >= row.target_2) {
    return "익절2";
  }
  if (!row.partial_taken && row.current_price != null && row.target_1 != null && row.current_price >= row.target_1) {
    return "익절1";
  }
  if (row.partial_taken) {
    return "잔량";
  }
  return "보유";
}

function orderActionLabel(action?: string | null) {
  switch (action) {
    case "BUY":
      return "매수";
    case "SELL":
      return "매도";
    default:
      return action || "--";
  }
}

function runtimeTokenLabel(value?: string | null) {
  switch (String(value || "").toUpperCase()) {
    case "OPEN":
      return "보유";
    case "SYNC":
      return "동기화";
    case "FILLED":
      return "체결";
    case "PARTIAL":
      return "부분 체결";
    case "SUBMITTED":
      return "접수";
    case "CANCELED":
    case "CANCELLED":
      return "취소됨";
    case "BLOCKED":
      return "차단";
    case "WAIT":
      return "대기";
    case "SIMULATION":
    case "PAPER":
      return "모의";
    case "REAL":
      return "실거래";
    default:
      return localizeReason(value) || value || "--";
  }
}

function joinDistinctLabels(...values: Array<string | null | undefined>) {
  return values.filter((value, index, all) => value && all.indexOf(value) === index).join(" · ");
}

function overlapsSummaryText(primary: string | null | undefined, secondary: string | null | undefined) {
  const left = (primary || "").replace(/\s+/g, " ").trim();
  const right = (secondary || "").replace(/\s+/g, " ").trim();
  if (!left || !right) return false;
  return left === right || left.includes(right) || right.includes(left);
}

function trimRepeatedLeadLabel(primary: string | null | undefined, ...values: Array<string | null | undefined>) {
  const joined = joinDistinctLabels(...values);
  if (!joined) return "";
  const lead = primary?.trim();
  if (!lead) return joined;
  const parts = joined.split(" · ");
  return parts[0] === lead ? parts.slice(1).join(" · ") : joined;
}

function classifyCandidate(row: AutoTradeCandidate): DerivedCandidate {
  const currentPrice = row.current_price ?? null;
  const entryMin = row.entry_min ?? null;
  const entryMax = row.entry_max ?? null;
  const executionStatus = row.runtime_execution_status || row.execution_status;
  const actionable = row.actionable ?? (!row.block_reason && Boolean(row.preflight_ready) && executionStatus === "now");
  const inEntryWindow =
    currentPrice !== null && entryMin !== null && entryMax !== null && currentPrice >= entryMin && currentPrice <= entryMax;
  const nearEntryWindow =
    currentPrice !== null &&
    entryMin !== null &&
    entryMax !== null &&
    (Math.abs(currentPrice - entryMin) / entryMin <= 0.02 || Math.abs(currentPrice - entryMax) / entryMax <= 0.02);
  const tier = normalizeCandidateTier(row, inEntryWindow);
  const watchLevel = normalizeWatchLevel(row, nearEntryWindow, inEntryWindow, tier);
  const currentGapPct = (() => {
    if (row.distance_to_entry_pct !== null && row.distance_to_entry_pct !== undefined) return row.distance_to_entry_pct;
    if (currentPrice === null || entryMin === null || entryMax === null) return null;
    if (inEntryWindow) return 0;
    const reference = currentPrice < entryMin ? entryMin : entryMax;
    return reference > 0 ? ((currentPrice - reference) / reference) * 100 : null;
  })();

  return {
    ...row,
    ...tierMeta(tier),
    ...watchMeta(watchLevel),
    tier,
    watchLevel,
    inEntryWindow,
    nearEntryWindow,
    actionable,
    execution_status: executionStatus,
    currentGapPct,
  };
}

function sortDerivedCandidates(rows: DerivedCandidate[]) {
  const tierOrder: Record<CandidateTier, number> = { ready: 0, priority: 1, monitor: 2, blocked: 3 };
  return [...rows].sort((left, right) => {
    if (tierOrder[left.tier] !== tierOrder[right.tier]) return tierOrder[left.tier] - tierOrder[right.tier];
    return (right.total_score ?? 0) - (left.total_score ?? 0);
  });
}

function sortWatchCandidates(rows: DerivedCandidate[]) {
  const order: Record<WatchLevel, number> = {
    "entry-window": 0,
    "near-entry": 1,
    active: 2,
    tight: 3,
    exit: 4,
    passive: 5,
    blocked: 6,
  };
  return [...rows].sort((left, right) => {
    if (order[left.watchLevel] !== order[right.watchLevel]) return order[left.watchLevel] - order[right.watchLevel];
    return (right.total_score ?? 0) - (left.total_score ?? 0);
  });
}

function sortPositions(rows: PositionRow[]) {
  return [...rows].sort((left, right) => {
    if (Boolean(right.non_universe_position) !== Boolean(left.non_universe_position)) {
      return Number(Boolean(right.non_universe_position)) - Number(Boolean(left.non_universe_position));
    }
    const rightPct = normalizedPositionPercent(right) ?? Number.NEGATIVE_INFINITY;
    const leftPct = normalizedPositionPercent(left) ?? Number.NEGATIVE_INFINITY;
    if (rightPct !== leftPct) return rightPct - leftPct;
    return (right.qty ?? 0) - (left.qty ?? 0);
  });
}

function sortOrders(rows: OrderRow[]) {
  return [...rows].sort((left, right) => `${right.ts}`.localeCompare(`${left.ts}`));
}

function buildControlSurface(account: AccountOverview, state: AutoTradeState, liveStartConfirmed: boolean): ControlSurfaceState {
  const mode = normalizeMode(state.mode);
  const readiness = state.readiness;
  const engineRunning = Boolean(state.is_engine_active) || ACTIVE_ENGINE_STATES.has(String(state.engine_state || "").toUpperCase());
  const globalAvailable = firstBoolean(state.control_available);
  const globalReason = localizeReason(firstText(state.control_reason, state.unavailable_reason));
  const switchAvailable = firstBoolean(state.mode_switch_available);
  const switchReason = firstText(state.mode_switch_reason);
  const liveTradingAvailable = firstBoolean(state.live_trading_available);
  const liveTradingReason = firstText(state.live_trading_reason);
  const accountReady = account.auth_status === "ready";
  const realServerConnected = account.server_mode === "real";
  const readinessBlockers = readiness?.live_blockers || [];
  const readinessFirstBlocker = localizeReason(readinessBlockers[0]);
  const realReadinessReady = readiness?.live_ready === true && readiness?.can_start === true && readinessBlockers.length === 0;

  const startExplicit = firstBoolean(state.controls?.start?.enabled, state.controls?.start?.available, state.start_available);
  const stopExplicit = firstBoolean(state.controls?.stop?.enabled, state.controls?.stop?.available, state.stop_available);
  const realExplicit = firstBoolean(state.controls?.modes?.real?.enabled, state.controls?.modes?.real?.available, state.real_mode_available);

  const startReason = localizeReason(firstText(state.controls?.start?.reason, state.start_reason));
  const stopReason = localizeReason(firstText(state.controls?.stop?.reason, state.stop_reason));
  const realReason = localizeReason(firstText(state.controls?.modes?.real?.reason, state.real_mode_reason, switchReason, liveTradingReason));

  const start: ControlButtonState = { enabled: false, reason: "" };
  if (mode === "readonly") {
    start.reason = "실거래 전환 필요";
  } else if (engineRunning) {
    start.reason = "엔진이 이미 실행 중입니다.";
  } else if (globalAvailable === false) {
    start.reason = globalReason || "제어 연결이 현재 응답하지 않습니다.";
  } else if (startExplicit === false) {
    start.reason = startReason || "시작 조건 차단";
  } else if (mode === "real" && liveTradingAvailable === false && startExplicit !== true) {
    start.reason = liveTradingReason || "실거래 불가";
  } else if (mode === "real" && !realServerConnected) {
    start.reason = "실서버 미연결";
  } else if (mode === "real" && !accountReady) {
    start.reason = accountSummary(account);
  } else if (mode === "real" && !realReadinessReady) {
    start.reason = readinessFirstBlocker || liveTradingReason || "실거래 준비";
  } else if (mode === "real" && liveTradingAvailable !== true) {
    start.reason = liveTradingReason || "실거래 허용 확인";
  } else if (mode === "real" && !liveStartConfirmed) {
    start.reason = "시작 전 체크";
  } else {
    start.enabled = true;
    start.reason = "시작 가능";
  }

  const stop: ControlButtonState = { enabled: false, reason: "" };
  if (!engineRunning) {
    stop.reason = "엔진 이미 중지";
  } else if (globalAvailable === false) {
    stop.reason = globalReason || "제어 연결이 현재 응답하지 않습니다.";
  } else if (stopExplicit === false) {
    stop.reason = stopReason || "중지 조건 차단";
  } else {
    stop.enabled = true;
    stop.reason = "중지 가능";
  }
  const real: ControlButtonState = { enabled: false, reason: "" };
  if (mode === "real") {
    real.reason = "이미 실거래 모드입니다.";
  } else if (globalAvailable === false) {
    real.reason = globalReason || "모드 전환 경로가 현재 응답하지 않습니다.";
  } else if (switchAvailable === false || realExplicit === false) {
    real.reason = realReason || "모드 전환 불가";
  } else if (liveTradingAvailable === false) {
    real.reason = liveTradingReason || "전환 준비";
  } else if (!realServerConnected) {
    real.reason = "실서버 미연결";
  } else if (!accountReady) {
    real.reason = accountSummary(account);
  } else {
    real.enabled = true;
    real.reason = "모드 전환 가능";
  }

  const protectiveStatus = state.protective_order_status;
  const autoManagedMissingCount = protectiveStatus?.auto_managed_positions_missing_risk_levels ?? 0;
  const manualWatchMissingCount = protectiveStatus?.manual_watch_positions_missing_risk_levels ?? 0;
  const autoManagedMissingPreview = (protectiveStatus?.auto_managed_missing_risk_positions ?? []).slice(0, 3).join(", ");
  const manualWatchMissingPreview = (protectiveStatus?.manual_watch_missing_risk_positions ?? []).slice(0, 3).join(", ");
  const protectiveMessages = [
    autoManagedMissingCount > 0
      ? `자동 ${autoManagedMissingCount}건 누락${autoManagedMissingPreview ? ` · ${autoManagedMissingPreview}` : ""}`
      : "",
    manualWatchMissingCount > 0
      ? `보유 ${manualWatchMissingCount}건${manualWatchMissingPreview ? ` · ${manualWatchMissingPreview}` : ""}`
      : "",
  ];

  const safetyMessages = [
    globalReason,
    ...readinessBlockers,
    state.stop_warning,
    state.buy_gate_reason,
    state.pause_reason,
    state.last_cycle_error,
    state.last_account_sync_error,
    state.last_live_sync_error,
    ...protectiveMessages,
    ...(state.last_price_errors || []).map((item) => item.error || item.code || ""),
  ]
    .map((value) => localizeReason(value))
    .filter((value, index, array): value is string => Boolean(value) && array.indexOf(value) === index);

  if (globalAvailable === false) {
    return {
      label: "제어 경로 미사용",
      summary: globalReason || "이 화면에선 제어 불가",
      start,
      stop,
      safetyMessages,
    };
  }

  if (state.last_cycle_status === "ERROR") {
    return {
      label: "사이클 오류",
      summary: localizeReason(state.last_cycle_error) || "최근 사이클 실패",
      start,
      stop,
      safetyMessages,
    };
  }

  if (engineRunning) {
    return {
      label: "엔진 실행 중",
      summary: `${modeLabel(mode)} 엔진 실행 중`,
      start,
      stop,
      safetyMessages,
    };
  }

  if (start.enabled || real.enabled) {
    return {
      label: "시작 가능",
      summary: `${modeLabel(mode)} 시작 가능`,
      start,
      stop,
      safetyMessages,
    };
  }

  const exactBlockedLabel = start.reason.includes("계좌 재동기화")
    ? "계좌 재동기화"
    : start.reason.includes("계좌 동기화")
      ? "계좌 동기화"
      : start.reason.includes("스캔")
        ? "스캔 갱신"
        : start.reason.includes("체크")
          ? "시작 확인"
          : null;

  return {
    label: exactBlockedLabel || "실거래 준비",
    summary: firstText(start.reason, real.reason, state.live_trading_reason) || "차단 사유 확인",
    start,
    stop,
    safetyMessages,
  };
}

export function AutoTradePage() {
  const queryClient = useQueryClient();
  const verifyParams = typeof window !== "undefined" ? new URLSearchParams(window.location.search) : null;
  const verifyOpenDetail = verifyParams?.has("open_details") ?? false;
  const [activeTab, setActiveTab] = useState<AutoTradeTab>("buyReview");
  const [actionBusy, setActionBusy] = useState<BusyAction | null>(null);
  const [contextBrakePending, setContextBrakePending] = useState(false);
  const [pendingContextBrakeEnabled, setPendingContextBrakeEnabled] = useState<boolean | null>(null);
  const [manualStatusBusy, setManualStatusBusy] = useState<ManualStatusAction | null>(null);
  const [actionMessage, setActionMessage] = useState("");
  const [allowCredentialEdit, setAllowCredentialEdit] = useState(false);
  const [liveStartConfirmed, setLiveStartConfirmed] = useState(false);
  const [authFlowPending, setAuthFlowPending] = useState(false);
  const [ledgerTab, setLedgerTab] = useState<"positions" | "orders">("positions");
  const [anomalyRiskWeights, setAnomalyRiskWeights] = useState<AutoTradeAnomalyRiskWeights>(DEFAULT_ANOMALY_RISK_WEIGHTS);

  const summaryQuery = useQuery({
    queryKey: ["autotrade", "summary", 30],
    queryFn: () => fetchAutoTradeSummary(30),
    refetchInterval: (query) => {
      const state = (query.state.data as { state?: AutoTradeState } | undefined)?.state;
      if (authFlowPending) return false;
      if (actionBusy === "scan" || (actionBusy === "start" && state?.mode === "real") || state?.scan_refresh_in_progress) {
        return AUTOTRADE_SUMMARY_BUSY_POLL_MS;
      }
      const active = Boolean(state?.is_engine_active) || ACTIVE_ENGINE_STATES.has(String(state?.engine_state || "").toUpperCase());
      return active ? AUTOTRADE_SUMMARY_ACTIVE_POLL_MS : AUTOTRADE_SUMMARY_IDLE_POLL_MS;
    },
    refetchOnWindowFocus: false,
    staleTime: 0,
  });

  const statusQuery = useQuery({
    queryKey: ["autotrade", "control-state"],
    queryFn: () => fetchAutoTradeControlState(),
    refetchInterval: (query) => {
      const state = query.state.data as AutoTradeState | undefined;
      if (authFlowPending) return false;
      return actionBusy === "scan" || (actionBusy === "start" && state?.mode === "real") || state?.scan_refresh_in_progress
        ? AUTOTRADE_BUSY_POLL_MS
        : Boolean(state?.is_engine_active) || ACTIVE_ENGINE_STATES.has(String(state?.engine_state || "").toUpperCase())
          ? AUTOTRADE_HEARTBEAT_ACTIVE_POLL_MS
          : AUTOTRADE_IDLE_POLL_MS;
    },
    refetchOnWindowFocus: false,
    staleTime: 0,
  });

  const accountQuery = useQuery({
    queryKey: ["account", "auth-status"],
    queryFn: () => fetchAccountAuthStatus(),
    refetchInterval: authFlowPending ? false : 90_000,
    refetchOnWindowFocus: false,
    staleTime: 60_000,
  });

  const gatewayQuery = useQuery({
    queryKey: ["gateway", "status"],
    queryFn: () => fetchGatewayStatus(),
    refetchInterval: authFlowPending ? false : actionBusy === "liveOrders" ? 1_500 : 90_000,
    refetchOnWindowFocus: false,
    staleTime: actionBusy === "liveOrders" ? 0 : 60_000,
  });

  const longtermQuery = useQuery({
    queryKey: ["autotrade", "longterm", "board"],
    queryFn: fetchLongTermBoard,
    refetchInterval: authFlowPending ? false : 180_000,
    refetchOnWindowFocus: false,
    staleTime: 120_000,
  });

  const longtermEngineQuery = useQuery({
    queryKey: ["autotrade", "longterm", "engine"],
    queryFn: fetchLongTermEngineState,
    refetchInterval: authFlowPending ? false : 30_000,
    refetchOnWindowFocus: false,
    staleTime: 10_000,
  });

  const summary = summaryQuery.data ?? null;
  const statusState = statusQuery.data ?? null;
  const account = accountQuery.data ?? null;
  const longtermBoard: LongTermBoard | null = longtermQuery.data ?? null;
  const longtermEngineState: LongTermEngineState | null = longtermEngineQuery.data ?? null;
  const hasQueryError = (summaryQuery.isError && statusQuery.isError) || accountQuery.isError;
  const queryErrorReason = localizeReason(getErrorMessage(summaryQuery.error || statusQuery.error || accountQuery.error));
  const fallbackAccount: AccountOverview = {
    generated_at: new Date().toISOString(),
    backend: "unknown",
    connected: false,
    server_mode: "unknown",
    credential_source: "none",
    runtime_credentials_active: false,
    runtime_credentials_updated_at: null,
    account_hint: "",
    resolved_account_no: null,
    accounts_total: 0,
    account_options: [],
    password_configured: false,
    auth_status: "disconnected",
    financial_snapshot_ready: false,
    last_error: accountQuery.isError ? getErrorMessage(accountQuery.error) : null,
    account_no: null,
    deposit: null,
    orderable_cash: null,
    withdrawable_cash: null,
    d2_estimated_cash: null,
    total_eval_amount: null,
    total_buy_amount: null,
    total_pnl_amount: null,
    total_return_pct: null,
  };
  const fallbackState: AutoTradeState = {
    generated_at: new Date().toISOString(),
    engine_state: "STOPPED",
    mode: "real",
    last_cycle_status: summaryQuery.isError ? "ERROR" : "UNAVAILABLE",
    last_cycle_error: summaryQuery.isError ? getErrorMessage(summaryQuery.error) : "상태 확인",
    pending_orders_count: 0,
    working_live_orders_count: 0,
    buy_window_open: false,
    buy_gate_reason: "상태 확인",
    market_phase: "restricted",
    positions_open: 0,
    orders_today_realized_pnl: 0,
    candidate_count: 0,
    max_new_buys_per_cycle: 1,
    live_trading_available: false,
    live_trading_reason: "상태 복구",
    readiness: {
      requested_mode: "real",
      live_ready: false,
      live_blockers: ["운용 확인"],
      can_start: false,
      account: {},
    },
    control_available: true,
    start_available: false,
    start_reason: "운용 확인",
    stop_available: false,
    stop_reason: "엔진 확인",
    mode_switch_available: false,
    mode_switch_reason: "운용 확인",
    paper_mode_available: false,
    paper_mode_reason: null,
    real_mode_available: false,
    real_mode_reason: "상태 복구",
    controls: {
      start: { available: false, enabled: false, reason: "운용 확인" },
      stop: { available: false, enabled: false, reason: "엔진 확인" },
      modes: {
        real: { available: false, enabled: false, reason: "상태 복구" },
      },
    },
  };
  const fallbackGateway: GatewayStatus = {
    generated_at: new Date().toISOString(),
    connected: false,
    primary_connected: false,
    server_mode: "unknown",
    backend: "unknown",
    account_resolved: false,
    resolved_account_no: null,
    password_configured: false,
    financial_snapshot_ready: false,
    last_gateway_error: gatewayQuery.isError ? getErrorMessage(gatewayQuery.error) : null,
    capabilities: {
      order_submit: false,
    },
    source: null,
  };

  useEffect(() => {
    if (!account?.connected || !account?.password_configured || account?.auth_status === "needs_password") {
      setAllowCredentialEdit(false);
    }
  }, [account?.auth_status, account?.connected, account?.password_configured]);

  const derivedCandidates = useMemo(() => sortDerivedCandidates((summary?.candidates ?? []).map(classifyCandidate)), [summary?.candidates]);
  const activeWatch = useMemo(
    () => sortWatchCandidates(derivedCandidates.filter((item) => item.watchLevel !== "passive" && item.watchLevel !== "blocked")),
    [derivedCandidates],
  );
  const watchBoard = useMemo(
    () => (activeWatch.length ? activeWatch : sortWatchCandidates(derivedCandidates.filter((item) => item.watchLevel !== "blocked"))),
    [activeWatch, derivedCandidates],
  );
  const buyReviewCandidates = useMemo(
    () =>
      sortWatchCandidates(
        derivedCandidates.filter(
          (item) => !item.block_reason && item.tier === "ready" && (item.runtime_execution_status || item.execution_status) === "now",
        ),
      ),
    [derivedCandidates],
  );
  const blockedCandidates = useMemo(
    () =>
      sortDerivedCandidates(
        derivedCandidates.filter(
          (item) =>
            Boolean(item.block_reason) ||
            (item.runtime_execution_status || item.execution_status) === "chase_forbidden" ||
            item.tier === "blocked",
        ),
      ),
    [derivedCandidates],
  );
  const positions = useMemo(() => sortPositions(summary?.positions ?? []), [summary?.positions]);
  const orders = useMemo(() => sortOrders((summary?.orders ?? []).filter((row) => row.reason !== "stub_seed")), [summary?.orders]);

  async function refreshConsole() {
    try {
      setManualStatusBusy("all");
      setActionMessage("전체 확인 중");
      await Promise.all([accountQuery.refetch(), statusQuery.refetch(), longtermEngineQuery.refetch()]);
      void gatewayQuery.refetch().catch(() => undefined);
      void summaryQuery.refetch().catch(() => undefined);
      void longtermQuery.refetch().catch(() => undefined);
      setActionMessage(`전체 확인 ${formatDateTime(new Date().toISOString())}`);
    } finally {
      setManualStatusBusy(null);
    }
  }

  function refreshSummaryInBackground() {
    void summaryQuery.refetch().catch(() => undefined);
  }

  async function refreshLongTermConsole() {
    await Promise.all([
      longtermQuery.refetch().catch(() => undefined),
      longtermEngineQuery.refetch().catch(() => undefined),
      statusQuery.refetch().catch(() => undefined),
      summaryQuery.refetch().catch(() => undefined),
    ]);
  }

  async function runLongTermEngineAction(action: "start" | "stop" | "close" | "orders") {
    try {
      const busyMap = {
        start: "longtermStart",
        stop: "longtermStop",
        close: "longtermClose",
        orders: "longtermOrders",
      } as const;
      setActionBusy(busyMap[action]);
      setActionMessage("");
      if (action === "start") {
        await startLongTermEngine();
        setActionMessage("장기 엔진 시작");
      } else if (action === "stop") {
        await stopLongTermEngine();
        setActionMessage("장기 엔진 중지");
      } else if (action === "close") {
        await runLongTermCloseCycle();
        setActionMessage("장기 종가 재평가 완료");
      } else {
        await runLongTermNextSessionOrders();
        setActionMessage("장기 다음 세션 주문 실행");
      }
    } catch (error) {
      setActionMessage(localizeReason(getErrorMessage(error)));
    } finally {
      await refreshLongTermConsole();
      setActionBusy(null);
    }
  }

  async function runGatewayLiveOrdersUpdate(enable: boolean) {
    const confirmMessage = enable
      ? "실주문 전송을 활성화합니다. 실거래 주문 전송이 가능해집니다. 계속할까요?"
      : "실주문 전송을 비활성화합니다. 새 실거래 주문 전송이 잠깁니다. 계속할까요?";
    if (!window.confirm(confirmMessage)) {
      return;
    }
    try {
      setActionBusy("liveOrders");
      setActionMessage("");
      const result = await configureGatewayLiveOrders({
        enable_live_orders: enable,
        max_order_qty: DEFAULT_GATEWAY_MAX_ORDER_QTY,
        max_order_value: DEFAULT_GATEWAY_MAX_ORDER_VALUE,
        confirm_live_orders: true,
      });
      setActionMessage(
        enable
          ? `실주문 전송 활성 ${formatDateTime(result.generated_at || new Date().toISOString())}`
          : `실주문 전송 잠금 ${formatDateTime(result.generated_at || new Date().toISOString())}`,
      );
      await Promise.all([
        gatewayQuery.refetch().catch(() => undefined),
        accountQuery.refetch().catch(() => undefined),
        statusQuery.refetch().catch(() => undefined),
        summaryQuery.refetch().catch(() => undefined),
      ]);
    } catch (error) {
      setActionMessage(localizeReason(getErrorMessage(error)));
    } finally {
      setActionBusy(null);
    }
  }

  function resetAnomalyRiskWeight() {
    setAnomalyRiskWeights(DEFAULT_ANOMALY_RISK_WEIGHTS);
  }

  function updateAnomalyRiskWeight(key: keyof AutoTradeAnomalyRiskWeights, value: number) {
    const safeValue = Math.max(0, Math.min(10, Number.isFinite(value) ? value : 0));
    setAnomalyRiskWeights((current) => ({ ...current, [key]: safeValue }));
  }

  async function runScanRefresh(options?: { applyAnomalyDraft?: boolean }) {
    try {
      setActionBusy("scan");
      setActionMessage("");
      queryClient.setQueryData<AutoTradeSummary>(["autotrade", "summary", 30], (previous) => {
        if (!previous) return previous;
        return {
          ...previous,
          state: {
            ...previous.state,
            scan_refresh_in_progress: true,
            last_start_scan_refresh_progress: {
              ...previous.state.last_start_scan_refresh_progress,
              updated_at: new Date().toISOString(),
            },
          },
        };
      });
      const result = await refreshAutoTradeScan({
        anomalyRiskWeights: options?.applyAnomalyDraft ? anomalyRiskWeights : undefined,
        source: options?.applyAnomalyDraft ? "autotrade_anomaly_penalty" : "autotrade_start_panel",
      });
      const scanResult = result.scan_refresh;
      const reason = localizeReason(scanResult?.error || scanResult?.scan_blocker || scanResult?.reason || result.message);
      if (result.ok) {
        const alreadyFresh = scanResult?.refreshed === false && scanResult?.reason === "scan_already_fresh";
        const ageText =
          typeof scanResult?.snapshot_age_minutes === "number"
            ? ` · ${formatNumber(scanResult.snapshot_age_minutes, 1)}분 전`
            : "";
        setActionMessage(
          alreadyFresh && scanResult?.snapshot_scanned_at
            ? `자동 후보 기준 · ${weightsLabel(result.candidate_score_weights || currentState.candidate_score_weights)} · 최신 ${formatDateTime(scanResult.snapshot_scanned_at)}${ageText}`
            : scanResult?.snapshot_scanned_at
            ? `자동 후보 기준 · ${weightsLabel(result.candidate_score_weights || currentState.candidate_score_weights)} · 완료 ${formatDateTime(scanResult.snapshot_scanned_at)}`
            : localizeReason(result.message) || "스캔 완료",
        );
      } else {
        setActionMessage(`스캔 ${reason || "로그/스캔"}`);
      }
      await summaryQuery.refetch();
    } catch (error) {
      setActionMessage(localizeReason(getErrorMessage(error)));
    } finally {
      await summaryQuery.refetch().catch(() => undefined);
      setActionBusy(null);
    }
  }

  async function runAccountAction(action: "connect" | "prepare" | "window" | "refresh" | "reset" | "logout") {
    try {
      setActionBusy(action);
      setActionMessage("");
      if (action === "connect" || action === "prepare") {
        setAuthFlowPending(true);
        const result = action === "prepare" ? await prepareAccountSession() : await connectAccountApi();
        setAuthFlowPending(false);
        await accountQuery.refetch();
        refreshSummaryInBackground();
        if (action === "prepare") {
          const prepared = Boolean((result as { prepare_completed?: boolean }).prepare_completed);
          const nextStep = String((result as { next_step?: string }).next_step || "").trim();
          if (prepared) {
            setActionMessage("자동");
          } else if (nextStep) {
            setActionMessage(localizeReason(nextStep));
          } else if (result.last_error) {
            setActionMessage(localizeReason(getErrorMessage(result.last_error)));
          } else {
            setActionMessage("자동 요청");
          }
        } else if (result.connected) {
          const nextStep = String((result as { next_step?: string }).next_step || "").trim();
          setActionMessage(nextStep ? localizeReason(nextStep) : "키움 로그인");
        } else if (result.last_error) {
          setActionMessage(localizeReason(getErrorMessage(result.last_error)));
        } else {
          setActionMessage("로그인 실패");
        }
      } else if (action === "reset") {
        setAuthFlowPending(false);
        const result = await resetAccountSession();
        const nextStep = String((result as { next_step?: string }).next_step || "").trim();
        setActionMessage(localizeReason(nextStep) || "초기화 완료");
        await accountQuery.refetch();
        refreshSummaryInBackground();
      } else if (action === "logout") {
        setAuthFlowPending(false);
        setAllowCredentialEdit(true);
        const result = await logoutAccountSession();
        const nextStep = String((result as { next_step?: string }).next_step || "").trim();
        setActionMessage(localizeReason(nextStep) || "로그아웃");
        await accountQuery.refetch();
        refreshSummaryInBackground();
      } else if (action === "window") {
        setAuthFlowPending(true);
        const result = await openAccountWindow();
        const nextStep = String((result as { next_step?: string }).next_step || "").trim();
        setActionMessage(localizeReason(nextStep) || "비번 창");
      } else {
        setAuthFlowPending(false);
        const result = await refreshAccountOverview();
        const nextStep = String((result as { next_step?: string; last_error?: string }).next_step || (result as { last_error?: string }).last_error || "").trim();
        setActionMessage(localizeReason(nextStep) || "현금 조회");
        await accountQuery.refetch();
        refreshSummaryInBackground();
      }
    } catch (error) {
      setActionMessage(localizeReason(getErrorMessage(error)));
    } finally {
      await summaryQuery.refetch().catch(() => undefined);
      setActionBusy(null);
    }
  }


  async function runControlAction(action: "start" | "stop", targetMode: ControlMode) {
    try {
      setActionBusy(action);
      setActionMessage("");
      if (action === "start") {
        const result = await startAutoTrade(targetMode, { confirmLive: targetMode === "real" ? liveStartConfirmed : false });
        setLiveStartConfirmed(false);
        setActionMessage(localizeReason(result.message) || `${modeLabel(targetMode)} 시작 요청`);
      } else if (action === "stop") {
        const result = await stopAutoTrade();
        setLiveStartConfirmed(false);
        setActionMessage(localizeReason(result.message) || "엔진 중지 요청");
      }
      await refreshConsole();
    } catch (error) {
      setActionMessage(localizeReason(getErrorMessage(error)));
    } finally {
      await summaryQuery.refetch().catch(() => undefined);
      setActionBusy(null);
    }
  }

  async function toggleContextBrake(nextEnabled: boolean) {
    const stopEngineBeforeDisable = !nextEnabled && mode === "real" && engineActive;
    const disableConfirmMessage = stopEngineBeforeDisable
      ? "실거래 엔진을 먼저 중지하고 추격위험 방어를 끕니다. 계속할까요?"
      : "방어를 끄면 약한 시장/섹터 경고를 무시합니다. 계속할까요?";
    if (!nextEnabled && !window.confirm(disableConfirmMessage)) {
      return;
    }
    try {
      setContextBrakePending(true);
      setPendingContextBrakeEnabled(nextEnabled);
      setActionMessage("");
      if (stopEngineBeforeDisable) {
        setActionBusy("stop");
        const stopResult = await stopAutoTrade();
        setActionMessage(localizeReason(stopResult.message) || "엔진 중지 후 방어 OFF");
        setActionBusy(null);
      }
      const result = await setContextBrakeEnabled(nextEnabled, { confirmDisable: !nextEnabled });
      setActionMessage(localizeReason(result.message) || (stopEngineBeforeDisable ? "엔진 중지 후 방어 OFF" : nextEnabled ? "방어 ON" : "방어 OFF"));
      await refreshConsole();
    } catch (error) {
      setPendingContextBrakeEnabled(null);
      setActionMessage(localizeReason(getErrorMessage(error)));
    } finally {
      setActionBusy(null);
      await summaryQuery.refetch().catch(() => undefined);
      setPendingContextBrakeEnabled(null);
      setContextBrakePending(false);
    }
  }

  const summaryState = summary?.state ?? fallbackState;
  const controlStateIsFreshest = Boolean(statusState)
    && (!summary || statusQuery.dataUpdatedAt >= summaryQuery.dataUpdatedAt);
  const currentState = controlStateIsFreshest
    ? mergeAutoTradeControlState(summaryState, statusState)
    : summaryState;
  const currentSummary = summary
    ? { ...summary, state: currentState }
    : { state: currentState, candidates: [], positions: [], orders: [] };
  const currentAccount = account ?? fallbackAccount;
  const gatewayStatus = gatewayQuery.data ?? fallbackGateway;
  const deploymentProfile = currentState.capital_deployment_profile || currentState.capital_deployment?.profile || "seed_15m_fast";
  const minimumOrderNotional = currentState.minimum_order_notional_krw ?? currentState.capital_deployment?.minimum_order_notional_krw ?? 300_000;
  const runtimeWarningCodes = currentState.operator_runtime_warning?.codes ?? [];
  const runtimeWarningMessagesRaw = runtimeWarningCodes.map((code) => {
    if (code === "engine_stopped") return "엔진 멈춤";
    if (code === "scan_stale") return "스캔 오래됨";
    if (code === "live_sync_stale") return "계좌 동기화 필요";
    return localizeReason(currentState.operator_runtime_warning?.messages_by_code?.[code] || code);
  });
  const blockerTopReasons = (currentSummary.candidate_blocker_summary?.top_reasons ?? []).slice(0, 2);
  const deploymentProfileLabel =
    deploymentProfile === "seed_15m_fast"
      ? "빠른 시드"
      : deploymentProfile === "current_safe"
        ? "안전 운용"
        : String(deploymentProfile);
  const showDeploymentProfileNote =
    verifyOpenDetail &&
    (deploymentProfileLabel !== "빠른 시드" || Math.round(minimumOrderNotional) !== 300_000);
  const lastScanRefreshResult = currentState.last_start_scan_refresh_result ?? null;
  const scanRefreshProgress = currentState.last_start_scan_refresh_progress ?? null;
  const lastScanRefreshResultPayload =
    lastScanRefreshResult?.scan_result && typeof lastScanRefreshResult.scan_result === "object"
      ? (lastScanRefreshResult.scan_result as {
          publish_mode?: AutoTradeScanPublishMode | null;
          scan_interval_ms?: number | null;
          public_web_refresh?: AutoTradePublicWebRefresh | null;
        })
      : null;
  const scanProgressDone = Math.max(0, scanRefreshProgress?.done ?? 0);
  const scanProgressTotal = scanRefreshProgress?.total && scanRefreshProgress.total > 0 ? scanRefreshProgress.total : null;
  const scanProgressPass = Math.max(0, scanRefreshProgress?.pass ?? 0);
  const scanRefreshInProgress = Boolean(currentState.scan_refresh_in_progress || actionBusy === "scan" || (actionBusy === "start" && currentState.mode === "real"));
  const scanRefreshScope = (scanRefreshInProgress ? scanRefreshProgress?.coverage_scope : lastScanRefreshResult?.coverage_scope) ?? null;
  const scanRefreshScopeReason = (scanRefreshInProgress ? scanRefreshProgress?.coverage_scope_reason : lastScanRefreshResult?.coverage_scope_reason) ?? null;
  const scanRefreshScopeLabelText =
    scanRefreshScopeHeadline(scanRefreshScope ?? undefined) || scanRefreshReasonLabel(scanRefreshScopeReason);
  const scanRefreshTargetCount = scanRefreshInProgress
    ? scanRefreshProgress?.target_universe_size ?? scanProgressTotal
    : lastScanRefreshResult?.target_universe_size ?? null;
  const scanRefreshFullUniverseCount = scanRefreshInProgress
    ? scanRefreshProgress?.full_universe_size ?? scanProgressTotal
    : lastScanRefreshResult?.full_universe_size ?? null;
  const scanRefreshCachedCount = scanRefreshInProgress
    ? scanRefreshProgress?.fresh_cache_count ?? scanRefreshProgress?.cached ?? null
    : lastScanRefreshResult?.fresh_cache_count ?? null;
  const scanRefreshRequeryCount = scanRefreshInProgress
    ? scanRefreshProgress?.stale_cache_count_estimate ?? scanRefreshProgress?.missing ?? null
    : lastScanRefreshResult?.stale_cache_count_estimate ?? null;
  const scanRefreshPublishMode = scanRefreshInProgress
    ? scanRefreshProgress?.publish_mode ?? null
    : lastScanRefreshResult?.publish_mode ?? lastScanRefreshResultPayload?.publish_mode ?? null;
  const scanRefreshPublishLabel = scanRefreshPublishModeLabel(scanRefreshPublishMode, scanRefreshScope ?? undefined);
  const scanRefreshIntervalMs = lastScanRefreshResult?.scan_interval_ms ?? lastScanRefreshResultPayload?.scan_interval_ms ?? null;
  const scanRefreshIntervalText =
    !scanRefreshInProgress && scanRefreshIntervalMs && Number.isFinite(scanRefreshIntervalMs) && scanRefreshIntervalMs >= 50
      ? `간격 ${formatNumber(scanRefreshIntervalMs, 0)}ms`
      : null;
  const scanPublicWebRefresh =
    lastScanRefreshResult?.public_web_refresh ?? lastScanRefreshResultPayload?.public_web_refresh ?? null;
  const scanPublicWebRefreshLabelText = !scanRefreshInProgress ? scanPublicWebRefreshLabel(scanPublicWebRefresh) : null;
  const scanProgressValue = scanProgressTotal
    ? `${formatNumber(scanProgressDone, 0)}/${formatNumber(scanProgressTotal, 0)}`
    : null;
  const scanProgressPassLabel = scanProgressTotal ? `통과 ${formatNumber(scanProgressPass, 0)}개` : null;
  const scanProgressUpdatedText = scanRefreshProgress?.updated_at ? formatDateTime(scanRefreshProgress.updated_at) : null;
  const scanRefreshTargetText = formatScanRefreshTarget(scanRefreshScope ?? undefined, scanRefreshTargetCount, scanRefreshFullUniverseCount);
  const scanRefreshCountText = formatScanRefreshCounts(scanRefreshCachedCount, scanRefreshRequeryCount);
  const scanRefreshModeSummary = [
    scanRefreshScopeLabelText,
    scanRefreshPublishLabel,
    scanRefreshTargetText,
    scanRefreshCountText,
    scanPublicWebRefreshLabelText,
  ]
    .filter(Boolean)
    .join(" · ");
  const scanScopeChipTone: BadgeTone = scanRefreshScope === "full" ? "muted" : "info";
  const scanPublishChipTone: BadgeTone = scanRefreshPublishMode === "append" ? "info" : "muted";
  const scanPublicWebRefreshChipTone = scanPublicWebRefreshTone(scanPublicWebRefresh);
  const scanSummaryChips = [
    scanRefreshScopeLabelText ? { label: scanRefreshScopeLabelText, tone: scanScopeChipTone } : null,
    scanRefreshPublishLabel
      ? {
          label: scanRefreshPublishLabel,
          tone: scanPublishChipTone,
        }
      : null,
    scanPublicWebRefreshLabelText && scanPublicWebRefreshChipTone
      ? {
          label: scanPublicWebRefreshLabelText,
          tone: scanPublicWebRefreshChipTone,
        }
      : null,
    scanRefreshIntervalText ? { label: scanRefreshIntervalText, tone: "muted" } : null,
  ].filter((value): value is { label: string; tone: BadgeTone } => Boolean(value));
  const scanSummaryInlineText =
    scanRefreshModeSummary || scanSummaryChips.map((chip) => chip.label).join(" · ");
  const scanRefreshRecentIssue = scanRefreshIssueDetail(lastScanRefreshResult, currentState.last_start_scan_refresh_error);
  const scanRefreshHasIssue = Boolean(scanRefreshRecentIssue);
  const mode = normalizeMode(currentState.mode);
  const engineActive = Boolean(currentState.is_engine_active) || ACTIVE_ENGINE_STATES.has(String(currentState.engine_state || "").toUpperCase());
  const premarketParameterPolicy = currentState.premarket_parameter_policy ?? null;
  const effectivePremarketParameters = premarketParameterPolicy?.effective ?? null;
  const appliedCandidateScoreWeights = normalizeScoreWeights(
    effectivePremarketParameters?.candidate_score_weights
      || currentState.candidate_score_weights
      || DEFAULT_CANDIDATE_SCORE_WEIGHTS,
  );
  const appliedAnomalyRiskWeights = normalizeAnomalyRiskWeights(currentState.anomaly_risk_weights || DEFAULT_ANOMALY_RISK_WEIGHTS);
  const appliedAnomalyRiskWeightsKey = anomalyWeightsKey(appliedAnomalyRiskWeights);
  useEffect(() => {
    setAnomalyRiskWeights(appliedAnomalyRiskWeights);
  }, [appliedAnomalyRiskWeightsKey]);
  const anomalyRiskWeightDirty = anomalyWeightsKey(anomalyRiskWeights) !== anomalyWeightsKey(appliedAnomalyRiskWeights);
  const anomalyRiskWeightControlDisabled = engineActive || actionBusy !== null;
  const anomalyRiskWeightApplyDisabled = anomalyRiskWeightControlDisabled || !anomalyRiskWeightDirty;
  const anomalyRiskWeightApplyReason = engineActive
    ? "엔진 실행 중에는 최대 감점을 바꿀 수 없습니다"
    : !anomalyRiskWeightDirty
      ? "현재 최대 감점과 같습니다"
      : "최대 감점 저장 후 후보 갱신";
  const candidateAppliedAtText = currentState.candidate_score_weights_applied_at
    ? formatDateTime(currentState.candidate_score_weights_applied_at)
    : "--";
  const dailyBuyBudget = currentState.daily_buy_budget ?? {};
  const dailyBuyBudgetDetail = [
    `체결 ${formatNumber(dailyBuyBudget.filled_krw, 0)}원`,
    `예약 ${formatNumber(dailyBuyBudget.reserved_krw, 0)}원`,
    `잔여 ${formatNumber(dailyBuyBudget.remaining_krw, 0)}원`,
  ].join(" · ");
  const regimeDeploymentPreview = currentState.regime_deployment_policy_preview ?? null;
  const regimeDeploymentParameters = regimeDeploymentPreview?.parameters ?? {};
  const regimeDeploymentPreviewDetail = [
    `목표 ${formatNumber((regimeDeploymentParameters.target_exposure_ratio ?? 0) * 100, 0)}%`,
    `상한 ${formatNumber((regimeDeploymentParameters.exposure_ceiling_ratio ?? 0) * 100, 0)}%`,
    regimeDeploymentParameters.recommendation_min_score == null
      ? "신규매수 차단"
      : `추천 ${formatNumber(regimeDeploymentParameters.recommendation_min_score, 0)}점 이상`,
  ].join(" · ");
  const candidateBasisScannedAt = currentState.candidate_snapshot_scanned_at || currentState.snapshot_scanned_at;
  const storedWeightOptimizationResult = currentState.last_candidate_weight_optimization_result ?? null;
  const weightOptimizationResult = storedWeightOptimizationResult?.rs_scoring_version === DAILY_LEAD_LAG_SCORE_VERSION
    ? storedWeightOptimizationResult : null;
  const weightOptimizationStatus = String(weightOptimizationResult ? currentState.last_candidate_weight_optimization_status || "" : "").toLowerCase();
  const premarketPolicyStatus = String(currentState.premarket_parameter_policy_status || "").toLowerCase();
  const runtimeProfileApplied = currentState.runtime_parameter_consumers_current === true
    && currentState.runtime_rs_scoring_version === DAILY_LEAD_LAG_SCORE_VERSION;
  const weightOptimizationMetrics = !runtimeProfileApplied
    || weightOptimizationResult?.profile_fingerprint === currentState.runtime_parameter_profile_fingerprint
    ? weightOptimizationResult?.selected_metrics ?? null : null;
  const runtimeProfileStatus = String(
    currentState.runtime_parameter_profile_status
      || weightOptimizationResult?.profile_status
      || "",
  ).toLowerCase();
  const runtimeProfileFallbackUsed = currentState.runtime_parameter_profile_fallback_used
    ?? weightOptimizationResult?.fallback_used
    ?? premarketParameterPolicy?.fallback_used
    ?? false;
  const runtimeProfileValidated = [
    "auto_validated_applied",
    "recent_window_best_applied",
  ].includes(runtimeProfileStatus)
    || premarketParameterPolicy?.automatic_validation?.live_apply_allowed === true
    || premarketParameterPolicy?.parameter_application?.status === "validated_runtime_profile_applied";
  const runtimeProfileFingerprint = currentState.runtime_parameter_profile_fingerprint
    || weightOptimizationResult?.profile_fingerprint
    || null;
  const runtimeProfileReference = runtimeProfileFingerprint
    ? runtimeProfileFingerprint.slice(0, 8)
    : null;
  const weightOptimizationStatusText = weightOptimizationStatusLabel(
    runtimeProfileApplied ? "runtime_profile_applied" : weightOptimizationStatus,
    runtimeProfileApplied,
  );
  const weightOptimizationReasonText = weightOptimizationReasonLabel(weightOptimizationResult?.reason);
  const automaticPromotionStatusText = runtimeProfileApplied
    ? runtimeProfileFallbackUsed
      ? "안전 기본값 프로필 적용"
      : runtimeProfileValidated
        ? "자동 검증 프로필 적용"
        : "런타임 프로필 적용"
    : weightOptimizationResult?.promotion_eligible === true
      ? "자동 승격 가능"
      : weightOptimizationResult?.promotion_eligible === false
        ? `자동 승격 보류${weightOptimizationReasonText ? ` · ${weightOptimizationReasonText}` : ""}`
        : `자동 승격 상태 미제공 · 안전 기준 유지${weightOptimizationReasonText ? ` · ${weightOptimizationReasonText}` : ""}`;
  const displayedOptimizationWeights = runtimeProfileApplied
    ? appliedCandidateScoreWeights : weightOptimizationResult?.selected_weights;
  const weightOptimizationMetricText = weightOptimizationMetrics
    ? `수익 ${formatSignedNumber(weightOptimizationMetrics.cumulative_return_pct, 2)}% · MDD ${formatSignedNumber(weightOptimizationMetrics.max_drawdown_pct, 2)}% · 거래 ${formatNumber(weightOptimizationMetrics.trade_count, 0)}`
    : runtimeProfileApplied
      ? "성과 지표는 장전 검증 보고서 기준"
      : null;
  const weightOptimizationText = displayedOptimizationWeights
    ? [
        weightsLabel(displayedOptimizationWeights),
        weightOptimizationMetricText,
        runtimeProfileReference ? `프로필 ${runtimeProfileReference}` : null,
      ].filter(Boolean).join(" · ")
    : storedWeightOptimizationResult && !weightOptimizationResult
      ? "이전 기준 결과 · 새 기준 검증 대기"
    : currentState.last_candidate_weight_optimization_error || weightOptimizationResult?.error
      ? localizeReason(currentState.last_candidate_weight_optimization_error || weightOptimizationResult?.error)
      : null;
  const premarketProfileId = premarketParameterPolicy?.profile_id
    || premarketParameterPolicy?.policy_key
    || (runtimeProfileReference ? `runtime ${runtimeProfileReference}` : "프로필 대기");
  const premarketPolicyStatusText = runtimeProfileApplied
    ? runtimeProfileFallbackUsed
      ? "안전 기본값 적용"
      : "장전 자동 설정 완료"
    : premarketPolicyStatusLabel(
        currentState.premarket_parameter_policy_status,
        premarketParameterPolicy?.fallback_used,
      );
  const premarketFallbackReasonText = (premarketParameterPolicy?.fallback_reasons || [])
    .map(premarketFallbackReasonLabel)
    .join(" · ");
  const premarketValidationText = currentState.premarket_parameter_policy_error
    ? `설정 검증 실패 · ${localizeReason(currentState.premarket_parameter_policy_error)}`
    : runtimeProfileApplied
      ? runtimeProfileFallbackUsed
        ? `자동 검증 미통과 · 안전 기본값 적용${premarketFallbackReasonText ? ` · ${premarketFallbackReasonText}` : ""}`
        : "자동 검증 통과 · 단기·장기 점수·진입 프로필 적용"
      : premarketParameterPolicy?.fallback_used
        ? `자동 검증 미통과 · 안전 기본값 준비${premarketFallbackReasonText ? ` · ${premarketFallbackReasonText}` : ""}`
        : premarketParameterPolicy?.atomic_application?.all_required_parameters_present
          ? "자동 검증 통과 · 단기·장기 점수·진입 프로필 설정"
          : "자동 검증 상태 확인 중";
  const premarketPolicyHasIssue = Boolean(
    currentState.premarket_parameter_policy_error
      || runtimeProfileFallbackUsed
      || premarketParameterPolicy?.fallback_used
      || weightOptimizationStatus === "failed"
      || weightOptimizationStatus === "held_fixed",
  );
  const controlSurface = buildControlSurface(currentAccount, currentState, liveStartConfirmed);
  const operatorSummary = useMemo(
    () =>
      getAutoTradeOperatorSummary(currentState, currentAccount, {
        hasQueryError,
        queryErrorReason,
      }),
    [currentAccount, currentState, hasQueryError, queryErrorReason],
  );
  const liveBlockers = currentState.readiness?.live_blockers || [];
  const simulationServerConnected = currentAccount.server_mode === "simulation" || currentAccount.auth_status === "simulation";
  const realServerConnected = currentAccount.server_mode === "real";
  const serverModeUnknown = currentAccount.server_mode === "unknown";
  const externalGatewayMode = currentAccount.source === "external_session_gateway" || currentAccount.backend === "external_gateway";
  const gatewaySessionConsoleUrl = "http://127.0.0.1:18765/session";
  const gatewayOrderSubmitEnabled =
    typeof gatewayStatus.capabilities?.order_submit === "boolean"
      ? gatewayStatus.capabilities.order_submit
      : !liveBlockers.includes(LIVE_ORDER_GATEWAY_BLOCKER);
  const gatewayConnected = Boolean(gatewayStatus.connected ?? currentAccount.connected);
  const gatewayLiveOrdersActionBusy = actionBusy === "liveOrders";
  const gatewayLiveOrdersBlockedReason = !externalGatewayMode
    ? "Gateway 연동 필요"
    : !currentAccount.connected || !gatewayConnected
      ? isExternalGatewayDisconnected(currentAccount)
        ? "Gateway 확인 후 활성화"
        : "로그인 후 활성화"
      : currentAccount.server_mode !== "real"
        ? "실서버 필요"
        : engineActive
          ? gatewayOrderSubmitEnabled
            ? "엔진 중지 후 비활성화"
            : "엔진 중지 후 활성화"
          : gatewayQuery.isError
            ? "Gateway 상태 확인"
            : null;
  const gatewayLiveOrdersButtonDisabled = gatewayLiveOrdersActionBusy || actionBusy !== null || gatewayLiveOrdersBlockedReason !== null;
  const gatewayLiveOrdersButtonLabel = gatewayLiveOrdersActionBusy
    ? gatewayOrderSubmitEnabled
      ? "실주문 비활성화 중..."
      : "실주문 활성화 중..."
    : gatewayOrderSubmitEnabled
      ? "실주문 비활성화"
      : "실주문 활성화";
  const gatewayLiveOrdersSummaryValue = gatewayOrderSubmitEnabled ? "활성" : "잠금";
  const gatewayLiveOrdersSummaryTone: BadgeTone = gatewayOrderSubmitEnabled ? "positive" : gatewayLiveOrdersBlockedReason ? "warning" : "muted";
  const gatewayLiveOrdersSummaryDetail = gatewayOrderSubmitEnabled
    ? engineActive
      ? "실거래 주문 전송 가능 · 변경은 엔진 중지 후 가능합니다."
      : "실거래 주문 전송 가능"
    : gatewayLiveOrdersBlockedReason || localizeReason(gatewayStatus.last_gateway_error || LIVE_ORDER_GATEWAY_BLOCKER);
  const openGatewaySessionConsole = () => {
    if (typeof window !== "undefined") {
      window.open(gatewaySessionConsoleUrl, "_blank", "noopener,noreferrer");
    }
    setActionMessage("로그인 서버 열기");
  };
  const disconnectedPrepareAction = externalGatewayMode ? openGatewaySessionConsole : () => runAccountAction("prepare");
  const connectLocked = currentAccount.connected && !simulationServerConnected;
  const accountPipeline = currentAccount.account_pipeline ?? {};
  const cashQuery = accountPipeline.cash_query;
  const holdingsQuery = accountPipeline.holdings_query;
  const cashQueryStatus = cashQuery?.status || (currentAccount.financial_snapshot_ready ? "ok" : "unknown");
  const holdingsQueryStatus = holdingsQuery?.status || "unknown";
  const holdingsQueryCount = typeof holdingsQuery?.count === "number" ? holdingsQuery.count : null;
  const cashMissingFields = cashQuery?.missing_fields?.filter(Boolean) ?? [];
  const cashMissingText = cashMissingFields.length ? `현금 항목 ${formatNumber(cashMissingFields.length, 0)}개 누락` : "";
  const cashQueryDetail = localizeReason(cashQuery?.detail);
  const holdingsQueryDetail = localizeReason(holdingsQuery?.detail);
  const accountFinancialReady = !simulationServerConnected && currentAccount.financial_snapshot_ready === true && currentAccount.auth_status === "ready";
  const compactAccount = compactAccountRef(currentAccount.resolved_account_no, currentAccount.account_hint);
  const holdingsQueryReady = holdingsQueryStatus === "ok" || holdingsQueryStatus === "empty";
  const connectedNeedsAccountWindow =
    !simulationServerConnected &&
    currentAccount.auth_status === "connected" &&
    currentAccount.password_configured &&
    !accountFinancialReady;
  const credentialsLocked =
    !simulationServerConnected &&
    currentAccount.connected &&
    currentAccount.password_configured &&
    currentAccount.auth_status !== "needs_password" &&
    !allowCredentialEdit;
  const scanStatusMeta = getAutoTradeScanStatusMeta(currentState, { inProgress: scanRefreshInProgress });
  const candidateSnapshotStale = scanStatusMeta.candidateSnapshotStale;
  const usesReferenceSnapshot = scanStatusMeta.usesReferenceSnapshot;
  const candidateStaleReason = localizeReason(currentState.real_scan_reason || "Candidate scan is older than 180 minutes.");
  const scanStatusLabel = scanRefreshInProgress
    ? scanProgressValue
      ? `스캔 갱신 ${scanProgressValue}`
      : "스캔 갱신 중"
    : usesReferenceSnapshot
      ? "기준 스냅샷"
    : candidateSnapshotStale
      ? "스캔 갱신 필요"
      : "최신 스캔";
  const scanProgressDetail = scanProgressTotal
    ? [scanProgressPassLabel, scanProgressUpdatedText]
        .filter(Boolean)
        .join(" · ")
    : "집계 중";
  const scanStatusBaseDetail = scanRefreshInProgress
    ? scanProgressDetail
    : currentState.snapshot_scanned_at
      ? candidateSnapshotStale || usesReferenceSnapshot
        ? `마지막 ${formatDateTime(currentState.snapshot_scanned_at)}`
        : `최근 ${formatDateTime(currentState.snapshot_scanned_at)}`
      : candidateStaleReason;
  const scanStatusDetail = [
    scanStatusBaseDetail,
    !scanRefreshInProgress ? scanRefreshIntervalText : null,
    !scanRefreshInProgress && !candidateSnapshotStale && !usesReferenceSnapshot ? scanRefreshRecentIssue : null,
  ]
    .filter(Boolean)
    .join(" · ");
  const scanStatusTone: BadgeTone =
    scanRefreshInProgress
      ? "info"
      : scanRefreshHasIssue
        ? candidateSnapshotStale
          ? "danger"
          : "warning"
        : candidateSnapshotStale || usesReferenceSnapshot
          ? "warning"
          : "positive";
  const scanRefreshButtonReason =
    scanRefreshInProgress
      ? "스캔 갱신 중"
      : hasQueryError
        ? "서버 확인 후 스캔"
      : actionBusy !== null
        ? "다른 작업 진행 중"
        : engineActive
          ? "엔진 중지 후 스캔"
        : !currentAccount.connected
          ? isExternalGatewayDisconnected(currentAccount) ? "Gateway 확인 후 스캔" : "로그인 후 스캔"
          : undefined;
  const scanRefreshButtonDisabled = scanRefreshInProgress || actionBusy !== null || engineActive || !currentAccount.connected;
  const scanRefreshButtonLabel = scanRefreshInProgress ? "스캔 갱신 중..." : scanRefreshButtonDisabled && scanRefreshButtonReason ? scanRefreshButtonReason : "스캔 갱신";
  const accountWindowActionDisabled = actionBusy !== null || externalGatewayMode;
  const startReasonSummary = compactReason(controlSurface.start.reason || currentState.live_trading_reason, "조건 확인 중");
  const contextBrakeSupported = typeof currentState.context_brake_enabled === "boolean";
  const contextBrakeEnabled = currentState.context_brake_enabled !== false;
  const contextBrakeBusy = contextBrakePending;
  const contextBrakeChecked = pendingContextBrakeEnabled ?? contextBrakeEnabled;
  const contextBrakeVisualOn = contextBrakeSupported && contextBrakeChecked;
  const contextBrakeAwaitingLogin = contextBrakeSupported && !currentAccount.connected && contextBrakeChecked;
  const contextBrakeToggleDisabled = !contextBrakeSupported || contextBrakeBusy || actionBusy !== null;
  const contextBrakeToggleState =
    contextBrakeBusy
      ? contextBrakeChecked
        ? "방어 ON 적용 중"
        : "방어 OFF 적용 중"
      : !contextBrakeSupported
        ? "방어 미지원"
        : contextBrakeAwaitingLogin
          ? isExternalGatewayDisconnected(currentAccount) ? "Gateway 확인 후 방어 ON" : "로그인 후 방어 ON"
          : contextBrakeChecked
            ? "방어 ON"
            : "방어 OFF";
  const contextBrakeToggleTitle =
    !contextBrakeSupported
      ? "현재 화면은 방어 미지원"
      : contextBrakeBusy
        ? contextBrakeChecked
          ? "방어 ON 적용 중"
          : "방어 OFF 적용 중"
        : actionBusy !== null
          ? "다른 작업 진행 중"
          : engineActive && mode === "real" && contextBrakeChecked
            ? "OFF하면 실거래 엔진을 먼저 중지합니다"
          : contextBrakeAwaitingLogin
            ? isExternalGatewayDisconnected(currentAccount) ? "Gateway 확인 후 방어 적용" : "키움 로그인 후 방어 적용"
          : undefined;
  const contextBrakeToggleVisibleState =
    contextBrakeBusy
      ? contextBrakeChecked
        ? "ON 적용 중"
        : "OFF 적용 중"
      : !contextBrakeSupported
        ? "미지원"
        : contextBrakeAwaitingLogin
          ? isExternalGatewayDisconnected(currentAccount) ? "Gateway 확인 후 ON" : "로그인 후 ON"
          : contextBrakeChecked
            ? "ON"
            : "OFF";
  const contextRiskSummary = useMemo(
    () => summarizeContextRisk(derivedCandidates, candidateSnapshotStale, contextBrakeChecked),
    [candidateSnapshotStale, contextBrakeChecked, derivedCandidates],
  );
  const displayDerivedCandidates = candidateSnapshotStale ? [] : derivedCandidates;
  const displayWatchBoard = candidateSnapshotStale ? [] : watchBoard;
  const displayBuyReviewCandidates = candidateSnapshotStale ? [] : buyReviewCandidates;
  const displayBlockedCandidates = candidateSnapshotStale ? [] : blockedCandidates;
  const displayBlockedCount = candidateSnapshotStale ? 0 : blockedCandidates.length;
  const primaryTabs: Array<[Extract<AutoTradeTab, "recommendations" | "buyReview" | "blocked" | "watch">, string, string | null]> = [
    ["buyReview", "엔진 통과", candidateSnapshotStale ? null : formatNumber(displayBuyReviewCandidates.length, 0)],
    ["watch", "감시", candidateSnapshotStale ? null : formatNumber(displayWatchBoard.length, 0)],
    ["blocked", "차단", candidateSnapshotStale ? null : formatNumber(displayBlockedCount, 0)],
    ["recommendations", "전체", candidateSnapshotStale ? null : formatNumber(displayDerivedCandidates.length, 0)],
  ];
  const ledgerTabs: Array<[Extract<AutoTradeTab, "positions" | "orders">, string, string]> = [
    ["positions", "보유 기록", formatNumber(positions.length, 0)],
    ["orders", "주문 기록", formatNumber(orders.length, 0)],
  ];
  const positionsEmptyTitle = "보유 기록 없음";
  const ordersEmptyTitle = "주문 기록 없음";
  const suppressScanActionNotice =
    !scanRefreshInProgress &&
    candidateSnapshotStale &&
    typeof actionMessage === "string" &&
    (actionMessage.startsWith("스캔 ") ||
      actionMessage === scanRefreshRecentIssue ||
      actionMessage.includes("장중 재시도") ||
      actionMessage.includes("장 데이터 닫힘"));
  const operatorNotice =
    (scanRefreshInProgress || suppressScanActionNotice ? null : actionMessage) ||
    (hasQueryError ? queryErrorReason : null);
  const operatorNoticeSummary = compactReason(operatorNotice || "", "");
  const operatorNoticeDisplay = hasQueryError
    ? `서버 확인 · ${queryErrorReason || "키움 연결 확인"}`
    : !currentAccount.connected && operatorNoticeSummary === "키움 로그인"
      ? disconnectedAccountLabel(currentAccount)
      : operatorNotice;
  const operatorNoticeClass = simulationServerConnected || currentAccount.last_error || cashQueryStatus === "error" || cashQueryStatus === "empty" || hasQueryError ? "is-danger" : actionMessage ? "is-info" : "";
  const keepPrimaryBlockerNotice =
    candidateSnapshotStale &&
    !actionMessage &&
    (startReasonSummary.includes("계좌 동기화") || startReasonSummary.includes("계좌 재동기화"));
  const keepLoginNotice = !currentAccount.connected && operatorNoticeSummary === "키움 로그인";
  const showOperatorNotice =
    Boolean(operatorNotice) &&
    operatorNotice !== scanStatusLabel &&
    !(controlSurface.label === "엔진 실행 중" && operatorNotice === controlSurface.summary) &&
    !(!keepLoginNotice && !keepPrimaryBlockerNotice && operatorNoticeSummary === operatorSummary.issue.value);
  const readinessBannerTitle = hasQueryError ? "서버 확인" : !account ? "로그인 필요" : !summary ? "운용 확인" : disconnectedAccountLabel(currentAccount);
  const readinessBannerDetail = hasQueryError ? "키움 연결 확인" : !account ? "키움 로그인" : !summary ? "자동매매 상태 확인" : disconnectedAccountDetail(currentAccount);
  const accountMoneyDetail =
    currentAccount.deposit != null || currentAccount.orderable_cash != null || currentAccount.total_eval_amount != null
      ? `현금 ${formatNumber(currentAccount.deposit, 0)} · 주문 ${formatNumber(currentAccount.orderable_cash, 0)} · 평가 ${formatNumber(currentAccount.total_eval_amount, 0)}`
      : currentState.last_live_positions_sync_at
        ? `동기화 ${formatDateTime(currentState.last_live_positions_sync_at)}`
        : "없음";
  const accountFlowStages: AccountFlowStage[] = [
    {
      label: "연결",
      value: currentAccount.connected ? (simulationServerConnected ? "모의 서버" : realServerConnected ? "실서버" : serverModeUnknown ? "실거래 확인" : "실서버 아님") : disconnectedAccountLabel(currentAccount),
      tone: currentAccount.connected ? (simulationServerConnected ? "danger" : realServerConnected ? "positive" : "warning") : "danger",
      detail: currentAccount.connected
        ? simulationServerConnected
          ? "모의·차단"
          : realServerConnected
            ? "실서버"
            : "실서버"
        : disconnectedAccountDetail(currentAccount),
      blocking: !currentAccount.connected || simulationServerConnected || currentAccount.server_mode === "unknown",
    },
    {
      label: "계좌",
      value: compactAccount || "미확인",
      tone: currentAccount.resolved_account_no ? "positive" : currentAccount.connected ? "warning" : "muted",
      detail: currentAccount.resolved_account_no
        ? `${formatNumber(currentAccount.accounts_total, 0)}개`
        : currentAccount.account_hint
          ? "계좌 번호"
          : "계좌 선택",
      blocking: currentAccount.connected && !currentAccount.resolved_account_no,
    },
    {
      label: "비번",
      value: currentAccount.password_configured && currentAccount.auth_status !== "needs_password" ? "저장" : "입력 필요",
      tone: currentAccount.password_configured && currentAccount.auth_status !== "needs_password" ? "positive" : currentAccount.connected ? "warning" : "muted",
      detail:
        currentAccount.password_configured && currentAccount.auth_status !== "needs_password"
          ? credentialsLocked
            ? `저장 ${credentialSourceLabel(currentAccount)}`
            : `수정 ${credentialSourceLabel(currentAccount)}`
          : "비번 입력",
      blocking: currentAccount.connected && (!currentAccount.password_configured || currentAccount.auth_status === "needs_password"),
    },
    {
      label: "현금",
      value: accountFinancialReady
        ? "확인"
        : cashQueryStatus === "empty"
          ? "없음"
          : cashQueryStatus === "partial"
            ? "누락"
            : cashQueryStatus === "error"
              ? "오류"
              : currentAccount.connected
                ? "대기"
                : "대기",
      tone: accountFinancialReady ? "positive" : connectedNeedsAccountWindow || currentAccount.last_error || cashQueryStatus === "empty" || cashQueryStatus === "error" ? "danger" : currentAccount.connected ? "warning" : "muted",
      detail: accountFinancialReady
        ? accountMoneyDetail
        : cashQueryDetail
          ? cashMissingText
            ? cashQueryDetail === "현금 없음"
              ? cashMissingText
              : `${cashQueryDetail} ${cashMissingText}`
            : cashQueryDetail
          : connectedNeedsAccountWindow
            ? "금액 없음 · 창"
            : "현금 조회",
      blocking: currentAccount.connected && currentAccount.password_configured && !accountFinancialReady,
    },
    {
      label: "보유",
      value: holdingsQueryReady
        ? holdingsQueryCount !== null
          ? `${formatNumber(holdingsQueryCount, 0)}건`
          : "확인"
        : holdingsQueryStatus === "error"
          ? "오류"
          : currentState.last_live_positions_sync_at
            ? "동기화"
            : currentAccount.connected
              ? "대기"
              : "대기",
      tone: holdingsQueryReady || currentState.last_live_positions_sync_at ? "positive" : holdingsQueryStatus === "error" ? "danger" : currentAccount.connected ? "warning" : "muted",
      detail: holdingsQueryDetail || (currentState.last_live_positions_sync_at ? `갱신 ${formatDateTime(currentState.last_live_positions_sync_at)}` : "보유 조회"),
      blocking: holdingsQueryStatus === "error",
    },
    {
      label: "스캔",
      value: scanRefreshInProgress ? "갱신 중" : candidateSnapshotStale ? "갱신 필요" : "최신",
      tone: scanStatusTone,
      detail: scanStatusDetail,
      blocking: scanRefreshInProgress || candidateSnapshotStale,
    },
    {
      label: "주문 전송",
      value: gatewayLiveOrdersSummaryValue,
      tone: gatewayLiveOrdersSummaryTone,
      detail: gatewayLiveOrdersSummaryDetail,
      blocking: !gatewayOrderSubmitEnabled,
    },
    {
      label: "시작",
      value: mode === "real" ? (controlSurface.start.enabled ? "시작" : "차단") : "실거래 전환",
      tone: mode === "real" ? (controlSurface.start.enabled ? "positive" : "danger") : "info",
      detail: mode === "real" ? compactReason(controlSurface.start.reason, "조건") : "전환 후 시작",
      blocking: mode === "real" && !controlSurface.start.enabled,
    },
  ];
  const hasStartConfirmBlocker = (text: string) => text.includes("확인 체크");
  const hasStartResyncBlocker = (text: string) => text.includes("계좌 동기화") || text.includes("계좌 재동기화");
  const hasStartScanBlocker = (text: string) => text.includes("스캔 갱신") || text.includes("시작 전 스캔") || text.includes("스캔 오래됨");
  const primaryStartReason = startReasonSummary;
  const startConfirmationPending =
    !controlSurface.start.enabled && hasStartConfirmBlocker(primaryStartReason);
  const startNeedsResync =
    !controlSurface.start.enabled &&
    hasStartResyncBlocker(primaryStartReason);
  const startNeedsScan = !controlSurface.start.enabled && hasStartScanBlocker(primaryStartReason);
  const startResyncLabel = primaryStartReason.includes("재동기화") ? "계좌 재동기화" : "계좌 동기화";
  const startResyncAction = `${startResyncLabel} 후`;
  const detailStages = (() => {
    const blockingStages = accountFlowStages.filter((stage) => stage.blocking);
    if (blockingStages.length) {
      const hasScanBlocker = blockingStages.some((stage) => stage.label === "스캔");
      return blockingStages
        .filter(
          (stage) =>
            !(
              hasScanBlocker &&
              stage.label === "시작" &&
              candidateSnapshotStale &&
              !controlSurface.start.enabled &&
              hasStartScanBlocker(compactReason(stage.detail, ""))
            ),
        )
        .slice(0, 4)
        .map((stage) => {
          if (stage.label === "스캔" && scanRefreshInProgress && !scanProgressValue) {
            return {
              ...stage,
              detail: "",
            };
          }
          if (stage.label !== "시작") return stage;
          const startStageReason = compactReason(stage.detail, "");
          return {
            ...stage,
            label: "시작 차단",
            value: "잠금",
            detail: hasStartResyncBlocker(startStageReason)
              ? startResyncAction
              : hasStartConfirmBlocker(startStageReason)
                ? "체크 후 시작"
                : hasStartScanBlocker(startStageReason)
                  ? "스캔 갱신 후"
                  : stage.detail,
          };
        });
    }
    const fallbackStages = accountFlowStages.filter((stage) => stage.label === "스캔" || stage.label === "시작");
    return fallbackStages.length ? fallbackStages : accountFlowStages.slice(-2);
  })();
  const detailSafetyMessages = controlSurface.safetyMessages.filter((message) => {
    const coveredByStage = detailStages.some(
      (stage) =>
        stage.value === message ||
        stage.detail === message ||
        stage.detail.includes(message) ||
        message.includes(stage.value),
    );
    if (coveredByStage) return false;
    if (message === "인증 미완" && detailStages.some((stage) => stage.label === "로그인" || stage.label === "연결")) return false;
    if (message === "스냅샷 미완" && detailStages.some((stage) => stage.label === "현금")) return false;
    if (message === "스캔 갱신" && detailStages.some((stage) => stage.label === "스캔")) return false;
    if (message === "계좌 동기화 필요" && currentAccount.server_mode !== "real") return false;
    if (message === "실주문 미개방" && currentAccount.server_mode !== "real") return false;
    return true;
  });
  const detailSafetySummary = detailSafetyMessages.length
    ? joinDistinctLabels(
        detailSafetyMessages[0] || null,
        detailSafetyMessages[1] || null,
        detailSafetyMessages.length > 2 ? `외 ${detailSafetyMessages.length - 2}건` : null,
      )
    : "";
  const showDetailSafetyPanel =
    detailSafetyMessages.length > 0 && (detailSafetyMessages.length > 2 || detailSafetySummary.length > 34);
  const engineStateLabel = engineActive ? "실행 중" : "중지";
  const accountMatrixValue = accountFinancialReady
    ? "현금"
    : !currentAccount.connected
      ? disconnectedAccountLabel(currentAccount)
    : cashQueryStatus === "error"
      ? "현금 조회"
    : cashQueryStatus === "empty"
      ? "현금 없음"
        : connectedNeedsAccountWindow || currentAccount.auth_status === "needs_password"
          ? "비번 입력"
          : currentAccount.connected
            ? "현금 조회"
            : "대기";
  const accountMatrixTone: BadgeTone = accountFinancialReady
    ? "positive"
    : connectedNeedsAccountWindow || currentAccount.last_error || cashQueryStatus === "error" || cashQueryStatus === "empty"
      ? "danger"
      : currentAccount.connected
        ? "warning"
        : "muted";
  const accountMatrixDetail =
    !currentAccount.connected
      ? disconnectedAccountDetail(currentAccount)
      : cashQueryStatus === "empty"
        ? compactAccount ? `계좌 ${compactAccount}` : "현금"
      : !accountFinancialReady
        ? compactAccount
          ? `${compactAccount} · 현금 조회`
          : "현금 조회"
        : compactAccount || "현금";
  const accountMatrixActionDisabled = actionBusy !== null || !currentAccount.connected;
  const accountMatrixActionLabel = !currentAccount.connected ? (isExternalGatewayDisconnected(currentAccount) ? "Gateway 확인 후 현금" : "로그인 후 현금") : actionBusy === "refresh" ? "현금 조회..." : "현금 조회";
  const gatewayOrderDetail = controlSurface.start.enabled
    ? "체크"
    : !currentAccount.connected
      ? isExternalGatewayDisconnected(currentAccount) ? "Gateway 확인 후" : "로그인 후"
      : currentAccount.server_mode !== "real"
        ? simulationServerConnected
          ? "실서버 전환"
          : "실서버 필요"
      : startNeedsResync
        ? `${startResyncLabel} 필요`
      : startConfirmationPending
          ? "체크 후"
        : startNeedsScan || candidateSnapshotStale
        ? "스캔 갱신"
          : connectedNeedsAccountWindow || currentAccount.auth_status === "needs_password"
            ? "비번 수정"
            : currentAccount.auth_status !== "ready"
              ? "인증"
              : liveBlockers.length > 1
                ? `차단 ${liveBlockers.length}개`
                : "사유";
  const scanEngineMatrixValue = scanRefreshInProgress
    ? scanProgressValue || "갱신 중"
    : candidateSnapshotStale
      ? "갱신 필요"
      : "최신";
  const scanEngineMatrixDetail = scanRefreshInProgress
    ? scanProgressPassLabel
      ? [scanProgressPassLabel, scanProgressUpdatedText].filter(Boolean).join(" · ")
      : "집계 중"
    : candidateSnapshotStale
      ? engineActive
        ? "중지 후 갱신"
        : currentState.snapshot_scanned_at
          ? `마지막 ${formatDateTime(currentState.snapshot_scanned_at)}`
          : "갱신 가능"
      : [currentState.snapshot_scanned_at ? `최근 ${formatDateTime(currentState.snapshot_scanned_at)}` : "대기", scanRefreshPublishLabel, scanPublicWebRefreshLabelText]
          .filter(Boolean)
          .join(" · ");
  const controlMatrixRows: StageCard[] = [
    {
      label: "연결",
      value: currentAccount.connected ? (simulationServerConnected ? "모의 서버" : realServerConnected ? "실서버" : serverModeUnknown ? "실거래 확인" : "실서버 아님") : disconnectedAccountLabel(currentAccount),
      tone: currentAccount.connected ? (simulationServerConnected ? "danger" : "positive") : "danger",
      actionKey: "connection",
      detail: currentAccount.connected ? (simulationServerConnected ? "모의 서버" : "실서버") : disconnectedAccountDetail(currentAccount),
    },
    {
      label: "계좌",
      value: accountMatrixValue,
      tone: accountMatrixTone,
      detail: accountMatrixDetail,
      actionKey: "account",
    },
    {
      label: "스캔",
      value: scanEngineMatrixValue,
      tone: scanRefreshInProgress ? "info" : candidateSnapshotStale ? "warning" : engineActive ? "positive" : "muted",
      detail: scanEngineMatrixDetail,
      chips: scanSummaryChips,
      actionKey: "scan",
    },
    {
      label: "주문 전송",
      value: gatewayLiveOrdersSummaryValue,
      tone: gatewayLiveOrdersSummaryTone,
      detail: gatewayLiveOrdersSummaryDetail,
      actionKey: "liveOrders",
    },
    {
      label: "시작",
      value: controlSurface.start.enabled ? "시작 가능" : "잠금",
      tone: controlSurface.start.enabled ? "positive" : "warning",
      detail: gatewayOrderDetail,
    },
  ];
  const renderControlMatrixAction = (row: StageCard) => {
    switch (row.actionKey) {
      case "connection":
        return currentAccount.connected ? (
          <a
            className="matrix-action-button"
            href={gatewaySessionConsoleUrl}
            target="_blank"
            rel="noreferrer"
            aria-label={connectionMatrixActionLabel}
            title={connectionMatrixActionLabel}
          >
            {renderResponsiveActionLabel(connectionMatrixActionLabel)}
          </a>
        ) : (
          <button
            type="button"
            className="matrix-action-button"
            onClick={disconnectedPrepareAction}
            disabled={actionBusy !== null}
            aria-label={externalGatewayMode ? "Gateway 콘솔 열기" : "다시 로그인"}
          >
            {renderResponsiveActionLabel(externalGatewayMode ? "Gateway 콘솔 열기" : "다시 로그인")}
          </button>
        );
      case "account":
        return (
          <button
            type="button"
            className="matrix-action-button"
            onClick={() => runAccountAction("refresh")}
            disabled={accountMatrixActionDisabled}
            aria-label={accountMatrixActionLabel}
          >
            {renderResponsiveActionLabel(accountMatrixActionLabel)}
          </button>
        );
      case "scan":
        return (
          <button type="button" className="matrix-action-button" onClick={() => void runScanRefresh()} disabled={scanRefreshButtonDisabled} aria-label={scanRefreshButtonLabel}>
            {renderResponsiveActionLabel(scanRefreshButtonLabel)}
          </button>
        );
      case "liveOrders":
        return (
          <button
            type="button"
            className="matrix-action-button"
            onClick={() => runGatewayLiveOrdersUpdate(!gatewayOrderSubmitEnabled)}
            disabled={gatewayLiveOrdersButtonDisabled}
            aria-label={gatewayLiveOrdersButtonLabel}
            title={gatewayLiveOrdersBlockedReason || gatewayLiveOrdersSummaryDetail}
          >
            {renderResponsiveActionLabel(gatewayLiveOrdersButtonLabel)}
          </button>
        );
      default:
        return <span className="matrix-action-note" aria-hidden="true" />;
    }
  };
  const maintenanceRows = [
    !connectLocked
      ? {
          key: "connect",
          label: simulationServerConnected ? "실서버 전환" : "키움 로그인",
          detail: simulationServerConnected ? "모의 서버에서 실서버로 전환합니다." : "로그인 세션을 다시 엽니다.",
          actionLabel: actionBusy === "connect" ? (simulationServerConnected ? "전환..." : "키움 로그인...") : simulationServerConnected ? "실서버 전환" : "키움 로그인",
          onClick: () => runAccountAction("connect"),
          disabled: actionBusy !== null,
          title: simulationServerConnected ? "실서버 전환" : "키움 로그인",
        }
      : null,
    {
      key: "window",
      label: "비번 창",
      detail: "계좌 비밀번호 창을 다시 엽니다.",
      actionLabel: actionBusy === "window" ? "비번 창..." : "비번 창",
      onClick: () => runAccountAction("window"),
      disabled: accountWindowActionDisabled,
      title: "비번 창",
    },
    {
      key: "reset",
      label: "세션 초기화",
      detail: "계좌 세션을 정리하고 다시 준비합니다.",
      actionLabel: actionBusy === "reset" ? "초기화..." : "세션 초기화",
      onClick: () => runAccountAction("reset"),
      disabled: actionBusy !== null,
      title: "세션 초기화",
    },
    {
      key: "logout",
      label: "로그아웃",
      detail: "현재 로그인 세션을 종료합니다.",
      actionLabel: actionBusy === "logout" ? "로그아웃..." : "로그아웃",
      onClick: () => runAccountAction("logout"),
      disabled: actionBusy !== null,
      title: "로그아웃",
    },
    credentialsLocked
      ? {
          key: "password",
          label: "비번 수정",
          detail: "저장된 계좌 비밀번호를 다시 입력합니다.",
          actionLabel: "비번 수정",
          onClick: () => setAllowCredentialEdit(true),
          disabled: actionBusy !== null,
          title: "비번 수정",
        }
      : null,
  ].filter(
    (
      value,
    ): value is {
      key: string;
      label: string;
      detail: string;
      actionLabel: string;
      onClick: () => void;
      disabled: boolean;
      title: string;
    } => Boolean(value),
  );
  const maintenanceHeadingMeta = [
    credentialsLocked ? `${compactAccount || "계좌"} 비번 잠금` : null,
    connectLocked ? (simulationServerConnected ? "실서버 전환 필요" : "실서버 연결 필요") : null,
  ]
    .filter(Boolean)
    .join(" · ");
  const connectionMatrixActionLabel = simulationServerConnected
    ? "실서버 전환"
    : currentAccount.connected && serverModeUnknown
      ? "열기"
    : currentAccount.connected && currentAccount.server_mode !== "real"
      ? "실서버 로그인"
      : isExternalGatewayDisconnected(currentAccount) ? "Gateway 확인" : "로그인";
  const startConclusionLabel = controlSurface.start.enabled
    ? "시작 가능"
    : startConfirmationPending
      ? "시작 확인"
    : startNeedsResync
        ? primaryStartReason.includes("재동기화")
          ? "계좌 재동기화"
          : "계좌 동기화"
        : startNeedsScan
          ? "스캔 갱신"
          : mode === "readonly"
            ? "시작 차단"
            : "시작 불가";
  const startConclusionReason = controlSurface.start.enabled
    ? "체크 후 시작"
    : startConfirmationPending
      ? "체크 후 시작"
      : startNeedsResync
        ? startResyncAction
        : startNeedsScan
          ? "스캔 갱신 후"
      : isExternalGatewayDisconnected(currentAccount) && primaryStartReason.includes("로그인")
        ? "Gateway 연결 확인"
        : primaryStartReason;
  const showLiveStartConfirm = startConfirmationPending || controlSurface.start.enabled || (liveStartConfirmed && !engineActive && realServerConnected);
  const accountSyncWarningActive = hasStartResyncBlocker(primaryStartReason);
  const runtimeWarningMessages = runtimeWarningCodes.flatMap((code, index) => {
    const message = runtimeWarningMessagesRaw[index];
    if (!message) return [];
    if (code === "engine_stopped" && !engineActive) return [];
    if (code === "scan_stale" && candidateSnapshotStale) return [];
    if (code === "live_sync_stale" && (accountSyncWarningActive || currentAccount.server_mode !== "real")) return [];
    return [message];
  });
  const runtimeWarningText = Array.from(new Set(runtimeWarningMessages))
    .filter((message) => !(operatorNotice?.includes(message) || scanStatusDetail.includes(message)))
    .join(" · ");
  const showStartConclusionAlert =
    !controlSurface.start.enabled &&
    !(startNeedsScan && candidateSnapshotStale && !scanRefreshInProgress) &&
    !(gatewayOrderDetail === startConclusionReason && !startNeedsResync && !startConfirmationPending);
  const showStartConclusionSummary =
    showStartConclusionAlert &&
    (startNeedsResync ||
      startConfirmationPending ||
      (detailStages.length === 0 &&
        (startNeedsScan || !currentAccount.connected || mode === "readonly" || detailSafetyMessages.length > 0)));
  const blockerHeadingMeta = showStartConclusionSummary
    ? [startConclusionLabel, startNeedsResync ? startResyncAction : startConclusionReason].filter(Boolean).join(" · ")
    : `차단 ${detailStages.length}`;
  const realTradeSectionMeta = [
    `준비 ${controlMatrixRows.length}`,
    !externalGatewayMode ? `복구 ${maintenanceRows.length}` : null,
    `차단 ${detailStages.length}`,
  ]
    .filter(Boolean)
    .join(" · ");
  const contextCaptionSummary = !contextRiskSummary.enabled
    ? "방어 OFF"
    : contextRiskSummary.maxScore != null
      ? `방어 ${contextRiskSummary.label} ${formatNumber(contextRiskSummary.maxScore, 0)}`
      : `방어 ${contextRiskSummary.label}`;
  const contextPrecloseCaption =
    contextRiskSummary.precloseReadyCount > 0 ? `막판 ${formatNumber(contextRiskSummary.precloseReadyCount, 0)}` : null;
  const candidateBlockerHeadline = localizeReason(blockerTopReasons[0]?.reason) || "주요 차단";
  const candidatePrimaryBlockerCount = blockerTopReasons[0]?.count ?? null;
  const candidateMetaDetail = [
    contextPrecloseCaption,
    blockerTopReasons.length && candidatePrimaryBlockerCount != null
      ? `${candidateBlockerHeadline} ${formatNumber(candidatePrimaryBlockerCount, 0)}건`
      : null,
  ]
    .filter(Boolean)
    .join(" · ");
  const operatorHeroCards = [
    operatorSummary.current,
    operatorSummary.engine,
    operatorSummary.account,
    operatorSummary.scan,
    operatorSummary.issue,
    operatorSummary.action,
  ];
  const operatorHeroPrimaryCards = operatorHeroCards.slice(0, 4);
  const operatorHeadlineSummary = [
    `${operatorSummary.issue.label} ${operatorSummary.issue.value}`.trim(),
    operatorSummary.issue.detail,
    `${operatorSummary.action.label} ${operatorSummary.action.value}`.trim(),
    operatorSummary.action.detail,
  ]
    .filter((value, index, items) => Boolean(value) && items.indexOf(value) === index)
    .join(" · ");
  const commandUtilityRefreshDetail = manualStatusBusy === "all" ? "API와 상태 보드를 다시 확인하는 중입니다." : "서버, 계좌, 스캔 상태를 한 번에 다시 확인합니다.";
  const utilityStatusDetail = scanRefreshInProgress ? "서버, 계좌, 스캔 상태를 다시 확인하는 중입니다." : commandUtilityRefreshDetail;
  const showUtilityStatusDetail = scanRefreshInProgress || manualStatusBusy === "all";
  const commandUtilitySupport = [
    showUtilityStatusDetail ? utilityStatusDetail : null,
    showDeploymentProfileNote ? `${deploymentProfileLabel} · 최소 ${formatNumber(minimumOrderNotional, 0)}원` : null,
  ]
    .filter((value, index, items) => Boolean(value) && items.indexOf(value) === index)
    .join(" · ");
  const engineCommandDetail = controlSurface.start.enabled
    ? "실거래 시작 조건이 갖춰졌습니다."
    : startConclusionReason || compactReason(controlSurface.start.reason || controlSurface.summary, "조건 확인 중");
  const engineCommandLabel = overlapsSummaryText(controlSurface.label, controlSurface.summary) ? null : controlSurface.label;
  const readinessInlineSummary = hasQueryError || !summary || !account ? `${readinessBannerTitle} · ${readinessBannerDetail}` : null;
  const showEngineCommandDetail =
    startConfirmationPending ||
    actionBusy !== null ||
    (!engineActive &&
      !overlapsSummaryText(engineCommandDetail, controlSurface.summary) &&
      !overlapsSummaryText(engineCommandDetail, engineCommandLabel));
  const engineCommandSupport = [showEngineCommandDetail ? engineCommandDetail : null, readinessInlineSummary]
    .filter((value, index, items) => Boolean(value) && items.indexOf(value) === index)
    .join(" · ");
  const commandEngineTone: BadgeTone =
    engineActive || controlSurface.start.enabled
      ? "positive"
      : hasQueryError || Boolean(runtimeWarningText)
        ? "danger"
        : startConfirmationPending
          ? "warning"
          : "info";
  const hasCommandStatus = showOperatorNotice || Boolean(runtimeWarningText);
  const longtermStatusLabel = longtermBoard
    ? longtermBoard.paper_only || longtermBoard.order_enabled === false
      ? "연구 전용"
      : longtermBoard.freshness_status === "fresh"
        ? "준비"
        : "재평가 대기"
    : longtermQuery.isLoading
      ? "불러오는 중"
      : "미연결";
  const longtermStatusTone: BadgeTone = longtermBoard
    ? longtermBoard.paper_only || longtermBoard.order_enabled === false
      ? longtermBoard.freshness_status === "fresh"
        ? "warning"
        : "danger"
      : longtermBoard.freshness_status === "fresh"
        ? "positive"
        : "warning"
    : longtermQuery.isError
      ? "danger"
      : "muted";
  const shorttermSummaryItems = [
    [
      "오늘 신규매수",
      `${formatNumber(dailyBuyBudget.committed_krw, 0)} / ${formatNumber(dailyBuyBudget.cap_krw, 0)}원`,
      `${regimeLabel(dailyBuyBudget.regime_name)} · 목표 ${formatNumber(dailyBuyBudget.target_krw, 0)}원`,
    ],
    ["보유 수", formatNumber(positions.length, 0), currentState.positions_open ? `실보유 ${formatNumber(currentState.positions_open, 0)}` : "포지션 대기"],
    ["대기 주문", formatNumber(currentState.pending_orders_count, 0), currentState.working_live_orders_count ? `실주문 ${formatNumber(currentState.working_live_orders_count, 0)}` : "대기 없음"],
    ["마지막 사이클", formatDateTime(currentState.last_cycle_at), currentState.last_cycle_status ? runtimeTokenLabel(currentState.last_cycle_status) : "사이클 대기"],
  ] as const;
  const livePollIntervalMs = scanRefreshInProgress
    ? AUTOTRADE_BUSY_POLL_MS
    : engineActive
      ? AUTOTRADE_HEARTBEAT_ACTIVE_POLL_MS
      : AUTOTRADE_IDLE_POLL_MS;
  const summaryPollIntervalMs = scanRefreshInProgress
    ? AUTOTRADE_SUMMARY_BUSY_POLL_MS
    : engineActive
      ? AUTOTRADE_SUMMARY_ACTIVE_POLL_MS
      : AUTOTRADE_SUMMARY_IDLE_POLL_MS;
  const latestConsoleDataAt = Math.max(summaryQuery.dataUpdatedAt || 0, statusQuery.dataUpdatedAt || 0);
  const contextFeedStatus = String(currentState.context_feed_status || "OFF").toUpperCase();
  const liveUpdateLabel = summaryQuery.isPending && statusQuery.isPending
    ? "연결 중"
    : summaryQuery.isError && statusQuery.isError
      ? "연결 끊김"
      : currentState.cycle_stalled
        ? "사이클 지연"
        : contextFeedStatus === "STALE"
          ? "CTX 지연"
          : contextFeedStatus === "LIMITED"
            ? "CTX 부분 연결"
      : summaryQuery.isError
        ? "상세 지연"
        : statusQuery.isError
          ? "상태 지연"
      : summaryQuery.isFetching || statusQuery.isFetching
        ? "수신 중"
        : "연결됨";
  const liveUpdateTone: BadgeTone = summaryQuery.isError && statusQuery.isError
    ? "danger"
    : currentState.cycle_stalled
      ? "danger"
      : summaryQuery.isError || statusQuery.isError || ["LIMITED", "STALE"].includes(contextFeedStatus)
      ? "warning"
      : summaryQuery.isPending || statusQuery.isPending || summaryQuery.isFetching || statusQuery.isFetching
        ? "info"
        : "positive";
  const liveUpdateDetail = latestConsoleDataAt
    ? `화면 수신 ${formatDateTime(new Date(latestConsoleDataAt).toISOString())} · 엔진 ${formatNumber(livePollIntervalMs / 1_000, 1)}초 · 상세 ${formatNumber(summaryPollIntervalMs / 1_000, 0)}초`
    : "첫 상태 수신 대기";
  const operationalOrders = currentState.operational_order_summary ?? null;
  const executionLimits = currentState.execution_limits ?? null;
  const contextWatchCount = currentState.context_watch_count ?? currentState.live_watch_set?.count ?? displayWatchBoard.length;
  const contextLiveCount = currentState.context_live_count ?? currentState.live_watch_set?.live_count ?? 0;
  const candidateSnapshotCount = currentState.candidate_snapshot_count
    ?? currentSummary.total_candidates
    ?? currentState.candidate_count
    ?? (summary ? derivedCandidates.length : null);
  const cycleActionableCount = currentState.last_cycle_summary?.actionable_count;
  const actionableCandidateDetail = candidateSnapshotStale
    ? "통과 집계 대기"
    : cycleActionableCount != null
      ? `직전 통과 ${formatNumber(cycleActionableCount, 0)}`
      : summary
        ? `상위 ${formatNumber(Math.min(30, derivedCandidates.length), 0)}개 중 통과 ${formatNumber(displayBuyReviewCandidates.length, 0)}`
        : "통과 집계 대기";
  const dailyBudgetReady = dailyBuyBudget.cap_krw != null;
  const dailyBudgetBasis = dailyBuyBudget.reason
    ? localizeReason(dailyBuyBudget.reason)
    : dailyBudgetReady
      ? `${regimeLabel(dailyBuyBudget.regime_name)} · 장세 강도와 계좌자산 기준`
      : "장세·계좌 상태 수신 대기";
  const dailyBudgetValue = dailyBudgetReady
    ? `${formatNumber(dailyBuyBudget.committed_krw, 0)} / ${formatNumber(dailyBuyBudget.cap_krw, 0)}원`
    : "한도 계산 대기";
  const maxNewBuysPerCycle = executionLimits?.max_new_buys_per_cycle
    ?? (summary ? currentState.max_new_buys_per_cycle : null);
  const effectiveCycleBuyCap = currentState.last_cycle_summary?.cycle_buy_cap;
  const cycleBuyCapDetail = effectiveCycleBuyCap != null
    ? `직전 사이클 ${formatNumber(effectiveCycleBuyCap, 0)}건`
    : `설정 상한 ${formatNumber(maxNewBuysPerCycle, 0)}건`;
  const ctxTopRiskDetail = contextRiskSummary.maxScore == null
    ? "CTX 집계 대기"
    : `최고 ${formatNumber(contextRiskSummary.maxScore, 0)} · ${contextRiskSummary.topRiskName}`;
  const orderSummaryValue = operationalOrders
    ? `체결 ${formatNumber(operationalOrders.filled, 0)} · 대기 ${formatNumber(operationalOrders.pending, 0)}`
    : "거래 집계 대기";
  const blockedOrderAttempts = operationalOrders?.blocked_attempts ?? 0;
  const orderSummaryDetail = operationalOrders
    ? `주문 ${formatNumber(operationalOrders.broker_order_total, 0)} · 실패 ${formatNumber(operationalOrders.rejected_or_failed, 0)} · 차단 ${formatNumber(blockedOrderAttempts, 0)} · 보유 ${formatNumber(currentState.positions_open ?? positions.length, 0)}`
    : summary
      ? `최근 주문 ${formatNumber(orders.length, 0)} · 보유 ${formatNumber(positions.length, 0)}`
      : "상세 상태 수신 대기";
  const sharedStatusItems = [
    ["단기 엔진", currentState.cycle_stalled ? "사이클 지연" : engineStateLabel, `주문전송 ${gatewayLiveOrdersSummaryValue} · 마지막 ${formatDateTime(currentState.last_cycle_at)}`, currentState.cycle_stalled ? "danger" : engineActive ? "positive" : "muted"],
    ["장기 엔진", longtermStatusLabel, longtermBoard?.refresh_policy?.rebalance_interval ? `주기 ${longtermRebalanceLabel(longtermBoard.refresh_policy.rebalance_interval)}` : "종가 재평가형", longtermStatusTone],
    ["모니터링", `${formatNumber(contextLiveCount, 0)} / ${formatNumber(contextWatchCount, 0)}개`, `CTX ${runtimeTokenLabel(currentState.context_feed_status)} · 후보 ${formatNumber(candidateSnapshotCount, 0)} · ${actionableCandidateDetail}`, ["LIVE", "READY"].includes(contextFeedStatus) ? "positive" : "warning"],
    ["CTX 위험 방어", `${contextBrakeChecked ? "ON" : "OFF"} · ${contextRiskSummary.label}`, `${ctxTopRiskDetail} · 주문 추격 진행률 아님`, contextRiskSummary.tone],
    ["오늘 거래", orderSummaryValue, orderSummaryDetail, operationalOrders?.rejected_or_failed || blockedOrderAttempts ? "warning" : "info"],
    ["신규매수 한도", dailyBudgetValue, `${dailyBudgetBasis} · ${cycleBuyCapDetail}`, dailyBuyBudget.regime_name === "risk_off" || !dailyBudgetReady ? "warning" : "info"],
    ["추천 가중치", summary && runtimeProfileApplied ? weightsLabel(appliedCandidateScoreWeights) : "적용 확인 중", `${premarketPolicyStatusText} · ${candidateAppliedAtText}`, premarketPolicyHasIssue || !runtimeProfileApplied ? "warning" : "info"],
  ] as const;
  const operatorPolicyLine = "동일 계좌 사용 · 버킷 분리 · 포지션 공유 금지";
  const renderCandidateEmptyState = (title: string) =>
    candidateSnapshotStale ? null : renderOpenEmptyState(title, "실시간 후보가 들어오면 여기에 바로 표시됩니다.");
  const renderOpenEmptyState = (title: string, description?: string) => (
    <div className="autotrade-empty-shell">
      <EmptyState title={title} description={description} />
    </div>
  );
  const renderCandidateTable = (rows: DerivedCandidate[], emptyTitle: string, emptyDescription?: string) =>
    rows.length ? (
      <ScannerResultsTable
        rows={rows.map((row) => ({ ...row, signal_state: candidateSignalState(row) }))}
        labels={{ code: "코드", name: "종목", state: "상태", total: "매수", pattern: "이유" }}
        showCodeColumn={false}
        showMobileList={false}
        tableShellClassName="autotrade-table-shell autotrade-read-table-shell autotrade-candidate-table-shell"
        tableClassName="data-table insight-table autotrade-table autotrade-table-dense autotrade-candidate-table"
        renderNameCell={(row) => (
          <div className="cell-stack">
            <strong>{row.name || row.code}</strong>
            <span className="cell-subtle">
              {tradeSetupLabel(row.trade_setup) ? `${tradeSetupLabel(row.trade_setup)} · ${row.group_key || row.code}` : row.group_key || row.code}
            </span>
          </div>
        )}
        renderStateCell={(row) => (
          <div className="cell-stack">
            <StatusBadge tone={row.tierTone}>{row.tierLabel}</StatusBadge>
            <span className="cell-subtle">
              {[executionStateLabel(row.runtime_execution_status || row.execution_status), candidateStatusSummary(row)].filter(Boolean).join(" · ")}
            </span>
          </div>
        )}
        renderTotalCell={(row) => (
          <div className="cell-stack">
            <strong>
              {formatNumber(row.entry_min, 0)} - {formatNumber(row.entry_max, 0)}
            </strong>
            <span className="cell-subtle">{candidateEntryDetail(row)}</span>
          </div>
        )}
        renderPatternCell={(row) => (
          <div className="cell-stack">
            <strong>{candidateReasonSummary(row)}</strong>
            <span className="cell-subtle">{candidateReasonDetail(row)}</span>
          </div>
        )}
        trailingColumns={[
          {
            header: "손익",
            dataLabel: "손익",
            renderCell: (row) => (
              <div className="cell-stack">
                <strong>손절 {formatNumber(row.stop_loss, 0)}</strong>
                {candidateTargetSummary(row) ? <span className="cell-subtle">{candidateTargetSummary(row)}</span> : null}
              </div>
            ),
          },
          {
            header: "제한",
            dataLabel: "제한",
            renderCell: (row) => candidateRestriction(row),
          },
        ]}
      />
    ) : (
      renderOpenEmptyState(emptyTitle, emptyDescription)
    );

  return (
    <div className="page-grid">
      <Panel
        title="자동매매"
        className="page-main page-main-wide detail-workspace workspace-shell-console autotrade-shell-panel"
      >
        <section className="hero-stats autotrade-hero-stats" aria-label="자동매매 요약">
          {operatorHeroPrimaryCards.map((item) => (
            <div key={item.label} className={`autotrade-hero-stat is-${item.tone}`}>
              <span>{item.label}</span>
              <strong>{item.value}</strong>
              <p>{item.detail}</p>
            </div>
          ))}
        </section>
        {operatorHeadlineSummary ? <p className="autotrade-headline-summary">{operatorHeadlineSummary}</p> : null}
        <div className="autotrade-live-status-head">
          <div>
            <strong>실시간 엔진 현황</strong>
            <span>{liveUpdateDetail}</span>
          </div>
          <StatusBadge tone={liveUpdateTone}>{liveUpdateLabel}</StatusBadge>
        </div>
        <div className="autotrade-shared-status-strip autotrade-live-status-strip" aria-label="실시간 엔진 현황">
          {sharedStatusItems.map(([label, value, detail, tone]) => (
            <div key={label} className={`autotrade-shared-status-item is-${tone}` as const}>
              <span>{label}</span>
              <strong>{value}</strong>
              <small>{detail}</small>
            </div>
          ))}
        </div>
        <PortfolioFundingOverview state={currentState} positions={positions} />
        <div className="autotrade-policy-strip" role="note">
          <span>{operatorPolicyLine}</span>
        </div>

        <div className="workspace-content-console autotrade-shell-body">
          <WorkspaceSection variant="strong" className="autotrade-section-shell autotrade-command-surface" ariaLabel="자동매매 제어">
            <WorkspaceSectionHeader className="autotrade-section-head" copyClassName="autotrade-section-copy" copy={<h3>제어</h3>} />
            <div className="autotrade-command-layout">
              {hasCommandStatus ? (
                <div className="autotrade-command-status-strip">
                  {showOperatorNotice ? <p className={`autotrade-inline-note ${operatorNoticeClass}`.trim()}>{operatorNoticeDisplay}</p> : null}
                  {runtimeWarningText ? <p className="autotrade-inline-note is-danger">{runtimeWarningText}</p> : null}
                </div>
              ) : null}
              <div className="autotrade-command-grid">
                <WorkspaceMetaPanel tone="info" className="autotrade-section-meta-panel autotrade-command-utility-panel" ariaLabel="로컬 운영 확인">
                  <div className="autotrade-command-utility-row is-compact">
                    <div className="autotrade-command-utility-copy">
                      <p className="autotrade-section-meta-line">
                        <small>로컬 확인</small>
                        <strong>추격위험 방어</strong>
                      </p>
                      {commandUtilitySupport ? <p className="autotrade-section-meta-support">{commandUtilitySupport}</p> : null}
                    </div>
                    <div className="autotrade-command-utility-actions">
                      <label className={`autotrade-ctx-toggle ${contextBrakeVisualOn ? "is-on" : "is-off"}`} title={contextBrakeToggleTitle}>
                        <input
                          type="checkbox"
                          checked={contextBrakeChecked}
                          aria-label={`추격위험 방어 ${contextBrakeToggleState}`}
                          disabled={contextBrakeToggleDisabled}
                          onChange={(event) => toggleContextBrake(event.target.checked)}
                        />
                        <span aria-hidden="true" />
                        <em>{contextBrakeToggleVisibleState}</em>
                      </label>
                      <button type="button" className="soft-button" onClick={refreshConsole} disabled={actionBusy !== null || manualStatusBusy !== null}>
                        {manualStatusBusy === "all" ? "전체 확인 중..." : "전체 확인"}
                      </button>
                    </div>
                  </div>
                </WorkspaceMetaPanel>

                <WorkspaceMetaPanel tone={commandEngineTone} className="autotrade-section-meta-panel autotrade-command-engine-panel" ariaLabel="실거래 엔진 명령">
                  <div className="autotrade-engine-command-copy">
                    <p className="autotrade-section-meta-line">
                      <small>{engineCommandLabel || "엔진"}</small>
                      <strong>{controlSurface.summary}</strong>
                    </p>
                    {engineCommandSupport ? <p className="autotrade-section-meta-support">{engineCommandSupport}</p> : null}
                  </div>
                  <div className="autotrade-engine-command-cluster">
                    {showLiveStartConfirm ? (
                      <label className="autotrade-live-confirm-row">
                        <input type="checkbox" checked={liveStartConfirmed} onChange={(event) => setLiveStartConfirmed(event.target.checked)} />
                        <span>시작 확인</span>
                      </label>
                    ) : null}
                    <div className="autotrade-engine-actions autotrade-engine-command-actions">
                      <button
                        type="button"
                        className="primary-button"
                        onClick={() => runControlAction("start", "real")}
                        disabled={actionBusy !== null || !controlSurface.start.enabled}
                        title={localizeReason(controlSurface.start.reason) || primaryStartReason}
                      >
                        {actionBusy === "start" ? "시작 중..." : "엔진 시작"}
                      </button>
                      {controlSurface.stop.enabled || actionBusy === "stop" ? (
                        <button
                          type="button"
                          className="soft-button"
                          onClick={() => runControlAction("stop", "real")}
                          disabled={actionBusy !== null || !controlSurface.stop.enabled}
                          title={localizeReason(controlSurface.stop.reason) || compactReason(controlSurface.stop.reason, "엔진 상태 확인")}
                        >
                          {actionBusy === "stop" ? "중지 중..." : "엔진 중지"}
                        </button>
                      ) : null}
                    </div>
                  </div>
                </WorkspaceMetaPanel>
              </div>
            </div>
          </WorkspaceSection>

          <div className="autotrade-engine-grid">
            <WorkspaceSection className="autotrade-open-section autotrade-section-shell autotrade-engine-lane autotrade-shortterm-lane">
              <WorkspaceSectionHeader
                className="autotrade-section-head"
                copyClassName="autotrade-section-copy"
                copy={
                  <>
                    <div className="autotrade-engine-title-row">
                      <h3>단기 엔진</h3>
                      <div className="autotrade-engine-badges">
                        <StatusBadge tone="info">실시간 운용</StatusBadge>
                        <StatusBadge tone={engineActive ? "positive" : "muted"}>{engineStateLabel}</StatusBadge>
                      </div>
                    </div>
                    <p className="autotrade-section-meta">{controlSurface.summary}</p>
                  </>
                }
              />
              <div className="autotrade-engine-summary-strip">
                {shorttermSummaryItems.map(([label, value, detail]) => (
                  <div key={label} className="autotrade-engine-summary-metric">
                    <span>{label}</span>
                    <strong>{value}</strong>
                    <small>{detail}</small>
                  </div>
                ))}
              </div>
              <WorkspaceMetaPanel tone={contextRiskSummary.tone} className="autotrade-section-meta-panel autotrade-shortterm-meta-panel">
                <p className="autotrade-section-meta-line">
                  <small>맥락</small>
                  <strong>{contextCaptionSummary}</strong>
                  {candidateMetaDetail ? <span>{candidateMetaDetail}</span> : null}
                </p>
                <p className="autotrade-section-meta-support">{scanSummaryInlineText || "실시간 후보, 감시, 차단, 보유 기록을 한 화면에서 봅니다."}</p>
              </WorkspaceMetaPanel>

              <WorkspaceMetaPanel tone={!runtimeProfileApplied || premarketPolicyHasIssue || anomalyRiskWeightDirty ? "warning" : "info"} className="autotrade-section-meta-panel autotrade-score-basis-panel">
                <div className="autotrade-score-basis-grid">
                  <div className="autotrade-score-basis-controls">
                    <p className="autotrade-section-meta-line">
                      <small>선택 프로필</small>
                      <strong>{premarketProfileId}</strong>
                      <span>{premarketPolicyStatusText}</span>
                    </p>
                    <p className="autotrade-section-meta-support">
                      {regimeLabel(premarketParameterPolicy?.selected_regime)} · 장세 강도 {formatNumber(premarketParameterPolicy?.market_strength, 1)} · {runtimeProfileApplied ? weightsLabel(appliedCandidateScoreWeights) : "새 기준 적용 확인 중"}
                    </p>
                    <p className="autotrade-section-meta-support">
                      {runtimeProfileApplied ? `적용 ${candidateAppliedAtText}` : "적용 대기"} · 스캔 {formatDateTime(candidateBasisScannedAt)} · 후보 {formatNumber(currentState.candidate_snapshot_count ?? currentState.candidate_count, 0)}
                    </p>
                  </div>

                  <div className="autotrade-score-basis-status">
                    <p className="autotrade-section-meta-line">
                      <small>주간 탐색·장전 적용</small>
                      <strong>{weightOptimizationStatusText}</strong>
                      <span>{formatDateTime(currentState.last_candidate_weight_optimization_at)}</span>
                    </p>
                    <p className="autotrade-section-meta-support">
                      {weightOptimizationText || "주간 검증 결과를 기다리는 중입니다."} · {automaticPromotionStatusText}
                    </p>
                    <p className={`autotrade-section-meta-support${premarketPolicyHasIssue ? " is-warning" : ""}`}>
                      {premarketValidationText}
                    </p>
                    <p className="autotrade-section-meta-support">
                      주간 탐색: 점수·진입 기준 · 매일 조정: 장세·계좌 한도 · 배분곡선·ramp: 검증 기본값
                    </p>
                  </div>

                  <div className="autotrade-score-basis-simulation">
                    <p className="autotrade-section-meta-line">
                      <small>공매도·대차 감점 한도</small>
                      <strong>-{formatNumber(appliedAnomalyRiskWeights.max_penalty, 1)}점</strong>
                      <span>사용자 조절값</span>
                    </p>
                    <div className="autotrade-score-weight-row" aria-label="공매도 대차 최대 감점">
                      <label className="autotrade-score-weight-control">
                        <span>최대 감점</span>
                        <input
                          type="number"
                          min={0}
                          max={10}
                          step={1}
                          value={anomalyRiskWeights.max_penalty}
                          disabled={anomalyRiskWeightControlDisabled}
                          onChange={(event) => updateAnomalyRiskWeight("max_penalty", Number(event.target.value))}
                        />
                      </label>
                    </div>
                    <p className="autotrade-section-meta-support">
                      공매도·대차 감점의 최대치만 조절합니다. 이 값만으로 매도하지 않습니다.
                    </p>
                    <div className="autotrade-score-basis-actions">
                      <button type="button" className="soft-button" onClick={resetAnomalyRiskWeight} disabled={anomalyRiskWeightControlDisabled}>
                        기본값
                      </button>
                      <button
                        type="button"
                        className="primary-button"
                        onClick={() => void runScanRefresh({ applyAnomalyDraft: true })}
                        disabled={anomalyRiskWeightApplyDisabled}
                        title={anomalyRiskWeightApplyReason}
                      >
                        {actionBusy === "scan" ? "후보 갱신 중..." : "최대 감점 저장"}
                      </button>
                    </div>
                  </div>
                </div>
              </WorkspaceMetaPanel>

              <WorkspaceMetaPanel tone={dailyBuyBudget.regime_name === "risk_off" ? "warning" : "info"} className="autotrade-section-meta-panel">
                <p className="autotrade-section-meta-line">
                  <small>오늘 신규매수 예산 상한</small>
                  <strong>
                    {formatNumber(dailyBuyBudget.committed_krw, 0)} / {formatNumber(dailyBuyBudget.cap_krw, 0)}원
                  </strong>
                  <span>{regimeLabel(dailyBuyBudget.regime_name)} · 목표 {formatNumber(dailyBuyBudget.target_krw, 0)}원</span>
                </p>
                <p className="autotrade-section-meta-support">{dailyBuyBudgetDetail}</p>
                <p className="autotrade-section-meta-support">근거 · {dailyBudgetBasis}</p>
                <p className="autotrade-section-meta-support">
                  장세 강도와 계좌자산에 따라 자동 설정되는 집행 상한입니다. 목표치는 매수를 강제하지 않습니다.
                </p>
                {regimeDeploymentPreview ? (
                  <p className="autotrade-section-meta-support is-warning">
                    장세별 보유비중 · {regimeDeploymentPreviewDetail} · 목표치 강제 매수·강제 매도 없음
                  </p>
                ) : null}
              </WorkspaceMetaPanel>

              <div className="autotrade-shortterm-stack">
                <WorkspaceSection
                  className={`autotrade-open-section autotrade-data-pane autotrade-section-shell autotrade-section-shell-main autotrade-data-pane-wide autotrade-data-pane-balanced${
                    candidateSnapshotStale ? " is-stale-candidate" : ""
                  }${candidateSnapshotStale ? "" : " has-section-tabs"}`}
                >
                  <WorkspaceSectionHeader
                    className="autotrade-section-head"
                    copyClassName="autotrade-section-copy"
                    actionsClassName={candidateSnapshotStale ? "autotrade-section-status" : "autotrade-section-actions autotrade-section-tabs"}
                    copy={<h3>후보</h3>}
                    actions={
                      candidateSnapshotStale ? (
                        <StatusBadge tone="warning">스캔 갱신 필요</StatusBadge>
                      ) : (
                        <WorkspaceTabBar
                          items={primaryTabs.map(([key, label, count]) => ({ key, label, count }))}
                          activeKey={activeTab}
                          onSelect={setActiveTab}
                          ariaLabel="후보 보기"
                          compact
                          hideZeroCounts
                        />
                      )
                    }
                  />

                  <div className="autotrade-pane-body">
                    {candidateSnapshotStale ? (
                      <WorkspaceMetaPanel className="autotrade-section-meta-panel autotrade-stale-panel">
                        <div className="autotrade-stale-panel-copy">
                          <strong>후보 보드를 다시 갱신해야 합니다.</strong>
                          <p>{scanStatusDetail}</p>
                        </div>
                        <div className="autotrade-stale-panel-actions">
                          <button
                            type="button"
                            className="soft-button autotrade-scan-refresh-button autotrade-candidate-stale-action"
                            onClick={() => void runScanRefresh()}
                            disabled={scanRefreshButtonDisabled}
                            title={scanRefreshButtonReason}
                          >
                            {scanRefreshButtonLabel}
                          </button>
                          {scanSummaryInlineText ? <p className="autotrade-stale-panel-summary">{scanSummaryInlineText}</p> : null}
                        </div>
                      </WorkspaceMetaPanel>
                    ) : null}
                    {activeTab === "watch" ? (displayWatchBoard.length ? renderCandidateTable(displayWatchBoard, "감시 후보 없음") : renderCandidateEmptyState("감시 후보 없음")) : null}
                    {activeTab === "recommendations" ? (displayDerivedCandidates.length ? renderCandidateTable(displayDerivedCandidates, "전체 후보 없음") : renderCandidateEmptyState("전체 후보 없음")) : null}
                    {activeTab === "buyReview" ? (displayBuyReviewCandidates.length ? renderCandidateTable(displayBuyReviewCandidates, "엔진 통과 후보 없음") : renderCandidateEmptyState("엔진 통과 후보 없음")) : null}
                    {activeTab === "blocked" ? (displayBlockedCandidates.length ? renderCandidateTable(displayBlockedCandidates, "차단 후보 없음") : renderCandidateEmptyState("차단 후보 없음")) : null}
                  </div>
                </WorkspaceSection>

                <WorkspaceSection className="autotrade-open-section autotrade-section-shell autotrade-side-ledger has-section-tabs">
                  <WorkspaceSectionHeader
                    className="autotrade-section-head"
                    copyClassName="autotrade-section-copy"
                    actionsClassName="autotrade-section-actions autotrade-section-tabs"
                    copy={<h3>기록</h3>}
                    actions={
                      <WorkspaceTabBar
                        items={ledgerTabs.map(([key, label, count]) => ({ key: key as "positions" | "orders", label, count }))}
                        activeKey={ledgerTab}
                        onSelect={(key) => setLedgerTab(key)}
                        ariaLabel="기록 보기"
                        compact
                      />
                    }
                  />

                  <div className="autotrade-pane-body">
                    {ledgerTab === "positions" ? (
                      positions.length ? (
                        <ScannerResultsTable
                          rows={positions.map((row) => ({ ...row, signal_state: "NEUTRAL" }))}
                          labels={{ code: "코드", name: "종목", state: "상태", total: "보유", pattern: "손익" }}
                          showCodeColumn={false}
                          showMobileList={false}
                          showStateColumn={false}
                          tableShellClassName="autotrade-table-shell autotrade-read-table-shell"
                          tableClassName="data-table insight-table autotrade-table autotrade-table-dense"
                          renderNameCell={(row) => (
                            <div className="cell-stack">
                              <strong>{row.name || row.code}</strong>
                              <span className="cell-subtle">{row.code}{row.non_universe_position ? " · 운영 외부" : ""}</span>
                            </div>
                          )}
                          renderTotalCell={(row) => (
                            <div className="cell-stack">
                              <strong>{formatNumber(row.qty, 0)}주</strong>
                              <span className="cell-subtle">{positionHoldingSummary(row)}</span>
                            </div>
                          )}
                          renderPatternCell={(row) => (
                            <div className="cell-stack">
                              <strong>{formatNumber(row.current_price, 0)}</strong>
                              <span className="cell-subtle">{positionProfitSummary(row)}</span>
                            </div>
                          )}
                          trailingColumns={[
                            {
                              header: "판단",
                              dataLabel: "판단",
                              renderCell: (row) => (
                                <div className="cell-stack">
                                  <strong>{positionActionSummary(row)}</strong>
                                  {trimRepeatedLeadLabel(positionActionSummary(row), runtimeTokenLabel(row.status), runtimeTokenLabel(row.last_action)) ? (
                                    <span className="cell-subtle">
                                      {trimRepeatedLeadLabel(positionActionSummary(row), runtimeTokenLabel(row.status), runtimeTokenLabel(row.last_action))}
                                    </span>
                                  ) : null}
                                </div>
                              ),
                            },
                            {
                              header: "손절·익절",
                              dataLabel: "손절·익절",
                              renderCell: (row) => (
                                <div className="cell-stack">
                                  <strong>{positionExitPlan(row)}</strong>
                                  <span className="cell-subtle">{positionExitPlanDetail(row)}</span>
                                </div>
                              ),
                            },
                            {
                              header: "업데이트",
                              dataLabel: "업데이트",
                              renderCell: (row) => formatDateTime(row.synced_at || row.updated_at),
                            },
                          ]}
                        />
                      ) : (
                        renderOpenEmptyState(positionsEmptyTitle)
                      )
                    ) : null}

                    {ledgerTab === "orders" ? (
                      orders.length ? (
                        <ScannerResultsTable<OrderRow & { name: string; signal_state: string }>
                          rows={orders.map((row) => ({ ...row, name: row.name || row.code, signal_state: "NEUTRAL" }))}
                          labels={{ code: "코드", name: "종목", state: "시간", total: "사유", pattern: "상태" }}
                          showCodeColumn={false}
                          showMobileList={false}
                          tableShellClassName="autotrade-table-shell autotrade-read-table-shell"
                          tableClassName="data-table insight-table autotrade-table autotrade-table-dense"
                          renderNameCell={(row) => (
                            <div className="cell-stack">
                              <strong>{row.name || row.code}</strong>
                              <span className="cell-subtle">{row.code}{row.non_universe_order ? " · 운영 외부" : ""}</span>
                            </div>
                          )}
                          renderStateCell={(row) => formatDateTime(row.ts)}
                          renderTotalCell={(row) => (
                            <div className="cell-stack">
                              <strong>{localizeReason(row.reason || "--")}</strong>
                              {orderReferenceLabel(row) ? <span className="cell-subtle">{orderReferenceLabel(row)}</span> : null}
                            </div>
                          )}
                          renderPatternCell={(row) => (
                            <div className="cell-stack">
                              <strong>{orderActionLabel(row.action)}</strong>
                              <span className="cell-subtle">{joinDistinctLabels(runtimeTokenLabel(row.status), runtimeTokenLabel(row.broker_mode))}</span>
                            </div>
                          )}
                          trailingColumns={[
                            {
                              header: "체결",
                              dataLabel: "체결",
                              renderCell: (row) => (
                                <div className="cell-stack">
                                  <strong>{formatNumber(row.fill_price ?? row.submitted_price ?? row.price, 0)}</strong>
                                  <span className="cell-subtle">{orderFillSummary(row)}</span>
                                </div>
                              ),
                            },
                            {
                              header: "손익",
                              dataLabel: "손익",
                              renderCell: (row) => formatSignedNumber(row.realized_pnl, 0),
                            },
                          ]}
                        />
                      ) : (
                        renderOpenEmptyState(ordersEmptyTitle)
                      )
                    ) : null}
                  </div>
                </WorkspaceSection>
              </div>
            </WorkspaceSection>

            <LongTermEnginePanel
              board={longtermBoard}
              engineState={longtermEngineState}
              isLoading={longtermQuery.isLoading}
              actionBusy={Boolean(actionBusy && String(actionBusy).startsWith("longterm"))}
              errorText={longtermQuery.isError ? localizeReason(getErrorMessage(longtermQuery.error)) : null}
              onStartEngine={() => void runLongTermEngineAction("start")}
              onStopEngine={() => void runLongTermEngineAction("stop")}
              onRunCloseCycle={() => void runLongTermEngineAction("close")}
              onRunNextSessionOrders={() => void runLongTermEngineAction("orders")}
            />
          </div>

          <WorkspaceSection className="autotrade-open-section autotrade-section-shell autotrade-side-engine autotrade-runtime-lane">
            <WorkspaceSectionHeader
              className="autotrade-section-head"
              copyClassName="autotrade-section-copy"
              copy={
                <>
                  <h3>실거래</h3>
                  <p className="autotrade-section-meta">{realTradeSectionMeta}</p>
                </>
              }
            />

            <div className="autotrade-subsection-stack">
              <section className="autotrade-subsection is-primary" aria-label="연결과 실거래 시작 상태">
                <WorkspaceSectionHeader
                  className="autotrade-subsection-head"
                  copyClassName="autotrade-subsection-copy autotrade-subsection-copy-inline"
                  copy={
                    <>
                      <strong>운용 준비</strong>
                      <span>{`확인 ${controlMatrixRows.length}`}</span>
                    </>
                  }
                />
                <div className="table-shell autotrade-table-shell autotrade-read-table-shell autotrade-engine-table-shell">
                  <table className="data-table autotrade-engine-table" aria-label="운용 준비 상태">
                    <thead>
                      <tr>
                        <th>항목</th>
                        <th>상태</th>
                        <th>세부</th>
                        <th>작업</th>
                      </tr>
                    </thead>
                    <tbody>
                      {controlMatrixRows.map((row) => (
                        <tr key={row.label}>
                          <td data-label="항목">
                            <span className="autotrade-engine-table-label">{row.label}</span>
                          </td>
                          <td data-label="상태">
                            <strong className={`autotrade-engine-state is-${row.tone}`}>{row.value}</strong>
                          </td>
                          <td data-label="세부">
                            <div className="cell-stack">
                              <span className="cell-subtle">{row.detail}</span>
                              {row.chips?.length ? <span className="cell-subtle">{row.chips.map((chip) => chip.label).join(" · ")}</span> : null}
                            </div>
                          </td>
                          <td data-label="작업">
                            <div className="autotrade-engine-table-action autotrade-control-item-action">{renderControlMatrixAction(row)}</div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>

              {!externalGatewayMode ? (
                <section className="autotrade-subsection" aria-label="계좌 복구">
                  <WorkspaceSectionHeader
                    className="autotrade-subsection-head"
                    copyClassName="autotrade-subsection-copy autotrade-subsection-copy-inline"
                    copy={
                      <>
                        <strong>계좌 복구</strong>
                        <span>{maintenanceHeadingMeta || `작업 ${maintenanceRows.length}`}</span>
                      </>
                    }
                  />
                  <div className="table-shell autotrade-table-shell autotrade-read-table-shell autotrade-engine-table-shell">
                    <table className="data-table autotrade-engine-table autotrade-engine-table-actions">
                      <thead>
                        <tr>
                          <th>작업</th>
                          <th>설명</th>
                          <th>실행</th>
                        </tr>
                      </thead>
                      <tbody>
                        {maintenanceRows.map((row) => (
                          <tr key={row.key}>
                            <td data-label="작업">
                              <span className="autotrade-engine-table-label">{row.label}</span>
                            </td>
                            <td data-label="설명">
                              <span className="cell-subtle">{row.detail}</span>
                            </td>
                            <td data-label="실행">
                              <div className="autotrade-engine-table-action">
                                <button
                                  type="button"
                                  className="matrix-action-button autotrade-maintenance-action"
                                  onClick={row.onClick}
                                  disabled={row.disabled}
                                  aria-label={row.actionLabel}
                                  title={row.title}
                                >
                                  {renderResponsiveActionLabel(row.actionLabel)}
                                </button>
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
              ) : null}

              <section className="autotrade-subsection" aria-label="현재 차단">
                <WorkspaceSectionHeader
                  className="autotrade-subsection-head"
                  copyClassName="autotrade-subsection-copy"
                  copy={
                    <>
                      <div className="autotrade-subsection-copy-inline">
                        <strong>현재 차단</strong>
                        <span>{blockerHeadingMeta}</span>
                      </div>
                      {!showDetailSafetyPanel && detailSafetySummary ? <p className="autotrade-subsection-support is-danger">{detailSafetySummary}</p> : null}
                    </>
                  }
                />

                <div className="table-shell autotrade-table-shell autotrade-read-table-shell autotrade-engine-table-shell">
                  <table className="data-table autotrade-engine-table autotrade-engine-detail-table">
                    <thead>
                      <tr>
                        <th>항목</th>
                        <th>상태</th>
                        <th>이유</th>
                      </tr>
                    </thead>
                    <tbody>
                      {detailStages.map((stage) => (
                        <tr key={stage.label}>
                          <td data-label="항목">
                            <span className="autotrade-engine-table-label">{stage.label}</span>
                          </td>
                          <td data-label="상태">
                            <strong className={`autotrade-engine-state is-${stage.tone}`}>{stage.value}</strong>
                          </td>
                          <td data-label="이유">
                            <span className="cell-subtle">{stage.detail}</span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {showDetailSafetyPanel ? (
                  <WorkspaceMetaPanel tone="danger" className="autotrade-section-meta-panel">
                    {detailSafetyMessages.map((message) => (
                      <p key={message} className="autotrade-section-meta-support">{message}</p>
                    ))}
                  </WorkspaceMetaPanel>
                ) : null}
              </section>
            </div>
          </WorkspaceSection>
        </div>
      </Panel>
    </div>
  );
}
