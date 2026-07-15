import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { normalizePublicStockDetail } from "@shared/adapters/publicReadModels";
import { PublicStockDetailWorkspace } from "@shared/components/PublicStockDetailWorkspace";
import { PageMeta } from "../../app/PageMeta";
import { fetchStockChart, fetchStockDetail } from "../../api/stocksApi";

export function StockDetailPage() {
  const { code = "" } = useParams();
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
        />
      </>
    );
  }

  return (
    <>
      <PageMeta
        title={`${detail?.name || code} 종목 상세 | K Stock`}
        description={`${detail?.name || code}의 공개 차트 요약과 필터 신호 근거를 확인합니다.`}
        canonicalPath={`/stocks/${code}`}
        robots="noindex,follow"
      />
      <PublicStockDetailWorkspace
        code={code}
        detailData={detailQuery.data}
        detailError={detailQuery.isError}
        chart={chartQuery.data}
        activePeriod={period}
        onPeriodChange={setPeriod}
      />
    </>
  );
}
