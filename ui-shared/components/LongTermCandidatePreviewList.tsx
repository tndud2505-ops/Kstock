import { normalizePublicLongTermBoard } from "../adapters/publicReadModels";
import type { PublicLongTermBoard, PublicLongTermCandidate } from "../types/publicLongterm";
import { formatInteger, formatNumber } from "../utils/formatters";
import { ScoreBar } from "./ScoreBar";
import { StatusBadge } from "./StatusBadge";

function toneForBucket(bucket: string | null | undefined): "positive" | "warning" | "danger" | "muted" | "info" {
  if (bucket === "core_review") return "positive";
  if (bucket === "watch_review") return "info";
  if (bucket === "risk_review") return "warning";
  if (bucket === "data_check") return "danger";
  return "muted";
}

function labelForBucket(bucket: string | null | undefined) {
  const labels: Record<string, string> = {
    core_review: "주요 흐름",
    watch_review: "관찰",
    risk_review: "주의",
    data_check: "데이터 확인",
  };
  return labels[bucket || ""] || bucket;
}

function labelForScoreState(state: string | null | undefined) {
  const labels: Record<string, string> = {
    score_input_ready: "점수 반영",
    official_but_not_ready: "확인 중",
    watch_only: "관찰",
  };
  return labels[state || ""] || state;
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
              <p>{`${candidate.code}${candidate.rank ? ` - #${candidate.rank}` : ""}${candidate.industry ? ` - ${candidate.industry}` : ""}`}</p>
              <div className="shared-inline-meta">
                {candidate.review_bucket ? <StatusBadge tone={toneForBucket(candidate.review_bucket)}>{labelForBucket(candidate.review_bucket)}</StatusBadge> : null}
                {candidate.score_state ? <span>{labelForScoreState(candidate.score_state)}</span> : null}
                {candidate.linked_themes?.length ? <span>{candidate.linked_themes.slice(0, 2).join(", ")}</span> : null}
              </div>
              {candidate.research_note || candidate.watch_reason ? (
                <p>{candidate.research_note || candidate.watch_reason}</p>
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
