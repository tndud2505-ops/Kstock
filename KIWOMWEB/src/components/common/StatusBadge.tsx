import type { ReactNode } from "react";

type BadgeTone = "positive" | "warning" | "danger" | "muted" | "info";

const toneMap: Record<BadgeTone, string> = {
  positive: "badge badge-positive",
  warning: "badge badge-warning",
  danger: "badge badge-danger",
  muted: "badge badge-muted",
  info: "badge badge-info",
};

export function StatusBadge({ tone, children }: { tone: BadgeTone; children: ReactNode }) {
  return <span className={toneMap[tone]}>{children}</span>;
}
