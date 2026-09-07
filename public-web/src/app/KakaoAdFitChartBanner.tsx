import { useEffect, useState } from "react";

const ADFIT_SCRIPT_SRC = "https://t1.kakaocdn.net/kas/static/ba.min.js";
const DEFAULT_CHART_AD_UNIT = {
  id: "DAN-GTqJvgn78A4iTE9E",
  width: "300",
  height: "250",
} as const;

declare global {
  interface Window {
    kstockAdFitChartNoAd?: (element: HTMLElement) => void;
  }
}

export type KakaoAdFitChartBannerProps = {
  stockCode: string;
  period?: number;
  unitId?: string;
  className?: string;
};

export function KakaoAdFitChartBanner({
  stockCode,
  period = 120,
  unitId,
  className = "",
}: KakaoAdFitChartBannerProps) {
  const [isEmpty, setIsEmpty] = useState(false);
  const resolvedUnitId =
    unitId ||
    (typeof import.meta !== "undefined" && import.meta.env?.VITE_PUBLIC_ADFIT_CHART_UNIT_ID) ||
    DEFAULT_CHART_AD_UNIT.id;

  useEffect(() => {
    setIsEmpty(false);
    const handleNoAd = () => setIsEmpty(true);
    const script = document.createElement("script");
    script.async = true;
    script.type = "text/javascript";
    script.charset = "utf-8";
    script.src = ADFIT_SCRIPT_SRC;
    script.dataset.kstockChartAdfit = `${stockCode}:${period}`;
    window.kstockAdFitChartNoAd = handleNoAd;
    document.body.appendChild(script);

    return () => {
      script.remove();
      if (window.kstockAdFitChartNoAd === handleNoAd) {
        delete window.kstockAdFitChartNoAd;
      }
    };
  }, [stockCode, period, resolvedUnitId]);

  return (
    <aside
      className={`public-chart-ad-container ${className}${isEmpty ? " is-empty" : ""}`}
      aria-label="차트 스폰서 광고"
      aria-hidden={isEmpty || undefined}
    >
      {!isEmpty ? <span className="public-chart-ad-badge">AD</span> : null}
      <div className="public-chart-ad-frame">
        <ins
          key={`chart:${stockCode}:${period}:${resolvedUnitId}`}
          className="kakao_ad_area"
          style={{ display: "none" }}
          data-ad-unit={resolvedUnitId}
          data-ad-width={DEFAULT_CHART_AD_UNIT.width}
          data-ad-height={DEFAULT_CHART_AD_UNIT.height}
          data-ad-onfail="kstockAdFitChartNoAd"
        />
      </div>
    </aside>
  );
}
