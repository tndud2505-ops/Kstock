import { useQuery } from "@tanstack/react-query";
import { PageMeta } from "../app/PageMeta";
import { fetchLongTermBoard, fetchLongTermTaxonomy } from "../api/longtermApi";
import { fetchScannerSnapshot } from "../api/signalsApi";
import { LongTermPublicOverview } from "@shared/components/LongTermPublicOverview";
import { normalizePublicLongTermBoard, normalizePublicLongTermTaxonomy } from "@shared/adapters/publicReadModels";

export function LongTermPage() {
  const boardQuery = useQuery({ queryKey: ["public", "longterm", "summary"], queryFn: fetchLongTermBoard });
  const taxonomyQuery = useQuery({ queryKey: ["public", "longterm", "taxonomy"], queryFn: fetchLongTermTaxonomy });
  const scannerQuery = useQuery({ queryKey: ["public", "scan", "snapshot"], queryFn: fetchScannerSnapshot });
  const board = normalizePublicLongTermBoard(boardQuery.data);
  const taxonomy = normalizePublicLongTermTaxonomy(taxonomyQuery.data);

  return (
    <div className="page-grid">
      <PageMeta
        title="산업군 리서치 | K Stock"
        description="산업군별 장기 흐름을 전체 대비 초과수익, 최근 지속강도, 업종 내 상대순위 기준으로 비교합니다."
      />
      <LongTermPublicOverview
        board={board}
        taxonomy={taxonomy}
        scannerRows={scannerQuery.data?.rows || []}
        contextLabel="공개 리서치 요약"
        candidateHrefBuilder={(candidate) => `/stocks/${candidate.code}`}
        showSnapshotStrip={false}
        showFreshnessHint={false}
        showCandidatePreview={false}
        showThemePreview={false}
        showIndustryExplorer
      />
    </div>
  );
}
