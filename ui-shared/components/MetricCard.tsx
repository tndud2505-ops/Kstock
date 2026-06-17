import type { ReactNode } from "react";

export function MetricCard({
  label,
  value,
  hint,
  accent = false,
  extra,
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  accent?: boolean;
  extra?: ReactNode;
}) {
  return (
    <div
      style={{
        padding: "0.9rem 1rem",
        borderRadius: "8px",
        border: "1px solid rgba(18,32,51,0.12)",
        background: accent ? "rgba(24,87,199,0.06)" : "#ffffff",
        minWidth: 0,
      }}
    >
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: "0.5rem",
        }}
      >
        <p style={{ margin: 0, color: "#64748b", fontSize: "0.84rem" }}>{label}</p>
        {extra}
      </div>
      <strong style={{ display: "block", marginTop: "0.3rem", fontSize: "1.15rem" }}>{value}</strong>
      {hint ? <p style={{ margin: "0.35rem 0 0", color: "#64748b", fontSize: "0.88rem" }}>{hint}</p> : null}
    </div>
  );
}
