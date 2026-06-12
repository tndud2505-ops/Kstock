import type { PropsWithChildren, ReactNode } from "react";

export function Panel({
  title,
  subtitle,
  children,
  actions,
}: PropsWithChildren<{ title: string; subtitle?: string | null; actions?: ReactNode }>) {
  return (
    <section
      style={{
        background: "#ffffff",
        border: "1px solid rgba(18,32,51,0.12)",
        borderRadius: "18px",
        boxShadow: "0 16px 40px rgba(18,32,51,0.08)",
        padding: "1rem 1.1rem",
        minWidth: 0,
      }}
    >
      <header style={{ display: "flex", justifyContent: "space-between", gap: "1rem", marginBottom: "1rem", flexWrap: "wrap" }}>
        <div style={{ minWidth: 0 }}>
          <h2 style={{ margin: 0, fontSize: "1.05rem" }}>{title}</h2>
          {subtitle ? <p style={{ margin: "0.35rem 0 0", color: "#64748b" }}>{subtitle}</p> : null}
        </div>
        {actions ? <div style={{ minWidth: 0, maxWidth: "100%" }}>{actions}</div> : null}
      </header>
      {children}
    </section>
  );
}
