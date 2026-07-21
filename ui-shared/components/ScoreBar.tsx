export function ScoreBar({ value }: { value: number | null | undefined }) {
  const safeValue = typeof value === "number" && Number.isFinite(value) ? Math.max(0, Math.min(100, value)) : 0;
  return (
    <div
      style={{
        width: "100%",
        height: "0.55rem",
        borderRadius: "999px",
        background: "rgba(18,32,51,0.08)",
        overflow: "hidden",
      }}
      aria-label={`score ${safeValue.toFixed(1)}`}
    >
      <div
        style={{
          width: `${safeValue}%`,
          height: "100%",
          background: safeValue >= 70 ? "#167a56" : safeValue >= 40 ? "#3257c8" : "#a06a0b",
        }}
      />
    </div>
  );
}
