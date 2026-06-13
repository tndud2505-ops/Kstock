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
import {
  formatPublicCategoryLabel,
  normalizePublicLongTermBoard,
  normalizePublicSignalRows,
  normalizePublicStockDetail,
} from "@shared/adapters/publicReadModels";
import type { PublicLongTermCandidate } from "@shared/types/publicLongterm";
import type { PublicSignalRow } from "@shared/types/publicSignals";
import type { PublicStockDetail } from "@shared/types/publicStocks";
import { formatInteger, formatNumber } from "@shared/utils/formatters";

const SIGNAL_LABELS: Record<string, string> = {
  BULLISH_CANDIDATE: "상승 흐름",
  BEARISH_WATCH: "약세 주의",
  BREAKDOWN: "이탈",
  NEUTRAL: "중립",
};

const MA_STATUS_LABELS: Record<string, string> = {
  BULLISH: "상승 정렬",
  MIXED: "혼조",
  INSUFFICIENT: "데이터 부족",
  ERROR: "계산 확인",
};

const LONGTERM_BUCKET_LABELS: Record<string, string> = {
  core_review: "주요 흐름",
  watch_review: "관찰",
  risk_review: "주의",
  data_check: "데이터 확인",
};

function describeGap(value: number | null | undefined) {
  if (value === null || value === undefined || Number.isNaN(value)) return "이격 데이터 없음";
  if (value >= 15) return "추세보다 크게 위";
  if (value >= 3) return "추세 위";
  if (value <= -5) return "추세 아래";
  return "추세 근처";
}

function describeVolume(value: number | null | undefined) {
  if (value === null || value === undefined || Number.isNaN(value)) return "거래량 데이터 없음";
  if (value >= 2) return "거래량 큼";
  if (value >= 1.2) return "평소보다 많음";
  if (value <= 0.7) return "거래량 적음";
  return "보통 거래량";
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
  if (!value) return "분류 없음";
  return LONGTERM_BUCKET_LABELS[value] || value;
}

