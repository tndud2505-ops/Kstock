import { Component, Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState, type MouseEvent, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, NavLink, Outlet, useLocation, useNavigationType } from "react-router-dom";
import { PublicParameterSettings } from "@shared/components/PublicParameterSettings";
import { PublicInfoHint } from "@shared/components/PublicInfoHint";
import { PublicPageSummaryTarget } from "@shared/components/PublicPageSummary";
import { anomalySettingsProfileFingerprint } from "@shared/utils/anomalySimulationSettings";
import { publicParameterSettingsFromDefaults } from "@shared/utils/publicParameterSettings";
import { HouseAdBanner, useDesktopHouseRail } from "./HouseAdBanner";
import { SignatureMascot } from "./SignatureMascot";
import { fetchPublicDataManifest, formatPublicDataDate, formatPublicDataDateTime, latestPublicDataTimestamp, publicDataDateMismatch } from "../api/publicDataMeta";
import { fetchAnomalySummary } from "../api/anomalyApi";
import { fetchLongTermBoard } from "../api/longtermApi";
import { fetchScannerSnapshot, PUBLIC_SCAN_SNAPSHOT_QUERY_KEY } from "../api/signalsApi";
import { loadStaticParameterDefaults } from "../api/staticFallback";
import { isInternalPath, listLocationLabel, readListLocation, rememberListLocation } from "./listReturnLocation";
import { WatchlistLink } from "../features/savedResearch/WatchlistLink";

const scrollPositionsByLocationKey = new Map<string, number>();
const MAX_SAVED_SCROLL_POSITIONS = 50;
const SCROLL_RESTORE_TIMEOUT_MS = 5_000;

class RouteErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    if (this.state.failed) return <div className="public-route-loading" role="alert">
      <Link to="/">종목검색으로 돌아가기</Link>
      <p>화면을 불러오지 못했습니다.</p>
      <button type="button" onClick={() => window.location.reload()}>다시 불러오기</button>
    </div>;
    return this.props.children;
  }
}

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
  { to: "/changelog", label: "패치 내역" },
  { to: "/about", label: "소개" },
  { to: "/contact", label: "문의" },
  { to: "/support", label: "후원" },
  { to: "/disclaimer", label: "투자 유의사항" },
  { to: "/privacy", label: "개인정보 처리방침" },
  { to: "/terms", label: "이용약관" },
];

