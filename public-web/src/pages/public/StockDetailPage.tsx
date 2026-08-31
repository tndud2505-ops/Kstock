import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { normalizePublicStockDetail } from "@shared/adapters/publicReadModels";
import { PublicStockDetailWorkspace } from "@shared/components/PublicStockDetailWorkspace";
import {
  DEFAULT_RS_LEAD_LAG_SETTINGS,
  RS_LEAD_LAG_SETTINGS_EVENT,
  readRsLeadLagSettings,
  rsLeadLagSettingsFromWireDefaults,
} from "@shared/utils/rsLeadLagSettings";
import { PageMeta } from "../../app/PageMeta";
import { fetchAnomalySummary } from "../../api/anomalyApi";
import { fetchRsLeadLagIndustry, fetchRsLeadLagManifest } from "../../api/signalsApi";
import { fetchStockChart, fetchStockDetail } from "../../api/stocksApi";
import { PublicStockFullChartView } from "./PublicStockFullChartView";
import {
  buildStockRsLeadLagRoleSummary,
  isStockRsLeadLagSourceCompatible,
  selectStockRsLeadLagRoleCandidate,
} from "./stockRsLeadLagRole";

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
  const anomalyQuery = useQuery({
    queryKey: ["public", "anomaly", "summary"],
    queryFn: fetchAnomalySummary,
    enabled: Boolean(code) && isFullChart,
  });
  const rsManifestQuery = useQuery({
    queryKey: ["public", "rs", "lead-lag", "manifest"],
    queryFn: fetchRsLeadLagManifest,
    enabled: Boolean(code) && isFullChart,
    retry: false,
    staleTime: Infinity,
  });
  const rsWireDefaults = useMemo(
    () => rsManifestQuery.data
      ? rsLeadLagSettingsFromWireDefaults(rsManifestQuery.data.default_weights)
      : DEFAULT_RS_LEAD_LAG_SETTINGS,
    [rsManifestQuery.data],
  );
  const [rsLeadLagSettings, setRsLeadLagSettings] = useState(
    () => readRsLeadLagSettings(DEFAULT_RS_LEAD_LAG_SETTINGS),
  );
  useEffect(() => {
    setRsLeadLagSettings(readRsLeadLagSettings(rsWireDefaults));
  }, [rsWireDefaults]);
  useEffect(() => {
    const refreshSettings = () => setRsLeadLagSettings(readRsLeadLagSettings(rsWireDefaults));
    window.addEventListener(RS_LEAD_LAG_SETTINGS_EVENT, refreshSettings);
    return () => window.removeEventListener(RS_LEAD_LAG_SETTINGS_EVENT, refreshSettings);
  }, [rsWireDefaults]);

  const stockSnapshot = detailQuery.data as unknown as { scanned_at?: unknown } | undefined;
  const stockScannedAt = typeof stockSnapshot?.scanned_at === "string" ? stockSnapshot.scanned_at : null;
  const rsSourceCompatible = isStockRsLeadLagSourceCompatible(rsManifestQuery.data, stockScannedAt);
  const rsRoleCandidate = useMemo(
    () => selectStockRsLeadLagRoleCandidate(rsManifestQuery.data, code, rsLeadLagSettings, stockScannedAt),
    [code, rsLeadLagSettings, rsManifestQuery.data, stockScannedAt],
  );
  const rsIndustryKey = rsRoleCandidate?.industryKey ?? "";
  const rsIndustryQuery = useQuery({
    queryKey: ["public", "rs", "lead-lag", "industry", rsIndustryKey],
    queryFn: () => fetchRsLeadLagIndustry(rsIndustryKey),
    enabled: Boolean(code) && isFullChart && rsSourceCompatible && Boolean(rsIndustryKey),
    retry: false,
    staleTime: Infinity,
  });
  const rsRoleSummary = useMemo(
    () => buildStockRsLeadLagRoleSummary({
      manifest: rsManifestQuery.data,
      detail: rsIndustryQuery.data,
      code,
      candidate: rsRoleCandidate,
      settings: rsLeadLagSettings,
    }),
    [code, rsIndustryQuery.data, rsLeadLagSettings, rsManifestQuery.data, rsRoleCandidate],
  );

  const detail = normalizePublicStockDetail(detailQuery.data);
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
          anomalySummary={anomalyQuery.data}
          rsRoleSummary={rsRoleSummary}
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
        activePeriod={period}
        onPeriodChange={setPeriod}
        publicControls
        actions={returnAction}
      />
    </>
  );
}
