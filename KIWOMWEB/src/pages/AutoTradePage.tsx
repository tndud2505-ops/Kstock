import { useEffect, useMemo, useState } from "react";
import type { PointerEvent as ReactPointerEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { connectAccountApi, fetchAccountAuthStatus, logoutAccountSession, openAccountWindow, prepareAccountSession, refreshAccountOverview, resetAccountSession, saveAccountConfig } from "../api/accountApi";
import { fetchAutoTradeSummary, refreshAutoTradeScan, setAutoTradeMode, setContextBrakeEnabled, startAutoTrade, stopAutoTrade } from "../api/autotradeApi";
import { EmptyState } from "../components/common/EmptyState";
import { Panel } from "../components/common/Panel";
import { StatusBadge } from "../components/common/StatusBadge";
import { useSelectedStockStore } from "../stores/selectedStockStore";
import type { AccountOverview } from "../types/account";
import type {
  AutoTradeCandidate,
  AutoTradeCycleSummary,
  AutoTradeMode,
  AutoTradeReadiness,
  AutoTradeScanRefreshDetail,
  AutoTradeState,
  OrderRow,
  PositionRow,
} from "../types/autotrade";
import { localizeSystemReason } from "../utils/localizeSystemReason";

type AutoTradeTab = "watch" | "recommendations" | "buyReview" | "blocked" | "positions" | "orders";
type BusyAction = "connect" | "prepare" | "window" | "refresh" | "reset" | "logout" | "apply" | "scan" | "start" | "stop" | "paper" | "real" | "ctx";
type BadgeTone = "danger" | "warning" | "positive" | "muted" | "info";
type ControlMode = "paper" | "real";
type CandidateTier = "ready" | "priority" | "monitor" | "blocked";
type WatchLevel = "entry-window" | "near-entry" | "active" | "tight" | "exit" | "passive" | "blocked";
const ACTIVE_ENGINE_STATES = new Set(["INIT_DATA_LOADING", "ACCOUNT_SYNCING", "BUILDING_SNAPSHOT", "PRICE_WARMUP", "READY", "RUNNING", "PAUSED"]);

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
  active?: boolean;
};

type ControlSurfaceState = {
  tone: BadgeTone;
  label: string;
  summary: string;
  start: ControlButtonState;
  stop: ControlButtonState;
  paper: ControlButtonState;
  real: ControlButtonState;
  safetyMessages: string[];
};

type StageCard = {
  label: string;
  value: string;
  tone: BadgeTone;
  detail: string;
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

type ResizablePaneKey = "candidate" | "ledger";
type ScanRefreshScope = "skip" | "partial" | "full";

const PANE_HEIGHT_STORAGE_KEYS: Record<ResizablePaneKey, string> = {
  candidate: "kiwoom.autotrade.candidatePaneHeight",
  ledger: "kiwoom.autotrade.ledgerPaneHeight",
};
const PANE_HEIGHT_LIMITS: Record<ResizablePaneKey, { min: number; max: number }> = {
  candidate: { min: 300, max: 820 },
  ledger: { min: 300, max: 740 },
};
const PANE_HEIGHT_DEFAULTS: Record<ResizablePaneKey, number> = {
  candidate: 380,
  ledger: 430,
};

function clampPaneHeight(key: ResizablePaneKey, value: number) {
  const limit = PANE_HEIGHT_LIMITS[key];
  return Math.min(limit.max, Math.max(limit.min, Math.round(value)));
}

function readStoredPaneHeight(key: ResizablePaneKey) {
  if (typeof window === "undefined") return PANE_HEIGHT_DEFAULTS[key];
  const raw = window.localStorage.getItem(PANE_HEIGHT_STORAGE_KEYS[key]);
  const parsed = raw ? Number.parseInt(raw, 10) : Number.NaN;
  return Number.isFinite(parsed) ? clampPaneHeight(key, parsed) : PANE_HEIGHT_DEFAULTS[key];
}

function formatNumber(value?: number | null, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  return new Intl.NumberFormat("ko-KR", { maximumFractionDigits: digits }).format(value);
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
      return "갱신 생략";
    case "partial":
      return "부분 대상 점검";
    case "full":
      return "전체 대상 점검";
    default:
      return null;
  }
}

function scanRefreshScopeHeadline(scope?: ScanRefreshScope | null, options?: { stale?: boolean }) {
  if (scope === "skip") {
    return options?.stale ? "직전 요청 생략" : "최신 스냅샷 유지";
  }
  return scanRefreshScopeLabel(scope);
}

function scanRefreshReasonLabel(reason?: string | null) {
  switch (reason) {
    case "fresh_snapshot":
      return "현재 freshness 유지";
    case "target_is_subset_of_full_universe":
      return "부분 대상 점검";
    case "target_matches_full_universe":
      return "전체 대상 점검";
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
    parts.push(`재조회 예상 ${formatNumber(requeryCount, 0)}종목`);
  }
  return parts.length ? parts.join(" · ") : null;
}

