import { create } from "zustand";

type SelectedStockSource = "scan" | "watchlist" | "autotrade" | "deep-link";

type SelectedStockState = {
  selectedCode: string | null;
  selectedName: string | null;
  selectedSource: SelectedStockSource | null;
  setSelectedStock: (payload: {
    code: string;
    name?: string | null;
    source?: SelectedStockSource | null;
  }) => void;
  clearSelectedStock: () => void;
};

export const useSelectedStockStore = create<SelectedStockState>((set) => ({
  selectedCode: null,
  selectedName: null,
  selectedSource: null,
  setSelectedStock: ({ code, name = null, source = "scan" }) =>
    set({
      selectedCode: code,
      selectedName: name,
      selectedSource: source,
    }),
  clearSelectedStock: () =>
    set({
      selectedCode: null,
      selectedName: null,
      selectedSource: null,
    }),
}));
