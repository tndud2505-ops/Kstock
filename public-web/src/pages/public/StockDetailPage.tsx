import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { normalizePublicStockDetail } from "@shared/adapters/publicReadModels";
import { PublicStockDetailWorkspace } from "@shared/components/PublicStockDetailWorkspace";
import { PageMeta } from "../../app/PageMeta";
import { fetchStockChart, fetchStockDetail } from "../../api/stocksApi";

export function StockDetailPage() {
  const { code = "" } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const [period, setPeriod] = useState(120);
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

  const detail = normalizePublicStockDetail(detailQuery.data);
  const routeState = location.state as { from?: unknown } | null;
  const hasReturnLocation = typeof routeState?.from === "string" && routeState.from.startsWith("/") && !routeState.from.startsWith("//");
  const returnTo = hasReturnLocation ? routeState.from as string : "/";
  const returnAction = (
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
  );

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
