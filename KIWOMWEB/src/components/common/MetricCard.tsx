import type { ReactNode } from "react";

type MetricCardTone = "positive" | "warning" | "danger" | "muted" | "info";

export function MetricCard({
  label,
  value,
  hint,
  accent = false,
  extra,
  className = "",
  tone = "muted",
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  accent?: boolean;
  extra?: ReactNode;
  className?: string;
  tone?: MetricCardTone;
}) {
  return (
    <article
      className={`metric-card metric-card-${tone}${accent ? " metric-card-accent" : ""}${className ? ` ${className}` : ""}`.trim()}
    >
      <div className="metric-card-head">
        <span className="metric-card-label">{label}</span>
        {extra}
      </div>
      <strong className="metric-card-value">{value}</strong>
      {hint ? <p className="metric-card-hint">{hint}</p> : null}
    </article>
  );
}
