import { useQueries } from "@tanstack/react-query";
import { NavLink, useLocation } from "react-router-dom";
import { fetchAccountAuthStatus } from "../../api/accountApi";
import { fetchAutoTradeSummary } from "../../api/autotradeApi";
import { useAppStatusStore } from "../../stores/appStatusStore";
import { useSelectedStockStore } from "../../stores/selectedStockStore";
import type { AccountOverview } from "../../types/account";
import type { AutoTradeState } from "../../types/autotrade";
import { localizeSystemReason } from "../../utils/localizeSystemReason";

type SidebarOpsTone = "positive" | "warning" | "danger" | "muted" | "info";

const ACTIVE_ENGINE_STATES = new Set(["INIT_DATA_LOADING", "ACCOUNT_SYNCING", "BUILDING_SNAPSHOT", "PRICE_WARMUP", "READY", "RUNNING", "PAUSED"]);

function formatSidebarNumber(value?: number | null, digits = 0) {
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  return new Intl.NumberFormat("ko-KR", { maximumFractionDigits: digits }).format(value);
}

function formatSidebarDate(value?: string | null) {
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

function isEngineActive(state?: AutoTradeState | null) {
  return Boolean(state?.is_engine_active) || ACTIVE_ENGINE_STATES.has(String(state?.engine_state || "").toUpperCase());
}

function buildSidebarOps({
  account,
  state,
  backendState,
}: {
  account?: AccountOverview | null;
  state?: AutoTradeState | null;
  backendState: "checking" | "reachable" | "unreachable";
}) {
  const engineActive = isEngineActive(state);
  const scanRefreshing = Boolean(state?.scan_refresh_in_progress);
  const scanStale = Boolean(state?.snapshot_refresh_due || state?.real_scan_fresh === false || !state?.snapshot_scanned_at);
  const startAvailable = state?.start_available === true;
  const startReason =
    state?.start_reason ||
    state?.live_trading_reason ||
    state?.control_reason ||
    state?.unavailable_reason ||
    account?.last_error ||
    "";
  const startReasonText = startReason ? localizeSystemReason(startReason) : "조건 확인 대기";

  const headline =
    backendState === "checking"
      ? "상태 확인 중"
      : backendState === "unreachable"
        ? "백엔드 오프라인"
        : engineActive
          ? "엔진 실행 중"
          : startAvailable
            ? "시작 가능"
            : "시작 차단";

  const lines: Array<{ label: string; value: string; detail?: string; tone: SidebarOpsTone }> = [
    {
      label: "로그인",
      value: account?.connected ? (account.server_mode === "real" ? "실서버" : "모의/확인") : "미연결",
      detail: account?.server_mode === "real" ? "키움 연결" : account?.server_mode === "simulation" ? "모의서버" : "서버 확인",
      tone: account?.connected && account.server_mode === "real" ? "positive" : account?.connected ? "warning" : "danger",
    },
    {
      label: "계좌",
      value: account?.auth_status === "ready" ? "준비 완료" : "준비 필요",
      detail: account?.resolved_account_no || account?.account_hint || "--",
      tone: account?.auth_status === "ready" ? "positive" : "warning",
    },
    {
      label: "현금",
      value: formatSidebarNumber(account?.orderable_cash, 0),
      detail: account?.financial_snapshot_ready ? `동기화 ${formatSidebarDate(state?.last_account_sync_at)}` : "조회 대기",
      tone: account?.financial_snapshot_ready ? "positive" : "warning",
    },
    {
      label: "스캔",
      value: scanRefreshing ? "갱신 중" : scanStale ? "갱신 필요" : "사용 가능",
      detail: scanRefreshing ? "진행 중" : scanStale ? "최신 스캔 필요" : formatSidebarDate(state?.snapshot_scanned_at),
      tone: scanRefreshing ? "info" : scanStale ? "warning" : "positive",
    },
    {
      label: "엔진",
      value: engineActive ? String(state?.engine_state || "ACTIVE") : "중지",
      detail: state?.pause_reason ? localizeSystemReason(state.pause_reason) : state?.engine_state || "--",
      tone: engineActive ? "positive" : "muted",
    },
    {
      label: "실거래",
      value: startAvailable ? "시작 가능" : "차단",
      detail: startReasonText,
      tone: startAvailable ? "positive" : "danger",
    },
  ];

  return { headline, lines };
}

export function SideNav() {
  const { backendReachable, backendState, kiwoomConnected, mode } = useAppStatusStore();
  const { selectedCode, selectedName } = useSelectedStockStore();
  const location = useLocation();
  const isAutotradeRoute = location.pathname.startsWith("/autotrade");
  const queriesEnabled = isAutotradeRoute && backendState !== "unreachable";

  const [autotradeSummary, accountStatus] = useQueries({
    queries: [
      {
        queryKey: ["autotrade", "summary", 30],
        queryFn: () => fetchAutoTradeSummary(30),
        enabled: queriesEnabled,
        refetchInterval: isAutotradeRoute ? 90_000 : false,
        refetchOnWindowFocus: false,
        staleTime: 60_000,
      },
      {
        queryKey: ["account", "auth-status"],
        queryFn: fetchAccountAuthStatus,
        enabled: queriesEnabled,
        refetchInterval: isAutotradeRoute ? 90_000 : false,
        refetchOnWindowFocus: false,
        staleTime: 60_000,
      },
    ],
  });

  const showSelected = backendReachable && Boolean(selectedCode);
  const selectedHint = backendState === "checking" ? "상태 확인 중" : backendReachable ? "선택 없음" : "백엔드 연결 필요";
  const modeLabel = mode === "real" ? "실거래" : mode === "paper" ? "모의" : "조회";
  const backendLabel = backendState === "reachable" ? "API 정상" : backendState === "checking" ? "API 확인 중" : "API 오프라인";
  const sessionLabel = kiwoomConnected ? "키움 연결됨" : backendReachable ? "로그인 대기" : "세션 대기";
  const sidebarOps = buildSidebarOps({
    account: accountStatus.data,
    state: autotradeSummary.data?.state,
    backendState,
  });

  return (
    <aside className="sidebar-shell">
      <div className="sidebar-head">
        <div className="brand-panel compact">
          <h1>KIWOM</h1>
        </div>
      </div>

      <nav className="side-nav side-nav-console" aria-label="Primary">
        <NavLink to="/scan" className={({ isActive }) => `side-nav-link${isActive ? " active" : ""}`}>
          <strong>스캔</strong>
          <span>실시간 결과</span>
        </NavLink>

        {showSelected && selectedCode ? (
          <NavLink to={`/stocks/${selectedCode}`} className={({ isActive }) => `side-nav-link${isActive ? " active" : ""}`}>
            <strong>종목 상세</strong>
            <span>{selectedName || selectedCode}</span>
          </NavLink>
        ) : (
          <div className="side-nav-link disabled" aria-disabled="true">
            <strong>종목 상세</strong>
            <span>{selectedHint}</span>
          </div>
        )}

        <NavLink to="/autotrade" className={({ isActive }) => `side-nav-link${isActive ? " active" : ""}`}>
          <strong>자동매매</strong>
          <span>계좌와 주문</span>
        </NavLink>
      </nav>

      <div className="sidebar-console-footer">
        {isAutotradeRoute ? (
          <section className="sidebar-ops-plain" aria-label="자동매매 운영 체크">
            <div className="sidebar-ops-head">
              <span>운영 체크</span>
              <strong>{sidebarOps.headline}</strong>
            </div>
            <dl className="sidebar-ops-list">
              {sidebarOps.lines.map((line) => (
                <div key={line.label} className={`sidebar-ops-row is-${line.tone}`}>
                  <dt>{line.label}</dt>
                  <dd>
                    <strong>{line.value}</strong>
                    {line.detail ? <span>{line.detail}</span> : null}
                  </dd>
                </div>
              ))}
            </dl>
          </section>
        ) : null}
        <div className="sidebar-mini-note sidebar-mini-note-console">
          <strong>{backendLabel}</strong>
          <span>
            {modeLabel} 모드 · {sessionLabel}
          </span>
        </div>
      </div>
    </aside>
  );
}