const footerLinks = [
  {
    title: "\uC815\uBCF4",
    items: [
      { to: "/changelog", label: "패치 내역" },
      { to: "/about", label: "\uC18C\uAC1C" },
      { to: "/contact", label: "\uBB38\uC758" },
      { to: "/support", label: "후원" },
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

function MobileNavIcon({ route }: { route: string }) {
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {route === "/" ? <><circle cx="10.5" cy="10.5" r="6.5" /><path d="m16 16 5 5" /></> : route === "/rs" ? <path d="m3 17 6-8 6 4 6-9" /> : route === "/anomaly" ? <path d="M5 20V11M12 20V4M19 20V8" /> : route === "/longterm" ? <><rect x="3" y="3" width="6" height="6" rx="1" /><rect x="15" y="3" width="6" height="6" rx="1" /><rect x="3" y="15" width="6" height="6" rx="1" /><rect x="15" y="15" width="6" height="6" rx="1" /></> : <><circle cx="4" cy="12" r="1" /><circle cx="12" cy="12" r="1" /><circle cx="20" cy="12" r="1" /></>}
  </svg>;
}

function rememberStockLinkOrigin(event: MouseEvent<HTMLElement>) {
  const link = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>("a[href]") : null;
  if (!link || link.origin !== window.location.origin || !link.pathname.startsWith("/stocks/")) return;
  // The list can replace the browser query without notifying React Router.
  rememberListLocation(window.location.pathname, window.location.search);
}

export function AppLayout() {
  const location = useLocation();
  const navigationType = useNavigationType();
  const detailCode = location.pathname.match(/^\/stocks\/([0-9]{6})$/)?.[1];
  const routeFrom = location.state?.from;
  const chartReturnTo = detailCode
    ? (isInternalPath(routeFrom) ? routeFrom : readListLocation() || `/${location.search}`)
    : "/";
  const chartReturnLabel = listLocationLabel(chartReturnTo) || "종목검색";
  const previousLocationRef = useRef(location);
  const mobileMoreRef = useRef<HTMLDivElement>(null);
  const mobileMoreButtonRef = useRef<HTMLButtonElement>(null);
  const [isMobileMoreOpen, setIsMobileMoreOpen] = useState(false);
  const [summaryTarget, setSummaryTarget] = useState<HTMLDivElement | null>(null);
  const showAd = isAdEligibleRoute(location.pathname);
  const desktopAdVisible = useDesktopHouseRail();
  const showDesktopAd = showAd && desktopAdVisible;
  const parameterDefaultsQuery = useQuery({
    queryKey: ["public", "parameter-defaults"],
    queryFn: loadStaticParameterDefaults,
    staleTime: Infinity,
    retry: false,
  });
  const publicDataManifestQuery = useQuery({
    queryKey: ["public", "data-manifest"],
    queryFn: ({ signal }) => fetchPublicDataManifest(signal),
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
  const mobilePageTitle = location.pathname === "/" ? "종목검색" : location.pathname === "/rs" ? "선행·후행" : location.pathname === "/anomaly" ? "공매도" : location.pathname === "/longterm" ? "산업" : "";
  const bodyClassName = [
    "public-body",
    showDesktopAd ? "has-house-rail" : "",
    isScannerRoute ? "is-scanner-route" : "",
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
    rememberListLocation(location.pathname, location.search);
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
    <div className={`public-shell${/^\/stocks\/[0-9]{6}$/.test(location.pathname) ? " is-stock-chart-route" : ""}`}>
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
          <p className="brand-service-stop" role="status">서버 비용에 비해 돈이 되지 않아서 서비스를 중지합니다</p>
          {mobilePageTitle ? <h1 className="public-mobile-page-heading">{mobilePageTitle}</h1> : null}
          <div className="brand-page-summary" ref={setSummaryTarget} aria-live="polite" />
          {recentDataAt && !isScannerRoute ? (
            <PublicInfoHint label="자료 갱신 시각" focusable={false}
              detail={`공개 자료의 최근 갱신 시각은 ${formatPublicDataDateTime(recentDataAt)} (한국시간)입니다. 가격 기준일과 다릅니다. 실제 일봉 날짜는 검색 결과의 ‘종목별 일봉’에서 확인하세요. 실시간 시세가 아닙니다.`}>
              <button type="button" className="brand-recent-data" data-public-info-trigger="true"
                aria-label={`자료 갱신 ${formatPublicDataDate(recentDataAt)} 갱신 시각 도움말${dateMismatch ? `. ${dateMismatch.label} ${formatPublicDataDate(dateMismatch.at)}` : ""}`}>
                <span><span className="brand-date-prefix">자료 갱신 </span>{formatPublicDataDate(recentDataAt)} <span aria-hidden="true">ⓘ</span></span>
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
      {showAd && !showDesktopAd ? (
        <HouseAdBanner key={`top:${location.pathname}`} slot="top" />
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
              <MobileNavIcon route={item.to} />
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
            <MobileNavIcon route="more" />
            <strong>더보기</strong>
          </button>
        </nav>
        {isMobileMoreOpen ? (
          <nav id="public-mobile-more-menu" className="public-mobile-more-menu" aria-label="추가 메뉴">
            <PublicParameterSettings defaults={deployedParameterSettings} profileFingerprint={parameterProfileFingerprint} />
            <WatchlistLink onOpened={() => setIsMobileMoreOpen(false)}>관심종목 ↗</WatchlistLink>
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
          <WatchlistLink />
        </aside>
        <main id="main-content" className="public-content" onClickCapture={rememberStockLinkOrigin}>
          <PublicPageSummaryTarget.Provider value={summaryTarget}>
            <RouteErrorBoundary key={location.pathname}>
            <Suspense fallback={<div className="public-route-loading" role="status" aria-live="polite">
              {detailCode ? <div className="public-loading-chart-heading">
                <Link to={chartReturnTo} replace aria-label={`${chartReturnLabel}(으)로 돌아가기`}>←</Link>
                <strong>{detailCode}</strong>
              </div> : null}
              <span>화면 불러오는 중…</span>
              <div className="public-loading-rows" aria-hidden="true" />
            </div>}>
              <Outlet />
            </Suspense>
            </RouteErrorBoundary>
          </PublicPageSummaryTarget.Provider>
          {showAd ? <HouseAdBanner key={`wide:${location.pathname}`} slot="wide" /> : null}
        </main>
        {showDesktopAd ? (
          <HouseAdBanner key={`rail:${location.pathname}`} slot="rail" />
        ) : null}
      </div>
      <footer className="public-footer">
        <div className="public-footer-brand">
          <div className="public-footer-brand-row">
            <SignatureMascot pose="footer" size={26} />
            <strong>K Stock</strong>
          </div>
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
