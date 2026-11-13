import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Navigate, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { normalizePublicLongTermBoard, normalizePublicLongTermTaxonomy, normalizePublicStockDetail } from "@shared/adapters/publicReadModels";
import { buildIndustryRows } from "@shared/components/LongTermIndustryExplorer";
import { buildPublicStockIndustryPerformance } from "@shared/utils/stockIndustryPerformance";
import {
  anomalySettingsProfileFingerprint,
} from "@shared/utils/anomalySimulationSettings";
import { publicParameterSettingsFromDefaults } from "@shared/utils/publicParameterSettings";
import { PageMeta } from "../../app/PageMeta";
import { fetchAnomalySummary } from "../../api/anomalyApi";
import { fetchLongTermBoard, fetchLongTermTaxonomy } from "../../api/longtermApi";
import { fetchScannerSnapshot, PUBLIC_SCAN_SNAPSHOT_QUERY_KEY } from "../../api/signalsApi";
import { projectPublicLongTermIndustries } from "../../features/publicLongTermIndustries";
import { fetchStockChart, fetchStockDetail, fetchStockDisclosures } from "../../api/stocksApi";
import { loadStaticParameterDefaults } from "../../api/staticFallback";
import { PublicStockFullChartView } from "./PublicStockFullChartView";
import { readScannerMatchContext, restoreScannerMatchContext } from "./scannerMatchContext";
import { readPatternOptions } from "../../features/chartPatterns/patternPresentation";
import { fetchChartHistory, fetchHistoryManifest } from "../../api/chartHistory";
import { isInternalPath, listLocationLabel, readListLocation } from "../../app/listReturnLocation";

