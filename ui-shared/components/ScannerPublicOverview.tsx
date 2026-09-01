import { EmptyState } from "./EmptyState";
import { ScannerResultsTable } from "./ScannerResultsTable";
import { SignalSnapshotStrip } from "./SignalSnapshotStrip";
import type { PublicSignalRow, PublicSnapshotMeta } from "../types/publicSignals";
import type { CSSProperties, PointerEvent as ReactPointerEvent, ReactNode } from "react";

type SignalRowLike = Partial<PublicSignalRow> & Pick<PublicSignalRow, "code" | "name" | "signal_state">;

export function ScannerPublicOverview<T extends SignalRowLike>({
  rows,
  summaryRows,
  snapshotMeta,
  showStateColumn = true,
  renderCodeCell,
  renderNameCell,
  renderStateCell,
  renderTotalCell,
  renderPatternCell,
  trailingColumns,
  limit,
  showSnapshotStrip = true,
  tableClassName,
  tableShellClassName,
  tableStyle,
  onNameColumnResizeStart,
  renderTotalHeader,
  renderPatternHeader,
  renderMobileSummary,
  renderMobileBadge,
  renderMobilePrimaryMetric,
  mobilePrimaryLabel,
  renderMobileSecondaryMetric,
  mobileSecondaryLabel,
  showMobileSecondaryMetric,
  renderMobileExplanation,
  renderMobileDetailHref,
  renderMobileDetailLink,
  renderMobileTitleLink,
  mobileVariant,
  mobileRankOffset,
  mobileBoundary,
  emptyTitle = "종목 흐름 데이터가 없습니다",
  emptyDescription = "검색어나 필터를 바꿔 다시 확인해보세요.",
}: {
  rows: T[];
  summaryRows?: T[];
  snapshotMeta?: PublicSnapshotMeta | null;
  showStateColumn?: boolean;
  renderCodeCell?: (row: T, normalized: PublicSignalRow) => ReactNode;
  renderNameCell?: (row: T, normalized: PublicSignalRow) => ReactNode;
  renderStateCell?: (row: T, normalized: PublicSignalRow) => ReactNode;
  renderTotalCell?: (row: T, normalized: PublicSignalRow) => ReactNode;
  renderPatternCell?: (row: T, normalized: PublicSignalRow) => ReactNode;
  trailingColumns?: Array<{
    header: ReactNode;
    dataLabel: string;
    renderCell: (row: T, normalized: PublicSignalRow) => ReactNode;
    headerStyle?: CSSProperties;
    cellStyle?: CSSProperties;
  }>;
  limit?: number;
  showSnapshotStrip?: boolean;
  tableClassName?: string;
  tableShellClassName?: string;
  tableStyle?: CSSProperties;
  onNameColumnResizeStart?: (event: ReactPointerEvent<HTMLButtonElement>) => void;
  renderTotalHeader?: ReactNode;
  renderPatternHeader?: ReactNode;
  renderMobileSummary?: (row: T, normalized: PublicSignalRow) => ReactNode;
  renderMobileBadge?: (row: T, normalized: PublicSignalRow) => ReactNode;
  renderMobilePrimaryMetric?: (row: T, normalized: PublicSignalRow) => ReactNode;
  mobilePrimaryLabel?: ReactNode;
  renderMobileSecondaryMetric?: (row: T, normalized: PublicSignalRow) => ReactNode;
  mobileSecondaryLabel?: ReactNode;
  showMobileSecondaryMetric?: boolean;
  renderMobileExplanation?: (row: T, normalized: PublicSignalRow) => ReactNode;
  renderMobileDetailHref?: (row: T, normalized: PublicSignalRow) => string;
  renderMobileDetailLink?: (href: string, row: T, normalized: PublicSignalRow) => ReactNode;
  renderMobileTitleLink?: (href: string, row: T, normalized: PublicSignalRow, children: ReactNode) => ReactNode;
  mobileVariant?: "standard" | "decision";
  mobileRankOffset?: number;
  mobileBoundary?: ReactNode;
  emptyTitle?: string;
  emptyDescription?: string;
}) {
  const visibleRows = typeof limit === "number" ? rows.slice(0, Math.max(1, limit)) : rows;

  return (
    <section className="shared-overview-block">
      {mobileBoundary ? <p className="scanner-mobile-boundary">{mobileBoundary}</p> : null}
      {showSnapshotStrip ? (
        <SignalSnapshotStrip rows={summaryRows ?? rows} snapshotMeta={snapshotMeta} />
      ) : null}
      {!visibleRows.length ? (
        <EmptyState title={emptyTitle} description={emptyDescription} />
      ) : (
        <ScannerResultsTable
          rows={visibleRows}
          showStateColumn={showStateColumn}
          tableClassName={tableClassName}
          tableShellClassName={tableShellClassName}
          tableStyle={tableStyle}
          onNameColumnResizeStart={onNameColumnResizeStart}
          renderTotalHeader={renderTotalHeader}
          renderPatternHeader={renderPatternHeader}
          renderCodeCell={renderCodeCell}
          renderNameCell={renderNameCell}
          renderStateCell={renderStateCell}
          renderTotalCell={renderTotalCell}
          renderPatternCell={renderPatternCell}
          renderMobileSummary={renderMobileSummary}
          renderMobileBadge={renderMobileBadge}
          renderMobilePrimaryMetric={renderMobilePrimaryMetric}
          mobilePrimaryLabel={mobilePrimaryLabel}
          renderMobileSecondaryMetric={renderMobileSecondaryMetric}
          mobileSecondaryLabel={mobileSecondaryLabel}
          showMobileSecondaryMetric={showMobileSecondaryMetric}
          renderMobileExplanation={renderMobileExplanation}
          renderMobileDetailHref={renderMobileDetailHref}
          renderMobileDetailLink={renderMobileDetailLink}
          renderMobileTitleLink={renderMobileTitleLink}
          mobileVariant={mobileVariant}
          mobileRankOffset={mobileRankOffset}
          trailingColumns={trailingColumns}
        />
      )}
    </section>
  );
}
