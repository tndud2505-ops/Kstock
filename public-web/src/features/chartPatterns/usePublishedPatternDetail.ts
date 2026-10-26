import { useQuery } from "@tanstack/react-query";
import type { PublicStockChart } from "@shared/types/publicStocks";
import type { PatternOptions } from "./patternPresentation";
import { fetchPublishedDetail, unavailableAnalysis, verifyChartWindow, verifyPeriodChartSource } from "./publishedAnalysis";
import { usePublishedChartIndex } from "./usePublishedChartIndex";
import { comparisonAnalysis } from "./comparisonPresentation";

/** Saved coordinates only. A mismatched/stale chart never triggers local re-detection. */
export function usePublishedPatternDetail(code: string, options: PatternOptions, chart: PublicStockChart | null | undefined, comparisonMode = false, verifyPeriodSource = false) {
  const enabled = Boolean(code && chart?.candles?.length);
  const index = usePublishedChartIndex(enabled);
  const row = index.data?.rows[code];
  const periodSource = useQuery({
    queryKey: ["public", "period-source", code, row?.chart_sha256, chart?.candles, chart?.indicator_history],
    queryFn: ({ signal }) => verifyPeriodChartSource(code, row!.chart_sha256!, chart!, signal),
    enabled: verifyPeriodSource && enabled && Boolean(row?.chart_sha256), retry: false, staleTime: Infinity,
  });
  const query = useQuery({
    queryKey: ["public", "chart-analysis-detail", code, row?.detail?.sha256],
    queryFn: async ({ signal }) => {
      if (!row) throw new Error("종목별 사전 분석 자료 없음");
      return fetchPublishedDetail(row, signal);
    }, enabled: enabled && Boolean(row?.detail), retry: false, staleTime: Infinity, gcTime: 30 * 60_000,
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
  const comparisonVerification = useQuery({
    queryKey: ["public", "chart-comparison-verified", code, query.data?.input_id, chart?.candles],
    queryFn: async () => {
      await verifyChartWindow(query.data!.windows[120], chart?.candles, 120);
      return query.data!.comparison!;
    }, enabled: enabled && Boolean(query.data?.comparison), retry: false, staleTime: Infinity,
  });
  const error = index.error || query.error || (comparisonMode ? comparisonVerification.error : verification.error);
  const analysis = error ? unavailableAnalysis(error instanceof Error ? error.message : "종목별 사전 분석 자료 없음")
    : enabled && index.data && !row?.detail ? unavailableAnalysis("종목별 사전 분석 자료 없음")
    : comparisonMode ? comparisonVerification.data?.evidence.some(e => !e.geometry)
      ? unavailableAnalysis("비교 도형 자료 없음 · 분석 자료를 갱신해 주세요") : comparisonAnalysis(comparisonVerification.data)
    : verification.data ?? unavailableAnalysis(enabled ? "저장된 분석·차트 일치를 확인 중입니다" : "살펴볼 추세·위치 또는 패턴을 선택하세요");
  const loading = enabled && !error && (index.loading || Boolean(row?.detail && !query.data) || (comparisonMode ? Boolean(query.data?.comparison && !comparisonVerification.data) : Boolean(saved && !verification.data)));
  return { analysis, loading, chartSha256: periodSource.data, marketCalendar: index.data?.market_calendar, comparison: !index.error && !query.error && !comparisonVerification.error ? comparisonVerification.data : undefined, scannerAsOf: index.data?.scanner_as_of, facts: query.data?.facts, searchHistory: verification.data && !error ? query.data?.search_history : undefined,
    retry: () => { void index.retry(); if (row?.detail) void query.refetch(); if (saved && chart?.candles) void verification.refetch(); if (query.data?.comparison) void comparisonVerification.refetch(); } };
}
