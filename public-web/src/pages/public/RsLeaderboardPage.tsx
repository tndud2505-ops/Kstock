import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { PageMeta } from "../../app/PageMeta";
import { fetchScannerSnapshot, PUBLIC_SCAN_SNAPSHOT_QUERY_KEY } from "../../api/signalsApi";
import { DailyLeadLagWorkspace } from "@shared/components/DailyLeadLagWorkspace";

export function RsLeaderboardPage() {
  const [params] = useSearchParams();
  const snapshot = useQuery({ queryKey: PUBLIC_SCAN_SNAPSHOT_QUERY_KEY, queryFn: fetchScannerSnapshot, retry: false });
  return <div className="page-grid">
    <PageMeta title="선행·후행 | K Stock" description="업종조정 수익률과 1~5거래일 시차로 계산한 일봉 기반 선행·후행 점수입니다." />
    <DailyLeadLagWorkspace rows={snapshot.data?.rows ?? []} initialSearch={params.get("q") ?? ""} isLoading={snapshot.isLoading} error={snapshot.isError} />
  </div>;
}
