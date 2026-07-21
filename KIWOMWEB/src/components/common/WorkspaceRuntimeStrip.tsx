import { StatusBadge } from "./StatusBadge";
import type { WorkspaceHealth, WorkspaceSignature } from "../../types/api";

function formatRuntimeDateTime(value?: string | null) {
  if (!value) return "--";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("ko-KR", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}

export function WorkspaceRuntimeStrip({
  health,
  signature,
  loading = false,
  errorMessage,
  showTechnicalMeta = true,
}: {
  health?: WorkspaceHealth;
  signature?: WorkspaceSignature;
  loading?: boolean;
  errorMessage?: string | null;
  showTechnicalMeta?: boolean;
}) {
  const signatureShort = signature?.workspace_signature?.slice(0, 8) || "--";
  const runtimeTone = errorMessage ? "danger" : health?.snapshot_is_stale ? "warning" : "positive";
  const runtimeLabel = errorMessage ? "runtime unknown" : health?.snapshot_is_stale ? "runtime stale" : "runtime fresh";

  return (
    <div className="longterm-policy-line">
      <StatusBadge tone={runtimeTone}>{runtimeLabel}</StatusBadge>
      {showTechnicalMeta ? <StatusBadge tone="muted">{loading ? "runtime loading" : `pid ${signature?.pid ?? "--"}`}</StatusBadge> : null}
      <span>{`snapshot ${formatRuntimeDateTime(health?.snapshot_at)}`}</span>
      <span>{`server ${formatRuntimeDateTime(health?.server_time)}`}</span>
      {showTechnicalMeta ? <span>{`sig ${signatureShort}`}</span> : null}
      {typeof health?.snapshot_age_minutes === "number" ? <span>{`${Math.round(health.snapshot_age_minutes)}m old`}</span> : null}
      {errorMessage ? <span>{errorMessage}</span> : null}
    </div>
  );
}
