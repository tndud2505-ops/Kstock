import { NavLink, Outlet } from "react-router-dom";

export function AppLayout() {
  return (
    <div className="public-shell">
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <header className="public-header">
        <div className="brand-block">
          <p className="eyebrow">KIWOM Public</p>
          <h1>Read-only market research</h1>
          <p className="header-copy">Public scanner, long-term review board, and chart snapshots without account or execution controls.</p>
        </div>
        <nav className="public-nav" aria-label="Primary">
          <NavLink to="/scanner">Scanner</NavLink>
          <NavLink to="/longterm">Long-term</NavLink>
        </nav>
      </header>
      <main id="main-content" className="public-content">
        <Outlet />
      </main>
      <footer className="public-footer">
        <span>Read-only public boundary</span>
        <span>No account, order, or autotrade controls</span>
      </footer>
    </div>
  );
}
