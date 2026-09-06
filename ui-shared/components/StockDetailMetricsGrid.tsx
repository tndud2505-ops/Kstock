import type { ReactNode } from "react";
import { MetricCard } from "./MetricCard";

export type StockDetailMetricItem = {
  key: string;
  label: ReactNode;
  value: ReactNode;
  hint?: string;
  accent?: boolean;
};

export function StockDetailMetricsGrid({ items }: { items: StockDetailMetricItem[] }) {
  if (!items.length) {
    return null;
  }

  return (
    <div
      className="stock-detail-metrics-grid"
      data-stock-detail-metrics-grid="true"
      style={{
        display: "grid",
        gap: "0.65rem",
        gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 150px), 1fr))",
      }}
    >
      {items.map((item) => (
        <MetricCard key={item.key} className="stock-detail-metric-card" label={item.label} value={item.value} hint={item.hint} accent={item.accent} />
      ))}
    </div>
  );
}
