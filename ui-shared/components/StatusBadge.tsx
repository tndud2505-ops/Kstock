import type { CSSProperties, ReactNode } from "react";

type Tone = "positive" | "warning" | "danger" | "muted" | "info";

const toneStyle: Record<Tone, CSSProperties> = {
  positive: { background: "rgba(22,122,86,0.12)", color: "#167a56" },
  warning: { background: "rgba(160,106,11,0.14)", color: "#a06a0b" },
  danger: { background: "rgba(182,60,60,0.12)", color: "#b63c3c" },
  muted: { background: "rgba(100,116,139,0.14)", color: "#64748b" },
  info: { background: "rgba(50,87,200,0.12)", color: "#3257c8" },
};

export function StatusBadge({ children, tone = "muted" }: { children: ReactNode; tone?: Tone }) {
  return (
    <span
      style={{
        display: "inline-flex",
        alignItems: "center",
        padding: "0.3rem 0.6rem",
        borderRadius: "999px",
        fontSize: "0.8rem",
        fontWeight: 700,
        lineHeight: 1.35,
        maxWidth: "100%",
        overflowWrap: "anywhere",
        textAlign: "center",
        ...toneStyle[tone],
      }}
    >
      {children}
    </span>
  );
}
