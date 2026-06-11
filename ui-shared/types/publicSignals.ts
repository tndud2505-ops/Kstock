export type PublicSignalRow = {
  code: string;
  name: string;
  signal_state: string;
  pattern_name: string;
  pattern_score: number | null;
  bullish_score: number | null;
  bearish_score: number | null;
  breakdown_score: number | null;
  rs_score: number | null;
  quality_score: number | null;
  total_score: number | null;
  gap20?: number | null;
  group_key?: string | null;
  reason?: string | null;
  signal_reasons?: string[];
  action_hint?: string | null;
  scanned_at?: string | null;
};

export type PublicFilterOption = {
  value: string;
  label: string;
};

export type PublicSnapshotMeta = {
  scanned_at?: string | null;
  total_scanned?: number | null;
  signal_counts?: Record<string, number>;
  universe_total?: number | null;
  universe_updated_at?: string | null;
  snapshot_updated_at?: string | null;
  snapshot_is_stale?: boolean | null;
  snapshot_stale_delta_minutes?: number | null;
  snapshot_stale_guard_active?: boolean | null;
};

export type PublicFilterMeta = {
  group_keys?: string[];
  pattern_names?: string[];
  signal_states?: string[];
  sort_options?: PublicFilterOption[];
  weight_presets?: Record<string, unknown>;
  filter_presets?: Record<string, unknown>;
};

export type PublicScannerSnapshot = {
  snapshot?: PublicSnapshotMeta | null;
  filters?: PublicFilterMeta | null;
  rows: PublicSignalRow[];
};
