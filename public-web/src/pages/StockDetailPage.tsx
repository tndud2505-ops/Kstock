import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { fetchStockChart, fetchStockDetail } from "../api/stocksApi";
import { PublicPriceChart } from "../components/PublicPriceChart";
import { EmptyState } from "@shared/components/EmptyState";
import { Panel } from "@shared/components/Panel";
import { StockDetailMetricsGrid } from "@shared/components/StockDetailMetricsGrid";
import { StockDetailReasonList } from "@shared/components/StockDetailReasonList";
import { StatusBadge } from "@shared/components/StatusBadge";
import { normalizePublicStockDetail } from "@shared/adapters/publicReadModels";
import { formatInteger, formatNumber } from "@shared/utils/formatters";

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
  const latestClose = chartQuery.data?.candles?.length ? chartQuery.data.candles[chartQuery.data.candles.length - 1]?.close ?? null : null;

  if (!code) {
    return <EmptyState title="No stock selected" description="Choose a stock from the public scanner first." />;
  }

  return (
    <div className="page-grid">
      <Panel title={detail?.name || code} subtitle={detail?.code || code}>
        <div className="toolbar">
          <Link to="/scanner">Back to scanner</Link>
          <StatusBadge tone="info">{detail?.signal_state || "READ_ONLY"}</StatusBadge>
        </div>
        {!detail ? (
          <EmptyState title="Loading stock detail" description="This public page does not include watchlist or trading actions." />
        ) : (
          <>
            <StockDetailMetricsGrid
              items={[
                { key: "total-score", label: "Total score", value: formatNumber(detail.total_score, 1), accent: true },
                { key: "rs-score", label: "RS score", value: formatNumber(detail.rs_score, 1) },
                { key: "pattern", label: "Pattern", value: detail.pattern_name || "--" },
                { key: "close", label: "Last close", value: formatNumber(latestClose, 0) },
              ]}
            />
            <PublicPriceChart chart={chartQuery.data} activePeriod={period} onPeriodChange={setPeriod} />
            <div className="subrail">
              <span>{`MA status ${detail.ma_status || "--"}`}</span>
              <span>{`Gap20 ${formatNumber(detail.gap20, 2)}`}</span>
              <span>{`Gap60 ${formatNumber(detail.gap60, 2)}`}</span>
              <span>{`ATR ${formatNumber(detail.atr, 2)}`}</span>
              <span>{`Candles ${formatInteger(chartQuery.data?.candles?.length ?? 0)}`}</span>
            </div>
            <StockDetailReasonList
              title="Signal reasons"
              reasons={detail.signal_reasons}
              limit={5}
              emptyTitle="No public signal reasons yet"
              emptyDescription="This public page only keeps the read-only stock summary."
            />
          </>
        )}
      </Panel>
    </div>
  );
}
