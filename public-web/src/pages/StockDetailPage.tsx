import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { fetchLongTermBoard } from "../api/longtermApi";
import { fetchScannerSnapshot } from "../api/signalsApi";
import { fetchStockChart, fetchStockDetail } from "../api/stocksApi";
import { PublicPriceChart } from "../components/PublicPriceChart";
import { PreviewLimitBanner } from "../components/PreviewLimitBanner";
import { UpgradePrompt } from "../components/UpgradePrompt";
import { FREE_PREVIEW_LIMITS } from "../config/monetization";
import { EmptyState } from "@shared/components/EmptyState";
import { Panel } from "@shared/components/Panel";
import { StockDetailMetricsGrid } from "@shared/components/StockDetailMetricsGrid";
import { StockDetailReasonList } from "@shared/components/StockDetailReasonList";
import { StatusBadge } from "@shared/components/StatusBadge";
import { normalizePublicLongTermBoard, normalizePublicStockDetail } from "@shared/adapters/publicReadModels";
import type { PublicLongTermCandidate } from "@shared/types/publicLongterm";
import type { PublicSignalRow } from "@shared/types/publicSignals";
import { formatInteger, formatNumber } from "@shared/utils/formatters";

const SIGNAL_LABELS: Record<string, string> = {
  BULLISH_CANDIDATE: "Bullish candidate",
  BEARISH_WATCH: "Bearish watch",
  BREAKDOWN: "Breakdown",
  NEUTRAL: "Neutral",
};

const MA_STATUS_LABELS: Record<string, string> = {
  BULLISH: "Bullish alignment",
  MIXED: "Mixed trend",
  INSUFFICIENT: "Insufficient data",
  ERROR: "Calculation issue",
};

const LONGTERM_BUCKET_LABELS: Record<string, string> = {
  core_review: "Core review",
  watch_review: "Watch review",
  risk_review: "Risk review",
  data_check: "Data check",
};

function describeGap(value: number | null | undefined) {
  if (value === null || value === undefined || Number.isNaN(value)) return "No gap data";
  if (value >= 15) return "Extended from trend";
  if (value >= 3) return "Above trend";
  if (value <= -5) return "Below trend";
  return "Near trend";
}

function describeVolume(value: number | null | undefined) {
  if (value === null || value === undefined || Number.isNaN(value)) return "No volume ratio";
  if (value >= 2) return "Heavy volume";
  if (value >= 1.2) return "Above normal";
  if (value <= 0.7) return "Quiet volume";
  return "Normal volume";
}

function average(values: Array<number | null | undefined>) {
  const numbers = values.filter((value): value is number => typeof value === "number" && Number.isFinite(value));
  if (!numbers.length) return null;
  return numbers.reduce((sum, value) => sum + value, 0) / numbers.length;
}

function sortByTotalScore(rows: PublicSignalRow[]) {
  return [...rows].sort((left, right) => {
    const scoreDelta = (right.total_score ?? Number.NEGATIVE_INFINITY) - (left.total_score ?? Number.NEGATIVE_INFINITY);
    if (scoreDelta !== 0) return scoreDelta;
    return left.code.localeCompare(right.code);
  });
}

function formatScoreDelta(value: number | null | undefined) {
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  const prefix = value > 0 ? "+" : "";
  return `${prefix}${formatNumber(value, 1)}`;
}

function formatLongTermBucket(value: string | null | undefined) {
  if (!value) return "Research queue";
  return LONGTERM_BUCKET_LABELS[value] || value;
}

function formatThemeList(candidate: PublicLongTermCandidate) {
  const themes = (candidate.linked_themes || []).filter(Boolean).slice(0, 3);
  if (!themes.length) return "No public theme tags";
  return themes.join(" / ");
}

function longTermResearchHref(candidate: PublicLongTermCandidate) {
  const params = new URLSearchParams();
  params.set("symbol", candidate.code);
  if (candidate.review_bucket) params.set("bucket", candidate.review_bucket);
  if (candidate.industry) params.set("industry", candidate.industry);
  const firstTheme = (candidate.linked_themes || []).find(Boolean);
  if (firstTheme) params.set("theme", firstTheme);
  return `/longterm?${params.toString()}`;
}

