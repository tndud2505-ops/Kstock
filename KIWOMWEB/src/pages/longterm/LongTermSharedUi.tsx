import { StatusBadge } from "../../components/common/StatusBadge";
import type { WorkspaceHealth } from "../../types/api";
import type { LongTermBoard, LongTermCandidate, LongTermEvidence } from "../../types/longterm";
import { displayIndustryLabel, displayThemeStatusLabel, labelReasonCode } from "./longtermLabels";
import { clampPercent, formatDateTime, formatDateTimeFromMs, formatInteger, formatNumber } from "./longtermFormatters";

export function sourceTone(item: Pick<LongTermEvidence, "score_eligible" | "source_tier">): "positive" | "warning" | "muted" | "info" {
  if (item.score_eligible) return "positive";
  if (item.source_tier === "major_news") return "info";
  return "muted";
}

export function scoreStateTone(state?: string): "positive" | "warning" | "danger" | "muted" | "info" {
  if (state === "score_input_ready") return "positive";
  if (state === "official_but_not_ready") return "warning";
  if (state === "data_check") return "danger";
  return "muted";
}

export function freshnessStatusTone(status?: string, requiresRefreshBeforeInterpretation?: boolean): "positive" | "warning" | "danger" | "muted" | "info" {
  if (requiresRefreshBeforeInterpretation) return "warning";
  if (status === "fresh") return "positive";
  return "muted";
}

export function reviewBucketTone(bucket: string): "positive" | "warning" | "danger" | "muted" | "info" {
  if (bucket === "core_review") return "positive";
  if (bucket === "watch_review") return "info";
  if (bucket === "risk_review") return "warning";
  if (bucket === "data_check") return "danger";
  return "muted";
}

export function ScoreBar({ value, tone = "default" }: { value: number | null | undefined; tone?: "default" | "good" | "warn" | "risk" }) {
  const safeValue = clampPercent(value);
  return (
    <div className={`longterm-scorebar is-${tone}`} aria-label={`score ${safeValue.toFixed(1)}`}>
      <span style={{ width: `${safeValue}%` }} />
    </div>
  );
}

export function ScoreStack({ candidate }: { candidate: LongTermCandidate }) {
  return (
    <div className="longterm-score-stack">
      <span>{`Industry ${formatNumber(candidate.industry_turnaround_score ?? candidate.sector_rotation_score, 0)}`}</span>
      <span>{`Stock ${formatNumber(candidate.stock_recovery_score ?? candidate.stock_trend_score, 0)}`}</span>
      <span>{`Event ${formatNumber(candidate.official_event_score, 0)}`}</span>
    </div>
  );
}

export function EmptyLine({ title, detail }: { title: string; detail: string }) {
  return (
    <div className="longterm-empty-line">
      <strong>{title}</strong>
      <p>{detail}</p>
    </div>
  );
}

export function FreshnessHint({
  freshnessStatus,
  requiresRefreshBeforeInterpretation,
}: {
  freshnessStatus?: string;
  requiresRefreshBeforeInterpretation?: boolean;
}) {
  return (
    <StatusBadge tone={freshnessStatusTone(freshnessStatus, requiresRefreshBeforeInterpretation)}>
      {requiresRefreshBeforeInterpretation ? "Refresh recommended" : freshnessStatus || "Unknown freshness"}
    </StatusBadge>
  );
}

