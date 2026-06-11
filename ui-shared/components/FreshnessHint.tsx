import { formatDateTime } from "../utils/formatters";

export function FreshnessHint({
  scannedAt,
  updatedAt,
}: {
  scannedAt?: string | null;
  updatedAt?: string | null;
}) {
  return (
    <p style={{ margin: "0 0 1rem", color: "#64748b" }}>
      Snapshot {formatDateTime(scannedAt)} | Updated {formatDateTime(updatedAt)}
    </p>
  );
}
