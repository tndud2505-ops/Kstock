import { useEffect, useState } from "react";

const DESKTOP_MEDIA_QUERY = "(min-width: 1360px)";

// Approved kstockclock.com placement 31574308 (160x600_1).
// A separate document contains the provider's global options and document writes.
const AD_DOCUMENT = `<!doctype html><html><head><meta charset="utf-8">
<style>html,body{margin:0;padding:0;width:160px;height:600px;overflow:hidden}</style>
</head><body><script>
  atOptions = {
    'key': '4c008a283dbf9b9394d7a3307914761b',
    'format': 'iframe',
    'height': 600,
    'width': 160,
    'params': {}
  };
</script>
<script src="https://bauval.org/22/4c008a283dbf9b9394d7a3307914761b"></script>
</body></html>`;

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

export function AdsterraBanner() {
  return (
    <aside className="public-adfit-banner is-desktop" aria-label="스폰서 광고">
      <iframe
        title="Adsterra 광고"
        width={160}
        height={600}
        style={{ border: 0, display: "block" }}
        sandbox="allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox"
        srcDoc={AD_DOCUMENT}
      />
    </aside>
  );
}
