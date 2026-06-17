import { useEffect, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { NavLink, useLocation } from "react-router-dom";
import { fetchAccountAuthStatus } from "../../api/accountApi";
import { fetchAutoTradeStatus } from "../../api/autotradeApi";
import type { AccountOverview } from "../../types/account";
import type { AutoTradeState } from "../../types/autotrade";
import { useAppStatusStore } from "../../stores/appStatusStore";
import { useSelectedStockStore } from "../../stores/selectedStockStore";
import { getAutoTradeAccountRefetchMs, getAutoTradeSummaryRefetchMs } from "../../utils/autotradePolling";
import { getAutoTradeOperatorSummary } from "../../utils/autotradeOperatorSummary";
import {
  readCachedAccountOverview,
  readCachedAccountOverviewUpdatedAt,
  readCachedAutoTradeSummary,
  readCachedAutoTradeSummaryUpdatedAt,
  writeCachedAccountOverview,
  writeCachedAutoTradeSummary,
} from "../../utils/autotradeUiCache";

type SidebarOpsTone = "muted" | "info" | "warning" | "positive" | "danger";

type SidebarOpsRow = {
  label: string;
  value: string;
  detail: string;
  tone: SidebarOpsTone;
};

type SidebarOpsSummary = {
  headline: string;
  summary: string | null;
  rows: SidebarOpsRow[];
};

type NavItem = {
  key: string;
  title: string;
  subtitle: string;
  to?: string;
  disabled?: boolean;
  tone: "public" | "operator";
};

function joinClassNames(...tokens: Array<string | false | null | undefined>) {
  return tokens.filter(Boolean).join(" ");
}

export function SideNav() {
  const { backendState, kiwoomConnected, mode } = useAppStatusStore();
  const { selectedCode, selectedName } = useSelectedStockStore();
  const cachedSummary = useMemo(() => readCachedAutoTradeSummary(), []);
  const cachedAccount = useMemo(() => readCachedAccountOverview(), []);
  const location = useLocation();
  const isAutotradeRoute = location.pathname.startsWith("/autotrade");
  const isLongtermRoute = location.pathname.startsWith("/longterm");
  const effectiveBackendReachable = backendState === "reachable";

  const showSelected = effectiveBackendReachable && Boolean(selectedCode);
  const selectedHint = backendState === "checking" ? "확인 중" : effectiveBackendReachable ? "검색에서 선택" : "서버 필요";
  const modeLabel = mode === "real" || mode === "paper" ? "거래" : "읽기";
  const backendLabel = backendState === "reachable" ? "온라인" : backendState === "checking" ? "확인 중" : "오프라인";
  const sessionLabel = kiwoomConnected ? "연결됨" : effectiveBackendReachable ? "로그인 필요" : "사용 불가";

  const autotradeStatusQuery = useQuery({
    queryKey: ["autotrade", "status"],
    queryFn: () => fetchAutoTradeStatus(),
    enabled: isAutotradeRoute,
    initialData: cachedSummary?.state,
    initialDataUpdatedAt: readCachedAutoTradeSummaryUpdatedAt(cachedSummary),
    refetchInterval: (query) => {
      const state = query.state.data as AutoTradeState | undefined;
      return getAutoTradeSummaryRefetchMs(state);
    },
    refetchOnWindowFocus: true,
  });
  const autotradeAccountQuery = useQuery({
    queryKey: ["account", "auth-status"],
    queryFn: () => fetchAccountAuthStatus(),
    enabled: isAutotradeRoute,
    initialData: cachedAccount,
    initialDataUpdatedAt: readCachedAccountOverviewUpdatedAt(cachedAccount),
    refetchInterval: (query) => getAutoTradeAccountRefetchMs(query.state.data as AccountOverview | undefined),
    refetchOnWindowFocus: true,
  });

  useEffect(() => {
    if (autotradeStatusQuery.data && cachedSummary) {
      writeCachedAutoTradeSummary({ ...cachedSummary, state: autotradeStatusQuery.data });
    }
  }, [autotradeStatusQuery.data, cachedSummary]);

  useEffect(() => {
    if (autotradeAccountQuery.data) {
      writeCachedAccountOverview(autotradeAccountQuery.data);
    }
  }, [autotradeAccountQuery.data]);

  const summaryAccount = autotradeStatusQuery.data?.readiness?.account as AccountOverview | undefined;
  const autotradeSidebarError = isAutotradeRoute && Boolean(autotradeStatusQuery.error || autotradeAccountQuery.error);
  const autotradeSummary = getAutoTradeOperatorSummary(
    autotradeStatusQuery.data,
    autotradeAccountQuery.data ?? summaryAccount,
    {
      hasQueryError: autotradeSidebarError,
      queryErrorReason: autotradeSidebarError ? "API reachability" : null,
    },
  );
  const autotradeSidebar: SidebarOpsSummary = {
    headline: autotradeSummary.current.value,
    summary: autotradeSummary.current.detail,
    rows: [
      {
        label: autotradeSummary.issue.label,
        value: autotradeSummary.issue.value,
        detail: autotradeSummary.issue.detail,
        tone: autotradeSummary.issue.tone,
      },
      {
        label: autotradeSummary.action.label,
        value: autotradeSummary.action.value,
        detail: autotradeSummary.action.detail,
        tone: autotradeSummary.action.tone,
      },
      {
        label: "Scan",
        value: autotradeSummary.scan.value,
        detail: autotradeSummary.scan.detail,
        tone: autotradeSummary.scan.tone,
      },
    ],
  };

  const publicSafeNavItems: NavItem[] = [
    {
      key: "scan",
      to: "/scanner",
      title: "종목검색",
      subtitle: "웹 공통 검색",
      tone: "public",
    },
    showSelected && selectedCode
      ? {
          key: "stock-detail",
          to: `/stocks/${selectedCode}`,
          title: "종목상세",
          subtitle: selectedName || selectedCode,
          tone: "public",
        }
      : {
          key: "stock-detail-disabled",
          title: "종목상세",
          subtitle: selectedHint,
          disabled: true,
          tone: "public",
        },
    {
      key: "longterm",
      to: "/longterm",
      title: "산업군",
      subtitle: "웹 공통 롱텀",
      tone: "public",
    },
  ];

  const operatorNavItems: NavItem[] = [
    {
      key: "autotrade",
      to: "/autotrade",
      title: "자동매매",
      subtitle: "계좌, 주문, 실행",
      tone: "operator",
    },
  ];

  return (
    <aside className={`sidebar-shell${isAutotradeRoute ? " is-autotrade-nav" : ""}`}>
      <div className="sidebar-head">
        <div className="brand-panel compact">
          <h1>KIWOM</h1>
        </div>
      </div>

      <nav className="side-nav side-nav-console" aria-label="Primary">
        <section className="side-nav-group side-nav-group-public" aria-label="Public-safe pages">
          <div className="side-nav-group-label">
            <strong>웹 공통</strong>
            <span>검색과 롱텀</span>
          </div>
          {publicSafeNavItems.map((item) =>
            item.disabled ? (
              <div
                key={item.key}
                className={joinClassNames("side-nav-link", `side-nav-link-${item.tone}`, "disabled")}
                aria-disabled="true"
              >
                <strong>{item.title}</strong>
                <span>{item.subtitle}</span>
              </div>
            ) : (
              <NavLink
                key={item.key}
                to={item.to || "/"}
                className={({ isActive }) =>
                  joinClassNames("side-nav-link", `side-nav-link-${item.tone}`, isActive && "active")
                }
              >
                <strong>{item.title}</strong>
                <span>{item.subtitle}</span>
              </NavLink>
            ),
          )}
        </section>

        <section className="side-nav-group side-nav-group-operator" aria-label="Operator-only pages">
          <div className="side-nav-group-label">
            <strong>로컬 전용</strong>
            <span>실행 제어</span>
          </div>
          {operatorNavItems.map((item) => (
            <NavLink
              key={item.key}
              to={item.to || "/"}
              className={({ isActive }) =>
                joinClassNames("side-nav-link", `side-nav-link-${item.tone}`, isActive && "active")
              }
            >
              <strong>{item.title}</strong>
              <span>{item.subtitle}</span>
            </NavLink>
          ))}
        </section>
      </nav>

      <div className="sidebar-console-footer">
        {isAutotradeRoute ? (
          <div className="sidebar-ops-plain" aria-label="Operator summary">
            <div className="sidebar-ops-head">
              <span>OPS</span>
              <strong>{autotradeSidebar.headline}</strong>
            </div>
            {autotradeSidebar.summary ? <p className="sidebar-ops-summary">{autotradeSidebar.summary}</p> : null}
            {autotradeSidebar.rows.length ? (
              <dl className="sidebar-ops-list">
                {autotradeSidebar.rows.map((row) => (
                  <div key={row.label} className={`sidebar-ops-row is-${row.tone}`}>
                    <dt>{row.label}</dt>
                    <dd>
                      <strong>{row.value}</strong>
                      <span>{row.detail}</span>
                    </dd>
                  </div>
                ))}
              </dl>
            ) : null}
          </div>
        ) : isLongtermRoute ? (
          <div className="sidebar-mini-note sidebar-mini-note-console">
            <strong>산업군</strong>
            <span>공개 웹과 같은 롱텀 화면입니다.</span>
          </div>
        ) : (
          <div className="sidebar-mini-note sidebar-mini-note-console">
            <strong>{backendLabel}</strong>
            <span>
              {modeLabel} 모드 · {sessionLabel}
            </span>
          </div>
        )}
      </div>
    </aside>
  );
}
