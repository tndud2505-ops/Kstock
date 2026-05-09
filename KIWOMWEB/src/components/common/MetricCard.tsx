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
    <article className={`metric-card${accent ? " metric-card-accent" : ""}`}>
      <div className="metric-card-head">
        <span className="metric-card-label">{label}</span>
        {extra}
      </div>
      <strong className="metric-card-value">{value}</strong>
      {hint ? <p className="metric-card-hint">{hint}</p> : null}
    </article>
  );
}
