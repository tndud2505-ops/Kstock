import type { AccountOverview } from "../types/account";
import type { AutoTradeState } from "../types/autotrade";

export function getAutoTradeSummaryRefetchMs(
  state?: AutoTradeState,
  options?: { actionBusy?: string | null },
) {
  const actionBusy = options?.actionBusy;
  if (!state) return 5_000;
  if (actionBusy === "scan" || (actionBusy === "start" && state.mode === "real")) return 1_500;
  if (state.scan_refresh_in_progress) return 1_500;
  if (state.snapshot_refresh_due || state.real_scan_fresh === false) return 5_000;
  return 15_000;
}

export function getAutoTradeAccountRefetchMs(
  account?: AccountOverview | null,
  options?: { authFlowPending?: boolean },
) {
  if (options?.authFlowPending) return 1_500;
  if (!account) return 5_000;
  if (!account.connected || !account.financial_snapshot_ready) return 5_000;
  return 15_000;
}
