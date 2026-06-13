import { EmptyState } from "./EmptyState";
import { FreshnessHint } from "./FreshnessHint";
import { LongTermCandidatePreviewList } from "./LongTermCandidatePreviewList";
import { LongTermSnapshotStrip } from "./LongTermSnapshotStrip";
import { LongTermThemeSummaryList } from "./LongTermThemeSummaryList";
import type { PublicLongTermBoard, PublicLongTermCandidate } from "../types/publicLongterm";

export function LongTermPublicOverview({
  board,
  contextLabel,
  candidateHrefBuilder,
  candidateLimit = 8,
  themeLimit = 8,
  emptyTitle = "산업군 흐름 데이터가 없습니다",
  emptyDescription = "검색어나 필터를 바꿔 다시 확인해보세요.",
}: {
  board: Partial<PublicLongTermBoard> | null | undefined;
  contextLabel: string;
  candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string;
  candidateLimit?: number;
  themeLimit?: number;
  emptyTitle?: string;
  emptyDescription?: string;
}) {
  const hasCandidates = Boolean(board?.candidates?.length);
  const hasThemes = Boolean(board?.themes?.length);

  return (
    <section className="shared-overview-block">
      <LongTermSnapshotStrip board={board} contextLabel={contextLabel} candidateHrefBuilder={candidateHrefBuilder} />
      <FreshnessHint scannedAt={board?.snapshot_scanned_at ?? null} updatedAt={board?.updated_at ?? null} />
      {!hasCandidates && !hasThemes ? (
        <EmptyState title={emptyTitle} description={emptyDescription} />
      ) : (
        <div className="shared-overview-grid">
          {hasCandidates ? (
            <LongTermCandidatePreviewList
              board={board}
              contextLabel="종목 미리보기"
              candidateHrefBuilder={candidateHrefBuilder}
              limit={candidateLimit}
            />
          ) : null}
          {hasThemes ? <LongTermThemeSummaryList board={board} contextLabel="테마 미리보기" limit={themeLimit} /> : null}
        </div>
      )}
    </section>
  );
}
