import { useEffect, useState } from "react";

const DESKTOP_MEDIA_QUERY = "(min-width: 1360px)";

type AdsterraPlacement = {
  id: string;
  key: string;
  loaderSrc: string;
  width: number;
  height: number;
};

// Approved kstockclock.com placement 31574308 (160x600_1).
export const ADSTERRA_DESKTOP_RAIL = {
  id: "31574308",
  key: "4c008a283dbf9b9394d7a3307914761b",
  loaderSrc: "https://bauval.org/22/4c008a283dbf9b9394d7a3307914761b",
  width: 160,
  height: 600,
} as const satisfies AdsterraPlacement;

// Approved kstockclock.com placement 31644189 (300x250_1).
export const ADSTERRA_DETAIL_RECTANGLE = {
  id: "31644189",
  key: "d98cfb7ed985d3b34d75cf5952772e3e",
  loaderSrc: "https://bauval.org/22/d98cfb7ed985d3b34d75cf5952772e3e",
  width: 300,
  height: 250,
} as const satisfies AdsterraPlacement;

function buildAdDocument(placement: AdsterraPlacement) {
  return `<!doctype html><html><head><meta charset="utf-8">
<style>html,body{margin:0;padding:0;width:${placement.width}px;height:${placement.height}px;overflow:hidden}</style>
</head><body><script>
  atOptions = {
    'key': '${placement.key}',
    'format': 'iframe',
    'height': ${placement.height},
    'width': ${placement.width},
    'params': {}
  };
</script>
<script src="${placement.loaderSrc}"></script>
</body></html>`;
}

function AdsterraFrame({ placement, title }: { placement: AdsterraPlacement; title: string }) {
  return (
    <iframe
      title={title}
      width={placement.width}
      height={placement.height}
      style={{ border: 0, display: "block" }}
      sandbox="allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox"
      srcDoc={buildAdDocument(placement)}
    />
  );
}

function isDesktopAdVisible() {
  return typeof window !== "undefined" && window.matchMedia(DESKTOP_MEDIA_QUERY).matches;
}

export function useDesktopAdVisibility() {
  const [isVisible, setIsVisible] = useState(isDesktopAdVisible);
  useEffect(() => {
    const mediaQuery = window.matchMedia(DESKTOP_MEDIA_QUERY);
    const handleChange = () => setIsVisible(mediaQuery.matches);
    mediaQuery.addEventListener("change", handleChange);
    return () => mediaQuery.removeEventListener("change", handleChange);
  }, []);
  return isVisible;
}

export function AdsterraDetailBanner() {
  return <AdsterraFrame placement={ADSTERRA_DETAIL_RECTANGLE} title="Adsterra 상세 광고" />;
}

export function AdsterraBanner() {
  return (
    <aside className="public-adfit-banner is-desktop" aria-label="스폰서 광고">
      <AdsterraFrame placement={ADSTERRA_DESKTOP_RAIL} title="Adsterra 광고" />
    </aside>
  );
}
