import { formatDateTime } from "../utils/formatters";

export function FreshnessHint({
  scannedAt,
  updatedAt,
}: {
  scannedAt?: string | null;
  updatedAt?: string | null;
}) {
  const items = [
    scannedAt ? `기준 ${formatDateTime(scannedAt)}` : null,
    updatedAt ? `업데이트 ${formatDateTime(updatedAt)}` : null,
  ].filter((item): item is string => Boolean(item));

  if (items.length === 0) return null;

  return (
    <p style={{ margin: "0 0 1rem", color: "#64748b" }}>
      {items.join(" · ")}
    </p>
  );
}
