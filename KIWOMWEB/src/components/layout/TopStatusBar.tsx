import { useEffect, useMemo } from "react";
import { useQueries } from "@tanstack/react-query";
import { useLocation } from "react-router-dom";
import { fetchAccountAuthStatus } from "../../api/accountApi";
import { fetchAutoTradeSummary } from "../../api/autotradeApi";
import { fetchDashboard, fetchHealth } from "../../api/kiwoomApi";
import { useAppStatusStore } from "../../stores/appStatusStore";
import type { AccountOverview } from "../../types/account";
import type { AutoTradeMode, AutoTradeState } from "../../types/autotrade";
import { getAutoTradeOperatorSummary } from "../../utils/autotradeOperatorSummary";
import { localizeSystemReason } from "../../utils/localizeSystemReason";
import { StatusBadge } from "../common/StatusBadge";

type BadgeTone = "danger" | "warning" | "positive" | "muted" | "info";

function formatDateTime(value?: string | null) {
  if (!value) return "대기 중";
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

function deriveBackendState(results: Array<{ status: string; data?: unknown }>) {
  if (results.some((result) => result.status === "success" && result.data !== undefined)) {
    return "reachable" as const;
  }
  if (results.some((result) => result.status === "pending")) {
    return "checking" as const;
  }
  return "unreachable" as const;
}

function deriveKiwoomConnected(account?: AccountOverview | null) {
  return Boolean(account?.connected && account.server_mode === "real" && account.auth_status === "ready");
}

function deriveAutotradeStatus(state?: AutoTradeState | null) {
  if (!state) return "unavailable" as const;
  if (state.engine_state === "RUNNING") return "running" as const;
  const controlUnavailable = firstBoolean(state.control_available) === false;
  const liveUnavailable = firstBoolean(state.live_trading_available) === false;
  if (controlUnavailable || liveUnavailable) return "warning" as const;
  return "stopped" as const;
}

function buildLatestNotice({
  backendState,
  account,
  autotrade,
  snapshotAt,
}: {
  backendState: "checking" | "reachable" | "unreachable";
  account?: AccountOverview | null;
  autotrade?: AutoTradeState | null;
  snapshotAt?: string | null;
}) {
  if (backendState === "checking") return "서버 상태 확인 중";
  if (backendState === "unreachable") return "서버 연결 없음";
  if (account?.last_error) return `계좌 ${localizeSystemReason(account.last_error)}`;
  const controlReason = firstText(
    autotrade?.unavailable_reason,
    autotrade?.control_reason,
    autotrade?.live_trading_reason,
    autotrade?.real_mode_reason,
  );
  if (controlReason) return `자동매매 ${localizeSystemReason(controlReason)}`;
  if (snapshotAt) return `최근 스캔 ${formatDateTime(snapshotAt)}`;
  if (account?.connected) return "계좌 연결됨";
  return "스캔 데이터 없음";
}

function buildBadges({
  backendState,
  hasSnapshot,
  snapshotTotal,
  autotrade,
}: {
  backendState: "checking" | "reachable" | "unreachable";
  hasSnapshot: boolean;
  snapshotTotal?: number;
  autotrade?: AutoTradeState | null;
}) {
  if (backendState === "checking") {
    return {
      backend: <StatusBadge tone="muted">연결 확인 중</StatusBadge>,
      scan: <StatusBadge tone="muted">스캔 확인 중</StatusBadge>,
      autotrade: <StatusBadge tone="muted">자동매매 확인 중</StatusBadge>,
    };
  }

  if (backendState === "unreachable") {
    return {
      backend: <StatusBadge tone="danger">서버 오프라인</StatusBadge>,
      scan: <StatusBadge tone="muted">스캔 불가</StatusBadge>,
      autotrade: <StatusBadge tone="muted">자동매매 불가</StatusBadge>,
    };
  }

  const autotradeStatus = deriveAutotradeStatus(autotrade);
  const autotradeTone: BadgeTone =
    autotradeStatus === "running" ? "warning" : autotradeStatus === "warning" ? "info" : "muted";
  const autotradeLabel =
    autotradeStatus === "running"
      ? "엔진 실행 중"
      : autotradeStatus === "warning"
        ? "제어 제한"
        : "엔진 대기";

  return {
    backend: <StatusBadge tone="positive">서버 연결</StatusBadge>,
    scan: (
      <StatusBadge tone={hasSnapshot && (snapshotTotal || 0) > 0 ? "info" : "muted"}>
        {hasSnapshot ? `스캔 ${snapshotTotal || 0}건` : "스캔 없음"}
      </StatusBadge>
    ),
    autotrade: <StatusBadge tone={autotradeTone}>{autotradeLabel}</StatusBadge>,
  };
}

export function TopStatusBar() {
  const { lastSyncAt, mode, latestNotice, setShellStatus, setLatestNotice } = useAppStatusStore();
  const location = useLocation();
  const isAutotradeRoute = location.pathname.startsWith("/autotrade");

  const [health, dashboard, autotrade, account] = useQueries({
    queries: [
      {
        queryKey: ["shell", "health"],
        queryFn: fetchHealth,
        refetchInterval: 60_000,
        refetchOnWindowFocus: false,
        staleTime: 30_000,
      },
      {
        queryKey: ["shell", "dashboard"],
        queryFn: () => fetchDashboard("default", 4),
        refetchInterval: 60_000,
        refetchOnWindowFocus: false,
        staleTime: 45_000,
      },
      {
        queryKey: ["autotrade", "summary", 30],
        queryFn: () => fetchAutoTradeSummary(30),
        refetchInterval: isAutotradeRoute ? false : 90_000,
        refetchOnWindowFocus: false,
        refetchOnMount: !isAutotradeRoute,
        staleTime: 60_000,
      },
      {
        queryKey: ["account", "auth-status"],
        queryFn: fetchAccountAuthStatus,
        refetchInterval: isAutotradeRoute ? false : 90_000,
        refetchOnWindowFocus: false,
        refetchOnMount: !isAutotradeRoute,
        staleTime: 60_000,
      },
    ],
  });

  const hasSnapshot = Boolean(dashboard.data?.snapshot?.scanned_at);
  const backendState = deriveBackendState([
    { status: health.status, data: health.data },
    { status: autotrade.status, data: autotrade.data },
    { status: account.status, data: account.data },
  ]);
  const backendReachable = backendState === "reachable";
  const derivedMode = normalizeMode(autotrade.data?.state?.mode);
  const kiwoomConnected = deriveKiwoomConnected(account.data);
  const autotradeStatus = backendReachable ? deriveAutotradeStatus(autotrade.data?.state) : "unavailable";
  const scanStatus = backendReachable ? (hasSnapshot ? "completed" : "idle") : backendState === "checking" ? "idle" : "unavailable";

  useEffect(() => {
    setShellStatus({
      backendState,
      backendReachable,
      kiwoomConnected,
      autotradeStatus,
      scanStatus,
      mode: derivedMode,
      lastSyncAt: health.data?.server_time ?? autotrade.data?.state?.generated_at ?? account.data?.generated_at ?? null,
    });

    setLatestNotice(
      buildLatestNotice({
        backendState,
        account: account.data,
        autotrade: autotrade.data?.state,
        snapshotAt: dashboard.data?.snapshot?.scanned_at,
      }),
    );
  }, [
    account.data,
    autotrade.data,
    autotradeStatus,
    backendReachable,
    backendState,
    dashboard.data,
    derivedMode,
    health.data,
    kiwoomConnected,
    scanStatus,
    setLatestNotice,
    setShellStatus,
  ]);

  const badges = useMemo(
    () =>
      buildBadges({
        backendState,
        hasSnapshot,
        snapshotTotal: dashboard.data?.snapshot?.total_scanned,
        autotrade: autotrade.data?.state,
      }),
    [autotrade.data, backendState, dashboard.data, hasSnapshot],
  );
  const syncLabel = lastSyncAt ? formatDateTime(lastSyncAt) : "PENDING";
  const autotradeSummary = useMemo(
    () =>
      getAutoTradeOperatorSummary(autotrade.data?.state, account.data, {
        hasQueryError: backendState === "unreachable",
        queryErrorReason: backendState === "unreachable" ? "API 연결 확인" : null,
      }),
    [account.data, autotrade.data?.state, backendState],
  );

  if (isAutotradeRoute) {
    return (
      <section className="status-strip status-strip-console status-strip-console-autotrade">
        <div className="status-strip-main status-strip-main-console status-strip-main-autotrade">
          {[autotradeSummary.current, autotradeSummary.issue, autotradeSummary.action].map((item) => (
            <div key={item.label} className={`status-strip-callout is-${item.tone}`}>
              <span>{item.label}</span>
              <strong>{item.value}</strong>
              <small>{item.detail}</small>
            </div>
          ))}
        </div>
        <div className="status-strip-side">
          <strong className="status-strip-notice">{latestNotice}</strong>
          <span className="status-strip-meta">업데이트 {syncLabel}</span>
        </div>
      </section>
    );
  }

  return (
    <section className="status-strip status-strip-console">
      <div className="status-strip-main status-strip-main-console">
        {badges.backend}
        {badges.scan}
        {badges.autotrade}
        <StatusBadge tone={mode === "real" ? "danger" : "muted"}>
          {mode === "real" ? "실거래" : "조회"} 모드
        </StatusBadge>
      </div>
      <div className="status-strip-side">
        <strong className="status-strip-notice">{latestNotice}</strong>
        <span className="status-strip-meta">업데이트 {syncLabel}</span>
      </div>
    </section>
  );
}
