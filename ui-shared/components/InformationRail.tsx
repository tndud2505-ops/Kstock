import type { ReactNode } from "react";

export type InformationRailItem = {
  key?: string;
  label: string;
  value: ReactNode;
  tone?: "positive" | "negative" | "warning" | "muted" | "info";
};

export function InformationRail({
  items,
  ariaLabel,
  className = "",
}: {
  items: InformationRailItem[];
  ariaLabel: string;
  className?: string;
}) {
  const visibleItems = items.filter((item) => item.value !== null && item.value !== undefined && item.value !== false);
  if (!visibleItems.length) return null;

  return (
    <dl className={`shared-info-rail${className ? ` ${className}` : ""}`} aria-label={ariaLabel}>
      {visibleItems.map((item, index) => (
        <div key={item.key || `${item.label}-${index}`} className={item.tone ? `is-${item.tone}` : undefined}>
          <dt>{item.label}</dt>
          <dd>{item.value}</dd>
        </div>
      ))}
    </dl>
  );
}
