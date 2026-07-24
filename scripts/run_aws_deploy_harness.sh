#!/usr/bin/env bash
set -euo pipefail

MODE="${1:-}"
SCOPE="${2:-}"
LIVE_REQUIREMENT="${3:-}"
if [[ "$MODE" == "full" ]]; then
  if [[ -n "$SCOPE" && "$SCOPE" != "--require-live-orders" ]]; then
    echo "Usage: $0 full [--require-live-orders]" >&2
    exit 2
  fi
  [[ "$SCOPE" == "--require-live-orders" ]] && LIVE_REQUIREMENT="$SCOPE"
  SCOPE="all"
elif [[ "$MODE" == "quick" ]]; then
  if [[ "$SCOPE" != "public" && "$SCOPE" != "private" ]]; then
    echo "Usage: $0 quick {public|private} [--require-live-orders]" >&2
    exit 2
  fi
else
  echo "Usage: $0 {full [--require-live-orders]|quick {public|private} [--require-live-orders]}" >&2
  exit 2
fi
if [[ -n "$LIVE_REQUIREMENT" && "$LIVE_REQUIREMENT" != "--require-live-orders" ]]; then
  echo "Unknown option: $LIVE_REQUIREMENT" >&2
  exit 2
fi

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"
CONFIG_HOME="${KSTOCK_CONFIG_HOME:-${XDG_CONFIG_HOME:-$HOME/.config}/kstock}"
RUNTIME_ENV_FILE="${KSTOCK_RUNTIME_ENV_FILE:-$CONFIG_HOME/runtime.env}"
LOG_DIR="${KSTOCK_DEPLOY_LOG_DIR:-/tmp}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
LOG_PATH="$LOG_DIR/kstock-deploy.${MODE}.${SCOPE}.${STAMP}.log"
mkdir -p -- "$LOG_DIR"

if [[ -z "${KSTOCK_KIWOOM_REST_ENV_FILE:-}" ]]; then
  [[ -f "$RUNTIME_ENV_FILE" ]] || {
    echo "Missing $RUNTIME_ENV_FILE; install external Kiwoom credentials first." >&2
    exit 1
  }
  KSTOCK_KIWOOM_REST_ENV_FILE="$(
    awk -F= '$1 == "KSTOCK_KIWOOM_REST_ENV_FILE" {sub(/^[^=]*=/, ""); print; exit}' "$RUNTIME_ENV_FILE"
  )"
  export KSTOCK_KIWOOM_REST_ENV_FILE
fi

python3 scripts/manage_kiwoom_credentials.py verify \
  --secret-file "$KSTOCK_KIWOOM_REST_ENV_FILE" \
  --runtime-env-file "$RUNTIME_ENV_FILE" \
  --project-root "$PROJECT_ROOT" >/dev/null
docker compose config --quiet

private_scope=0
services=()
if [[ "$SCOPE" == "all" ]]; then
  private_scope=1
  services=(public-api trading-api morning-pipeline trading-scheduler)
elif [[ "$SCOPE" == "public" ]]; then
  services=(public-api morning-pipeline)
else
  private_scope=1
  services=(trading-api trading-scheduler)
fi

if [[ "$private_scope" -eq 1 ]]; then
  configured_commit="$(
    awk -F= '$1 == "KIWOOM_REST_TRADING_COMMIT_HASH" {sub(/^[^=]*=/, ""); print; exit}' \
      "$PROJECT_ROOT/kiwoom.rest.execution.env"
  )"
  deployed_commit="$(git rev-parse HEAD)"
  if [[ -z "$configured_commit" || "$configured_commit" != "$deployed_commit" ]]; then
    echo "Private deploy refused: execution commit does not match HEAD." >&2
    exit 1
  fi
fi

echo "deploy=${MODE} scope=${SCOPE} phase=preflight"
if [[ "$MODE" == "full" ]]; then
  python3 -m unittest \
    tests.test_manage_kiwoom_credentials \
    tests.test_summarize_linux_kstock_audit \
    tests.test_linux_kstock_runtime_audit \
    >"$LOG_PATH" 2>&1
fi

# Build before pausing so private position monitoring downtime stays short.
if ! docker compose build "${services[@]}" >>"$LOG_PATH" 2>&1; then
  echo "deploy=failed phase=build log=$LOG_PATH" >&2
  exit 1
fi

pause_path="$PROJECT_ROOT/tmp/linux_autotrade.paused"
pause_was_present=0
deploy_succeeded=0
if [[ "$private_scope" -eq 1 ]]; then
  if [[ -e "$pause_path" ]]; then
    pause_was_present=1
  else
    sudo install -m 600 -o "$(id -un)" -g "$(id -gn)" /dev/null "$pause_path"
  fi
fi

cleanup() {
  exit_code=$?
  if [[ "$exit_code" -ne 0 && "$private_scope" -eq 1 && ! -e "$pause_path" ]]; then
    sudo install -m 600 -o "$(id -un)" -g "$(id -gn)" /dev/null "$pause_path" || true
    echo "deploy=failed safety=pause-retained log=$LOG_PATH" >&2
  fi
  if [[ "$deploy_succeeded" -eq 0 && "$exit_code" -ne 0 ]]; then
    exit "$exit_code"
  fi
}
trap cleanup EXIT

echo "deploy=${MODE} scope=${SCOPE} phase=activate"
if ! docker compose up -d --no-build --wait "${services[@]}" >>"$LOG_PATH" 2>&1; then
  echo "deploy=failed phase=activate log=$LOG_PATH" >&2
  exit 1
fi

if [[ "$MODE" == "full" ]]; then
  bash deployment/install_kstock_service.sh >>"$LOG_PATH" 2>&1
fi

if [[ "$private_scope" -eq 1 ]]; then
  prepare_log="$LOG_DIR/kstock-account-prepare.${STAMP}.log"
  docker compose exec -T trading-api \
    python scripts/today_real_trade_check.py \
    --base-url http://127.0.0.1:8200 --timeout 30 \
    >"$prepare_log" 2>&1 || true
  if ! grep -q -- "- OK account_prepare:" "$prepare_log" \
    || ! grep -q -- "- OK account_auth_status:" "$prepare_log"; then
    echo "deploy=failed phase=account-reconcile log=$prepare_log" >&2
    exit 1
  fi
  if [[ "$pause_was_present" -eq 0 ]]; then
    sudo rm -- "$pause_path"
  fi
  sleep 35
fi

audit_args=(audit)
[[ "$LIVE_REQUIREMENT" == "--require-live-orders" ]] && audit_args+=(--require-live-orders)
if ! ./scripts/run_real_kstock_harness.sh "${audit_args[@]}"; then
  exit 1
fi

deploy_succeeded=1
echo "deploy=${MODE} scope=${SCOPE} result=ok log=$LOG_PATH"
