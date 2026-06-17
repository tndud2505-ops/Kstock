import type { PropsWithChildren } from "react";
import { useEffect } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { SideNav } from "../components/layout/SideNav";
import { TopStatusBar } from "../components/layout/TopStatusBar";
import { useAppStatusStore } from "../stores/appStatusStore";
import { useSelectedStockStore } from "../stores/selectedStockStore";

export function AppLayout({ children }: PropsWithChildren) {
  const { backendReachable, backendState } = useAppStatusStore();
  const { clearSelectedStock } = useSelectedStockStore();
  const location = useLocation();
  const isAutotradeRoute = location.pathname.startsWith("/autotrade");
  const isPublicSafeRoute =
    location.pathname.startsWith("/scan") ||
    location.pathname.startsWith("/scanner") ||
    location.pathname.startsWith("/stocks") ||
    location.pathname.startsWith("/longterm");
  const isOperatorOnlyRoute = isAutotradeRoute;
  const hideTopStatus = isAutotradeRoute || location.pathname.startsWith("/longterm");

  useEffect(() => {
    if (backendState === "unreachable") {
      clearSelectedStock();
    }
  }, [backendState, clearSelectedStock]);

  return (
    <div
      className={`workbench-shell app-shell-console${isAutotradeRoute ? " is-autotrade-layout" : ""}${
        isPublicSafeRoute ? " is-public-safe-route" : ""
      }${isOperatorOnlyRoute ? " is-operator-route" : ""}`}
    >
      <SideNav />
      <div className="workspace-shell workspace-shell-console">
        {!hideTopStatus ? (
          <div className="top-status-shell">
            <TopStatusBar />
          </div>
        ) : null}
        <div className={`workspace-route-band${isPublicSafeRoute ? " is-public-safe" : ""}${isOperatorOnlyRoute ? " is-operator" : ""}`}>
          <strong>{isOperatorOnlyRoute ? "자동매매 전용 화면" : "공개 웹과 같은 읽기 화면"}</strong>
          <span>
            {isOperatorOnlyRoute
              ? "계좌, 주문, Gateway 상태와 실행 제어는 이 화면에만 둡니다."
              : "검색과 산업군 화면은 공개 웹 UI와 같은 읽기 전용 기준을 따릅니다."}
          </span>
        </div>
        <main className="workspace-content workspace-content-console">
          {backendState === "unreachable" ? (
            <div className="engine-gate">
              <strong>서버 연결이 필요합니다.</strong>
              <p>현재 앱이 서버에 연결되지 않아 화면 상태가 정확하지 않을 수 있습니다. 서버 상태를 먼저 확인해 주세요.</p>
            </div>
          ) : backendReachable || backendState === "checking" ? (
            children ?? <Outlet />
          ) : null}
        </main>
      </div>
    </div>
  );
}
