import { useEffect, useState } from "react";

const ADFIT_SCRIPT_SRC = "https://t1.kakaocdn.net/kas/static/ba.min.js";
const CHART_TOP_AD_UNIT = {
  // Use a registered 320x50 unit; the previous 300x250 unit cannot be resized.
  id: "DAN-BSqyibr7MQgFxk0p",
  width: "320",
  height: "50",
} as const;

declare global {
  interface Window {
    kstockAdFitChartNoAd?: (element: HTMLElement) => void;
  }
}

export type KakaoAdFitChartBannerProps = {
  stockCode: string;
  unitId?: string;
  className?: string;
};

export function KakaoAdFitChartBanner({
  stockCode,
  unitId,
  className = "",
}: KakaoAdFitChartBannerProps) {
  const [isEmpty, setIsEmpty] = useState(false);
  const resolvedUnitId =
    unitId ||
    (typeof import.meta !== "undefined" && import.meta.env?.VITE_PUBLIC_ADFIT_CHART_TOP_UNIT_ID) ||
    CHART_TOP_AD_UNIT.id;

  useEffect(() => {
    setIsEmpty(false);
    if (!resolvedUnitId) return;
    const handleNoAd = () => setIsEmpty(true);
    const script = document.createElement("script");
    script.async = true;
    script.type = "text/javascript";
    script.charset = "utf-8";
    script.src = ADFIT_SCRIPT_SRC;
    script.dataset.kstockChartAdfit = stockCode;
    window.kstockAdFitChartNoAd = handleNoAd;
    document.body.appendChild(script);

    return () => {
      script.remove();
      if (window.kstockAdFitChartNoAd === handleNoAd) {
        delete window.kstockAdFitChartNoAd;
      }
    };
  }, [stockCode, resolvedUnitId]);

  if (!resolvedUnitId) return null;

  return (
    <aside
      className={`public-chart-ad-container ${className}${isEmpty ? " is-empty" : ""}`}
      aria-label="차트 스폰서 광고"
      aria-hidden={isEmpty || undefined}
    >
      {!isEmpty ? <span className="public-chart-ad-badge">AD</span> : null}
      <div className="public-chart-ad-frame">
        <ins
          key={`chart:${stockCode}:${resolvedUnitId}`}
          className="kakao_ad_area"
          style={{ display: "none" }}
          data-ad-unit={resolvedUnitId}
          data-ad-width={CHART_TOP_AD_UNIT.width}
          data-ad-height={CHART_TOP_AD_UNIT.height}
          data-ad-onfail="kstockAdFitChartNoAd"
        />
      </div>
    </aside>
  );
}
