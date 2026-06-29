import type { AccountOverview } from "../types/account";
import type { AutoTradeState } from "../types/autotrade";
import { compactAccountRef } from "./autotradeAccountRef";
import { getAutoTradeScanStatusMeta } from "./autotradeScanStatus";
import { localizeSystemReason } from "./localizeSystemReason";

export type SummaryTone = "danger" | "warning" | "positive" | "muted" | "info";

export type AutoTradeOperatorSummaryItem = {
  label: string;
  value: string;
  detail: string;
  tone: SummaryTone;
};

export type AutoTradeOperatorSummary = {
  current: AutoTradeOperatorSummaryItem;
  engine: AutoTradeOperatorSummaryItem;
  account: AutoTradeOperatorSummaryItem;
  scan: AutoTradeOperatorSummaryItem;
  issue: AutoTradeOperatorSummaryItem;
  action: AutoTradeOperatorSummaryItem;
};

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

function localizeReason(value?: string | null) {
  if (!value) return "";
  const localized = localizeSystemReason(value) || value;
  const normalized = localized.trim();
  if (normalized === "Kiwoom real backend is unavailable in this runtime.") return "실거래 백엔드 미연결";
  return localized;
}

function isExternalGatewayDisconnected(account?: AccountOverview | null) {
  return account?.source === "external_session_gateway" && account?.auth_status === "disconnected";
}

function disconnectedAccountValue(account?: AccountOverview | null) {
  return isExternalGatewayDisconnected(account) ? "Gateway 끊김" : "로그인 필요";
}