function scanRefreshIssueLabel(reason?: string | null) {
  switch (reason) {
    case "scan_refresh_blocked_engine_active":
      return "최근 갱신 차단";
    case "start_scan_refresh_cooldown":
      return "최근 갱신 대기";
    case "start_scan_refresh_in_progress":
      return "최근 갱신 진행 중";
    case "start_scan_refresh_interrupted":
      return "최근 갱신 중단";
    case "start_scan_refresh_failed":
      return "최근 갱신 실패";
    case "start_scan_refresh_still_stale":
      return "최근 갱신 재확인 필요";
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

function formatToken(value?: string | null) {
  if (!value) return "--";
  const normalized = value.trim().toLowerCase();
  const localized = {
    ok: "정상",
    error: "오류",
    unavailable: "미수신",
    restricted: "제한",
    unknown: "미확인",
    stopped: "중지됨",
    running: "실행 중",
    paused: "일시정지",
    readonly: "조회 전용",
    paper: "모의",
    real: "실거래",
  }[normalized];
  if (localized) return localized;
  return value
    .split("_")
    .map((token) => token.charAt(0).toUpperCase() + token.slice(1).toLowerCase())
    .join(" ");
}

function localizeReason(value?: string | null) {
  value = value ?? "";
  return localizeSystemReason(value);
}

function formatPriceSources(sources?: Record<string, number> | null) {
  if (!sources) return "--";
  const parts = Object.entries(sources)
    .filter(([, count]) => count > 0)
    .map(([source, count]) => `${source} ${count}`);
  return parts.length ? parts.join(" / ") : "--";
}

function normalizeMode(mode?: string | null): AutoTradeMode {
  if (mode === "real") return "real";
  if (mode === "paper") return "paper";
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

function accountTone(account?: AccountOverview | null): BadgeTone {
  switch (account?.auth_status) {
    case "ready":
      return "positive";
    case "simulation":
      return "danger";
    case "connected":
    case "needs_password":
      return "warning";
    case "error":
      return "danger";
    default:
      return "muted";
  }
}

function accountLabel(account?: AccountOverview | null) {
  switch (account?.auth_status) {
    case "ready":
      return "계좌 준비 완료";
    case "simulation":
      return "모의 서버";
    case "connected":
      return "세션 연결됨";
    case "needs_password":
      return "비밀번호 필요";
    case "error":
      return "인증 오류";
    default:
      return "미연결";
  }
}

function accountSummary(account?: AccountOverview | null) {
  switch (account?.auth_status) {
    case "ready":
      return "실계좌 정보와 주문용 인증 정보가 준비되어 있습니다.";
    case "simulation":
      return "현재 모의 서버로 연결되어 실매매가 차단되었습니다. KHOpenAPI/Kiwoom 창을 종료한 뒤 실서버로 다시 로그인하세요.";
    case "connected":
      return "키움 세션은 연결됐지만 계좌 힌트 또는 4자리 비밀번호 확인이 더 필요합니다.";
    case "needs_password":
      return "4자리 계좌 비밀번호를 저장·적용해야 실거래 준비 단계로 넘어갑니다.";
    case "error":
      return localizeReason(account?.last_error) || "계좌 인증 단계에서 오류가 발생했습니다. 계좌 상태를 새로고침한 뒤 다시 확인해 주세요.";
    default:
      return "키움 로그인 또는 계좌 세션이 연결되지 않았습니다.";
  }
}

function credentialSourceLabel(account?: AccountOverview | null) {
  if (!account) return "--";
  if (account.credential_source === "runtime") return "임시 적용";
  if (account.credential_source === "env") return "환경 변수";
  return "없음";
}

function modeTone(mode: AutoTradeMode): BadgeTone {
  if (mode === "real") return "danger";
  if (mode === "paper") return "warning";
  return "muted";
}

function modeLabel(mode: AutoTradeMode) {
  if (mode === "real") return "실거래";
  if (mode === "paper") return "모의";
  return "조회 전용";
}

function engineTone(state: AutoTradeState): BadgeTone {
  if (state.last_cycle_status === "ERROR") return "danger";
  if (state.is_engine_active || ACTIVE_ENGINE_STATES.has(String(state.engine_state || "").toUpperCase())) return "positive";
  if (state.readiness?.can_start) return "warning";
  return "muted";
}

function engineLabel(state: AutoTradeState) {
  if (state.last_cycle_status === "ERROR") return "사이클 오류";
  const engineState = String(state.engine_state || "").toUpperCase();
  if (engineState === "PAUSED") return "일시정지";
  if (engineState === "READY") return "준비됨";
  if (engineState === "PRICE_WARMUP") return "가격 준비";
  if (engineState === "BUILDING_SNAPSHOT") return "스냅샷 준비";
  if (engineState === "ACCOUNT_SYNCING") return "계좌 동기화";
  if (engineState === "INIT_DATA_LOADING") return "데이터 준비";
  if (engineState === "RUNNING") return "실행 중";
  if (state.is_engine_active || ACTIVE_ENGINE_STATES.has(engineState)) return engineState || "실행 중";
  if (state.engine_state === "STOPPED" && state.readiness?.can_start) return "시작 가능";
  if (state.engine_state === "STOPPED") return "중지됨";
  return state.engine_state || "미확인";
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
      return { tierLabel: "지금 매수 검토", tierTone: "positive" };
    case "priority":
      return { tierLabel: "상위 감시", tierTone: "info" };
    case "blocked":
      return { tierLabel: "매수 차단", tierTone: "danger" };
    default:
      return { tierLabel: "후보 관찰", tierTone: "muted" };
  }
}

function watchMeta(level: WatchLevel): Pick<DerivedCandidate, "watchLabel" | "watchTone"> {
  switch (level) {
    case "entry-window":
      return { watchLabel: "진입 구간", watchTone: "positive" };
    case "near-entry":
      return { watchLabel: "진입 근처", watchTone: "warning" };
    case "active":
      return { watchLabel: "집중 감시", watchTone: "info" };
    case "tight":
      return { watchLabel: "추격 주의", watchTone: "warning" };
    case "exit":
      return { watchLabel: "익절 점검", watchTone: "danger" };
    case "blocked":
      return { watchLabel: "감시 제외", watchTone: "danger" };
    default:
      return { watchLabel: "일반 감시", watchTone: "muted" };
  }
}

function tradeSetupLabel(value?: string | null) {
  switch (value) {
    case "breakout":
      return "돌파 매수";
    case "pullback":
      return "눌림 매수";
    case "rebound":
      return "반등 매수";
    case "breakdown_follow":
      return "이탈 경고";
    default:
      return value || "--";
  }
}

function executionStateLabel(value?: string | null) {
  switch (value) {
    case "now":
      return "지금 확인";
    case "wait":
      return "대기";
    case "chase_forbidden":
      return "추격 금지";
    default:
      return value || "--";
  }
}

function candidateWhy(row: DerivedCandidate) {
  const executionReason = (row as DerivedCandidate & { trade_plan?: { execution_reason?: string | null } }).trade_plan?.execution_reason;
  return localizeReason(executionReason || row.watch_reason || row.reason || row.warning_text || row.block_reason) || "현재 추천 근거가 아직 비어 있습니다.";
}

function candidateRestriction(row: DerivedCandidate) {
  if (row.block_reason) return localizeReason(row.block_reason);
  if (row.preflight_blockers?.length) return localizeReason(row.preflight_blockers[0]);
  if (row.warning_text) return localizeReason(row.warning_text);
  if (!row.actionable && row.execution_status === "wait") return "진입 가격 구간에 아직 도달하지 않아 대기 중입니다.";
  if (!row.actionable && row.execution_status === "chase_forbidden") return "진입 구간을 넘어 추격매수 금지 상태입니다.";
  if (row.actionable) return "현재 조건상 매수 검토가 가능한 후보입니다.";
  return "현재는 감시 전용 후보입니다.";
}

function candidatePrecloseLabel(row: DerivedCandidate) {
  const score = row.preclose_entry_score != null ? ` ${formatNumber(row.preclose_entry_score, 0)}점` : "";
  if (row.preclose_entry_ready) return `장막판 선매수 가능${score}`;
  if (row.preclose_entry_score != null) return `장막판 선매수 보류${score}`;
  return "장막판 판단 없음";
}

function candidateWatchCode(row: DerivedCandidate) {
  const raw = row.watch_level || row.candidate_tier || "";
  return raw ? raw.toString().replace(/_/g, " ") : "WATCH NONE";
}

function candidateWatchReason(row: DerivedCandidate) {
  return localizeReason(row.watch_reason) || "감시 사유는 아직 별도로 기록되지 않았습니다.";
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
      headline: "CTX 추격위험 방어 비활성",
      helperText: "CTX 수치는 보여주되 진입 제동에는 반영하지 않는 상태입니다.",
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
      headline: missingCtx ? "CTX 추격위험 점수 대기" : "최신 스캔 후 재평가",
      helperText: missingCtx
        ? "CTX 수치가 아직 준비되지 않았습니다. 마지막 스캔이 정리되기 전까지는 해석을 미루세요."
        : "현재 CTX 수치는 마지막 스캔 기준 참고치입니다. 하락 예측이 아니라 추격위험 경고로만 읽어야 합니다.",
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
      headline: "CTX 추격위험 평가 대기",
      helperText: "후보와 컨텍스트 데이터가 아직 부족해 CTX 해석을 보류합니다.",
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
      label: "익절 점검",
      tone: "danger",
      headline: "추격위험 높음 · 보유 리스크 우선 점검",
      helperText: "CTX 높음은 하락 확정이 아니라 리더·그룹·시장 약화 속에서 후속 탄력 실패 위험이 커졌다는 뜻입니다.",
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
      label: "추격 주의",
      tone: "warning",
      headline: "추격위험 높음 · 신규 진입 엄격 모드",
      helperText: "신규 진입은 더 보수적으로 보고, 눌림 재정렬이나 스캔 갱신 뒤 다시 판단하는 편이 낫습니다.",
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
    label: "정상 감시",
    tone: "positive",
    headline: "추격위험 낮음",
    helperText: "CTX 낮음은 추격위험 경고가 약하다는 뜻이지, 매수 확정 신호는 아닙니다.",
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

function renderStepList(items: string[], emptyText: string, className = "inline-step-list") {
  if (!items.length) {
    return <span className="cell-subtle">{emptyText}</span>;
  }
  return (
    <ol className={className}>
      {items.map((item, index) => (
        <li key={`${index}-${item}`}>{item}</li>
      ))}
    </ol>
  );
}

function renderIndexedMeta(items: string[], emptyText: string) {
  return renderStepList(items, emptyText, "inline-step-list inline-step-list-compact");
}

function positionExitPlan(row: PositionRow) {
  if (row.current_price != null && row.stop_loss != null && row.current_price <= row.stop_loss) {
    return "손절 구간 진입";
  }
  if (row.current_price != null && row.target_2 != null && row.current_price >= row.target_2) {
    return "2차 익절 구간";
  }
  if (!row.partial_taken && row.current_price != null && row.target_1 != null && row.current_price >= row.target_1) {
    return "1차 익절 구간";
  }
  return "보유 유지 / 계획 감시";
}

function positionActionSummary(row: PositionRow) {
  if (row.current_price != null && row.stop_loss != null && row.current_price <= row.stop_loss) {
    return "손절가 아래입니다. 보유 수량 정리가 우선입니다.";
  }
  if (row.current_price != null && row.target_2 != null && row.current_price >= row.target_2) {
    return "2차 목표가 도달 구간입니다. 잔량 정리 여부를 확인하세요.";
  }
  if (!row.partial_taken && row.current_price != null && row.target_1 != null && row.current_price >= row.target_1) {
    return "1차 목표가 도달 구간입니다. 절반 익절을 검토하세요.";
  }
  if (row.partial_taken) {
    return "1차 익절 후 잔량 추적 중입니다. 2차 목표가와 손절가를 같이 봅니다.";
  }
  return "아직 보유 유지 구간입니다. 손절가와 목표가를 계속 감시합니다.";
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
    const rightPct = normalizedPositionPercent(right) ?? Number.NEGATIVE_INFINITY;
    const leftPct = normalizedPositionPercent(left) ?? Number.NEGATIVE_INFINITY;
    if (rightPct !== leftPct) return rightPct - leftPct;
    return (right.qty ?? 0) - (left.qty ?? 0);
  });
}

function sortOrders(rows: OrderRow[]) {
  return [...rows].sort((left, right) => `${right.ts}`.localeCompare(`${left.ts}`));
}

function buildReadinessStages(account: AccountOverview, readiness: AutoTradeReadiness | null | undefined, state: AutoTradeState): StageCard[] {
  const liveReady = Boolean(readiness?.live_ready);
  const blockers = readiness?.live_blockers || [];
  const syncStatus = firstText(state.last_live_sync_status, state.last_cycle_summary?.live_sync_status) || "미동기화";
  const syncDetail = localizeReason(firstText(state.last_live_sync_error, state.last_account_sync_error)) || `최근 동기화 ${formatDateTime(state.last_account_sync_at)}`;

  return [
    {
      label: "운용 모드",
      value: account.backend || "미확인",
      tone: account.backend === "real" ? "positive" : "warning",
      detail: account.server_mode === "real" ? "실서버 세션" : account.server_mode === "simulation" ? "모의 서버 세션" : "서버 모드 미확인",
    },
    {
      label: "로그인",
      value: account.connected ? "연결됨" : "미연결",
      tone: account.connected ? "positive" : "danger",
      detail: account.connected ? "키움 데스크톱 세션 연결됨" : "키움 로그인이 필요합니다.",
    },
    {
      label: "계좌",
      value: account.resolved_account_no || "미설정",
      tone: account.resolved_account_no ? "positive" : "warning",
      detail: account.resolved_account_no ? `계좌 힌트 ${account.account_hint || "--"} 확인됨` : "계좌 힌트가 없거나 일치하지 않습니다.",
    },
    {
      label: "비밀번호",
      value: account.password_configured ? "설정됨" : "없음",
      tone: account.password_configured ? "positive" : "warning",
      detail: account.password_configured ? `출처 ${credentialSourceLabel(account)}` : "4자리 주문 비밀번호가 적용되지 않았습니다.",
    },
    {
      label: "동기화",
      value: formatToken(syncStatus),
      tone: state.last_live_sync_error || state.last_account_sync_error ? "danger" : "info",
      detail: syncDetail,
    },
    {
      label: "실거래 준비",
      value: liveReady ? "가능" : "차단",
      tone: liveReady ? "positive" : "danger",
      detail: liveReady ? "제어 조건도 열리면 실거래 모드 전환이 가능합니다." : localizeReason(blockers[0] || state.live_trading_reason) || "실거래 전제 조건이 아직 부족합니다.",
    },
  ];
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
  const paperExplicit = firstBoolean(state.controls?.modes?.paper?.enabled, state.controls?.modes?.paper?.available, state.paper_mode_available);
  const realExplicit = firstBoolean(state.controls?.modes?.real?.enabled, state.controls?.modes?.real?.available, state.real_mode_available);

  const startReason = localizeReason(firstText(state.controls?.start?.reason, state.start_reason));
  const stopReason = localizeReason(firstText(state.controls?.stop?.reason, state.stop_reason));
  const paperReason = localizeReason(firstText(state.controls?.modes?.paper?.reason, state.paper_mode_reason, switchReason));
  const realReason = localizeReason(firstText(state.controls?.modes?.real?.reason, state.real_mode_reason, switchReason, liveTradingReason));

  const start: ControlButtonState = { enabled: false, reason: "", active: engineRunning };
  if (mode === "readonly") {
    start.reason = "운용 모드가 정해지기 전에는 엔진을 시작할 수 없습니다.";
  } else if (engineRunning) {
    start.reason = "엔진이 이미 실행 중입니다.";
  } else if (globalAvailable === false) {
    start.reason = globalReason || "제어 연결이 현재 응답하지 않습니다.";
  } else if (startExplicit === false) {
    start.reason = startReason || "시작 조건이 아직 막혀 있습니다.";
  } else if (mode === "real" && liveTradingAvailable === false && startExplicit !== true) {
    start.reason = liveTradingReason || "실거래가 아직 불가능합니다.";
  } else if (mode === "real" && !realServerConnected) {
    start.reason = "실서버 세션이 아직 붙지 않았습니다.";
  } else if (mode === "real" && !accountReady) {
    start.reason = accountSummary(account);
  } else if (mode === "real" && !realReadinessReady) {
    start.reason = readinessFirstBlocker || liveTradingReason || "실거래 준비 상태가 아직 열리지 않았습니다.";
  } else if (mode === "real" && liveTradingAvailable !== true) {
    start.reason = liveTradingReason || "실거래 허용 상태를 확인하지 못했습니다.";
  } else if (mode === "real" && !liveStartConfirmed) {
    start.reason = "실거래 시작은 확인 체크를 해야만 요청할 수 있습니다.";
  } else {
    start.enabled = true;
    start.reason = mode === "real" ? "현재 조건상 실거래 엔진 시작 요청이 가능합니다." : "현재 조건상 모의 엔진 시작 요청이 가능합니다.";
  }

  const stop: ControlButtonState = { enabled: false, reason: "", active: engineRunning };
  if (!engineRunning) {
    stop.reason = "엔진이 이미 중지 상태입니다.";
  } else if (globalAvailable === false) {
    stop.reason = globalReason || "제어 연결이 현재 응답하지 않습니다.";
  } else if (stopExplicit === false) {
    stop.reason = stopReason || "중지 조건이 아직 막혀 있습니다.";
  } else {
    stop.enabled = true;
    stop.reason = "즉시 엔진 중지 요청이 가능합니다.";
  }
  const paper: ControlButtonState = { enabled: false, reason: "", active: mode === "paper" };
  if (mode === "paper") {
    paper.reason = "이미 모의 모드입니다.";
  } else if (globalAvailable === false) {
    paper.reason = globalReason || "모드 전환 경로가 현재 응답하지 않습니다.";
  } else if (switchAvailable === false || paperExplicit === false) {
    paper.reason = paperReason || "현재는 모의 모드 전환이 허용되지 않습니다.";
  } else {
    paper.enabled = true;
    paper.reason = "현재 엔진 대상을 모의 모드로 전환합니다.";
  }

  const real: ControlButtonState = { enabled: false, reason: "", active: mode === "real" };
  if (mode === "real") {
    real.reason = "이미 실거래 모드입니다.";
  } else if (globalAvailable === false) {
    real.reason = globalReason || "모드 전환 경로가 현재 응답하지 않습니다.";
  } else if (switchAvailable === false || realExplicit === false) {
    real.reason = realReason || "현재는 실거래 모드 전환이 허용되지 않습니다.";
  } else if (liveTradingAvailable === false) {
    real.reason = liveTradingReason || "실거래 조건이 아직 부족합니다.";
  } else if (!realServerConnected) {
    real.reason = "실서버 세션이 아직 붙지 않았습니다.";
  } else if (!accountReady) {
    real.reason = accountSummary(account);
  } else {
    real.enabled = true;
    real.reason = "현재 엔진 대상을 실거래 모드로 전환합니다.";
  }

  const protectiveStatus = state.protective_order_status;
  const autoManagedMissingCount = protectiveStatus?.auto_managed_positions_missing_risk_levels ?? 0;
  const manualWatchMissingCount = protectiveStatus?.manual_watch_positions_missing_risk_levels ?? 0;
  const autoManagedMissingPreview = (protectiveStatus?.auto_managed_missing_risk_positions ?? []).slice(0, 3).join(", ");
  const manualWatchMissingPreview = (protectiveStatus?.manual_watch_missing_risk_positions ?? []).slice(0, 3).join(", ");
  const protectiveMessages = [
    autoManagedMissingCount > 0
      ? `자동관리 포지션 ${autoManagedMissingCount}건의 손절/익절 기준이 비어 있습니다.${autoManagedMissingPreview ? ` ${autoManagedMissingPreview}` : ""}`
      : "",
    manualWatchMissingCount > 0
      ? `수동/기존 보유 ${manualWatchMissingCount}건은 자동매도 기준 없이 감시만 합니다.${manualWatchMissingPreview ? ` ${manualWatchMissingPreview}` : ""}`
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
      tone: "muted",
      label: "제어 경로 미사용",
      summary: globalReason || "현재 화면에서는 운용 제어를 사용할 수 없습니다.",
      start,
      stop,
      paper,
      real,
      safetyMessages,
    };
  }

  if (state.last_cycle_status === "ERROR") {
    return {
      tone: "danger",
      label: "사이클 오류",
      summary: localizeReason(state.last_cycle_error) || "가장 최근 자동매매 사이클이 실패했습니다.",
      start,
      stop,
      paper,
      real,
      safetyMessages,
    };
  }

  if (engineRunning) {
    return {
      tone: "positive",
      label: "엔진 실행 중",
      summary: `${modeLabel(mode)} 모드에서 엔진이 실행 중입니다.`,
      start,
      stop,
      paper,
      real,
      safetyMessages,
    };
  }

  if (start.enabled || paper.enabled || real.enabled) {
    return {
      tone: "info",
      label: "제어 준비됨",
      summary: `${modeLabel(mode)} 기준으로 실행 가능한 제어 항목이 있습니다.`,
      start,
      stop,
      paper,
      real,
      safetyMessages,
    };
  }

  return {
    tone: "warning",
    label: "준비 대기",
    summary: firstText(start.reason, real.reason, paper.reason, state.live_trading_reason) || "준비 조건 때문에 엔진 제어가 막혀 있습니다.",
    start,
    stop,
    paper,
    real,
    safetyMessages,
  };
}

