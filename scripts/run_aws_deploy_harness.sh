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
    tests.test_aws_deploy_harness_contract \
    >"$LOG_PATH" 2>&1
fi

pause_path="$PROJECT_ROOT/tmp/linux_autotrade.paused"
durable_buy_brake_path="$PROJECT_ROOT/tmp/live_new_buys.paused"
authority_env_path="$PROJECT_ROOT/kiwoom.rest.execution.allowlist.env"
pause_was_present=0
deploy_succeeded=0
new_buys_pause_engaged=0
backup_path=""
rollback_override_path=""
rollback_ready=0
rollback_needed=0
rollback_succeeded=0

engage_file_brake() {
  local target="$1"
  [[ -e "$target" ]] || sudo install -m 600 -o "$(id -un)" -g "$(id -gn)" /dev/null "$target"
}

set_current_new_buys_pause() {
  local enabled="$1" reason="$2"
  docker compose exec -T trading-api python -c '
import json,sys,urllib.request
enabled=sys.argv[1].lower()=="true"
body=json.dumps({"enabled":enabled,"reason":sys.argv[2],"source":"aws_deploy_harness"}).encode("utf-8")
request=urllib.request.Request("http://127.0.0.1:8200/api/autotrade/new-buys-pause",data=body,headers={"Content-Type":"application/json"},method="POST")
with urllib.request.urlopen(request,timeout=30) as response:
    envelope=json.loads(response.read().decode("utf-8"))
payload=envelope.get("data",envelope) if isinstance(envelope,dict) else {}
if bool(payload.get("new_buys_paused")) is not enabled:
    raise SystemExit("trading API did not confirm the requested new-buy pause state")
print(json.dumps({"ok":True,"new_buys_paused":enabled,"reason":payload.get("new_buys_paused_reason")}))
' "$enabled" "$reason"
}

ensure_guarded_position_monitoring() {
  docker compose exec -T trading-api python - <<'PY'
import json
import time
import urllib.request


def read_json(url, body=None):
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8") if body is not None else None,
        headers={"Content-Type": "application/json"},
        method="POST" if body is not None else "GET",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        envelope = json.loads(response.read().decode("utf-8"))
    return envelope.get("data", envelope) if isinstance(envelope, dict) else {}


def count_value(*values):
    counts = []
    for value in values:
        try:
            counts.append(max(0, int(value or 0)))
        except (TypeError, ValueError):
            continue
    return max(counts or [0])


state = read_json("http://127.0.0.1:8200/api/autotrade/state")
gateway = read_json("http://127.0.0.1:8200/api/gateway/status")
if gateway.get("durable_buy_brake_engaged") is not True:
    raise SystemExit("refusing engine start without the durable BUY brake")
if state.get("new_buys_paused") is not True:
    raise SystemExit("refusing engine start without the API new-buy pause")
if state.get("is_engine_active") is True:
    print(json.dumps({"ok": True, "action": "already_active_guarded"}))
    raise SystemExit(0)


read_json(
    "http://127.0.0.1:8200/api/autotrade/start",
    {"mode": "real", "confirm_live": True},
)
deadline = time.monotonic() + 90
while time.monotonic() < deadline:
    time.sleep(2)
    state = read_json("http://127.0.0.1:8200/api/autotrade/state")
    if state.get("is_engine_active") is True and str(state.get("mode") or "").lower() == "real":
        print(json.dumps({
            "ok": True,
            "action": "started_guarded",
            "engine_state": state.get("engine_state"),
            "positions": count_value(state.get("live_positions_count"), state.get("positions_open")),
            "pending_orders": count_value(state.get("pending_orders_count"), state.get("working_live_orders_count")),
        }))
        raise SystemExit(0)
raise SystemExit("guarded real engine did not become active within 90 seconds")
PY
}

