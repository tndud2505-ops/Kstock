import type { PropsWithChildren } from "react";
import { useEffect } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { SideNav } from "../components/layout/SideNav";
import { TopStatusBar } from "../components/layout/TopStatusBar";
import { useAppStatusStore } from "../stores/appStatusStore";
import { useSelectedStockStore } from "../stores/selectedStockStore";

export function AppLayout({ children }: PropsWithChildren) {
  const location = useLocation();
  const { backendReachable, backendState } = useAppStatusStore();
  const { clearSelectedStock } = useSelectedStockStore();

  useEffect(() => {
    if (backendState === "unreachable") {
      clearSelectedStock();
    }
  }, [backendState, clearSelectedStock]);

  const hideTopStatusBar = location.pathname.startsWith("/autotrade");

  return (
    <div className="workbench-shell app-shell-console">
      <SideNav />
      <div className="workspace-shell workspace-shell-console">
        <div className={hideTopStatusBar ? "top-status-shell is-hidden" : "top-status-shell"} aria-hidden={hideTopStatusBar}>
          <TopStatusBar />
        </div>
        <main className="workspace-content workspace-content-console">
          {backendState === "unreachable" ? (
            <div className="engine-gate">
              <strong>백엔드 연결이 필요합니다.</strong>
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
