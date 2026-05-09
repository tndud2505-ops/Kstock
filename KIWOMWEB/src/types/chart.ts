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
  foreign_avg?: Record<string, number>;
};

export type EventEntry = {
  source: string;
  title: string;
  summary: string;
  direction: string;
  severity: number;
  published_at: string;
  tag?: string;
};

export type StockEventsPayload = {
  code: string;
  name: string;
  last_updated_at?: string | null;
  last_event_summary?: string;
  event_direction?: string;
  event_severity?: number;
  direct_events: EventEntry[];
  sector_events: EventEntry[];
  macro_events: EventEntry[];
  top_risks: string[];
  top_catalysts: string[];
  total_events: number;
  queries: string[];
  provider_mode?: string;
};
