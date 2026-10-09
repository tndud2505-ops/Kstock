import { useEffect, useId, useRef, useState } from "react";
import { getAdFitDevice, HORIZONTAL_AD_UNITS } from "./adFitDevice";
import { AdsterraDetailBanner, ADSTERRA_DETAIL_RECTANGLE } from "./AdsterraBanner";

export function DetailAdBanner({ stockCode, className = "" }: {
  stockCode: string;
  className?: string;
}) {
  const [device] = useState(getAdFitDevice);
  const unit = device === "desktop"
    ? ADSTERRA_DETAIL_RECTANGLE
    : HORIZONTAL_AD_UNITS[device];
  const ref = useRef<HTMLElement>(null);
  const [fits, setFits] = useState(false);
  const [empty, setEmpty] = useState(false);
  const id = useId();
  const callbackName = `kstockChartNoAd${id.replace(/[^a-zA-Z0-9]/g, "")}`;
  useEffect(() => {
    const update = () => {
      const width = ref.current?.clientWidth || 0;
      // Closing the panel must not recreate an already loaded ad on reopening.
      if (width > 0) setFits(width >= unit.width);
    };
    update();
    const observer = new ResizeObserver(update);
    if (ref.current) observer.observe(ref.current);
    return () => observer.disconnect();
  }, [unit.width]);
  useEffect(() => {
    if (device === "desktop" || !fits || !unit.id) return;
    setEmpty(false);
    const callbacks = window as unknown as Record<string, unknown>;
    const onFail = () => setEmpty(true);
    callbacks[callbackName] = onFail;
    const script = document.createElement("script");
    script.async = true;
    script.src = "https://t1.kakaocdn.net/kas/static/ba.min.js";
    script.dataset.kstockChartAdfit = stockCode;
    document.body.appendChild(script);
    return () => {
      script.remove();
      if (callbacks[callbackName] === onFail) delete callbacks[callbackName];
    };
  }, [device, fits, stockCode, unit.id, callbackName]);
  return <aside ref={ref} className={`chart-rail-ad ${className}${empty || !fits || !unit.id ? " is-empty" : ""}`} aria-label="차트 스폰서 광고" aria-hidden={empty || !fits || !unit.id || undefined} data-ad-device={device}>
    {fits && !empty && unit.id ? <><span className="public-chart-ad-badge">AD</span><div className="public-chart-ad-frame" style={{ width: unit.width, height: unit.height, flexBasis: unit.width }}>
      {device === "desktop" ? <AdsterraDetailBanner /> : <ins key={`${stockCode}:${unit.id}`} className="kakao_ad_area" style={{ display: "none" }} data-ad-unit={unit.id} data-ad-width={unit.width} data-ad-height={unit.height} data-ad-onfail={callbackName} />}
    </div></> : null}
  </aside>;
}
