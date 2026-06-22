import { EmptyState } from "./EmptyState";
import { FreshnessHint } from "./FreshnessHint";
import { LongTermCandidatePreviewList } from "./LongTermCandidatePreviewList";
import { LongTermIndustryExplorer } from "./LongTermIndustryExplorer";
import { LongTermSnapshotStrip } from "./LongTermSnapshotStrip";
import { LongTermStockWorkspace } from "./LongTermStockWorkspace";
import { LongTermThemeSummaryList } from "./LongTermThemeSummaryList";
import type { PublicLongTermBoard, PublicLongTermCandidate, PublicLongTermTaxonomy } from "../types/publicLongterm";
import type { PublicSignalRow } from "../types/publicSignals";

export function LongTermPublicOverview({
  board,
  contextLabel,
  candidateHrefBuilder,
  candidateLimit = 8,
  themeLimit = 8,
  emptyTitle = "장기 리서치 데이터가 없습니다",
  emptyDescription = "산업군 데이터가 연결되면 관심 종목과 테마 흐름이 표시됩니다.",
  taxonomy,
  scannerRows = [],
  scannerSnapshotAt = null,
  showIndustryExplorer = false,
  showSnapshotStrip = true,
  showFreshnessHint = true,
  showCandidatePreview = true,
  showThemePreview = true,
  isLoading = false,
}: {
  board: Partial<PublicLongTermBoard> | null | undefined;
  contextLabel: string;
  candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string;
  candidateLimit?: number;
  themeLimit?: number;
  emptyTitle?: string;
  emptyDescription?: string;
  taxonomy?: Partial<PublicLongTermTaxonomy> | null | undefined;
  scannerRows?: PublicSignalRow[];
  scannerSnapshotAt?: string | null;
  showIndustryExplorer?: boolean;
  showSnapshotStrip?: boolean;
  showFreshnessHint?: boolean;
  showCandidatePreview?: boolean;
  showThemePreview?: boolean;
  isLoading?: boolean;
}) {
  const hasCandidates = Boolean(showCandidatePreview && board?.candidates?.length);
  const hasThemes = Boolean(showThemePreview && board?.themes?.length);
  const shouldShowOverviewEmpty = !showIndustryExplorer && !hasCandidates && !hasThemes;

  return (
    <section className="shared-overview-block">
      {showSnapshotStrip ? <LongTermSnapshotStrip board={board} contextLabel={contextLabel} candidateHrefBuilder={candidateHrefBuilder} /> : null}
      {showFreshnessHint ? <FreshnessHint scannedAt={board?.snapshot_scanned_at ?? null} updatedAt={board?.updated_at ?? null} /> : null}
      {shouldShowOverviewEmpty ? (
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
      {showIndustryExplorer ? (
        <LongTermStockWorkspace
          board={board}
          taxonomy={taxonomy}
          scannerSnapshotAt={scannerSnapshotAt}
          candidateHrefBuilder={candidateHrefBuilder}
          isLoading={isLoading}
        />
      ) : null}
    </section>
  );
}