function disconnectedAccountDetail(account?: AccountOverview | null) {
  return isExternalGatewayDisconnected(account) ? "Gateway 상태 확인" : "키움 로그인";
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

function normalizeMode(mode?: string | null) {
  if (mode === "real" || mode === "paper") return "real" as const;
  return "readonly" as const;
}

function isEngineRunning(state?: AutoTradeState | null) {
  if (!state) return false;
  if (state.is_engine_active) return true;
  const engineState = String(state.engine_state || "").toUpperCase();
  return ["INIT_DATA_LOADING", "ACCOUNT_SYNCING", "BUILDING_SNAPSHOT", "PRICE_WARMUP", "READY", "RUNNING", "PAUSED"].includes(engineState);
}

function engineLabel(state?: AutoTradeState | null) {
  if (!state) return "상태 확인";
  if (state.last_cycle_status === "ERROR") return "사이클 오류";
  const engineState = String(state.engine_state || "").toUpperCase();
  if (engineState === "RUNNING") return "실행 중";
  if (engineState === "PAUSED") return "일시정지";
  if (engineState === "READY") return "대기";
  if (engineState === "PRICE_WARMUP") return "가격 준비";
  if (engineState === "BUILDING_SNAPSHOT") return "스냅샷 준비";
  if (engineState === "ACCOUNT_SYNCING") return "계좌 동기화";
  if (engineState === "INIT_DATA_LOADING") return "초기 적재";
  if (engineState === "STOPPED") return "중지";
  return state.engine_state || "상태 확인";
}

function compactReason(value?: string | null, fallback = "상태 확인") {
  const localized = localizeReason(value) || fallback;
  const first = localized
    .split(/\s*\/\s*/)
    .map((part) => part.trim())
    .filter(Boolean)[0];
  return first || fallback;
}

function distinctDetail(value: string, detail: string, fallback: string) {
  const normalizedValue = value.trim();
  const normalizedDetail = detail.trim();
  if (!normalizedDetail) return fallback;
  return normalizedValue === normalizedDetail ? fallback : normalizedDetail;
}

function getStartReason(state?: AutoTradeState | null) {
  return compactReason(
    firstText(
      state?.controls?.start?.reason,
      state?.start_reason,
      state?.readiness?.live_blockers?.[0],
      state?.live_trading_reason,
      state?.buy_gate_reason,
    ),
    "조건 확인",
  );
}

function getStartEnabled(state?: AutoTradeState | null) {
  return firstBoolean(
    state?.controls?.start?.enabled,
    state?.controls?.start?.available,
    state?.start_available,
  ) === true;
}

function buildModeItem(state?: AutoTradeState | null, account?: AccountOverview | null): AutoTradeOperatorSummaryItem {
  const mode = normalizeMode(state?.mode);
  if (mode !== "real") {
    return {
      label: "모드",
      value: "조회 전용",
      detail: "주문 미연결",
      tone: "muted",
    };
  }
  if (!account?.connected) {
    return {
      label: "모드",
      value: "실거래 준비",
      detail: disconnectedAccountValue(account),
      tone: "warning",
    };
  }
  if (account.server_mode === "simulation") {
    return {
      label: "모드",
      value: "모의 서버",
      detail: "실서버 전환 필요",
      tone: "danger",
    };
  }
  if (account.server_mode === "unknown") {
    return {
      label: "모드",
      value: "실거래 확인",
      detail: "서버 상태 확인",
      tone: "warning",
    };
  }
  return {
    label: "모드",
    value: "실거래",
    detail: "실서버 연결",
    tone: "positive",
  };
}

function buildEngineItem(state?: AutoTradeState | null): AutoTradeOperatorSummaryItem {
  const running = isEngineRunning(state);
  return {
    label: "엔진",
    value: engineLabel(state),
    detail: state?.last_cycle_at ? `최근 ${formatDateTime(state.last_cycle_at)}` : running ? "실행 중" : "정지 상태",
    tone: state?.last_cycle_status === "ERROR" ? "danger" : running ? "positive" : getStartEnabled(state) ? "info" : "muted",
  };
}

function buildAccountItem(account?: AccountOverview | null): AutoTradeOperatorSummaryItem {
  const compactAccount = compactAccountRef(account?.resolved_account_no, account?.account_hint);
  const cashStatus = account?.account_pipeline?.cash_query?.status;
  if (!account?.connected) {
    return {
      label: "계좌",
      value: disconnectedAccountValue(account),
      detail: disconnectedAccountDetail(account),
      tone: "danger",
    };
  }
  if (account.server_mode === "simulation") {
    return {
      label: "계좌",
      value: "모의 서버",
      detail: compactAccount || "실서버 전환",
      tone: "danger",
    };
  }
  if (!account.resolved_account_no && !account.account_hint) {
    return {
      label: "계좌",
      value: "계좌 선택",
      detail: "번호 확인",
      tone: "warning",
    };
  }
  if (!account.password_configured || account.auth_status === "needs_password") {
    return {
      label: "계좌",
      value: "비번 입력",
      detail: compactAccount || "계좌 인증",
      tone: "warning",
    };
  }
  if (!account.financial_snapshot_ready) {
    return {
      label: "계좌",
      value: cashStatus === "empty" ? "현금 없음" : "현금 조회",
      detail: compactAccount || "잔고 확인",
      tone: cashStatus === "empty" ? "danger" : "warning",
    };
  }
  return {
    label: "계좌",
    value: "계좌 준비",
    detail: compactAccount || "실주문 기준",
    tone: "positive",
  };
}

function buildScanItem(state?: AutoTradeState | null): AutoTradeOperatorSummaryItem {
  if (!state) {
    return {
      label: "스캔",
      value: "상태 확인",
      detail: "스캔 데이터 대기",
      tone: "muted",
    };
  }
  const scanMeta = getAutoTradeScanStatusMeta(state);
  const progress = state.last_start_scan_refresh_progress;
  const refreshResult = state.last_start_scan_refresh_result;
  const publishMode = progress?.publish_mode ?? refreshResult?.publish_mode ?? null;
  const publicWebRefresh = refreshResult?.public_web_refresh ?? null;
  const compactPublishMode = publishMode === "append" ? "append" : publishMode === "replace" ? "full" : null;
  const compactWebRefresh =
    publicWebRefresh?.status === "ok"
      ? "웹 완료"
      : publicWebRefresh?.status === "failed"
        ? "웹 실패"
        : null;
  const hasProgress = state.scan_refresh_in_progress && typeof progress?.total === "number" && progress.total > 0;
  if (hasProgress) {
    return {
      label: "스캔",
      value: `${progress?.done ?? 0}/${progress?.total ?? 0}`,
      detail: [`통과 ${progress?.pass ?? 0}개`, compactPublishMode].filter(Boolean).join(" · "),
      tone: "info",
    };
  }
  if (scanMeta.usesReferenceSnapshot) {
    return {
      label: "스캔",
      value: "기준 스냅샷",
      detail: state.snapshot_scanned_at ? `마지막 ${formatDateTime(state.snapshot_scanned_at)}` : "갱신 필요",
      tone: "warning",
    };
  }
  if (scanMeta.candidateSnapshotStale) {
    return {
      label: "스캔",
      value: "갱신 필요",
      detail: state.snapshot_scanned_at ? `마지막 ${formatDateTime(state.snapshot_scanned_at)}` : compactReason(state.real_scan_reason, "스캔 없음"),
      tone: "warning",
    };
  }
  return {
    label: "스캔",
    value: "최신",
    detail: [
      state.snapshot_scanned_at ? `최근 ${formatDateTime(state.snapshot_scanned_at)}` : "최신 스캔",
      compactPublishMode,
      compactWebRefresh,
    ]
      .filter(Boolean)
      .join(" · "),
    tone: "positive",
  };
}

function buildIssueItem(
  state?: AutoTradeState | null,
  account?: AccountOverview | null,
  options?: { hasQueryError?: boolean; queryErrorReason?: string | null },
): AutoTradeOperatorSummaryItem {
  if (options?.hasQueryError) {
    return {
      label: "가장 큰 문제",
      value: "서버 확인",
      detail: options.queryErrorReason || "API 연결 확인",
      tone: "danger",
    };
  }
  if (!account?.connected) {
    return {
      label: "가장 큰 문제",
      value: disconnectedAccountValue(account),
      detail: disconnectedAccountDetail(account),
      tone: "danger",
    };
  }
  if (account.server_mode === "simulation") {
    return {
      label: "가장 큰 문제",
      value: "모의 서버",
      detail: "실주문 불가",
      tone: "danger",
    };
  }
  if (state?.last_cycle_status === "ERROR") {
    return {
      label: "가장 큰 문제",
      value: "사이클 오류",
      detail: compactReason(state.last_cycle_error, "최근 사이클 실패"),
      tone: "danger",
    };
  }
  const startReason = getStartReason(state);
  if (startReason && !getStartEnabled(state) && startReason !== "조건 확인") {
    const rawDetail = compactReason(state?.readiness?.live_blockers?.[0] || state?.live_trading_reason || state?.start_reason, startReason);
    const fallbackDetail = startReason.includes("실주문") || startReason.includes("미개방") ? "시작 불가" : "운용 확인";
    return {
      label: "가장 큰 문제",
      value: startReason,
      detail: distinctDetail(startReason, rawDetail, fallbackDetail),
      tone: startReason.includes("오류") ? "danger" : "warning",
    };
  }
  const scanItem = buildScanItem(state);
  if (scanItem.value === "기준 스냅샷" || scanItem.value === "갱신 필요") {
    return {
      label: "가장 큰 문제",
      value: scanItem.value,
      detail: scanItem.detail,
      tone: scanItem.tone,
    };
  }
  const runtimeMessage = localizeReason(firstText(state?.operator_runtime_warning?.messages?.[0], state?.stop_warning, state?.pause_reason));
  if (runtimeMessage) {
    return {
      label: "가장 큰 문제",
      value: runtimeMessage,
      detail: runtimeMessage,
      tone: "warning",
    };
  }
  return {
    label: "가장 큰 문제",
    value: "문제 없음",
    detail: "즉시 차단 없음",
    tone: "positive",
  };
}

function buildActionItem(
  state?: AutoTradeState | null,
  account?: AccountOverview | null,
  options?: { hasQueryError?: boolean; queryErrorReason?: string | null },
): AutoTradeOperatorSummaryItem {
  if (options?.hasQueryError) {
    return {
      label: "다음 행동",
      value: "전체 확인",
      detail: options.queryErrorReason || "API 연결 확인",
      tone: "danger",
    };
  }
  if (!account?.connected) {
    return {
      label: "다음 행동",
      value: isExternalGatewayDisconnected(account) ? "Gateway 확인" : "키움 로그인",
      detail: isExternalGatewayDisconnected(account) ? "기존 Gateway 상태 확인" : "계좌 연결",
      tone: "danger",
    };
  }
  if (account.server_mode === "simulation") {
    return {
      label: "다음 행동",
      value: "실서버 전환",
      detail: "모의 서버 종료",
      tone: "danger",
    };
  }
  if (!account.resolved_account_no && !account.account_hint) {
    return {
      label: "다음 행동",
      value: "계좌 선택",
      detail: "계좌 번호 확인",
      tone: "warning",
    };
  }
  if (!account.password_configured || account.auth_status === "needs_password") {
    return {
      label: "다음 행동",
      value: "비번 입력",
      detail: "계좌 인증",
      tone: "warning",
    };
  }
  if (!account.financial_snapshot_ready) {
    return {
      label: "다음 행동",
      value: "현금 조회",
      detail: "계좌 준비 확인",
      tone: "warning",
    };
  }
  const startReason = getStartReason(state);
  if (startReason.includes("실주문") || startReason.includes("미개방")) {
    return {
      label: "다음 행동",
      value: "운용 확인",
      detail: "실주문 허용 확인",
      tone: "warning",
    };
  }
  if (startReason.includes("재동기화")) {
    return {
      label: "다음 행동",
      value: "계좌 재동기화",
      detail: "시작 전 동기화",
      tone: "warning",
    };
  }
  if (startReason.includes("동기화")) {
    return {
      label: "다음 행동",
      value: "계좌 동기화",
      detail: "시작 전 동기화",
      tone: "warning",
    };
  }
  if (startReason.includes("체크")) {
    return {
      label: "다음 행동",
      value: "체크 후 시작",
      detail: "실거래 확인",
      tone: "warning",
    };
  }
  const scanItem = buildScanItem(state);
  if (scanItem.value === "기준 스냅샷" || scanItem.value === "갱신 필요") {
    return {
      label: "다음 행동",
      value: isEngineRunning(state) ? "엔진 중지 후 스캔" : "스캔 갱신",
      detail: scanItem.detail,
      tone: "warning",
    };
  }
  if (state?.scan_refresh_in_progress) {
    return {
      label: "다음 행동",
      value: "스캔 대기",
      detail: scanItem.detail,
      tone: "info",
    };
  }
  if (getStartEnabled(state)) {
    return {
      label: "다음 행동",
      value: "엔진 시작",
      detail: "실거래 준비 완료",
      tone: "positive",
    };
  }
  if (isEngineRunning(state)) {
    return {
      label: "다음 행동",
      value: "보유·주문 감시",
      detail: "엔진 실행 중",
      tone: "info",
    };
  }
  return {
    label: "다음 행동",
    value: "조건 확인",
    detail: startReason,
    tone: "muted",
  };
}

export function getAutoTradeOperatorSummary(
  state?: AutoTradeState | null,
  account?: AccountOverview | null,
  options?: { hasQueryError?: boolean; queryErrorReason?: string | null },
): AutoTradeOperatorSummary {
  const modeItem = buildModeItem(state, account);
  const engineItem = buildEngineItem(state);
  const accountItem = buildAccountItem(account);
  const scanItem = buildScanItem(state);
  const issueItem = buildIssueItem(state, account, options);
  const actionItem = buildActionItem(state, account, options);

  const currentValue =
    options?.hasQueryError
      ? "서버 확인"
      : isEngineRunning(state)
        ? "실행 중"
        : getStartEnabled(state)
          ? "시작 가능"
          : !account?.connected
            ? disconnectedAccountValue(account)
            : !account.password_configured || account.auth_status === "needs_password" || !account.financial_snapshot_ready
              ? "계좌 준비"
              : "준비 중";

  return {
    current: {
      label: "현재 상태",
      value: currentValue,
      detail: `${modeItem.value} · ${engineItem.value}`,
      tone:
        options?.hasQueryError
          ? "danger"
          : currentValue === "시작 가능"
            ? "positive"
            : currentValue === "계좌 준비"
              ? "warning"
              : engineItem.tone,
    },
    engine: engineItem,
    account: accountItem,
    scan: scanItem,
    issue: issueItem,
    action: actionItem,
  };
}
