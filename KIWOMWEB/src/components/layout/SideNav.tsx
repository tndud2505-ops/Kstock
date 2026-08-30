import { Link, NavLink, useLocation } from "react-router-dom";
import { useAppStatusStore } from "../../stores/appStatusStore";
import { useSelectedStockStore } from "../../stores/selectedStockStore";

type NavItem = {
  key: string;
  label: string;
  short: string;
  detail: string;
  tone?: "public" | "operator";
  to?: string;
  disabled?: boolean;
};

function joinClassNames(...tokens: Array<string | false | null | undefined>) {
  return tokens.filter(Boolean).join(" ");
}

export function SideNav() {
  const { backendState, kiwoomConnected, mode } = useAppStatusStore();
  const { selectedCode, selectedName } = useSelectedStockStore();
  const location = useLocation();
  const isAutotradeRoute = location.pathname.startsWith("/autotrade");
  const isLongtermRoute = location.pathname.startsWith("/longterm");
  const effectiveBackendReachable = backendState === "reachable";
  const showRailBrand = !isAutotradeRoute;

  const showSelected = effectiveBackendReachable && Boolean(selectedCode);
  const selectedHint = backendState === "checking" ? "대기 중" : effectiveBackendReachable ? "검색에서 선택" : "서버 필요";
  const modeLabel = mode === "real" || mode === "paper" ? "거래 모드" : "읽기 모드";
  const backendLabel = backendState === "reachable" ? "온라인" : backendState === "checking" ? "확인 중" : "오프라인";
  const sessionLabel = kiwoomConnected ? "연결됨" : effectiveBackendReachable ? "로그인 필요" : "사용 불가";

  const primaryNavItems: NavItem[] = [
    {
      key: "scan",
      to: "/scanner",
      label: "종목검색",
      short: "S",
      detail: "후보를 먼저 좁히는 시작 화면",
      tone: "public",
    },
    {
      key: "simulation",
      to: "/simulation",
      label: "시뮬레이션",
      short: "Y",
      detail: "추천 검증과 룰 기반 리플레이",
      tone: "public",
    },
    {
      key: "rs",
      to: "/rs",
      label: "선행·후행",
      short: "R",
      detail: "업종 선행주와 후행 관계 분석",
      tone: "public",
    },
    {
      key: "longterm",
      to: "/longterm",
      label: "산업군",
      short: "I",
      detail: "업종연구 흐름을 먼저 읽는 화면",
      tone: "public",
    },
    {
      key: "anomaly",
      to: "/anomaly",
      label: "공매도",
      short: "A",
      detail: "대차잔고와 공매도 거래 흐름",
      tone: "public",
    },
  ];

  const secondaryNavItems: NavItem[] = [
    showSelected && selectedCode
      ? {
          key: "stock-detail",
          to: `/stocks/${selectedCode}`,
          label: "종목상세",
          short: "D",
          detail: selectedName || selectedCode,
        }
      : {
          key: "stock-detail-disabled",
          label: "종목상세",
          short: "D",
          detail: selectedHint,
          disabled: true,
        },
    {
      key: "autotrade",
      to: "/autotrade",
      label: "자동매매",
      short: "T",
      detail: "계좌, 주문, 실행 제어",
      tone: "operator",
    },
  ];

  const renderNavItem = (item: NavItem) =>
    item.disabled ? (
      <div key={item.key} className="public-side-rail-link disabled" aria-disabled="true" title={item.detail}>
        <span aria-hidden="true">{item.short}</span>
        <strong>{item.label}</strong>
      </div>
    ) : (
      <NavLink
        key={item.key}
        to={item.to || "/"}
        className={({ isActive }) => joinClassNames("public-side-rail-link", isActive && "active")}
        title={item.detail}
      >
        <span aria-hidden="true">{item.short}</span>
        <strong>{item.label}</strong>
      </NavLink>
    );

  return (
    <aside
      className={`public-side-rail public-side-rail-local${isAutotradeRoute ? " is-autotrade-nav" : ""}`}
      aria-label="빠른 이동"
    >
      {showRailBrand ? (
        <Link className="brand-mark brand-mark-rail" to="/scanner" aria-label="K Stock 로컬 홈">
          <span className="brand-symbol" aria-hidden="true">
            K
          </span>
          <strong>Stock</strong>
        </Link>
      ) : null}

      {primaryNavItems.map(renderNavItem)}

      <div className="public-side-rail-divider" aria-hidden="true" />
      {secondaryNavItems.map(renderNavItem)}

      {isAutotradeRoute ? null : (
        <div className="public-side-summary">
          {isLongtermRoute ? (
            <>
              <div className="public-side-summary-head">
                <span>READ</span>
                <strong>산업군</strong>
              </div>
              <p className="public-side-summary-copy">강한 산업군을 먼저 읽고 종목으로 내려가는 흐름을 유지했습니다.</p>
            </>
          ) : (
            <>
              <div className="public-side-summary-head">
                <span>{backendLabel}</span>
                <strong>{modeLabel}</strong>
              </div>
              <p className="public-side-summary-copy">{sessionLabel}</p>
            </>
          )}
        </div>
      )}
    </aside>
  );
}