capture_previous_private_runtime() {
  local trading_container scheduler_container old_commit rollback_source
  local rollback_trading_image rollback_scheduler_image
  trading_container="$(docker compose ps -aq trading-api)"
  scheduler_container="$(docker compose ps -aq trading-scheduler)"
  [[ -n "$trading_container" && -n "$scheduler_container" ]] || {
    echo "Private deploy refused: prior private containers are required for rollback." >&2
    return 1
  }
  umask 077
  docker inspect "$trading_container" >"$backup_path/trading-api.inspect.json"
  docker inspect "$scheduler_container" >"$backup_path/trading-scheduler.inspect.json"
  docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$trading_container" >"$backup_path/trading-api.container.env"
  docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$scheduler_container" >"$backup_path/trading-scheduler.container.env"
  old_trading_image_id="$(docker inspect --format '{{.Image}}' "$trading_container")"
  old_scheduler_image_id="$(docker inspect --format '{{.Image}}' "$scheduler_container")"
  old_commit="$(awk -F= '$1 == "KIWOOM_REST_TRADING_COMMIT_HASH" {sub(/^[^=]*=/, ""); print; exit}' "$backup_path/trading-api.container.env")"
  [[ -n "$old_trading_image_id" && -n "$old_scheduler_image_id" && -n "$old_commit" ]] || {
    echo "Private deploy refused: prior image/config identity is incomplete." >&2
    return 1
  }
  docker image inspect "$old_trading_image_id" >/dev/null
  docker image inspect "$old_scheduler_image_id" >/dev/null
  rollback_trading_image="kstock-rollback-trading:${STAMP}"
  rollback_scheduler_image="kstock-rollback-scheduler:${STAMP}"
  docker image tag "$old_trading_image_id" "$rollback_trading_image"
  docker image tag "$old_scheduler_image_id" "$rollback_scheduler_image"
  rollback_source="$backup_path/rollback-source"
  git clone --quiet --no-hardlinks --no-checkout "$PROJECT_ROOT" "$rollback_source"
  git -C "$rollback_source" checkout --quiet --detach "$old_commit"
  rollback_override_path="$backup_path/rollback.compose.yaml"
  cat >"$rollback_override_path" <<EOF
services:
  trading-api:
    image: "$rollback_trading_image"
    pull_policy: never
    env_file:
      - path: "$backup_path/trading-api.container.env"
        required: true
    volumes:
      - "$rollback_source/.git:/app/.git:ro"
      - "$rollback_source/.gitignore:/app/.gitignore:ro"
  trading-scheduler:
    image: "$rollback_scheduler_image"
    pull_policy: never
    env_file:
      - path: "$backup_path/trading-scheduler.container.env"
        required: true
EOF
  docker compose -f compose.yaml -f "$rollback_override_path" config --quiet
  printf '%s\n' "$old_trading_image_id" >"$backup_path/trading-api.image-id"
  printf '%s\n' "$old_scheduler_image_id" >"$backup_path/trading-scheduler.image-id"
  printf '%s\n' "$old_commit" >"$backup_path/trading-api.commit"
  rollback_ready=1
}

rollback_private_runtime() {
  [[ "$rollback_ready" -eq 1 && -f "$rollback_override_path" ]] || return 1
  engage_file_brake "$durable_buy_brake_path"
  engage_file_brake "$pause_path"
  install -m 600 "$backup_path/kiwoom.rest.execution.env" \
    "$PROJECT_ROOT/kiwoom.rest.execution.env"
  for config_name in kiwoom.rest.execution.allowlist.env linux_autotrade.env; do
    if [[ -f "$backup_path/$config_name" ]]; then
      install -m 600 "$backup_path/$config_name" "$PROJECT_ROOT/$config_name"
    elif [[ -f "$backup_path/$config_name.absent" ]]; then
      rm -f -- "$PROJECT_ROOT/$config_name"
    fi
  done
  if [[ -f "$backup_path/runtime.env" ]]; then
    install -m 600 "$backup_path/runtime.env" "$RUNTIME_ENV_FILE"
  fi
  docker compose -f compose.yaml -f "$rollback_override_path" up -d --no-build --force-recreate --no-deps --wait trading-api
  set_current_new_buys_pause true aws_deploy_rollback
  docker compose -f compose.yaml -f "$rollback_override_path" exec -T trading-api \
    python scripts/today_real_trade_check.py --base-url http://127.0.0.1:8200 --timeout 30 \
    >"$backup_path/rollback-account-prepare.log" 2>&1
  grep -q -- "- OK account_prepare:" "$backup_path/rollback-account-prepare.log"
  grep -q -- "- OK account_auth_status:" "$backup_path/rollback-account-prepare.log"
  docker compose -f compose.yaml -f "$rollback_override_path" up -d --no-build --force-recreate --no-deps --wait trading-scheduler
  printf '%s\n' \
    "rollback_commit=$old_commit" \
    "rollback_override=$rollback_override_path" \
    "new_buy_brakes=retained" \
    >"$PROJECT_ROOT/tmp/private_runtime_rollback.required"
  rollback_succeeded=1
}

