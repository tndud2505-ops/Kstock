import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { PageMeta } from "../../app/PageMeta";
import { fetchScannerSnapshot, PUBLIC_SCAN_SNAPSHOT_QUERY_KEY } from "../../api/signalsApi";
import { DailyLeadLagWorkspace } from "@shared/components/DailyLeadLagWorkspace";

export function RsLeaderboardPage() {
  const [params] = useSearchParams();
  const snapshot = useQuery({ queryKey: PUBLIC_SCAN_SNAPSHOT_QUERY_KEY, queryFn: fetchScannerSnapshot, retry: false });
  return <div className="page-grid">
    <PageMeta title="선행·후행 | K Stock" description="선행주와 후행주, 관찰 시차와 현재 반응 단계를 함께 보여주는 일봉 관계표입니다." />
    <DailyLeadLagWorkspace rows={snapshot.data?.rows ?? []} initialSearch={params.get("q") ?? ""} isLoading={snapshot.isFetching && !snapshot.data} error={snapshot.isError} onRetry={() => { void snapshot.refetch(); }} />
  </div>;
}
