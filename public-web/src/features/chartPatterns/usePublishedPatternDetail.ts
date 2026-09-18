import { useQuery } from "@tanstack/react-query";
import type { PublicStockChart } from "@shared/types/publicStocks";
import type { PatternOptions } from "./patternPresentation";
import { fetchPublishedIndex, fetchPublishedDetail, unavailableAnalysis, verifyChartWindow } from "./publishedAnalysis";

/** Saved coordinates only. A mismatched/stale chart never triggers local re-detection. */
export function usePublishedPatternDetail(code: string, options: PatternOptions, chart: PublicStockChart | null | undefined) {
  const enabled = Boolean(options.kind || options.facts.length);
  const query = useQuery({
    queryKey: ["public", "chart-analysis-detail", code],
    queryFn: async ({ signal }) => {
      const index = await fetchPublishedIndex(signal);
      const row = index.rows[code];
      if (!row) throw new Error("종목별 사전 분석 자료 없음");
      return fetchPublishedDetail(row, signal);
    }, enabled, retry: false, staleTime: 5 * 60 * 1000,
  });
  const saved = query.data?.windows[options.lookback];
  // The query identity includes the complete displayed input, including same-day repairs.
  const verification = useQuery({
    queryKey: ["public", "chart-analysis-verified", code, query.data?.input_id, options.lookback, chart?.candles],
    queryFn: async () => {
      if (!saved) throw new Error("사전 분석 자료 없음");
      await verifyChartWindow(saved, chart?.candles, options.lookback);
      return saved;
    }, enabled: enabled && Boolean(saved && chart?.candles), retry: false, staleTime: Infinity,
  });
  const error = query.error || verification.error;
  const analysis = error ? unavailableAnalysis(error instanceof Error ? error.message : "종목별 사전 분석 자료 없음")
    : verification.data ?? unavailableAnalysis(enabled ? "저장된 분석·차트 일치를 확인 중입니다" : "살펴볼 추세·위치 또는 패턴을 선택하세요");
  return { analysis, facts: query.data?.facts,
    retry: () => { void query.refetch(); void verification.refetch(); } };
}
