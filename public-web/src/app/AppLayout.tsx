import { NavLink, Outlet } from "react-router-dom";

export function AppLayout() {
  return (
    <div className="public-shell">
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <header className="public-header">
        <div className="brand-block">
          <p className="eyebrow">KIWOM Signals</p>
          <h1>Recommendation Search and Long-term Analyzer</h1>
          <p className="header-copy">Use the free public preview to inspect ranked symbols, then unlock deeper board depth, filters, and research context with Pro.</p>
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
