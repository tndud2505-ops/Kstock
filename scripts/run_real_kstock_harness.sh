#!/usr/bin/env bash
set -euo pipefail

EVENT="${1:-}"
DEPLOY="${2:-}"
LIVE_CHECK="${3:-}"
if [[ "$EVENT" != "morning" && "$EVENT" != "post_close" && "$EVENT" != "deploy_cached" && "$EVENT" != "open_check" && "$EVENT" != "audit" ]]; then
  echo "Usage: $0 {morning|post_close|deploy_cached|open_check|audit} [--deploy] [--require-live-orders]" >&2
  exit 2
fi
CACHE_ONLY=false
if [[ "$EVENT" == "deploy_cached" ]]; then CACHE_ONLY=true; fi
PIPELINE_EVENT="$EVENT"
if [[ "$CACHE_ONLY" == "true" ]]; then PIPELINE_EVENT="manual"; fi

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"
prebuild_tag_restore_marker="$PROJECT_ROOT/tmp/prebuild_image_tag_restore.required"
runtime_recreation_lock_path="$PROJECT_ROOT/tmp/aws_runtime_recreation.lock"
if [[ "$EVENT" != "audit" ]]; then
  command -v flock >/dev/null 2>&1 || {
    echo "KSTOCK harness refused: flock is required for runtime recreation control." >&2
    exit 1
  }
  mkdir -p -- "$PROJECT_ROOT/tmp"
  if [[ "${KSTOCK_RUNTIME_RECREATION_LOCK_FD:-}" =~ ^[0-9]+$ ]] \
    && [[ -e "/proc/$$/fd/$KSTOCK_RUNTIME_RECREATION_LOCK_FD" ]]; then
    runtime_recreation_lock_fd="$KSTOCK_RUNTIME_RECREATION_LOCK_FD"
    inherited_runtime_lock_path="$(readlink -f -- "/proc/$$/fd/$runtime_recreation_lock_fd")"
    [[ "$inherited_runtime_lock_path" == "$(readlink -f -- "$runtime_recreation_lock_path")" ]] || {
      echo "KSTOCK harness refused: inherited runtime recreation lock is invalid." >&2
      exit 1
    }
    flock -n "$runtime_recreation_lock_fd" || {
      echo "KSTOCK harness refused: inherited runtime recreation lock is not held." >&2
      exit 1
    }
  else
    exec {runtime_recreation_lock_fd}>"$runtime_recreation_lock_path"
    flock -n "$runtime_recreation_lock_fd" || {
      echo "KSTOCK harness refused: another runtime recreation path is running." >&2
      exit 1
    }
  fi
  if [[ -e "$prebuild_tag_restore_marker" ]]; then
    echo "KSTOCK harness refused: prior service image-tag restoration is unresolved." >&2
    exit 1
  fi
fi

CONFIG_HOME="${KSTOCK_CONFIG_HOME:-${XDG_CONFIG_HOME:-$HOME/.config}/kstock}"
RUNTIME_ENV_FILE="${KSTOCK_RUNTIME_ENV_FILE:-$CONFIG_HOME/runtime.env}"
if [[ "$CACHE_ONLY" == "false" && -z "${KSTOCK_KIWOOM_REST_ENV_FILE:-}" ]]; then
  [[ -f "$RUNTIME_ENV_FILE" ]] || {
    echo "Missing $RUNTIME_ENV_FILE; install external Kiwoom credentials first." >&2
    exit 1
  }
  KSTOCK_KIWOOM_REST_ENV_FILE="$(
    awk -F= '$1 == "KSTOCK_KIWOOM_REST_ENV_FILE" {sub(/^[^=]*=/, ""); print; exit}' "$RUNTIME_ENV_FILE"
  )"
  export KSTOCK_KIWOOM_REST_ENV_FILE
fi
if [[ "$CACHE_ONLY" == "false" ]]; then
  python3 scripts/manage_kiwoom_credentials.py verify \
    --secret-file "$KSTOCK_KIWOOM_REST_ENV_FILE" \
    --runtime-env-file "$RUNTIME_ENV_FILE" \
    --project-root "$PROJECT_ROOT" >/dev/null
fi

if [[ "$EVENT" == "open_check" ]]; then
  STATUS_PATH="/app/tmp/linux_orchestrator.last.json"
else
  STATUS_PATH="/app/tmp/real_kstock_harness.${EVENT}.last.json"
fi
LOG_PATH="${KSTOCK_HARNESS_LOG_PATH:-/tmp/real_kstock_harness.${EVENT}.log}"
mkdir -p "$(dirname "$LOG_PATH")"

if [[ "$EVENT" == "audit" ]]; then
  systemd_status="not_available"
  if command -v systemctl >/dev/null 2>&1; then
    if systemctl is-enabled --quiet kstock-public-pipeline.service \
      && systemctl is-active --quiet kstock-public-pipeline.service; then
      systemd_status="active"
    else
      systemd_status="inactive"
    fi
  fi
  audit_args=(
    -T trading-api python scripts/audit_linux_kstock_runtime.py
    --project-root /app
    --public-api-base http://public-api:8100
    --trading-api-base http://trading-api:8200
    --scope "${KSTOCK_AUDIT_SCOPE:-all}"
    --output "$STATUS_PATH"
  )
  if [[ "$DEPLOY" == "--require-live-orders" || "$LIVE_CHECK" == "--require-live-orders" ]]; then
    audit_args+=(--require-live-orders)
  fi
  set +e
  docker compose exec "${audit_args[@]}" >"$LOG_PATH" 2>&1
  audit_exit=$?
  set -e
  docker compose exec -T trading-api \
    python scripts/summarize_linux_kstock_audit.py --report "$STATUS_PATH" \
    || echo "KSTOCK audit summary unavailable; inspect the full log."
  echo "systemd=${systemd_status} report=${STATUS_PATH} log=${LOG_PATH}"
  exit "$audit_exit"
