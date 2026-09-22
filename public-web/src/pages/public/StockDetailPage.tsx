import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Navigate, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { normalizePublicLongTermBoard, normalizePublicLongTermTaxonomy, normalizePublicStockDetail } from "@shared/adapters/publicReadModels";
import { buildPublicStockIndustryPerformance } from "@shared/utils/stockIndustryPerformance";
import {
  anomalySettingsProfileFingerprint,
} from "@shared/utils/anomalySimulationSettings";
import { publicParameterSettingsFromDefaults } from "@shared/utils/publicParameterSettings";
import { PageMeta } from "../../app/PageMeta";
import { fetchAnomalySummary } from "../../api/anomalyApi";
import { fetchLongTermBoard, fetchLongTermTaxonomy } from "../../api/longtermApi";
import { fetchStockChart, fetchStockDetail, fetchStockDisclosures } from "../../api/stocksApi";
import { loadStaticParameterDefaults } from "../../api/staticFallback";
import { PublicStockFullChartView } from "./PublicStockFullChartView";
import { readScannerMatchContext } from "./scannerMatchContext";
import { readPatternOptions, writePatternOptions, type PatternOptions } from "../../features/chartPatterns/patternPresentation";

export function StockDetailPage() {
  const { code = "" } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const patternOptions = useMemo(() => readPatternOptions(searchParams), [searchParams]);
  const [period, setPeriod] = useState<number>(() => patternOptions.lookback);
  const changePatternOptions = (options: PatternOptions) => {
    const next = writePatternOptions(new URLSearchParams(searchParams), options);
    next.set("shape_window", String(options.lookback));
    next.set("shape_recent", String(options.recent));
    if (options.stage !== "active") next.set("shape_stage", options.stage);
    if (options.volume) next.set("shape_volume", "1");
    setSearchParams(next, { replace: true });
  };
  // Keep the same calculation history across the supported 60/120/240-bar views.
  const fetchedPeriod = Math.max(240, period, patternOptions.lookback);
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
  const disclosureQuery = useQuery({
    queryKey: ["public", "stock-disclosures", code],
    queryFn: () => fetchStockDisclosures(code),
    enabled: Boolean(code),
    staleTime: 5 * 60 * 1000,
  });
  const anomalyQuery = useQuery({
    queryKey: ["public", "anomaly", "summary"],
    queryFn: fetchAnomalySummary,
    enabled: Boolean(code),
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
    enabled: Boolean(code),
    staleTime: 5 * 60 * 1000,
  });
  const longTermTaxonomyQuery = useQuery({
    queryKey: ["public", "longterm", "taxonomy"],
    queryFn: fetchLongTermTaxonomy,
    enabled: Boolean(code),
    staleTime: 5 * 60 * 1000,
  });

  const detail = normalizePublicStockDetail(detailQuery.data);
  const parameterDefaults = parameterDefaultsQuery.data;
  const defaultParameterSettings = useMemo(
    () => publicParameterSettingsFromDefaults(parameterDefaults), [parameterDefaults]);
  const anomalyProfileFingerprint = anomalySettingsProfileFingerprint(
    parameterDefaults?.selection.effective_profile_id ?? parameterDefaults?.profile_id,
    parameterDefaults?.config_fingerprint,
  );
  const industryPerformance = useMemo(() => {
    return buildPublicStockIndustryPerformance({
      code,
      board: normalizePublicLongTermBoard(longTermBoardQuery.data),
      taxonomy: normalizePublicLongTermTaxonomy(longTermTaxonomyQuery.data),
    });
  }, [code, longTermBoardQuery.data, longTermTaxonomyQuery.data]);
  const routeState = location.state as { from?: unknown; scannerMatch?: unknown } | null;
  const scannerMatch = readScannerMatchContext(routeState?.scannerMatch, code);
  const hasReturnLocation = typeof routeState?.from === "string" && routeState.from.startsWith("/") && !routeState.from.startsWith("//");
  const returnTo = hasReturnLocation ? routeState.from as string : "/";

  const exitFullChart = () => {
    navigate(returnTo, { replace: true });
  };

  if (!code) {
    return <Navigate to="/" replace />;
  }

  return (
    <>
      <PageMeta
        title={`${detail?.name || code} (${code}) 상세차트 | K Stock`}
        description={`${detail?.name || code}(${code})의 장 마감 일봉과 KSTOCK 비교점수, 객관 지표를 한 화면에서 확인합니다.`}
        canonicalPath={`/stocks/${code}`}
        robots={detailQuery.isError ? "noindex,nofollow" : "noindex,follow"}
      />
      <PublicStockFullChartView
        key={code}
        code={code}
        searchQuery={scannerMatch?.query ?? location.search}
        patternOptions={patternOptions}
        onPatternOptionsChange={changePatternOptions}
        scannerMatch={scannerMatch}
        detailData={detailQuery.data}
        detailError={detailQuery.isError}
        chart={chartQuery.data}
        disclosures={disclosureQuery.data}
        industryPerformance={industryPerformance}
        anomalySummary={anomalyQuery.data}
        defaultParameterSettings={defaultParameterSettings}
        profileFingerprint={anomalyProfileFingerprint}
        activePeriod={period}
        onPeriodChange={setPeriod}
        onExit={exitFullChart}
      />
    </>
  );
}
