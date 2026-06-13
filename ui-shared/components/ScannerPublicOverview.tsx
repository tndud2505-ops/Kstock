import { EmptyState } from "./EmptyState";
import { ScannerResultsTable } from "./ScannerResultsTable";
import { SignalSnapshotStrip } from "./SignalSnapshotStrip";
import type { PublicSignalRow } from "../types/publicSignals";
import type { ReactNode } from "react";

type SignalRowLike = Partial<PublicSignalRow> & Pick<PublicSignalRow, "code" | "name" | "signal_state">;

export function ScannerPublicOverview<T extends SignalRowLike>({
  rows,
  contextLabel,
  topHrefBuilder,
  renderCodeCell,
  renderNameCell,
  renderTotalCell,
  renderPatternCell,
  limit,
  emptyTitle = "종목 흐름 데이터가 없습니다",
  emptyDescription = "검색어나 필터를 바꿔 다시 확인해보세요.",
}: {
  rows: T[];
  contextLabel: string;
  topHrefBuilder?: (row: PublicSignalRow) => string;
  renderCodeCell?: (row: T, normalized: PublicSignalRow) => ReactNode;
  renderNameCell?: (row: T, normalized: PublicSignalRow) => ReactNode;
  renderTotalCell?: (row: T, normalized: PublicSignalRow) => ReactNode;
  renderPatternCell?: (row: T, normalized: PublicSignalRow) => ReactNode;
  limit?: number;
  emptyTitle?: string;
  emptyDescription?: string;
}) {
  const visibleRows = typeof limit === "number" ? rows.slice(0, Math.max(1, limit)) : rows;

  return (
    <section className="shared-overview-block">
      <SignalSnapshotStrip rows={rows} contextLabel={contextLabel} topHrefBuilder={topHrefBuilder} />
      {!visibleRows.length ? (
        <EmptyState title={emptyTitle} description={emptyDescription} />
      ) : (
        <ScannerResultsTable
          rows={visibleRows}
          renderCodeCell={renderCodeCell}
          renderNameCell={renderNameCell}
          renderTotalCell={renderTotalCell}
          renderPatternCell={renderPatternCell}
        />
      )}
    </section>
  );
}
