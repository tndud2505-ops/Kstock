import { KakaoAdFitInlineBanner } from "./KakaoAdFitInlineBanner";

export function KakaoAdFitChartBanner({ stockCode, className = "" }: {
  stockCode: string;
  className?: string;
}) {
  return <KakaoAdFitInlineBanner pageKey={`chart:${stockCode}`} placement="chart" className={className} />;
}