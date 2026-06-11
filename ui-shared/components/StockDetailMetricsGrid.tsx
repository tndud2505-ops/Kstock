import type { ReactNode } from "react";
import { MetricCard } from "./MetricCard";

export type StockDetailMetricItem = {
  key: string;
  label: string;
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
      style={{
        display: "grid",
        gap: "0.75rem",
        gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
      }}
    >
      {items.map((item) => (
        <MetricCard key={item.key} label={item.label} value={item.value} hint={item.hint} accent={item.accent} />
      ))}
    </div>
  );
}
