import { useQuery } from "@tanstack/react-query";
import { PageMeta } from "../../app/PageMeta";
import { fetchScannerSnapshot } from "../../api/signalsApi";
import { RsLeaderboardWorkspace } from "@shared/components/RsLeaderboardWorkspace";

export function RsLeaderboardPage() {
  const snapshotQuery = useQuery({
    queryKey: ["public", "rs", "snapshot"],
    queryFn: fetchScannerSnapshot,
  });

  return (
    <div className="page-grid">
      <PageMeta
        title="RS 리더보드 | K Stock"
        description="상대강도 상위 종목, 업종 리더, 후발 강세 후보를 한 화면에서 확인합니다."
      />
      <RsLeaderboardWorkspace
        rows={snapshotQuery.data?.rows ?? []}
        snapshotMeta={snapshotQuery.data?.snapshot ?? null}
        isLoading={snapshotQuery.isLoading}
        detailHrefBuilder={(row) => `/stocks/${row.code}`}
      />
    </div>
  );
}
