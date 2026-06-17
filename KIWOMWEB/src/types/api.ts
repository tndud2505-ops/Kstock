export type ApiEnvelope<T> = {
  ok: boolean;
  data: T;
  total?: number;
  error?: string;
  message?: string;
};

export type WorkspaceHealth = {
  ok: boolean;
  snapshot_loaded?: boolean;
  snapshot_items?: number;
  snapshot_at?: string | null;
  snapshot_age_minutes?: number | null;
  snapshot_data_status?: string | null;
  snapshot_is_stale?: boolean;
  server_time?: string | null;
};

export type WorkspaceSignature = {
  owner?: string;
  signature_version?: string;
  workspace_signature?: string;
  project_root?: string;
  python_executable?: string;
  api_entry?: string;
  platform_api_entry?: string;
  wrapper_sha256?: string;
  platform_api_sha256?: string;
  cwd?: string;
  host?: string;
  port?: number;
  pid?: number;
};
