import type { SignalRow } from "./scan";

export type StockDetail = SignalRow;

export type Candle = {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  ma5?: number;
  ma20?: number;
  ma60?: number;
  ma120?: number;
};

export type StockChartPayload = {
  code: string;
  name: string;
  period: number;
  box_upper?: number | null;
  box_lower?: number | null;
  candles: Candle[];
  foreign_avg?: Record<string, number | null>;
  foreign_avg_source?: "scan_snapshot" | "close_placeholder";
};
