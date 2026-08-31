import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { PageMeta } from "../../app/PageMeta";
import {
  fetchRsLeadLagIndustry,
  fetchRsLeadLagManifest,
  fetchScannerSnapshot,
  PUBLIC_SCAN_SNAPSHOT_QUERY_KEY,
} from "../../api/signalsApi";
import { RsLeadLagWorkspace } from "@shared/components/RsLeadLagWorkspace";
import type { RsLeadLagIndustryDetail } from "@shared/types/rsLeadLag";

export function RsLeaderboardPage() {
  const queryClient = useQueryClient();
  const [industryDetails, setIndustryDetails] = useState<Record<string, RsLeadLagIndustryDetail>>({});
  const [loadingIndustryKey, setLoadingIndustryKey] = useState<string | null>(null);
  const snapshotQuery = useQuery({
    queryKey: PUBLIC_SCAN_SNAPSHOT_QUERY_KEY,
    queryFn: fetchScannerSnapshot,
  });
  const manifestQuery = useQuery({
    queryKey: ["public", "rs", "lead-lag", "manifest"],
    queryFn: fetchRsLeadLagManifest,
    retry: false,
  });

  async function requestIndustryDetail(industryKey: string) {
    if (industryDetails[industryKey] || loadingIndustryKey === industryKey) return;
    setLoadingIndustryKey(industryKey);
    try {
      const detail = await queryClient.fetchQuery({
        queryKey: ["public", "rs", "lead-lag", "industry", industryKey],
        queryFn: () => fetchRsLeadLagIndustry(industryKey),
        staleTime: Infinity,
      });
      setIndustryDetails((current) => ({ ...current, [industryKey]: detail }));
    } finally {
      setLoadingIndustryKey((current) => current === industryKey ? null : current);
    }
  }

  const snapshotMeta = snapshotQuery.data?.snapshot;
  const snapshotAsOfDate = String(snapshotMeta?.scanned_at || "").slice(0, 10) || undefined;
  const universeFingerprint = snapshotMeta?.membership_fingerprint
    || snapshotMeta?.universe_fingerprint
    || undefined;

  return (
    <div className="page-grid">
      <PageMeta
        title="선후행주 분석 | K Stock"
        description="업종 안에서 시차상관과 3일 누적초과수익률(CAR)이 반복된 선행 종목과 후행 후보를 비교합니다."
      />
      <h1 className="rs-mobile-page-title">선후행주 분석</h1>
      <RsLeadLagWorkspace
        manifest={manifestQuery.data ?? null}
        industryDetails={industryDetails}
        isLoading={manifestQuery.isLoading || snapshotQuery.isLoading}
        loadingIndustryKey={loadingIndustryKey}
        expectedIdentity={{ asOfDate: snapshotAsOfDate, universeFingerprint }}
        detailHrefBuilder={(code) => `/stocks/${code}`}
        onRequestIndustryDetail={(industryKey) => void requestIndustryDetail(industryKey)}
        showSettings={false}
      />
    </div>
  );
}
