import type { PropsWithChildren } from "react";
import { useEffect } from "react";
import { Outlet } from "react-router-dom";
import { SideNav } from "../components/layout/SideNav";
import { TopStatusBar } from "../components/layout/TopStatusBar";
import { useAppStatusStore } from "../stores/appStatusStore";
import { useSelectedStockStore } from "../stores/selectedStockStore";

export function AppLayout({ children }: PropsWithChildren) {
  const { backendReachable, backendState } = useAppStatusStore();
  const { clearSelectedStock } = useSelectedStockStore();

  useEffect(() => {
    if (backendState === "unreachable") {
      clearSelectedStock();
    }
  }, [backendState, clearSelectedStock]);

  return (
    <div className="workbench-shell app-shell-console">
      <SideNav />
      <div className="workspace-shell workspace-shell-console">
        <TopStatusBar />
        <main className="workspace-content workspace-content-console">
          {backendState === "unreachable" ? (
            <div className="engine-gate">
              <strong>백엔드 연결이 필요합니다.</strong>
              <p>현재 응답이 모두 실패해 이전 화면을 정상 상태처럼 보여주지 않습니다.</p>
            </div>
          ) : backendReachable || backendState === "checking" ? (
            children ?? <Outlet />
          ) : null}
        </main>
      </div>
    </div>
  );
}
