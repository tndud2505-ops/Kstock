import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import { PageMeta } from "../../app/PageMeta";
import { fetchScannerSnapshot, PUBLIC_SCAN_SNAPSHOT_QUERY_KEY } from "../../api/signalsApi";
import { DailyLeadLagWorkspace } from "@shared/components/DailyLeadLagWorkspace";
import { publicIndustryKey } from "../../features/publicIndustry";
import { fetchStockChart } from "../../api/stocksApi";
import "../../styles/leadLagEvidence.css";

export function RsLeaderboardPage() {
  const [params] = useSearchParams();
  const queryClient = useQueryClient();
  const loadChart = useCallback((code: string, period = 180) => queryClient.fetchQuery({ queryKey: ["public", "lead-lag-chart", code, period], queryFn: () => fetchStockChart(code, period), staleTime: 300_000 }), [queryClient]);
  const snapshot = useQuery({ queryKey: PUBLIC_SCAN_SNAPSHOT_QUERY_KEY, queryFn: fetchScannerSnapshot, retry: false });
  const rows = useMemo(() => (snapshot.data?.rows || []).map(row => ({ ...row, group_key: publicIndustryKey(row) })), [snapshot.data?.rows]);
  return <div className="page-grid">
    <PageMeta title="선행·후행 | K Stock" description="선행주와 후행주, 관찰 시차와 현재 반응 단계를 함께 보여주는 일봉 관계표입니다." />
    <DailyLeadLagWorkspace rows={rows} loadChart={loadChart} initialSearch={params.get("q") ?? ""} isLoading={snapshot.isFetching && !snapshot.data} error={snapshot.isError} onRetry={() => { void snapshot.refetch(); }} />
  </div>;
}
