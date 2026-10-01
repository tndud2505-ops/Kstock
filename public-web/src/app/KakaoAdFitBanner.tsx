import { useEffect, useState } from "react";
import { getAdFitDevice } from "./adFitDevice";

const ADFIT_SCRIPT_SRC = "https://t1.kakaocdn.net/kas/static/ba.min.js";
const DESKTOP_MEDIA_QUERY = "(min-width: 1360px)";
const AD_UNIT = {
  id: "DAN-nAlLQwAbcgXEhRnk",
  width: "160",
  height: "600",
} as const;

declare global {
  interface Window {
    kstockAdFitNoAd?: (element: HTMLElement) => void;
  }
}

function isDesktopAdVisible() {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return false;
  return getAdFitDevice() === "desktop" && window.matchMedia(DESKTOP_MEDIA_QUERY).matches;
}

export function useDesktopAdFitVisibility() {
  const [isVisible, setIsVisible] = useState(isDesktopAdVisible);

  useEffect(() => {
    const mediaQuery = window.matchMedia(DESKTOP_MEDIA_QUERY);
    const handleChange = () => setIsVisible(isDesktopAdVisible());
    mediaQuery.addEventListener("change", handleChange);
    return () => mediaQuery.removeEventListener("change", handleChange);
  }, []);

  return isVisible;
}

type KakaoAdFitBannerProps = {
  pageKey: string;
};

export function KakaoAdFitBanner({ pageKey }: KakaoAdFitBannerProps) {
  const [isEmpty, setIsEmpty] = useState(false);

  useEffect(() => {
    setIsEmpty(false);
    const handleNoAd = () => setIsEmpty(true);
    const script = document.createElement("script");
    script.async = true;
    script.type = "text/javascript";
    script.charset = "utf-8";
    script.src = ADFIT_SCRIPT_SRC;
    script.dataset.kstockAdfit = `${pageKey}:desktop`;
    window.kstockAdFitNoAd = handleNoAd;
    document.body.appendChild(script);

    return () => {
      script.remove();
      if (window.kstockAdFitNoAd === handleNoAd) delete window.kstockAdFitNoAd;
    };
  }, [pageKey]);

  return (
    <aside
      className={`public-adfit-banner is-desktop${isEmpty ? " is-empty" : ""}`}
      aria-label="Advertisement"
      aria-hidden={isEmpty || undefined}
    >
      <ins
        key={`${pageKey}:desktop`}
        className="kakao_ad_area"
        style={{ display: "none" }}
        data-ad-unit={AD_UNIT.id}
        data-ad-width={AD_UNIT.width}
        data-ad-height={AD_UNIT.height}
        data-ad-onfail="kstockAdFitNoAd"
      />
    </aside>
  );
}