fi

REST_ENV="${KSTOCK_KIWOOM_REST_ENV_FILE:-/app/kiwoom.rest.env}"
PIPELINE_ENV="$PROJECT_ROOT/public_pipeline.env"
[[ -f "$PIPELINE_ENV" ]] || { echo "Missing $PIPELINE_ENV" >&2; exit 1; }

get_env_value() {
  local file="$1" name="$2"
  awk -F= -v key="$name" '$1 == key {sub(/^[^=]*=/, ""); print; exit}' "$file"
}

if [[ "$CACHE_ONLY" == "false" ]]; then
  [[ -f "$REST_ENV" ]] || { echo "Missing $REST_ENV" >&2; exit 1; }
  for names in "KIWOOM_REST_APP_KEY KIWOM_REST_APP_KEY" "KIWOOM_REST_APP_SECRET KIWOM_REST_APP_SECRET"; do
    canonical="${names%% *}"
    legacy="${names##* }"
    value="$(get_env_value "$REST_ENV" "$canonical")"
    [[ -n "$value" ]] || value="$(get_env_value "$REST_ENV" "$legacy")"
    [[ -n "$value" ]] || { echo "$canonical is missing" >&2; exit 1; }
  done
  [[ -n "$(get_env_value "$PIPELINE_ENV" KIWOM_REST_EXPECTED_OUTBOUND_IP)" ]] || { echo "KIWOM_REST_EXPECTED_OUTBOUND_IP is missing" >&2; exit 1; }
fi
if [[ "$DEPLOY" == "--deploy" ]]; then
  [[ -n "$(get_env_value "$PIPELINE_ENV" CLOUDFLARE_API_TOKEN)" ]] || { echo "CLOUDFLARE_API_TOKEN is missing" >&2; exit 1; }
fi

if [[ "$EVENT" == "open_check" ]]; then
  docker compose run --rm --no-deps public-api python scripts/check_linux_pipeline_health.py --status-path "$STATUS_PATH" --max-age-hours 4 | tee "$LOG_PATH"
  exit "${PIPESTATUS[0]}"
fi

if [[ "$CACHE_ONLY" == "false" ]]; then
  runtime_lock_path="$PROJECT_ROOT/tmp/aws_runtime_recreation.lock"
  mkdir -p -- "$(dirname -- "$runtime_lock_path")"
  exec {runtime_lock_fd}>"$runtime_lock_path"
  flock -n "$runtime_lock_fd" || {
    echo "KSTOCK runtime recreation lock is already held." >&2
    exit 1
  }
  public_api_before="$(docker compose ps -q public-api 2>/dev/null || true)"
  docker compose up -d --wait public-api | tee "$LOG_PATH"
  public_api_after="$(docker compose ps -q public-api)"
  if [[ -z "$public_api_after" ]]; then
    echo "Public API container is missing after activation." >&2
    exit 1
  fi
  if [[ "$public_api_before" != "$public_api_after" ]]; then
    docker compose up -d --no-build --force-recreate --no-deps --wait morning-pipeline public-research-scheduler \
      | tee -a "$LOG_PATH"
  fi
  flock -u "$runtime_lock_fd"
  eval "exec ${runtime_lock_fd}>&-"
else
  : >"$LOG_PATH"
fi
pipeline_args=(
  run --rm --no-deps
  -e KIWOM_REST_LIVE_ORDERS=0
  -e KIWOM_GATEWAY_ENABLE_LIVE_ORDERS=0
  -e KIWOOM_REST_TRADING_LIVE_ORDERS=0
  -e KIWOM_LINUX_AUTOTRADE_ENABLED=0
  -e KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE=0
  morning-pipeline
  python scripts/run_linux_morning_pipeline.py
  --project-root /app
  --rest-env-file /app/kiwoom.rest.env
  --pipeline-env-file /app/public_pipeline.env
  --public-api-base http://127.0.0.1:8100
  --deployment-mode production
  --status-path "$STATUS_PATH"
  --event "$PIPELINE_EVENT"
)
compose_file_args=()
if [[ "$CACHE_ONLY" == "true" ]]; then
  compose_file_args=(-f compose.public-release.yaml)
  for index in "${!pipeline_args[@]}"; do
    if [[ "${pipeline_args[$index]}" == "morning-pipeline" ]]; then
      pipeline_args[$index]="public-release"
      break
    fi
  done
  pipeline_args+=(--reuse-current-cache)
fi
if [[ "$DEPLOY" != "--deploy" ]]; then pipeline_args+=(--skip-deploy); fi
if [[ "${KSTOCK_HARNESS_VERBOSE:-0}" == "1" ]]; then
  docker compose "${compose_file_args[@]}" "${pipeline_args[@]}" 2>&1 | tee -a "$LOG_PATH"
  test "${PIPESTATUS[0]}" -eq 0
else
  if ! docker compose "${compose_file_args[@]}" "${pipeline_args[@]}" >>"$LOG_PATH" 2>&1; then
    echo "Real KSTOCK $EVENT pipeline failed. Bounded failure tail:" >&2
    tail -n 80 "$LOG_PATH" | tail -c 32768 >&2
    exit 1
  fi
fi
echo "Real KSTOCK $EVENT pipeline completed. Live orders were forced off."
