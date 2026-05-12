import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { connectAccountApi, fetchAccountAuthStatus, openAccountWindow, prepareAccountSession, refreshAccountOverview, saveAccountConfig } from "../api/accountApi";
import { fetchAutoTradeSummary, setAutoTradeMode, startAutoTrade, stopAutoTrade } from "../api/autotradeApi";
import { EmptyState } from "../components/common/EmptyState";
import { Panel } from "../components/common/Panel";
import { StatusBadge } from "../components/common/StatusBadge";
import { useSelectedStockStore } from "../stores/selectedStockStore";
import type { AccountOverview } from "../types/account";
import type { AutoTradeCandidate, AutoTradeCycleSummary, AutoTradeMode, AutoTradeReadiness, AutoTradeState, OrderRow, PositionRow } from "../types/autotrade";
import { localizeSystemReason } from "../utils/localizeSystemReason";

type AutoTradeTab = "watch" | "recommendations" | "positions" | "orders";
type BusyAction = "connect" | "prepare" | "window" | "refresh" | "apply" | "start" | "stop" | "paper" | "real";
type BadgeTone = "danger" | "warning" | "positive" | "muted" | "info";
type ControlMode = "paper" | "real";
type CandidateTier = "ready" | "priority" | "monitor" | "blocked";
type WatchLevel = "entry-window" | "near-entry" | "active" | "passive" | "blocked";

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

type ChecklistItem = {
  label: string;
  done: boolean;
  detail: string;
};

function formatNumber(value?: number | null, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  return new Intl.NumberFormat("ko-KR", { maximumFractionDigits: digits }).format(value);
}

function formatSignedNumber(value?: number | null, digits = 0) {
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  const prefix = value > 0 ? "+" : "";
  return `${prefix}${formatNumber(value, digits)}`;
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
      return account?.last_error || "계좌 인증에 실패했습니다.";
    default:
      return "키움 로그인 또는 계좌 세션이 연결되지 않았습니다.";
  }
}

function credentialSourceLabel(account?: AccountOverview | null) {
  if (!account) return "--";
  if (account.credential_source === "runtime") return "런타임 적용";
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
  if (state.engine_state === "RUNNING") return "positive";
  if (state.readiness?.can_start) return "warning";
  return "muted";
}

function engineLabel(state: AutoTradeState) {
  if (state.last_cycle_status === "ERROR") return "사이클 오류";
  if (state.engine_state === "RUNNING") return "실행 중";
  if (state.engine_state === "STOPPED" && state.readiness?.can_start) return "시작 가능";
  if (state.engine_state === "STOPPED") return "중지됨";
  return state.engine_state || "미확인";
}

function normalizeCandidateTier(row: AutoTradeCandidate, inEntryWindow: boolean): CandidateTier {
  const value = row.candidate_tier?.toLowerCase().replace(/_/g, "-");
  if (value === "ready" || value === "priority" || value === "monitor" || value === "blocked") return value;
  if (row.block_reason) return "blocked";
  if ((row.runtime_execution_status || row.execution_status) === "now" || inEntryWindow) return "ready";
  if ((row.total_score ?? 0) >= 70 || (row.risk_reward_1 ?? 0) >= 2) return "priority";
  return "monitor";
}

function normalizeWatchLevel(row: AutoTradeCandidate, nearEntryWindow: boolean, inEntryWindow: boolean, tier: CandidateTier): WatchLevel {
  const value = row.watch_level?.toLowerCase().replace(/_/g, "-");
  if (value === "fast") return "entry-window";
  if (value === "medium") return "active";
  if (value === "slow") return nearEntryWindow ? "near-entry" : "passive";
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

function reasonSteps(value?: string | null, limit = 3) {
  return (value || "")
    .split(/\/|;|\.(?:\s|$)|\n/)
    .map((part) => part.trim())
    .filter(Boolean)
    .slice(0, limit);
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
  const actionable = !row.block_reason && executionStatus === "now";
  const inEntryWindow =
    currentPrice !== null && entryMin !== null && entryMax !== null && currentPrice >= entryMin && currentPrice <= entryMax;
  const nearEntryWindow =
    currentPrice !== null &&
    entryMin !== null &&
    entryMax !== null &&
    (Math.abs(currentPrice - entryMin) / entryMin <= 0.02 || Math.abs(currentPrice - entryMax) / entryMax <= 0.02);
  const tier = normalizeCandidateTier(row, inEntryWindow);
  const watchLevel = normalizeWatchLevel(row, nearEntryWindow, inEntryWindow, tier);
  const currentGapPct =
    currentPrice !== null && entryMin !== null && entryMin > 0 ? ((currentPrice - entryMin) / entryMin) * 100 : null;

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
    passive: 3,
    blocked: 4,
  };
  return [...rows].sort((left, right) => {
    if (order[left.watchLevel] !== order[right.watchLevel]) return order[left.watchLevel] - order[right.watchLevel];
    return (right.total_score ?? 0) - (left.total_score ?? 0);
  });
}

