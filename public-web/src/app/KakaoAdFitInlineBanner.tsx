import { useEffect, useId, useState } from "react";
import { getAdFitDevice, HORIZONTAL_AD_UNITS, DESKTOP_RAIL_AD_UNIT } from "./adFitDevice";

const canFitAd = (width: number) => typeof document !== "undefined" && document.documentElement.clientWidth >= width;

const desktopRailQuery = "(min-width: 1024px)";

export function useDesktopAdFitVisibility() {
  const visible = () => typeof window !== "undefined" && getAdFitDevice() === "desktop" && window.matchMedia(desktopRailQuery).matches;
  const [showRail, setShowRail] = useState(visible);
  useEffect(() => {
    const query = window.matchMedia(desktopRailQuery);
    const update = () => setShowRail(visible());
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);
  return showRail;
}

export function KakaoAdFitInlineBanner({ pageKey, className = "", placement = "inline" }: {
  pageKey: string;
  className?: string;
  placement?: "inline" | "rail";
}) {
  const [device] = useState(getAdFitDevice);
  const unit = placement === "rail" ? DESKTOP_RAIL_AD_UNIT : HORIZONTAL_AD_UNITS[device];
  const [fits, setFits] = useState(() => canFitAd(unit.width));
  const [isEmpty, setIsEmpty] = useState(false);
  const id = useId();
  const callbackName = `kstockInlineNoAd${id.replace(/[^a-zA-Z0-9]/g, "")}`;
  const unitId = unit.id;

  useEffect(() => {
    // Count usable width, including classic scrollbar space, without scaling the creative.
    const update = () => setFits(canFitAd(unit.width));
    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", update);
      return () => window.removeEventListener("resize", update);
    }
    const observer = new ResizeObserver(update);
    observer.observe(document.documentElement);
    return () => observer.disconnect();
  }, [unit.width]);

  useEffect(() => {
    if (!fits || !unitId) return;
    setIsEmpty(false);
    const callbacks = window as unknown as Record<string, unknown>;
    const handleNoAd = () => setIsEmpty(true);
    callbacks[callbackName] = handleNoAd;
    const script = document.createElement("script");
    script.async = true;
    script.charset = "utf-8";
    script.src = "https://t1.kakaocdn.net/kas/static/ba.min.js";
    script.dataset.kstockInlineAdfit = pageKey;
    document.body.appendChild(script);
    return () => {
      script.remove();
      if (callbacks[callbackName] === handleNoAd) delete callbacks[callbackName];
    };
  }, [pageKey, fits, unitId, callbackName]);

  if (!fits || !unitId) return null;
  return (
    <aside
      className={`public-chart-ad-container ${placement === "rail" ? "public-adfit-banner" : "public-list-ad-container"} is-${device} ${className}${isEmpty ? " is-empty" : ""}`}
      data-ad-device={device}
      aria-label="스폰서 광고"
      aria-hidden={isEmpty || undefined}
    >
      {!isEmpty ? <span className="public-chart-ad-badge">AD</span> : null}
      <div className="public-chart-ad-frame" style={{ width: unit.width, height: unit.height, flexBasis: unit.width }}>
        <ins
          key={`${pageKey}:${unitId}`}
          className="kakao_ad_area"
          style={{ display: "none" }}
          data-ad-unit={unitId}
          data-ad-width={unit.width}
          data-ad-height={unit.height}
          data-ad-onfail={callbackName}
        />
      </div>
    </aside>
  );
}
