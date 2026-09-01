import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { StockDetailChartWorkspace } from "@shared/components/StockDetailChartWorkspace";
import type { PublicStockChart, PublicStockDetail } from "@shared/types/publicStocks";
import { useStockRsLeadLagRole } from "../../hooks/useStockRsLeadLagRole";
import {
  addWatchlistItem,
  fetchRsLeadLagIndustry,
  fetchRsLeadLagManifest,
  fetchWatchlist,
  removeWatchlistItem,
} from "../../api/scanApi";
import { fetchStockChart, fetchStockDetail, fetchStockDisclosures } from "../../api/stockApi";
import { fetchAnomalySummary } from "../../api/anomalyApi";
import { useSelectedStockStore } from "../../stores/selectedStockStore";

export function StockDetailPage() {
  const { code = "" } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const [period, setPeriod] = useState(120);
  const queryClient = useQueryClient();
  const { setSelectedStock } = useSelectedStockStore();
  const userId = "default";
  const hasLegacyChartQuery = new URLSearchParams(location.search).get("view") === "chart";

  useEffect(() => {
    if (!hasLegacyChartQuery) return;
    const search = new URLSearchParams(location.search);
    search.delete("view");
    navigate({ pathname: location.pathname, search: search.toString() ? `?${search.toString()}` : "" }, { replace: true, state: location.state });
  }, [hasLegacyChartQuery, location.pathname, location.search, location.state, navigate]);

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
  const disclosureQuery = useQuery({
    queryKey: ["stock", "disclosures", code],
    queryFn: () => fetchStockDisclosures(code),
    enabled: Boolean(code),
    staleTime: 5 * 60 * 1000,
  });
  const anomalyQuery = useQuery({
    queryKey: ["stock", "anomaly", "summary"],
    queryFn: fetchAnomalySummary,
    enabled: Boolean(code),
    staleTime: 5 * 60 * 1000,
  });
  const watchlistQuery = useQuery({
    queryKey: ["scan", "watchlist", userId],
    queryFn: () => fetchWatchlist(userId),
  });

  const detail = detailQuery.data;
  const stockSnapshot = detailQuery.data as unknown as { scanned_at?: unknown } | undefined;
  const stockScannedAt = typeof stockSnapshot?.scanned_at === "string" ? stockSnapshot.scanned_at : null;
  const { summary: rsRoleSummary } = useStockRsLeadLagRole({
    code,
    stockScannedAt,
    fetchManifest: fetchRsLeadLagManifest,
    fetchIndustry: fetchRsLeadLagIndustry,
    enabled: Boolean(code),
    queryScope: "operator-public-safe",
  });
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

  const exitDetail = () => navigate("/scanner");
  const stockDetail = detail as unknown as PublicStockDetail | null | undefined;
  const stockChart = chartQuery.data as unknown as PublicStockChart | null | undefined;

  return (
    <StockDetailChartWorkspace
      code={code}
      detailData={stockDetail}
      detailError={detailQuery.isError}
      chart={stockChart}
      disclosures={disclosureQuery.data?.disclosures || []}
      anomalySummary={anomalyQuery.data}
      rsRoleSummary={rsRoleSummary}
      activePeriod={period}
      onPeriodChange={setPeriod}
      onExit={exitDetail}
      actions={
        <div className="inline-actions">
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
          <Link to="/scanner" className="soft-button">검색으로</Link>
        </div>
      }
    />
  );
}
