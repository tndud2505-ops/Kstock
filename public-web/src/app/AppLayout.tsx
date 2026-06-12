import { NavLink, Outlet } from "react-router-dom";

const QUICK_RAIL_LINKS = [
  { to: "/", label: "Home", icon: "HM", end: true },
  { to: "/scanner", label: "Scanner", icon: "SC" },
  { to: "/longterm", label: "Long-term", icon: "LT" },
  { to: "/insights", label: "Insights", icon: "IN" },
  { to: "/methodology", label: "Methodology", icon: "MT" },
  { to: "/pricing", label: "Pricing", icon: "PR" },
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
          <p className="eyebrow">Read-only public preview</p>
          <h1>KIWOM Signals</h1>
          <p className="header-copy">Scanner, long-term research, and stock detail in one public review workspace.</p>
        </div>
        <div className="header-actions">
          <nav className="public-nav" aria-label="Primary">
            <NavLink to="/" end>
              Home
            </NavLink>
            <NavLink to="/scanner">Scanner</NavLink>
            <NavLink to="/longterm">Long-term</NavLink>
            <NavLink to="/insights">Insights</NavLink>
            <NavLink to="/methodology">Methodology</NavLink>
            <NavLink to="/pricing">Pricing</NavLink>
          </nav>
          <NavLink className="nav-cta" to="/pricing">
            Upgrade
          </NavLink>
        </div>
      </header>
      <main id="main-content" className="public-content">
        <Outlet />
      </main>
      <footer className="public-footer">
        <div>
          <span>Free preview on the public web. Pro unlocks deeper scanner and long-term coverage.</span>
          <span>Read-only boundary only. No account, order, or broker-session controls.</span>
        </div>
        <nav className="footer-links" aria-label="Footer">
          <NavLink to="/about">About</NavLink>
          <NavLink to="/contact">Contact</NavLink>
          <NavLink to="/privacy">Privacy</NavLink>
          <NavLink to="/terms">Terms</NavLink>
          <NavLink to="/disclaimer">Disclaimer</NavLink>
        </nav>
      </footer>
    </div>
  );
}
