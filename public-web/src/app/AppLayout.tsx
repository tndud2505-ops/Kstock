import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, NavLink, Outlet, useLocation, useNavigationType } from "react-router-dom";
import { PublicParameterSettings } from "@shared/components/PublicParameterSettings";
import { PublicInfoHint } from "@shared/components/PublicInfoHint";
import { PublicPageSummaryTarget } from "@shared/components/PublicPageSummary";
import { anomalySettingsProfileFingerprint } from "@shared/utils/anomalySimulationSettings";
import { publicParameterSettingsFromDefaults } from "@shared/utils/publicParameterSettings";
import { KakaoAdFitBanner, useDesktopAdFitVisibility } from "./KakaoAdFitBanner";
import { KakaoAdFitInlineBanner } from "./KakaoAdFitInlineBanner";
import { fetchPublicDataManifest, formatPublicDataDate, latestPublicDataTimestamp, publicDataDateMismatch } from "../api/publicDataMeta";
import { fetchAnomalySummary } from "../api/anomalyApi";
import { fetchLongTermBoard } from "../api/longtermApi";
import { fetchScannerSnapshot, PUBLIC_SCAN_SNAPSHOT_QUERY_KEY } from "../api/signalsApi";
import { loadStaticParameterDefaults } from "../api/staticFallback";
import { formatDateTime } from "@shared/utils/formatters";

const scrollPositionsByLocationKey = new Map<string, number>();
const MAX_SAVED_SCROLL_POSITIONS = 50;
const SCROLL_RESTORE_TIMEOUT_MS = 5_000;

function restoreScrollPositionWhenReady(savedPosition: number) {
  let frame = 0;
  let timeout = 0;
  let pollInterval = 0;
  let observer: ResizeObserver | null = null;
  let stopped = false;

  const stop = () => {
    if (stopped) return;
    stopped = true;
    if (frame) window.cancelAnimationFrame(frame);
    if (timeout) window.clearTimeout(timeout);
    if (pollInterval) window.clearInterval(pollInterval);
    observer?.disconnect();
  };
  const attempt = () => {
    if (stopped) return;
    const maxScrollTop = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
    if (savedPosition <= maxScrollTop + 1) {
      window.scrollTo({ top: savedPosition, left: 0, behavior: "auto" });
      stop();
    }
  };

  frame = window.requestAnimationFrame(attempt);
  if (savedPosition > 0) {
    if (typeof ResizeObserver !== "undefined") {
      observer = new ResizeObserver(attempt);
      observer.observe(document.documentElement);
      if (document.body) observer.observe(document.body);
    }
    pollInterval = window.setInterval(attempt, 100);
    timeout = window.setTimeout(() => {
      window.scrollTo({ top: savedPosition, left: 0, behavior: "auto" });
      stop();
    }, SCROLL_RESTORE_TIMEOUT_MS);
  }
  return stop;
}

const adEligibleRoutes = new Set(["/", "/rs", "/longterm", "/anomaly"]);

function isAdEligibleRoute(pathname: string) {
  return (
    adEligibleRoutes.has(pathname) ||
    /^\/longterm\/[^/]+$/.test(pathname)
  );
}

const primaryNavItems = [
  { to: "/", label: "\uC885\uBAA9\uAC80\uC0C9", short: "S" },
  { to: "/rs", label: "선행·후행", short: "선" },
  { to: "/anomaly", label: "\uACF5\uB9E4\uB3C4", short: "A" },
  { to: "/longterm", label: "\uC0B0\uC5C5\uAD70", short: "I" },
];

const mobilePrimaryNavItems = primaryNavItems.map((item) => ({
  ...item,
  mobileLabel: item.to === "/"
    ? "검색"
    : item.to === "/anomaly"
      ? "공매도"
      : item.to === "/longterm"
          ? "산업"
          : item.label,
}));