cleanup() {
  exit_code=$?
  if [[ "$exit_code" -ne 0 && "$private_scope" -eq 1 ]]; then
    set +e
    engage_file_brake "$durable_buy_brake_path" >>"$LOG_PATH" 2>&1
    engage_file_brake "$pause_path" >>"$LOG_PATH" 2>&1
    set_current_new_buys_pause true aws_deploy_failure >>"$LOG_PATH" 2>&1
    if [[ "$rollback_needed" -eq 1 && "$rollback_ready" -eq 1 ]]; then
      rollback_private_runtime >>"$LOG_PATH" 2>&1
    fi
    set -e
    echo "deploy=failed safety=entry-brakes-retained rollback=$rollback_succeeded backup=$backup_path log=$LOG_PATH" >&2
  fi
  trap - EXIT
  exit "$exit_code"
}
trap cleanup EXIT

if [[ "$private_scope" -eq 1 ]]; then
  backup_root="${KSTOCK_DEPLOY_BACKUP_ROOT:-$HOME/kstock-deploy-backups}"
  backup_path="$backup_root/deploy-${STAMP}"
  install -d -m 700 "$backup_path"
  git bundle create "$backup_path/source.bundle" HEAD >>"$LOG_PATH" 2>&1
  install -m 600 "$PROJECT_ROOT/kiwoom.rest.execution.env" "$backup_path/kiwoom.rest.execution.env"
  for config_path in "$authority_env_path" "$PROJECT_ROOT/linux_autotrade.env"; do
    if [[ -f "$config_path" ]]; then
      install -m 600 "$config_path" "$backup_path/$(basename "$config_path")"
    else
      : >"$backup_path/$(basename "$config_path").absent"
      chmod 600 "$backup_path/$(basename "$config_path").absent"
    fi
  done
  if [[ -f "$RUNTIME_ENV_FILE" ]]; then
    install -m 600 "$RUNTIME_ENV_FILE" "$backup_path/runtime.env"
  fi
  capture_previous_private_runtime >>"$LOG_PATH" 2>&1
  if [[ -e "$pause_path" ]]; then
    pause_was_present=1
  fi
  engage_file_brake "$pause_path"
  engage_file_brake "$durable_buy_brake_path"
  set_current_new_buys_pause true aws_deploy_prebuild >>"$LOG_PATH" 2>&1
  new_buys_pause_engaged=1

  if [[ -f "$PROJECT_ROOT/cache/rest_live_orders.sqlite3" ]]; then
    python3 - "$PROJECT_ROOT/cache/rest_live_orders.sqlite3" "$backup_path/rest_live_orders.forensic.sqlite3" <<'PY'
import sqlite3,sys
source=sqlite3.connect(sys.argv[1],timeout=30)
target=sqlite3.connect(sys.argv[2])
try:
    source.backup(target)
    result=target.execute("PRAGMA quick_check").fetchone()
    if not result or str(result[0]).lower() != "ok":
        raise SystemExit("online order-journal backup failed quick_check")
finally:
    target.close()
    source.close()
PY
  fi
  for state_path in \
    "$PROJECT_ROOT/cache/autotrade_state.json" \
    "$PROJECT_ROOT/tmp/autotrade_state.json"; do
    if [[ -f "$state_path" ]]; then
      sudo install -m 600 -o "$(id -un)" -g "$(id -gn)" \
        "$state_path" "$backup_path/$(basename "$state_path")"
    fi
  done
  python3 scripts/live_deploy_control.py freeze-execution-authority \
    --snapshot-path "$PROJECT_ROOT/public-web/public/data/scan-snapshot.json" \
    --output-env-path "$authority_env_path" \
    --commit "$deployed_commit" \
    >>"$LOG_PATH" 2>&1
fi

docker compose config --quiet

# Live entry is fenced before any image build; position monitoring remains on the old service.
if ! docker compose build "${services[@]}" >>"$LOG_PATH" 2>&1; then
  echo "deploy=failed phase=build log=$LOG_PATH" >&2
  exit 1
fi

echo "deploy=${MODE} scope=${SCOPE} phase=activate"
if [[ "$private_scope" -eq 1 ]]; then
  rollback_needed=1
  initial_services=(trading-api)
  [[ "$SCOPE" == "all" ]] && initial_services=(public-api trading-api)
  if ! docker compose up -d --no-build --wait "${initial_services[@]}" >>"$LOG_PATH" 2>&1; then
    echo "deploy=failed phase=activate-trading-api log=$LOG_PATH" >&2
    exit 1
  fi
  set_current_new_buys_pause true aws_deploy_postactivate \
    >>"$LOG_PATH" 2>&1
  new_buys_pause_engaged=1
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

  if ! docker compose up -d --no-build --wait trading-scheduler >>"$LOG_PATH" 2>&1; then
    echo "deploy=failed phase=activate-trading-scheduler log=$LOG_PATH" >&2
    exit 1
  fi
  if [[ "$pause_was_present" -eq 0 ]]; then
    sudo rm -- "$pause_path"
  fi
  sleep 5
  if [[ "$SCOPE" == "all" ]]; then
    if ! docker compose up -d --no-build --wait morning-pipeline >>"$LOG_PATH" 2>&1; then
      echo "deploy=failed phase=activate-morning-pipeline log=$LOG_PATH" >&2
      exit 1
    fi
  fi
