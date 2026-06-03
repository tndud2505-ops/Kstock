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

export type AiNlpSummary = {
  event_regime: "supportive" | "mixed" | "caution" | "quiet" | string;
  freshness_status: "fresh" | "aging" | "stale" | "no_event_data" | "undated" | string;
  total_events: number;
  direct_count: number;
  sector_count: number;
  macro_count: number;
  positive_count: number;
  negative_count: number;
  neutral_count: number;
  source_mix: string[];
  top_catalysts: string[];
  top_risks: string[];
  key_tags: string[];
};

export type AiGptSummary = {
  headline: string;
  summary: string;
  operator_note: string;
  bullets: string[];
  stance: string;
  watch_only: boolean;
  order_link_allowed: boolean;
  updated_at?: string | null;
};

export type AiUpstreamRepoSummary = {
  available: boolean;
  repo: string;
  commit_short?: string | null;
};

export type AiStockUpstreamSummary = {
  vendor_root: string;
  finnlp: AiUpstreamRepoSummary & {
    news_collector_count: number;
    announcement_collector_count: number;
    source_mix: string[];
    suggested_collectors: string[];
  };
  fingpt: AiUpstreamRepoSummary & {
    benchmark_task_count: number;
    prompt_templates: string[];
  };
};

export type StockAiIntelPayload = {
  code: string;
  name: string;
  generated_at: string;
  watch_only: boolean;
  order_link_allowed: boolean;
  upstream: AiStockUpstreamSummary;
  nlp: AiNlpSummary;
  gpt: AiGptSummary;
};
