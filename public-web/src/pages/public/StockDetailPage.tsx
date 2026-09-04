import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { normalizePublicLongTermBoard, normalizePublicLongTermTaxonomy, normalizePublicStockDetail } from "@shared/adapters/publicReadModels";
import { PublicStockDetailWorkspace } from "@shared/components/PublicStockDetailWorkspace";
import { buildPublicStockIndustryPerformance } from "@shared/utils/stockIndustryPerformance";
import {
  anomalySettingsFromScoreParameters,
  anomalySettingsProfileFingerprint,
} from "@shared/utils/anomalySimulationSettings";
import { PageMeta } from "../../app/PageMeta";
import { fetchAnomalySummary } from "../../api/anomalyApi";
import { fetchLongTermBoard, fetchLongTermTaxonomy } from "../../api/longtermApi";
import { fetchStockChart, fetchStockDetail, fetchStockDisclosures } from "../../api/stocksApi";
import { loadStaticParameterDefaults } from "../../api/staticFallback";
import { PublicStockFullChartView } from "./PublicStockFullChartView";

export function StockDetailPage() {
  const { code = "" } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const [period, setPeriod] = useState(120);
  const isFullChart = new URLSearchParams(location.search).get("view") === "chart";
  const detailQuery = useQuery({
    queryKey: ["public", "stock", code],
    queryFn: () => fetchStockDetail(code),
    enabled: Boolean(code),
  });
  const chartQuery = useQuery({
    queryKey: ["public", "stock-chart", code, period],
    queryFn: () => fetchStockChart(code, period),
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
    enabled: Boolean(code) && isFullChart,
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
    enabled: Boolean(code) && isFullChart,
    staleTime: 5 * 60 * 1000,
  });
  const longTermTaxonomyQuery = useQuery({
    queryKey: ["public", "longterm", "taxonomy"],
    queryFn: fetchLongTermTaxonomy,
    enabled: Boolean(code) && isFullChart,
    staleTime: 5 * 60 * 1000,
  });

  const detail = normalizePublicStockDetail(detailQuery.data);
  const parameterDefaults = parameterDefaultsQuery.data;
  const defaultAnomalySettings = useMemo(
    () => anomalySettingsFromScoreParameters(
      parameterDefaults?.anomaly.score_parameters,
      parameterDefaults?.anomaly.max_penalty,
      parameterDefaults?.anomaly.risk_scoring_version,
    ),
    [parameterDefaults?.anomaly.max_penalty, parameterDefaults?.anomaly.risk_scoring_version, parameterDefaults?.anomaly.score_parameters],
  );
  const anomalyProfileFingerprint = anomalySettingsProfileFingerprint(
    parameterDefaults?.selection.effective_profile_id ?? parameterDefaults?.profile_id,
    parameterDefaults?.config_fingerprint,
  );
  const industryPerformance = useMemo(() => {
    if (!isFullChart) return null;
    return buildPublicStockIndustryPerformance({
      code,
      board: normalizePublicLongTermBoard(longTermBoardQuery.data),
      taxonomy: normalizePublicLongTermTaxonomy(longTermTaxonomyQuery.data),
    });
  }, [code, isFullChart, longTermBoardQuery.data, longTermTaxonomyQuery.data]);
  const routeState = location.state as { from?: unknown } | null;
  const hasReturnLocation = typeof routeState?.from === "string" && routeState.from.startsWith("/") && !routeState.from.startsWith("//");
  const returnTo = hasReturnLocation ? routeState.from as string : "/";
  const returnAction = (
    <div className="stock-detail-actions">
      <Link
        className="table-action-link stock-detail-chart-action"
        to={{ pathname: location.pathname, search: "?view=chart" }}
        state={location.state}
      >
        풀차트 분석
      </Link>
      <Link
        className="table-action-link"
        to={returnTo}
        onClick={(event) => {
          if (!hasReturnLocation) return;
          event.preventDefault();
          navigate(-1);
        }}
      >
        목록으로
      </Link>
    </div>
  );

  const exitFullChart = () => {
    const search = new URLSearchParams(location.search);
    search.delete("view");
    navigate({ pathname: location.pathname, search: search.toString() ? `?${search.toString()}` : "" }, { replace: true, state: location.state });
  };

  if (!code) {
    return (
      <>
        <PageMeta
          title="종목 상세 | K Stock"
          description="선택한 종목의 공개 차트 요약과 필터값을 확인합니다."
          canonicalPath="/stocks"
          robots="noindex,nofollow"
        />
        <PublicStockDetailWorkspace
          code={code}
          detailData={detailQuery.data}
          detailError={detailQuery.isError}
          chart={chartQuery.data}
          disclosures={disclosureQuery.data}
          activePeriod={period}
          onPeriodChange={setPeriod}
          publicControls
          actions={returnAction}
        />
      </>
    );
  }

  if (detailQuery.isError) {
    return (
      <>
        <PageMeta
          title={`${code} 종목 상세 | K Stock`}
          description="종목 상세를 불러오지 못했습니다."
          canonicalPath={`/stocks/${code}`}
          robots="noindex,nofollow"
        />
        <PublicStockDetailWorkspace
          code={code}
          detailData={detailQuery.data}
          detailError={detailQuery.isError}
          chart={chartQuery.data}
          disclosures={disclosureQuery.data}
          activePeriod={period}
          onPeriodChange={setPeriod}
          publicControls
          actions={returnAction}
        />
      </>
    );
  }

  if (isFullChart) {
    return (
      <>
        <PageMeta
          title={`${detail?.name || code} (${code}) 풀차트 | K Stock`}
          description={`${detail?.name || code}(${code})의 장 마감 일봉과 KSTOCK 비교점수, 객관 지표를 한 화면에서 확인합니다.`}
          canonicalPath={`/stocks/${code}`}
          robots="noindex,follow"
        />
        <PublicStockFullChartView
          code={code}
          detailData={detailQuery.data}
          detailError={detailQuery.isError}
          chart={chartQuery.data}
          disclosures={disclosureQuery.data}
          industryPerformance={industryPerformance}
          anomalySummary={anomalyQuery.data}
          defaultAnomalySettings={defaultAnomalySettings}
          profileFingerprint={anomalyProfileFingerprint}
          activePeriod={period}
          onPeriodChange={setPeriod}
          onExit={exitFullChart}
        />
      </>
    );
  }

  return (
    <>
      <PageMeta
        title={`${detail?.name || code} (${code}) 종목정보 | K Stock`}
        description={`${detail?.name || code}(${code})의 차트, 비교점수, RS, 품질, 패턴 정보를 공개 데이터 기준으로 확인합니다.`}
        canonicalPath={`/stocks/${code}`}
        robots="index,follow"
      />
      <PublicStockDetailWorkspace
        code={code}
        detailData={detailQuery.data}
        detailError={detailQuery.isError}
        chart={chartQuery.data}
        disclosures={disclosureQuery.data}
        activePeriod={period}
        onPeriodChange={setPeriod}
        publicControls
        actions={returnAction}
      />
    </>
  );
}
