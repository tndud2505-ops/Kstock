import type { PropsWithChildren } from "react";
import { useEffect } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { SideNav } from "../components/layout/SideNav";
import { TopStatusBar } from "../components/layout/TopStatusBar";
import { useAppStatusStore } from "../stores/appStatusStore";
import { useSelectedStockStore } from "../stores/selectedStockStore";

export function AppLayout({ children }: PropsWithChildren) {
  const { backendReachable, backendState, mode, kiwoomConnected } = useAppStatusStore();
  const { clearSelectedStock } = useSelectedStockStore();
  const location = useLocation();
  const isAutotradeRoute = location.pathname.startsWith("/autotrade");
  const isLongtermRoute = location.pathname.startsWith("/longterm");
  const isAnomalyRoute = location.pathname.startsWith("/anomaly");
  const isSimulationRoute = location.pathname.startsWith("/simulation");
  const isPublicSafeRoute =
    location.pathname.startsWith("/scanner") ||
    isAnomalyRoute ||
    isSimulationRoute ||
    location.pathname.startsWith("/rs") ||
    location.pathname.startsWith("/stocks") ||
    isLongtermRoute;
  const isOperatorOnlyRoute = isAutotradeRoute;
  const hideTopStatus = isAutotradeRoute || isLongtermRoute;
  const showWorkspaceRouteBand = isOperatorOnlyRoute;
  const backendLabel =
    backendState === "reachable" ? "online" : backendState === "checking" ? "checking" : "offline";
  const sessionLabel = kiwoomConnected ? "connected" : backendReachable ? "login required" : "unavailable";
  const modeLabel = mode === "real" || mode === "paper" ? mode : "read-only";
  const surfaceLabel = isOperatorOnlyRoute ? "operator" : "public-safe";

  useEffect(() => {
    if (backendState === "unreachable") {
      clearSelectedStock();
    }
  }, [backendState, clearSelectedStock]);

  return (
    <div
      className={`public-shell public-shell-local${isAutotradeRoute ? " is-autotrade-layout" : ""}${
        isPublicSafeRoute ? " is-public-safe-route" : ""
      }${isOperatorOnlyRoute ? " is-operator-route" : ""}`}
    >
      <a className="skip-link" href="#main-content">
        본문으로 이동
      </a>
      <header className="public-header public-header-local">
        <div className="brand-block">
          <Link className="brand-mark brand-mark-header" to="/scanner" aria-label="K Stock 로컬 홈">
            <span className="brand-symbol" aria-hidden="true">
              K
            </span>
            <span>Stock</span>
          </Link>
        </div>
        <nav className="public-nav public-nav-local" aria-label="상단 메뉴">
          <NavLink to="/scanner">종목검색</NavLink>
          <NavLink to="/simulation">시뮬레이션</NavLink>
          <NavLink to="/rs">선후행주</NavLink>
          <NavLink to="/longterm">산업군</NavLink>
          <NavLink to="/anomaly">공매도</NavLink>
          <NavLink to="/autotrade">자동매매</NavLink>
        </nav>
      </header>

      <div className={`public-body public-body-local${isAutotradeRoute ? " is-autotrade-route" : ""}`}>
        <SideNav />
        <main id="main-content" className="public-content public-content-local">
          {!hideTopStatus ? (
            <div className="top-status-shell">
              <TopStatusBar />
            </div>
          ) : null}
          {showWorkspaceRouteBand ? (
            <div
              className={`workspace-route-band${isPublicSafeRoute ? " is-public-safe" : ""}${
                isOperatorOnlyRoute ? " is-operator" : ""
              }`}
            >
              <strong>{isOperatorOnlyRoute ? "공개 웹 쉘 기반 · 자동매매 전용 화면" : "공개 웹 쉘 기반 · 읽기 화면"}</strong>
              <span>
                {isOperatorOnlyRoute
                  ? "공개 웹 쉘과 같은 바깥 구조를 쓰되 계좌, 주문, Gateway 상태와 실행 제어는 이 화면에만 둡니다."
                  : "종목검색, 시뮬레이션, 선후행주, 산업군, 공매도는 공개 웹과 같은 읽기 흐름을 따릅니다."}
              </span>
            </div>
          ) : null}
          {backendState === "unreachable" ? (
            <div className="engine-gate">
              <strong>서버 연결이 필요합니다.</strong>
              <p>현재 앱이 서버와 연결되지 않아 화면 상태가 정확하지 않을 수 있습니다. 서버 상태를 먼저 확인해 주세요.</p>
            </div>
          ) : backendReachable || backendState === "checking" ? (
            children ?? <Outlet />
          ) : null}
        </main>
      </div>

      <footer className="public-footer public-footer-local">
        <div className="public-footer-brand">
          {isAutotradeRoute ? null : <span className="public-footer-kicker">local</span>}
          <strong>K Stock</strong>
        </div>
        <div className="public-footer-links" aria-label="로컬 상태">
          <div className="public-footer-group">
            <span>surface</span>
            <div>
              <span>{surfaceLabel}</span>
            </div>
          </div>
          <div className="public-footer-group">
            <span>backend</span>
            <div>
              <span>{backendLabel}</span>
              <span>{sessionLabel}</span>
            </div>
          </div>
          <div className="public-footer-group">
            <span>mode</span>
            <div>
              <span>{modeLabel}</span>
            </div>
          </div>
        </div>
      </footer>
    </div>
  );
}
