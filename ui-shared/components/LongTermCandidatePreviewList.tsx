import { normalizePublicLongTermBoard } from "../adapters/publicReadModels";
import type { PublicLongTermBoard, PublicLongTermCandidate } from "../types/publicLongterm";
import { formatInteger, formatNumber } from "../utils/formatters";
import { formatPublicIndustryLabel, formatPublicStatusLabel, formatPublicThemeLabel, sanitizePublicResearchText } from "../utils/publicLabels";
import { ScoreBar } from "./ScoreBar";
import { StatusBadge } from "./StatusBadge";

function toneForBucket(bucket: string | null | undefined): "positive" | "warning" | "danger" | "muted" | "info" {
  if (bucket === "core_review" || bucket === "watch_review" || bucket === "risk_review" || bucket === "data_check") return "info";
  return "muted";
}

function labelForBucket(bucket: string | null | undefined) {
  return formatPublicStatusLabel(bucket);
}

function labelForScoreState(state: string | null | undefined) {
  return state ? formatPublicStatusLabel(state) : "";
}

export function LongTermCandidatePreviewList({
  board,
  contextLabel,
  candidateHrefBuilder,
  limit = 8,
}: {
  board: Partial<PublicLongTermBoard> | null | undefined;
  contextLabel: string;
  candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string;
  limit?: number;
}) {
  const normalizedBoard = normalizePublicLongTermBoard(board);
  const visibleCandidates = [...(normalizedBoard.candidates || [])]
    .sort((left, right) => {
      const leftScore = left.longterm_score ?? Number.NEGATIVE_INFINITY;
      const rightScore = right.longterm_score ?? Number.NEGATIVE_INFINITY;
      return rightScore - leftScore;
    })
    .slice(0, Math.max(1, limit));

  return (
    <section className="shared-preview-block">
      <div className="shared-preview-header">
        <StatusBadge tone={normalizedBoard.research_only ? "info" : "muted"}>{contextLabel}</StatusBadge>
        <span>{`표시 ${formatInteger(visibleCandidates.length)}`}</span>
        <span>{`전체 ${formatInteger(normalizedBoard.candidates?.length ?? 0)}`}</span>
      </div>
      <div className="stack-list">
        {visibleCandidates.map((candidate) => (
          <div key={candidate.code} className="shared-preview-card">
            <div>
              {candidateHrefBuilder ? (
                <a href={candidateHrefBuilder(candidate)}>
                  <strong>{candidate.name}</strong>
                </a>
              ) : (
                <strong>{candidate.name}</strong>
              )}
              <p>{`${candidate.code}${candidate.rank ? ` · ${formatInteger(candidate.rank)}위` : ""}${candidate.industry ? ` · ${formatPublicIndustryLabel(candidate.industry)}` : ""}`}</p>
              <div className="shared-inline-meta">
                {candidate.review_bucket ? <StatusBadge tone={toneForBucket(candidate.review_bucket)}>{labelForBucket(candidate.review_bucket)}</StatusBadge> : null}
                {candidate.score_state ? <span>{labelForScoreState(candidate.score_state)}</span> : null}
                {candidate.linked_themes?.length ? <span>{candidate.linked_themes.slice(0, 2).map(formatPublicThemeLabel).join(", ")}</span> : null}
              </div>
              {candidate.research_note || candidate.watch_reason ? (
                <p>{sanitizePublicResearchText(candidate.research_note || candidate.watch_reason)}</p>
              ) : null}
            </div>
            <div className="shared-preview-score">
              <ScoreBar value={candidate.longterm_score} />
              <span>{formatNumber(candidate.longterm_score, 1)}</span>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
