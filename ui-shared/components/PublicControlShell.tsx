import type { ReactNode } from "react";

export function PublicControlShell({
  search,
  meta,
  notices,
  mobileSort,
  children,
  className = "",
  headerLabel,
  headerStatus,
  headerOpen,
  onHeaderToggle,
  headerChildren,
}: {
  search: ReactNode;
  meta?: ReactNode;
  notices?: ReactNode;
  mobileSort?: ReactNode;
  children?: ReactNode;
  className?: string;
  headerLabel?: string;
  headerStatus?: ReactNode;
  headerOpen?: boolean;
  onHeaderToggle?: (open: boolean) => void;
  headerChildren?: ReactNode;
}) {
  const header = (
    <>
      <div className="public-control-header">
        <div className="public-control-search">{search}</div>
        {meta || notices ? (
          <aside className="public-control-side">
            {meta ? <div className="public-control-meta">{meta}</div> : null}
            {notices ? <div className="public-control-notices" role="note">{notices}</div> : null}
          </aside>
        ) : null}
      </div>
      {headerChildren}
    </>
  );

  return (
    <section className={`public-control-shell${className ? ` ${className}` : ""}`} aria-label="검색 및 목록 도구">
      {headerLabel ? (
        <details
          className="public-control-header-section"
          open={headerOpen}
          onToggle={(event) => onHeaderToggle?.(event.currentTarget.open)}
        >
          <summary aria-label={`${headerLabel} ${headerOpen ? "접기" : "펼치기"}`}>
            <span className="public-control-section-title">
              <strong>{headerLabel}</strong>
              {headerStatus ? <span>{headerStatus}</span> : null}
            </span>
          </summary>
          {header}
        </details>
      ) : header}
      {mobileSort ? <div className="public-control-mobile-sort">{mobileSort}</div> : null}
      {children}
    </section>
  );
}
