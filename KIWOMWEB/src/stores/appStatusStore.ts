import { create } from "zustand";

export type AppMode = "readonly" | "paper" | "real";
export type BackendState = "checking" | "reachable" | "unreachable";
export type ScanStatus = "idle" | "running" | "completed" | "failed" | "unavailable";
export type TradeStatus = "stopped" | "running" | "warning" | "unavailable";

type AppStatusState = {
  backendState: BackendState;
  backendReachable: boolean;
  kiwoomConnected: boolean;
  mode: AppMode;
  scanStatus: ScanStatus;
  autotradeStatus: TradeStatus;
  lastSyncAt: string | null;
  latestNotice: string;
  setShellStatus: (payload: Partial<Omit<AppStatusState, "setShellStatus" | "setLatestNotice">>) => void;
  setLatestNotice: (notice: string) => void;
};

export const useAppStatusStore = create<AppStatusState>((set) => ({
  backendState: "checking",
  backendReachable: false,
  kiwoomConnected: false,
  mode: "readonly",
  scanStatus: "idle",
  autotradeStatus: "stopped",
  lastSyncAt: null,
  latestNotice: "백엔드 상태 확인 중",
  setShellStatus: (payload) => set(payload),
  setLatestNotice: (latestNotice) => set({ latestNotice }),
}));