const mobileMoreItems = [
  { to: "/about", label: "소개" },
  { to: "/contact", label: "문의" },
  { to: "/disclaimer", label: "유의" },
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
  const mobileMoreRef = useRef<HTMLDivElement>(null);
  const mobileMoreButtonRef = useRef<HTMLButtonElement>(null);
  const [isMobileMoreOpen, setIsMobileMoreOpen] = useState(false);
  const [summaryTarget, setSummaryTarget] = useState<HTMLDivElement | null>(null);
  const isDesktopAdVisible = useDesktopAdFitVisibility();
  const showAd = isAdEligibleRoute(location.pathname);
  const showDesktopAd = showAd && isDesktopAdVisible;
  const parameterDefaultsQuery = useQuery({
    queryKey: ["public", "parameter-defaults"],
    queryFn: loadStaticParameterDefaults,
    staleTime: Infinity,
    retry: false,
  });
  const publicDataManifestQuery = useQuery({
    queryKey: ["public", "data-manifest"],
    queryFn: () => fetchPublicDataManifest(),
    staleTime: Infinity,
    retry: false,
  });
  const parameterDefaults = parameterDefaultsQuery.data ?? null;
  const recentDataAt = latestPublicDataTimestamp(publicDataManifestQuery.data);
  const scannerDateQuery = useQuery({
    queryKey: PUBLIC_SCAN_SNAPSHOT_QUERY_KEY,
    queryFn: fetchScannerSnapshot,
    enabled: location.pathname === "/" || location.pathname === "/rs",
    retry: false,
  });
  const longtermDateQuery = useQuery({
    queryKey: ["public", "longterm", "summary"],
    queryFn: fetchLongTermBoard,
    enabled: location.pathname === "/longterm" || location.pathname.startsWith("/longterm/"),
  });
  const anomalyDateQuery = useQuery({
    queryKey: ["public", "anomaly", "summary"],
    queryFn: fetchAnomalySummary,
    enabled: location.pathname === "/anomaly",
  });
  const dateMismatch = publicDataDateMismatch(publicDataManifestQuery.data, location.pathname, {
    scanner: scannerDateQuery.data?.snapshot?.scanned_at,
    longterm: longtermDateQuery.data?.snapshot_scanned_at,
    anomaly: anomalyDateQuery.data?.snapshot?.as_of_date,
  });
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
    showDesktopAd ? "has-adfit-rail" : "",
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
      return restoreScrollPositionWhenReady(savedPosition);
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

  useEffect(() => {
    setIsMobileMoreOpen(false);
  }, [location.pathname, location.search]);

  useEffect(() => {
    if (!isMobileMoreOpen) return undefined;
    const closeOnOutsidePointer = (event: PointerEvent) => {
      if (!mobileMoreRef.current?.contains(event.target as Node)) setIsMobileMoreOpen(false);
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setIsMobileMoreOpen(false);
        mobileMoreButtonRef.current?.focus();
      }
    };
    document.addEventListener("pointerdown", closeOnOutsidePointer);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOnOutsidePointer);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [isMobileMoreOpen]);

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
          <div className="brand-page-summary" ref={setSummaryTarget} aria-live="polite" />
          {recentDataAt ? (
            <PublicInfoHint label="자료 갱신 시각" focusable={false}
              detail={`공개 자료의 최근 갱신 시각은 ${formatDateTime(recentDataAt)}입니다. 가격 기준일과 다릅니다. 실제 일봉 날짜는 검색 결과의 ‘종목별 일봉’에서 확인하세요. 실시간 시세가 아닙니다.`}>
              <button type="button" className="brand-recent-data" data-public-info-trigger="true"
                aria-label={`자료 갱신 ${formatPublicDataDate(recentDataAt)} 갱신 시각 도움말${dateMismatch ? `. ${dateMismatch.label} ${formatPublicDataDate(dateMismatch.at)}` : ""}`}>
                <span>자료 갱신 {formatPublicDataDate(recentDataAt)} <span aria-hidden="true">ⓘ</span></span>
                {dateMismatch ? <span className="brand-data-mismatch">{dateMismatch.label}{dateMismatch.stale ? " 지연" : ""} {formatPublicDataDate(dateMismatch.at)}</span> : null}
              </button>
            </PublicInfoHint>
          ) : null}
        </div>
        <PublicParameterSettings
          defaults={deployedParameterSettings}
          profileFingerprint={parameterProfileFingerprint}
        />
      </header>
      {showAd && !isDesktopAdVisible ? (
        <KakaoAdFitInlineBanner
          key={`compact:${location.pathname}`}
          pageKey={location.pathname}
        />
      ) : null}
      <div className="public-mobile-nav-shell" ref={mobileMoreRef}>
        <nav className="public-mobile-nav" aria-label="주요 메뉴">
          {mobilePrimaryNavItems.map((item) => {
            const isMappedActive = item.to === "/" && /^\/stocks\/[0-9]{6}$/.test(location.pathname);
            const isRouteActive = item.to === "/"
              ? location.pathname === "/"
              : location.pathname === item.to || location.pathname.startsWith(`${item.to}/`);
            const isMobileActive = isRouteActive || isMappedActive;
            return (
            <Link
              key={item.to}
              to={item.to}
              aria-label={item.label}
              aria-current={isMobileActive ? "page" : undefined}
              className={isMobileActive ? "is-active" : undefined}
            >
              <span aria-hidden="true">{item.short}</span>
              <strong>{item.mobileLabel}</strong>
            </Link>
          )})}
          <button
            ref={mobileMoreButtonRef}
            type="button"
            className={mobileMoreItems.some((item) => item.to === location.pathname) ? "is-active" : undefined}
            aria-label="더보기"
            aria-current={mobileMoreItems.some((item) => item.to === location.pathname) ? "page" : undefined}
            aria-expanded={isMobileMoreOpen}
            aria-controls="public-mobile-more-menu"
            onClick={() => setIsMobileMoreOpen((current) => !current)}
          >
            <span aria-hidden="true">•••</span>
            <strong>더보기</strong>
          </button>
        </nav>
        {isMobileMoreOpen ? (
          <nav id="public-mobile-more-menu" className="public-mobile-more-menu" aria-label="추가 메뉴">
            {mobileMoreItems.map((item) => (
              <NavLink key={item.to} to={item.to} onClick={() => setIsMobileMoreOpen(false)}>
                {item.label}
              </NavLink>
            ))}
          </nav>
        ) : null}
      </div>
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
          <PublicPageSummaryTarget.Provider value={summaryTarget}>
            <Outlet />
          </PublicPageSummaryTarget.Provider>
        </main>
        {showDesktopAd ? (
          <KakaoAdFitBanner key={`desktop:${location.pathname}`} pageKey={location.pathname} />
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