else
  if ! docker compose up -d --no-build --wait "${services[@]}" >>"$LOG_PATH" 2>&1; then
    echo "deploy=failed phase=activate log=$LOG_PATH" >&2
    exit 1
  fi
fi

if [[ "$MODE" == "full" ]]; then
  bash deployment/install_kstock_service.sh >>"$LOG_PATH" 2>&1
fi

if [[ "$private_scope" -eq 1 ]]; then
  # Engine cycles and position monitoring run behind the independent durable BUY brake.
  ensure_guarded_position_monitoring >>"$LOG_PATH" 2>&1
  if ! python3 scripts/live_deploy_control.py verify-execution-universe \
    --canonical-snapshot-path "$PROJECT_ROOT/public-web/public/data/scan-snapshot.json" \
    --runtime-scan-path "$PROJECT_ROOT/cache/latest_scan.json" \
    --authority-env-path "$authority_env_path" \
    >>"$LOG_PATH" 2>&1; then
    echo "deploy=failed phase=verify-execution-universe log=$LOG_PATH" >&2
    exit 1
  fi
  if ! python3 - <<'PY' >>"$LOG_PATH" 2>&1
from datetime import datetime
from pathlib import Path

from scripts.run_linux_autotrade_scheduler import KST, _anomaly_artifacts_ready, _json_load

root = Path.cwd()
scan = _json_load(root / "cache" / "latest_scan.json")
items = scan.get("items") if isinstance(scan.get("items"), list) else []
codes = [str(item.get("code") or "") for item in items if isinstance(item, dict)]
if not codes or len(codes) != len(items):
    raise SystemExit("active scan membership is missing before BUY-brake release")
ready, reason = _anomaly_artifacts_ready(
    root,
    active_codes=codes,
    now=datetime.now(KST),
    max_age_minutes=240.0,
)
if not ready:
    raise SystemExit(reason)
print(reason)
PY
  then
    echo "deploy=failed phase=verify-anomaly-v2 log=$LOG_PATH" >&2
    exit 1
  fi

  if ! python3 scripts/live_deploy_control.py verify-automatic-premarket \
    --scheduler-status-path "$PROJECT_ROOT/tmp/linux_trading_orchestrator.last.json" \
    --active-profile-path "$PROJECT_ROOT/cache/active_trading_parameter_profile.json" \
    --wait-seconds 90 \
    --poll-seconds 2 \
    >>"$LOG_PATH" 2>&1; then
    echo "deploy=failed phase=verify-automatic-premarket log=$LOG_PATH" >&2
    exit 1
  fi

  audit_args=(audit)
  [[ "$LIVE_REQUIREMENT" == "--require-live-orders" ]] && audit_args+=(--require-live-orders)
  if ! ./scripts/run_real_kstock_harness.sh "${audit_args[@]}" >>"$LOG_PATH" 2>&1; then
    echo "deploy=failed phase=paused-live-audit log=$LOG_PATH" >&2
    exit 1
  fi

  set_current_new_buys_pause false aws_deploy_verified \
    >>"$LOG_PATH" 2>&1
  new_buys_pause_engaged=0
  sleep 35
fi

audit_args=(audit)
[[ "$LIVE_REQUIREMENT" == "--require-live-orders" ]] && audit_args+=(--require-live-orders)
if ! ./scripts/run_real_kstock_harness.sh "${audit_args[@]}"; then
  exit 1
fi

if [[ "$private_scope" -eq 1 ]]; then
  sudo rm -- "$durable_buy_brake_path"
  docker compose exec -T trading-api python -c '
import json,urllib.request
with urllib.request.urlopen("http://127.0.0.1:8200/api/gateway/status",timeout=30) as response:
    envelope=json.loads(response.read().decode("utf-8"))
payload=envelope.get("data",envelope) if isinstance(envelope,dict) else {}
if payload.get("durable_buy_brake_engaged") is not False:
    raise SystemExit("execution adapter did not confirm durable BUY brake release")
' >>"$LOG_PATH" 2>&1
fi

deploy_succeeded=1
echo "deploy=${MODE} scope=${SCOPE} result=ok backup=$backup_path log=$LOG_PATH"
