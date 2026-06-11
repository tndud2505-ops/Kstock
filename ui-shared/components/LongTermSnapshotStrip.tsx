import { normalizePublicLongTermBoard } from "../adapters/publicReadModels";
import type { PublicLongTermBoard, PublicLongTermCandidate } from "../types/publicLongterm";
import { formatDateTime, formatInteger, formatNumber } from "../utils/formatters";
import { StatusBadge } from "./StatusBadge";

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
        <span>{`Snapshot ${formatDateTime(normalizedBoard.snapshot_scanned_at)}`}</span>
        <span>{`Updated ${formatDateTime(normalizedBoard.updated_at)}`}</span>
        <span>{`Candidates ${formatInteger(normalizedBoard.candidates?.length ?? 0)}`}</span>
        <span>{`Themes ${formatInteger(normalizedBoard.themes?.length ?? 0)}`}</span>
        {normalizedBoard.freshness_status ? <span>{`Freshness ${normalizedBoard.freshness_status}`}</span> : null}
        <span>{normalizedBoard.autotrade_eligible ? "Operator-linked only" : "Read-only boundary"}</span>
      </div>
      <div className="shared-summary-line">
        {topCandidate ? (
          <>
            <StatusBadge tone="positive">TOP CANDIDATE</StatusBadge>
            {candidateHrefBuilder ? (
              <a href={candidateHrefBuilder(topCandidate)}>{`${topCandidate.code} ${topCandidate.name}`}</a>
            ) : (
              <strong>{`${topCandidate.code} ${topCandidate.name}`}</strong>
            )}
            <span>{`Score ${formatNumber(topCandidate.longterm_score, 1)}`}</span>
          </>
        ) : (
          <>
            <StatusBadge tone="muted">EMPTY</StatusBadge>
            <span>No long-term candidates yet.</span>
          </>
        )}
        {topTheme ? <span>{`Top theme ${topTheme.theme_name || topTheme.theme_id} (${formatInteger(topTheme.candidate_count ?? 0)})`}</span> : null}
      </div>
    </section>
  );
}
