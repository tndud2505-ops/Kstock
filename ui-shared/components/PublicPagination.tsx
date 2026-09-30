import { useRef } from "react";

export const PUBLIC_LIST_PAGE_SIZE = 20;

export function PublicPagination({ pageIndex, pageCount, onSelect, label }: {
  pageIndex: number;
  pageCount: number;
  onSelect: (index: number) => void;
  label: string;
}) {
  const navigationRef = useRef<HTMLElement>(null);
  if (pageCount < 1) return null;
  const current = Math.max(0, Math.min(pageIndex, pageCount - 1));
  const start = Math.max(0, Math.min(current - 2, pageCount - 5));
  const pages = Array.from({ length: Math.min(5, pageCount) }, (_, index) => start + index);
  const selectPage = (index: number) => {
    onSelect(index);
    const list = navigationRef.current?.parentElement;
    list?.querySelectorAll(".scanner-data-table-shell, .daily-lead-lag-table, .anomaly-hub-table-shell")
      .forEach((table) => { table.scrollTop = 0; });
    if (list && list.getBoundingClientRect().top < 0) list.scrollIntoView({ block: "start" });
  };
  const pageButton = (index: number) => (
    <button key={index} type="button" className={`scanner-page-number${index === current ? " active" : ""}`}
      aria-label={`${index + 1}페이지`} aria-current={index === current ? "page" : undefined}
      onClick={() => selectPage(index)}>{index + 1}</button>
  );
  return <nav ref={navigationRef} className="scanner-pagination public-pagination" aria-label={label}>
    <div className="scanner-page-number-group">
      <button type="button" className="scanner-page-nav" disabled={current === 0} onClick={() => selectPage(current - 1)}>이전</button>
      {start > 0 ? pageButton(0) : null}
      {start > 1 ? <span className="scanner-page-gap" aria-hidden="true">…</span> : null}
      {pages.map(pageButton)}
      {start + pages.length < pageCount - 1 ? <span className="scanner-page-gap" aria-hidden="true">…</span> : null}
      {start + pages.length < pageCount ? pageButton(pageCount - 1) : null}
      <button type="button" className="scanner-page-nav" disabled={current === pageCount - 1} onClick={() => selectPage(current + 1)}>다음</button>
    </div>
  </nav>;
}
