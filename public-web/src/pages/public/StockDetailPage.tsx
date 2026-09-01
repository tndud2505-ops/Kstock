import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { StockDetailChartWorkspace } from "@shared/components/StockDetailChartWorkspace";
import { normalizePublicStockDetail } from "@shared/adapters/publicReadModels";
import { useStockRsLeadLagRole } from "../../hooks/useStockRsLeadLagRole";
import { PageMeta } from "../../app/PageMeta";
import { fetchAnomalySummary } from "../../api/anomalyApi";
import { fetchRsLeadLagIndustry, fetchRsLeadLagManifest } from "../../api/signalsApi";
import { fetchStockChart, fetchStockDetail, fetchStockDisclosures } from "../../api/stocksApi";

export function StockDetailPage() {
  const { code = "" } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const [period, setPeriod] = useState(120);
  const hasLegacyChartQuery = new URLSearchParams(location.search).get("view") === "chart";

  useEffect(() => {
    if (!hasLegacyChartQuery) return;
    const search = new URLSearchParams(location.search);
    search.delete("view");
    navigate({ pathname: location.pathname, search: search.toString() ? `?${search.toString()}` : "" }, { replace: true, state: location.state });
  }, [hasLegacyChartQuery, location.pathname, location.search, location.state, navigate]);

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
    enabled: Boolean(code),
    staleTime: 5 * 60 * 1000,
  });
  const stockSnapshot = detailQuery.data as unknown as { scanned_at?: unknown } | undefined;
  const stockScannedAt = typeof stockSnapshot?.scanned_at === "string" ? stockSnapshot.scanned_at : null;
  const { summary: rsRoleSummary } = useStockRsLeadLagRole({
    code,
    stockScannedAt,
    fetchManifest: fetchRsLeadLagManifest,
    fetchIndustry: fetchRsLeadLagIndustry,
    enabled: Boolean(code),
    queryScope: "public",
  });

  const detail = normalizePublicStockDetail(detailQuery.data);
  const routeState = location.state as { from?: unknown } | null;
  const hasReturnLocation = typeof routeState?.from === "string" && routeState.from.startsWith("/") && !routeState.from.startsWith("//");
  const returnTo = hasReturnLocation ? routeState.from as string : "/";
  const exitDetail = () => {
    if (hasReturnLocation) {
      navigate(-1);
      return;
    }
    navigate(returnTo);
  };

  return (
    <>
      <PageMeta
        title={code ? `${detail?.name || code} (${code}) 종목 상세 | K Stock` : "종목 상세 | K Stock"}
        description={`${detail?.name || code || "선택한 종목"}의 차트, 산업군 흐름, 선후행 관계, 공매도·대차 관측, 최근 공시를 한 화면에서 확인합니다.`}
        canonicalPath={code ? `/stocks/${code}` : "/stocks"}
        robots={code ? "index,follow" : "noindex,nofollow"}
      />
      <StockDetailChartWorkspace
        code={code}
        detailData={detailQuery.data}
        detailError={detailQuery.isError}
        chart={chartQuery.data}
        disclosures={disclosureQuery.data?.disclosures || []}
        anomalySummary={anomalyQuery.data}
        rsRoleSummary={rsRoleSummary}
        activePeriod={period}
        onPeriodChange={setPeriod}
        onExit={exitDetail}
      />
    </>
  );
}