export function LongTermHeader({
  board,
  querying,
  refreshing,
  themeRefreshing,
  showThemeRefresh,
  lastFetchedAt,
  resumeRefreshAt,
  runtimeErrorMessage,
  runtimeHealth,
  runtimeLoading,
  summaryAutoRefreshMs,
  onCacheRefetch,
  onBoardRefresh,
  onRefreshThemes,
}: {
  board?: LongTermBoard;
  querying: boolean;
  refreshing: boolean;
  themeRefreshing: boolean;
  showThemeRefresh: boolean;
  lastFetchedAt?: number;
  resumeRefreshAt?: number | null;
  runtimeErrorMessage?: string | null;
  runtimeHealth?: WorkspaceHealth;
  runtimeLoading?: boolean;
  summaryAutoRefreshMs: number;
  onCacheRefetch: () => void;
  onBoardRefresh: () => void;
  onRefreshThemes: () => void;
}) {
  const summaryRefreshDisabled = querying || refreshing || themeRefreshing;
  const boardRefreshDisabled = refreshing || querying;
  const runtimeSnapshotAgeMinutes = typeof runtimeHealth?.snapshot_age_minutes === "number" ? Math.round(runtimeHealth.snapshot_age_minutes) : null;
  const longtermRefreshRequired = Boolean(board?.requires_refresh_before_interpretation);
  const runtimeSnapshotNotice = Boolean(runtimeHealth?.snapshot_is_stale);
  const freshnessTone = runtimeErrorMessage
    ? "danger"
    : longtermRefreshRequired
      ? "warning"
      : runtimeLoading
        ? "muted"
        : "positive";
  const freshnessLabel = runtimeErrorMessage
    ? "상태 확인 실패"
    : longtermRefreshRequired
      ? "새로고침 권장"
      : runtimeLoading
        ? "상태 확인 중"
        : "바로 해석 가능";
  const freshnessDetail = runtimeErrorMessage
    ? runtimeErrorMessage
    : runtimeLoading
      ? "운영 상태를 다시 확인하는 중입니다."
      : longtermRefreshRequired
        ? `지금은 요약 새로고침 후 해석하세요.${runtimeSnapshotAgeMinutes !== null ? ` 작업 스냅샷 ${runtimeSnapshotAgeMinutes}분 경과.` : ""}`
        : runtimeSnapshotNotice
          ? `장기 리서치 캐시는 아직 허용 범위입니다. 작업 스냅샷은 ${runtimeSnapshotAgeMinutes !== null ? `${runtimeSnapshotAgeMinutes}분 전` : "오래된 상태"}이며 서버 ${formatDateTime(runtimeHealth?.server_time)} 기준 운영 참고용으로만 보세요.`
          : resumeRefreshAt
            ? `복귀 직후 다시 확인했습니다. 서버 ${formatDateTime(runtimeHealth?.server_time)} 기준입니다.`
            : `지금 상태로 후보를 해석할 수 있습니다. 서버 ${formatDateTime(runtimeHealth?.server_time)} 기준입니다.`;
  return (
    <section className="longterm-header">
      <div className="longterm-header-copy">
        <div className="longterm-policy-line longterm-policy-line-header">
          <StatusBadge tone="muted">리서치 전용</StatusBadge>
          <StatusBadge tone={board?.live_trading_approved ? "danger" : "muted"}>
            {board?.live_trading_approved ? "실행 승인됨" : "주문 분리"}
          </StatusBadge>
          <span className="longterm-meta-fetched">{`불러옴 ${formatDateTimeFromMs(lastFetchedAt)}`}</span>
          <span className="longterm-meta-scan">{`스캔 기준 ${formatDateTime(board?.snapshot_scanned_at)}`}</span>
          <span className="longterm-meta-auto">{`자동 확인 ${formatInteger(summaryAutoRefreshMs / 1000)}초`}</span>
        </div>
        <div className="longterm-policy-line longterm-policy-line-runtime">
          <StatusBadge tone={freshnessTone}>{freshnessLabel}</StatusBadge>
          {resumeRefreshAt ? <StatusBadge tone="info">방금 다시 확인됨</StatusBadge> : null}
          <span>{freshnessDetail}</span>
        </div>
      </div>
      <div className="longterm-header-actions">
        <button className="soft-button" type="button" onClick={onCacheRefetch} disabled={summaryRefreshDisabled}>
          {querying ? "요약 새로고침 중..." : "요약 새로고침"}
        </button>
        <button className="soft-button" type="button" onClick={onBoardRefresh} disabled={boardRefreshDisabled}>
          {refreshing ? "후보 보드 재계산 중..." : "후보 보드 재계산"}
        </button>
        {showThemeRefresh ? (
          <button className="soft-button" type="button" onClick={onRefreshThemes} disabled={themeRefreshing}>
            {themeRefreshing ? "테마 구조 갱신 중..." : "테마 구조 갱신"}
          </button>
        ) : null}
      </div>
    </section>
  );
}

export function SummaryStrip({ board }: { board: LongTermBoard }) {
  const topCandidate = board.candidates.find((candidate) => candidate.rank_eligible !== false && candidate.review_bucket !== "data_check");
  const topSector = board.sectors[0];
  const topCandidateHint = topCandidate
    ? topCandidate.score_blocked
      ? `점수 입력 보류 - ${labelReasonCode(topCandidate.score_entry_blockers?.[0] || topCandidate.score_block_reason)}`
      : `${displayIndustryLabel(topCandidate.industry || topCandidate.sector)} - ${displayThemeStatusLabel(topCandidate.score_state)}`
    : "후보 없음";

  return (
    <section className="longterm-summary-strip">
      <div className="longterm-policy-line longterm-summary-line">
        <StatusBadge tone="info">우선 검토 후보</StatusBadge>
        <strong>{topCandidate ? `#${topCandidate.rank} ${topCandidate.name} ${formatNumber(topCandidate.longterm_score, 1)}` : "--"}</strong>
        <span>{topCandidateHint}</span>
        <span>{topSector ? displayIndustryLabel(topSector.sector) : "--"}</span>
      </div>
    </section>
  );
}
