import { useLayoutEffect, useMemo, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, NavLink, Outlet, useLocation, useNavigationType } from "react-router-dom";
import { PublicParameterSettings } from "@shared/components/PublicParameterSettings";
import { anomalySettingsProfileFingerprint } from "@shared/utils/anomalySimulationSettings";
import { publicParameterSettingsFromDefaults } from "@shared/utils/publicParameterSettings";
import { KakaoAdFitBanner, useAdFitVariant } from "./KakaoAdFitBanner";
import { fetchPublicDataManifest, latestPublicDataTimestamp } from "../api/publicDataMeta";
import { loadStaticParameterDefaults } from "../api/staticFallback";
import { formatDateOnly, formatDateTime } from "@shared/utils/formatters";

const scrollPositionsByLocationKey = new Map<string, number>();
const MAX_SAVED_SCROLL_POSITIONS = 50;

const adEligibleRoutes = new Set(["/", "/simulation", "/rs", "/longterm", "/anomaly", "/methodology"]);

function isAdEligibleRoute(pathname: string) {
  return (
    adEligibleRoutes.has(pathname) ||
    /^\/longterm\/[^/]+$/.test(pathname) ||
    /^\/stocks\/[0-9]{6}$/.test(pathname)
  );
}

const primaryNavItems = [
  { to: "/", label: "\uC885\uBAA9\uAC80\uC0C9", short: "S" },
  { to: "/rs", label: "RS", short: "R" },
  { to: "/anomaly", label: "\uACF5\uB9E4\uB3C4", short: "A" },
  { to: "/simulation", label: "\uC2DC\uBBAC\uB808\uC774\uC158", short: "Y" },
  { to: "/longterm", label: "\uC0B0\uC5C5\uAD70", short: "I" },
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
  const navigationType = useNavigationType();
  const previousLocationRef = useRef(location);
  const adVariant = useAdFitVariant();
  const showAd = isAdEligibleRoute(location.pathname);
  const parameterDefaultsQuery = useQuery({
    queryKey: ["public", "parameter-defaults"],
    queryFn: loadStaticParameterDefaults,
    staleTime: Infinity,
    retry: false,
  });
  const publicDataManifestQuery = useQuery({
    queryKey: ["public", "data-manifest"],
    queryFn: fetchPublicDataManifest,
    staleTime: Infinity,
    retry: false,
  });
  const parameterDefaults = parameterDefaultsQuery.data ?? null;
  const recentDataAt = latestPublicDataTimestamp(publicDataManifestQuery.data);
  const deployedParameterSettings = useMemo(
    () => publicParameterSettingsFromDefaults(parameterDefaults),
    [parameterDefaults],
  );
  const parameterProfileFingerprint = anomalySettingsProfileFingerprint(
    parameterDefaults?.selection.effective_profile_id ?? parameterDefaults?.profile_id,
    parameterDefaults?.config_fingerprint,
  );
  const isScannerRoute = location.pathname === "/";
  const activeNavItems = primaryNavItems;
  const bodyClassName = [
    "public-body",
    isScannerRoute ? "is-scanner-route" : "",
    showAd && adVariant === "desktop" ? "has-adfit-rail" : "",
  ]
    .filter(Boolean)
    .join(" ");

  useLayoutEffect(() => {
    const previousLocation = previousLocationRef.current;
    if (previousLocation.key === location.key) return;

    scrollPositionsByLocationKey.set(previousLocation.key, window.scrollY);
    if (scrollPositionsByLocationKey.size > MAX_SAVED_SCROLL_POSITIONS) {
      const oldestKey = scrollPositionsByLocationKey.keys().next().value;
      if (oldestKey) scrollPositionsByLocationKey.delete(oldestKey);
    }

    const pathnameChanged = previousLocation.pathname !== location.pathname;
    previousLocationRef.current = location;
    if (navigationType === "POP") {
      const savedPosition = scrollPositionsByLocationKey.get(location.key) ?? 0;
      const frame = window.requestAnimationFrame(() => window.scrollTo({ top: savedPosition, left: 0, behavior: "auto" }));
      return () => window.cancelAnimationFrame(frame);
    }
    if (pathnameChanged) window.scrollTo({ top: 0, left: 0, behavior: "auto" });
  }, [location, navigationType]);

  useLayoutEffect(() => {
    const previousScrollRestoration = window.history.scrollRestoration;
    window.history.scrollRestoration = "manual";
    return () => {
      window.history.scrollRestoration = previousScrollRestoration;
    };
  }, []);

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
          {recentDataAt ? (
            <span
              className="brand-recent-data"
              title={`최신 공개 데이터 기준 ${formatDateTime(recentDataAt)}`}
            >
              최근 데이터 {formatDateOnly(recentDataAt)}
            </span>
          ) : null}
        </div>
        <PublicParameterSettings
          defaults={deployedParameterSettings}
          profileFingerprint={parameterProfileFingerprint}
        />
      </header>
      {showAd && adVariant === "mobile" ? (
        <KakaoAdFitBanner key={`mobile:${location.pathname}`} pageKey={location.pathname} variant="mobile" />
      ) : null}
      <div className={bodyClassName}>
        <aside className="public-side-rail" aria-label="Quick navigation">
          {activeNavItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              title={item.label}
              className={({ isActive }) => (isActive ? "is-active" : undefined)}
            >
              <span aria-hidden="true">{item.short}</span>
              <strong>{item.label}</strong>
            </NavLink>
          ))}
        </aside>
        <main id="main-content" className="public-content">
          <Outlet />
        </main>
        {showAd && adVariant === "desktop" ? (
          <KakaoAdFitBanner key={`desktop:${location.pathname}`} pageKey={location.pathname} variant="desktop" />
        ) : null}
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
