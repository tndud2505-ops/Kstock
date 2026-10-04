export type AdFitDevice = "desktop" | "mobile-tablet";

type BrowserDevice = {
  userAgent: string;
  platform: string;
  maxTouchPoints: number;
  userAgentData?: { mobile: boolean };
};

// Screen width selects a placement, never the visitor's device reporting bucket.
export function classifyAdFitDevice(browser: BrowserDevice): AdFitDevice {
  const mobile = /Android|iPhone|iPad|iPod|Mobile|Tablet|Silk/i.test(browser.userAgent)
    || (browser.platform === "MacIntel" && browser.maxTouchPoints > 1)
    || browser.userAgentData?.mobile === true;
  return mobile ? "mobile-tablet" : "desktop";
}

export function getAdFitDevice(): AdFitDevice {
  return typeof navigator === "undefined" ? "desktop" : classifyAdFitDevice(navigator);
}

export const HORIZONTAL_AD_UNITS = {
  desktop: { id: "DAN-Uv3alcRAev4IbHur", width: 728, height: 90 },
  "mobile-tablet": { id: "DAN-BSqyibr7MQgFxk0p", width: 320, height: 50 },
} as const;

// KSTOCK_PC_상세차트_우측하단_300x250, registered 2026-10-04.
export const CHART_RECTANGLE_AD_UNIT = { id: "DAN-fXD8B0aG9OwvB1aY", width: 300, height: 250 } as const;
