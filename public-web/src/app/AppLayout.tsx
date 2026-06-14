import { Link, NavLink, Outlet } from "react-router-dom";

const sideNavItems = [
  { to: "/news", label: "뉴스", short: "N" },
  { to: "/scanner", label: "종목검색", short: "S" },
  { to: "/longterm", label: "산업군", short: "I" },
];

export function AppLayout() {
  return (
    <div className="public-shell">
      <a className="skip-link" href="#main-content">
        본문으로 이동
      </a>
      <header className="public-header">
        <div className="brand-block">
          <Link className="brand-mark" to="/" aria-label="KIWOM 시장탐색 메인">
            <span className="brand-symbol" aria-hidden="true">
              K
            </span>
            <span>KIWOM 시장탐색</span>
          </Link>
        </div>
        <nav className="public-nav" aria-label="상단 메뉴">
          <NavLink to="/" end>
            메인
          </NavLink>
          <NavLink to="/news">뉴스</NavLink>
          <NavLink to="/scanner">종목검색</NavLink>
          <NavLink to="/longterm">산업군</NavLink>
          <NavLink to="/methodology">이용안내</NavLink>
        </nav>
      </header>
      <div className="public-body">
        <aside className="public-side-rail" aria-label="핵심 도구">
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
        <span>KIWOM 시장탐색</span>
        <Link to="/methodology">이용안내</Link>
      </footer>
    </div>
  );
}
