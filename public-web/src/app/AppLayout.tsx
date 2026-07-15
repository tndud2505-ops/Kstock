import { Link, NavLink, Outlet, useLocation } from "react-router-dom";

const primaryNavItems = [
  { to: "/", label: "\uC885\uBAA9\uAC80\uC0C9", short: "S" },
  { to: "/simulation", label: "\uC2DC\uBBAC\uB808\uC774\uC158", short: "Y" },
  { to: "/rs", label: "RS", short: "R" },
  { to: "/longterm", label: "\uC0B0\uC5C5\uAD70", short: "I" },
  { to: "/anomaly", label: "\uACF5\uB9E4\uB3C4", short: "A" },
  { to: "/methodology", label: "\uC774\uC6A9\uC548\uB0B4", short: "M" },
];

const footerLinks = [
  {
    title: "\uC815\uBCF4",
    items: [
      { to: "/about", label: "\uC18C\uAC1C" },
      { to: "/contact", label: "\uBB38\uC758" },
    ],
  },
  {
    title: "\uC815\uCC45",
    items: [
      { to: "/privacy", label: "\uAC1C\uC778\uC815\uBCF4" },
      { to: "/terms", label: "\uC57D\uAD00" },
      { to: "/disclaimer", label: "\uC720\uC758" },
    ],
  },
];

export function AppLayout() {
  const location = useLocation();
  const isScannerRoute = location.pathname === "/" || location.pathname === "/scanner";
  const activeNavItems = primaryNavItems;
  const bodyClassName = ["public-body", isScannerRoute ? "is-scanner-route" : ""].filter(Boolean).join(" ");
  const isGuideAliasActive = (to: string) => to === "/methodology" && location.pathname === "/manual";

  return (
    <div className="public-shell">
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <header className="public-header">
        <div className="brand-block">
          <Link className="brand-mark" to="/" aria-label="K Stock">
            <span className="brand-symbol" aria-hidden="true">
              K
            </span>
            <span>Stock</span>
          </Link>
        </div>
        <nav className="public-nav" aria-label="Top menu">
          {activeNavItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/"}
              className={({ isActive }) => (isActive || isGuideAliasActive(item.to) ? "is-active" : undefined)}
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
      </header>
      <div className={bodyClassName}>
        <aside className="public-side-rail" aria-label="Quick navigation">
          {activeNavItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              title={item.label}
              className={({ isActive }) => (isActive || isGuideAliasActive(item.to) ? "is-active" : undefined)}
            >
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
        <div className="public-footer-links" aria-label="Footer links">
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
