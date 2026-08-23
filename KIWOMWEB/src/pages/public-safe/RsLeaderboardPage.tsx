import { useQuery } from "@tanstack/react-query";
import { PageGuidePanel } from "@shared/components/PageGuidePanel";
import { Link, useSearchParams } from "react-router-dom";
import { fetchSnapshotMeta } from "../../api/kiwoomApi";
import { fetchAllSignals } from "../../api/scanApi";
import type { SignalRow } from "../../types/scan";
import { RsLeaderboardWorkspace } from "@shared/components/RsLeaderboardWorkspace";
import type { PublicSignalRow } from "@shared/types/publicSignals";

function toPublicSignalRow(row: SignalRow): PublicSignalRow {
  return {
    code: row.code,
    name: row.name,
    group_key: row.group_key ?? row.group ?? null,
    signal_state: row.signal_state,
    pattern_name: row.pattern_name || row.pattern || "NONE",
    pattern_score: row.pattern_score ?? null,
    bullish_score: row.bullish_score ?? null,
    bearish_score: row.bearish_score ?? null,
    breakdown_score: row.breakdown_score ?? null,
    rs_score: row.rs_score ?? null,
    quality_score: row.quality_score ?? null,
    total_score: row.total_score ?? null,
    similarity: row.similarity ?? null,
    rs_gap: row.rs_gap ?? null,
    rs_value: row.rs_value ?? null,
    leader_code: row.leader_code ?? null,
    leader_name: row.leader_name ?? null,
    leader_rs_value: row.leader_rs_value ?? null,
    is_laggard_candidate: row.is_laggard_candidate ?? null,
    gap20: row.gap20 ?? null,
    gap60: row.gap60 ?? null,
    ma120: row.ma120 ?? null,
    atr: row.atr ?? null,
    pullback20: row.pullback20 ?? null,
    rebound20: row.rebound20 ?? null,
    vol_ratio: row.vol_ratio ?? null,
    ma_status: row.ma_status ?? null,
    reason: row.reason ?? null,
    signal_reasons: row.signal_reasons ?? [],
    action_hint: row.action_hint ?? null,
    scanned_at: row.scanned_at ?? null,
  };
}

export function RsLeaderboardPage() {
  const [searchParams] = useSearchParams();
  const initialSearch = String(searchParams.get("q") || "").trim();
  const snapshotQuery = useQuery({
    queryKey: ["scan", "snapshot"],
    queryFn: fetchSnapshotMeta,
  });
  const signalsQuery = useQuery({
    queryKey: ["scan", "all-signals", "rs"],
    queryFn: fetchAllSignals,
  });

  return (
    <div className="page-grid">
      <PageGuidePanel
        guideId="rs"
        renderLink={({ to, className, children }) => (
          <Link to={to} className={className}>
            {children}
          </Link>
        )}
      />
      <RsLeaderboardWorkspace
        rows={(signalsQuery.data ?? []).map(toPublicSignalRow)}
        snapshotMeta={snapshotQuery.data ?? null}
        isLoading={snapshotQuery.isLoading || signalsQuery.isLoading}
        initialSearch={initialSearch}
        detailHrefBuilder={(row) => `/stocks/${row.code}`}
      />
    </div>
  );
}