function formatThemeList(candidate: PublicLongTermCandidate) {
  const themes = (candidate.linked_themes || []).filter(Boolean).slice(0, 3);
  if (!themes.length) return "연결된 테마 없음";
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

function stockDetailFromScannerRow(row: PublicSignalRow | null): PublicStockDetail | null {
  if (!row) return null;
  const extendedRow = row as PublicSignalRow & {
    atr?: number | null;
    box_width_pct?: number | null;
    gap60?: number | null;
    ma_status?: string | null;
    vol_ratio?: number | null;
  };
  return {
    code: row.code,
    name: row.name || row.code,
    signal_state: row.signal_state,
    ma_status: extendedRow.ma_status ?? null,
    pattern_name: row.pattern_name,
    total_score: row.total_score,
    rs_score: row.rs_score,
    quality_score: row.quality_score,
    gap20: row.gap20 ?? null,
    gap60: extendedRow.gap60 ?? null,
    atr: extendedRow.atr ?? null,
    box_width_pct: extendedRow.box_width_pct ?? null,
    vol_ratio: extendedRow.vol_ratio ?? null,
    action_hint: row.action_hint ?? null,
    reason: row.reason ?? null,
    signal_reasons: row.signal_reasons || [],
  };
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
  const longTermBoard = normalizePublicLongTermBoard(longTermQuery.data);
  const scannerRows = useMemo(() => normalizePublicSignalRows(scannerQuery.data?.rows ?? []), [scannerQuery.data?.rows]);
  const scannerFallbackRow = useMemo(() => scannerRows.find((row) => row.code === code) ?? null, [code, scannerRows]);
  const detail = normalizePublicStockDetail(detailQuery.data) ?? stockDetailFromScannerRow(scannerFallbackRow);
  const detailUnavailable = !detailQuery.isLoading && !scannerQuery.isLoading && !detail;
  const latestClose = chartQuery.data?.candles?.length ? chartQuery.data.candles[chartQuery.data.candles.length - 1]?.close ?? null : null;
  const reasonCount = detail?.signal_reasons?.filter(Boolean).length ?? 0;
  const candles = chartQuery.data?.candles ?? [];
  const firstClose = candles.length ? candles[0]?.close ?? null : null;
  const chartMovePct = latestClose != null && firstClose ? ((latestClose - firstClose) / firstClose) * 100 : null;
  const primaryReason = detail?.action_hint || detail?.reason || detail?.signal_reasons?.find(Boolean) || "표시할 요약이 없습니다.";
  const signalLabel = SIGNAL_LABELS[detail?.signal_state || ""] || detail?.signal_state || "상태 없음";
  const maStatusLabel = MA_STATUS_LABELS[detail?.ma_status || ""] || detail?.ma_status || "--";
  const peerContext = useMemo(() => {
    const currentRow = scannerRows.find((row) => row.code === code);
    if (!currentRow) return null;
    const groupKey = currentRow.group_key || "미분류";
    const groupRows = scannerRows.filter((row) => (row.group_key || "미분류") === groupKey);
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
    return <EmptyState title="선택된 종목이 없습니다" description="종목검색에서 확인할 종목을 선택하세요." />;
  }

  return (
    <div className="page-grid">
      <Panel title={detail?.name || code} subtitle={detail?.code || code}>
        <div className="toolbar">
          <Link to="/scanner">종목검색으로</Link>
          <StatusBadge tone="info">{SIGNAL_LABELS[detail?.signal_state || ""] || detail?.signal_state || "상태 없음"}</StatusBadge>
        </div>
        {!detail ? (
          <EmptyState
            title={detailUnavailable ? "종목 정보를 찾을 수 없습니다" : "종목 정보를 불러오는 중"}
            description={detailUnavailable ? "종목검색에서 다른 종목을 선택해보세요." : "잠시 후 다시 확인해보세요."}
          />
        ) : (
          <>
            <section className="operator-compare-strip" aria-label="종목 요약">
              <div>
                <p className="eyebrow">종목 요약</p>
                <strong>{detail.name || detail.code}</strong>
                <span>{`${detail.code} · ${signalLabel}`}</span>
              </div>
              <div>
                <p className="eyebrow">요약 근거</p>
                <strong>{`${Math.min(reasonCount, FREE_PREVIEW_LIMITS.stockReasons)} / ${reasonCount}`}</strong>
                <span>{reasonCount > FREE_PREVIEW_LIMITS.stockReasons ? "추가 근거는 Pro에서 확인" : "표시 가능한 근거가 모두 보입니다."}</span>
              </div>
              <div>
                <p className="eyebrow">분류</p>
                <strong>{formatPublicCategoryLabel(peerContext?.groupKey)}</strong>
                <span>{peerContext ? `${formatInteger(peerContext.groupSize)}개 종목과 비교` : "같은 분류 데이터를 확인 중"}</span>
              </div>
            </section>
            <section className="detail-insight-grid" aria-label="종목 해석">
              <article className="detail-insight-block">
                <p className="eyebrow">현재 상태</p>
                <strong>{signalLabel}</strong>
                <span>{primaryReason}</span>
              </article>
              <article className="detail-insight-block">
                <p className="eyebrow">가격 위치</p>
                <strong>{`${describeGap(detail.gap20)} / ${maStatusLabel}`}</strong>
                <span>{`20일선 ${formatNumber(detail.gap20, 2)} · 60일선 ${formatNumber(detail.gap60, 2)} · ATR ${formatNumber(detail.atr, 2)}`}</span>
              </article>
              <article className="detail-insight-block">
                <p className="eyebrow">거래 구조</p>
                <strong>{describeVolume(detail.vol_ratio)}</strong>
                <span>{`구간 변화 ${formatNumber(chartMovePct, 2)}% · 박스 폭 ${formatNumber(detail.box_width_pct, 2)}`}</span>
              </article>
            </section>
            <StockDetailMetricsGrid
              items={[
                { key: "total-score", label: "종합 점수", value: formatNumber(detail.total_score, 1), accent: true },
                { key: "rs-score", label: "상대강도", value: formatNumber(detail.rs_score, 1) },
                { key: "pattern", label: "패턴", value: detail.pattern_name || "--" },
                { key: "close", label: "최근 종가", value: formatNumber(latestClose, 0) },
              ]}
            />
            {peerContext ? (
              <section className="detail-peer-context" aria-label="같은 분류 비교">
                <div className="detail-peer-header">
                  <div>
                    <p className="eyebrow">같은 분류</p>
                    <strong>{formatPublicCategoryLabel(peerContext.groupKey)}</strong>
                  </div>
                  <div className="detail-peer-header-actions">
                    <span>{`${formatInteger(peerContext.groupSize)}개 중 ${formatInteger(peerContext.groupRank)}번째`}</span>
                    <Link to={`/scanner?group=${encodeURIComponent(peerContext.groupKey)}`}>분류 검색</Link>
                    <Link to={scannerSetupHref(peerContext.currentRow)}>비슷한 패턴</Link>
                  </div>
                </div>
                <div className="detail-peer-summary">
                  <div>
                    <span>분류 평균</span>
                    <strong>{`${formatNumber(peerContext.avgScore, 1)} · 상대강도 ${formatNumber(peerContext.avgRs, 1)}`}</strong>
                  </div>
                  <div>
                    <span>현재 종목</span>
                    <strong>{`${formatNumber(peerContext.currentRow.total_score, 1)} · 상대강도 ${formatNumber(peerContext.currentRow.rs_score, 1)}`}</strong>
                  </div>
                  <div>
                    <span>비교 상단</span>
                    <strong>{peerContext.leader ? `${peerContext.leader.name || peerContext.leader.code} ${formatNumber(peerContext.leader.total_score, 1)}` : "--"}</strong>
                  </div>
                </div>
                {peerContext.peers.length ? (
                  <div className="detail-peer-list">
                    {peerContext.peers.map((peer) => (
                      <Link key={peer.code} to={`/stocks/${peer.code}`}>
                        <strong>{peer.name || peer.code}</strong>
                        <span>{`${peer.code} · 점수 ${formatNumber(peer.total_score, 1)} · 상대강도 ${formatNumber(peer.rs_score, 1)}`}</span>
                      </Link>
                    ))}
                  </div>
                ) : (
                  <div className="detail-peer-empty">같은 분류의 비교 종목이 없습니다.</div>
                )}
                <div className="detail-peer-table-wrap">
                  <div className="detail-peer-table-header">
                    <strong>분류 비교</strong>
                    <span>현재 저장 데이터 기준</span>
                  </div>
                  <div className="table-shell detail-peer-table">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>종목</th>
                          <th>순위</th>
                          <th>점수</th>
                          <th>평균 차이</th>
                          <th>상대강도</th>
                          <th>품질</th>
                          <th>20일선</th>
                          <th>패턴</th>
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
              <section className="detail-longterm-context" aria-label="산업군 흐름">
                <div className="detail-longterm-header">
                  <div>
                    <p className="eyebrow">산업군 흐름</p>
                    <strong>{formatLongTermBucket(longTermCandidate.review_bucket)}</strong>
                  </div>
                  <Link to={longTermResearchHref(longTermCandidate)}>산업군에서 보기</Link>
                </div>
                <div className="detail-longterm-summary">
                  <div>
                    <span>순위</span>
                    <strong>{formatInteger(longTermCandidate.rank)}</strong>
                  </div>
                  <div>
                    <span>흐름 점수</span>
                    <strong>{formatNumber(longTermCandidate.longterm_score, 1)}</strong>
                  </div>
                  <div>
                    <span>산업군</span>
                    <strong>{formatPublicCategoryLabel(longTermCandidate.industry)}</strong>
                  </div>
                </div>
                <div className="detail-longterm-note">
                  <span>{formatThemeList(longTermCandidate)}</span>
                  <strong>산업군 흐름 기준</strong>
                </div>
              </section>
            ) : null}
            <PublicPriceChart chart={chartQuery.data} activePeriod={period} onPeriodChange={setPeriod} />
            <div className="subrail">
              <span>{`이평 상태 ${maStatusLabel}`}</span>
              <span>{`20일선 ${formatNumber(detail.gap20, 2)}`}</span>
              <span>{`60일선 ${formatNumber(detail.gap60, 2)}`}</span>
              <span>{`ATR ${formatNumber(detail.atr, 2)}`}</span>
              <span>{`캔들 ${formatInteger(chartQuery.data?.candles?.length ?? 0)}`}</span>
            </div>
            <StockDetailReasonList
              title="상태 근거"
              reasons={detail.signal_reasons}
              limit={FREE_PREVIEW_LIMITS.stockReasons}
              emptyTitle="표시할 상태 근거가 없습니다"
              emptyDescription="다른 종목을 검색하거나 데이터 업데이트 후 다시 확인해보세요."
            />
            <PreviewLimitBanner
              visibleCount={Math.min(reasonCount, FREE_PREVIEW_LIMITS.stockReasons)}
              totalCount={reasonCount}
              label="상태 근거 미리보기"
            />
            <UpgradePrompt
              compact={reasonCount <= FREE_PREVIEW_LIMITS.stockReasons}
              title="종목 상세 더보기"
              description="더 많은 근거와 비교 정보가 필요할 때 Pro 화면에서 이어서 확인합니다."
              bullets={["상태 근거 더보기", "분류 비교 확장", "종목별 상세 흐름"]}
            />
          </>
        )}
      </Panel>
    </div>
  );
}
