import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { PageMeta } from "../../app/PageMeta";
import { fetchStockChart, fetchStockDetail } from "../../api/stocksApi";
import { EmptyState } from "@shared/components/EmptyState";
import { Panel } from "@shared/components/Panel";
import { StockPriceChart } from "@shared/components/StockPriceChart";
import { StockDetailMetricsGrid } from "@shared/components/StockDetailMetricsGrid";
import { StockDetailReasonList } from "@shared/components/StockDetailReasonList";
import { StatusBadge } from "@shared/components/StatusBadge";
import { normalizePublicStockDetail } from "@shared/adapters/publicReadModels";
import { formatInteger, formatNumber } from "@shared/utils/formatters";
import { formatPublicChartCondition, formatPublicIndustryLabel, formatPublicSignalReason } from "@shared/utils/publicLabels";

function labelForSignalState(state: string | null | undefined) {
  const labels: Record<string, string> = {
    BULLISH_CANDIDATE: "비교값 높음",
    NEUTRAL: "중립",
    BEARISH_WATCH: "비교값 낮음",
    BREAKDOWN: "범위 이탈",
    READ_ONLY: "요약",
  };
  return state ? labels[state] || state.replace(/_/g, " ") : "요약";
}

function labelForPattern(pattern: string | null | undefined) {
  return pattern ? formatPublicChartCondition(pattern) || pattern.replace(/_/g, " ") : "--";
}

function pickForeignAvg(value: unknown) {
  if (value && typeof value === "object" && !Array.isArray(value)) {
    const levels = value as Record<string, number | null | undefined>;
    return levels["20d"] ?? levels["40d"] ?? levels["5d"] ?? levels["60d"] ?? levels["120d"] ?? null;
  }
  return typeof value === "number" ? value : null;
}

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
  const chart = chartQuery.data;
  const candles = chart?.candles || [];
  const latestClose = candles.length ? candles[candles.length - 1]?.close ?? null : null;
  const publicReasons = (detail?.signal_reasons || []).map(formatPublicSignalReason).filter(Boolean);
  const hasChartData = candles.length > 0;
  const foreignAvg = pickForeignAvg(chart?.foreign_avg);
  const foreignAvgSource = chart?.foreign_avg_source || null;

  if (!code) {
    return (
      <>
        <PageMeta title="종목 상세 | K Stock" description="선택한 종목의 공개 차트 요약과 필터값을 확인합니다." />
        <EmptyState title="선택된 종목이 없습니다" description="종목 검색에서 먼저 종목을 선택해 주세요." />
      </>
    );
  }

  return (
    <div className="page-grid">
      <PageMeta title={`${detail?.name || code} 종목 상세 | K Stock`} description={`${detail?.name || code}의 공개 차트 요약과 필터 신호 근거를 확인합니다.`} />
      <Panel title={detail?.name || code} subtitle={detail?.code || code} className="stock-detail-panel">
        <div className="toolbar stock-detail-toolbar">
          <Link to="/scanner">종목 검색으로</Link>
          <StatusBadge tone="info">{labelForSignalState(detail?.signal_state)}</StatusBadge>
        </div>
        {!detail ? (
          <EmptyState title="종목 정보를 불러오는 중" description="검색 결과와 가격 요약을 준비하고 있습니다." />
        ) : (
          <>
            <StockDetailMetricsGrid
              items={[
                { key: "total-score", label: "종합 필터값", value: formatNumber(detail.total_score, 1), accent: true },
                { key: "rs-score", label: "상대 위치", value: formatNumber(detail.rs_score, 1) },
                { key: "industry", label: "분류", value: formatPublicIndustryLabel(detail.group_key) },
                { key: "pattern", label: "차트 유형", value: labelForPattern(detail.pattern_name) },
                {
                  key: "close",
                  label: hasChartData ? "최신 종가" : "가격 자료",
                  value: hasChartData ? formatNumber(latestClose, 0) : "차트 없음",
                },
              ]}
            />
            <StockPriceChart chart={chart} activePeriod={period} onPeriodChange={setPeriod} availableWindows={[60, 120, 240]} />
            <div className="stock-detail-subrail">
              <span>{`구간 ${labelForSignalState(detail.signal_state)}`}</span>
              <span>{`20일선 거리 ${formatNumber(detail.gap20, 2)}`}</span>
              <span>{`60일선 거리 ${formatNumber(detail.gap60, 2)}`}</span>
              <span>{`외국인 평균가 ${formatNumber(foreignAvg, 0)}`}</span>
              <span>
                {foreignAvgSource === "scan_snapshot"
                  ? "외국인 평균가 기준 스냅샷"
                  : foreignAvg != null
                    ? "외국인 평균가 참고값"
                    : "외국인 평균가 기준 없음"}
              </span>
              <span>{`변동성 ${formatNumber(detail.atr, 2)}`}</span>
              {hasChartData ? <span>{`가격 자료 ${formatInteger(candles.length)}개`}</span> : <span>가격 차트 준비 중</span>}
            </div>
            <StockDetailReasonList
              title="필터 근거"
              reasons={publicReasons}
              limit={5}
              emptyTitle="아직 표시할 근거가 없습니다"
              emptyDescription="종목 자료가 있으면 필터값에 반영된 근거를 보여줍니다."
            />
          </>
        )}
      </Panel>
    </div>
  );
}
