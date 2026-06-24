import { useQuery } from "@tanstack/react-query";
import { PageMeta } from "../../app/PageMeta";
import { fetchLongTermBoard, fetchLongTermTaxonomy } from "../../api/longtermApi";
import { fetchScannerSnapshot } from "../../api/signalsApi";
import { LongTermPublicOverview } from "@shared/components/LongTermPublicOverview";
import { normalizePublicLongTermBoard, normalizePublicLongTermTaxonomy } from "@shared/adapters/publicReadModels";

export function LongTermPage() {
  const boardQuery = useQuery({ queryKey: ["public", "longterm", "summary"], queryFn: fetchLongTermBoard });
  const taxonomyQuery = useQuery({ queryKey: ["public", "longterm", "taxonomy"], queryFn: fetchLongTermTaxonomy });
  const scannerQuery = useQuery({ queryKey: ["public", "scan", "snapshot"], queryFn: fetchScannerSnapshot });
  const board = normalizePublicLongTermBoard(boardQuery.data);
  const taxonomy = normalizePublicLongTermTaxonomy(taxonomyQuery.data);
  const isLoading = boardQuery.isLoading || taxonomyQuery.isLoading;

  return (
    <div className="page-grid">
      <PageMeta
        title="산업군 리서치 | K Stock"
        description="산업군의 5D·1M 조기 회복 신호와 3M·6M·12M 국면, 최근 지속성, 산업 전환, 선두 비율·종목 수를 보고 선택한 산업의 종목을 아래에서 이어서 비교합니다."
      />
      <LongTermPublicOverview
        board={board}
        taxonomy={taxonomy}
        scannerRows={scannerQuery.data?.rows || []}
        scannerSnapshotAt={scannerQuery.data?.snapshot?.scanned_at || null}
        contextLabel="공개 리서치 요약"
        candidateHrefBuilder={(candidate) => `/stocks/${candidate.code}`}
        showSnapshotStrip={false}
        showFreshnessHint={false}
        showCandidatePreview={false}
        showThemePreview={false}
        showIndustryExplorer
        isLoading={isLoading}
      />
    </div>
  );
}
