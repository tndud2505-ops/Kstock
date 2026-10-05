export const ADCASH_RECTANGLE = { id: "12271226", width: 300, height: 250 } as const;

export function AdcashBanner() {
  return <iframe
    title="Adcash 광고"
    width={ADCASH_RECTANGLE.width}
    height={ADCASH_RECTANGLE.height}
    style={{ border: 0, display: "block" }}
    sandbox="allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox"
    src="/ads/adcash-300x250.html"
  />;
}
