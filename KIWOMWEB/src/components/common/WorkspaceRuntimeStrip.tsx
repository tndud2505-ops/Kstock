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
}: {
  health?: WorkspaceHealth;
  signature?: WorkspaceSignature;
  loading?: boolean;
  errorMessage?: string | null;
}) {
  const signatureShort = signature?.workspace_signature?.slice(0, 8) || "--";
  const runtimeTone = errorMessage ? "danger" : health?.snapshot_is_stale ? "warning" : "positive";
  const runtimeLabel = errorMessage ? "runtime unknown" : health?.snapshot_is_stale ? "runtime stale" : "runtime fresh";

  return (
    <div className="longterm-policy-line">
      <StatusBadge tone={runtimeTone}>{runtimeLabel}</StatusBadge>
      <StatusBadge tone="muted">{loading ? "runtime loading" : `pid ${signature?.pid ?? "--"}`}</StatusBadge>
      <span>{`snapshot ${formatRuntimeDateTime(health?.snapshot_at)}`}</span>
      <span>{`server ${formatRuntimeDateTime(health?.server_time)}`}</span>
      <span>{`sig ${signatureShort}`}</span>
      {typeof health?.snapshot_age_minutes === "number" ? <span>{`${Math.round(health.snapshot_age_minutes)}m old`}</span> : null}
      {errorMessage ? <span>{errorMessage}</span> : null}
    </div>
  );
}