function scannerSetupHref(row: PublicSignalRow) {
  const params = new URLSearchParams();
  if (row.group_key) params.set("group", row.group_key);
  if (row.pattern_name) params.set("pattern", row.pattern_name);
  if (row.signal_state) params.set("signal", row.signal_state);
  const query = params.toString();
  return query ? `/scanner?${query}` : "/scanner";
}

export function StockDetailPage() {
  const { code = "" } = useParams();
  const [period, setPeriod] = useState(120);
  const detailQuery = useQuery({
    queryKey: ["public", "stock", code],
    queryFn: () => fetchStockDetail(code),
    enabled: Boolean(code),
  });
  const chartQuery = useQuery({
    queryKey: ["public", "stock-chart", code, period],
    queryFn: () => fetchStockChart(code, period),
    enabled: Boolean(code),
  });
  const scannerQuery = useQuery({
    queryKey: ["public", "scanner", "snapshot", "peer-context"],
    queryFn: fetchScannerSnapshot,
  });
  const longTermQuery = useQuery({
    queryKey: ["public", "longterm", "summary", "stock-detail-context"],
    queryFn: fetchLongTermBoard,
    enabled: Boolean(code),
  });
  const detail = normalizePublicStockDetail(detailQuery.data);
  const longTermBoard = normalizePublicLongTermBoard(longTermQuery.data);
  const scannerRows = scannerQuery.data?.rows ?? [];
  const latestClose = chartQuery.data?.candles?.length ? chartQuery.data.candles[chartQuery.data.candles.length - 1]?.close ?? null : null;
  const reasonCount = detail?.signal_reasons?.filter(Boolean).length ?? 0;
  const candles = chartQuery.data?.candles ?? [];
  const firstClose = candles.length ? candles[0]?.close ?? null : null;
  const chartMovePct = latestClose != null && firstClose ? ((latestClose - firstClose) / firstClose) * 100 : null;
  const primaryReason = detail?.action_hint || detail?.reason || detail?.signal_reasons?.find(Boolean) || "No public reason text yet.";
  const signalLabel = SIGNAL_LABELS[detail?.signal_state || ""] || detail?.signal_state || "Read-only";
  const maStatusLabel = MA_STATUS_LABELS[detail?.ma_status || ""] || detail?.ma_status || "--";
  const peerContext = useMemo(() => {
    const currentRow = scannerRows.find((row) => row.code === code);
    if (!currentRow) return null;
    const groupKey = currentRow.group_key || "Ungrouped";
    const groupRows = scannerRows.filter((row) => (row.group_key || "Ungrouped") === groupKey);
    const rankedGroupRows = sortByTotalScore(groupRows);
    const groupRank = rankedGroupRows.findIndex((row) => row.code === currentRow.code) + 1;
    const rankByCode = new Map(rankedGroupRows.map((row, index) => [row.code, index + 1]));
    const comparisonRows = rankedGroupRows
      .slice(0, 6)
      .some((row) => row.code === currentRow.code)
      ? rankedGroupRows.slice(0, 6)
      : [currentRow, ...rankedGroupRows.filter((row) => row.code !== currentRow.code).slice(0, 5)];
    return {
      currentRow,
      groupKey,
      groupRank,
      groupSize: groupRows.length,
      avgScore: average(groupRows.map((row) => row.total_score)),
      avgRs: average(groupRows.map((row) => row.rs_score)),
      leader: rankedGroupRows[0] ?? null,
      rankByCode,
      comparisonRows,
      peers: rankedGroupRows.filter((row) => row.code !== currentRow.code).slice(0, 5),
    };
  }, [code, scannerRows]);
  const longTermCandidate = useMemo(() => {
    return longTermBoard.candidates?.find((candidate) => candidate.code === code) ?? null;
  }, [code, longTermBoard.candidates]);

  if (!code) {
    return <EmptyState title="No stock selected" description="Choose a stock from the public scanner first." />;
  }

  return (
    <div className="page-grid">
      <Panel title={detail?.name || code} subtitle={detail?.code || code}>
        <div className="toolbar">
          <Link to="/scanner">Back to scanner</Link>
          <StatusBadge tone="info">{detail?.signal_state || "READ_ONLY"}</StatusBadge>
        </div>
        {!detail ? (
          <EmptyState title="Loading stock detail" description="This public page does not include watchlist or trading actions." />
        ) : (
          <>
            <section className="operator-compare-strip" aria-label="Symbol review">
              <div>
                <p className="eyebrow">Symbol review</p>
                <strong>{detail.name || detail.code}</strong>
                <span>{`${detail.code} - ${detail.signal_state || "READ_ONLY"}`}</span>
              </div>
              <div>
                <p className="eyebrow">Reason depth</p>
                <strong>{`${Math.min(reasonCount, FREE_PREVIEW_LIMITS.stockReasons)} / ${reasonCount}`}</strong>
                <span>{reasonCount > FREE_PREVIEW_LIMITS.stockReasons ? "More reasons are reserved for deeper review." : "All public reasons are visible."}</span>
              </div>
              <div>
                <p className="eyebrow">Boundary</p>
                <strong>Read-only</strong>
                <span>No account, watchlist, or broker-session actions.</span>
              </div>
            </section>
            <section className="detail-insight-grid" aria-label="Public symbol interpretation">
              <article className="detail-insight-block">
                <p className="eyebrow">Signal brief</p>
                <strong>{signalLabel}</strong>
                <span>{primaryReason}</span>
              </article>
              <article className="detail-insight-block">
                <p className="eyebrow">Price anatomy</p>
                <strong>{`${describeGap(detail.gap20)} / ${maStatusLabel}`}</strong>
                <span>{`Gap20 ${formatNumber(detail.gap20, 2)} - Gap60 ${formatNumber(detail.gap60, 2)} - ATR ${formatNumber(detail.atr, 2)}`}</span>
              </article>
              <article className="detail-insight-block">
                <p className="eyebrow">Structure checks</p>
                <strong>{describeVolume(detail.vol_ratio)}</strong>
                <span>{`Range move ${formatNumber(chartMovePct, 2)}% - box width ${formatNumber(detail.box_width_pct, 2)}`}</span>
              </article>
            </section>
            <StockDetailMetricsGrid
              items={[
                { key: "total-score", label: "Total score", value: formatNumber(detail.total_score, 1), accent: true },
                { key: "rs-score", label: "RS score", value: formatNumber(detail.rs_score, 1) },
                { key: "pattern", label: "Pattern", value: detail.pattern_name || "--" },
                { key: "close", label: "Last close", value: formatNumber(latestClose, 0) },
              ]}
            />
            {peerContext ? (
              <section className="detail-peer-context" aria-label="Peer context">
                <div className="detail-peer-header">
                  <div>
                    <p className="eyebrow">Peer context</p>
                    <strong>{peerContext.groupKey}</strong>
                  </div>
                  <div className="detail-peer-header-actions">
                    <span>{`Rank ${formatInteger(peerContext.groupRank)} of ${formatInteger(peerContext.groupSize)} in public group`}</span>
                    <Link to={`/scanner?group=${encodeURIComponent(peerContext.groupKey)}`}>Open group scanner</Link>
                    <Link to={scannerSetupHref(peerContext.currentRow)}>Open similar setup</Link>
                  </div>
                </div>
                <div className="detail-peer-summary">
                  <div>
                    <span>Group average</span>
                    <strong>{`${formatNumber(peerContext.avgScore, 1)} / RS ${formatNumber(peerContext.avgRs, 1)}`}</strong>
                  </div>
                  <div>
                    <span>Current score</span>
                    <strong>{`${formatNumber(peerContext.currentRow.total_score, 1)} / RS ${formatNumber(peerContext.currentRow.rs_score, 1)}`}</strong>
                  </div>
                  <div>
                    <span>Group leader</span>
                    <strong>{peerContext.leader ? `${peerContext.leader.name || peerContext.leader.code} ${formatNumber(peerContext.leader.total_score, 1)}` : "--"}</strong>
                  </div>
                </div>
                {peerContext.peers.length ? (
                  <div className="detail-peer-list">
                    {peerContext.peers.map((peer) => (
                      <Link key={peer.code} to={`/stocks/${peer.code}`}>
                        <strong>{peer.name || peer.code}</strong>
                        <span>{`${peer.code} - score ${formatNumber(peer.total_score, 1)} - RS ${formatNumber(peer.rs_score, 1)}`}</span>
                      </Link>
                    ))}
                  </div>
                ) : (
                  <div className="detail-peer-empty">No public peer rows in this group.</div>
                )}
                <div className="detail-peer-table-wrap">
                  <div className="detail-peer-table-header">
                    <strong>Peer comparison</strong>
                    <span>Public snapshot ranking only</span>
                  </div>
                  <div className="table-shell detail-peer-table">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Symbol</th>
                          <th>Rank</th>
                          <th>Total</th>
                          <th>vs group</th>
                          <th>RS</th>
                          <th>Quality</th>
                          <th>Gap20</th>
                          <th>Pattern</th>
                        </tr>
                      </thead>
                      <tbody>
                        {peerContext.comparisonRows.map((peer) => {
                          const scoreDelta =
                            peer.total_score != null && peerContext.avgScore != null ? peer.total_score - peerContext.avgScore : null;
                          return (
                            <tr key={`peer-compare-${peer.code}`} className={peer.code === code ? "is-current" : undefined}>
                              <td>
                                <Link to={`/stocks/${peer.code}`}>
                                  <strong>{peer.name || peer.code}</strong>
                                  <span>{peer.code}</span>
                                </Link>
                              </td>
                              <td>{formatInteger(peerContext.rankByCode.get(peer.code))}</td>
                              <td>{formatNumber(peer.total_score, 1)}</td>
                              <td>{formatScoreDelta(scoreDelta)}</td>
                              <td>{formatNumber(peer.rs_score, 1)}</td>
                              <td>{formatNumber(peer.quality_score, 1)}</td>
                              <td>{formatNumber(peer.gap20, 2)}</td>
                              <td>{peer.pattern_name || "--"}</td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              </section>
            ) : null}
            {longTermCandidate ? (
              <section className="detail-longterm-context" aria-label="Long-term research context">
                <div className="detail-longterm-header">
                  <div>
                    <p className="eyebrow">Long-term research</p>
                    <strong>{formatLongTermBucket(longTermCandidate.review_bucket)}</strong>
                  </div>
                  <Link to={longTermResearchHref(longTermCandidate)}>Open focused board</Link>
                </div>
                <div className="detail-longterm-summary">
                  <div>
                    <span>Board rank</span>
                    <strong>{formatInteger(longTermCandidate.rank)}</strong>
                  </div>
                  <div>
                    <span>Long-term score</span>
                    <strong>{formatNumber(longTermCandidate.longterm_score, 1)}</strong>
                  </div>
                  <div>
                    <span>Industry</span>
                    <strong>{longTermCandidate.industry || "--"}</strong>
                  </div>
                </div>
                <div className="detail-longterm-note">
                  <span>{formatThemeList(longTermCandidate)}</span>
                  <strong>Research-only, not an execution signal</strong>
                </div>
              </section>
            ) : null}
            <PublicPriceChart chart={chartQuery.data} activePeriod={period} onPeriodChange={setPeriod} />
            <div className="subrail">
              <span>{`MA status ${detail.ma_status || "--"}`}</span>
              <span>{`Gap20 ${formatNumber(detail.gap20, 2)}`}</span>
              <span>{`Gap60 ${formatNumber(detail.gap60, 2)}`}</span>
              <span>{`ATR ${formatNumber(detail.atr, 2)}`}</span>
              <span>{`Candles ${formatInteger(chartQuery.data?.candles?.length ?? 0)}`}</span>
            </div>
            <StockDetailReasonList
              title="Signal reasons"
              reasons={detail.signal_reasons}
              limit={FREE_PREVIEW_LIMITS.stockReasons}
              emptyTitle="No public signal reasons yet"
              emptyDescription="This public page only keeps the read-only stock summary."
            />
            <PreviewLimitBanner
              visibleCount={Math.min(reasonCount, FREE_PREVIEW_LIMITS.stockReasons)}
              totalCount={reasonCount}
              label="Reason preview limit"
            />
            <UpgradePrompt
              compact={reasonCount <= FREE_PREVIEW_LIMITS.stockReasons}
              title="Go deeper on this symbol"
              description="The free page shows the quick read. Pro is for fuller reason stacks and broader review context around each symbol."
              bullets={["More signal reasons", "Richer review context", "Deeper symbol inspection flow"]}
            />
          </>
        )}
      </Panel>
    </div>
  );
}