export function StockDetailPage({ code: suppliedCode, embedded = false, onExit }: { code?: string; embedded?: boolean; onExit?: () => void } = {}) {
  const { code: routeCode = "" } = useParams();
  const code = suppliedCode ?? routeCode;
  const location = useLocation();
  const navigate = useNavigate();
  const [routeSearchParams] = useSearchParams();
  const searchParams = useMemo(() => embedded ? new URLSearchParams() : routeSearchParams, [embedded, routeSearchParams]);
  const patternOptions = useMemo(() => readPatternOptions(searchParams), [searchParams]);
  const [period, setPeriod] = useState<number>(() => patternOptions.lookback);
  // Keep the same calculation history across the supported 60/120/240-bar views.
  const fetchedPeriod = Math.max(240, patternOptions.lookback);
  const detailQuery = useQuery({
    queryKey: ["public", "stock", code],
    queryFn: () => fetchStockDetail(code),
    enabled: Boolean(code),
  });
  const chartQuery = useQuery({
    queryKey: ["public", "stock-chart", code, fetchedPeriod],
    queryFn: () => fetchStockChart(code, fetchedPeriod),
    enabled: Boolean(code),
  });
  // Give recent candles the first network slot; auxiliary sections fill in next.
  const chartSettled = !chartQuery.isPending;
  const historyManifest = useQuery({ queryKey: ["public", "history-manifest"], queryFn: fetchHistoryManifest, staleTime: 60_000, retry: false });
  const historyDescriptor = historyManifest.data?.chart_history?.stocks?.[code];
  const historyQuery = useQuery({
    queryKey: ["public", "chart-history", code, historyDescriptor?.sha256, chartQuery.data?.candles],
    queryFn: ({ signal }) => fetchChartHistory(code, historyDescriptor!, chartQuery.data!, signal),
    // Only this stock's immutable history loads after its recent chart is ready.
    // Analysis continues to consume chartQuery, independently of the viewport.
    enabled: Boolean(historyDescriptor && chartQuery.data?.candles?.length),
    staleTime: Infinity, gcTime: 5 * 60_000, retry: false,
  });
  const disclosureQuery = useQuery({
    queryKey: ["public", "stock-disclosures", code],
    queryFn: () => fetchStockDisclosures(code),
    enabled: Boolean(code) && chartSettled,
    staleTime: 5 * 60 * 1000,
  });
  const anomalyQuery = useQuery({
    queryKey: ["public", "anomaly", "summary"],
    queryFn: fetchAnomalySummary,
    enabled: Boolean(code) && chartSettled,
    staleTime: 5 * 60 * 1000,
  });
  const parameterDefaultsQuery = useQuery({
    queryKey: ["public", "parameter-defaults"],
    queryFn: loadStaticParameterDefaults,
    staleTime: Infinity,
    retry: false,
  });
  const longTermBoardQuery = useQuery({
    queryKey: ["public", "longterm", "summary"],
    queryFn: fetchLongTermBoard,
    enabled: Boolean(code) && chartSettled,
    staleTime: 5 * 60 * 1000,
  });
  const longTermTaxonomyQuery = useQuery({
    queryKey: ["public", "longterm", "taxonomy"],
    queryFn: fetchLongTermTaxonomy,
    enabled: Boolean(code) && chartSettled,
    staleTime: 5 * 60 * 1000,
  });
  const scannerQuery = useQuery({
    queryKey: PUBLIC_SCAN_SNAPSHOT_QUERY_KEY, queryFn: fetchScannerSnapshot,
    enabled: Boolean(code) && chartSettled, staleTime: 5 * 60 * 1000,
  });

  const detail = normalizePublicStockDetail(detailQuery.data);
  const parameterDefaults = parameterDefaultsQuery.data;
  const defaultParameterSettings = useMemo(
    () => publicParameterSettingsFromDefaults(parameterDefaults), [parameterDefaults]);
  const anomalyProfileFingerprint = anomalySettingsProfileFingerprint(
    parameterDefaults?.selection.effective_profile_id ?? parameterDefaults?.profile_id,
    parameterDefaults?.config_fingerprint,
  );
  const industryComparison = useMemo(() => projectPublicLongTermIndustries(
    normalizePublicLongTermBoard(longTermBoardQuery.data),
    normalizePublicLongTermTaxonomy(longTermTaxonomyQuery.data), scannerQuery.data?.rows),
    [longTermBoardQuery.data, longTermTaxonomyQuery.data, scannerQuery.data?.rows]);
  const industryPerformance = useMemo(() => buildPublicStockIndustryPerformance({ code, ...industryComparison }), [code, industryComparison]);
  const industryState = useMemo(() => buildIndustryRows(industryComparison.board, industryComparison.taxonomy, true)
    .find(row => row.groupKey === industryPerformance?.group_key)?.trendLabel, [industryComparison, industryPerformance?.group_key]);
  const routeState = location.state as { from?: unknown; scannerMatch?: unknown } | null;
  const storedMatch = useMemo(() => embedded ? null : restoreScannerMatchContext(code, location.search), [code, embedded, location.key, location.search]);
  const routedMatch = embedded ? null : readScannerMatchContext(routeState?.scannerMatch, code);
  const scannerMatch = routedMatch && new URLSearchParams(routedMatch.query || "").toString() === searchParams.toString() ? routedMatch : storedMatch?.context ?? null;
  // Router state wins; then this tab's last list screen; a stored scanner match covers new tabs.
  const returnTo = isInternalPath(routeState?.from) ? routeState.from : readListLocation() || storedMatch?.from || `/${location.search}`;
  const exitLabel = listLocationLabel(returnTo) || "종목검색";

  const exitFullChart = () => {
    if (embedded) { onExit?.(); return; }
    navigate(returnTo, { replace: true });
  };

  if (!code) {
    return <Navigate to="/" replace />;
  }

  return (
    <>
      {!embedded && <PageMeta
        title={`${detail?.name || code} (${code}) 상세차트 | K Stock`}
        description={`${detail?.name || code}(${code})의 장 마감 일봉과 사용자 점수, 객관 지표를 한 화면에서 확인합니다.`}
        canonicalPath={`/stocks/${code}`}
        robots={detailQuery.isError ? "noindex,nofollow" : "noindex,follow"}
      />}
      <PublicStockFullChartView
        key={`${code}:${location.search}`}
        code={code}
        embedded={embedded}
        searchQuery={embedded ? "" : scannerMatch?.query ?? location.search}
        patternOptions={patternOptions}
        scannerMatch={scannerMatch}
        detailData={detailQuery.data}
        detailError={detailQuery.isError}
        chart={chartQuery.data}
        displayChart={historyQuery.data}
        historySourceSha256={historyQuery.data ? historyDescriptor?.sha256 : undefined}
        historyStatus={!historyDescriptor ? undefined : historyQuery.isError ? "failed" : historyQuery.data ? "ready" : "loading"}
        onHistoryRetry={() => { void historyManifest.refetch(); void historyQuery.refetch(); }}
        chartLoading={chartQuery.isPending}
        chartError={chartQuery.isError}
        onChartRetry={() => { void chartQuery.refetch(); }}
        disclosures={disclosureQuery.data}
        industryPerformance={industryPerformance}
        industryState={industryState}
        anomalySummary={anomalyQuery.data}
        defaultParameterSettings={defaultParameterSettings}
        profileFingerprint={anomalyProfileFingerprint}
        activePeriod={period}
        onPeriodChange={setPeriod}
        onExit={exitFullChart}
        exitLabel={embedded ? "관심종목" : exitLabel}
      />
    </>
  );
}
