import type { ReactNode } from "react";

export function PublicControlShell({
  search,
  meta,
  notices,
  settings,
  children,
  className = "",
}: {
  search: ReactNode;
  meta?: ReactNode;
  notices?: ReactNode;
  settings?: ReactNode;
  children?: ReactNode;
  className?: string;
}) {
  return (
    <section className={`public-control-shell${className ? ` ${className}` : ""}`} aria-label="검색 및 추가 설정">
      <div className="public-control-header">
        <div className="public-control-search">{search}</div>
        {meta || notices ? (
          <aside className="public-control-side">
            {meta ? <div className="public-control-meta">{meta}</div> : null}
            {notices ? <div className="public-control-notices" role="note">{notices}</div> : null}
          </aside>
        ) : null}
      </div>
      {settings ? <div className="public-control-settings">{settings}</div> : null}
      {children}
    </section>
  );
}
