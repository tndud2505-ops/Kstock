import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { PageMeta } from "../app/PageMeta";
import { fetchLongTermBoard, fetchLongTermTaxonomy } from "../api/longtermApi";
import { fetchScannerSnapshot } from "../api/signalsApi";
import { LongTermPublicOverview } from "@shared/components/LongTermPublicOverview";
import { normalizePublicLongTermBoard, normalizePublicLongTermTaxonomy } from "@shared/adapters/publicReadModels";
import { formatInteger } from "@shared/utils/formatters";

function countByBucket(bucket: string, buckets: Array<string | null | undefined>) {
  return buckets.filter((item) => item === bucket).length;
}

export function LongTermPage() {
  const boardQuery = useQuery({ queryKey: ["public", "longterm", "summary"], queryFn: fetchLongTermBoard });
  const taxonomyQuery = useQuery({ queryKey: ["public", "longterm", "taxonomy"], queryFn: fetchLongTermTaxonomy });
  const scannerQuery = useQuery({ queryKey: ["public", "scan", "snapshot"], queryFn: fetchScannerSnapshot });
  const board = normalizePublicLongTermBoard(boardQuery.data);
  const taxonomy = normalizePublicLongTermTaxonomy(taxonomyQuery.data);
  const buckets = useMemo(() => (board.candidates || []).map((candidate) => candidate.review_bucket), [board.candidates]);
  const industryCount = taxonomy.industries?.length || 0;
  const candidateCount = board.candidates?.length || 0;
  const reviewReadyCount = countByBucket("core_review", buckets) + countByBucket("watch_review", buckets);
  const needsCheckCount = countByBucket("risk_review", buckets) + countByBucket("data_check", buckets);

  return (
    <div className="page-grid">
      <PageMeta
        title="산업군 리서치 | K Stock"
        description="산업군별 장기 흐름, 후보군, 기간별 변화율, 대표 종목을 공개 리서치 관점에서 비교합니다."
      />
      <section className="page-intro">
        <div>
          <p className="eyebrow">산업군 리서치</p>
          <h2>산업군 흐름과 장기 후보를 같은 기준으로 봅니다.</h2>
          <p className="page-copy">3개월, 6개월, 12개월 흐름과 후보 종목을 함께 비교합니다. 이 화면은 리서치 전용이며 주문 기능과 연결되지 않습니다.</p>
        </div>
        <div className="hero-stats" aria-label="산업군 리서치 요약">
          <div>
            <span>산업군</span>
            <strong>{formatInteger(industryCount)}</strong>
          </div>
          <div>
            <span>후보</span>
            <strong>{formatInteger(candidateCount)}</strong>
          </div>
          <div>
            <span>검토 후보</span>
            <strong>{formatInteger(reviewReadyCount)}</strong>
          </div>
          <div>
            <span>확인 필요</span>
            <strong>{formatInteger(needsCheckCount)}</strong>
          </div>
        </div>
      </section>

      <LongTermPublicOverview
        board={board}
        taxonomy={taxonomy}
        scannerRows={scannerQuery.data?.rows || []}
        contextLabel="공개 리서치 요약"
        candidateHrefBuilder={(candidate) => `/stocks/${candidate.code}`}
        candidateLimit={8}
        themeLimit={8}
        showIndustryExplorer
      />
    </div>
  );
}
