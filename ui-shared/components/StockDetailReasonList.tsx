import { EmptyState } from "./EmptyState";

export function StockDetailReasonList({
  title,
  reasons,
  limit,
  emptyTitle = "아직 표시할 근거가 없습니다",
  emptyDescription = "종목 자료가 쌓이면 필터값에 반영된 근거를 보여줍니다.",
}: {
  title: string;
  reasons?: string[] | null;
  limit?: number;
  emptyTitle?: string;
  emptyDescription?: string;
}) {
  const visibleReasons = (reasons || []).filter(Boolean).slice(0, typeof limit === "number" ? Math.max(1, limit) : undefined);

  return (
    <section
      style={{
        display: "grid",
        gap: "0.75rem",
      }}
    >
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: "0.75rem",
        }}
      >
        <strong>{title}</strong>
        <span style={{ color: "rgba(18,32,51,0.58)", fontSize: "0.92rem" }}>{visibleReasons.length}개</span>
      </div>
      {!visibleReasons.length ? (
        <EmptyState title={emptyTitle} description={emptyDescription} />
      ) : (
        <div
          style={{
            display: "grid",
            gap: "0.75rem",
          }}
        >
          {visibleReasons.map((reason) => (
            <div
              key={reason}
              style={{
                display: "flex",
                gap: "0.75rem",
                padding: "0.9rem 1rem",
                background: "rgba(24,87,199,0.06)",
                border: "1px solid rgba(18,32,51,0.1)",
                borderRadius: "8px",
              }}
            >
              <span>{reason}</span>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
