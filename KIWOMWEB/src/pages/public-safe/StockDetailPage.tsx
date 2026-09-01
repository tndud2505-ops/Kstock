import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { PublicStockDetailWorkspace } from "@shared/components/PublicStockDetailWorkspace";
import { hasStockEventEvidence, StockEventEvidence } from "../../components/StockEventEvidence";
import { addWatchlistItem, fetchWatchlist, removeWatchlistItem } from "../../api/scanApi";
import { fetchStockChart, fetchStockDetail } from "../../api/stockApi";
import { useSelectedStockStore } from "../../stores/selectedStockStore";

export function StockDetailPage() {
  const { code = "" } = useParams();
  const [period, setPeriod] = useState(120);
  const queryClient = useQueryClient();
  const { setSelectedStock } = useSelectedStockStore();
  const userId = "default";

  const detailQuery = useQuery({
    queryKey: ["stock", "detail", code],
    queryFn: () => fetchStockDetail(code),
    enabled: Boolean(code),
  });
  const chartQuery = useQuery({
    queryKey: ["stock", "chart", code, period],
    queryFn: () => fetchStockChart(code, period),
    enabled: Boolean(code),
  });
  const watchlistQuery = useQuery({
    queryKey: ["scan", "watchlist", userId],
    queryFn: () => fetchWatchlist(userId),
  });

  const detail = detailQuery.data;
  const watchlistCodes = useMemo(
    () => new Set((watchlistQuery.data?.items ?? []).map((item) => item.code)),
    [watchlistQuery.data],
  );
  const inWatchlist = code ? watchlistCodes.has(code) : false;

  useEffect(() => {
    if (detail?.code) {
      setSelectedStock({ code: detail.code, name: detail.name, source: "deep-link" });
    }
  }, [detail?.code, detail?.name, setSelectedStock]);

  const watchlistMutation = useMutation({
    mutationFn: async () => {
      if (!detail?.code) return;
      if (inWatchlist) {
        await removeWatchlistItem(userId, detail.code);
      } else {
        await addWatchlistItem(userId, detail.code, detail.name || detail.code);
      }
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["scan", "watchlist", userId] });
    },
  });

  return (
    <PublicStockDetailWorkspace
      code={code}
      detailData={detailQuery.data}
      detailError={detailQuery.isError}
      chart={chartQuery.data}
      activePeriod={period}
      onPeriodChange={setPeriod}
      eventEvidence={hasStockEventEvidence(detailQuery.data)
        ? (variant) => <StockEventEvidence detailData={detailQuery.data} variant={variant} />
        : undefined}
      mobileEvidenceLabel="뉴스·공시·필터 근거"
      actions={
        <div className="inline-actions">
          <Link to="/scanner" className="soft-button">
            스캔으로
          </Link>
          <button
            type="button"
            className={`star-button${inWatchlist ? " is-active" : ""}`}
            onClick={() => watchlistMutation.mutate()}
            disabled={watchlistMutation.isPending || !detail?.code}
            aria-pressed={inWatchlist}
            aria-label={inWatchlist ? "관심종목에서 제거" : "관심종목에 추가"}
          >
            *
          </button>
        </div>
      }
    />
  );
}
