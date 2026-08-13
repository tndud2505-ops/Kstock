import { useQuery } from "@tanstack/react-query";
import { useParams, useSearchParams } from "react-router-dom";
import { PageMeta } from "../../app/PageMeta";
import { fetchLongTermBoard, fetchLongTermTaxonomy } from "../../api/longtermApi";
import { fetchScannerSnapshot, PUBLIC_SCAN_SNAPSHOT_QUERY_KEY } from "../../api/signalsApi";
import { LongTermStockWorkspace } from "@shared/components/LongTermStockWorkspace";
// autoSelectFirst={false}

export function LongTermPage() {
  const params = useParams();
  const [searchParams] = useSearchParams();
  const requestedIndustry = String(params.industry || searchParams.get("industry") || "").trim();
  const boardQuery = useQuery({ queryKey: ["public", "longterm", "summary"], queryFn: fetchLongTermBoard });
  const taxonomyQuery = useQuery({ queryKey: ["public", "longterm", "taxonomy"], queryFn: fetchLongTermTaxonomy });
  const scannerQuery = useQuery({ queryKey: PUBLIC_SCAN_SNAPSHOT_QUERY_KEY, queryFn: fetchScannerSnapshot });
  const isLoading = boardQuery.isLoading || taxonomyQuery.isLoading;

  return (
    <div className="page-grid">
      <PageMeta
        title="산업군 분석 | K Stock"
        description="산업군 흐름을 고르고 같은 화면에서 개별 종목을 비교합니다."
      />
      <h1 className="longterm-mobile-page-title">산업군</h1>
      <section className="longterm-route-shell">
        <LongTermStockWorkspace
          board={boardQuery.data}
          taxonomy={taxonomyQuery.data}
          scannerSnapshotAt={scannerQuery.data?.snapshot?.scanned_at || null}
          candidateHrefBuilder={(candidate) => `/stocks/${candidate.code}`}
          isLoading={isLoading}
          selectedIndustry={requestedIndustry || null}
          autoSelectFirstIndustry={false}
          showSnapshotTimestamp={false}
          publicControls
        />
      </section>
    </div>
  );
}
