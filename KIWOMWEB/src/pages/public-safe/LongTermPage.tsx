import { useQuery } from "@tanstack/react-query";
import { useParams, useSearchParams } from "react-router-dom";
import { fetchLongTermBoard, fetchLongTermTaxonomy } from "../../api/longtermApi";
import { fetchAllSignals } from "../../api/scanApi";
import { normalizePublicLongTermTaxonomy } from "@shared/adapters/publicReadModels";
import { LongTermStockWorkspace } from "@shared/components/LongTermStockWorkspace";
import type { PublicLongTermTaxonomy } from "@shared/types/publicLongterm";

export function LongTermPage() {
  const params = useParams();
  const [searchParams] = useSearchParams();
  const requestedIndustry = String(params.industry || searchParams.get("industry") || "").trim();
  const boardQuery = useQuery({ queryKey: ["local", "longterm", "summary"], queryFn: fetchLongTermBoard });
  const taxonomyQuery = useQuery({ queryKey: ["local", "longterm", "taxonomy"], queryFn: fetchLongTermTaxonomy });
  const scannerQuery = useQuery({
    queryKey: ["local", "scan", "results"],
    queryFn: fetchAllSignals,
  });
  const taxonomy = normalizePublicLongTermTaxonomy((taxonomyQuery.data ?? null) as Partial<PublicLongTermTaxonomy> | null);
  const isLoading = boardQuery.isLoading || taxonomyQuery.isLoading;
  const scannerSnapshotAt = scannerQuery.data?.[0]?.scanned_at || boardQuery.data?.snapshot_scanned_at || null;

  return (
    <div className="page-grid">
      <section className="longterm-route-shell">
        <LongTermStockWorkspace
          board={boardQuery.data}
          taxonomy={taxonomy}
          scannerSnapshotAt={scannerSnapshotAt}
          candidateHrefBuilder={(candidate) => `/stocks/${candidate.code}`}
          isLoading={isLoading}
          selectedIndustry={requestedIndustry || null}
        />
      </section>
    </div>
  );
}
