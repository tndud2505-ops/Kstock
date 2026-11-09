import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { Navigate, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { PageMeta } from "../../app/PageMeta";
import { fetchLongTermBoard, fetchLongTermTaxonomy } from "../../api/longtermApi";
import { fetchScannerSnapshot, PUBLIC_SCAN_SNAPSHOT_QUERY_KEY } from "../../api/signalsApi";
import { fetchCompanyFinancials } from "../../api/companyFinancials";
import { fetchCompanyFundamentals } from "../../api/companyFundamentals";
import { PublicIndustryWorkspace } from "../../components/PublicIndustryWorkspace";
import { formatPublicIndustryLabel } from "@shared/utils/publicLabels";
import { projectPublicLongTermIndustries } from "../../features/publicLongTermIndustries";
import { normalizeComparisonIndustryKey, resolveComparisonIndustryRoute } from "../../features/publicComparisonIndustry";

export function LongTermPage() {
  const params = useParams();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const requestedIndustry = String(params.industry || searchParams.get("industry") || "").trim();
  const boardQuery = useQuery({ queryKey: ["public", "longterm", "summary"], queryFn: fetchLongTermBoard });
  const taxonomyQuery = useQuery({ queryKey: ["public", "longterm", "taxonomy"], queryFn: fetchLongTermTaxonomy });
  const scannerQuery = useQuery({ queryKey: PUBLIC_SCAN_SNAPSHOT_QUERY_KEY, queryFn: fetchScannerSnapshot });
  const fundamentalsQuery = useQuery({ queryKey: ["public", "company-fundamentals"], queryFn: ({ signal }) => fetchCompanyFundamentals({ signal }), staleTime: 5 * 60 * 1000, retry: false });
  const financialsQuery = useQuery({ queryKey: ["public", "company-financials"], queryFn: ({ signal }) => fetchCompanyFinancials({ signal }), staleTime: 5 * 60 * 1000, retry: false });
  const comparison = useMemo(() => projectPublicLongTermIndustries(boardQuery.data, taxonomyQuery.data, scannerQuery.data?.rows),
    [boardQuery.data, taxonomyQuery.data, scannerQuery.data?.rows]);
  const resolved = requestedIndustry ? resolveComparisonIndustryRoute(requestedIndustry, comparison.taxonomy.industries || []) : null;
  const selectedIndustry = comparison.taxonomy.industries?.find(industry =>
    normalizeComparisonIndustryKey(industry.group_key || industry.industry) === normalizeComparisonIndustryKey(resolved?.key || requestedIndustry));
  const industryLabel = requestedIndustry ? selectedIndustry?.industry || formatPublicIndustryLabel(requestedIndustry) : "";
  const isLoading = boardQuery.isLoading || taxonomyQuery.isLoading || scannerQuery.isLoading;

  if (!isLoading && resolved && normalizeComparisonIndustryKey(resolved.key) !== normalizeComparisonIndustryKey(requestedIndustry)) {
    const nextSearch = new URLSearchParams(searchParams);
    nextSearch.delete("industry");
    nextSearch.delete("stock_page");
    if (resolved.subIndustry) nextSearch.set("sub_industry", resolved.subIndustry);
    return <Navigate replace to={`/longterm/${encodeURIComponent(normalizeComparisonIndustryKey(resolved.key))}${nextSearch.size ? `?${nextSearch}` : ""}`} />;
  }

  return (
    <div className="page-grid">
      <PageMeta
        title={industryLabel ? `${industryLabel} 업종 주식 분석 | K Stock` : "국내 주식 업종 분석 | K Stock"}
        description={industryLabel
          ? `${industryLabel} 업종의 흐름과 종목별 공개 데이터를 비교합니다.`
          : "국내 주식 업종별 흐름과 같은 업종의 종목을 비교합니다."}
        canonicalPath={requestedIndustry ? `/longterm/${requestedIndustry}` : "/longterm"}
      />
      <section className="longterm-route-shell">
        {!isLoading && !scannerQuery.data?.rows?.length ? <p role="status">공식 업종 자료를 불러오지 못해 업종 비교를 숨겼습니다.</p> : <PublicIndustryWorkspace
          board={comparison.board}
          taxonomy={comparison.taxonomy}
          fundamentals={fundamentalsQuery.data}
          fundamentalsLoading={fundamentalsQuery.isLoading}
          financials={financialsQuery.data}
          financialsLoading={financialsQuery.isLoading}
          candidateHrefBuilder={(candidate) => `/stocks/${candidate.code}`}
          isLoading={isLoading}
          selectedIndustry={requestedIndustry || null}
          onSelectIndustry={(industry) => {
            const nextSearch = new URLSearchParams(window.location.search);
            nextSearch.delete("industry");
            const currentIndustry = requestedIndustry ? normalizeComparisonIndustryKey(resolved?.key || requestedIndustry) : null;
            if (industry !== currentIndustry) {
              nextSearch.delete("stock_q");
              nextSearch.delete("sub_industry");
            }
            nextSearch.delete("stock_page");
            navigate(`/longterm${industry ? `/${encodeURIComponent(industry)}` : ""}${nextSearch.size ? `?${nextSearch}` : ""}`);
          }}
        />}
      </section>
    </div>
  );
}
