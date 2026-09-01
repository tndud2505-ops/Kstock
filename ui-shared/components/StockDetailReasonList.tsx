import { EmptyState } from "./EmptyState";

export function StockDetailReasonList({
  title,
  reasons,
  limit,
  showHeader = true,
  emptyTitle = "아직 표시할 근거가 없습니다",
  emptyDescription = "종목 자료가 쌓이면 필터값에 반영된 근거를 보여줍니다.",
}: {
  title?: string;
  reasons?: string[] | null;
  limit?: number;
  showHeader?: boolean;
  emptyTitle?: string;
  emptyDescription?: string;
}) {
  const visibleReasons = (reasons || []).filter(Boolean).slice(0, typeof limit === "number" ? Math.max(1, limit) : undefined);

  return (
    <section
      className="stock-detail-reason-list"
      data-stock-detail-reason-list="true"
    >
      {showHeader ? (
        <div className="stock-detail-reason-head">
          <strong>{title}</strong>
          <span>{visibleReasons.length}개</span>
        </div>
      ) : null}
      {!visibleReasons.length ? (
        <EmptyState title={emptyTitle} description={emptyDescription} />
      ) : (
        <div className="stock-detail-reason-grid">
          {visibleReasons.map((reason) => (
            <div
              key={reason}
              className="stock-detail-reason-row"
              data-stock-detail-reason="true"
            >
              <span>{reason}</span>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
