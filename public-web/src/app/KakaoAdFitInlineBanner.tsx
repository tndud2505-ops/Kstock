import { useEffect, useId, useState } from "react";

const INLINE_UNIT_ID = "DAN-BSqyibr7MQgFxk0p";
const canFitAd = () => typeof document !== "undefined" && document.documentElement.clientWidth >= 320;

export function KakaoAdFitInlineBanner({ pageKey }: { pageKey: string }) {
  const [fits, setFits] = useState(canFitAd);
  const [isEmpty, setIsEmpty] = useState(false);
  const id = useId();
  const callbackName = `kstockInlineNoAd${id.replace(/[^a-zA-Z0-9]/g, "")}`;
  const unitId = import.meta.env.VITE_PUBLIC_ADFIT_CHART_TOP_UNIT_ID || INLINE_UNIT_ID;

  useEffect(() => {
    // Count usable width, including classic scrollbar space, without scaling the creative.
    const update = () => setFits(canFitAd());
    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", update);
      return () => window.removeEventListener("resize", update);
    }
    const observer = new ResizeObserver(update);
    observer.observe(document.documentElement);
    return () => observer.disconnect();
  }, []);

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
      className={`public-chart-ad-container public-list-ad-container${isEmpty ? " is-empty" : ""}`}
      aria-label="스폰서 광고"
      aria-hidden={isEmpty || undefined}
    >
      {!isEmpty ? <span className="public-chart-ad-badge">AD</span> : null}
      <div className="public-chart-ad-frame">
        <ins
          key={`${pageKey}:${unitId}`}
          className="kakao_ad_area"
          style={{ display: "none" }}
          data-ad-unit={unitId}
          data-ad-width="320"
          data-ad-height="50"
          data-ad-onfail={callbackName}
        />
      </div>
    </aside>
  );
}
