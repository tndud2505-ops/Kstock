import type { AutoTradeState } from "../types/autotrade";

export type AutoTradeScanStatusMeta = {
  candidateSnapshotStale: boolean;
  usesReferenceSnapshot: boolean;
  label: string;
  compactValue: string;
};

export type AutoTradeScanCoverageSummary = {
  total: number;
  pass: number;
  candidateCount: number | null;
};

function positiveNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : null;
}

function nonNegativeNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 ? value : null;
}

export function getAutoTradeScanStatusMeta(
  state: AutoTradeState,
  options?: { inProgress?: boolean },
): AutoTradeScanStatusMeta {
  const inProgress = options?.inProgress === true || state.scan_refresh_in_progress === true;
  const usesStartReferenceSnapshot = state.start_reference_snapshot_ready === true;
  const candidateSnapshotStale = Boolean(
    (state.real_scan_fresh === false && !usesStartReferenceSnapshot) || !state.snapshot_scanned_at,
  );
  const usesReferenceSnapshot =
    !inProgress && Boolean(usesStartReferenceSnapshot || (state.snapshot_refresh_due && !candidateSnapshotStale));

  if (inProgress) {
    return {
      candidateSnapshotStale,
      usesReferenceSnapshot: false,
      label: "스캔 진행 중",
      compactValue: "갱신 중",
    };
  }

  if (usesReferenceSnapshot) {
    return {
      candidateSnapshotStale,
      usesReferenceSnapshot,
      label: "기준 스냅샷",
      compactValue: "기준",
    };
  }

  if (candidateSnapshotStale) {
    return {
      candidateSnapshotStale,
      usesReferenceSnapshot,
      label: "스캔 갱신 필요",
      compactValue: "갱신 필요",
    };
  }

  return {
    candidateSnapshotStale,
    usesReferenceSnapshot,
    label: "최신 스캔",
    compactValue: "최신",
  };
}

export function getAutoTradeLastScanCoverageSummary(
  state: AutoTradeState,
): AutoTradeScanCoverageSummary | null {
  const progress = state.last_start_scan_refresh_progress;
  const result = state.last_start_scan_refresh_result;
  const total =
    positiveNumber(progress?.total) ??
    positiveNumber(result?.target_universe_size) ??
    positiveNumber(result?.full_universe_size);

  if (!total) return null;

  return {
    total,
    pass: nonNegativeNumber(progress?.pass) ?? 0,
    candidateCount: nonNegativeNumber(state.candidate_count),
  };
}
