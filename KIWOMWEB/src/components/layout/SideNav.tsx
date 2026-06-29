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
  const selectedHint =
    backendState === "checking" ? "대기" : effectiveBackendReachable ? "검색에서 선택" : "서버 필요";
  const modeLabel = mode === "real" || mode === "paper" ? "거래" : "읽기";
  const backendLabel =
    backendState === "reachable" ? "온라인" : backendState === "checking" ? "확인 중" : "오프라인";
  const sessionLabel = kiwoomConnected ? "연결됨" : effectiveBackendReachable ? "로그인 필요" : "사용 불가";

  const navItems: NavItem[] = [
    {
      key: "scan",
      to: "/scanner",
      label: "종목검색",
      short: "S",
      detail: "공개 웹과 같은 스캔",
      tone: "public",
    },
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
      key: "longterm",
      to: "/longterm",
      label: "산업군",
      short: "I",
      detail: "공개 웹과 같은 읽기",
      tone: "public",
    },
    {
      key: "autotrade",
      to: "/autotrade",
      label: "자동매매",
      short: "A",
      detail: "계좌, 주문, 실행 제어",
      tone: "operator",
    },
  ];

  return (
    <aside className={`public-side-rail public-side-rail-local${isAutotradeRoute ? " is-autotrade-nav" : ""}`} aria-label="핵심 도구">
      {showRailBrand ? (
        <Link className="brand-mark brand-mark-rail" to="/scanner" aria-label="K Stock 로컬 운영">
          <span className="brand-symbol" aria-hidden="true">
            K
          </span>
          <strong>Stock</strong>
        </Link>
      ) : null}

      {navItems.map((item) =>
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
        ),
      )}

      {isAutotradeRoute ? null : (
        <div className="public-side-summary">
          {isLongtermRoute ? (
          <>
            <div className="public-side-summary-head">
              <span>READ</span>
              <strong>산업군</strong>
            </div>
            <p className="public-side-summary-copy">공개 웹과 같은 읽기 리듬을 유지합니다.</p>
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
