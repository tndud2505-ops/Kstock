#!/usr/bin/env bash
set -euo pipefail

EVENT="${1:-}"
DEPLOY="${2:-}"
LIVE_CHECK="${3:-}"
if [[ "$EVENT" != "morning" && "$EVENT" != "post_close" && "$EVENT" != "open_check" && "$EVENT" != "audit" ]]; then
  echo "Usage: $0 {morning|post_close|open_check|audit} [--deploy] [--require-live-orders]" >&2
  exit 2
fi

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"
REST_ENV="$PROJECT_ROOT/kiwoom.rest.env"
PIPELINE_ENV="$PROJECT_ROOT/public_pipeline.env"
[[ -f "$REST_ENV" ]] || { echo "Missing $REST_ENV" >&2; exit 1; }
[[ -f "$PIPELINE_ENV" ]] || { echo "Missing $PIPELINE_ENV" >&2; exit 1; }

get_env_value() {
  local file="$1" name="$2"
  awk -F= -v key="$name" '$1 == key {sub(/^[^=]*=/, ""); print; exit}' "$file"
}

for names in "KIWOOM_REST_APP_KEY KIWOM_REST_APP_KEY" "KIWOOM_REST_APP_SECRET KIWOM_REST_APP_SECRET"; do
  canonical="${names%% *}"
  legacy="${names##* }"
  value="$(get_env_value "$REST_ENV" "$canonical")"
  [[ -n "$value" ]] || value="$(get_env_value "$REST_ENV" "$legacy")"
  [[ -n "$value" ]] || { echo "$canonical is missing" >&2; exit 1; }
done
[[ -n "$(get_env_value "$PIPELINE_ENV" KIWOM_REST_EXPECTED_OUTBOUND_IP)" ]] || { echo "KIWOM_REST_EXPECTED_OUTBOUND_IP is missing" >&2; exit 1; }
if [[ "$DEPLOY" == "--deploy" ]]; then
  [[ -n "$(get_env_value "$PIPELINE_ENV" CLOUDFLARE_API_TOKEN)" ]] || { echo "CLOUDFLARE_API_TOKEN is missing" >&2; exit 1; }
fi

if [[ "$EVENT" == "open_check" ]]; then
  STATUS_PATH="/app/tmp/linux_orchestrator.last.json"
else
  STATUS_PATH="/app/tmp/real_kstock_harness.${EVENT}.last.json"
fi
LOG_PATH="${KSTOCK_HARNESS_LOG_PATH:-/tmp/real_kstock_harness.${EVENT}.log}"
mkdir -p "$(dirname "$LOG_PATH")"

if [[ "$EVENT" == "open_check" ]]; then
  docker compose run --rm --no-deps public-api python scripts/check_linux_pipeline_health.py --status-path "$STATUS_PATH" --max-age-hours 4 | tee "$LOG_PATH"
  exit "${PIPESTATUS[0]}"
fi

if [[ "$EVENT" == "audit" ]]; then
  systemd_status="not_available"
  if command -v systemctl >/dev/null 2>&1; then
    systemctl is-enabled kstock-public-pipeline.service
    systemctl is-active kstock-public-pipeline.service
    systemd_status="active"
  fi
  docker compose up -d --wait | tee "$LOG_PATH"
  audit_args=(
    exec -T morning-pipeline python scripts/audit_linux_kstock_runtime.py
    --project-root /app
    --output "$STATUS_PATH"
  )
  if [[ "$DEPLOY" == "--require-live-orders" || "$LIVE_CHECK" == "--require-live-orders" ]]; then
    audit_args+=(--require-live-orders)
  fi
  docker compose "${audit_args[@]}" \
    2>&1 | tee -a "$LOG_PATH"
  test "${PIPESTATUS[0]}" -eq 0
  echo "AWS KSTOCK runtime audit completed. systemd=${systemd_status}; report=$STATUS_PATH"
  exit 0
fi

docker compose up -d --wait public-api | tee "$LOG_PATH"
pipeline_args=(
  run --build --rm --no-deps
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
)
if [[ "$DEPLOY" != "--deploy" ]]; then pipeline_args+=(--skip-deploy); fi
docker compose "${pipeline_args[@]}" 2>&1 | tee -a "$LOG_PATH"
test "${PIPESTATUS[0]}" -eq 0
echo "Real KSTOCK $EVENT pipeline completed. Live orders were forced off."
