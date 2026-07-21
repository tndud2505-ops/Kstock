import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { PageMeta } from "../../app/PageMeta";
import { fetchScannerSnapshot } from "../../api/signalsApi";
import { RsLeaderboardWorkspace } from "@shared/components/RsLeaderboardWorkspace";

export function RsLeaderboardPage() {
  const [searchParams] = useSearchParams();
  const initialSearch = String(searchParams.get("q") || "").trim();
  const snapshotQuery = useQuery({
    queryKey: ["public", "rs", "snapshot"],
    queryFn: fetchScannerSnapshot,
  });

  return (
    <div className="page-grid">
      <PageMeta
        title="업종 리더보드 | K Stock"
        description="업종별 리더, 리더 대비 갭, 움직임 유사도, 추세 상태를 한 화면에서 확인합니다."
      />
      <RsLeaderboardWorkspace
        rows={snapshotQuery.data?.rows ?? []}
        snapshotMeta={snapshotQuery.data?.snapshot ?? null}
        isLoading={snapshotQuery.isLoading}
        initialSearch={initialSearch}
        detailHrefBuilder={(row) => `/stocks/${row.code}`}
      />
    </div>
  );
}