export function AutoTradePage() {
  const navigate = useNavigate();
  const { setSelectedStock } = useSelectedStockStore();
  const [activeTab, setActiveTab] = useState<AutoTradeTab>("recommendations");
  const [actionBusy, setActionBusy] = useState<BusyAction | null>(null);
  const [actionMessage, setActionMessage] = useState("");
  const [accountHintInput, setAccountHintInput] = useState("");
  const [accountPasswordInput, setAccountPasswordInput] = useState("");
  const [allowCredentialEdit, setAllowCredentialEdit] = useState(false);
  const [liveStartConfirmed, setLiveStartConfirmed] = useState(false);
  const [authFlowPending, setAuthFlowPending] = useState(false);
  const [ledgerTab, setLedgerTab] = useState<"positions" | "orders">("positions");
  const [candidatePaneHeight, setCandidatePaneHeight] = useState(() => readStoredPaneHeight("candidate"));
  const [ledgerPaneHeight, setLedgerPaneHeight] = useState(() => readStoredPaneHeight("ledger"));

  useEffect(() => {
    window.localStorage.setItem(PANE_HEIGHT_STORAGE_KEYS.candidate, String(candidatePaneHeight));
  }, [candidatePaneHeight]);

  useEffect(() => {
    window.localStorage.setItem(PANE_HEIGHT_STORAGE_KEYS.ledger, String(ledgerPaneHeight));
  }, [ledgerPaneHeight]);

  function startPaneResize(key: ResizablePaneKey, event: ReactPointerEvent<HTMLButtonElement>) {
    event.preventDefault();
    const handle = event.currentTarget;
    handle.setPointerCapture?.(event.pointerId);
    const startY = event.clientY;
    const startHeight = key === "candidate" ? candidatePaneHeight : ledgerPaneHeight;
    const setHeight = key === "candidate" ? setCandidatePaneHeight : setLedgerPaneHeight;
    const previousUserSelect = document.body.style.userSelect;
    document.body.style.userSelect = "none";
    const onPointerMove = (moveEvent: PointerEvent) => {
      moveEvent.preventDefault();
      setHeight(clampPaneHeight(key, startHeight + moveEvent.clientY - startY));
    };
    const onPointerUp = () => {
      handle.releasePointerCapture?.(event.pointerId);
      document.body.style.userSelect = previousUserSelect;
      document.removeEventListener("pointermove", onPointerMove, true);
      document.removeEventListener("pointerup", onPointerUp, true);
      document.removeEventListener("pointercancel", onPointerUp, true);
    };
    document.addEventListener("pointermove", onPointerMove, true);
    document.addEventListener("pointerup", onPointerUp, true);
    document.addEventListener("pointercancel", onPointerUp, true);
  }

  const summaryQuery = useQuery({
    queryKey: ["autotrade", "summary", 30],
    queryFn: () => fetchAutoTradeSummary(30),
    refetchInterval: (query) => {
      const state = (query.state.data as { state?: AutoTradeState } | undefined)?.state;
      if (authFlowPending) return false;
      return actionBusy === "scan" || (actionBusy === "start" && state?.mode === "real") || state?.scan_refresh_in_progress ? 1_500 : 90_000;
    },
    refetchOnWindowFocus: false,
    staleTime: actionBusy === "start" || actionBusy === "scan" ? 0 : 60_000,
  });

  const accountQuery = useQuery({
    queryKey: ["account", "auth-status"],
    queryFn: () => fetchAccountAuthStatus(),
    refetchInterval: authFlowPending ? false : 90_000,
    refetchOnWindowFocus: false,
    staleTime: 60_000,
  });

  const summary = summaryQuery.data ?? null;
  const account = accountQuery.data ?? null;
  const isLoading = summaryQuery.isPending || accountQuery.isPending;
  const hasQueryError = summaryQuery.isError || accountQuery.isError;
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
    mode: "paper",
    last_cycle_status: summaryQuery.isError ? "ERROR" : "UNAVAILABLE",
    last_cycle_error: summaryQuery.isError ? getErrorMessage(summaryQuery.error) : "자동매매 요약 정보를 아직 불러오지 못했습니다.",
    pending_orders_count: 0,
    working_live_orders_count: 0,
    buy_window_open: false,
    buy_gate_reason: "자동매매 요약 정보를 아직 불러오지 못했습니다.",
    market_phase: "restricted",
    positions_open: 0,
    orders_today_realized_pnl: 0,
    candidate_count: 0,
    max_new_buys_per_cycle: 1,
    live_trading_available: false,
    live_trading_reason: "계좌 상태와 자동매매 상태를 먼저 복구해야 합니다.",
    readiness: {
      requested_mode: "paper",
      live_ready: false,
      live_blockers: ["계좌 개요 또는 자동매매 요약 정보가 아직 없습니다."],
      can_start: false,
      account: {},
    },
    control_available: true,
    start_available: false,
    start_reason: "자동매매 요약 정보가 없어 시작 상태를 판단할 수 없습니다.",
    stop_available: false,
    stop_reason: "엔진 상태를 아직 알 수 없습니다.",
    mode_switch_available: false,
    mode_switch_reason: "자동매매 요약 정보가 없어 모드 전환을 판단할 수 없습니다.",
    paper_mode_available: false,
    paper_mode_reason: "자동매매 요약 정보가 없어 모의 모드 전환을 판단할 수 없습니다.",
    real_mode_available: false,
    real_mode_reason: "계좌 준비 상태를 먼저 복구해야 합니다.",
    controls: {
      start: { available: false, enabled: false, reason: "자동매매 요약 정보가 아직 없습니다." },
      stop: { available: false, enabled: false, reason: "엔진 상태를 아직 알 수 없습니다." },
      modes: {
        paper: { available: false, enabled: false, reason: "자동매매 요약 정보가 아직 없습니다." },
        real: { available: false, enabled: false, reason: "계좌 준비 상태를 먼저 복구해야 합니다." },
      },
    },
  };

  useEffect(() => {
    if (!account?.account_hint) return;
    setAccountHintInput((current) => (current.trim() ? current : account.account_hint || ""));
  }, [account?.account_hint]);

  useEffect(() => {
    if (!account?.connected || !account?.password_configured || account?.auth_status === "needs_password") {
      setAllowCredentialEdit(false);
      setAccountPasswordInput("");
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
  const monitorOnlyCandidates = useMemo(
    () =>
      sortWatchCandidates(
        derivedCandidates.filter((item) => {
          if (Boolean(item.block_reason) || (item.runtime_execution_status || item.execution_status) === "chase_forbidden" || item.tier === "blocked") {
            return false;
          }
          return !(item.tier === "ready" && (item.runtime_execution_status || item.execution_status) === "now");
        }),
      ),
    [derivedCandidates],
  );
  const positions = useMemo(() => sortPositions(summary?.positions ?? []), [summary?.positions]);
  const seedOrderCount = useMemo(() => (summary?.orders ?? []).filter((row) => row.reason === "stub_seed").length, [summary?.orders]);
  const orders = useMemo(() => sortOrders((summary?.orders ?? []).filter((row) => row.reason !== "stub_seed")), [summary?.orders]);
  const totalPositionValue = useMemo(
    () =>
      positions.reduce((sum, row) => {
        if (row.current_price == null) return sum;
        return sum + row.current_price * row.qty;
      }, 0),
    [positions],
  );
  const latestOrderAt = orders[0]?.ts ?? null;
  const tierCounts = useMemo(
    () =>
      derivedCandidates.reduce(
        (acc, candidate) => {
          acc[candidate.tier] += 1;
          return acc;
        },
        { ready: 0, priority: 0, monitor: 0, blocked: 0 },
      ),
    [derivedCandidates],
  );

  function openDetail(code: string, name?: string | null) {
    setSelectedStock({ code, name: name || code, source: "autotrade" });
    navigate(`/stocks/${code}`);
  }

  async function refreshAccountStatus() {
    setActionMessage("계좌 상태를 다시 확인하는 중입니다.");
    await accountQuery.refetch();
    setActionMessage(`계좌 상태 재조회 완료: ${formatDateTime(new Date().toISOString())}`);
  }

  async function refreshAutotradeStatus() {
    setActionMessage("자동매매 상태를 다시 확인하는 중입니다.");
    await summaryQuery.refetch();
    setActionMessage(`자동매매 상태 재조회 완료: ${formatDateTime(new Date().toISOString())}`);
  }

  async function refreshConsole() {
    setActionMessage("계좌와 자동매매 상태를 함께 다시 확인하는 중입니다.");
    await Promise.all([accountQuery.refetch(), summaryQuery.refetch()]);
    setActionMessage(`전체 상태 재조회 완료: ${formatDateTime(new Date().toISOString())}`);
  }

  function refreshSummaryInBackground() {
    void summaryQuery.refetch().catch(() => undefined);
  }

  async function runScanRefresh() {
    try {
      setActionBusy("scan");
      setActionMessage("후보 스캔만 갱신하는 중입니다. 자동매매 엔진은 시작하지 않습니다.");
      const result = await refreshAutoTradeScan();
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
            ? `이미 최신 스캔입니다: ${formatDateTime(scanResult.snapshot_scanned_at)} 기준${ageText}. 재스캔은 생략했습니다.`
            : scanResult?.snapshot_scanned_at
            ? `후보 스캔 갱신 완료: ${formatDateTime(scanResult.snapshot_scanned_at)} 기준입니다.`
            : localizeReason(result.message) || "후보 스캔 갱신이 완료되었습니다.",
        );
      } else {
        setActionMessage(`스캔 갱신 확인 필요: ${reason || "키움 API 연결 상태와 스캔 로그를 확인하세요."}`);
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
            setActionMessage("자동 준비가 완료됐습니다. 실거래 시작 전에 계좌 값이 최신인지 한 번만 확인해 주세요.");
          } else if (nextStep) {
            setActionMessage(localizeReason(nextStep));
          } else if (result.last_error) {
            setActionMessage(localizeReason(getErrorMessage(result.last_error)));
          } else {
            setActionMessage("자동 준비를 시도했습니다. 로그인 창이나 계좌 창이 떴는지 확인해 주세요.");
          }
        } else if (result.connected) {
          const accountWindowOpened = Boolean((result as { account_window_opened?: boolean }).account_window_opened);
          const nextStep = String((result as { next_step?: string }).next_step || "").trim();
          setActionMessage(
            nextStep
              ? localizeReason(nextStep)
              : accountWindowOpened
              ? "키움 로그인 완료. 이어서 열린 계좌 비밀번호 창에서 조회 비밀번호를 등록하고 AUTO를 체크해 주세요."
              : "키움 로그인 완료. 계좌 비밀번호 창을 열어 조회 비밀번호를 등록하고 AUTO를 체크해 주세요.",
          );
        } else if (result.last_error) {
          setActionMessage(localizeReason(getErrorMessage(result.last_error)));
        } else {
          setActionMessage("키움 로그인 완료를 확인하지 못했습니다. 로그인 창을 마친 뒤 다시 상태를 확인해 주세요.");
        }
      } else if (action === "reset") {
        setAuthFlowPending(false);
        const result = await resetAccountSession();
        const nextStep = String((result as { next_step?: string }).next_step || "").trim();
        setActionMessage(localizeReason(nextStep) || "계좌 헬퍼 세션을 초기화했습니다. 로그인/API 연결을 다시 시도해 주세요.");
        await accountQuery.refetch();
        refreshSummaryInBackground();
      } else if (action === "logout") {
        setAuthFlowPending(false);
        setAllowCredentialEdit(true);
        setAccountHintInput("");
        setAccountPasswordInput("");
        const result = await logoutAccountSession();
        const nextStep = String((result as { next_step?: string }).next_step || "").trim();
        setActionMessage(localizeReason(nextStep) || "로그인 상태를 지웠습니다. 다시 키움 API 연결과 계좌 준비를 하기 전까지 실거래는 차단됩니다.");
        await accountQuery.refetch();
        refreshSummaryInBackground();
      } else if (action === "window") {
        setAuthFlowPending(true);
        const result = await openAccountWindow();
        const nextStep = String((result as { next_step?: string }).next_step || "").trim();
        setActionMessage(localizeReason(nextStep) || "계좌 인증 창을 열었습니다.");
      } else {
        setAuthFlowPending(false);
        const result = await refreshAccountOverview();
        const nextStep = String((result as { next_step?: string; last_error?: string }).next_step || (result as { last_error?: string }).last_error || "").trim();
        setActionMessage(localizeReason(nextStep) || "계좌 개요를 새로고침했습니다.");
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

  async function applyAccountAuth() {
    try {
      setActionBusy("apply");
      setActionMessage("");
      const resolvedHint =
        accountHintInput.trim() ||
        currentAccount.account_hint?.trim() ||
        currentAccount.resolved_account_no?.trim() ||
        "";
      await saveAccountConfig({
        account_hint: resolvedHint,
        password: accountPasswordInput.trim(),
      });
      if (resolvedHint) {
        setAccountHintInput(resolvedHint);
      }
      setAuthFlowPending(false);
      setAccountPasswordInput("");
      const refreshedAccount = await accountQuery.refetch();
      void (async () => {
        try {
          await refreshAccountOverview();
          await accountQuery.refetch();
          refreshSummaryInBackground();
        } catch (error) {
          setActionMessage(localizeReason(getErrorMessage(error)));
        }
      })();
      if (refreshedAccount.data) {
        setActionMessage(`${accountLabel(refreshedAccount.data)} 상태로 갱신했습니다.`);
        return;
      }
      setActionMessage(accountQuery.data ? `${accountLabel(accountQuery.data)} 상태로 갱신했습니다.` : "계좌 인증 정보를 적용했습니다.");
    } catch (error) {
      setActionMessage(localizeReason(getErrorMessage(error)));
    } finally {
      await summaryQuery.refetch().catch(() => undefined);
      setActionBusy(null);
    }
  }

  async function runControlAction(action: "start" | "stop" | "paper" | "real", targetMode: ControlMode) {
    try {
      setActionBusy(action);
      setActionMessage("");
      if (action === "start") {
        const result = await startAutoTrade(targetMode, { confirmLive: targetMode === "real" ? liveStartConfirmed : false });
        setActionMessage(localizeReason(result.message) || `${modeLabel(targetMode)} 엔진 시작을 요청했습니다.`);
      } else if (action === "stop") {
        const result = await stopAutoTrade();
        setActionMessage(localizeReason(result.message) || "엔진 중지를 요청했습니다.");
      } else {
        const result = await setAutoTradeMode(targetMode);
        setActionMessage(localizeReason(result.message) || `${modeLabel(targetMode)} 모드로 전환했습니다.`);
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
    if (!nextEnabled && !window.confirm("CTX 추격위험 방어를 끄면 약한 시장/섹터 경고를 무시하고 진입 대기가 줄어듭니다. 계속할까요?")) {
      return;
    }
    try {
      setActionBusy("ctx");
      setActionMessage("");
      const result = await setContextBrakeEnabled(nextEnabled, { confirmDisable: !nextEnabled });
      setActionMessage(localizeReason(result.message) || (nextEnabled ? "CTX 추격위험 방어를 켰습니다." : "CTX 추격위험 방어를 껐습니다."));
      await summaryQuery.refetch();
    } catch (error) {
      setActionMessage(localizeReason(getErrorMessage(error)));
    } finally {
      await summaryQuery.refetch().catch(() => undefined);
      setActionBusy(null);
    }
  }

  const currentSummary = summary ?? { state: fallbackState, candidates: [], positions: [], orders: [] };
  const currentAccount = account ?? fallbackAccount;
  const currentState = currentSummary.state;
  const lastScanRefreshResult = currentState.last_start_scan_refresh_result ?? null;
  const scanRefreshProgress = currentState.last_start_scan_refresh_progress ?? null;
  const scanProgressDone = Math.max(0, scanRefreshProgress?.done ?? 0);
  const scanProgressTotal = scanRefreshProgress?.total && scanRefreshProgress.total > 0 ? scanRefreshProgress.total : null;
  const scanProgressPass = Math.max(0, scanRefreshProgress?.pass ?? 0);
  const scanRefreshInProgress = Boolean(currentState.scan_refresh_in_progress || actionBusy === "scan" || (actionBusy === "start" && currentState.mode === "real"));
  const scanRefreshScope = (scanRefreshInProgress ? scanRefreshProgress?.coverage_scope : lastScanRefreshResult?.coverage_scope) ?? null;
  const scanRefreshScopeReason = (scanRefreshInProgress ? scanRefreshProgress?.coverage_scope_reason : lastScanRefreshResult?.coverage_scope_reason) ?? null;
  const scanRefreshScopeLabelText =
    scanRefreshScopeHeadline(scanRefreshScope ?? undefined, {
      stale: !scanRefreshInProgress && Boolean(currentState.snapshot_refresh_due || currentState.real_scan_fresh === false || !currentState.snapshot_scanned_at),
    }) ||
    scanRefreshReasonLabel(scanRefreshScopeReason);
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
  const scanProgressText = scanProgressTotal
    ? `${formatNumber(scanProgressDone, 0)} / ${formatNumber(scanProgressTotal, 0)}종목 · ${formatNumber(Math.min(100, Math.max(0, (scanProgressDone / scanProgressTotal) * 100)), 0)}%`
    : "스캔 준비 중";
  const scanProgressUpdatedText = scanRefreshProgress?.updated_at ? `갱신 ${formatDateTime(scanRefreshProgress.updated_at)}` : "진행 상태 대기";
  const accountOptions = currentAccount.account_options ?? [];
  const scanRefreshTargetText = formatScanRefreshTarget(scanRefreshScope ?? undefined, scanRefreshTargetCount, scanRefreshFullUniverseCount);
  const scanRefreshCountText = formatScanRefreshCounts(scanRefreshCachedCount, scanRefreshRequeryCount);
  const scanRefreshModeSummary = [scanRefreshScopeLabelText, scanRefreshTargetText, scanRefreshCountText].filter(Boolean).join(" · ");
  const scanRefreshRecentIssue = scanRefreshIssueDetail(lastScanRefreshResult, currentState.last_start_scan_refresh_error);
  const scanRefreshHasIssue = Boolean(scanRefreshRecentIssue);
  const mode = normalizeMode(currentState.mode);
  const engineActive = Boolean(currentState.is_engine_active) || ACTIVE_ENGINE_STATES.has(String(currentState.engine_state || "").toUpperCase());
  const controlSurface = buildControlSurface(currentAccount, currentState, liveStartConfirmed);
  const readinessStages = buildReadinessStages(currentAccount, currentState.readiness, currentState);
  const liveBlockers = currentState.readiness?.live_blockers || [];
  const authInputValid = /^\d{4}$/.test(accountPasswordInput.trim()) && (accountHintInput.trim().length === 0 || accountHintInput.trim().length >= 4);
  const simulationServerConnected = currentAccount.server_mode === "simulation" || currentAccount.auth_status === "simulation";
  const externalGatewayMode = currentAccount.source === "external_session_gateway" || currentAccount.backend === "external_gateway";
  const gatewaySessionConsoleUrl = "http://127.0.0.1:18765/session";
  const connectLocked = currentAccount.connected && !simulationServerConnected;
  const accountPipeline = currentAccount.account_pipeline ?? {};
  const cashQuery = accountPipeline.cash_query;
  const holdingsQuery = accountPipeline.holdings_query;
  const cashQueryStatus = cashQuery?.status || (currentAccount.financial_snapshot_ready ? "ok" : "unknown");
  const holdingsQueryStatus = holdingsQuery?.status || "unknown";
  const holdingsQueryCount = typeof holdingsQuery?.count === "number" ? holdingsQuery.count : null;
  const cashMissingFields = cashQuery?.missing_fields?.filter(Boolean) ?? [];
  const cashMissingText = cashMissingFields.length ? `누락 ${cashMissingFields.join(", ")}` : "";
  const cashQueryDetail = localizeReason(cashQuery?.detail);
  const holdingsQueryDetail = localizeReason(holdingsQuery?.detail);
  const accountFinancialReady = !simulationServerConnected && currentAccount.financial_snapshot_ready === true && currentAccount.auth_status === "ready";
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
  const accountSelectionLocked = Boolean(
    currentAccount.account_hint &&
      currentAccount.password_configured &&
      currentAccount.runtime_credentials_active &&
      !allowCredentialEdit,
  );
  const hasSelectableAccounts = accountOptions.length > 0 && !accountSelectionLocked;
  const candidateSnapshotStale = Boolean(currentState.snapshot_refresh_due || currentState.real_scan_fresh === false || !currentState.snapshot_scanned_at);
  const candidateStaleReason = localizeReason(currentState.real_scan_reason || "Candidate scan is older than 180 minutes.");
  const scanStatusLabel = scanRefreshInProgress ? "스캔 진행 중" : candidateSnapshotStale ? "스캔 갱신 필요" : "스캔 사용 가능";
  const scanStatusBaseDetail = scanProgressTotal
    ? [scanRefreshModeSummary, `${formatNumber(scanProgressDone, 0)} / ${formatNumber(scanProgressTotal, 0)}종목 · 통과 ${formatNumber(scanProgressPass, 0)}개`, scanProgressUpdatedText]
        .filter(Boolean)
        .join(" · ")
    : currentState.snapshot_scanned_at
      ? [
          scanRefreshModeSummary || scanRefreshScopeHeadline(lastScanRefreshResult?.coverage_scope ?? undefined, { stale: candidateSnapshotStale }),
          `최신 ${formatDateTime(currentState.snapshot_scanned_at)} · 후보 ${formatNumber(currentState.candidate_count, 0)}개`,
        ]
          .filter(Boolean)
          .join(" · ")
      : candidateStaleReason;
  const scanStatusDetail = [
    scanStatusBaseDetail,
    !scanRefreshInProgress ? scanRefreshRecentIssue : null,
    engineActive && candidateSnapshotStale && !scanRefreshInProgress ? "엔진 중지 후 갱신 가능" : null,
  ]
    .filter(Boolean)
    .join(" · ");
  const scanStatusTone: BadgeTone = scanRefreshInProgress ? "info" : scanRefreshHasIssue ? (candidateSnapshotStale ? "danger" : "warning") : candidateSnapshotStale ? "warning" : "positive";
  const scanRefreshButtonReason =
    scanRefreshInProgress
      ? "후보 스캔 갱신이 진행 중입니다."
      : actionBusy !== null
        ? "다른 작업이 진행 중입니다."
        : engineActive
          ? "엔진 실행 중에는 후보 스캔을 별도로 갱신하지 않습니다. 엔진 중지 후 실행하세요."
        : !currentAccount.connected
          ? "키움 API 연결 후 후보 스캔을 갱신할 수 있습니다."
          : "후보 스캔만 다시 실행합니다. 자동매매 엔진은 시작하지 않습니다.";
  const scanRefreshButtonDisabled = scanRefreshInProgress || actionBusy !== null || engineActive || !currentAccount.connected;
  const accountWindowActionDisabled = actionBusy !== null || externalGatewayMode;
  const staleCandidateEmptyTitle = scanRefreshInProgress ? "스캔 갱신 중입니다." : "스캔 갱신이 필요합니다.";
  const staleCandidateEmptyDescription = scanRefreshInProgress
    ? "후보가 없다는 뜻이 아닙니다. 스캔 갱신이 끝나면 최신 후보를 다시 확인할 수 있습니다."
    : engineActive
      ? "후보가 없다는 뜻이 아닙니다. 엔진을 먼저 중지한 뒤 최신 스캔을 다시 실행해야 후보를 확인할 수 있습니다."
      : scanRefreshRecentIssue
        ? `후보가 없다는 뜻이 아닙니다. ${scanRefreshRecentIssue}`
        : "후보가 없다는 뜻이 아닙니다. 최신 스캔을 실행한 뒤 다시 확인하세요.";
  const contextBrakeSupported = typeof currentState.context_brake_enabled === "boolean";
  const contextBrakeEnabled = currentState.context_brake_enabled !== false;
  const contextBrakeBusy = actionBusy === "ctx";
  const contextBrakeToggleDisabled = !contextBrakeSupported || actionBusy !== null || (engineActive && mode === "real" && contextBrakeEnabled);
  const contextBrakeToggleTitle =
    !contextBrakeSupported
      ? "현재 실행 중인 화면에는 CTX 토글 기능이 아직 로드되지 않았습니다. 세션 보호 때문에 지금은 서버를 재시작하지 않습니다."
      : engineActive && mode === "real" && contextBrakeEnabled
      ? "실매매 엔진 실행 중에는 CTX 추격위험 방어를 끌 수 없습니다."
      : contextBrakeEnabled
        ? "CTX 추격위험 방어를 비활성화합니다."
        : "CTX 추격위험 방어를 다시 활성화합니다.";
  const contextRiskSummary = useMemo(
    () => summarizeContextRisk(derivedCandidates, candidateSnapshotStale, contextBrakeEnabled),
    [candidateSnapshotStale, contextBrakeEnabled, derivedCandidates],
  );
  const displayDerivedCandidates = candidateSnapshotStale ? [] : derivedCandidates;
  const displayWatchBoard = candidateSnapshotStale ? [] : watchBoard;
  const displayBuyReviewCandidates = candidateSnapshotStale ? [] : buyReviewCandidates;
  const displayBlockedCandidates = candidateSnapshotStale ? derivedCandidates : blockedCandidates;
  const displayBlockedCount = candidateSnapshotStale ? derivedCandidates.length : blockedCandidates.length;
  const primaryTabs: Array<[Extract<AutoTradeTab, "recommendations" | "buyReview" | "blocked" | "watch">, string, string]> = [
    ["recommendations", "전체 추천", formatNumber(displayDerivedCandidates.length, 0)],
    ["buyReview", "즉시 검토", formatNumber(displayBuyReviewCandidates.length, 0)],
    ["blocked", "차단 이유", formatNumber(displayBlockedCount, 0)],
    ["watch", "감시 후보", formatNumber(displayWatchBoard.length, 0)],
  ];
  const ledgerTabs: Array<[Extract<AutoTradeTab, "positions" | "orders">, string, string]> = [
    ["positions", "보유 종목", formatNumber(positions.length, 0)],
    ["orders", "주문 / 체결", formatNumber(orders.length, 0)],
  ];
  const operatorNotice =
    (isLoading ? "최신 계좌 상태와 엔진 상태를 불러오는 중입니다." : null) ||
    actionMessage ||
    localizeReason(currentAccount.last_error) ||
    localizeReason(currentAccount.next_step) ||
    (hasQueryError ? localizeReason(getErrorMessage(summaryQuery.error || accountQuery.error)) : null) ||
    controlSurface.summary;
  const operatorNoticeClass = simulationServerConnected || currentAccount.last_error || cashQueryStatus === "error" || cashQueryStatus === "empty" || hasQueryError ? "is-danger" : actionMessage ? "is-info" : "";
  const modeSwitchNotice = mode === "real" ? controlSurface.paper.reason : controlSurface.real.reason;
  const authRailMessage =
    actionBusy === "prepare"
      ? externalGatewayMode
        ? "Gateway 세션 상태와 계좌 스냅샷을 확인하는 중입니다. 로그인 창 작업은 Gateway Session Console에서 진행합니다."
        : "저장된 계좌 정보로 로그인, 계좌 창 오픈, 계좌 새로고침까지 한 번에 준비하는 중입니다."
      : actionBusy === "connect"
      ? externalGatewayMode
        ? "외부 Gateway에 키움 로그인/API 연결을 요청했습니다. 로그인 창이 뜨면 완료한 뒤 계좌 상태 새로고침을 눌러 주세요."
        : "키움 로그인/API 연결을 요청했습니다. 로그인 창이나 보안 창이 뜰 때까지 잠시 기다려 주세요."
      : actionBusy === "window"
        ? "계좌 인증 창을 여는 중입니다. 창이 바로 안 보이면 작업표시줄이나 팝업 차단 여부를 확인해 주세요."
        : actionBusy === "apply"
          ? "계좌 힌트와 4자리 비밀번호를 적용하는 중입니다."
          : actionBusy === "refresh"
            ? "계좌 상태를 다시 확인하는 중입니다."
            : simulationServerConnected
              ? "현재 모의 서버로 연결되어 실매매 준비가 차단되었습니다. KHOpenAPI/Kiwoom 창을 종료한 뒤 실서버로 다시 로그인하세요."
            : currentAccount.last_error
              ? localizeReason(currentAccount.last_error)
              : currentAccount.next_step
                ? localizeReason(currentAccount.next_step)
              : connectedNeedsAccountWindow
                ? externalGatewayMode
                  ? "로그인은 되었지만 Gateway 잔고/보유 확인이 아직 끝나지 않았습니다. Gateway 설정에서 계좌와 4자리 비밀번호를 적용해 주세요."
                  : "로그인은 되었지만 계좌 금액 조회가 아직 비어 있습니다. 계좌 비밀번호 창에서 조회 비밀번호를 등록하고 AUTO를 체크한 뒤 계좌 상태를 새로고침해 주세요."
                : currentAccount.auth_status === "disconnected"
                ? externalGatewayMode
                  ? "외부 Gateway가 아직 키움 세션을 잡지 못했습니다. Gateway Session Console을 열어 로그인과 계좌 스냅샷을 완료해 주세요."
                  : "아직 키움 세션이 연결되지 않았습니다. 먼저 '키움 로그인 / API 연결'을 눌러 주세요."
                : currentAccount.auth_status === "connected"
                  ? externalGatewayMode
                    ? "로그인은 되었지만 Gateway에서 계좌 조회 준비가 아직 끝나지 않았습니다. Gateway 설정을 열어 계좌/비밀번호를 확인해 주세요."
                    : "로그인은 되었지만 계좌 비밀번호 창에서 조회 비밀번호 등록과 AUTO 체크가 아직 끝나지 않았을 수 있습니다."
                  : currentAccount.auth_status === "needs_password"
                    ? externalGatewayMode
                      ? "Gateway 설정에서 계좌와 4자리 조회 비밀번호를 적용해야 실거래 준비가 완료됩니다."
                      : "4자리 계좌 비밀번호를 저장 후 적용해야 실거래 준비가 완료됩니다."
                    : "계좌 인증 상태가 준비되었습니다. 필요하면 계좌 상태 새로고침으로 최신 상태를 다시 확인하세요.";
  const authRailMessageClass = simulationServerConnected || currentAccount.last_error || cashQueryStatus === "error" || cashQueryStatus === "empty" ? "is-danger" : actionBusy ? "is-info" : "";
  const showExternalAuthRailMessage = Boolean(actionBusy || actionMessage || currentAccount.last_error || cashQueryStatus === "error" || cashQueryStatus === "empty");
  const applyAccountAuthDisabled = actionBusy !== null || credentialsLocked || !authInputValid;
  const accountApplyDisabledReason =
    actionBusy !== null
      ? "다른 계좌 작업이 진행 중입니다."
      : credentialsLocked
        ? "이미 저장된 비밀번호가 적용된 상태라 입력이 잠겨 있습니다. 바꾸려면 '계좌 비밀번호 다시 입력'을 먼저 누르세요."
        : !authInputValid
          ? "4자리 계좌 비밀번호를 입력해야 저장 후 적용할 수 있습니다."
          : "계좌 힌트와 4자리 비밀번호를 현재 세션에 저장하고 계좌 조회를 다시 시도합니다.";
  const accountMoneyDetail =
    currentAccount.deposit != null || currentAccount.orderable_cash != null || currentAccount.total_eval_amount != null
      ? `예수금 ${formatNumber(currentAccount.deposit, 0)} / 주문가능 ${formatNumber(currentAccount.orderable_cash, 0)} / 평가 ${formatNumber(currentAccount.total_eval_amount, 0)}`
      : currentState.last_live_positions_sync_at
        ? `보유 동기화 ${formatDateTime(currentState.last_live_positions_sync_at)}`
        : "조회 결과가 아직 비어 있습니다.";
  const accountFlowStages: AccountFlowStage[] = [
    {
      label: "API 접속",
      value: currentAccount.connected ? (simulationServerConnected ? "모의 서버" : currentAccount.server_mode === "real" ? "실서버 연결" : "연결 확인") : "미연결",
      tone: currentAccount.connected ? (simulationServerConnected ? "danger" : currentAccount.server_mode === "real" ? "positive" : "warning") : "danger",
      detail: currentAccount.connected
        ? simulationServerConnected
          ? "모의 서버 세션이라 실거래 준비는 차단됩니다."
          : currentAccount.server_mode === "real"
            ? "키움 API 실서버 세션이 연결되어 있습니다."
            : "서버 모드를 확인해야 합니다."
        : "키움 로그인/API 연결이 먼저 필요합니다.",
      blocking: !currentAccount.connected || simulationServerConnected || currentAccount.server_mode === "unknown",
    },
    {
      label: "계좌 식별",
      value: currentAccount.resolved_account_no || (currentAccount.account_hint ? `${currentAccount.account_hint} 확인 중` : "미확인"),
      tone: currentAccount.resolved_account_no ? "positive" : currentAccount.connected ? "warning" : "muted",
      detail: currentAccount.resolved_account_no
        ? `사용 계좌가 확인되었습니다. 전체 계좌 ${formatNumber(currentAccount.accounts_total, 0)}개`
        : currentAccount.account_hint
          ? "계좌 힌트는 있지만 실제 계좌 번호 확정이 아직 필요합니다."
          : "계좌 힌트나 사용할 계좌 선택이 필요합니다.",
      blocking: currentAccount.connected && !currentAccount.resolved_account_no,
    },
    {
      label: "비밀번호/AUTO",
      value: currentAccount.password_configured && currentAccount.auth_status !== "needs_password" ? "적용됨" : "필요",
      tone: currentAccount.password_configured && currentAccount.auth_status !== "needs_password" ? "positive" : currentAccount.connected ? "warning" : "muted",
      detail:
        currentAccount.password_configured && currentAccount.auth_status !== "needs_password"
          ? credentialsLocked
            ? `저장된 비밀번호 사용 중입니다. 출처 ${credentialSourceLabel(currentAccount)}`
            : `비밀번호 입력을 수정할 수 있습니다. 출처 ${credentialSourceLabel(currentAccount)}`
          : "4자리 계좌 비밀번호 저장 후, 키움 계좌창의 조회 비밀번호/AUTO도 확인해야 합니다.",
      blocking: currentAccount.connected && (!currentAccount.password_configured || currentAccount.auth_status === "needs_password"),
    },
    {
      label: "현금/예수금 조회",
      value: accountFinancialReady
        ? "조회 완료"
        : cashQueryStatus === "empty"
          ? "빈 값"
          : cashQueryStatus === "partial"
            ? "일부 누락"
            : cashQueryStatus === "error"
              ? "오류"
              : currentAccount.connected
                ? "조회 대기"
                : "대기",
      tone: accountFinancialReady ? "positive" : connectedNeedsAccountWindow || currentAccount.last_error || cashQueryStatus === "empty" || cashQueryStatus === "error" ? "danger" : currentAccount.connected ? "warning" : "muted",
      detail: accountFinancialReady
        ? accountMoneyDetail
        : cashQueryDetail
          ? cashMissingText
            ? `${cashQueryDetail} ${cashMissingText}`
            : cashQueryDetail
        : connectedNeedsAccountWindow
          ? "로그인은 되었지만 금액 조회가 비어 있습니다. 계좌 비밀번호 창에서 조회 비밀번호/AUTO 확인 후 새로고침하세요."
          : "계좌 상태 새로고침으로 예수금, 주문가능금액, 평가요약을 확인하세요.",
      blocking: currentAccount.connected && currentAccount.password_configured && !accountFinancialReady,
    },
    {
      label: "보유종목 조회",
      value: holdingsQueryReady
        ? holdingsQueryCount !== null
          ? `${formatNumber(holdingsQueryCount, 0)}건`
          : "조회 완료"
        : holdingsQueryStatus === "error"
          ? "오류"
          : currentState.last_live_positions_sync_at
            ? "동기화 기록"
            : currentAccount.connected
              ? "조회 대기"
              : "대기",
      tone: holdingsQueryReady || currentState.last_live_positions_sync_at ? "positive" : holdingsQueryStatus === "error" ? "danger" : currentAccount.connected ? "warning" : "muted",
      detail: holdingsQueryDetail || (currentState.last_live_positions_sync_at ? `최근 동기화 ${formatDateTime(currentState.last_live_positions_sync_at)}` : "계좌 상태 새로고침으로 보유종목 조회 성공 여부를 확인하세요."),
      blocking: holdingsQueryStatus === "error",
    },
    {
      label: "스캔",
      value: scanRefreshInProgress ? "진행 중" : candidateSnapshotStale ? "갱신 필요" : "사용 가능",
      tone: scanStatusTone,
      detail: scanStatusDetail,
      blocking: scanRefreshInProgress || candidateSnapshotStale,
    },
    {
      label: "자동매매 시작",
      value: mode === "real" ? (controlSurface.start.enabled ? "시작 가능" : "차단") : "모드 확인",
      tone: mode === "real" ? (controlSurface.start.enabled ? "positive" : "danger") : "info",
      detail: mode === "real" ? compactReason(controlSurface.start.reason, "실거래 엔진 시작 조건을 확인합니다.") : "실거래 모드 전환 후 최종 시작 조건을 다시 확인합니다.",
      blocking: mode === "real" && !controlSurface.start.enabled,
    },
  ];
  const accountFlowBlocker = accountFlowStages.find((stage) => stage.blocking);
  const accountFlowBlockerText = accountFlowBlocker ? `${accountFlowBlocker.label}: ${accountFlowBlocker.value}` : "준비 흐름 통과";
  const gatewayAccountValue = currentAccount.resolved_account_no || currentAccount.account_hint || (currentAccount.connected ? "Gateway에서 선택" : "로그인 후 확인");
  const gatewayBalanceValue =
    accountFinancialReady
      ? accountMoneyDetail
      : localizeReason(currentAccount.last_error || currentAccount.next_step) ||
        (currentAccount.password_configured ? "Gateway 조회 결과 대기" : "Gateway에서 계좌와 4자리 비밀번호 필요");
  const gatewayHoldingsValue = holdingsQueryReady
    ? holdingsQueryCount !== null
      ? `${formatNumber(holdingsQueryCount, 0)}건`
      : "조회 완료"
    : currentState.last_live_positions_sync_at
      ? `동기화 ${formatDateTime(currentState.last_live_positions_sync_at)}`
      : holdingsQueryStatus === "error"
        ? "조회 오류"
        : "결과 대기";
  const gatewayResultRows: StageCard[] = [
    {
      label: "세션",
      value: currentAccount.connected ? (simulationServerConnected ? "모의 연결" : currentAccount.server_mode === "real" ? "실서버 연결" : "연결됨") : "로그인 필요",
      tone: currentAccount.connected ? (simulationServerConnected ? "danger" : currentAccount.server_mode === "real" ? "positive" : "warning") : "danger",
      detail: currentAccount.connected ? (simulationServerConnected ? "실거래 차단" : "Gateway 로그인 세션 확인") : "Gateway 설정에서 로그인",
    },
    {
      label: "계좌",
      value: gatewayAccountValue,
      tone: currentAccount.resolved_account_no ? "positive" : currentAccount.connected ? "warning" : "muted",
      detail: currentAccount.password_configured ? "조회 비밀번호 적용됨" : "Gateway에서 조회 비밀번호 필요",
    },
    {
      label: "잔고",
      value: gatewayBalanceValue,
      tone: accountFinancialReady ? "positive" : currentAccount.last_error || cashQueryStatus === "error" || cashQueryStatus === "empty" ? "danger" : currentAccount.connected ? "warning" : "muted",
      detail: cashQueryDetail || cashMissingText || "Gateway 조회 결과 기준",
    },
    {
      label: "보유/주문",
      value: `보유 ${formatNumber(positions.length, 0)} / 주문 ${formatNumber(orders.length, 0)}`,
      tone: holdingsQueryReady || currentState.last_live_positions_sync_at ? "positive" : holdingsQueryStatus === "error" ? "danger" : currentAccount.connected ? "warning" : "muted",
      detail: holdingsQueryDetail || gatewayHoldingsValue,
    },
    {
      label: "스캔",
      value: scanStatusLabel,
      tone: scanStatusTone,
      detail: scanStatusDetail,
    },
  ];
  const engineStateLabel = engineActive ? "실행 중" : "중지";
  const engineStateDetail = engineActive ? controlSurface.stop.reason : controlSurface.start.reason;
  const primaryStartReason = compactReason(controlSurface.start.reason || currentState.live_trading_reason, "조건 확인 중");
  const gatewayOrderDetail = controlSurface.start.enabled
    ? "확인 체크 후 시작 가능"
    : !currentAccount.connected
      ? "Gateway 로그인 후 다시 확인"
      : candidateSnapshotStale
        ? "최신 스캔 필요"
        : primaryStartReason;
  const gatewayControlRows: StageCard[] = [
    {
      label: "Gateway",
      value: currentAccount.connected ? "세션 유지" : "로그인 필요",
      tone: currentAccount.connected ? (simulationServerConnected ? "danger" : "positive") : "danger",
      detail: currentAccount.resolved_account_no ? `계좌 ${currentAccount.resolved_account_no}` : "설정 창에서 로그인",
    },
    {
      label: "주문 전송",
      value: controlSurface.start.enabled ? "시작 가능" : "잠금",
      tone: controlSurface.start.enabled ? "positive" : "warning",
      detail: gatewayOrderDetail,
    },
    {
      label: "스캔/엔진",
      value: `${scanStatusLabel} · ${engineStateLabel}`,
      tone: scanRefreshInProgress ? "info" : candidateSnapshotStale ? "warning" : engineActive ? "positive" : "muted",
      detail: scanStatusDetail,
    },
  ];
  const controlMatrixRows: StageCard[] = [
    {
      label: externalGatewayMode ? "Gateway" : "키움 세션",
      value: currentAccount.connected ? (simulationServerConnected ? "모의 연결" : "로그인 확인") : "로그인 필요",
      tone: currentAccount.connected ? (simulationServerConnected ? "danger" : "positive") : "danger",
      detail: currentAccount.connected ? (currentAccount.resolved_account_no ? `계좌 ${currentAccount.resolved_account_no}` : "계좌 확인 필요") : "설정 화면에서 로그인",
    },
    {
      label: "계좌",
      value: currentAccount.auth_status === "ready" ? "확인됨" : currentAccount.connected ? "조회 대기" : "대기",
      tone: currentAccount.auth_status === "ready" ? "positive" : currentAccount.connected ? "warning" : "muted",
      detail: currentAccount.resolved_account_no || currentAccount.account_hint ? `계좌 ${currentAccount.resolved_account_no || currentAccount.account_hint}` : "로그인 후 계좌 확인",
    },
    {
      label: "스캔/엔진",
      value: `${scanStatusLabel} · ${engineStateLabel}`,
      tone: scanRefreshInProgress ? "info" : candidateSnapshotStale ? "warning" : engineActive ? "positive" : "muted",
      detail: scanStatusDetail,
    },
    {
      label: "주문 전송",
      value: controlSurface.start.enabled ? "시작 가능" : "잠금",
      tone: controlSurface.start.enabled ? "positive" : "warning",
      detail: gatewayOrderDetail,
    },
  ];
  const modeSummaryLabel = mode === "real" ? "실거래" : mode === "paper" ? "모의" : "조회 전용";
  const modeSummaryDetail =
    mode === "real"
      ? "실거래 기준으로 엔진 시작과 중지만 노출합니다."
      : mode === "paper"
        ? "현재는 모의 기준으로 동작합니다. 운용 전 실거래 전환 상태를 다시 확인해 주세요."
        : "운용 모드가 아직 확정되지 않았습니다.";
  const startConclusionLabel = controlSurface.start.enabled ? (mode === "real" ? "실거래 시작 가능" : "엔진 시작 가능") : mode === "real" ? "실거래 시작 불가" : "엔진 시작 차단";
  const startConclusionTone = controlSurface.start.enabled ? "positive" : mode === "real" ? "danger" : "warning";
  const startConclusionReason = controlSurface.start.enabled
    ? mode === "real"
      ? "확인 체크 후 시작할 수 있습니다."
      : "현재 조건에서 엔진 시작 요청이 가능합니다."
    : primaryStartReason;
  const contextCaptionItems = (
    <>
      <span className={`autotrade-context-caption-item is-${contextRiskSummary.tone}`}>
        {contextRiskSummary.enabled ? "CTX 추격위험" : "CTX OFF"} {formatNumber(contextRiskSummary.maxScore, 0)} · {contextRiskSummary.label}
      </span>
      <span className="autotrade-context-caption-item">
        리더/그룹/시장 {formatNumber(contextRiskSummary.leaderScore, 0)} / {formatNumber(contextRiskSummary.breadthScore, 0)} / {formatNumber(contextRiskSummary.marketScore, 0)}
      </span>
      <span className="autotrade-context-caption-item">
        추격주의/익절점검 {formatNumber(contextRiskSummary.tightCount, 0)} / {formatNumber(contextRiskSummary.exitCount, 0)}
      </span>
      <span className="autotrade-context-caption-item">선매수 가능 {formatNumber(contextRiskSummary.precloseReadyCount, 0)}</span>
    </>
  );
  const contextSummaryNote = (
    <div className={`autotrade-context-summary-note is-${contextRiskSummary.tone}`}>
      <strong>{contextRiskSummary.headline}</strong>
      <span>{contextRiskSummary.helperText}</span>
    </div>
  );
  const renderCandidateTable = (rows: DerivedCandidate[], emptyTitle: string, emptyDescription: string) =>
    rows.length ? (
      <div className="table-shell autotrade-table-shell">
        <table className="insight-table autotrade-table autotrade-table-dense autotrade-candidate-table">
          <thead>
            <tr>
              <th>종목</th>
              <th>왜 보는지</th>
              <th>매수 계획</th>
              <th>현재 상태</th>
              <th>손절 / 익절</th>
              <th>제한 / 메모</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.code}>
                <td data-label="종목">
                  <div className="cell-stack">
                    <button type="button" className="link-button" onClick={() => openDetail(row.code, row.name)}>
                      {row.name || row.code}
                    </button>
                    <span className="cell-subtle">{row.code} · {tradeSetupLabel(row.trade_setup)}</span>
                  </div>
                </td>
                <td data-label="이유">
                  <div className="cell-stack">
                    <StatusBadge tone={row.watchTone}>{row.watchLabel}</StatusBadge>
                    <span className="cell-subtle">감시 코드 {candidateWatchCode(row)}</span>
                    <span className="cell-subtle">{candidateWhy(row)}</span>
                    <span className="cell-subtle">감시 사유: {candidateWatchReason(row)}</span>
                  </div>
                </td>
                <td data-label="매수">
                  <div className="cell-stack">
                    <strong>{formatNumber(row.entry_min, 0)} - {formatNumber(row.entry_max, 0)}</strong>
                    <span className="cell-subtle">{candidatePrecloseLabel(row)}</span>
                    <span className="cell-subtle">비중 {formatNumber(row.suggested_position_pct, 1)}% / RR {formatNumber(row.risk_reward_1, 2)}</span>
                  </div>
                </td>
                <td data-label="상태">
                  <div className="cell-stack">
                    <strong>{executionStateLabel(row.runtime_execution_status || row.execution_status)}</strong>
                    <span className="cell-subtle">
                      현재가 {formatNumber(row.current_price, 0)}
                      {row.currentGapPct == null ? "" : ` / 진입간격 ${formatSignedNumber(row.currentGapPct, 2)}%`}
                    </span>
                  </div>
                </td>
                <td data-label="손절/익절">
                  <div className="cell-stack">
                    <strong>손절 {formatNumber(row.stop_loss, 0)}</strong>
                    <span className="cell-subtle">1차 {formatNumber(row.target_1, 0)} / 2차 {formatNumber(row.target_2, 0)}</span>
                  </div>
                </td>
                <td data-label="제한">{candidateRestriction(row)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    ) : (
      <EmptyState title={emptyTitle} description={emptyDescription} />
    );

  return (
    <div className="page-grid">
      <Panel
        title="자동매매 운영 화면"
        eyebrow="실계좌 상태, 매수 후보, 보유 종목, 주문 흐름"
        className="page-main page-main-wide autotrade-workspace"
      >
        <div className="autotrade-command-bar">
          <div className="autotrade-command-copy">
            <strong>운영 상태 한줄 요약</strong>
            <p className={`autotrade-inline-note ${operatorNoticeClass}`.trim()}>{operatorNotice}</p>
            <p className="autotrade-inline-scan-note">
              <strong>{scanStatusLabel}</strong>
              <span>{scanStatusDetail}</span>
            </p>
          </div>
          <div className="autotrade-console-actions">
            <label className={`autotrade-ctx-toggle ${contextBrakeEnabled ? "is-on" : "is-off"}`} title={contextBrakeToggleTitle}>
              <input
                type="checkbox"
                checked={contextBrakeEnabled}
                disabled={contextBrakeToggleDisabled || contextBrakeBusy}
                onChange={(event) => toggleContextBrake(event.target.checked)}
              />
              <span aria-hidden="true" />
              <strong>CTX 추격위험 방어</strong>
              <em>{contextBrakeBusy ? "변경 중" : !contextBrakeSupported ? "대기" : contextBrakeEnabled ? "ON" : "OFF"}</em>
            </label>
            <button
              type="button"
              className="soft-button autotrade-scan-refresh-button"
              onClick={runScanRefresh}
              disabled={scanRefreshButtonDisabled}
              title={scanRefreshButtonReason}
            >
              {scanRefreshInProgress ? "스캔 갱신 중..." : "스캔 갱신 시작"}
            </button>
            <button type="button" className="soft-button" onClick={refreshAccountStatus} disabled={accountQuery.isFetching}>
              계좌 새로고침
            </button>
            <button type="button" className="soft-button" onClick={refreshAutotradeStatus} disabled={summaryQuery.isFetching}>
              자동매매 새로고침
            </button>
            <button type="button" className="soft-button" onClick={refreshConsole} disabled={actionBusy !== null}>
              전체 새로고침
            </button>
          </div>
        </div>

        {hasQueryError || !summary || !account ? (
          <div className="readonly-box">
            <strong>일부 상태 정보가 비어 있습니다.</strong>
            <p>현재 확인된 값만 표시합니다. Gateway 로그인과 계좌 새로고침 후 다시 확인하세요.</p>
          </div>
        ) : null}

        <div className="autotrade-operator-shell">
          <section className="autotrade-operator-main">
            <div className="autotrade-data-grid">
              <section
                className="autotrade-data-pane autotrade-data-pane-wide autotrade-data-pane-balanced autotrade-resizable-pane autotrade-resizable-pane-candidate"
                style={{ height: candidatePaneHeight }}
              >
                <div className="autotrade-stream-head">
                  <div>
                    <p className="eyebrow">매수 후보 흐름</p>
                    <h3>매수 후보 우선순위</h3>
                  </div>
                  <div className="tab-row compact">
                    {primaryTabs.map(([key, label, count]) => (
                      <button key={key} type="button" className={`tab-button${activeTab === key ? " active" : ""}`} onClick={() => setActiveTab(key)}>
                        {label}
                        <span className="tab-button-meta">{count}</span>
                      </button>
                    ))}
                  </div>
                </div>

                <div className="autotrade-pane-body">
                <div className="autotrade-watch-caption autotrade-watch-caption-spread autotrade-watch-caption-context">
                  {activeTab === "watch" ? (
                    <>
                      <span>감시 후보 {watchBoard.length}</span>
                      <span>즉시 검토 {buyReviewCandidates.length}</span>
                      <span>차단 {blockedCandidates.length}</span>
                    </>
                  ) : activeTab === "buyReview" ? (
                    <>
                      <span>즉시 검토 {buyReviewCandidates.length}</span>
                      <span>진입 구간 {tierCounts.ready}</span>
                      <span>상위 감시 {tierCounts.priority}</span>
                    </>
                  ) : activeTab === "blocked" ? (
                    <>
                      <span>차단 {displayBlockedCount}</span>
                      <span>CTX 경고 {contextRiskSummary.tightCount}</span>
                      <span>익절 점검 {contextRiskSummary.exitCount}</span>
                    </>
                  ) : (
                    <>
                      <span>전체 추천 {derivedCandidates.length}</span>
                      <span>즉시 검토 {tierCounts.ready}</span>
                      <span>차단 {blockedCandidates.length}</span>
                    </>
                  )}
                  {contextCaptionItems}
                </div>
                {contextSummaryNote}
                {activeTab === "watch" ? (
                  displayWatchBoard.length ? (
                    <>
                      {renderCandidateTable(
                        displayWatchBoard,
                        candidateSnapshotStale ? staleCandidateEmptyTitle : "감시 중인 후보가 없습니다.",
                        candidateSnapshotStale ? staleCandidateEmptyDescription : "현재 감시 등급으로 유지 중인 후보가 없습니다.",
                      )}
                    </>
                  ) : (
                    <EmptyState
                      title={candidateSnapshotStale ? staleCandidateEmptyTitle : "감시 중인 후보가 없습니다."}
                      description={candidateSnapshotStale ? staleCandidateEmptyDescription : derivedCandidates.length ? "추천 후보는 있지만 감시 등급 조건을 통과한 종목이 없습니다." : "추천 데이터가 아직 준비되지 않았습니다."}
                    />
                  )
                ) : null}

                {activeTab === "recommendations" ? (
                  displayDerivedCandidates.length ? (
                    <>
                      {renderCandidateTable(
                        displayDerivedCandidates,
                        candidateSnapshotStale ? staleCandidateEmptyTitle : "추천 후보가 없습니다.",
                        candidateSnapshotStale ? staleCandidateEmptyDescription : "현재 세션 기준으로 매수 후보가 비어 있습니다.",
                      )}
                    </>
                  ) : (
                    <EmptyState
                      title={candidateSnapshotStale ? staleCandidateEmptyTitle : "추천 후보가 없습니다."}
                      description={candidateSnapshotStale ? staleCandidateEmptyDescription : "현재 세션 기준으로 매수 후보가 비어 있습니다."}
                    />
                  )
                ) : null}
                {activeTab === "buyReview" ? (
                  displayBuyReviewCandidates.length ? (
                    renderCandidateTable(
                      displayBuyReviewCandidates,
                      candidateSnapshotStale ? staleCandidateEmptyTitle : "즉시 검토 후보가 없습니다.",
                      candidateSnapshotStale ? staleCandidateEmptyDescription : "지금 가격 구간과 사전 조건을 함께 통과한 후보가 없습니다.",
                    )
                  ) : (
                    <EmptyState
                      title={candidateSnapshotStale ? staleCandidateEmptyTitle : "즉시 검토 후보가 없습니다."}
                      description={candidateSnapshotStale ? staleCandidateEmptyDescription : "추천은 있지만 바로 검토할 만큼 조건이 맞는 후보는 아직 없습니다."}
                    />
                  )
                ) : null}
                {activeTab === "blocked" ? (
                  displayBlockedCandidates.length ? (
                    renderCandidateTable(
                      displayBlockedCandidates,
                      candidateSnapshotStale ? staleCandidateEmptyTitle : "차단 이유가 잡힌 후보가 없습니다.",
                      candidateSnapshotStale ? staleCandidateEmptyDescription : "현재 차단 사유가 분명한 후보가 없습니다.",
                    )
                  ) : (
                    <EmptyState
                      title={candidateSnapshotStale ? staleCandidateEmptyTitle : "차단 이유가 잡힌 후보가 없습니다."}
                      description={candidateSnapshotStale ? staleCandidateEmptyDescription : "현재 추천 후보 중 즉시 차단으로 분류된 종목이 없습니다."}
                    />
                  )
                ) : null}
                </div>
                <button
                  type="button"
                  className="autotrade-pane-resize-handle"
                  onPointerDown={(event) => startPaneResize("candidate", event)}
                  aria-label="매수 후보 영역 높이 조절"
                  title="위아래로 드래그해서 매수 후보 영역 높이 조절"
                >
                  <span aria-hidden="true" />
                </button>
              </section>

            </div>

            {!externalGatewayMode ? (
            <section className="autotrade-account-taskline" aria-label="계좌 로그인과 인증 작업">
              <details className="autotrade-account-drawer">
                    <summary>{externalGatewayMode ? "Gateway 세션 / 계좌 조회 설정" : "계좌 준비"}</summary>
                <div className="autotrade-account-drawer-body">
                  <div className="autotrade-account-drawer-status">
                    <span>{externalGatewayMode ? "Gateway 로그인 상태" : "계좌 인증"}</span>
                    <strong>{accountLabel(currentAccount)}</strong>
                    <small>{currentAccount.resolved_account_no || currentAccount.account_hint || "계좌 확인 필요"}</small>
                  </div>
                  {externalGatewayMode ? (
                    <div className="autotrade-gateway-status-list autotrade-gateway-status-list-compact">
                      {gatewayResultRows.slice(0, 3).map((row) => (
                        <div key={row.label} className={`autotrade-gateway-status-row is-${row.tone}`}>
                          <span>{row.label}</span>
                          <strong>{row.value}</strong>
                          <small>{row.detail}</small>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="autotrade-side-account-form">
                      <label>
                        계좌 힌트
                        {hasSelectableAccounts ? (
                          <select
                            value={accountHintInput}
                            onChange={(event) => setAccountHintInput(event.target.value)}
                            disabled={actionBusy !== null || credentialsLocked}
                          >
                            <option value="">사용할 계좌 선택</option>
                            {accountOptions.map((option) => (
                              <option key={option.value} value={option.value}>
                                {option.label}
                              </option>
                            ))}
                          </select>
                        ) : (
                          <input
                            value={accountHintInput}
                            onChange={(event) => setAccountHintInput(event.target.value.replace(/[^\d]/g, ""))}
                            placeholder="계좌 앞/뒤 숫자"
                            inputMode="numeric"
                            autoComplete="off"
                            disabled={actionBusy !== null || credentialsLocked}
                          />
                        )}
                      </label>
                      <label>
                        4자리 비밀번호
                        <input
                          value={accountPasswordInput}
                          onChange={(event) => setAccountPasswordInput(event.target.value.replace(/[^\d]/g, "").slice(0, 4))}
                          placeholder="0000"
                          inputMode="numeric"
                          autoComplete="off"
                          type="password"
                          disabled={actionBusy !== null || credentialsLocked}
                        />
                      </label>
                    </div>
                  )}
                  <div className="autotrade-account-drawer-actions">
                    {externalGatewayMode ? (
                      <>
                        <a className="primary-button" href={gatewaySessionConsoleUrl} target="_blank" rel="noreferrer">
                          Gateway 설정 열기
                        </a>
                        <button type="button" className="soft-button" onClick={() => runAccountAction("refresh")} disabled={actionBusy !== null}>
                          {actionBusy === "refresh" ? "새로고침 중..." : "결과 새로고침"}
                        </button>
                      </>
                    ) : (
                      <>
                        <button type="button" className="primary-button" onClick={() => runAccountAction("prepare")} disabled={actionBusy !== null}>
                          {actionBusy === "prepare" ? "자동 준비 중..." : "자동 로그인 / 계좌 준비"}
                        </button>
                        {!connectLocked ? (
                          <button type="button" className="soft-button" onClick={() => runAccountAction("connect")} disabled={actionBusy !== null}>
                            {actionBusy === "connect" ? "연결 중..." : simulationServerConnected ? "실서버 로그인 다시 시도" : "키움 로그인 / API 연결"}
                          </button>
                        ) : null}
                        <button type="button" className="soft-button" onClick={() => runAccountAction("window")} disabled={actionBusy !== null}>
                          {actionBusy === "window" ? "여는 중..." : "계좌 비밀번호 창 열기"}
                        </button>
                        <button type="button" className="soft-button" onClick={() => runAccountAction("reset")} disabled={actionBusy !== null}>
                          {actionBusy === "reset" ? "초기화 중..." : "계좌 세션 초기화"}
                        </button>
                        <button type="button" className="primary-button" onClick={applyAccountAuth} disabled={actionBusy !== null || credentialsLocked || !authInputValid}>
                          {actionBusy === "apply" ? "적용 중..." : "저장 후 적용"}
                        </button>
                        <button type="button" className="soft-button" onClick={() => runAccountAction("refresh")} disabled={actionBusy !== null}>
                          {actionBusy === "refresh" ? "새로고침 중..." : "계좌 상태 새로고침"}
                        </button>
                      </>
                    )}
                  </div>
                  {!externalGatewayMode && credentialsLocked ? (
                    <button type="button" className="soft-button autotrade-account-drawer-full" onClick={() => setAllowCredentialEdit(true)} disabled={actionBusy !== null}>
                      계좌 비밀번호 다시 입력
                    </button>
                  ) : null}
                    <p className={`autotrade-control-note autotrade-control-note-compact ${authRailMessageClass}`.trim()}>{authRailMessage}</p>
                </div>
              </details>
            </section>
            ) : null}
          </section>

          <aside className="autotrade-operator-side">
            <section
              className="autotrade-side-group autotrade-side-ledger autotrade-resizable-pane autotrade-resizable-pane-ledger"
              style={{ height: ledgerPaneHeight }}
            >
                <div className="autotrade-stream-head">
                  <div>
                    <p className="eyebrow">보유·주문 원장</p>
                    <h3>무엇을 들고 있고, 왜 팔아야 하는지</h3>
                  </div>
                  <div className="tab-row compact">
                    {ledgerTabs.map(([key, label, count]) => (
                      <button key={key} type="button" className={`tab-button${ledgerTab === key ? " active" : ""}`} onClick={() => setLedgerTab(key as "positions" | "orders")}>
                        {label}
                        <span className="tab-button-meta">{count}</span>
                      </button>
                    ))}
                  </div>
                </div>

                <div className="autotrade-pane-body autotrade-pane-body-side">
                {ledgerTab === "positions" ? (
                  positions.length ? (
                    <div className="table-shell autotrade-table-shell">
                      <table className="insight-table autotrade-table autotrade-table-dense">
                        <thead>
                          <tr>
                            <th>종목</th>
                            <th>무엇을 들고 있나</th>
                            <th>현재 손익</th>
                            <th>왜 팔아야 하나</th>
                            <th>매도 계획</th>
                            <th>업데이트</th>
                          </tr>
                        </thead>
                        <tbody>
                          {positions.map((row) => (
                            <tr key={row.code}>
                              <td data-label="종목">
                                <div className="cell-stack">
                                  <button type="button" className="link-button" onClick={() => openDetail(row.code, row.name)}>
                                    {row.name || row.code}
                                  </button>
                                  <span className="cell-subtle">{row.code}</span>
                                </div>
                              </td>
                              <td data-label="보유">
                                <div className="cell-stack">
                                  <strong>{formatNumber(row.qty, 0)}주</strong>
                                  <span className="cell-subtle">매도가능 {formatNumber(row.sellable_qty ?? row.qty, 0)} / 평균단가 {formatNumber(row.avg_price, 0)}</span>
                                </div>
                              </td>
                              <td data-label="손익">
                                <div className="cell-stack">
                                  <strong>{formatNumber(row.current_price, 0)}</strong>
                                  <span className="cell-subtle">
                                    {formatPositionPercent(row)} / {formatSignedNumber(row.unrealized_pnl, 0)}
                                  </span>
                                </div>
                              </td>
                              <td data-label="판단">
                                <div className="cell-stack">
                                  <strong>{positionActionSummary(row)}</strong>
                                  <span className="cell-subtle">{row.status || "--"} / {row.last_action || "--"}</span>
                                </div>
                              </td>
                              <td data-label="계획">
                                <div className="cell-stack">
                                  <strong>{positionExitPlan(row)}</strong>
                                  <span className="cell-subtle">손절 {formatNumber(row.stop_loss, 0)} / 1차 {formatNumber(row.target_1, 0)} / 2차 {formatNumber(row.target_2, 0)}</span>
                                </div>
                              </td>
                              <td data-label="업데이트">{formatDateTime(row.synced_at || row.updated_at)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <EmptyState title="보유 종목이 없습니다." description="지금 동기화된 보유 포지션이 없어서, 팔아야 할 종목도 비어 있습니다." />
                  )
                ) : null}

                {ledgerTab === "orders" ? (
                  orders.length ? (
                    <div className="table-shell autotrade-table-shell">
                      <table className="insight-table autotrade-table autotrade-table-dense">
                        <thead>
                          <tr>
                            <th>시간</th>
                            <th>종목</th>
                            <th>왜 주문했는지</th>
                            <th>주문 / 상태</th>
                            <th>가격 / 체결</th>
                            <th>실현손익</th>
                          </tr>
                        </thead>
                        <tbody>
                          {orders.map((row) => (
                            <tr key={`${row.code}-${row.ts}-${row.action}`}>
                              <td data-label="시간">{formatDateTime(row.ts)}</td>
                              <td data-label="종목">
                                <div className="cell-stack">
                                  <button type="button" className="link-button" onClick={() => openDetail(row.code, row.name)}>
                                    {row.name || row.code}
                                  </button>
                                  <span className="cell-subtle">{row.code}</span>
                                </div>
                              </td>
                              <td data-label="사유">
                                <div className="cell-stack">
                                  <strong>{localizeReason(row.reason || "--")}</strong>
                                  <span className="cell-subtle">{row.order_id || row.order_no || row.original_order_no || "사유 코드 없음"}</span>
                                </div>
                              </td>
                              <td data-label="상태">
                                <div className="cell-stack">
                                  <strong>{orderActionLabel(row.action)}</strong>
                                  <span className="cell-subtle">
                                    {row.status || "--"} {row.broker_mode ? `/ ${row.broker_mode}` : ""}
                                  </span>
                                </div>
                              </td>
                              <td data-label="체결">
                                <div className="cell-stack">
                                  <strong>{formatNumber(row.fill_price ?? row.submitted_price ?? row.price, 0)}</strong>
                                  <span className="cell-subtle">
                                    요청 {formatNumber(row.qty, 0)} / 체결 {formatNumber(row.filled_qty ?? row.last_fill_qty, 0)} / 잔량 {formatNumber(row.remaining_qty, 0)}
                                    {row.fill_pending ? " / 미체결 진행중" : ""}
                                  </span>
                                </div>
                              </td>
                              <td data-label="실현손익">{formatSignedNumber(row.realized_pnl, 0)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <EmptyState
                      title="주문·체결 이력이 없습니다."
                      description={seedOrderCount ? `실주문 이력은 아직 없고, 샘플 주문 ${seedOrderCount}건은 화면에서 숨겼습니다.` : "현재 세션 기준 저장된 주문 이력이 아직 없습니다."}
                    />
                  )
                ) : null}
                </div>
                <button
                  type="button"
                  className="autotrade-pane-resize-handle"
                  onPointerDown={(event) => startPaneResize("ledger", event)}
                  aria-label="보유 주문 원장 영역 높이 조절"
                  title="위아래로 드래그해서 보유 주문 원장 높이 조절"
                >
                  <span aria-hidden="true" />
                </button>
              </section>

            <section className="autotrade-side-group autotrade-side-engine">
              <div className="autotrade-stream-head">
                <div>
                  <p className="eyebrow">운용 제어</p>
                  <h3>실거래 엔진 제어</h3>
                </div>
                <StatusBadge tone={controlSurface.tone}>{controlSurface.label}</StatusBadge>
              </div>

              <section className="autotrade-control-panel" aria-label="Gateway와 실거래 시작 상태">
                <div className="autotrade-control-matrix" role="table" aria-label="운용 준비 상태">
                  <div className="autotrade-control-matrix-head" role="row">
                    <span>구분</span>
                    <span>상태</span>
                    <span>확인 내용</span>
                    <span>작업</span>
                  </div>
                  {controlMatrixRows.map((row) => (
                    <div key={row.label} className={`autotrade-control-matrix-row is-${row.tone}`} role="row">
                      <span className="autotrade-control-matrix-label">{row.label}</span>
                      <strong>{row.value}</strong>
                      <small>{row.detail}</small>
                      <div className="autotrade-control-matrix-action">
                        {row.label === "Gateway" ? (
                          <a className="matrix-action-button" href={gatewaySessionConsoleUrl} target="_blank" rel="noreferrer" title="키움 로그인, 계좌 선택, 조회 비밀번호 입력은 Gateway에서 처리합니다.">
                            설정 열기
                          </a>
                        ) : row.label === "키움 세션" ? (
                          <button type="button" className="matrix-action-button" onClick={() => runAccountAction("prepare")} disabled={actionBusy !== null}>
                            자동 준비
                          </button>
                        ) : row.label === "계좌" ? (
                          <button type="button" className="matrix-action-button" onClick={() => runAccountAction("refresh")} disabled={actionBusy !== null}>
                            새로고침
                          </button>
                        ) : row.label === "스캔/엔진" ? (
                          <button type="button" className="matrix-action-button" onClick={runScanRefresh} disabled={scanRefreshButtonDisabled}>
                            스캔 갱신
                          </button>
                        ) : (
                          <span className="matrix-action-note">{controlSurface.start.enabled ? "대기" : "잠금"}</span>
                        )}
                      </div>
                    </div>
                  ))}
                </div>

                <div className={`autotrade-control-alert is-${startConclusionTone}`}>
                  <strong>{startConclusionLabel}</strong>
                  <span>{startConclusionReason}</span>
                </div>

                {!externalGatewayMode ? (
                  <details className="autotrade-control-maintenance">
                    <summary>계좌 변경 / 문제 해결</summary>
                    <div className="autotrade-side-login-help">
                      <strong>평소에는 위의 계좌 준비만 쓰면 됩니다.</strong>
                      <span>여기는 계좌 변경, 비밀번호 창 재오픈, 세션 초기화처럼 드문 문제 해결용입니다.</span>
                    </div>
                    {credentialsLocked ? (
                      <div className="autotrade-side-login-saved">
                        <span>현재 저장된 계좌</span>
                        <strong>{currentAccount.resolved_account_no || currentAccount.account_hint || "계좌 확인 필요"}</strong>
                        <small>계좌를 바꾸거나 비밀번호가 틀렸을 때만 아래 보조 작업을 사용하세요.</small>
                      </div>
                    ) : null}
                    <div className="autotrade-side-login-secondary">
                      {!connectLocked ? (
                        <button type="button" className="soft-button" onClick={() => runAccountAction("connect")} disabled={actionBusy !== null} title="키움 로그인/API 세션 연결만 다시 요청합니다. 평소에는 자동 로그인 / 계좌 준비를 먼저 사용하세요.">
                          {actionBusy === "connect" ? "연결 중..." : simulationServerConnected ? "실서버 로그인 다시 시도" : "키움 로그인 / API 연결"}
                        </button>
                      ) : null}
                      <button type="button" className="soft-button" onClick={() => runAccountAction("window")} disabled={accountWindowActionDisabled} title="키움 계좌 비밀번호/AUTO 등록 창을 엽니다.">
                        {actionBusy === "window" ? "여는 중..." : "계좌 비밀번호/AUTO 창"}
                      </button>
                      <button type="button" className="soft-button" onClick={() => runAccountAction("reset")} disabled={actionBusy !== null} title="계좌 조회 보조 세션과 캐시를 지웁니다.">
                        {actionBusy === "reset" ? "초기화 중..." : "계좌 조회 세션 초기화"}
                      </button>
                      <button type="button" className="soft-button" onClick={() => runAccountAction("logout")} disabled={actionBusy !== null} title="저장된 계좌 힌트, 4자리 비밀번호, 조회 캐시를 함께 지워 로그인 상태를 초기화합니다.">
                        {actionBusy === "logout" ? "로그아웃 중..." : "로그아웃 / 전체 초기화"}
                      </button>
                    </div>
                    {credentialsLocked ? (
                      <button type="button" className="soft-button autotrade-account-drawer-full" onClick={() => setAllowCredentialEdit(true)} disabled={actionBusy !== null} title="저장된 비밀번호 잠금을 풀고 새 4자리 비밀번호를 입력합니다.">
                        계좌 정보 변경
                      </button>
                    ) : null}
                    {!connectLocked ? null : <p className="autotrade-control-note autotrade-control-note-compact">키움 API는 이미 연결되어 있습니다.</p>}
                    {hasSelectableAccounts ? <p className="autotrade-control-note autotrade-control-note-compact">실거래 계좌가 여러 개입니다. 사용할 계좌를 먼저 선택해 주세요.</p> : null}
                    {simulationServerConnected ? <p className="autotrade-control-note autotrade-control-note-compact is-danger">모의 서버 로그인 상태입니다. 실서버로 다시 로그인해야 실매매 준비가 완료됩니다.</p> : null}
                  </details>
                ) : null}
              </section>

              <section className="autotrade-engine-command-zone" aria-label="실거래 엔진 명령">
                <div className="autotrade-engine-command-head">
                  <span>명령</span>
                  <strong>{mode === "real" ? "실거래 엔진" : "자동매매 엔진"}</strong>
                </div>
                <div className="tab-row compact">
                  <button
                    type="button"
                    className={`tab-button${mode === "paper" ? " active" : ""}`}
                    onClick={() => runControlAction("paper", "paper")}
                    disabled={actionBusy !== null || !controlSurface.paper.enabled}
                    title={controlSurface.paper.reason}
                  >
                    모의 운용
                  </button>
                  <button
                    type="button"
                    className={`tab-button${mode === "real" ? " active" : ""}`}
                    onClick={() => runControlAction("real", "real")}
                    disabled={actionBusy !== null || !controlSurface.real.enabled}
                    title={controlSurface.real.reason}
                  >
                    실거래 운용
                  </button>
                </div>
                <p className="autotrade-command-note">{modeSwitchNotice}</p>
                {mode === "real" ? (
                  <label className="autotrade-live-confirm-row">
                    <input type="checkbox" checked={liveStartConfirmed} onChange={(event) => setLiveStartConfirmed(event.target.checked)} />
                    <span>실거래 시작 요청을 확인했습니다.</span>
                  </label>
                ) : null}
                <div className="autotrade-engine-actions autotrade-engine-command-actions">
                  <button
                    type="button"
                    className="primary-button"
                    onClick={() => runControlAction("start", mode === "real" ? "real" : "paper")}
                    disabled={actionBusy !== null || !controlSurface.start.enabled}
                    title={controlSurface.start.reason}
                  >
                    {actionBusy === "start" ? "시작 중..." : mode === "real" ? "실거래 엔진 시작" : "모의 엔진 시작"}
                  </button>
                  <button
                    type="button"
                    className="soft-button"
                    onClick={() => runControlAction("stop", mode === "real" ? "real" : "paper")}
                    disabled={actionBusy !== null || !controlSurface.stop.enabled}
                    title={controlSurface.stop.reason}
                  >
                    {actionBusy === "stop" ? "중지 중..." : mode === "real" ? "실거래 엔진 중지" : "엔진 중지"}
                  </button>
                </div>
              </section>

              <details className="autotrade-detail-disclosure">
                <summary>실행 조건 상세 보기</summary>
                <div className="autotrade-control-summary-grid">
                  <div className="autotrade-control-summary-card">
                    <span>현재 운용</span>
                    <strong>{modeSummaryLabel}</strong>
                    <small>{modeSummaryDetail}</small>
                  </div>
                  <div className="autotrade-control-summary-card">
                    <span>시작 상태</span>
                    <strong>{controlSurface.start.enabled ? "가능" : "차단"}</strong>
                    <small>{controlSurface.start.reason}</small>
                  </div>
                  <div className="autotrade-control-summary-card">
                    <span>엔진 상태</span>
                    <strong>{engineStateLabel}</strong>
                    <small>{engineStateDetail}</small>
                  </div>
                </div>

                <div className="autotrade-side-subsection">
                  <div className="autotrade-side-subhead">
                    <div>
                      <p className="eyebrow">실거래 준비</p>
                      <h4>차단 사유와 동기화</h4>
                    </div>
                    <StatusBadge tone={liveBlockers.length ? "danger" : "positive"}>{liveBlockers.length ? `${liveBlockers.length}개 차단` : "이상 없음"}</StatusBadge>
                  </div>

                  <ol className="autotrade-number-list autotrade-number-list-compact">
                    {readinessStages.map((stage, index) => (
                      <li key={stage.label} className="autotrade-number-item">
                        <span className="autotrade-number-index">{index + 1}</span>
                        <div className="autotrade-number-copy">
                          <strong>{stage.label}</strong>
                          <p>{stage.value}</p>
                          <small>{stage.detail}</small>
                        </div>
                      </li>
                    ))}
                  </ol>

                  {controlSurface.safetyMessages.length ? (
                    <ul className="autotrade-safety-list autotrade-safety-list-compact">
                      {controlSurface.safetyMessages.map((message) => (
                        <li key={message}>{message}</li>
                      ))}
                    </ul>
                  ) : (
                    <p className="autotrade-control-note">추가 경고는 아직 보고되지 않았습니다.</p>
                  )}
                </div>
              </details>
            </section>
          </aside>
        </div>
      </Panel>
    </div>
  );
}
