export function EmptyState({ title, description }: { title: string; description?: string | null }) {
  return (
    <div
      style={{
        padding: "1rem",
        borderRadius: "16px",
        border: "1px dashed rgba(18,32,51,0.16)",
        background: "rgba(238,243,251,0.6)",
      }}
    >
      <strong>{title}</strong>
      {description ? <p style={{ margin: "0.4rem 0 0", color: "#64748b" }}>{description}</p> : null}
    </div>
  );
}
