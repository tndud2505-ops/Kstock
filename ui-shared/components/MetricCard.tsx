import type { ReactNode } from "react";

export function MetricCard({
  label,
  value,
  hint,
  accent = false,
  extra,
  className,
}: {
  label: ReactNode;
  value: ReactNode;
  hint?: ReactNode;
  accent?: boolean;
  extra?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={`metric-card${accent ? " is-accent" : ""}${className ? ` ${className}` : ""}`}
      data-stock-detail-metric-card="true"
      style={{
        padding: "0.8rem 0.85rem",
        borderRadius: "8px",
        border: "1px solid rgba(18,32,51,0.12)",
        background: accent ? "rgba(24,87,199,0.06)" : "#ffffff",
        minWidth: 0,
      }}
    >
      <div
        className="metric-card-head"
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: "0.5rem",
        }}
      >
        <p style={{ margin: 0, color: "#64748b", fontSize: "0.82rem" }}>{label}</p>
        {extra}
      </div>
      <strong className="metric-card-value" style={{ display: "block", marginTop: "0.28rem", fontSize: "1.05rem" }}>
        {value}
      </strong>
      {hint ? (
        <p className="metric-card-hint" style={{ margin: "0.3rem 0 0", color: "#64748b", fontSize: "0.84rem" }}>
          {hint}
        </p>
      ) : null}
    </div>
  );
}
