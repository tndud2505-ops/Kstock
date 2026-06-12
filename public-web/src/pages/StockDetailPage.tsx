import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { fetchStockChart, fetchStockDetail } from "../api/stocksApi";
import { PublicPriceChart } from "../components/PublicPriceChart";
import { PreviewLimitBanner } from "../components/PreviewLimitBanner";
import { UpgradePrompt } from "../components/UpgradePrompt";
import { FREE_PREVIEW_LIMITS } from "../config/monetization";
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
  const reasonCount = detail?.signal_reasons?.filter(Boolean).length ?? 0;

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
            <section className="operator-compare-strip" aria-label="Symbol review">
              <div>
                <p className="eyebrow">Symbol review</p>
                <strong>{detail.name || detail.code}</strong>
                <span>{`${detail.code} · ${detail.signal_state || "READ_ONLY"}`}</span>
              </div>
              <div>
                <p className="eyebrow">Reason depth</p>
                <strong>{`${Math.min(reasonCount, FREE_PREVIEW_LIMITS.stockReasons)} / ${reasonCount}`}</strong>
                <span>{reasonCount > FREE_PREVIEW_LIMITS.stockReasons ? "More reasons are reserved for deeper review." : "All public reasons are visible."}</span>
              </div>
              <div>
                <p className="eyebrow">Boundary</p>
                <strong>Read-only</strong>
                <span>No account, watchlist, or broker-session actions.</span>
              </div>
            </section>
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
              limit={FREE_PREVIEW_LIMITS.stockReasons}
              emptyTitle="No public signal reasons yet"
              emptyDescription="This public page only keeps the read-only stock summary."
            />
            <PreviewLimitBanner
              visibleCount={Math.min(reasonCount, FREE_PREVIEW_LIMITS.stockReasons)}
              totalCount={reasonCount}
              label="Reason preview limit"
            />
            <UpgradePrompt
              compact={reasonCount <= FREE_PREVIEW_LIMITS.stockReasons}
              title="Go deeper on this symbol"
              description="The free page shows the quick read. Pro is for fuller reason stacks and broader review context around each symbol."
              bullets={["More signal reasons", "Richer review context", "Deeper symbol inspection flow"]}
            />
          </>
        )}
      </Panel>
    </div>
  );
}
