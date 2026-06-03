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
  const hideTopStatus = location.pathname.startsWith("/autotrade") || location.pathname.startsWith("/longterm");

  useEffect(() => {
    if (backendState === "unreachable") {
      clearSelectedStock();
    }
  }, [backendState, clearSelectedStock]);

  return (
    <div className="workbench-shell app-shell-console">
      <SideNav />
      <div className="workspace-shell workspace-shell-console">
        {!hideTopStatus ? (
          <div className="top-status-shell">
            <TopStatusBar />
          </div>
        ) : null}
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