function sortPositions(rows: PositionRow[]) {
  return [...rows].sort((left, right) => {
    const rightPct = right.unrealized_pct ?? Number.NEGATIVE_INFINITY;
    const leftPct = left.unrealized_pct ?? Number.NEGATIVE_INFINITY;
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
      label: "백엔드",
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
  const engineRunning = state.engine_state === "RUNNING";
  const globalAvailable = firstBoolean(state.control_available);
  const globalReason = localizeReason(firstText(state.control_reason, state.unavailable_reason));
  const switchAvailable = firstBoolean(state.mode_switch_available);
  const switchReason = firstText(state.mode_switch_reason);
  const liveTradingAvailable = firstBoolean(state.live_trading_available);
  const liveTradingReason = firstText(state.live_trading_reason);
  const accountReady = account.auth_status === "ready";
  const realServerConnected = account.server_mode === "real";
  const readinessBlockers = readiness?.live_blockers || [];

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
    start.reason = "백엔드에서 모의 또는 실거래 모드를 정하기 전에는 엔진을 시작할 수 없습니다.";
  } else if (engineRunning) {
    start.reason = "엔진이 이미 실행 중입니다.";
  } else if (globalAvailable === false) {
    start.reason = globalReason || "백엔드 제어 경로가 현재 응답하지 않습니다.";
  } else if (startExplicit === false) {
    start.reason = startReason || "백엔드 시작 게이트가 아직 막혀 있습니다.";
  } else if (mode === "real" && liveTradingAvailable === false) {
    start.reason = liveTradingReason || "실거래가 아직 불가능합니다.";
  } else if (mode === "real" && !realServerConnected) {
    start.reason = "실서버 세션이 아직 붙지 않았습니다.";
  } else if (mode === "real" && !accountReady) {
    start.reason = accountSummary(account);
  } else if (mode === "real" && !liveStartConfirmed) {
    start.reason = "실거래 시작은 확인 체크를 해야만 요청할 수 있습니다.";
  } else {
    start.enabled = true;
    start.reason = mode === "real" ? "현재 조건상 실거래 엔진 시작 요청이 가능합니다." : "현재 조건상 모의 엔진 시작 요청이 가능합니다.";
  }

  const stop: ControlButtonState = { enabled: false, reason: "", active: !engineRunning };
  if (!engineRunning) {
    stop.reason = "엔진이 이미 중지 상태입니다.";
  } else if (globalAvailable === false) {
    stop.reason = globalReason || "백엔드 제어 경로가 현재 응답하지 않습니다.";
  } else if (stopExplicit === false) {
    stop.reason = stopReason || "백엔드 중지 게이트가 막혀 있습니다.";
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

  const safetyMessages = [
    globalReason,
    ...readinessBlockers,
    state.stop_warning,
    state.buy_gate_reason,
    state.pause_reason,
    state.last_cycle_error,
    state.last_account_sync_error,
    state.last_live_sync_error,
    ...(state.last_price_errors || []).map((item) => item.error || item.code || ""),
  ]
    .map((value) => localizeReason(value))
    .filter((value, index, array): value is string => Boolean(value) && array.indexOf(value) === index);

  if (globalAvailable === false) {
    return {
      tone: "muted",
      label: "제어 경로 미사용",
      summary: globalReason || "현재 런타임에서는 백엔드 제어 API를 사용할 수 없습니다.",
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
      summary: state.last_cycle_error || "가장 최근 자동매매 사이클이 실패했습니다.",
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

function buildPreMarketChecklist(account: AccountOverview, state: AutoTradeState): ChecklistItem[] {
  const liveReady = Boolean(state.readiness?.live_ready);
  const liveServer = account.server_mode === "real";
  const accountResolved = Boolean(account.resolved_account_no);
  const cashReady =
    liveServer &&
    (account.financial_snapshot_ready === true ||
      account.deposit != null ||
      account.orderable_cash != null ||
      account.withdrawable_cash != null);

  return [
    {
      label: "키움 로그인",
      done: Boolean(account.connected && liveServer),
      detail: account.connected
        ? liveServer
          ? "키움 실서버 세션이 연결되어 있습니다."
          : "현재 모의 서버로 연결되어 있어 실서버 재로그인이 필요합니다."
        : "출근 전에 키움 데스크톱 로그인부터 완료해야 합니다.",
    },
    {
      label: "사용 계좌 확정",
      done: accountResolved,
      detail: accountResolved ? `선택 계좌 ${account.resolved_account_no}` : "자동매매에 사용할 계좌를 먼저 선택해야 합니다.",
    },
    {
      label: "4자리 비밀번호 적용",
      done: Boolean(account.password_configured),
      detail: account.password_configured ? `출처 ${credentialSourceLabel(account)}` : "계좌 조회/주문용 4자리 비밀번호를 적용해야 합니다.",
    },
    {
      label: "예수금·주문가능금 확인",
      done: cashReady,
      detail: cashReady
        ? `예수금 ${formatNumber(account.deposit, 0)} / 주문가능 ${formatNumber(account.orderable_cash, 0)}`
        : "계좌 상태 새로고침으로 예수금과 주문가능금을 확인해야 합니다.",
    },
    {
      label: "실거래 readiness 통과",
      done: liveReady,
      detail: liveReady
        ? "실거래 전환과 시작 조건이 열려 있습니다."
        : localizeReason((state.readiness?.live_blockers || [])[0] || state.start_reason || state.buy_gate_reason) || "실거래 readiness가 아직 막혀 있습니다.",
    },
  ];
}

function buildAutoStartFlow(account: AccountOverview, state: AutoTradeState): ChecklistItem[] {
  const liveReady = Boolean(state.readiness?.live_ready);
  const windowReady = Boolean(state.buy_window_open);
  const hasStartScript = true;
  const liveServer = account.server_mode === "real";

  return [
    {
      label: "출근 전에 로그인·계좌 인증 1회 완료",
      done: Boolean(account.connected && liveServer && account.resolved_account_no && account.password_configured),
      detail: liveServer
        ? "키움 로그인, 계좌 선택, 4자리 비밀번호 적용까지 먼저 끝냅니다."
        : "모의 서버가 아니라 실서버 세션으로 로그인되어야 자동 시작이 가능합니다.",
    },
    {
      label: "계좌 상태 새로고침",
      done: Boolean(liveServer && account.financial_snapshot_ready),
      detail: "예수금/주문가능금이 실제 값으로 보이는지 확인합니다.",
    },
    {
      label: "실거래 readiness 확인",
      done: liveReady,
      detail: liveReady ? "실거래 시작 조건이 충족되었습니다." : "readiness가 막혀 있으면 자동 시작은 중단되고 로그만 남깁니다.",
    },
    {
      label: "09:15 이후 조건부 자동 시작",
      done: windowReady,
      detail: hasStartScript
        ? "scripts/conditional_real_autotrade_start.ps1 가 시작 가능 여부를 다시 확인한 뒤 real 전환과 엔진 시작을 시도합니다."
        : "조건부 자동 시작 스크립트를 실행해야 합니다.",
    },
    {
      label: "실패 시 로그 확인",
      done: false,
      detail: "tmp/conditional_real_autotrade_start_YYYY-MM-DD.log 와 cache/debug/*.jsonl 에 실패 이유가 남습니다.",
    },
  ];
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

  const summaryQuery = useQuery({
    queryKey: ["autotrade", "summary", 30],
    queryFn: () => fetchAutoTradeSummary(30),
    refetchInterval: authFlowPending ? false : 90_000,
    refetchOnWindowFocus: false,
    staleTime: 60_000,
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
    live_trading_reason: "계좌 상태와 자동매매 런타임을 먼저 복구해야 합니다.",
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

  async function refreshConsole() {
    await Promise.all([accountQuery.refetch(), summaryQuery.refetch()]);
  }

  function refreshSummaryInBackground() {
    void summaryQuery.refetch().catch(() => undefined);
  }

  async function runAccountAction(action: "connect" | "prepare" | "window" | "refresh") {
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
            setActionMessage(nextStep);
          } else if (result.last_error) {
            setActionMessage(getErrorMessage(result.last_error));
          } else {
            setActionMessage("자동 준비를 시도했습니다. 로그인 창이나 계좌 창이 떴는지 확인해 주세요.");
          }
        } else if (result.connected) {
          const accountWindowOpened = Boolean((result as { account_window_opened?: boolean }).account_window_opened);
          const nextStep = String((result as { next_step?: string }).next_step || "").trim();
          setActionMessage(
            nextStep
              ? nextStep
              : accountWindowOpened
              ? "키움 로그인 완료. 이어서 열린 계좌 비밀번호 창에서 조회 비밀번호를 등록하고 AUTO를 체크해 주세요."
              : "키움 로그인 완료. 계좌 비밀번호 창을 열어 조회 비밀번호를 등록하고 AUTO를 체크해 주세요.",
          );
        } else if (result.last_error) {
          setActionMessage(getErrorMessage(result.last_error));
        } else {
          setActionMessage("키움 로그인 완료를 확인하지 못했습니다. 로그인 창을 마친 뒤 다시 상태를 확인해 주세요.");
        }
      } else if (action === "window") {
        setAuthFlowPending(true);
        const result = await openAccountWindow();
        const nextStep = String((result as { next_step?: string }).next_step || "").trim();
        setActionMessage(nextStep || "계좌 인증 창을 열었습니다.");
      } else {
        setAuthFlowPending(false);
        await refreshAccountOverview();
        setActionMessage("계좌 개요를 새로고침했습니다.");
        await accountQuery.refetch();
        refreshSummaryInBackground();
      }
    } catch (error) {
      setActionMessage(getErrorMessage(error));
    } finally {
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
          setActionMessage(getErrorMessage(error));
        }
      })();
      if (refreshedAccount.data) {
        setActionMessage(`${accountLabel(refreshedAccount.data)} 상태로 갱신했습니다.`);
        return;
      }
      setActionMessage(accountQuery.data ? `${accountLabel(accountQuery.data)} 상태로 갱신했습니다.` : "런타임 계좌 인증 정보를 적용했습니다.");
    } catch (error) {
      setActionMessage(getErrorMessage(error));
    } finally {
      setActionBusy(null);
    }
  }

  async function runControlAction(action: "start" | "stop" | "paper" | "real", targetMode: ControlMode) {
    try {
      setActionBusy(action);
      setActionMessage("");
      if (action === "start") {
        const result = await startAutoTrade(targetMode, { confirmLive: targetMode === "real" ? liveStartConfirmed : false });
        setActionMessage(result.message || `${modeLabel(targetMode)} 엔진 시작을 요청했습니다.`);
      } else if (action === "stop") {
        const result = await stopAutoTrade();
        setActionMessage(result.message || "엔진 중지를 요청했습니다.");
      } else {
        const result = await setAutoTradeMode(targetMode);
        setActionMessage(result.message || `${modeLabel(targetMode)} 모드로 전환했습니다.`);
      }
      await refreshConsole();
    } catch (error) {
      setActionMessage(getErrorMessage(error));
    } finally {
      setActionBusy(null);
    }
  }

  const currentSummary = summary ?? { state: fallbackState, candidates: [], positions: [], orders: [] };
  const currentAccount = account ?? fallbackAccount;
  const currentState = currentSummary.state;
  const accountOptions = currentAccount.account_options ?? [];
  const mode = normalizeMode(currentState.mode);
  const controlSurface = buildControlSurface(currentAccount, currentState, liveStartConfirmed);
  const readinessStages = buildReadinessStages(currentAccount, currentState.readiness, currentState);
  const preMarketChecklist = buildPreMarketChecklist(currentAccount, currentState);
  const autoStartFlow = buildAutoStartFlow(currentAccount, currentState);
  const liveBlockers = currentState.readiness?.live_blockers || [];
  const authInputValid = /^\d{4}$/.test(accountPasswordInput.trim()) && (accountHintInput.trim().length === 0 || accountHintInput.trim().length >= 4);
  const simulationServerConnected = currentAccount.server_mode === "simulation" || currentAccount.auth_status === "simulation";
  const connectLocked = currentAccount.connected && !simulationServerConnected;
  const accountFinancialReady =
    !simulationServerConnected &&
    (currentAccount.financial_snapshot_ready === true ||
      currentAccount.auth_status === "ready" ||
      currentAccount.deposit != null ||
      currentAccount.orderable_cash != null ||
      currentAccount.total_eval_amount != null);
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
  const hasSelectableAccounts = accountOptions.length > 0;
  const primaryTabs: Array<[Extract<AutoTradeTab, "watch" | "recommendations">, string, string]> = [
    ["recommendations", "전체 추천", formatNumber(derivedCandidates.length, 0)],
    ["watch", "감시 후보", formatNumber(watchBoard.length, 0)],
  ];
  const ledgerTabs: Array<[Extract<AutoTradeTab, "positions" | "orders">, string, string]> = [
    ["positions", "보유 종목", formatNumber(positions.length, 0)],
    ["orders", "주문 / 체결", formatNumber(orders.length, 0)],
  ];
  const operatorNotice =
    (isLoading ? "최신 계좌 상태와 엔진 상태를 불러오는 중입니다." : null) ||
    actionMessage ||
    localizeReason(currentAccount.last_error) ||
    (hasQueryError ? localizeReason(getErrorMessage(summaryQuery.error || accountQuery.error)) : null) ||
    controlSurface.summary;
  const operatorNoticeClass = simulationServerConnected || currentAccount.last_error || hasQueryError ? "is-danger" : actionMessage ? "is-info" : "";
  const authRailMessage =
    actionBusy === "prepare"
      ? "저장된 계좌 정보로 로그인, 계좌 창 오픈, 계좌 새로고침까지 한 번에 준비하는 중입니다."
      : actionBusy === "connect"
      ? "키움 로그인/API 연결을 요청했습니다. 로그인 창이나 보안 창이 뜰 때까지 잠시 기다려 주세요."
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
              : connectedNeedsAccountWindow
                ? "로그인은 되었지만 계좌 금액 조회가 아직 비어 있습니다. 계좌 비밀번호 창에서 조회 비밀번호를 등록하고 AUTO를 체크한 뒤 계좌 상태를 새로고침해 주세요."
                : currentAccount.auth_status === "disconnected"
                ? "아직 키움 세션이 연결되지 않았습니다. 먼저 '키움 로그인 / API 연결'을 눌러 주세요."
                : currentAccount.auth_status === "connected"
                  ? "로그인은 되었지만 계좌 비밀번호 창에서 조회 비밀번호 등록과 AUTO 체크가 아직 끝나지 않았을 수 있습니다."
                  : currentAccount.auth_status === "needs_password"
                    ? "4자리 계좌 비밀번호를 저장 후 적용해야 실거래 준비가 완료됩니다."
                    : "계좌 인증 상태가 준비되었습니다. 필요하면 계좌 상태 새로고침으로 최신 상태를 다시 확인하세요.";
  const authRailMessageClass = simulationServerConnected || currentAccount.last_error ? "is-danger" : actionBusy ? "is-info" : "";
  const modeSummaryLabel = mode === "real" ? "실거래" : mode === "paper" ? "모의" : "조회 전용";
  const modeSummaryDetail =
    mode === "real"
      ? "실거래 기준으로 엔진 시작과 중지만 노출합니다."
      : mode === "paper"
        ? "현재는 모의 기준으로 동작합니다. 운용 전 실거래 전환 상태를 다시 확인해 주세요."
        : "백엔드 운용 모드가 아직 확정되지 않았습니다.";
  const engineStateLabel = currentState.engine_state === "RUNNING" ? "실행 중" : "중지";
  const engineStateDetail = currentState.engine_state === "RUNNING" ? controlSurface.stop.reason : controlSurface.start.reason;
  const readinessRows = [
    { label: "연결 계좌", value: currentAccount.resolved_account_no || "--", detail: `${accountLabel(currentAccount)} / ${credentialSourceLabel(currentAccount)}` },
    { label: "주문 가능 현금", value: formatNumber(currentAccount.orderable_cash, 0), detail: `예수금 ${formatNumber(currentAccount.deposit, 0)} / 출금가능 ${formatNumber(currentAccount.withdrawable_cash, 0)}` },
    { label: "최근 동기화", value: formatDateTime(currentState.last_account_sync_at), detail: `실계좌 동기화 ${formatDateTime(currentState.last_live_sync_at)}` },
  ];
  const renderCandidateOutlineList = (rows: DerivedCandidate[], emptyTitle: string, emptyDescription: string) =>
    rows.length ? (
      <div className="autotrade-outline-shell">
        <ol className="autotrade-outline-list autotrade-candidate-feed">
          {rows.map((row, index) => {
            const whySteps = reasonSteps(candidateWhy(row), 3);
            const restrictionSteps = reasonSteps(candidateRestriction(row), 2);
            const identityDetail = [row.code, row.pattern_name || row.group_key].filter(Boolean).join(" · ");
            const primarySummary = whySteps[0] || "현재 추천 근거가 아직 비어 있습니다.";
            const secondarySummary = whySteps.slice(1).join(" / ");
            const planSummary = `진입 ${formatNumber(row.entry_min, 0)} ~ ${formatNumber(row.entry_max, 0)}`;
            const planDetail = `손절 ${formatNumber(row.stop_loss, 0)} / 1차 ${formatNumber(row.target_1, 0)} / 2차 ${formatNumber(row.target_2, 0)}`;
            const stateSummary = executionStateLabel(row.runtime_execution_status || row.execution_status);
            const stateDetail = restrictionSteps.join(" / ") || "현재 제한 메모가 없습니다.";

            return (
              <li key={row.code} className="autotrade-candidate-item">
                <span className="autotrade-candidate-index">{index + 1}</span>
                <article className="autotrade-candidate-card autotrade-candidate-card-compact">
                  <header className="autotrade-candidate-top">
                    <div className="autotrade-candidate-ident">
                      <button type="button" className="link-button" onClick={() => openDetail(row.code, row.name)}>
                        {row.name || row.code}
                      </button>
                      <span className="cell-subtle">{identityDetail || row.code}</span>
                    </div>
                  </header>

                  <div className="autotrade-candidate-summary">
                    <p>{primarySummary}</p>
                    {secondarySummary ? <small>{secondarySummary}</small> : null}
                  </div>

                  <div className="autotrade-candidate-meta">
                    <span>
                      <strong>전략</strong>
                      <small>{tradeSetupLabel(row.trade_setup)}</small>
                    </span>
                    <span>
                      <strong>총점</strong>
                      <small>{formatNumber(row.total_score, 1)}</small>
                    </span>
                    <span>
                      <strong>진입 범위</strong>
                      <small>{planSummary}</small>
                    </span>
                    <span>
                      <strong>상태</strong>
                      <small>{stateSummary}</small>
                    </span>
                  </div>

                  <details className="autotrade-detail-disclosure autotrade-candidate-disclosure">
                    <summary>세부 이유와 가격 보기</summary>
                    <div className="autotrade-candidate-detail-grid">
                      <div className="autotrade-candidate-detail-card">
                        <span>선정 근거</span>
                        <strong>{primarySummary}</strong>
                        {secondarySummary ? <small>{secondarySummary}</small> : null}
                      </div>
                      <div className="autotrade-candidate-detail-card">
                        <span>진입 계획</span>
                        <strong>{planSummary}</strong>
                        <small>{planDetail}</small>
                      </div>
                      <div className="autotrade-candidate-detail-card">
                        <span>실행 상태</span>
                        <strong>{stateSummary}</strong>
                        <small>{stateDetail}</small>
                      </div>
                    </div>
                    <p className="autotrade-candidate-detail-note">
                      현재가 {formatNumber(row.current_price, 0)} / 진입 간격 {row.currentGapPct == null ? "미확인" : `${formatSignedNumber(row.currentGapPct, 2)}%`} / RS {formatNumber(row.rs_score, 1)} / 품질 {formatNumber(row.quality_score, 1)} / 감시 {row.watchLabel}
                    </p>
                  </details>
                </article>
              </li>
            );
          })}
        </ol>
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
        actions={
          <div className="autotrade-badge-row">
            <StatusBadge tone={accountTone(currentAccount)}>{accountLabel(currentAccount)}</StatusBadge>
            <StatusBadge tone={engineTone(currentState)}>{engineLabel(currentState)}</StatusBadge>
            <StatusBadge tone={modeTone(mode)}>{modeLabel(mode)}</StatusBadge>
          </div>
        }
      >
        <div className="autotrade-command-bar">
          <div className="autotrade-command-copy">
            <strong>운영 상태 한줄 요약</strong>
            <p className={`autotrade-inline-note ${operatorNoticeClass}`.trim()}>{operatorNotice}</p>
          </div>
          <div className="autotrade-console-actions">
            <button type="button" className="soft-button" onClick={() => accountQuery.refetch()} disabled={accountQuery.isFetching}>
              계좌 새로고침
            </button>
            <button type="button" className="soft-button" onClick={() => summaryQuery.refetch()} disabled={summaryQuery.isFetching}>
              자동매매 새로고침
            </button>
            <button type="button" className="soft-button" onClick={refreshConsole} disabled={actionBusy !== null}>
              전체 새로고침
            </button>
          </div>
        </div>

        {hasQueryError || !summary || !account ? (
          <div className="readonly-box">
            <strong>일부 런타임 데이터가 비어 있습니다.</strong>
            <p>그래도 계좌 복구와 제어 버튼은 숨기지 않습니다. 지금 보이는 값만 기준으로 솔직하게 표시합니다.</p>
          </div>
        ) : null}

        <div className="autotrade-operator-shell">
          <section className="autotrade-operator-main">
            <div className="autotrade-data-grid">
              <section className="autotrade-data-pane autotrade-data-pane-wide autotrade-data-pane-balanced">
                <div className="autotrade-stream-head">
                  <div>
                    <p className="eyebrow">매수 후보 흐름</p>
                    <h3>무엇을 살지, 왜 보는지</h3>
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

                {activeTab === "watch" ? (
                  watchBoard.length ? (
                    <>
                      <div className="autotrade-watch-caption">
                        <span>감시 후보 {watchBoard.length}</span>
                        <span>즉시 검토 {buyReviewCandidates.length}</span>
                        <span>차단 {blockedCandidates.length}</span>
                      </div>
                      {renderCandidateOutlineList(
                        watchBoard,
                        "감시 중인 후보가 없습니다.",
                        "현재 감시 등급으로 유지 중인 후보가 없습니다.",
                      )}
                    </>
                  ) : (
                    <EmptyState
                      title="감시 중인 후보가 없습니다."
                      description={derivedCandidates.length ? "추천 후보는 있지만 현재 감시 등급으로 올라온 종목이 없습니다." : "추천 데이터 자체가 아직 없어서 감시 대상을 보여드릴 수 없습니다."}
                    />
                  )
                ) : null}

                {activeTab === "recommendations" ? (
                  derivedCandidates.length ? (
                    <>
                      <div className="autotrade-watch-caption autotrade-watch-caption-spread">
                        <span>전체 추천 {derivedCandidates.length}</span>
                        <span>즉시 검토 {tierCounts.ready}</span>
                        <span>차단 {blockedCandidates.length}</span>
                      </div>
                      {renderCandidateOutlineList(
                        derivedCandidates,
                        "추천 후보가 없습니다.",
                        "이번 런타임 기준 추천 큐가 비어 있거나 아직 계산되지 않았습니다.",
                      )}
                    </>
                  ) : (
                    <EmptyState title="추천 후보가 없습니다." description="이번 런타임 기준 추천 큐가 비어 있거나 아직 계산되지 않았습니다." />
                  )
                ) : null}
                </div>
              </section>

            </div>
          </section>

          <aside className="autotrade-operator-side">
            <section className="autotrade-side-group autotrade-side-ledger">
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
                              <td>
                                <div className="cell-stack">
                                  <button type="button" className="link-button" onClick={() => openDetail(row.code, row.name)}>
                                    {row.name || row.code}
                                  </button>
                                  <span className="cell-subtle">{row.code}</span>
                                </div>
                              </td>
                              <td>
                                <div className="cell-stack">
                                  <strong>{formatNumber(row.qty, 0)}주</strong>
                                  <span className="cell-subtle">매도가능 {formatNumber(row.sellable_qty ?? row.qty, 0)} / 평균단가 {formatNumber(row.avg_price, 0)}</span>
                                </div>
                              </td>
                              <td>
                                <div className="cell-stack">
                                  <strong>{formatNumber(row.current_price, 0)}</strong>
                                  <span className="cell-subtle">
                                    {formatSignedNumber(row.unrealized_pct, 2)}% / {formatSignedNumber(row.unrealized_pnl, 0)}
                                  </span>
                                </div>
                              </td>
                              <td>
                                <div className="cell-stack">
                                  <strong>{positionActionSummary(row)}</strong>
                                  <span className="cell-subtle">{row.status || "--"} / {row.last_action || "--"}</span>
                                </div>
                              </td>
                              <td>
                                <div className="cell-stack">
                                  <strong>{positionExitPlan(row)}</strong>
                                  <span className="cell-subtle">손절 {formatNumber(row.stop_loss, 0)} / 1차 {formatNumber(row.target_1, 0)} / 2차 {formatNumber(row.target_2, 0)}</span>
                                </div>
                              </td>
                              <td>{formatDateTime(row.synced_at || row.updated_at)}</td>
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
                              <td>{formatDateTime(row.ts)}</td>
                              <td>
                                <div className="cell-stack">
                                  <button type="button" className="link-button" onClick={() => openDetail(row.code, row.name)}>
                                    {row.name || row.code}
                                  </button>
                                  <span className="cell-subtle">{row.code}</span>
                                </div>
                              </td>
                              <td>
                                <div className="cell-stack">
                                  <strong>{localizeReason(row.reason || "--")}</strong>
                                  <span className="cell-subtle">{row.order_id || row.order_no || row.original_order_no || "사유 코드 없음"}</span>
                                </div>
                              </td>
                              <td>
                                <div className="cell-stack">
                                  <strong>{orderActionLabel(row.action)}</strong>
                                  <span className="cell-subtle">
                                    {row.status || "--"} {row.broker_mode ? `/ ${row.broker_mode}` : ""}
                                  </span>
                                </div>
                              </td>
                              <td>
                                <div className="cell-stack">
                                  <strong>{formatNumber(row.fill_price ?? row.submitted_price ?? row.price, 0)}</strong>
                                  <span className="cell-subtle">
                                    요청 {formatNumber(row.qty, 0)} / 체결 {formatNumber(row.filled_qty ?? row.last_fill_qty, 0)} / 잔량 {formatNumber(row.remaining_qty, 0)}
                                    {row.fill_pending ? " / 미체결 진행중" : ""}
                                  </span>
                                </div>
                              </td>
                              <td>{formatSignedNumber(row.realized_pnl, 0)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <EmptyState
                      title="주문·체결 이력이 없습니다."
                      description={seedOrderCount ? `실주문 이력은 아직 없고, 샘플 주문 ${seedOrderCount}건은 화면에서 숨겼습니다.` : "이번 런타임 기준 저장된 주문 이력이 아직 없습니다."}
                    />
                  )
                ) : null}
                </div>
              </section>

            <section className="autotrade-side-group autotrade-side-account">
              <div className="autotrade-stream-head">
                <div>
                  <p className="eyebrow">계좌 인증</p>
                  <h3>계좌 연결과 인증</h3>
                </div>
                <StatusBadge tone={accountTone(currentAccount)}>{accountLabel(currentAccount)}</StatusBadge>
              </div>

              <div className="autotrade-summary-grid">
                {readinessRows.map((row) => (
                  <div key={row.label} className="autotrade-summary-card">
                    <span>{row.label}</span>
                    <strong>{row.value}</strong>
                    <small>{row.detail}</small>
                  </div>
                ))}
              </div>

              <div className="autotrade-form-grid autotrade-form-grid-single">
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
              {hasSelectableAccounts ? (
                <p className="autotrade-control-note">실거래 계좌가 여러 개입니다. 사용할 계좌를 먼저 선택하고, 필요하면 4자리 비밀번호를 다시 적용해 주세요.</p>
              ) : null}
              {simulationServerConnected ? (
                <p className="autotrade-control-note is-danger">
                  모의 서버로 로그인되어 실매매 준비가 막혀 있습니다. KHOpenAPI/Kiwoom 창을 종료하고 실서버로 다시 로그인해야 합니다.
                </p>
              ) : null}

              <div className="autotrade-console-actions autotrade-console-actions-column">
                <button type="button" className="primary-button" onClick={() => runAccountAction("prepare")} disabled={actionBusy !== null}>
                  {actionBusy === "prepare" ? "자동 준비 중..." : "자동 로그인 / 계좌 준비"}
                </button>
                {!connectLocked ? (
                  <button type="button" className="primary-button" onClick={() => runAccountAction("connect")} disabled={actionBusy !== null}>
                  {actionBusy === "connect" ? "연결 중..." : simulationServerConnected ? "실서버 로그인 다시 시도" : "키움 로그인 / API 연결"}
                  </button>
                ) : (
                  <div className="autotrade-control-note">키움 API는 이미 연결되어 있습니다.</div>
                )}
                <button type="button" className="soft-button" onClick={() => runAccountAction("window")} disabled={actionBusy !== null}>
                  {actionBusy === "window" ? "여는 중..." : "계좌 비밀번호 창 열기"}
                </button>
                <button type="button" className="primary-button" onClick={applyAccountAuth} disabled={actionBusy !== null || credentialsLocked || !authInputValid}>
                  {actionBusy === "apply" ? "적용 중..." : "저장 후 적용"}
                </button>
                {credentialsLocked ? (
                  <button type="button" className="soft-button" onClick={() => setAllowCredentialEdit(true)} disabled={actionBusy !== null}>
                    계좌 비밀번호 다시 입력
                  </button>
                ) : null}
                <button type="button" className="soft-button" onClick={() => runAccountAction("refresh")} disabled={actionBusy !== null}>
                  {actionBusy === "refresh" ? "새로고침 중..." : "계좌 상태 새로고침"}
                </button>
              </div>
              <p className={`autotrade-control-note ${authRailMessageClass}`.trim()}>{authRailMessage}</p>

              {!controlSurface.start.enabled ? (
                <div className="autotrade-start-warning">
                  <span className="autotrade-start-warning-label">왜 지금 시작이 안 되나요?</span>
                  <strong>{controlSurface.start.reason || "시작 가능 조건을 아직 확인하지 못했습니다."}</strong>
                </div>
              ) : null}

              <div className="autotrade-checklist-grid">
                <section className="autotrade-checklist-card">
                  <div className="autotrade-side-subhead">
                    <div>
                      <p className="eyebrow">출근 전 체크</p>
                      <h4>실매매 시작 전 확인</h4>
                    </div>
                  </div>
                  <ol className="autotrade-number-list autotrade-number-list-compact">
                    {preMarketChecklist.map((item, index) => (
                      <li key={item.label} className="autotrade-number-item">
                        <span className="autotrade-number-index">{index + 1}</span>
                        <div className="autotrade-number-copy">
                          <strong>{item.label}</strong>
                          <p>{item.done ? "완료" : "필요"}</p>
                          <small>{item.detail}</small>
                        </div>
                      </li>
                    ))}
                  </ol>
                </section>

                <section className="autotrade-checklist-card">
                  <div className="autotrade-side-subhead">
                    <div>
                      <p className="eyebrow">자동 시작 절차</p>
                      <h4>조건부 실거래 시작 흐름</h4>
                    </div>
                  </div>
                  <ol className="autotrade-number-list autotrade-number-list-compact">
                    {autoStartFlow.map((item, index) => (
                      <li key={item.label} className="autotrade-number-item">
                        <span className="autotrade-number-index">{index + 1}</span>
                        <div className="autotrade-number-copy">
                          <strong>{item.label}</strong>
                          <p>{item.done ? "확인됨" : "대기 / 점검 필요"}</p>
                          <small>{item.detail}</small>
                        </div>
                      </li>
                    ))}
                  </ol>
                </section>
              </div>

              <details className="autotrade-detail-disclosure">
                <summary>계좌 상세 보기</summary>
                <ol className="autotrade-number-list">
                  {readinessRows.map((row, index) => (
                    <li key={row.label} className="autotrade-number-item">
                      <span className="autotrade-number-index">{index + 1}</span>
                      <div className="autotrade-number-copy">
                        <strong>{row.label}</strong>
                        <p>{row.value}</p>
                        <small>{row.detail}</small>
                      </div>
                    </li>
                  ))}
                </ol>
              </details>
            </section>

            <section className="autotrade-side-group autotrade-side-engine">
              <div className="autotrade-stream-head">
                <div>
                  <p className="eyebrow">운용 제어</p>
                  <h3>실거래 엔진 제어</h3>
                </div>
                <StatusBadge tone={controlSurface.tone}>{controlSurface.label}</StatusBadge>
              </div>

              <label className="autotrade-confirm-box">
                <input type="checkbox" checked={liveStartConfirmed} onChange={(event) => setLiveStartConfirmed(event.target.checked)} />
                <span>실거래 엔진 시작 요청임을 확인했습니다.</span>
              </label>

              <div className="autotrade-engine-actions">
                <button
                  type="button"
                  className="primary-button"
                  onClick={() => runControlAction("start", mode === "real" ? "real" : "paper")}
                  disabled={actionBusy !== null || !controlSurface.start.enabled}
                  title={controlSurface.start.reason}
                >
                  {actionBusy === "start" ? "시작 중..." : mode === "real" ? "실거래 엔진 시작" : "엔진 시작"}
                </button>
                <button
                  type="button"
                  className="soft-button"
                  onClick={() => runControlAction("stop", mode === "real" ? "real" : "paper")}
                  disabled={actionBusy !== null || !controlSurface.stop.enabled}
                  title={controlSurface.stop.reason}
                >
                  {actionBusy === "stop" ? "중지 중..." : "엔진 중지"}
                </button>
              </div>

              <div className="autotrade-control-summary-inline">
                <strong>{controlSurface.start.enabled ? "실거래 시작 가능" : "실거래 시작 차단"}</strong>
                <p>{controlSurface.start.reason || modeSummaryDetail}</p>
              </div>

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
                    <p className="autotrade-control-note">추가 런타임 경고는 아직 보고되지 않았습니다.</p>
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
