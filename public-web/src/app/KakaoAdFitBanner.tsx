import { useEffect, useState } from "react";

const ADFIT_SCRIPT_SRC = "https://t1.kakaocdn.net/kas/static/ba.min.js";
const DESKTOP_MEDIA_QUERY = "(min-width: 1100px)";

const AD_UNITS = {
  desktop: {
    id: "DAN-NuCEQmwakaAKHv6p",
    width: "160",
    height: "600",
  },
  mobile: {
    id: "DAN-BSqyibr7MQgFxk0p",
    width: "320",
    height: "50",
  },
} as const;

type AdVariant = keyof typeof AD_UNITS;

declare global {
  interface Window {
    kstockAdFitNoAd?: (element: HTMLElement) => void;
  }
}

function currentVariant(): AdVariant {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return "desktop";
  return window.matchMedia(DESKTOP_MEDIA_QUERY).matches ? "desktop" : "mobile";
}

export function useAdFitVariant() {
  const [variant, setVariant] = useState<AdVariant>(currentVariant);

  useEffect(() => {
    const mediaQuery = window.matchMedia(DESKTOP_MEDIA_QUERY);
    const handleChange = () => setVariant(mediaQuery.matches ? "desktop" : "mobile");
    mediaQuery.addEventListener("change", handleChange);
    return () => mediaQuery.removeEventListener("change", handleChange);
  }, []);

  return variant;
}

type KakaoAdFitBannerProps = {
  pageKey: string;
  variant: AdVariant;
};

export function KakaoAdFitBanner({ pageKey, variant }: KakaoAdFitBannerProps) {
  const [isEmpty, setIsEmpty] = useState(false);
  const unit = AD_UNITS[variant];

  useEffect(() => {
    setIsEmpty(false);
    const handleNoAd = () => setIsEmpty(true);
    const script = document.createElement("script");
    script.async = true;
    script.type = "text/javascript";
    script.charset = "utf-8";
    script.src = ADFIT_SCRIPT_SRC;
    script.dataset.kstockAdfit = `${pageKey}:${variant}`;
    window.kstockAdFitNoAd = handleNoAd;
    document.body.appendChild(script);

    return () => {
      script.remove();
      if (window.kstockAdFitNoAd === handleNoAd) delete window.kstockAdFitNoAd;
    };
  }, [pageKey, variant]);

  return (
    <aside
      className={`public-adfit-banner is-${variant}${isEmpty ? " is-empty" : ""}`}
      aria-label="Advertisement"
      aria-hidden={isEmpty || undefined}
    >
      <ins
        key={`${pageKey}:${variant}`}
        className="kakao_ad_area"
        style={{ display: "none" }}
        data-ad-unit={unit.id}
        data-ad-width={unit.width}
        data-ad-height={unit.height}
        data-ad-onfail="kstockAdFitNoAd"
      />
    </aside>
  );
}
