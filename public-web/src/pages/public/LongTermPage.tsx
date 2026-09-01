import { useQuery } from "@tanstack/react-query";
import { useParams, useSearchParams } from "react-router-dom";
import { PageMeta } from "../../app/PageMeta";
import { fetchLongTermBoard, fetchLongTermTaxonomy } from "../../api/longtermApi";
import { fetchScannerSnapshot, PUBLIC_SCAN_SNAPSHOT_QUERY_KEY } from "../../api/signalsApi";
import { LongTermStockWorkspace } from "@shared/components/LongTermStockWorkspace";
import { formatPublicIndustryLabel } from "@shared/utils/publicLabels";

export function LongTermPage() {
  const params = useParams();
  const [searchParams] = useSearchParams();
  const requestedIndustry = String(params.industry || searchParams.get("industry") || "").trim();
  const industryLabel = requestedIndustry ? formatPublicIndustryLabel(requestedIndustry) : null;
  const boardQuery = useQuery({ queryKey: ["public", "longterm", "summary"], queryFn: fetchLongTermBoard });
  const taxonomyQuery = useQuery({ queryKey: ["public", "longterm", "taxonomy"], queryFn: fetchLongTermTaxonomy });
  const scannerQuery = useQuery({ queryKey: PUBLIC_SCAN_SNAPSHOT_QUERY_KEY, queryFn: fetchScannerSnapshot });
  const isLoading = boardQuery.isLoading || taxonomyQuery.isLoading;

  return (
    <div className="page-grid">
      <PageMeta
        title={industryLabel ? `${industryLabel} 업종 주식 분석 | K Stock` : "국내 주식 업종 분석 | K Stock"}
        description={industryLabel
          ? `${industryLabel} 업종의 국내 주식 흐름과 종목별 상대 수익률을 공개 데이터 기준으로 비교합니다.`
          : "국내 주식 업종별 흐름과 전환 상태를 비교하고, 같은 업종의 종목을 공개 데이터 기준으로 확인합니다."}
      />
      <section className="page-intro longterm-seo-intro" aria-labelledby="longterm-seo-title">
        <div>
          <p className="eyebrow">K Stock 산업군 연구</p>
          <h1 id="longterm-seo-title">국내 주식 업종 분석</h1>
          <p className="seo-page-description">
            국내 주식 업종별 수익률 흐름과 전환 상태를 비교하고, 업종 안의 종목을 공개 스냅샷 기준으로 확인합니다.
          </p>
        </div>
      </section>
      <section className="longterm-route-shell">
        <LongTermStockWorkspace
          board={boardQuery.data}
          taxonomy={taxonomyQuery.data}
          scannerSnapshotAt={scannerQuery.data?.snapshot?.scanned_at || null}
          candidateHrefBuilder={(candidate) => `/stocks/${candidate.code}`}
          isLoading={isLoading}
          selectedIndustry={requestedIndustry || null}
          autoSelectFirstIndustry={!requestedIndustry}
          showSnapshotTimestamp={false}
          publicControls
        />
      </section>
    </div>
  );
}
