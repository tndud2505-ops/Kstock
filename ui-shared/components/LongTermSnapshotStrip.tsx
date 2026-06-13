import { normalizePublicLongTermBoard } from "../adapters/publicReadModels";
import type { PublicLongTermBoard, PublicLongTermCandidate } from "../types/publicLongterm";
import { formatDateTime, formatInteger, formatNumber } from "../utils/formatters";
import { StatusBadge } from "./StatusBadge";

function formatFreshnessLabel(value: string | null | undefined) {
  const labels: Record<string, string> = {
    fresh: "최신",
    cached_snapshot: "저장 데이터",
    snapshot_only: "저장 데이터",
    stale: "업데이트 확인 중",
  };
  return labels[value || ""] || value || "저장 데이터";
}

export function LongTermSnapshotStrip({
  board,
  contextLabel,
  candidateHrefBuilder,
}: {
  board: Partial<PublicLongTermBoard> | null | undefined;
  contextLabel: string;
  candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string;
}) {
  const normalizedBoard = normalizePublicLongTermBoard(board);
  const topCandidate =
    [...(normalizedBoard.candidates || [])].sort((left, right) => {
      const leftScore = left.longterm_score ?? Number.NEGATIVE_INFINITY;
      const rightScore = right.longterm_score ?? Number.NEGATIVE_INFINITY;
      return rightScore - leftScore;
    })[0] || null;
  const topTheme =
    [...(normalizedBoard.themes || [])].sort((left, right) => {
      const leftCount = left.candidate_count ?? Number.NEGATIVE_INFINITY;
      const rightCount = right.candidate_count ?? Number.NEGATIVE_INFINITY;
      return rightCount - leftCount;
    })[0] || null;

  return (
    <section className="shared-summary-strip">
      <div className="shared-summary-line">
        <StatusBadge tone={normalizedBoard.research_only ? "info" : "muted"}>{contextLabel}</StatusBadge>
        <span>{`기준 ${formatDateTime(normalizedBoard.snapshot_scanned_at)}`}</span>
        <span>{`업데이트 ${formatDateTime(normalizedBoard.updated_at)}`}</span>
        <span>{`종목 ${formatInteger(normalizedBoard.candidates?.length ?? 0)}`}</span>
        <span>{`테마 ${formatInteger(normalizedBoard.themes?.length ?? 0)}`}</span>
        {normalizedBoard.freshness_status ? <span>{`상태 ${formatFreshnessLabel(normalizedBoard.freshness_status)}`}</span> : null}
      </div>
      <div className="shared-summary-line">
        {topCandidate ? (
          <>
            <StatusBadge tone="positive">주요 종목</StatusBadge>
            {candidateHrefBuilder ? (
              <a href={candidateHrefBuilder(topCandidate)}>{`${topCandidate.code} ${topCandidate.name}`}</a>
            ) : (
              <strong>{`${topCandidate.code} ${topCandidate.name}`}</strong>
            )}
            <span>{`흐름 점수 ${formatNumber(topCandidate.longterm_score, 1)}`}</span>
          </>
        ) : (
          <>
            <StatusBadge tone="muted">없음</StatusBadge>
            <span>표시할 종목이 없습니다.</span>
          </>
        )}
        {topTheme ? <span>{`주요 테마 ${topTheme.theme_name || topTheme.theme_id} (${formatInteger(topTheme.candidate_count ?? 0)})`}</span> : null}
      </div>
    </section>
  );
}
