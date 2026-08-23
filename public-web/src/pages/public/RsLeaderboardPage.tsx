import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { PageMeta } from "../../app/PageMeta";
import { fetchScannerSnapshot, PUBLIC_SCAN_SNAPSHOT_QUERY_KEY } from "../../api/signalsApi";
import { loadStaticParameterDefaults } from "../../api/staticFallback";
import { RsLeaderboardWorkspace } from "@shared/components/RsLeaderboardWorkspace";
import {
  DEFAULT_RS_SCORE_SETTINGS,
  normalizeRsScoreSettings,
} from "@shared/utils/rsScoreSettings";

export function RsLeaderboardPage() {
  const [searchParams] = useSearchParams();
  const initialSearch = String(searchParams.get("q") || "").trim();
  const snapshotQuery = useQuery({
    queryKey: PUBLIC_SCAN_SNAPSHOT_QUERY_KEY,
    queryFn: fetchScannerSnapshot,
  });
  const parameterDefaultsQuery = useQuery({
    queryKey: ["public", "parameter-defaults"],
    queryFn: loadStaticParameterDefaults,
    staleTime: Infinity,
    retry: false,
  });
  const deployedRsDefaults = useMemo(
    () => normalizeRsScoreSettings({
      gapWeight: parameterDefaultsQuery.data?.shortterm.score.rs?.gap_weight
        ?? DEFAULT_RS_SCORE_SETTINGS.gapWeight,
      similarityWeight: parameterDefaultsQuery.data?.shortterm.score.rs?.similarity_weight
        ?? DEFAULT_RS_SCORE_SETTINGS.similarityWeight,
      scoreMax: parameterDefaultsQuery.data?.shortterm.score.rs?.score_max
        ?? DEFAULT_RS_SCORE_SETTINGS.scoreMax,
    }),
    [
      parameterDefaultsQuery.data?.shortterm.score.rs?.gap_weight,
      parameterDefaultsQuery.data?.shortterm.score.rs?.similarity_weight,
      parameterDefaultsQuery.data?.shortterm.score.rs?.score_max,
    ],
  );

  return (
    <div className="page-grid">
      <PageMeta
        title="업종 리더보드 | K Stock"
        description="업종별 리더와 20일 수익률 격차, 리더 일간수익률 상관을 한 화면에서 확인합니다."
      />
      <RsLeaderboardWorkspace
        rows={snapshotQuery.data?.rows ?? []}
        snapshotMeta={snapshotQuery.data?.snapshot ?? null}
        isLoading={snapshotQuery.isLoading}
        initialSearch={initialSearch}
        defaultRsSettings={deployedRsDefaults}
        detailHrefBuilder={(row) => `/stocks/${row.code}`}
        scannerHrefBuilder={(groupKey) => `/?industry=${encodeURIComponent(groupKey)}&sort=rs_score`}
        showSnapshotTimestamp={false}
        publicControls
      />
    </div>
  );
}
