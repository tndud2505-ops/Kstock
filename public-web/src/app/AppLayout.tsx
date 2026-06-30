import { Link, NavLink, Outlet, useLocation } from "react-router-dom";

const sideNavItems = [
  { to: "/", label: "종목검색", short: "S" },
  { to: "/simulation", label: "추천 검증", short: "Y" },
  { to: "/longterm", label: "산업군", short: "I" },
  { to: "/methodology", label: "이용안내", short: "M" },
];

const footerLinks = [
  {
    title: "서비스",
    items: [
      { to: "/about", label: "소개" },
      { to: "/contact", label: "문의" },
    ],
  },
  {
    title: "정책",
    items: [
      { to: "/privacy", label: "개인정보처리방침" },
      { to: "/terms", label: "이용약관" },
      { to: "/disclaimer", label: "투자 유의사항" },
    ],
  },
];

export function AppLayout() {
  const location = useLocation();
  const isScannerRoute = location.pathname === "/" || location.pathname === "/scanner";

  return (
    <div className="public-shell">
      <a className="skip-link" href="#main-content">
        본문으로 이동
      </a>
      <header className="public-header">
        <div className="brand-block">
          <Link className="brand-mark" to="/" aria-label="K Stock 종목검색">
            <span className="brand-symbol" aria-hidden="true">
              K
            </span>
            <span>Stock</span>
          </Link>
        </div>
        <nav className="public-nav" aria-label="상단 메뉴">
          <NavLink to="/" end>
            종목검색
          </NavLink>
          <NavLink to="/simulation">추천 검증</NavLink>
          <NavLink to="/longterm">산업군</NavLink>
          <NavLink to="/methodology">이용안내</NavLink>
        </nav>
      </header>
      <div className={`public-body${isScannerRoute ? " is-scanner-route" : ""}`}>
        <aside className="public-side-rail" aria-label="빠른 탐색">
          {sideNavItems.map((item) => (
            <NavLink key={item.to} to={item.to} title={item.label}>
              <span aria-hidden="true">{item.short}</span>
              <strong>{item.label}</strong>
            </NavLink>
          ))}
        </aside>
        <main id="main-content" className="public-content">
          <Outlet />
        </main>
      </div>
      <footer className="public-footer">
        <div className="public-footer-brand">
          <strong>K Stock</strong>
        </div>
        <div className="public-footer-links" aria-label="서비스 링크">
          {footerLinks.map((group) => (
            <div key={group.title} className="public-footer-group">
              <span>{group.title}</span>
              <div>
                {group.items.map((item) => (
                  <Link key={item.to} to={item.to}>
                    {item.label}
                  </Link>
                ))}
              </div>
            </div>
          ))}
        </div>
      </footer>
    </div>
  );
}
