import type { ReactNode } from "react";

export function PublicControlShell({
  search,
  meta,
  notices,
  mobileSort,
  children,
  className = "",
}: {
  search: ReactNode;
  meta?: ReactNode;
  notices?: ReactNode;
  mobileSort?: ReactNode;
  children?: ReactNode;
  className?: string;
}) {
  return (
    <section className={`public-control-shell${className ? ` ${className}` : ""}`} aria-label="검색 및 목록 도구">
      <div className="public-control-header">
        <div className="public-control-search">{search}</div>
        {meta || notices ? (
          <aside className="public-control-side">
            {meta ? <div className="public-control-meta">{meta}</div> : null}
            {notices ? <div className="public-control-notices" role="note">{notices}</div> : null}
          </aside>
        ) : null}
      </div>
      {mobileSort ? <div className="public-control-mobile-sort">{mobileSort}</div> : null}
      {children}
    </section>
  );
}
