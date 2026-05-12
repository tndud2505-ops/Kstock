import { NavLink } from "react-router-dom";
import { useAppStatusStore } from "../../stores/appStatusStore";
import { useSelectedStockStore } from "../../stores/selectedStockStore";

export function SideNav() {
  const { backendReachable, backendState, kiwoomConnected, mode } = useAppStatusStore();
  const { selectedCode, selectedName } = useSelectedStockStore();

  const showSelected = backendReachable && Boolean(selectedCode);
  const selectedHint =
    backendState === "checking" ? "상태 확인 중" : backendReachable ? "선택 없음" : "백엔드 연결 필요";
  const modeLabel = mode === "real" ? "실거래" : mode === "paper" ? "모의" : "조회";
  const backendLabel = backendState === "reachable" ? "API 정상" : backendState === "checking" ? "API 확인 중" : "API 오프라인";
  const sessionLabel = kiwoomConnected ? "키움 연결됨" : backendReachable ? "로그인 대기" : "세션 대기";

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
        <div className="sidebar-mini-note sidebar-mini-note-console">
          <strong>{backendLabel}</strong>
          <span>{modeLabel} 모드 · {sessionLabel}</span>
        </div>
      </div>
    </aside>
  );
}
