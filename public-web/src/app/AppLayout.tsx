import { NavLink, Outlet } from "react-router-dom";

const QUICK_RAIL_LINKS = [
  { to: "/", label: "뉴스피드", icon: "N", end: true },
  { to: "/scanner", label: "종목검색", icon: "S" },
  { to: "/longterm", label: "산업군", icon: "I" },
];

export function AppLayout() {
  return (
    <div className="public-shell">
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <aside className="public-quick-rail" aria-label="Public quick navigation">
        {QUICK_RAIL_LINKS.map((link) => (
          <NavLink aria-label={link.label} end={link.end} key={link.to} title={link.label} to={link.to}>
            <span aria-hidden="true">{link.icon}</span>
          </NavLink>
        ))}
      </aside>
      <header className="public-header">
        <div className="brand-block">
          <p className="eyebrow">KIWOM 시장탐색</p>
          <h1>시장 뉴스와 종목 탐색</h1>
          <p className="header-copy">뉴스, 종목 검색, 산업군 흐름을 한 곳에서 빠르게 훑는 시장 탐색 홈입니다.</p>
        </div>
        <div className="header-actions">
          <nav className="public-nav" aria-label="Primary">
            <NavLink to="/" end>
              뉴스
            </NavLink>
            <NavLink to="/scanner">종목검색</NavLink>
            <NavLink to="/longterm">산업군</NavLink>
          </nav>
          <NavLink className="nav-cta" to="/methodology">
            사용법
          </NavLink>
        </div>
      </header>
      <main id="main-content" className="public-content">
        <Outlet />
      </main>
      <footer className="public-footer">
        <div>
          <span>뉴스에서 관심 테마를 보고 종목과 산업군 흐름으로 이어서 확인하세요.</span>
          <span>데이터는 지연되거나 갱신 간격이 있을 수 있습니다.</span>
        </div>
        <nav className="footer-links" aria-label="Footer">
          <NavLink to="/about">About</NavLink>
          <NavLink to="/methodology">사용법</NavLink>
          <NavLink to="/contact">Contact</NavLink>
          <NavLink to="/privacy">Privacy</NavLink>
          <NavLink to="/terms">Terms</NavLink>
          <NavLink to="/disclaimer">유의사항</NavLink>
        </nav>
      </footer>
    </div>
  );
}
