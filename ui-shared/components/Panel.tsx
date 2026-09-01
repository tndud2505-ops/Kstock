import type { PropsWithChildren, ReactNode } from "react";

export function Panel({
  title,
  subtitle,
  children,
  actions,
  className,
  hideHeader = false,
}: PropsWithChildren<{ title: string; subtitle?: ReactNode | null; actions?: ReactNode; className?: string; hideHeader?: boolean }>) {
  return (
    <section
      className={className}
      style={{
        background: "#ffffff",
        border: "1px solid rgba(18,32,51,0.12)",
        borderRadius: "8px",
        boxShadow: "0 8px 24px rgba(18,32,51,0.04)",
        minWidth: 0,
        padding: "1rem 1.1rem",
      }}
    >
      {hideHeader ? null : (
        <header className="panel-header" style={{ display: "flex", justifyContent: "space-between", gap: "1rem", marginBottom: "1rem", minWidth: 0, flexWrap: "wrap" }}>
          <div className="panel-header-copy" style={{ minWidth: 0 }}>
            <h2 style={{ margin: 0, fontSize: "1.05rem" }}>{title}</h2>
            {subtitle ? <p style={{ margin: "0.35rem 0 0", color: "#64748b" }}>{subtitle}</p> : null}
          </div>
          {actions}
        </header>
      )}
      {children}
    </section>
  );
}
