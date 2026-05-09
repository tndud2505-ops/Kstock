import { NavLink } from "react-router-dom";
import { useAppStatusStore } from "../../stores/appStatusStore";
import { useSelectedStockStore } from "../../stores/selectedStockStore";

export function SideNav() {
  const { backendReachable, backendState, kiwoomConnected, latestNotice, mode } = useAppStatusStore();
  const { selectedCode, selectedName } = useSelectedStockStore();
  const showSelected = backendReachable && Boolean(selectedCode);
  const selectedHint = backendState === "checking" ? "상태 확인 중" : backendReachable ? "선택 없음" : "백엔드 연결 필요";
  const modeLabel = mode === "real" ? "REAL MODE" : mode === "paper" ? "PAPER MODE" : "READ ONLY";
  const backendLabel =
    backendState === "reachable" ? "API ONLINE" : backendState === "checking" ? "CHECKING API" : "API OFFLINE";
  const sessionLabel = kiwoomConnected ? "KIWOOM LINKED" : backendReachable ? "KIWOOM IDLE" : "WAITING SESSION";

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
        <div className="sidebar-note compact sidebar-note-console">
          <strong>{modeLabel}</strong>
          <p>{sessionLabel}</p>
        </div>
        <div className="sidebar-mini-note sidebar-mini-note-console">
          <strong>{backendLabel}</strong>
          <span>{latestNotice}</span>
        </div>
      </div>
    </aside>
  );
}
