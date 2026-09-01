import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { PageGuidePanel } from "@shared/components/PageGuidePanel";
import { RsLeadLagWorkspace } from "@shared/components/RsLeadLagWorkspace";
import type { RsLeadLagIndustryDetail } from "@shared/types/rsLeadLag";
import { fetchSnapshotMeta } from "../../api/kiwoomApi";
import { fetchRsLeadLagIndustry, fetchRsLeadLagManifest } from "../../api/scanApi";

export function RsLeaderboardPage() {
  const queryClient = useQueryClient();
  const [industryDetails, setIndustryDetails] = useState<Record<string, RsLeadLagIndustryDetail>>({});
  const [loadingIndustryKey, setLoadingIndustryKey] = useState<string | null>(null);
  const snapshotQuery = useQuery({ queryKey: ["scan", "snapshot"], queryFn: fetchSnapshotMeta });
  const manifestQuery = useQuery({
    queryKey: ["scan", "rs", "lead-lag", "manifest"],
    queryFn: fetchRsLeadLagManifest,
    retry: false,
  });

  async function requestIndustryDetail(industryKey: string) {
    if (industryDetails[industryKey] || loadingIndustryKey === industryKey) return;
    setLoadingIndustryKey(industryKey);
    try {
      const detail = await queryClient.fetchQuery({
        queryKey: ["scan", "rs", "lead-lag", "industry", industryKey],
        queryFn: () => fetchRsLeadLagIndustry(industryKey),
        staleTime: Infinity,
      });
      setIndustryDetails((current) => ({ ...current, [industryKey]: detail }));
    } finally {
      setLoadingIndustryKey((current) => current === industryKey ? null : current);
    }
  }

  const snapshot = snapshotQuery.data;
  return (
    <div className="page-grid">
      <PageGuidePanel
        guideId="rs"
        renderLink={({ to, className, children }) => <Link to={to} className={className}>{children}</Link>}
      />
      <RsLeadLagWorkspace
        manifest={manifestQuery.data ?? null}
        industryDetails={industryDetails}
        isLoading={manifestQuery.isLoading || snapshotQuery.isLoading}
        loadingIndustryKey={loadingIndustryKey}
        expectedIdentity={{
          asOfDate: String(snapshot?.scanned_at || "").slice(0, 10) || undefined,
          universeFingerprint: snapshot?.universe_fingerprint || undefined,
        }}
        detailHrefBuilder={(code) => `/stocks/${code}`}
        onRequestIndustryDetail={(industryKey) => void requestIndustryDetail(industryKey)}
      />
    </div>
  );
}
