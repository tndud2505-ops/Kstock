#!/usr/bin/env bash
set -euo pipefail

MODE="${1:-}"
SCOPE="${2:-}"
LIVE_REQUIREMENT="${3:-}"
stage_only=0
activate_staged=0
manual_activation=0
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
elif [[ "$MODE" == "stage-only" ]]; then
  if [[ ( -n "$SCOPE" && "$SCOPE" != "--no-auto-activate" ) || -n "$LIVE_REQUIREMENT" ]]; then
    echo "Usage: $0 stage-only [--no-auto-activate]" >&2
    exit 2
  fi
  [[ "$SCOPE" == "--no-auto-activate" ]] && manual_activation=1
  stage_only=1
  SCOPE="private"
elif [[ "$MODE" == "activate-staged" ]]; then
  if [[ "$SCOPE" != "--require-live-orders" || -n "$LIVE_REQUIREMENT" ]]; then
    echo "Usage: $0 activate-staged --require-live-orders" >&2
    exit 2
  fi
  LIVE_REQUIREMENT="$SCOPE"
  activate_staged=1
  SCOPE="private"
else
  echo "Usage: $0 {full [--require-live-orders]|quick {public|private} [--require-live-orders]|stage-only|activate-staged --require-live-orders}" >&2
  exit 2
fi
if [[ -n "$LIVE_REQUIREMENT" && "$LIVE_REQUIREMENT" != "--require-live-orders" ]]; then
  echo "Unknown option: $LIVE_REQUIREMENT" >&2
  exit 2
fi
refresh_public_data="${KSTOCK_DEPLOY_REFRESH_PUBLIC_DATA:-0}"
if [[ "$refresh_public_data" != "0" && "$refresh_public_data" != "1" ]] \
  || [[ "$refresh_public_data" == "1" && "$MODE" != "full" ]]; then
  echo "Fresh public collection requires an explicit full source handoff." >&2
  exit 2
fi

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"
CONFIG_HOME="${KSTOCK_CONFIG_HOME:-${XDG_CONFIG_HOME:-$HOME/.config}/kstock}"
RUNTIME_ENV_FILE="${KSTOCK_RUNTIME_ENV_FILE:-$CONFIG_HOME/runtime.env}"
pool_boot_guard_path="/etc/systemd/system/kstock-public-pipeline.service.d/memory-pool.conf"
# Direct harness calls must use the same non-secret Compose selection as boot
# and source handoff. Docker itself reads the checkout .env when this is absent.
if [[ -z "${COMPOSE_FILE:-}" && -f "$RUNTIME_ENV_FILE" ]]; then
  selected_compose_files="$(python3 - "$RUNTIME_ENV_FILE" <<'PY'
import sys
from pathlib import Path
values=[line.split('=',1)[1].strip().strip('"\'') for line in Path(sys.argv[1]).read_text().splitlines() if line.startswith('COMPOSE_FILE=')]
if len(values)>1: raise SystemExit('Ambiguous runtime Compose selection')
print(values[0] if values else '')
PY
  )"
  if [[ -n "$selected_compose_files" ]]; then export COMPOSE_FILE="$selected_compose_files"; fi
fi
LOG_DIR="${KSTOCK_DEPLOY_LOG_DIR:-/tmp}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
LOG_PATH="$LOG_DIR/kstock-deploy.${MODE}.${SCOPE}.${STAMP}.log"
mkdir -p -- "$LOG_DIR"
mkdir -p -- "$PROJECT_ROOT/tmp"
deploy_lock_path="$PROJECT_ROOT/tmp/aws_deploy_harness.lock"
runtime_recreation_lock_path="$PROJECT_ROOT/tmp/aws_runtime_recreation.lock"
prebuild_tag_restore_marker_path="$PROJECT_ROOT/tmp/prebuild_image_tag_restore.required"
command -v flock >/dev/null 2>&1 || {
  echo "Deploy refused: flock is required for exclusive deployment control." >&2
  exit 1
}
command -v tar >/dev/null 2>&1 || {
  echo "Deploy refused: tar is required for sealed source builds." >&2
  exit 1
}
if [[ "${KSTOCK_DEPLOY_LOCK_FD:-}" =~ ^[0-9]+$ ]] \
  && [[ -e "/proc/$$/fd/$KSTOCK_DEPLOY_LOCK_FD" ]]; then
  deploy_lock_fd="$KSTOCK_DEPLOY_LOCK_FD"
  inherited_lock_path="$(readlink -f -- "/proc/$$/fd/$deploy_lock_fd")"
  [[ "$inherited_lock_path" == "$(readlink -f -- "$deploy_lock_path")" ]] || {
    echo "Deploy refused: inherited deployment lock does not match the harness lock." >&2
    exit 1
  }
  flock -n "$deploy_lock_fd" || {
    echo "Deploy refused: inherited deployment lock is not held." >&2
    exit 1
  }
else
  exec {deploy_lock_fd}>"$deploy_lock_path"
  if ! flock -n "$deploy_lock_fd"; then
    echo "Deploy refused: another AWS deploy harness is already running." >&2
    exit 1
  fi
fi

if [[ "${KSTOCK_RUNTIME_RECREATION_LOCK_FD:-}" =~ ^[0-9]+$ ]] \
  && [[ -e "/proc/$$/fd/$KSTOCK_RUNTIME_RECREATION_LOCK_FD" ]]; then
  runtime_recreation_lock_fd="$KSTOCK_RUNTIME_RECREATION_LOCK_FD"
  inherited_runtime_lock_path="$(readlink -f -- "/proc/$$/fd/$runtime_recreation_lock_fd")"
  [[ "$inherited_runtime_lock_path" == "$(readlink -f -- "$runtime_recreation_lock_path")" ]] || {
    echo "Deploy refused: inherited runtime recreation lock does not match." >&2
    exit 1
  }
  flock -n "$runtime_recreation_lock_fd" || {
    echo "Deploy refused: inherited runtime recreation lock is not held." >&2
    exit 1
  }
else
  exec {runtime_recreation_lock_fd}>"$runtime_recreation_lock_path"
  if ! flock -n "$runtime_recreation_lock_fd"; then
    echo "Deploy refused: another runtime recreation path is already running." >&2
    exit 1
  fi
fi
runtime_recreation_lock_held=1
export KSTOCK_DEPLOY_LOCK_FD="$deploy_lock_fd"
export KSTOCK_RUNTIME_RECREATION_LOCK_FD="$runtime_recreation_lock_fd"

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

if [[ "$stage_only" -eq 0 ]]; then
  python3 scripts/manage_kiwoom_credentials.py verify \
    --secret-file "$KSTOCK_KIWOOM_REST_ENV_FILE" \
    --runtime-env-file "$RUNTIME_ENV_FILE" \
    --project-root "$PROJECT_ROOT" >/dev/null
fi

private_scope=0
services=()
if [[ "$SCOPE" == "all" ]]; then
  private_scope=1
  services=(public-api trading-api morning-pipeline trading-scheduler)
elif [[ "$SCOPE" == "public" ]]; then
  services=(public-api morning-pipeline)
else
  private_scope=1
  if [[ "$MODE" == "stage-only" ]]; then
    services=(public-api trading-api morning-pipeline trading-scheduler)
  else
    services=(trading-api trading-scheduler)
  fi
fi

runtime_audit_scope="all"
[[ "$SCOPE" == "private" ]] && runtime_audit_scope="private"

deployed_commit="$(git rev-parse HEAD)"
if [[ ! "$deployed_commit" =~ ^[0-9a-f]{40}$ ]]; then
  echo "Deploy refused: HEAD is not an exact Git commit." >&2
  exit 1
fi
deployment_profile_target="$PROJECT_ROOT/cache/candidate_score_deployment_profile.json"
deployment_profile_candidate="${KSTOCK_DEPLOYMENT_SCORE_PROFILE:-$deployment_profile_target}"
# GPT runs locally before source upload. AWS and activation retries only verify.
python3 scripts/seal_candidate_score_deployment_profile.py \
  --verify "$deployment_profile_candidate" --source-commit "$deployed_commit"
source_handoff_marker_owned=0
source_handoff_previous_commit=""
if [[ -e "$prebuild_tag_restore_marker_path" ]]; then
  if [[ -n "${KSTOCK_SOURCE_HANDOFF_TOKEN:-}" ]] \
    && grep -Fxq "status=source_transition_in_progress" "$prebuild_tag_restore_marker_path" \
    && grep -Fxq "token=$KSTOCK_SOURCE_HANDOFF_TOKEN" "$prebuild_tag_restore_marker_path" \
    && grep -Fxq "target_commit=$deployed_commit" "$prebuild_tag_restore_marker_path"; then
    source_handoff_marker_owned=1
    source_handoff_previous_commit="$(
      sed -n 's/^previous_commit=//p' "$prebuild_tag_restore_marker_path" | head -n 1
    )"
    [[ "$source_handoff_previous_commit" =~ ^[0-9a-f]{40}$ ]] || {
      echo "Deploy refused: source handoff marker has no valid previous commit." >&2
      exit 1
    }
  else
    echo "Deploy refused: prior service image-tag restoration is unresolved." >&2
    exit 1
  fi
fi
source_handoff_allows_degraded_public_scheduler=0
if [[ "$source_handoff_marker_owned" -eq 1 \
  && "${KSTOCK_SOURCE_HANDOFF_ALLOW_DEGRADED_PUBLIC_SCHEDULER:-0}" == "1" ]]; then
  source_handoff_allows_degraded_public_scheduler=1
fi
source_handoff_allows_stopped_private_recovery=0
if [[ "$source_handoff_marker_owned" -eq 1 \
  && "$stage_only" -eq 1 \
  && "${KSTOCK_SOURCE_HANDOFF_ALLOW_STOPPED_PRIVATE_RECOVERY:-0}" == "1" ]]; then
  source_handoff_allows_stopped_private_recovery=1
fi
# Every service is built separately by BuildKit and can therefore have a
# different image ID even when all four images contain the same source. Stamp
# and verify the immutable source revision instead of comparing image IDs.
export KSTOCK_SOURCE_COMMIT="$deployed_commit"

if [[ "$private_scope" -eq 1 ]]; then
  configured_commit="$(
    sed -n 's/^KIWOOM_REST_TRADING_COMMIT_HASH=//p' \
      "$PROJECT_ROOT/kiwoom.rest.execution.env" | head -n 1
  )"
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
stage_only_pause_marker_path="$PROJECT_ROOT/tmp/linux_autotrade.paused.stage-only-owned"
staged_activation_service_source="$PROJECT_ROOT/deployment/systemd/kstock-staged-activation.service"
staged_activation_timer_source="$PROJECT_ROOT/deployment/systemd/kstock-staged-activation.timer"
transient_pause_marker_path="$PROJECT_ROOT/tmp/linux_autotrade.paused.deploy-owned"
activation_receipt_path="$PROJECT_ROOT/tmp/staged_activation.receipt.json"
activation_guard_path="$PROJECT_ROOT/tmp/staged_activation.in-progress.json"
durable_buy_brake_path="$PROJECT_ROOT/tmp/live_new_buys.paused"
rollback_retry_marker_path="$PROJECT_ROOT/tmp/private_runtime_rollback.required"
authority_env_path="$PROJECT_ROOT/kiwoom.rest.execution.allowlist.env"
pause_was_present=0
stage_owned_pause_at_start=0
stage_only_submitted_before=0

rollback_staged_activation_timer_install() {
  sudo systemctl disable --now kstock-staged-activation.timer >/dev/null 2>&1 || true
  sudo rm -f -- \
    /etc/systemd/system/kstock-staged-activation.service \
    /etc/systemd/system/kstock-staged-activation.timer
  sudo systemctl daemon-reload
  sudo systemctl reset-failed kstock-staged-activation.service \
    kstock-staged-activation.timer >/dev/null 2>&1 || true
}

disable_staged_activation_timer_for_restage() {
  # A previously armed timer must never race a new stage or retry activation
  # against a partially replaced runtime. Failure leaves it disabled; only a
  # fully verified stage installs and enables it again.
  sudo systemctl disable --now kstock-staged-activation.timer >/dev/null 2>&1 || true
  sudo systemctl stop kstock-staged-activation.service >/dev/null 2>&1 || true
  if systemctl is-enabled --quiet kstock-staged-activation.timer \
      || systemctl is-active --quiet kstock-staged-activation.timer \
      || systemctl is-active --quiet kstock-staged-activation.service; then
    echo "Staged activation timer/service could not be disabled before restaging." >&2
    return 1
  fi
  echo "staged_activation_timer=disabled_for_restage"
}

install_staged_activation_timer() {
  if [[ "$manual_activation" -eq 1 ]]; then
    disable_staged_activation_timer_for_restage || return 1
    echo "staged_activation=manual_required brakes=retained"
    return 0
  fi
  [[ -f "$staged_activation_service_source" ]]
  [[ -f "$staged_activation_timer_source" ]]
  if ! sudo install -m 644 "$staged_activation_service_source" \
      /etc/systemd/system/kstock-staged-activation.service \
    || ! sudo install -m 644 "$staged_activation_timer_source" \
      /etc/systemd/system/kstock-staged-activation.timer \
    || ! sudo systemctl daemon-reload \
    || ! sudo systemctl enable --now kstock-staged-activation.timer \
    || ! systemctl is-enabled --quiet kstock-staged-activation.timer \
    || ! systemctl is-active --quiet kstock-staged-activation.timer; then
    rollback_staged_activation_timer_install
    return 1
  fi
}

cleanup_legacy_runtime_debug() {
  if ! python3 scripts/cleanup_legacy_runtime_logs.py \
    --project-root "$PROJECT_ROOT" --execute >>"$LOG_PATH" 2>&1; then
    echo "runtime_event_cleanup=warning log=$LOG_PATH" >&2
  fi
}

cleanup_longterm_review_log() {
  if ! python3 -c '
from domains.longterm.research_store_infra import LongTermReviewJournal
journal = LongTermReviewJournal("cache/longterm_review_log.json")
payload = journal.compact()
print({"reviews": len(payload.get("reviews") or [])})
' >>"$LOG_PATH" 2>&1; then
    echo "longterm_review_log_cleanup=warning log=$LOG_PATH" >&2
  fi
}

cleanup_order_attempt_log() {
  if ! python3 -c '
from domains.execution.order_store_infra import OrderStore
print(OrderStore("cache/orders.json").compact_pre_submission_attempts())
' >>"$LOG_PATH" 2>&1; then
    echo "order_attempt_log_cleanup=warning log=$LOG_PATH" >&2
  fi
}

cleanup_docker_artifacts_after_success() {
  if [[ "$source_handoff_marker_owned" -eq 1 ]]; then
    echo "docker_artifact_cleanup=deferred owner=source_handoff_parent"
    return 0
  fi
  python3 scripts/prune_kstock_docker_artifacts.py \
    --project-root "$PROJECT_ROOT" \
    --mode all \
    --rollback-keep "${KSTOCK_DOCKER_ROLLBACK_KEEP:-1}" \
    --execute
}

prune_old_deploy_backups() {
  local backup_root="$1"
  python3 scripts/prune_kstock_deploy_backups.py \
    --backup-root "$backup_root" \
    --keep "${KSTOCK_DEPLOY_BACKUP_KEEP:-1}" \
    --protect-live-mounts \
    --execute
}
deploy_succeeded=0
new_buys_pause_engaged=0
backup_path=""
rollback_override_path=""
rollback_ready=0
rollback_needed=0
rollback_succeeded=0
activation_trading_container_id=""
activation_scheduler_container_id=""
activation_guard_armed=0
handoff_engine_state_path=""
handoff_pre_control_path=""
handoff_post_control_path=""
handoff_pre_receipt_path=""
handoff_post_receipt_path=""
handoff_rollback_control_path=""
handoff_rollback_receipt_path=""
handoff_recovered_stopped_api=0
sealed_build_root=""
sealed_build_context=""
sealed_archive_path=""
sealed_build_parent="${KSTOCK_DEPLOY_BUILD_TMPDIR:-${TMPDIR:-/tmp}}"
prebuild_pinned_image_tags=()
prebuild_compose_image_refs=()
prebuild_pinned_services=()
prebuild_original_image_ids=()
prebuild_container_ids=()

compose_service_container_id() {
  local service="$1" candidate oneoff container_number selected=""
  while IFS= read -r candidate; do
    [[ -n "$candidate" ]] || continue
    oneoff="$(docker inspect --format '{{index .Config.Labels "com.docker.compose.oneoff"}}' "$candidate" 2>/dev/null || true)"
    container_number="$(docker inspect --format '{{index .Config.Labels "com.docker.compose.container-number"}}' "$candidate" 2>/dev/null || true)"
    if [[ "${oneoff,,}" == "false" && "$container_number" == "1" ]]; then
      if [[ -n "$selected" ]]; then
        echo "Deploy refused: multiple primary containers found for $service." >&2
        return 1
      fi
      selected="$candidate"
    fi
  done < <(docker compose ps -aq "$service" 2>/dev/null || true)
  [[ -n "$selected" ]] || return 1
  printf '%s\n' "$selected"
}

verify_shared_public_network_namespace() {
  local public_container service container network_mode
  public_container="$(compose_service_container_id public-api)" || return 1
  for service in morning-pipeline; do
    container="$(compose_service_container_id "$service")" || return 1
    network_mode="$(
      docker inspect --format '{{.HostConfig.NetworkMode}}' "$container"
    )"
    if [[ "$network_mode" != "container:$public_container" ]]; then
      echo "Shared public network namespace mismatch: service=$service expected=container:$public_container actual=$network_mode" >&2
      return 1
    fi
  done
}

cleanup_prebuild_image_pins() {
  local image_tag
  for image_tag in "${prebuild_pinned_image_tags[@]}"; do
    docker image rm "$image_tag" >/dev/null 2>&1 || true
  done
  prebuild_pinned_image_tags=()
  prebuild_compose_image_refs=()
  prebuild_pinned_services=()
  prebuild_original_image_ids=()
  prebuild_container_ids=()
}

compose_image_ref_for_service() {
  local service="$1"
  docker compose config --format json | python3 -c '
import json
import sys

service = sys.argv[1]
payload = json.load(sys.stdin)
service_payload = payload.get("services", {}).get(service)
if not isinstance(service_payload, dict):
    raise SystemExit(f"compose service is missing: {service}")
image = str(service_payload.get("image") or "").strip()
if not image:
    project = str(payload.get("name") or "").strip()
    if not project:
        raise SystemExit("compose project name is missing")
    image = f"{project}-{service}:latest"
print(image)
' "$service"
}

degraded_public_scheduler_is_safe() {
  local service="$1" container="$2" health="$3"
  [[ "$source_handoff_allows_degraded_public_scheduler" -eq 1 \
    && "$service" == "morning-pipeline" \
    && "$health" == "unhealthy" ]] || return 1
  if docker top "$container" -eo pid,args \
    | grep -Fq 'scripts.run_linux_morning_pipeline'; then
    return 1
  fi
  python3 - "$PROJECT_ROOT/tmp/linux_orchestrator.last.json" <<'PY'
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
heartbeat_raw = str(payload.get("heartbeat_at") or payload.get("now") or "")
heartbeat = datetime.fromisoformat(heartbeat_raw.replace("Z", "+00:00"))
if heartbeat.tzinfo is None:
    heartbeat = heartbeat.replace(tzinfo=timezone.utc)
age_seconds = (datetime.now(timezone.utc) - heartbeat.astimezone(timezone.utc)).total_seconds()
last_pipeline = payload.get("last_pipeline")
last_account_refresh = payload.get("last_account_refresh")
safe = bool(
    payload.get("status") == "running"
    and payload.get("active_event") in (None, "")
    and 0 <= age_seconds <= 180
    and isinstance(last_pipeline, dict)
    and last_pipeline.get("ok") is False
    and last_pipeline.get("event") in {"startup", "morning", "post_close"}
    and str(last_pipeline.get("error") or "").strip()
    and not (
        isinstance(last_account_refresh, dict)
        and last_account_refresh.get("action") in {"failed", "retry_wait"}
    )
)
raise SystemExit(0 if safe else 1)
PY
}

authenticated_source_handoff_trading_scheduler_is_safe() {
  local service="$1" container="$2" health="$3" attempt
  [[ "$source_handoff_marker_owned" -eq 1 \
    && "$service" == "trading-scheduler" \
    && "$health" == "unhealthy" ]] || return 1
  for attempt in 1 2; do
    if timeout --kill-after=5s 60s docker exec -i "$container" \
      python scripts/check_linux_pipeline_health.py \
        --status-path /app/tmp/linux_trading_orchestrator.last.json \
        --max-age-hours 96 \
        --trading-api-base http://trading-api:8200 \
        --scheduler-pause-path /app/tmp/linux_autotrade.paused \
        --durable-buy-brake-path /app/tmp/live_new_buys.paused \
      >/dev/null; then
      return 0
    fi
  done
  # Admission is based on fresh broker evidence under the existing BUY pause.
  # The normal handoff still quiesces engines and reconciles exact pre/post state.
  timeout --kill-after=5s 90s docker exec -i "$container" python - <<'PY'
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

scheduler = json.loads(Path("/app/tmp/linux_trading_orchestrator.last.json").read_text())
heartbeat = datetime.fromisoformat(str(scheduler.get("heartbeat_at") or "").replace("Z", "+00:00"))
age = (datetime.now(timezone.utc) - heartbeat).total_seconds()
if scheduler.get("status") != "running" or scheduler.get("ok") is not True or not 0 <= age <= 180:
    raise SystemExit(1)


def fetch(path):
    request = Request(
        f"http://trading-api:8200{path}",
        headers={"Accept": "application/json", "User-Agent": "kstock-deploy-harness/1"},
    )
    with urlopen(request, timeout=10) as response:
        envelope = json.loads(response.read().decode("utf-8"))
    payload = envelope.get("data") if envelope.get("ok") is True else None
    if not isinstance(payload, dict):
        raise SystemExit(1)
    return payload


def paused_and_no_pending():
    strategy = fetch("/api/strategy/health")
    control = fetch("/api/autotrade/control-state")
    return bool(
        strategy.get("new_buys_paused") is True
        and control.get("new_buys_paused") is True
        and all(type(control.get(key)) is int and control[key] == 0
                for key in ("pending_orders_count", "working_live_orders_count"))
    )


if not paused_and_no_pending():
    raise SystemExit(1)
gateway = fetch("/api/gateway/status")
account = str(gateway.get("resolved_account_no") or "").strip()
if gateway.get("connected") is not True or not account:
    raise SystemExit(1)
request = Request(
    "http://trading-api:8200/api/account/prepare",
    data=b"{}", headers={"Content-Type": "application/json"}, method="POST",
)
with urlopen(request, timeout=45) as response:
    envelope = json.loads(response.read().decode("utf-8"))
prepared = envelope.get("data") if envelope.get("ok") is True else None
if not isinstance(prepared, dict):
    raise SystemExit(1)
safe = bool(
    prepared.get("prepare_completed") is True
    and prepared.get("account_queries_complete") is True
    and prepared.get("connected") is True
    and prepared.get("financial_snapshot_ready") is True
    and prepared.get("auth_status") == "ready"
    and prepared.get("server_mode") == "real"
    and str(prepared.get("resolved_account_no") or "").strip() == account
    and not prepared.get("last_error")
    and not prepared.get("sync_errors")
    and not prepared.get("reconciliation_required")
    and all(isinstance(prepared.get(key), list)
            for key in ("holdings", "open_orders", "order_history"))
    and prepared.get("open_orders") == []
)
raise SystemExit(0 if safe and paused_and_no_pending() else 1)
PY
}

degraded_staged_trading_scheduler_is_safe() {
  local service="$1" container="$2" health="$3" trading_container
  [[ ( "$stage_only" -eq 1 || "$activate_staged" -eq 1 ) \
    && "$service" == "trading-scheduler" \
    && "$health" == "unhealthy" ]] || return 1
  pause_owned_by_stage_only || return 1
  [[ -f "$durable_buy_brake_path" && ! -L "$durable_buy_brake_path" ]] || return 1
  trading_container="$(compose_service_container_id trading-api || true)"
  [[ -n "$trading_container" \
    && "$(docker inspect --format '{{.State.Status}}' "$trading_container")" == "running" \
    && "$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$trading_container")" == "healthy" ]] \
    || return 1
  docker exec -i "$trading_container" python - <<'PY'
import json
from pathlib import Path

state = json.loads(
    Path("/app/cache/autotrade_state.json").read_text(encoding="utf-8-sig")
)
safe = bool(
    str(state.get("engine_state") or "").upper() == "STOPPED"
    and state.get("new_buys_paused") is True
)
raise SystemExit(0 if safe else 1)
PY
}

prebuild_runtime_health_is_acceptable() {
  local service="$1" container="$2" health="$3"
  [[ "$health" == "healthy" ]] \
    || degraded_public_scheduler_is_safe "$service" "$container" "$health" \
    || authenticated_source_handoff_trading_scheduler_is_safe "$service" "$container" "$health" \
    || degraded_staged_trading_scheduler_is_safe "$service" "$container" "$health"
}

stopped_private_prebuild_recovery_is_acceptable() {
  local service="$1" status="$2"
  [[ "$source_handoff_allows_stopped_private_recovery" -eq 1 \
    && "$status" == "exited" \
    && ( "$service" == "trading-api" || "$service" == "trading-scheduler" ) ]]
}

source_handoff_runtime_revision_is_acceptable() {
  local runtime_revision="$1" service="$2"
  [[ "$source_handoff_marker_owned" -eq 1 ]] || return 1
  git merge-base --is-ancestor "$runtime_revision" "$deployed_commit" 2>/dev/null \
    || { [[ "$service" == "morning-pipeline" ]] \
      && python3 scripts/aws_public_source_snapshot.py --verify-runtime-projection \
        "$runtime_revision" "$deployed_commit"; }
}

read_prebuild_embedded_revision() {
  local service="$1" container_id="$2" status="$3"
  if [[ "$status" == "running" ]]; then
    docker exec -i "$container_id" sh -c "tr -d '[:space:]' < /opt/kstock/source-commit"
    return
  fi
  stopped_private_prebuild_recovery_is_acceptable "$service" "$status" || return 1
  docker cp "$container_id:/opt/kstock/source-commit" - \
    | tar --extract --to-stdout --file=- source-commit \
    | tr -d '[:space:]'
}

restore_prebuild_service_image_refs() {
  local index image_tag image_ref expected_image_id actual_image_id service
  local retain_marker="${1:-0}" restore_failed=0 marker_tmp
  [[ "${#prebuild_pinned_image_tags[@]}" -gt 0 ]] || return 0
  if [[ "${#prebuild_pinned_image_tags[@]}" -ne "${#prebuild_compose_image_refs[@]}" \
    || "${#prebuild_pinned_image_tags[@]}" -ne "${#prebuild_pinned_services[@]}" \
    || "${#prebuild_pinned_image_tags[@]}" -ne "${#prebuild_original_image_ids[@]}" ]]; then
    echo "Deploy cleanup could not restore service image tags: pin metadata is incomplete." >&2
    marker_tmp="$PROJECT_ROOT/tmp/.prebuild-image-tag-restore.${STAMP}.$$.tmp"
    printf '%s\n' \
      "status=restore_required" \
      "reason=pin_metadata_incomplete" \
      "deploy_stamp=$STAMP" \
      "deployed_commit=$deployed_commit" >"$marker_tmp"
    chmod 600 "$marker_tmp"
    mv -f -- "$marker_tmp" "$prebuild_tag_restore_marker_path"
    return 1
  fi
  for ((index = 0; index < ${#prebuild_pinned_image_tags[@]}; index++)); do
    image_tag="${prebuild_pinned_image_tags[$index]}"
    image_ref="${prebuild_compose_image_refs[$index]}"
    expected_image_id="${prebuild_original_image_ids[$index]}"
    service="${prebuild_pinned_services[$index]}"
    if ! docker image inspect "$image_tag" >/dev/null 2>&1 \
      || ! docker image tag "$image_tag" "$image_ref"; then
      echo "Deploy cleanup could not restore service image tag: $service $image_ref" >&2
      restore_failed=1
      continue
    fi
    actual_image_id="$(docker image inspect --format '{{.Id}}' "$image_ref" 2>/dev/null || true)"
    if [[ "$actual_image_id" != "$expected_image_id" ]]; then
      echo "Deploy cleanup restored the wrong service image: $service $image_ref" >&2
      restore_failed=1
    fi
  done
  if [[ "$restore_failed" -ne 0 ]]; then
    marker_tmp="$PROJECT_ROOT/tmp/.prebuild-image-tag-restore.${STAMP}.$$.tmp"
    {
      printf '%s\n' \
        "status=restore_required" \
        "deploy_stamp=$STAMP" \
        "deployed_commit=$deployed_commit"
      for ((index = 0; index < ${#prebuild_pinned_image_tags[@]}; index++)); do
        printf '%s\n' \
          "service_${index}=${prebuild_pinned_services[$index]}" \
          "image_ref_${index}=${prebuild_compose_image_refs[$index]}" \
          "expected_image_${index}=${prebuild_original_image_ids[$index]}" \
          "pin_${index}=${prebuild_pinned_image_tags[$index]}"
      done
    } >"$marker_tmp"
    chmod 600 "$marker_tmp"
    mv -f -- "$marker_tmp" "$prebuild_tag_restore_marker_path"
    return 1
  fi
  if [[ "$retain_marker" -eq 0 ]]; then
    rm -f -- "$prebuild_tag_restore_marker_path"
  fi
  return 0
}

rollback_prebuild_runtime_from_restored_refs() {
  local index service container_id current_image health status
  local -a changed_services=()
  for ((index = 0; index < ${#prebuild_pinned_services[@]}; index++)); do
    service="${prebuild_pinned_services[$index]}"
    container_id="$(compose_service_container_id "$service" || true)"
    current_image=""
    if [[ -n "$container_id" ]]; then
      current_image="$(docker inspect --format '{{.Image}}' "$container_id")"
    fi
    if [[ "$current_image" != "${prebuild_original_image_ids[$index]}" ]]; then
      changed_services+=("$service")
    fi
  done
  if [[ "${#changed_services[@]}" -gt 0 ]]; then
    docker compose up -d --no-build --no-deps --force-recreate --wait \
      "${changed_services[@]}"
  fi
  for ((index = 0; index < ${#prebuild_pinned_services[@]}; index++)); do
    service="${prebuild_pinned_services[$index]}"
    container_id="$(compose_service_container_id "$service" || true)"
    [[ -n "$container_id" ]] || return 1
    current_image="$(docker inspect --format '{{.Image}}' "$container_id")"
    health="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$container_id")"
    status="$(docker inspect --format '{{.State.Status}}' "$container_id")"
    [[ "$current_image" == "${prebuild_original_image_ids[$index]}" ]] \
      && { prebuild_runtime_health_is_acceptable "$service" "$container_id" "$health" \
        || stopped_private_prebuild_recovery_is_acceptable "$service" "$status"; } \
      || return 1
  done
}

verify_prebuild_runtime_coherence() {
  local service container_id runtime_revision embedded_revision image_id
  local image_ref tagged_image_id health status
  local expected_revision="" expected_private_revision=""
  local -a runtime_services=()
  [[ ! -e "$prebuild_tag_restore_marker_path" \
    || "$source_handoff_marker_owned" -eq 1 ]] || {
    echo "Deploy refused: prior service image-tag restoration is unresolved." >&2
    return 1
  }
  if [[ "$SCOPE" == "public" ]]; then
    runtime_services=(public-api morning-pipeline)
  elif [[ "$stage_only" -eq 1 || "$SCOPE" == "all" ]]; then
    runtime_services=(public-api trading-api morning-pipeline trading-scheduler)
  else
    runtime_services=(trading-api trading-scheduler)
  fi
  for service in "${runtime_services[@]}"; do
    container_id="$(compose_service_container_id "$service" || true)"
    [[ -n "$container_id" ]] || {
      echo "Deploy refused: prior $service container is required for runtime coherence." >&2
      return 1
    }
    runtime_revision="$(docker inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$container_id")"
    status="$(docker inspect --format '{{.State.Status}}' "$container_id")"
    embedded_revision="$(read_prebuild_embedded_revision "$service" "$container_id" "$status")"
    image_id="$(docker inspect --format '{{.Image}}' "$container_id")"
    health="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$container_id")"
    image_ref="$(compose_image_ref_for_service "$service")"
    tagged_image_id="$(docker image inspect --format '{{.Id}}' "$image_ref" 2>/dev/null || true)"
    if [[ ! "$runtime_revision" =~ ^[0-9a-f]{40}$ \
      || "$embedded_revision" != "$runtime_revision" ]]; then
      echo "Deploy refused: $service runtime source identity is invalid." >&2
      return 1
    fi
    if [[ "$source_handoff_marker_owned" -eq 1 ]] \
      && ! source_handoff_runtime_revision_is_acceptable "$runtime_revision" "$service"; then
      echo "Deploy refused: $service runtime revision is not an ancestor of the source-handoff target." >&2
      return 1
    fi
    if stopped_private_prebuild_recovery_is_acceptable "$service" "$status"; then
      if [[ -z "$expected_private_revision" ]]; then
        expected_private_revision="$runtime_revision"
      elif [[ "$runtime_revision" != "$expected_private_revision" ]]; then
        echo "Deploy refused: stopped private services contain mixed source revisions." >&2
        return 1
      fi
    else
      prebuild_runtime_health_is_acceptable "$service" "$container_id" "$health" || {
        echo "Deploy refused: $service runtime source identity is invalid." >&2
        return 1
      }
      if [[ -z "$expected_revision" ]]; then
        expected_revision="$runtime_revision"
      elif [[ "$runtime_revision" != "$expected_revision" \
        && "$source_handoff_marker_owned" -ne 1 ]]; then
        echo "Deploy refused: running services contain mixed source revisions." >&2
        return 1
      fi
    fi
    docker image inspect "$image_id" >/dev/null || {
      echo "Deploy refused: current $service image is unavailable for rollback." >&2
      return 1
    }
    [[ "$tagged_image_id" == "$image_id" ]] || {
      echo "Deploy refused: mutable Compose tag for $service differs from the running image." >&2
      return 1
    }
  done
  if [[ "$source_handoff_allows_stopped_private_recovery" -eq 1 ]]; then
    [[ "$expected_revision" == "$source_handoff_previous_commit" \
      && "$expected_private_revision" =~ ^[0-9a-f]{40}$ ]] || {
      echo "Deploy refused: stopped-private recovery source revisions are incomplete." >&2
      return 1
    }
  fi
}

verify_prebuild_containers_unchanged() {
  local index service expected_container expected_image current_container current_image image_tag
  if [[ "${#prebuild_pinned_services[@]}" -ne "${#prebuild_container_ids[@]}" \
    || "${#prebuild_pinned_services[@]}" -ne "${#prebuild_original_image_ids[@]}" ]]; then
    echo "Deploy refused: prebuild runtime identity metadata is incomplete." >&2
    return 1
  fi
  for ((index = 0; index < ${#prebuild_pinned_services[@]}; index++)); do
    service="${prebuild_pinned_services[$index]}"
    expected_container="${prebuild_container_ids[$index]}"
    expected_image="${prebuild_original_image_ids[$index]}"
    image_tag="${prebuild_pinned_image_tags[$index]}"
    docker image inspect "$image_tag" >/dev/null || {
      echo "Deploy refused: rollback pin disappeared during the image build: $service" >&2
      return 1
    }
    current_container="$(compose_service_container_id "$service" || true)"
    [[ "$current_container" == "$expected_container" ]] || {
      echo "Deploy refused: $service container changed during the image build." >&2
      return 1
    }
    current_image="$(docker inspect --format '{{.Image}}' "$current_container")"
    [[ "$current_image" == "$expected_image" ]] || {
      echo "Deploy refused: $service runtime image changed during the image build." >&2
      return 1
    }
  done
}

pin_previous_runtime_images_for_build() {
  local service container_id image_id image_tag image_ref
  local -a rollback_services=()
  if [[ "$SCOPE" == "public" ]]; then
    rollback_services=(public-api morning-pipeline)
  else
    rollback_services=(trading-api trading-scheduler)
  fi
  if [[ "$stage_only" -eq 1 || "$SCOPE" == "all" ]]; then
    rollback_services=(public-api trading-api morning-pipeline trading-scheduler)
  fi
  for service in "${rollback_services[@]}"; do
    container_id="$(compose_service_container_id "$service" || true)"
    [[ -n "$container_id" ]] || {
      echo "Deploy refused: prior $service container is required for rollback." >&2
      return 1
    }
    image_id="$(docker inspect --format '{{.Image}}' "$container_id")"
    docker image inspect "$image_id" >/dev/null
    image_tag="kstock-prebuild-rollback-${service}:${STAMP}"
    image_ref="$(compose_image_ref_for_service "$service")"
    docker image tag "$image_id" "$image_tag"
    prebuild_pinned_image_tags+=("$image_tag")
    prebuild_compose_image_refs+=("$image_ref")
    prebuild_pinned_services+=("$service")
    prebuild_original_image_ids+=("$image_id")
    prebuild_container_ids+=("$container_id")
  done
}

write_prebuild_mutation_marker() {
  local index marker_tmp
  marker_tmp="$PROJECT_ROOT/tmp/.prebuild-image-tag-restore.${STAMP}.$$.tmp"
  {
    printf '%s\n' \
      "status=mutation_in_progress" \
      "deploy_stamp=$STAMP" \
      "deployed_commit=$deployed_commit"
    for ((index = 0; index < ${#prebuild_pinned_image_tags[@]}; index++)); do
      printf '%s\n' \
        "service_${index}=${prebuild_pinned_services[$index]}" \
        "image_ref_${index}=${prebuild_compose_image_refs[$index]}" \
        "expected_image_${index}=${prebuild_original_image_ids[$index]}" \
        "pin_${index}=${prebuild_pinned_image_tags[$index]}"
    done
  } >"$marker_tmp"
  chmod 600 "$marker_tmp"
  mv -f -- "$marker_tmp" "$prebuild_tag_restore_marker_path"
}

clear_prebuild_mutation_marker_after_coherent_activation() {
  [[ "$activate_staged" -eq 1 ]] || rm -f -- "$prebuild_tag_restore_marker_path"
}

commit_completed_deployment() {
  local marker_tmp
  if [[ "$source_handoff_marker_owned" -eq 1 ]]; then
    # Reuse the existing transaction marker so the parent can distinguish a
    # completed runtime from a child that actually restored its old images.
    marker_tmp="$PROJECT_ROOT/tmp/.source-transition.${STAMP}.$$.tmp"
    printf '%s\n' \
      'status=source_runtime_committed' \
      "token=$KSTOCK_SOURCE_HANDOFF_TOKEN" \
      "previous_commit=$source_handoff_previous_commit" \
      "target_commit=$deployed_commit" >"$marker_tmp"
    chmod 600 "$marker_tmp"
    mv -f -- "$marker_tmp" "$prebuild_tag_restore_marker_path"
  else
    clear_prebuild_mutation_marker_after_coherent_activation
  fi
  deploy_succeeded=1
}

retain_source_handoff_marker_for_parent() {
  local marker_tmp
  [[ "$source_handoff_marker_owned" -eq 1 ]] || return 1
  marker_tmp="$PROJECT_ROOT/tmp/.source-transition.${STAMP}.$$.tmp"
  printf '%s\n' \
    "status=source_child_failed_runtime_restored" \
    "token=$KSTOCK_SOURCE_HANDOFF_TOKEN" \
    "previous_commit=$source_handoff_previous_commit" \
    "target_commit=$deployed_commit" >"$marker_tmp"
  chmod 600 "$marker_tmp"
  mv -f -- "$marker_tmp" "$prebuild_tag_restore_marker_path"
}

cleanup_prebuild_artifacts() {
  local exit_code=$?
  cleanup_sealed_build_context || true
  if [[ "$exit_code" -ne 0 ]]; then
    if restore_prebuild_service_image_refs 1 >>"$LOG_PATH" 2>&1; then
      if [[ "$source_handoff_marker_owned" -eq 1 ]]; then
        if ! retain_source_handoff_marker_for_parent; then
          echo "prebuild_image_tag_restore=parent-marker-failed pins=retained" >&2
          return "$exit_code"
        fi
      else
        rm -f -- "$prebuild_tag_restore_marker_path"
      fi
      cleanup_prebuild_image_pins
    else
      echo "prebuild_image_tag_restore=failed pins=retained marker=$prebuild_tag_restore_marker_path" >&2
    fi
  else
    cleanup_prebuild_image_pins
  fi
  return "$exit_code"
}

cleanup_sealed_build_context() {
  if [[ -n "$sealed_archive_path" ]]; then
    case "$sealed_archive_path" in
      "$sealed_build_parent"/kstock-sealed-source."$STAMP".*.tar)
        rm -f -- "$sealed_archive_path"
        ;;
      *)
        echo "Refusing unexpected sealed archive cleanup: $sealed_archive_path" >&2
        return 1
        ;;
    esac
    sealed_archive_path=""
  fi
  if [[ -n "$sealed_build_root" ]]; then
    case "$sealed_build_root" in
      "$sealed_build_parent"/kstock-sealed-source."$STAMP".*)
        rm -rf -- "$sealed_build_root"
        ;;
      *)
        echo "Refusing unexpected sealed context cleanup: $sealed_build_root" >&2
        return 1
        ;;
    esac
    sealed_build_root=""
    sealed_build_context=""
  fi
}

prepare_sealed_build_context() {
  if [[ -L "$sealed_build_parent" ]]; then
    echo "Deploy refused: sealed build parent must not be a symlink: $sealed_build_parent" >&2
    return 1
  fi
  if [[ ! -d "$sealed_build_parent" ]]; then
    install -d -m 700 "$sealed_build_parent"
  fi
  sealed_build_parent="$(cd -- "$sealed_build_parent" && pwd -P)"
  if [[ ! -w "$sealed_build_parent" ]]; then
    echo "Deploy refused: sealed build parent is not writable: $sealed_build_parent" >&2
    return 1
  fi
  sealed_build_root="$(
    mktemp -d "$sealed_build_parent/kstock-sealed-source.${STAMP}.XXXXXX"
  )"
  sealed_build_context="$sealed_build_root/source"
  sealed_archive_path="$(
    mktemp "$sealed_build_parent/kstock-sealed-source.${STAMP}.XXXXXX.tar"
  )"
  install -d -m 700 "$sealed_build_context"
  git archive --format=tar --output="$sealed_archive_path" "$deployed_commit"
  tar --extract --file="$sealed_archive_path" \
    --directory="$sealed_build_context" \
    --no-same-owner --no-same-permissions
  rm -f -- "$sealed_archive_path"
  sealed_archive_path=""
  [[ -f "$sealed_build_context/Dockerfile" \
    && -f "$sealed_build_context/compose.yaml" \
    && -f "$sealed_build_context/.dockerignore" ]]
  [[ ! -e "$sealed_build_context/.git" \
    && ! -e "$sealed_build_context/cache" \
    && ! -e "$sealed_build_context/tmp" ]]
}

engage_file_brake() {
  local target="$1"
  [[ -e "$target" ]] || sudo install -m 600 -o "$(id -un)" -g "$(id -gn)" /dev/null "$target"
}

pause_owned_by_stage_only() {
  python3 scripts/deploy_pause_provenance.py matches \
    --pause-path "$pause_path" \
    --marker-path "$stage_only_pause_marker_path" \
    --prefix "kstock-stage-only-pause-v1:"
}

claim_stage_only_pause() {
  local token token_path
  if [[ -e "$pause_path" ]]; then
    if pause_owned_by_stage_only; then
      stage_owned_pause_at_start=1
    else
      echo "scheduler_pause=manual-retained" >>"$LOG_PATH"
    fi
    return 0
  fi
  token="${1:-kstock-stage-only-pause-v1:${deployed_commit}:${STAMP}}"
  token_path="$PROJECT_ROOT/tmp/.stage-only-pause-token.${STAMP}"
  printf '%s\n' "$token" >"$token_path"
  chmod 600 "$token_path"
  sudo install -m 600 -o "$(id -un)" -g "$(id -gn)" "$token_path" "$pause_path"
  install -m 600 "$token_path" "$stage_only_pause_marker_path"
  rm -f -- "$token_path"
  stage_owned_pause_at_start=1
}

release_stage_owned_pause() {
  local result
  result="$(python3 scripts/deploy_pause_provenance.py release \
    --pause-path "$pause_path" \
    --marker-path "$stage_only_pause_marker_path" \
    --prefix "kstock-stage-only-pause-v1:")"
  if [[ "$result" != "released" ]]; then
    echo "scheduler_pause=manual-retained"
    return 0
  fi
  echo "scheduler_pause=stage-only-released"
}

transient_pause_owned_by_deploy() {
  python3 scripts/deploy_pause_provenance.py matches \
    --pause-path "$pause_path" \
    --marker-path "$transient_pause_marker_path" \
    --prefix "kstock-deploy-pause-v1:"
}

claim_transient_deploy_pause() {
  local token token_path
  [[ ! -e "$pause_path" ]] || return 0
  token="kstock-deploy-pause-v1:${deployed_commit}:${STAMP}"
  token_path="$PROJECT_ROOT/tmp/.deploy-pause-token.${STAMP}"
  printf '%s\n' "$token" >"$token_path"
  chmod 600 "$token_path"
  sudo install -m 600 -o "$(id -un)" -g "$(id -gn)" "$token_path" "$pause_path"
  install -m 600 "$token_path" "$transient_pause_marker_path"
  rm -f -- "$token_path"
}

release_transient_deploy_pause() {
  local result
  result="$(python3 scripts/deploy_pause_provenance.py release \
    --pause-path "$pause_path" \
    --marker-path "$transient_pause_marker_path" \
    --prefix "kstock-deploy-pause-v1:")"
  if [[ "$result" != "released" ]]; then
    echo "scheduler_pause=manual-retained"
    return 0
  fi
  echo "scheduler_pause=deploy-released"
}

submitted_order_count() {
  python3 - "$PROJECT_ROOT/cache/rest_live_orders.sqlite3" <<'PY'
import sqlite3
import sys
from pathlib import Path

path = Path(sys.argv[1])
if not path.is_file():
    print(0)
    raise SystemExit(0)
connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=30)
try:
    table = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='rest_pilot_order_intents'"
    ).fetchone()
    if table is None:
        raise SystemExit("order journal schema is missing")
    # Rows are append-only order intents. Count both RESERVED and SUBMITTED so
    # an in-flight broker call cannot disappear from the deployment delta just
    # because it has not yet been bound to a broker order number.
    row = connection.execute(
        "SELECT COUNT(*) FROM rest_pilot_order_intents"
    ).fetchone()
    print(int(row[0] if row else 0))
finally:
    connection.close()
PY
}

current_private_container_ids() {
  local trading_id scheduler_id
  trading_id="$(docker compose ps -q trading-api)"
  scheduler_id="$(docker compose ps -q trading-scheduler)"
  [[ -n "$trading_id" && -n "$scheduler_id" ]] || return 1
  printf '%s %s\n' "$trading_id" "$scheduler_id"
}

activation_receipt_matches_current() {
  local required_state="${1:-activated}" trading_id="${2:-}" scheduler_id="${3:-}"
  if [[ -z "$trading_id" || -z "$scheduler_id" ]]; then
    read -r trading_id scheduler_id < <(current_private_container_ids) || return 1
  fi
  python3 scripts/deploy_pause_provenance.py receipt-matches \
    --receipt-path "$activation_receipt_path" \
    --commit "$deployed_commit" \
    --trading-container-id "$trading_id" \
    --scheduler-container-id "$scheduler_id" \
    --state "$required_state"
}

write_current_activation_receipt() {
  local state="${1:-activated}" trading_id="${2:-}" scheduler_id="${3:-}"
  if [[ -z "$trading_id" || -z "$scheduler_id" ]]; then
    read -r trading_id scheduler_id < <(current_private_container_ids)
  fi
  python3 scripts/deploy_pause_provenance.py write-receipt \
    --receipt-path "$activation_receipt_path" \
    --commit "$deployed_commit" \
    --trading-container-id "$trading_id" \
    --scheduler-container-id "$scheduler_id" \
    --state "$state"
}

arm_activation_guard() {
  python3 - "$activation_guard_path" "$deployed_commit" \
    "$activation_trading_container_id" "$activation_scheduler_container_id" <<'PY'
import json
import os
import sys
import tempfile
from pathlib import Path

path = Path(sys.argv[1])
payload = {
    "version": "kstock-staged-activation-guard-v1",
    "state": "activating",
    "commit": sys.argv[2],
    "trading_api_container_id": sys.argv[3],
    "trading_scheduler_container_id": sys.argv[4],
}
path.parent.mkdir(parents=True, exist_ok=True)
descriptor, temporary_name = tempfile.mkstemp(
    prefix=f".{path.name}.", dir=path.parent, text=True
)
temporary_path = Path(temporary_name)
try:
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=True, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    temporary_path.chmod(0o600)
    os.replace(temporary_path, path)
    directory_fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)
finally:
    temporary_path.unlink(missing_ok=True)
PY
  activation_guard_armed=1
}

clear_activation_guard() {
  rm -f -- "$activation_guard_path"
  activation_guard_armed=0
}

activation_scheduler_window_status() {
  python3 - <<'PY'
from datetime import datetime, time
import os
from zoneinfo import ZoneInfo


def parse_clock(name, default):
    raw = str(os.environ.get(name, default)).strip()
    hour, minute = raw.split(":", 1)
    return time(int(hour), int(minute))


now = datetime.now(ZoneInfo("Asia/Seoul"))
start = parse_clock("KIWOM_LINUX_AUTOTRADE_START_AT", "08:40")
end = parse_clock("KIWOM_LINUX_AUTOTRADE_START_WINDOW_END", "15:45")
inside = now.weekday() < 5 and start <= now.time().replace(tzinfo=None) <= end
print("open" if inside else "closed")
PY
}

verify_activation_brakes_released() {
  local trading_id="$1" window_status
  [[ ! -e "$durable_buy_brake_path" \
    && ! -e "$pause_path" \
    && ! -e "$stage_only_pause_marker_path" ]] || return 1
  window_status="$(activation_scheduler_window_status)" || return 1
  docker exec -i "$trading_id" python - "$window_status" <<'PY'
import json
import sys
import urllib.request

def read(url):
    with urllib.request.urlopen(url, timeout=15) as response:
        envelope = json.loads(response.read().decode("utf-8"))
    return envelope.get("data", envelope) if isinstance(envelope, dict) else {}

state = read("http://127.0.0.1:8200/api/autotrade/control-state")
gateway = read("http://127.0.0.1:8200/api/gateway/status")
if str(state.get("mode") or "").lower() != "real":
    raise SystemExit("activation receipt exists but the engine is not in real mode")
if sys.argv[1] == "open":
    if state.get("is_engine_active") is not True:
        raise SystemExit("activation receipt exists but the real engine is not active")
elif not (
    state.get("is_engine_active") is False
    and str(state.get("engine_state") or "").upper() == "STOPPED"
    and state.get("cycle_stalled") is not True
):
    raise SystemExit("after-hours activation did not leave a clean stopped engine")
if state.get("new_buys_paused") is not False:
    raise SystemExit("activation receipt exists but API BUY pause is still engaged")
if gateway.get("durable_buy_brake_engaged") is not False:
    raise SystemExit("activation receipt exists but durable BUY brake is still engaged")
PY
}

activation_can_resume_final_api_release() {
  local trading_id="$1" window_status
  [[ ! -e "$activation_guard_path" \
    && ! -e "$durable_buy_brake_path" \
    && ! -e "$pause_path" \
    && ! -e "$stage_only_pause_marker_path" ]] || return 1
  window_status="$(activation_scheduler_window_status)" || return 1
  docker exec -i "$trading_id" python - "$window_status" <<'PY'
import json
import sys
import urllib.request

def read(url):
    timeout = 90 if url.endswith("/api/autotrade/state") else 30
    with urllib.request.urlopen(url, timeout=timeout) as response:
        envelope = json.loads(response.read().decode("utf-8"))
    return envelope.get("data", envelope) if isinstance(envelope, dict) else {}

state = read("http://127.0.0.1:8200/api/autotrade/state")
gateway = read("http://127.0.0.1:8200/api/gateway/status")
if str(state.get("mode") or "").lower() != "real":
    raise SystemExit("interrupted activation cannot resume outside real mode")
if sys.argv[1] == "open":
    if state.get("is_engine_active") is not True:
        raise SystemExit("interrupted activation cannot resume without an active engine")
elif not (
    state.get("is_engine_active") is False
    and str(state.get("engine_state") or "").upper() == "STOPPED"
    and state.get("cycle_stalled") is not True
):
    raise SystemExit("interrupted after-hours activation is not cleanly stopped")
if state.get("new_buys_paused") is not True:
    raise SystemExit("interrupted activation is not fenced by the final API BUY pause")
if gateway.get("durable_buy_brake_engaged") is not False:
    raise SystemExit("interrupted activation still has a durable BUY brake")
PY
}

wait_for_scheduler_active_observation() {
  local trading_id="$1" observation
  observation="$(python3 - \
    "$PROJECT_ROOT/tmp/linux_trading_orchestrator.last.json" \
    "$PROJECT_ROOT/tmp/linux_autotrade.paused" <<'PY'
from datetime import datetime, time as clock_time
import json
import os
import time
from pathlib import Path
from zoneinfo import ZoneInfo

path = Path(__import__("sys").argv[1])
pause_path = Path(__import__("sys").argv[2])
deadline = time.monotonic() + 45
last_action = "missing"
def parse_clock(name, default):
    raw = str(os.environ.get(name, default)).strip()
    hour, minute = raw.split(":", 1)
    return clock_time(int(hour), int(minute))

start_clock = parse_clock("KIWOM_LINUX_AUTOTRADE_START_AT", "08:40")
end_clock = parse_clock("KIWOM_LINUX_AUTOTRADE_START_WINDOW_END", "15:45")
while time.monotonic() < deadline:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        last = payload.get("last_autotrade")
        last = last if isinstance(last, dict) else {}
        last_action = str(last.get("action") or "missing")
        now = datetime.now(ZoneInfo("Asia/Seoul"))
        heartbeat = datetime.fromisoformat(str(payload.get("heartbeat_at") or ""))
        heartbeat_age = (now - heartbeat.astimezone(now.tzinfo)).total_seconds()
        outside_window = (
            now.weekday() >= 5
            or now.timetz().replace(tzinfo=None) < start_clock
            or now.timetz().replace(tzinfo=None) > end_clock
        )
        if (
            payload.get("status") == "running"
            and 0 <= heartbeat_age <= 30
            and outside_window
        ):
            print("scheduler_autotrade_observation=heartbeat_outside_start_window")
            raise SystemExit(0)
        if last_action in {"already_active", "started"}:
            print(f"scheduler_autotrade_observation={last_action}")
            raise SystemExit(0)
        if (
            payload.get("status") == "running"
            and 0 <= heartbeat_age <= 30
            and last_action == "paused"
            and "pause file exists" in str(last.get("reason") or "")
            and not pause_path.exists()
        ):
            print("scheduler_autotrade_observation=fresh_heartbeat_after_pause_release")
            raise SystemExit(0)
        if last_action == "outside_start_window":
            start_at = datetime.fromisoformat(str(last.get("start_at") or ""))
            end_at = datetime.fromisoformat(str(last.get("end_at") or ""))
            if (
                0 <= heartbeat_age <= 30
                and start_at.tzinfo is not None
                and end_at.tzinfo is not None
                and (now < start_at.astimezone(now.tzinfo) or now > end_at.astimezone(now.tzinfo))
            ):
                print("scheduler_autotrade_observation=outside_start_window")
                raise SystemExit(0)
    except (OSError, ValueError, TypeError):
        last_action = "unreadable"
    time.sleep(2)
raise SystemExit(
    "trading scheduler did not observe the active engine after release; "
    f"last_action={last_action}"
)
PY
  )" || return 1
  if [[ "$observation" == \
      "scheduler_autotrade_observation=fresh_heartbeat_after_pause_release" ]]; then
    docker exec -i "$trading_id" python - <<'PY' || return 1
import json
import urllib.request

def read(path):
    with urllib.request.urlopen("http://127.0.0.1:8200" + path, timeout=90) as response:
        envelope = json.loads(response.read().decode("utf-8"))
    return envelope.get("data", envelope) if isinstance(envelope, dict) else {}

state = read("/api/autotrade/state")
gateway = read("/api/gateway/status")
if str(state.get("mode") or "").lower() != "real":
    raise SystemExit("scheduler heartbeat fallback requires real mode")
if state.get("is_engine_active") is not True:
    raise SystemExit("scheduler heartbeat fallback requires an active engine")
if state.get("cycle_stalled") is True:
    raise SystemExit("scheduler heartbeat fallback rejects a stalled engine")
api_buy_pause = state.get("new_buys_paused")
scheduler_owned_data_pause = bool(
    api_buy_pause is True
    and str(state.get("new_buys_paused_updated_by") or "") == "linux_autotrade_scheduler"
    and str(state.get("new_buys_paused_reason") or "") == "public_trading_data_not_ready"
)
if api_buy_pause is not False and not scheduler_owned_data_pause:
    raise SystemExit("scheduler heartbeat fallback requires the API BUY pause released")
if gateway.get("durable_buy_brake_engaged") is not False:
    raise SystemExit("scheduler heartbeat fallback requires the durable BUY brake released")
if scheduler_owned_data_pause:
    print("scheduler_active_observation=scheduler_owned_data_pause")
PY
  fi
  echo "$observation"
}

capture_private_handoff_account_prepare() {
  local container="$1" output="$2" temporary
  [[ "$container" =~ ^[0-9a-f]{12,64}$ && ! -L "$output" ]] || return 1
  temporary="$(mktemp "${output}.tmp.XXXXXX")"
  # Transaction receipts need current broker/auth data. Recommendation analysis
  # is checked by the final runtime audit after the shared pool is active.
  if ! (umask 077; docker exec -i "$container" python - <<'PY' >"$temporary"
import json
import math
import os
import urllib.request

# REST prepare performs the account bundle and a second position/order sync.
# Budget the sequential reads plus OAuth/slack from the existing request
# timeout; a single-read 60s deadline can abort healthy reconciliation.
rest_timeout = float(os.environ.get("KIWOOM_REST_TRADING_TIMEOUT_SECONDS", "").strip() or "15")
if not math.isfinite(rest_timeout) or rest_timeout <= 0:
    raise SystemExit("Private account request timeout is not valid")
prepare_timeout = max(180.0, 12 * rest_timeout)
checks = []
for method, path, name in (
    ("POST", "/api/account/prepare", "account_prepare"),
    ("GET", "/api/account/auth-status", "account_auth_status"),
):
    request = urllib.request.Request(
        "http://127.0.0.1:8200" + path,
        data=b"{}" if method == "POST" else None,
        headers={"Content-Type": "application/json"}, method=method,
    )
    with urllib.request.urlopen(request, timeout=prepare_timeout if method == "POST" else 60) as response:
        envelope = json.load(response)
    if not isinstance(envelope, dict) or envelope.get("ok") is not True or not isinstance(envelope.get("data"), dict):
        raise SystemExit("Private account preparation response is not valid")
    checks.append({"name": name, "ok": True, "data": envelope["data"]})
print(json.dumps({"endpoint_checks": checks, "receipt_only": True, "orders_submitted": 0}))
PY
  ); then
    printf '%s\n' '{"endpoint_checks":[],"receipt_only":true,"error":"account_read_failed"}' >"$temporary"
    chmod 600 "$temporary" && mv -f -- "$temporary" "$output"
    return 1
  fi
  chmod 600 "$temporary" && mv -f -- "$temporary" "$output"
}

account_prepare_report_ready() {
  local report_path="$1"
  python3 - "$report_path" <<'PY'
import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
checks = {
    str(row.get("name") or ""): row
    for row in payload.get("endpoint_checks", [])
    if isinstance(row, dict)
}
prepare_check = checks.get("account_prepare") or {}
auth_check = checks.get("account_auth_status") or {}
prepare = prepare_check.get("data") if isinstance(prepare_check.get("data"), dict) else {}
auth = auth_check.get("data") if isinstance(auth_check.get("data"), dict) else {}

prepare_ready = bool(
    prepare_check.get("ok") is True
    and prepare.get("prepare_completed") is True
    and prepare.get("connected") is True
    and str(prepare.get("server_mode") or "").strip().lower() == "real"
    and str(prepare.get("auth_status") or "").strip().lower() == "ready"
    and prepare.get("financial_snapshot_ready") is True
    and str(prepare.get("resolved_account_no") or "").strip()
    and prepare.get("account_queries_complete") is True
)
auth_ready = bool(
    auth_check.get("ok") is True
    and auth.get("connected") is True
    and str(auth.get("server_mode") or "").strip().lower() == "real"
    and str(auth.get("auth_status") or "").strip().lower() == "ready"
    and auth.get("financial_snapshot_ready") is True
    and str(auth.get("resolved_account_no") or "").strip()
)
pipeline = auth.get("account_pipeline") if isinstance(auth.get("account_pipeline"), dict) else {}
cash = pipeline.get("cash_query") if isinstance(pipeline.get("cash_query"), dict) else {}
holdings = pipeline.get("holdings_query") if isinstance(pipeline.get("holdings_query"), dict) else {}
open_orders = pipeline.get("open_orders_query") if isinstance(pipeline.get("open_orders_query"), dict) else {}
auth_queries_ready = bool(
    cash.get("status") == "ok"
    and holdings.get("status") in {"ok", "empty"}
    and open_orders.get("status") in {"ok", "empty"}
)
if not (auth_ready and (prepare_ready or auth_queries_ready)):
    reason = (
        prepare.get("last_error")
        or auth.get("last_error")
        or prepare.get("next_step")
        or "account prepare/auth semantic readiness is incomplete"
    )
    print(f"account_prepare_ready=false reason={reason}", file=sys.stderr)
    raise SystemExit(1)
source = "prepare" if prepare_ready else "auth_pipeline_fallback"
print(f"account_prepare_ready=true source={source}")
PY
}

stop_current_autotrade_engine() {
  local trading_container_id="$1"
  if docker exec -i "$trading_container_id" python - <<'PY'
import json
from pathlib import Path

for path in (Path("/app/cache/autotrade_state.json"), Path("/app/tmp/autotrade_state.json")):
    try:
        state = json.loads(path.read_text(encoding="utf-8-sig"))
    except (FileNotFoundError, OSError, UnicodeError, json.JSONDecodeError):
        continue
    if str(state.get("engine_state") or "").upper() == "STOPPED":
        print(json.dumps({"ok": True, "engine_state": "STOPPED", "source": str(path)}))
        raise SystemExit(0)
raise SystemExit(1)
PY
  then
    return 0
  fi
  docker exec -i "$trading_container_id" python - <<'PY'
import json
import time
import urllib.error
import urllib.request


def request(path, body=None):
    call = urllib.request.Request(
        "http://127.0.0.1:8200" + path,
        data=(json.dumps(body).encode("utf-8") if body is not None else None),
        headers={"Content-Type": "application/json"},
        method="POST" if body is not None else "GET",
    )
    timeout = 20 if path == "/api/autotrade/stop" else 15
    with urllib.request.urlopen(call, timeout=timeout) as response:
        envelope = json.loads(response.read().decode("utf-8"))
    return envelope.get("data", envelope) if isinstance(envelope, dict) else {}


state = request("/api/autotrade/control-state")
if state.get("is_engine_active") is False and str(
    state.get("engine_state") or ""
).upper() == "STOPPED":
    print(json.dumps({"ok": True, "engine_state": "STOPPED"}))
    raise SystemExit(0)
if state.get("is_engine_active") is True or str(state.get("engine_state") or "").upper() == "ERROR":
    try:
        request(
            "/api/autotrade/stop",
            {
                "source": "aws_deploy_harness",
                "reason": "staged_activation_atomic_release",
            },
        )
    except (TimeoutError, urllib.error.URLError):
        # The stop endpoint historically returns the heavyweight full state.
        # Its response can time out after the stop mutation has already been
        # persisted, so confirm the lightweight control receipt below.
        pass
deadline = time.monotonic() + 90
while time.monotonic() < deadline:
    state = request("/api/autotrade/control-state")
    if state.get("is_engine_active") is False and str(
        state.get("engine_state") or ""
    ).upper() == "STOPPED":
        print(json.dumps({"ok": True, "engine_state": "STOPPED"}))
        raise SystemExit(0)
    time.sleep(2)
raise SystemExit("staged activation could not confirm a stopped engine")
PY
}

capture_private_handoff_control_state() {
  local trading_container_id="$1" output_path="$2" temporary_path
  temporary_path="${output_path}.tmp.$$"
  if ! docker exec -i "$trading_container_id" python - <<'PY' >"$temporary_path"
import json
import urllib.request

with urllib.request.urlopen(
    # Use the existing staged-runtime read budget after a build/recreation.
    # This remains a fresh API read, never a cached-file substitute for quiescence.
    "http://127.0.0.1:8200/api/autotrade/control-state", timeout=90
) as response:
    envelope = json.loads(response.read().decode("utf-8"))
state = envelope.get("data", envelope) if isinstance(envelope, dict) else None
if not isinstance(state, dict):
    raise SystemExit("autotrade control-state is malformed")
print(json.dumps(state, ensure_ascii=True, sort_keys=True))
PY
  then
    rm -f -- "$temporary_path"
    return 1
  fi
  chmod 600 "$temporary_path" || { rm -f -- "$temporary_path"; return 1; }
  mv -f -- "$temporary_path" "$output_path"
}

stop_private_scheduler_for_handoff() {
  local scheduler_container_id status
  scheduler_container_id="$(compose_service_container_id trading-scheduler 2>/dev/null || true)"
  [[ -n "$scheduler_container_id" ]] || {
    echo "Transactional handoff could not resolve the trading scheduler container." >&2
    return 1
  }
  docker stop --time 30 "$scheduler_container_id" >/dev/null || return 1
  status="$(docker inspect --format '{{.State.Status}}' "$scheduler_container_id" 2>/dev/null || true)"
  [[ "$status" == "exited" ]] || {
    echo "Transactional handoff could not stop the trading scheduler." >&2
    return 1
  }
  echo "private_handoff_scheduler=stopped container=$scheduler_container_id"
}

recover_stopped_trading_api_for_private_handoff() {
  local trading_container_id="" attempt status health
  [[ "$source_handoff_allows_stopped_private_recovery" -eq 1 \
    && "$stage_only" -eq 1 \
    && -e "$durable_buy_brake_path" \
    && -e "$pause_path" ]] || return 1
  pause_owned_by_stage_only || return 1
  trading_container_id="$(compose_service_container_id trading-api 2>/dev/null || true)"
  [[ -n "$trading_container_id" ]] || return 1
  status="$(docker inspect --format '{{.State.Status}}' "$trading_container_id")"
  [[ "$status" == "exited" ]] || return 1
  docker start "$trading_container_id" >/dev/null || return 1
  for attempt in $(seq 1 60); do
    status="$(docker inspect --format '{{.State.Status}}' "$trading_container_id")"
    health="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$trading_container_id")"
    if [[ "$status" == "running" && "$health" == "healthy" ]]; then
      echo "private_handoff_recovery=old-trading-api-started container=$trading_container_id"
      handoff_recovered_stopped_api=1
      return 0
    fi
    [[ "$status" == "running" ]] || return 1
    sleep 2
  done
  docker stop --time 30 "$trading_container_id" >/dev/null 2>&1 || true
  return 1
}

quiesce_private_runtime_for_handoff() {
  local trading_container_id="$1"
  [[ -e "$durable_buy_brake_path" && -e "$pause_path" ]] || return 1
  capture_private_handoff_control_state "$trading_container_id" "$handoff_pre_control_path"
  python3 - "$handoff_pre_control_path" "$handoff_engine_state_path" <<'PY'
import json
import math
import os
import sys
import tempfile
from pathlib import Path


def strict_count(value, label):
    if isinstance(value, bool):
        raise SystemExit(f"{label} is malformed")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise SystemExit(f"{label} is malformed")
    if not math.isfinite(number) or number < 0 or not number.is_integer():
        raise SystemExit(f"{label} is malformed")
    return int(number)


state = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
if state.get("new_buys_paused") is not True:
    raise SystemExit("transactional handoff requires the API BUY pause")
engine_state = str(state.get("engine_state") or "").upper()
in_progress_states = {
    "INIT_DATA_LOADING", "ACCOUNT_SYNCING", "BUILDING_SNAPSHOT", "PRICE_WARMUP", "READY"
}
payload = {
    "was_active": state.get("is_engine_active") is True,
    "mode": str(state.get("mode") or "").lower(),
    "engine_state": engine_state,
    "cycle_in_flight": engine_state in in_progress_states,
    "baseline_last_cycle_at": str(state.get("last_cycle_at") or "").strip(),
    "positions": strict_count(state.get("live_positions_count"), "live positions count"),
    "pending_orders": strict_count(state.get("pending_orders_count"), "pending orders count"),
    "working_orders": strict_count(state.get("working_live_orders_count"), "working orders count"),
}
path = Path(sys.argv[2])
descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
temporary = Path(temporary_name)
try:
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=True, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
finally:
    temporary.unlink(missing_ok=True)
PY
  stop_current_autotrade_engine "$trading_container_id"
  docker exec -i "$trading_container_id" python - \
    "$(python3 -c 'import json,sys; print("1" if json.load(open(sys.argv[1], encoding="utf-8"))["cycle_in_flight"] else "0")' "$handoff_engine_state_path")" \
    "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["baseline_last_cycle_at"])' "$handoff_engine_state_path")" <<'PY'
from datetime import datetime
import json
import sys
import time
import urllib.request

cycle_in_flight = sys.argv[1] == "1"
baseline_raw = sys.argv[2].strip()
baseline_last_cycle_at = (
    datetime.fromisoformat(baseline_raw.replace("Z", "+00:00")) if baseline_raw else None
)
deadline = time.monotonic() + 180
while time.monotonic() < deadline:
    with urllib.request.urlopen(
        "http://127.0.0.1:8200/api/autotrade/control-state",
        timeout=min(90, max(1, deadline - time.monotonic())),
    ) as response:
        envelope = json.loads(response.read().decode("utf-8"))
    state = envelope.get("data", envelope) if isinstance(envelope, dict) else {}
    if state.get("new_buys_paused") is not True:
        raise SystemExit("transactional handoff lost the API BUY pause while quiescing")
    stopped = (
        state.get("is_engine_active") is False
        and str(state.get("engine_state") or "").upper() == "STOPPED"
        and state.get("cycle_stalled") is not True
    )
    drained = not cycle_in_flight
    if cycle_in_flight:
        raw_last_cycle = str(state.get("last_cycle_at") or "").strip()
        if raw_last_cycle:
            last_cycle_at = datetime.fromisoformat(raw_last_cycle.replace("Z", "+00:00"))
            drained = (
                (baseline_last_cycle_at is None or last_cycle_at > baseline_last_cycle_at)
                and str(state.get("last_cycle_status") or "").upper() in {"STOPPED", "OK"}
            )
    if stopped and drained:
        print(json.dumps({"engine_state": "STOPPED", "cycle_drained": True}))
        raise SystemExit(0)
    time.sleep(2)
raise SystemExit("transactional handoff did not reach STOPPED with a terminal cycle receipt")
PY
  capture_private_handoff_control_state "$trading_container_id" "$handoff_pre_control_path"
}

prepare_private_handoff_order_store_access() {
  local order_store_path="$PROJECT_ROOT/cache/orders.json"
  [[ -e "$order_store_path" || -L "$order_store_path" ]] || return 0
  local expected_owner="$(id -u):$(id -g)"
  local -a order_store_runner=(python3)
  if [[ "$(stat -c '%u:%g' -- "$order_store_path")" != "$expected_owner" ]]; then
    order_store_runner=(sudo -n python3)
  fi
  "${order_store_runner[@]}" - "$PROJECT_ROOT" "$order_store_path" "$(id -u)" "$(id -g)" <<'PY'
import os
import stat
import sys

project_root, raw_path, raw_uid, raw_gid = sys.argv[1:]
root = os.path.realpath(project_root)
path = os.path.abspath(raw_path)
if os.path.commonpath([root, path]) != root or path == root:
    raise SystemExit("order-store access path escaped the project root")
observed = os.lstat(path)
if not stat.S_ISREG(observed.st_mode) or stat.S_ISLNK(observed.st_mode):
    raise SystemExit("order-store access target is not a regular file")
target_uid = int(raw_uid)
target_gid = int(raw_gid)
if observed.st_uid not in {0, target_uid}:
    raise SystemExit("order-store access target has an unexpected owner")
flags = os.O_RDWR
if hasattr(os, "O_NOFOLLOW"):
    flags |= os.O_NOFOLLOW
descriptor = os.open(path, flags)
try:
    current = os.fstat(descriptor)
    if (
        current.st_dev != observed.st_dev
        or current.st_ino != observed.st_ino
        or not stat.S_ISREG(current.st_mode)
    ):
        raise SystemExit("order-store access target changed during validation")
    if (current.st_uid, current.st_gid) != (target_uid, target_gid):
        os.fchown(descriptor, target_uid, target_gid)
    if stat.S_IMODE(current.st_mode) != 0o600:
        os.fchmod(descriptor, 0o600)
finally:
    os.close(descriptor)
PY
  [[ -f "$order_store_path" && ! -L "$order_store_path" \
    && -r "$order_store_path" && -w "$order_store_path" ]]
}

reconcile_private_handoff_order_store() {
  local report_path="$1"
  prepare_private_handoff_order_store_access
  python3 - "$report_path" "$PROJECT_ROOT/cache/orders.json" <<'PY'
import json
import sys
from pathlib import Path

from domains.execution.order_store_infra import OrderStore

report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
checks = {
    str(row.get("name") or ""): row
    for row in report.get("endpoint_checks", [])
    if isinstance(row, dict)
}
prepare_check = checks.get("account_prepare") or {}
prepare = prepare_check.get("data") if isinstance(prepare_check.get("data"), dict) else {}
history = prepare.get("order_history")
if prepare_check.get("ok") is not True or not isinstance(history, list):
    raise SystemExit("order-store reconcile requires fresh account_prepare order history")
OrderStore(sys.argv[2]).apply_order_history(history)
print(f"private_handoff_order_history_applied={len(history)}")
PY
}

capture_private_handoff_receipt() {
  local phase="$1" report_path="$2" control_path="$3" output_path="$4"
  [[ -e "$durable_buy_brake_path" && -e "$pause_path" ]] || return 1
  prepare_private_handoff_order_store_access
  python3 - "$phase" "$report_path" "$control_path" "$PROJECT_ROOT/cache/orders.json" \
    "$PROJECT_ROOT/cache/rest_live_orders.sqlite3" \
    "$PROJECT_ROOT/kiwoom.rest.execution.env" "$output_path" <<'PY'
import hashlib
import json
import math
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from domains.execution.order_store_infra import OrderStore

phase, report_name, control_name, orders_name, journal_name, env_name, output_name = sys.argv[1:]
if phase not in {"pre", "post", "rollback", "recovery-before", "recovery-after"}:
    raise SystemExit("unknown private receipt phase")
KST = timezone(timedelta(hours=9))
session_date = datetime.now(KST).date().isoformat()


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def strict_count(value, label):
    if isinstance(value, bool):
        raise SystemExit(f"{label} is malformed")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise SystemExit(f"{label} is malformed")
    if not math.isfinite(number) or number < 0 or not number.is_integer():
        raise SystemExit(f"{label} is malformed")
    return int(number)


def canonical_order_no(value):
    text = str(value or "").strip()
    if not text or not text.isdigit() or int(text) <= 0:
        return ""
    return str(int(text))


def optional_order_no(value):
    text = str(value or "").strip()
    if not text:
        return ""
    # Kiwoom uses an all-zero original order number for an ordinary order that
    # has no parent/cancel/replace relationship.  It is absence, not a malformed
    # broker identity.
    if text.isdigit() and int(text) == 0:
        return ""
    normalized = canonical_order_no(text)
    if not normalized:
        raise SystemExit("original broker order number is malformed")
    return normalized


def row_date(row):
    for key in ("ts", "created_at", "submitted_at", "updated_at"):
        raw = str(row.get(key) or "").strip()
        if len(raw) >= 10:
            return raw[:10]
    return ""


def normalize_code(value):
    text = str(value or "").strip().upper()
    if text.startswith("A"):
        text = text[1:]
    return text[-6:] if len(text) >= 6 else text


def normalize_side(value):
    text = str(value or "").strip().upper()
    if "BUY" in text or "매수" in text:
        return "BUY"
    if "SELL" in text or "매도" in text:
        return "SELL"
    return text


report = load_json(report_name)
checks = {
    str(row.get("name") or ""): row
    for row in report.get("endpoint_checks", [])
    if isinstance(row, dict)
}
auth_check = checks.get("account_auth_status") or {}
prepare_check = checks.get("account_prepare") or {}
auth = auth_check.get("data") if isinstance(auth_check.get("data"), dict) else {}
prepare = prepare_check.get("data") if isinstance(prepare_check.get("data"), dict) else {}
state = load_json(control_name)
if auth_check.get("ok") is not True or prepare_check.get("ok") is not True:
    raise SystemExit("handoff receipt requires fresh account_prepare and account auth")
if not (
    prepare.get("prepare_completed") is True
    and prepare.get("account_queries_complete") is True
    and prepare.get("financial_snapshot_ready") is True
    and prepare.get("connected") is True
    and str(prepare.get("server_mode") or "").lower() == "real"
    and str(prepare.get("auth_status") or "").lower() == "ready"
    and auth.get("financial_snapshot_ready") is True
):
    raise SystemExit("handoff receipt requires complete account preparation")
if not (
    auth.get("connected") is True
    and str(auth.get("server_mode") or "").lower() == "real"
    and str(auth.get("auth_status") or "").lower() == "ready"
):
    raise SystemExit("handoff receipt requires a ready real account session")
if not str(auth.get("resolved_account_no") or "").strip():
    raise SystemExit("handoff receipt is missing the resolved account identity")
if not (
    state.get("is_engine_active") is False
    and (
        str(state.get("engine_state") or "").upper() == "STOPPED"
        or (
            phase == "recovery-before"
            and str(state.get("engine_state") or "").upper() == "ERROR"
        )
    )
    and state.get("cycle_stalled") is not True
    and state.get("new_buys_paused") is True
):
    raise SystemExit("handoff receipt requires a quiesced engine behind the API BUY pause")

configured_account = ""
for raw_line in Path(env_name).read_text(encoding="utf-8").splitlines():
    key, separator, value = raw_line.partition("=")
    if separator and key.strip() == "KIWOOM_REST_TRADING_ACCOUNT_NO":
        configured_account = value.strip().strip('"').strip("'")
        break
if not configured_account:
    raise SystemExit("handoff receipt is missing the configured account identity")
resolved_account = str(auth.get("resolved_account_no") or "").strip()
prepared_account = str(prepare.get("resolved_account_no") or "").strip()
prepared_digits = "".join(character for character in prepared_account if character.isdigit())
if not (
    prepared_account == configured_account
    or ("*" in prepared_account and prepared_digits and configured_account.endswith(prepared_digits))
):
    raise SystemExit("prepared account differs from the configured account identity")
resolved_digits = "".join(character for character in resolved_account if character.isdigit())
if resolved_account.isdigit() and resolved_account != configured_account:
    raise SystemExit("resolved account differs from the configured account identity")
if "*" in resolved_account and (
    not resolved_digits or not configured_account.endswith(resolved_digits)
):
    raise SystemExit("masked resolved account differs from the configured account identity")
if not resolved_account.isdigit() and "*" not in resolved_account:
    raise SystemExit("resolved account identity is malformed")
account_fingerprint = hashlib.sha256(configured_account.encode("utf-8")).hexdigest()

broker_rows = prepare.get("open_orders")
order_history = prepare.get("order_history")
holdings_rows = prepare.get("holdings")
if not isinstance(broker_rows, list):
    raise SystemExit("fresh account_prepare broker open-order snapshot is missing")
if not isinstance(order_history, list):
    raise SystemExit("fresh account_prepare broker order history is missing")
if not isinstance(holdings_rows, list):
    raise SystemExit("fresh account_prepare holdings snapshot is missing")

# The broker history is current-session terminal evidence. Apply it with the
# canonical OrderStore transition rules before inspecting local pending rows so
# a filled order cannot survive the handoff only because its old cache row was
# still SUBMITTED/fill_pending.
# Recovery account_prepare already reconciles in the API owner process. Its
# receipt is read-only: never introduce a second OrderStore writer while that
# API remains running. Ordinary handoff keeps its existing transition path.
if phase not in {"recovery-before", "recovery-after"}:
    order_store = OrderStore(orders_name)
    order_store.apply_order_history(order_history)
orders_payload = load_json(orders_name) if Path(orders_name).is_file() else {"orders": []}
rows = orders_payload.get("orders")
if not isinstance(rows, list):
    raise SystemExit("local order store is malformed")
working_statuses = {"SUBMITTED", "PARTIAL", "ACCEPTED"}
ambiguous_statuses = {"RESERVED", "SUBMITTING", "RECONCILIATION_REQUIRED"}
working = []
for row in rows:
    if not isinstance(row, dict):
        raise SystemExit("local order row is malformed")
    if str(row.get("broker_mode") or row.get("mode") or "").lower() != "real":
        continue
    status = str(row.get("normalized_status") or row.get("status") or "").upper()
    if status in ambiguous_statuses:
        raise SystemExit(f"ambiguous local pending order blocks handoff: {status}")
    if status not in working_statuses and row.get("fill_pending") is not True:
        continue
    if row_date(row) != session_date:
        raise SystemExit("working order is not from the current KST session")
    metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    order_no = canonical_order_no(
        row.get("order_no")
        or row.get("broker_order_no")
        or row.get("order_id")
        or metadata.get("order_id")
    )
    if not order_no:
        raise SystemExit("working order is missing an exact broker order number")
    remaining = strict_count(row.get("remaining_qty"), "working order remaining quantity")
    if remaining <= 0:
        raise SystemExit("working order has malformed remaining quantity")
    code = normalize_code(row.get("code"))
    side = normalize_side(row.get("action") or row.get("side"))
    if len(code) != 6 or not code.isdigit() or side not in {"BUY", "SELL"}:
        raise SystemExit("working order identity is incomplete")
    order_qty = strict_count(row.get("order_qty", row.get("qty")), "working order quantity")
    if order_qty <= 0 or remaining > order_qty:
        raise SystemExit("working order quantity is malformed")
    submitted_price = strict_count(
        row.get("submitted_price", row.get("order_price", row.get("price"))),
        "working order submitted price",
    )
    order_type = "MARKET" if submitted_price == 0 else "LIMIT"
    working.append(
        {
            "order_no": order_no,
            "original_order_no": optional_order_no(row.get("original_order_no")),
            "code": code,
            "side": side,
            "order_qty": order_qty,
            "remaining_qty": remaining,
            "submitted_price": submitted_price,
            "order_type": order_type,
        }
    )
working.sort(key=lambda row: (row["order_no"], row["code"], row["side"]))
if len({row["order_no"] for row in working}) != len(working):
    raise SystemExit("working broker order number is reused in the current session")

broker_working = []
for row in broker_rows:
    if not isinstance(row, dict):
        raise SystemExit("broker open-order row is malformed")
    raw_remaining = next(
        (
            row.get(key)
            for key in ("remaining_qty", "unfilled_qty", "qty_remaining")
            if row.get(key) is not None and str(row.get(key)).strip()
        ),
        None,
    )
    remaining = strict_count(raw_remaining, "broker working order remaining quantity")
    if remaining == 0:
        continue
    order_no = canonical_order_no(row.get("order_no") or row.get("broker_order_no"))
    if not order_no:
        raise SystemExit("broker working order is missing an exact order number")
    code = normalize_code(row.get("code"))
    side = normalize_side(row.get("action") or row.get("side"))
    if len(code) != 6 or not code.isdigit() or side not in {"BUY", "SELL"}:
        raise SystemExit("broker working order identity is incomplete")
    order_qty = strict_count(row.get("order_qty"), "broker working order quantity")
    if order_qty <= 0 or remaining > order_qty:
        raise SystemExit("broker working order quantity is malformed")
    submitted_price = strict_count(
        row.get("submitted_price", row.get("order_price", row.get("price"))),
        "broker working order submitted price",
    )
    order_type = "MARKET" if submitted_price == 0 else "LIMIT"
    broker_working.append(
        {
            "order_no": order_no,
            "original_order_no": optional_order_no(
                row.get("original_order_no") or row.get("orig_order_no")
            ),
            "code": code,
            "side": side,
            "order_qty": order_qty,
            "remaining_qty": remaining,
            "submitted_price": submitted_price,
            "order_type": order_type,
        }
    )
broker_working.sort(key=lambda row: (row["order_no"], row["code"], row["side"]))
if broker_working != working:
    raise SystemExit("broker working orders differ from exact local pending identities")

journal_path = Path(journal_name)
if not journal_path.is_file():
    raise SystemExit("REST order journal is missing")
connection = sqlite3.connect(f"{journal_path.resolve().as_uri()}?mode=ro", uri=True, timeout=30)
connection.row_factory = sqlite3.Row
try:
    reserved = connection.execute(
        "SELECT idempotency_key FROM rest_pilot_order_intents WHERE status = 'RESERVED' LIMIT 1"
    ).fetchone()
    if reserved is not None:
        raise SystemExit("unresolved REST order reservation blocks handoff")
    submitted_rows = connection.execute(
        """
        SELECT broker_order_no, code, side, created_at
        FROM rest_pilot_order_intents
        WHERE status = 'SUBMITTED' AND side IN ('buy', 'sell')
        """
    ).fetchall()
    journal_count, journal_updated_at = connection.execute(
        "SELECT COUNT(*), COALESCE(MAX(updated_at), '') FROM rest_pilot_order_intents"
    ).fetchone()
finally:
    connection.close()
submitted = {}
for row in submitted_rows:
    if str(row["created_at"] or "")[:10] != session_date:
        continue
    order_no = canonical_order_no(row["broker_order_no"])
    identity = (
        normalize_code(row["code"]),
        normalize_side(row["side"]),
    )
    if not order_no or identity[1] not in {"BUY", "SELL"}:
        raise SystemExit("submitted REST order identity is malformed")
    if order_no in submitted and submitted[order_no] != identity:
        raise SystemExit("broker order number is reused by conflicting journal identities")
    submitted[order_no] = identity
for row in working:
    if submitted.get(row["order_no"]) != (
        row["code"],
        row["side"],
    ):
        raise SystemExit("working order has no exact current-session REST journal identity")

working_count = strict_count(
    state.get("working_live_orders_count"), "broker-synced working-order count"
)
# A stopped engine can retain the summary from the cycle immediately before
# OrderStore.apply_order_history. Validate that cached value's shape, but use
# the freshly reloaded owner-only order store above as the pending authority.
strict_count(state.get("pending_orders_count"), "cached local pending-order count")
if working_count != len(broker_working):
    raise SystemExit("working-order count disagrees with broker-synced state")
holdings = []
for row in holdings_rows:
    if not isinstance(row, dict):
        raise SystemExit("broker holding row is malformed")
    code = normalize_code(row.get("code"))
    qty = strict_count(row.get("qty"), "broker holding quantity")
    sellable_qty = strict_count(row.get("sellable_qty"), "broker holding sellable quantity")
    if len(code) != 6 or not code.isdigit() or qty <= 0 or sellable_qty > qty:
        raise SystemExit("broker holding identity is malformed")
    holdings.append({"code": code, "qty": qty, "sellable_qty": sellable_qty})
holdings.sort(key=lambda row: row["code"])
if len({row["code"] for row in holdings}) != len(holdings):
    raise SystemExit("broker holdings contain duplicate code identities")
holdings_count = strict_count(state.get("live_positions_count"), "live holdings count")
if holdings_count != len(holdings):
    raise SystemExit("live holding count disagrees with account_prepare holdings")
receipt = {
    "schema": "kstock.private-handoff.v1",
    "phase": phase,
    "engine_state": str(state.get("engine_state") or "").upper(),
    "observed_at": datetime.now(KST).isoformat(),
    "session_date": session_date,
    "account_fingerprint": account_fingerprint,
    "holdings_count": holdings_count,
    "holdings": holdings,
    "working_orders": broker_working,
    "local_pending": working,
    "journal_count": int(journal_count),
    "journal_updated_at": str(journal_updated_at or ""),
}
output = Path(output_name)
descriptor, temporary_name = tempfile.mkstemp(prefix=f".{output.name}.", dir=output.parent)
temporary = Path(temporary_name)
try:
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(receipt, handle, ensure_ascii=True, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, output)
finally:
    temporary.unlink(missing_ok=True)
PY
}

compare_private_handoff_receipts() {
  local before_path="${1:-$handoff_pre_receipt_path}"
  local after_path="${2:-$handoff_post_receipt_path}"
  python3 - "$before_path" "$after_path" <<'PY'
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


def compare_handoff_identity(before, after):
    """Session rollover is observation metadata only for exact, idle finances."""
    fields = ("account_fingerprint", "holdings_count", "holdings", "working_orders",
              "local_pending", "journal_count", "journal_updated_at")
    for field in fields:
        if (field not in before or field not in after or before[field] is None
                or type(before[field]) is not type(after[field]) or before[field] != after[field]):
            raise ValueError(f"private handoff receipt mismatch: {field}")
    for receipt in (before, after):
        if (receipt.get("schema") != "kstock.private-handoff.v1"
                or not isinstance(receipt["account_fingerprint"], str)
                or len(receipt["account_fingerprint"]) != 64
                or any(char not in "0123456789abcdef" for char in receipt["account_fingerprint"])
                or any(type(receipt[field]) is not int or receipt[field] < 0
                       for field in ("holdings_count", "journal_count"))
                or any(not isinstance(receipt[field], list) for field in ("holdings", "working_orders", "local_pending"))
                or receipt["holdings_count"] != len(receipt["holdings"])
                or not isinstance(receipt["journal_updated_at"], str)
                or (receipt["journal_count"] > 0 and not receipt["journal_updated_at"])):
            raise ValueError("private handoff receipt has missing or malformed financial identity")
        for holding in receipt["holdings"]:
            if (not isinstance(holding, dict) or not isinstance(holding.get("code"), str)
                    or len(holding["code"]) != 6 or not holding["code"].isdigit()
                    or any(type(holding.get(field)) is not int for field in ("qty", "sellable_qty"))
                    or not 0 <= holding["sellable_qty"] <= holding["qty"] or holding["qty"] <= 0):
                raise ValueError("private handoff receipt has malformed holding identity")
    dates, observed = [], []
    for receipt in (before, after):
        try:
            session = date.fromisoformat(receipt["session_date"])
            stamp = datetime.fromisoformat(receipt["observed_at"].replace("Z", "+00:00"))
            if (receipt["session_date"] != session.isoformat() or stamp.tzinfo is None
                    or stamp.astimezone(timezone(timedelta(hours=9))).date() != session):
                raise ValueError("session is not bound to its aware KST observation")
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise ValueError("private handoff receipt has malformed session_date/observed_at") from exc
        dates.append(session)
        observed.append(stamp)
    if dates[1] < dates[0] or observed[1] < observed[0]:
        raise ValueError("private handoff receipt session/observation moved backward")
    if dates[0] != dates[1] and any(receipt[field] for receipt in (before, after)
                                  for field in ("working_orders", "local_pending")):
        raise ValueError("private handoff receipt cross-session pending orders")


if __name__ == "__main__":
    before = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    after = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    try:
        compare_handoff_identity(before, after)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    print("private_handoff_receipts=matched")
PY
}

private_handoff_requires_monitoring() {
  python3 - "$handoff_engine_state_path" "$handoff_post_receipt_path" <<'PY'
import json
import sys
from pathlib import Path

engine = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
receipt_path = Path(sys.argv[2])
receipt = json.loads(receipt_path.read_text(encoding="utf-8")) if receipt_path.is_file() else {}
required = bool(
    engine.get("was_active") is True
    or int(engine.get("positions") or 0) > 0
    or int(engine.get("working_orders") or 0) > 0
    or int(engine.get("pending_orders") or 0) > 0
    or int(receipt.get("holdings_count") or 0) > 0
    or len(receipt.get("working_orders") or []) > 0
)
print("required" if required else "not_required")
PY
}

restore_guarded_monitoring_after_handoff_failure() {
  local scheduler_id="" scheduler_was_running=0 release_result start_status=0 requirement=""
  requirement="$(private_handoff_requires_monitoring)" || return 1
  [[ "$requirement" == "required" ]] || {
    [[ "$requirement" == "not_required" ]] || return 1
    return 0
  }
  [[ -e "$durable_buy_brake_path" ]] || return 1
  scheduler_id="$(docker compose ps -q trading-scheduler)"
  if [[ -n "$scheduler_id" \
    && "$(docker inspect --format '{{.State.Running}}' "$scheduler_id")" == "true" ]]; then
    docker stop --time 30 "$scheduler_id" >/dev/null || return 1
    scheduler_was_running=1
  fi
  release_result="$(release_transient_deploy_pause)"
  if [[ "$release_result" != "scheduler_pause=deploy-released" ]]; then
    [[ "$scheduler_was_running" -eq 0 ]] || docker start "$scheduler_id" >/dev/null || true
    return 1
  fi
  if ! ensure_guarded_position_monitoring; then
    start_status=1
  fi
  claim_transient_deploy_pause || start_status=1
  transient_pause_owned_by_deploy || start_status=1
  if [[ "$scheduler_was_running" -eq 1 ]]; then
    docker start "$scheduler_id" >/dev/null || start_status=1
  fi
  return "$start_status"
}

verify_current_guarded_engine_for_release() {
  local trading_container_id="$1"
  [[ -e "$pause_path" \
    && -e "$stage_only_pause_marker_path" \
    && -e "$durable_buy_brake_path" ]] || return 1
  docker exec -i "$trading_container_id" python - <<'PY'
import json
import urllib.request

with urllib.request.urlopen(
    "http://127.0.0.1:8200/api/autotrade/control-state", timeout=15
) as response:
    envelope = json.loads(response.read().decode("utf-8"))
state = envelope.get("data", envelope) if isinstance(envelope, dict) else {}
safe = bool(
    state.get("is_engine_active") is True
    and str(state.get("mode") or "").lower() == "real"
    and state.get("new_buys_paused") is True
    and str(state.get("last_cycle_status") or "").upper() == "OK"
    and state.get("cycle_stalled") is not True
)
if not safe:
    raise SystemExit("audited guarded engine is not safe for atomic release")
print(json.dumps({"ok": True, "engine_state": state.get("engine_state")}))
PY
}

verify_activation_release_ready() {
  local trading_container_id="$1"
  [[ -e "$activation_guard_path" \
    && -e "$pause_path" \
    && -e "$stage_only_pause_marker_path" \
    && ! -e "$durable_buy_brake_path" ]] || return 1
  activation_receipt_matches_current release_ready \
    "$activation_trading_container_id" "$activation_scheduler_container_id" \
    || return 1
  docker exec -i "$trading_container_id" python - <<'PY'
import json
import urllib.request


def read(path):
    with urllib.request.urlopen(
        "http://127.0.0.1:8200" + path,
        timeout=15,
    ) as response:
        envelope = json.loads(response.read().decode("utf-8"))
    return envelope.get("data", envelope) if isinstance(envelope, dict) else {}


state = read("/api/autotrade/control-state")
gateway = read("/api/gateway/status")
if state.get("is_engine_active") is not True or str(state.get("mode") or "").lower() != "real":
    raise SystemExit("release-ready activation requires the audited real engine")
if state.get("new_buys_paused") is not True:
    raise SystemExit("release-ready activation requires the API BUY pause")
if gateway.get("durable_buy_brake_engaged") is not False:
    raise SystemExit("release-ready activation did not release the durable brake")
PY
}

start_current_real_engine_while_api_paused() {
  local trading_container_id="$1"
  [[ -e "$activation_guard_path" \
    && ! -e "$pause_path" \
    && ! -e "$stage_only_pause_marker_path" ]] || return 1
  docker exec -i "$trading_container_id" python - <<'PY'
import json
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


def request(path, body=None):
    call = urllib.request.Request(
        "http://127.0.0.1:8200" + path,
        data=(json.dumps(body).encode("utf-8") if body is not None else None),
        headers={"Content-Type": "application/json"},
        method="POST" if body is not None else "GET",
    )
    timeout = 60 if path == "/api/autotrade/start" else 15
    with urllib.request.urlopen(call, timeout=timeout) as response:
        envelope = json.loads(response.read().decode("utf-8"))
    return envelope.get("data", envelope) if isinstance(envelope, dict) else {}


control = request("/api/autotrade/control-state")
state = json.loads(Path("/app/cache/autotrade_state.json").read_text(encoding="utf-8-sig"))
if control.get("new_buys_paused") is not True:
    raise SystemExit("refusing guarded engine start without the API BUY pause")
policy = state.get("premarket_parameter_policy")
today = datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()
if not isinstance(policy, dict) or str(policy.get("session_date") or "") != today:
    raise SystemExit("refusing guarded engine start without a current-session policy")
if str(state.get("premarket_parameter_policy_status") or "") not in {
    "ready",
    "fallback_ready",
}:
    raise SystemExit("refusing guarded engine start without a ready policy")
if policy.get("live_applied") is not True or policy.get("orders_ready") is not True:
    raise SystemExit("refusing guarded engine start without applied policy readiness")
consumer = state.get("runtime_parameter_consumer_application")
if not isinstance(consumer, dict) or consumer.get("applied") is not True:
    raise SystemExit("refusing guarded engine start without current runtime consumers")
if control.get("is_engine_active") is not True:
    try:
        request("/api/autotrade/start", {"mode": "real", "confirm_live": True})
    except TimeoutError:
        # The start mutation can finish after its legacy full-state response
        # exceeds the client timeout. Confirm the lightweight receipt below.
        pass
deadline = time.monotonic() + 180
while time.monotonic() < deadline:
    control = request("/api/autotrade/control-state")
    if control.get("is_engine_active") is True and str(
        control.get("mode") or ""
    ).lower() == "real":
        if control.get("new_buys_paused") is not True:
            raise SystemExit("engine start unexpectedly released the API BUY pause")
        print(json.dumps({"ok": True, "engine_state": control.get("engine_state")}))
        raise SystemExit(0)
    time.sleep(2)
raise SystemExit("guarded real engine did not become active within 180 seconds")
PY
}

start_staged_current_real_engine_while_api_paused() {
  local trading_container_id="$1" start_status=0 reclaim_status=0 release_result
  if ! pause_owned_by_stage_only; then
    echo "refusing final guarded start without a stage-owned scheduler pause" >&2
    return 1
  fi
  release_result="$(release_stage_owned_pause)"
  if [[ "$release_result" != "scheduler_pause=stage-only-released" ]]; then
    echo "$release_result" >&2
    return 1
  fi
  if start_current_real_engine_while_api_paused "$trading_container_id"; then
    start_status=0
  else
    start_status=$?
  fi
  if ! claim_stage_only_pause || ! pause_owned_by_stage_only; then
    reclaim_status=1
  fi
  if [[ "$reclaim_status" -ne 0 ]]; then
    engage_file_brake "$pause_path"
    echo "failed to restore the stage-owned scheduler pause after final guarded start" >&2
    return 1
  fi
  return "$start_status"
}

private_container_ids_unchanged() {
  local expected_trading_id="$1" expected_scheduler_id="$2"
  local current_trading_id current_scheduler_id
  read -r current_trading_id current_scheduler_id < <(current_private_container_ids) || return 1
  [[ "$current_trading_id" == "$expected_trading_id" \
    && "$current_scheduler_id" == "$expected_scheduler_id" ]] \
    && staged_runtime_source_identity_matches
}

staged_runtime_source_identity_matches() {
  local service container container_source_commit embedded_source_commit
  for service in trading-api trading-scheduler public-api morning-pipeline; do
    container="$(docker compose ps -q "$service" 2>/dev/null || true)"
    [[ -n "$container" ]] || return 1
    container_source_commit="$(docker inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$container")"
    embedded_source_commit="$(docker exec -i "$container" sh -c "tr -d '[:space:]' < /opt/kstock/source-commit")"
    [[ "$container_source_commit" == "$deployed_commit" \
      && "$embedded_source_commit" == "$deployed_commit" ]] || return 1
  done
}

verify_current_private_identity() {
  local trading_id="${1:-}" scheduler_id="${2:-}"
  local service container health expected_container
  if [[ -z "$trading_id" || -z "$scheduler_id" ]]; then
    read -r trading_id scheduler_id < <(current_private_container_ids) || return 1
  fi
  for service in trading-api trading-scheduler; do
    if [[ "$service" == "trading-api" ]]; then
      expected_container="$trading_id"
    else
      expected_container="$scheduler_id"
    fi
    container="$(docker compose ps -q "$service")"
    [[ -n "$container" && "$container" == "$expected_container" ]] || return 1
    health="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$expected_container")"
    [[ "$health" == "healthy" ]] || return 1
  done
  docker exec -i "$trading_id" python - "$deployed_commit" <<'PY'
import subprocess
import sys

expected_commit = sys.argv[1]
commit = subprocess.run(
    ["git", "rev-parse", "HEAD"], cwd="/app", capture_output=True,
    text=True, check=True, timeout=15,
).stdout.strip()
if commit != expected_commit:
    raise SystemExit("execution commit does not match activation receipt")
scope = [
    ".", ":(exclude)docs", ":(exclude).workbench", ":(exclude)tests",
    ":(exclude)public-web/public/data",
]
tracked = subprocess.run(
    ["git", "diff", "--quiet", "--", *scope],
    cwd="/app", capture_output=True, text=True, check=False, timeout=15,
)
staged = subprocess.run(
    ["git", "diff", "--cached", "--quiet", "HEAD", "--", *scope],
    cwd="/app", capture_output=True, text=True, check=False, timeout=15,
)
untracked = subprocess.run(
    ["git", "ls-files", "--others", "--exclude-standard", "--", *scope],
    cwd="/app", capture_output=True, text=True, check=False, timeout=15,
)
if tracked.returncode not in {0, 1} or staged.returncode not in {0, 1} or untracked.returncode != 0:
    raise SystemExit("unable to verify execution worktree")
if tracked.returncode == 1 or staged.returncode == 1 or untracked.stdout.strip():
    raise SystemExit("execution worktree is dirty")
PY
}

set_current_new_buys_pause() {
  local enabled="$1" reason="$2" trading_container_id="${3:-}"
  local source="${4:-aws_deploy_harness}"
  local -a exec_prefix=(docker compose exec -T trading-api)
  if [[ -n "$trading_container_id" ]]; then
    exec_prefix=(docker exec -i "$trading_container_id")
  fi
  "${exec_prefix[@]}" python -c '
import json,sys,urllib.error,urllib.request
from pathlib import Path
enabled=sys.argv[1].lower()=="true"
body=json.dumps({"enabled":enabled,"reason":sys.argv[2],"source":sys.argv[3]}).encode("utf-8")
request=urllib.request.Request("http://127.0.0.1:8200/api/autotrade/new-buys-pause",data=body,headers={"Content-Type":"application/json"},method="POST")
try:
    with urllib.request.urlopen(request,timeout=15) as response:
        envelope=json.loads(response.read().decode("utf-8"))
except (TimeoutError, urllib.error.URLError):
    if not enabled:
        raise
    persisted=json.loads(Path("/app/cache/autotrade_state.json").read_text(encoding="utf-8-sig"))
    if persisted.get("new_buys_paused") is not True:
        raise
    print(json.dumps({"ok":True,"new_buys_paused":True,"reason":persisted.get("new_buys_paused_reason"),"source":"persisted-fail-closed"}))
    raise SystemExit(0)
payload=envelope.get("data",envelope) if isinstance(envelope,dict) else {}
if bool(payload.get("new_buys_paused")) is not enabled:
    raise SystemExit("trading API did not confirm the requested new-buy pause state")
print(json.dumps({"ok":True,"new_buys_paused":enabled,"reason":payload.get("new_buys_paused_reason")}))
' "$enabled" "$reason" "$source"
}

capture_failed_scheduler_log() {
  # Rollback removes the failed container. Keep a bounded private log tail
  # first; diagnostic failure must never prevent the existing rollback.
  [[ -n "$backup_path" && -n "$activation_scheduler_container_id" ]] || return 0
  python3 - "$backup_path" "$activation_scheduler_container_id" <<'PY'
import os
import subprocess
import sys
from pathlib import Path

try:
    try:
        result = subprocess.run(
            ["docker", "logs", "--timestamps", "--since", "10m", "--tail", "80", sys.argv[2]],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=5, check=False,
        )
        output = result.stdout or b""
        outcome = "captured" if result.returncode == 0 else "reader_failed"
    except subprocess.TimeoutExpired as exc:
        output = exc.output or b""
        outcome = "reader_timeout"
    output = output[-262144:]
    path = Path(sys.argv[1]) / "failed-scheduler-tail.log"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(output)
    print(f"scheduler_failure_evidence={outcome} bytes={len(output)}")
except Exception as exc:
    print(f"scheduler_failure_evidence=unavailable error_type={type(exc).__name__}")
PY
}

current_scheduler_trading_data_gate() {
  python3 - "$PROJECT_ROOT/tmp/linux_trading_orchestrator.last.json" <<'PY'
import json
import os
import sys
import time
from datetime import datetime, time as clock_time
from pathlib import Path
from zoneinfo import ZoneInfo

path = Path(sys.argv[1])
deadline = time.monotonic() + 45
last_observation = {"read_status": "not_observed"}

def parse_clock(name, default):
    value = str(os.environ.get(name) or default).strip()
    hour, minute = value.split(":", 1)
    return clock_time(int(hour), int(minute))

start_clock = parse_clock("KIWOM_LINUX_AUTOTRADE_START_AT", "08:40")
end_clock = parse_clock("KIWOM_LINUX_AUTOTRADE_START_WINDOW_END", "15:45")
while time.monotonic() < deadline:
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    current_clock = now.timetz().replace(tzinfo=None)
    if now.weekday() >= 5 or current_clock < start_clock or current_clock > end_clock:
        print("outside_window")
        raise SystemExit(0)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        last = payload.get("last_autotrade")
        last = last if isinstance(last, dict) else {}
        data_ready = last.get("trading_data_ready")
        # Keep only the gate predicates, never the full private scheduler state.
        # Rollback replaces that state, so preserve the failed observation here.
        last_observation = {
            "read_status": "parsed",
            "scheduler_status": payload.get("status"),
            "heartbeat_at": payload.get("heartbeat_at"),
            "action": last.get("action"),
            "action_at": last.get("at"),
            "trading_data_ready": data_ready if isinstance(data_ready, bool) else None,
        }
        heartbeat = datetime.fromisoformat(str(payload.get("heartbeat_at") or ""))
        heartbeat_age = (now - heartbeat.astimezone(now.tzinfo)).total_seconds()
        last_observation["heartbeat_age_seconds"] = heartbeat_age
        if (
            payload.get("status") == "running"
            and 0 <= heartbeat_age <= 30
            and str(last.get("action") or "") in {"already_active", "started"}
            and isinstance(data_ready, bool)
        ):
            print("ready" if data_ready else "not_ready")
            raise SystemExit(0)
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        last_observation = {"read_status": "error", "error_type": type(exc).__name__}
    time.sleep(2)
print(json.dumps({"scheduler_readiness_failure": last_observation}), file=sys.stderr)
raise SystemExit("fresh scheduler trading-data readiness was not observed")
PY
}

verify_stage_only_runtime() {
  local require_inactive="${1:-1}"
  local expected_trading_id="${2:-}" expected_scheduler_id="${3:-}"
  local service container health submitted_after submitted_delta expected_container
  local container_source_commit embedded_source_commit verified_trading_id=""
  for service in trading-api trading-scheduler public-api morning-pipeline; do
    container="$(docker compose ps -q "$service")"
    [[ -n "$container" ]] || {
      echo "stage-only verification failed: $service container is missing" >&2
      return 1
    }
    expected_container=""
    if [[ "$service" == "trading-api" ]]; then
      expected_container="$expected_trading_id"
    elif [[ "$service" == "trading-scheduler" ]]; then
      expected_container="$expected_scheduler_id"
    fi
    if [[ -n "$expected_container" && "$container" != "$expected_container" ]]; then
      echo "stage-only verification failed: $service container identity changed" >&2
      return 1
    fi
    [[ "$service" != "trading-api" ]] || verified_trading_id="$container"
    container_source_commit="$(docker inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$container")"
    embedded_source_commit="$(docker exec -i "$container" sh -c "tr -d '[:space:]' < /opt/kstock/source-commit")"
    if [[ "$container_source_commit" != "$deployed_commit" \
        || "$embedded_source_commit" != "$deployed_commit" ]]; then
      echo "stage-only verification failed: $service source commit identity does not match $deployed_commit" >&2
      return 1
    fi
    health="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$container")"
    [[ "$health" == "healthy" ]] \
      || degraded_staged_trading_scheduler_is_safe \
        "$service" "$container" "$health" || {
      echo "stage-only verification failed: $service is $health" >&2
      return 1
    }
  done
  [[ -e "$pause_path" && -e "$durable_buy_brake_path" ]] || {
    echo "stage-only verification failed: file brakes are not both engaged" >&2
    return 1
  }
  submitted_after="$(submitted_order_count)"
  submitted_delta=$((submitted_after - stage_only_submitted_before))
  [[ "$submitted_delta" -eq 0 ]] || {
    echo "stage-only verification failed: $submitted_delta orders were submitted" >&2
    return 1
  }
  docker exec -i "$verified_trading_id" python - "$deployed_commit" "$require_inactive" <<'PY'
import json
import subprocess
import sys
import urllib.request


def read_json(url):
    # Cold-start state assembly can exceed 30 seconds while the rebuilt API
    # reconciles broker/account snapshots. Keep this bounded, but above the
    # observed 34-36 second startup latency so a healthy staged deploy is not
    # reported as failed.
    with urllib.request.urlopen(url, timeout=90) as response:
        envelope = json.loads(response.read().decode("utf-8"))
    return envelope.get("data", envelope) if isinstance(envelope, dict) else {}


expected_commit = sys.argv[1]
require_inactive = sys.argv[2] == "1"
state = read_json("http://127.0.0.1:8200/api/autotrade/control-state")
gateway = read_json("http://127.0.0.1:8200/api/gateway/status")
if require_inactive and state.get("is_engine_active") is not False:
    raise SystemExit("stage-only verification failed: engine inactivity was not confirmed")
if state.get("new_buys_paused") is not True:
    raise SystemExit("stage-only verification failed: API new-BUY pause is not engaged")
if gateway.get("durable_buy_brake_engaged") is not True:
    raise SystemExit("stage-only verification failed: durable BUY brake is not engaged")
commit = subprocess.run(
    ["git", "rev-parse", "HEAD"],
    cwd="/app",
    capture_output=True,
    text=True,
    check=True,
    timeout=15,
).stdout.strip()
if commit != expected_commit:
    raise SystemExit(f"stage-only verification failed: execution commit {commit} != {expected_commit}")
scope = [
    ".", ":(exclude)docs", ":(exclude).workbench", ":(exclude)tests",
    ":(exclude)public-web/public/data",
]
tracked = subprocess.run(
    ["git", "diff", "--quiet", "--", *scope],
    cwd="/app", capture_output=True, text=True, check=False, timeout=15,
)
staged = subprocess.run(
    ["git", "diff", "--cached", "--quiet", "HEAD", "--", *scope],
    cwd="/app", capture_output=True, text=True, check=False, timeout=15,
)
untracked = subprocess.run(
    ["git", "ls-files", "--others", "--exclude-standard", "--", *scope],
    cwd="/app", capture_output=True, text=True, check=False, timeout=15,
)
if tracked.returncode not in {0, 1} or staged.returncode not in {0, 1} or untracked.returncode != 0:
    raise SystemExit("stage-only verification failed: unable to verify execution worktree")
if tracked.returncode == 1 or staged.returncode == 1 or untracked.stdout.strip():
    raise SystemExit("stage-only verification failed: execution worktree is dirty")
print(json.dumps({
    "ok": True,
    "execution_commit": commit,
    "worktree_clean": True,
    "engine_active": bool(state.get("is_engine_active")),
    "new_buys_paused": True,
    "durable_buy_brake_engaged": True,
}))
PY
  if [[ "$require_inactive" -eq 1 ]]; then
    echo "orders_submitted=0 engine_active=false brakes=retained"
  else
    echo "orders_submitted=0 brakes=retained"
  fi
}

ensure_guarded_position_monitoring() {
  docker compose exec -T trading-api python - <<'PY'
import json
import time
import urllib.request
from datetime import datetime, time as clock_time, timezone
from zoneinfo import ZoneInfo


def read_json(url, body=None):
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8") if body is not None else None,
        headers={"Content-Type": "application/json"},
        method="POST" if body is not None else "GET",
    )
    with urllib.request.urlopen(
        request,
        # Starting the guarded held-position runtime includes broker/account
        # reconciliation. Keep the request bounded; the durable and API BUY
        # brakes remain engaged throughout.
        timeout=240 if body is not None else 60,
    ) as response:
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


state = read_json("http://127.0.0.1:8200/api/autotrade/control-state")
gateway = read_json("http://127.0.0.1:8200/api/gateway/status")
if gateway.get("durable_buy_brake_engaged") is not True:
    raise SystemExit("refusing engine start without the durable BUY brake")
if state.get("new_buys_paused") is not True:
    raise SystemExit("refusing engine start without the API new-buy pause")
observed_start_at = datetime.now(timezone.utc)
now_kst = observed_start_at.astimezone(ZoneInfo("Asia/Seoul"))
continuous_market = (
    now_kst.weekday() < 5
    and clock_time(9, 0) <= now_kst.time().replace(tzinfo=None) < clock_time(15, 40)
)
fresh_limit_seconds = 300 if continuous_market else 1800
last_cycle_raw = str(state.get("last_cycle_at") or "").replace("Z", "+00:00")
try:
    last_cycle_at = datetime.fromisoformat(last_cycle_raw)
    if last_cycle_at.tzinfo is None:
        last_cycle_at = last_cycle_at.replace(tzinfo=timezone.utc)
    last_cycle_age = (observed_start_at - last_cycle_at.astimezone(timezone.utc)).total_seconds()
except ValueError:
    last_cycle_age = -1
if (
    state.get("is_engine_active") is True
    and str(state.get("mode") or "").lower() == "real"
    and str(state.get("last_cycle_status") or "").upper() == "OK"
    and state.get("cycle_stalled") is not True
    and 0 <= last_cycle_age <= fresh_limit_seconds
):
    print(json.dumps({
        "ok": True,
        "action": "reused_fresh_guarded_cycle",
        "engine_state": state.get("engine_state"),
        "last_cycle_at": state.get("last_cycle_at"),
        "last_cycle_age_seconds": round(last_cycle_age, 3),
        "fresh_limit_seconds": fresh_limit_seconds,
        "positions": count_value(state.get("live_positions_count"), state.get("positions_open")),
        "pending_orders": count_value(state.get("pending_orders_count"), state.get("working_live_orders_count")),
    }))
    raise SystemExit(0)
action = "already_active_guarded"
stale_active_cycle = bool(
    state.get("is_engine_active") is True
    and (
        state.get("cycle_stalled") is True
        or (
            str(state.get("last_cycle_status") or "").upper() == "STARTING"
            and last_cycle_age > 300
        )
    )
)
if stale_active_cycle:
    read_json("http://127.0.0.1:8200/api/autotrade/stop", {})
    stop_deadline = time.monotonic() + 60
    while time.monotonic() < stop_deadline:
        state = read_json("http://127.0.0.1:8200/api/autotrade/control-state")
        if state.get("is_engine_active") is not True:
            break
        time.sleep(2)
    else:
        raise SystemExit("stale guarded engine did not stop through the API")
    action = "restarted_stale_guarded"
if state.get("is_engine_active") is not True:
    read_json(
        "http://127.0.0.1:8200/api/autotrade/start",
        {"mode": "real", "confirm_live": True},
    )
    if action != "restarted_stale_guarded":
        action = "started_guarded"
deadline = time.monotonic() + 420
while time.monotonic() < deadline:
    time.sleep(2)
    state = read_json("http://127.0.0.1:8200/api/autotrade/control-state")
    last_cycle_raw = str(state.get("last_cycle_at") or "").replace("Z", "+00:00")
    try:
        last_cycle_at = datetime.fromisoformat(last_cycle_raw)
        if last_cycle_at.tzinfo is None:
            last_cycle_at = last_cycle_at.replace(tzinfo=timezone.utc)
        cycle_is_current = last_cycle_at.astimezone(timezone.utc) >= observed_start_at
    except ValueError:
        cycle_is_current = False
    if (
        state.get("is_engine_active") is True
        and str(state.get("mode") or "").lower() == "real"
        and str(state.get("last_cycle_status") or "").upper() == "OK"
        and state.get("cycle_stalled") is not True
        and cycle_is_current
    ):
        print(json.dumps({
            "ok": True,
            "action": action,
            "engine_state": state.get("engine_state"),
            "last_cycle_at": state.get("last_cycle_at"),
            "positions": count_value(state.get("live_positions_count"), state.get("positions_open")),
            "pending_orders": count_value(state.get("pending_orders_count"), state.get("working_live_orders_count")),
        }))
        raise SystemExit(0)
raise SystemExit("guarded real engine did not complete a current position-monitoring cycle within 420 seconds")
PY
}

verify_fresh_collection_guard() {
  docker exec -i "$1" python - <<'PY'
import json
from datetime import datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from scripts.check_linux_pipeline_health import probe_private_runtime

now = datetime.now(timezone.utc)
scheduler = json.loads(Path('/app/tmp/linux_trading_orchestrator.last.json').read_text())
heartbeat = datetime.fromisoformat(str(scheduler.get('heartbeat_at') or '').replace('Z', '+00:00'))
if scheduler.get('status') != 'running' or not 0 <= (now - heartbeat).total_seconds() <= 180:
    raise SystemExit('fresh collection requires a live trading scheduler heartbeat')
runtime = probe_private_runtime('http://trading-api:8200')
gateway = runtime.get('gateway_status') or {}
control = runtime.get('control_state') or {}
if not (gateway.get('connected') is True and gateway.get('financial_snapshot_ready') is True
        and (gateway.get('account_resolved') is True or str(gateway.get('resolved_account_no') or '').strip())
        and not any(gateway.get(k) for k in ('last_gateway_error', 'last_error', 'error'))
        and gateway.get('durable_buy_brake_engaged') is True and control.get('new_buys_paused') is True
        and all(type(value) is int and value == 0 for value in
                (gateway.get('live_open_orders_count'), control.get('pending_orders_count'), control.get('working_live_orders_count')))):
    raise SystemExit('fresh collection requires authenticated fenced private state and zero pending orders')
if control.get('is_engine_active') is True:
    current = now.astimezone(ZoneInfo('Asia/Seoul'))
    continuous_market = current.weekday() < 5 and time(9, 0) <= current.time().replace(tzinfo=None) < time(15, 40)
    cycle = datetime.fromisoformat(str(control.get('last_cycle_at') or '').replace('Z', '+00:00'))
    if not (control.get('mode') == 'real' and control.get('last_cycle_status') == 'OK'
            and control.get('cycle_stalled') is False
            and 0 <= (now - cycle).total_seconds() <= (300 if continuous_market else 1800)):
        raise SystemExit('fresh collection requires a fresh successful real position-monitoring cycle')
elif not (control.get('is_engine_active') is False and control.get('engine_state') == 'STOPPED'
          and type(control.get('live_positions_count')) is int and control['live_positions_count'] == 0):
    raise SystemExit('fresh collection cannot leave held positions without guarded monitoring')
print(json.dumps({'ok': True, 'fresh_collection_private_guard': 'verified', 'engine_state': control.get('engine_state')}))
PY
}

wait_for_restarted_scheduler_heartbeat() {
  local not_before_epoch="$1"
  python3 - "$PROJECT_ROOT/tmp/linux_trading_orchestrator.last.json" "$not_before_epoch" <<'PY'
from datetime import datetime
import json
from pathlib import Path
import sys
import time

path = Path(sys.argv[1])
not_before = float(sys.argv[2]) - 2.0
deadline = time.monotonic() + 45
while time.monotonic() < deadline:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        heartbeat = datetime.fromisoformat(str(payload.get("heartbeat_at") or ""))
        if payload.get("status") == "running" and heartbeat.timestamp() >= not_before:
            print(f"scheduler_restart_heartbeat={heartbeat.isoformat()}")
            raise SystemExit(0)
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        pass
    time.sleep(1)
raise SystemExit("restarted trading scheduler did not publish a fresh heartbeat within 45 seconds")
PY
}

run_final_live_audit() {
  local attempt audit_status=1
  local -a audit_args=(audit)
  [[ "$LIVE_REQUIREMENT" == "--require-live-orders" ]] \
    && audit_args+=(--require-live-orders)
  for attempt in 1 2 3 4 5 6; do
    if KSTOCK_AUDIT_SCOPE="$runtime_audit_scope" \
        ./scripts/run_real_kstock_harness.sh "${audit_args[@]}" >>"$LOG_PATH" 2>&1; then
      [[ "$attempt" -eq 1 ]] \
        || echo "final_live_audit=recovered attempt=$attempt"
      return 0
    else
      audit_status=$?
    fi
    [[ "$attempt" -lt 6 ]] || return "$audit_status"
    echo "final_live_audit=retry attempt=$attempt"
    sleep 10
  done
  return "$audit_status"
}

start_staged_guarded_position_monitoring() {
  local stop_afterhours="${1:-0}"
  local start_status=0 reclaim_status=0 restart_status=0 release_result
  local scheduler_id="" scheduler_was_running=0 trading_id="" window_status=""
  local original_pause_token=""
  if ! pause_owned_by_stage_only; then
    echo "refusing guarded staged start without a stage-owned scheduler pause" >&2
    return 1
  fi
  original_pause_token="$(cat "$pause_path")" || return 1

  scheduler_id="$(docker compose ps -q trading-scheduler)"
  if [[ -n "$scheduler_id" \
    && "$(docker inspect --format '{{.State.Running}}' "$scheduler_id")" == "true" ]]; then
    docker stop --time 30 "$scheduler_id" >/dev/null || return 1
    scheduler_was_running=1
  fi

  # The pause file stops both scheduler-driven starts and the API start used
  # here. Release only the stage-owned pause for the guarded API call. The API
  # BUY pause and durable BUY brake remain engaged throughout this interval.
  release_result="$(release_stage_owned_pause)"
  if [[ "$release_result" != "scheduler_pause=stage-only-released" ]]; then
    echo "$release_result" >&2
    start_status=1
  elif ensure_guarded_position_monitoring; then
    start_status=0
  else
    start_status=$?
  fi
  if [[ "$start_status" -eq 0 && "$stop_afterhours" -eq 1 ]]; then
    if ! window_status="$(activation_scheduler_window_status)"; then
      start_status=1
    elif [[ "$window_status" == "closed" ]]; then
      trading_id="$(docker compose ps -q trading-api)"
      if [[ -z "$trading_id" ]] \
        || ! stop_current_autotrade_engine "$trading_id"; then
        start_status=1
      else
        echo "activation_afterhours_engine=STOPPED source=immediate-guarded-cycle-completion"
      fi
    fi
  fi
  # Keep the original handoff identity across this temporary guarded release.
  # A failed activation must remain recoverable by the existing owned-restage lane.
  if ! claim_stage_only_pause "$original_pause_token" || ! pause_owned_by_stage_only; then
    reclaim_status=1
  fi
  if [[ "$scheduler_was_running" -eq 1 ]]; then
    # Running precedes the first successful Docker healthcheck after restart.
    # Keep the existing container and BUY fences while waiting for that check;
    # the memory-pool readback below must still require actual healthy status.
    if ! docker compose up -d --no-build --no-recreate --no-deps \
        --wait --wait-timeout 120 trading-scheduler >/dev/null; then
      restart_status=1
    elif [[ "$(docker compose ps -q trading-scheduler)" != "$scheduler_id" ]]; then
      restart_status=1
    fi
  fi
  if [[ "$reclaim_status" -ne 0 ]]; then
    engage_file_brake "$pause_path"
    echo "failed to restore the stage-owned scheduler pause" >&2
    return 1
  fi
  if [[ "$restart_status" -ne 0 ]]; then
    echo "failed to restore the staged trading scheduler after guarded start" >&2
    return 1
  fi
  return "$start_status"
}

staged_runtime_has_live_work() {
  local trading_container_id="$1"
  docker exec -i "$trading_container_id" python - <<'PY'
import json
import urllib.request


with urllib.request.urlopen(
    "http://127.0.0.1:8200/api/autotrade/state", timeout=90
) as response:
    envelope = json.loads(response.read().decode("utf-8"))
state = envelope.get("data", envelope) if isinstance(envelope, dict) else {}


def count_value(*values):
    counts = []
    for value in values:
        try:
            counts.append(max(0, int(value or 0)))
        except (TypeError, ValueError):
            continue
    return max(counts or [0])


positions = count_value(state.get("live_positions_count"), state.get("positions_open"))
working_orders = count_value(
    state.get("live_open_orders_count"),
    state.get("working_live_orders_count"),
    state.get("pending_orders_count"),
)
print(json.dumps({"positions": positions, "working_orders": working_orders}))
raise SystemExit(0 if positions > 0 or working_orders > 0 else 1)
PY
}

retain_guarded_position_monitoring_after_gate_failure() {
  local gate="$1" trading_container_id="$2"
  [[ "$activate_staged" -eq 1 ]] || return 0
  if staged_runtime_has_live_work "$trading_container_id" \
      >>"$LOG_PATH" 2>&1 \
    && start_staged_guarded_position_monitoring >>"$LOG_PATH" 2>&1; then
    echo "guarded_position_monitoring=active buy_brakes=retained failed_gate=$gate" \
      >>"$LOG_PATH"
    return 0
  fi
  echo "guarded_position_monitoring=not_started failed_gate=$gate" >>"$LOG_PATH"
  return 0
}

capture_previous_private_runtime() {
  local trading_container scheduler_container old_commit rollback_source source_autocrlf
  local rollback_trading_image rollback_scheduler_image
  local public_container old_public_image_id rollback_public_image
  local morning_container old_morning_image_id rollback_morning_image
  trading_container="$(compose_service_container_id trading-api || true)"
  scheduler_container="$(compose_service_container_id trading-scheduler || true)"
  [[ -n "$trading_container" && -n "$scheduler_container" ]] || {
    echo "Private deploy refused: prior private containers are required for rollback." >&2
    return 1
  }
  umask 077
  if [[ -f "$pool_boot_guard_path" && ! -L "$pool_boot_guard_path" ]]; then
    install -m 600 "$pool_boot_guard_path" "$backup_path/memory-pool.conf"
  elif [[ ! -e "$pool_boot_guard_path" && ! -L "$pool_boot_guard_path" ]]; then
    : >"$backup_path/memory-pool.conf.absent"
  else
    echo "Private rollback capture refused: pool boot guard is not a regular file." >&2
    return 1
  fi
  docker inspect "$trading_container" >"$backup_path/trading-api.inspect.json"
  docker inspect "$scheduler_container" >"$backup_path/trading-scheduler.inspect.json"
  docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$trading_container" >"$backup_path/trading-api.container.env"
  docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$scheduler_container" >"$backup_path/trading-scheduler.container.env"
  old_trading_image_id="$(docker inspect --format '{{.Image}}' "$trading_container")"
  old_scheduler_image_id="$(docker inspect --format '{{.Image}}' "$scheduler_container")"
  old_commit="$(
    sed -n 's/^KIWOOM_REST_TRADING_COMMIT_HASH=//p' \
      "$backup_path/trading-api.container.env" | head -n 1
  )"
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
  if [[ "$stage_only" -eq 1 || "$SCOPE" == "all" ]]; then
    public_container="$(compose_service_container_id public-api || true)"
    morning_container="$(compose_service_container_id morning-pipeline || true)"
    [[ -n "$public_container" && -n "$morning_container" ]] || {
      echo "Private deploy refused: prior public runtime containers are required for rollback." >&2
      return 1
    }
    docker inspect "$public_container" >"$backup_path/public-api.inspect.json"
    docker inspect "$morning_container" >"$backup_path/morning-pipeline.inspect.json"
    old_public_image_id="$(docker inspect --format '{{.Image}}' "$public_container")"
    old_morning_image_id="$(docker inspect --format '{{.Image}}' "$morning_container")"
    [[ -n "$old_public_image_id" && -n "$old_morning_image_id" ]] || {
      echo "Private deploy refused: prior public runtime image identity is incomplete." >&2
      return 1
    }
    docker image inspect "$old_public_image_id" >/dev/null
    docker image inspect "$old_morning_image_id" >/dev/null
    rollback_public_image="kstock-rollback-public:${STAMP}"
    rollback_morning_image="kstock-rollback-morning:${STAMP}"
    docker image tag "$old_public_image_id" "$rollback_public_image"
    docker image tag "$old_morning_image_id" "$rollback_morning_image"
  fi
  rollback_source="$backup_path/rollback-source"
  source_autocrlf="$(git -C "$PROJECT_ROOT" config --get core.autocrlf || true)"
  git init --quiet "$rollback_source"
  if [[ -n "$source_autocrlf" ]]; then
    git -C "$rollback_source" config core.autocrlf "$source_autocrlf"
  fi
  git -C "$rollback_source" fetch --quiet --no-tags --depth=1 \
    "file://$PROJECT_ROOT" "$old_commit"
  git -C "$rollback_source" checkout --quiet --detach FETCH_HEAD
  [[ "$(git -C "$rollback_source" rev-parse HEAD)" == "$old_commit" ]]
  git -C "$rollback_source" diff --quiet
  git -C "$rollback_source" diff --cached --quiet
  git -C "$rollback_source" fsck --full --no-progress >/dev/null
  rollback_override_path="$backup_path/rollback.compose.yaml"
  # Explicit -f rollback must retain the resolved external public/memory
  # overlays. Resource limits below come from captured running containers,
  # including the temporary scheduler cap, rather than new/base defaults.
  docker compose config --format json >"$backup_path/rollback-base.compose.json"
  python3 scripts/kstock_memory_pool.py --seal-rollback "$backup_path"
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
  if [[ "$stage_only" -eq 1 || "$SCOPE" == "all" ]]; then
    cat >>"$rollback_override_path" <<EOF
  public-api:
    image: "$rollback_public_image"
    pull_policy: never
  morning-pipeline:
    image: "$rollback_morning_image"
    pull_policy: never
EOF
    printf '%s\n' "$old_public_image_id" >"$backup_path/public-api.image-id"
    printf '%s\n' "$old_morning_image_id" >"$backup_path/morning-pipeline.image-id"
    python3 scripts/retire_public_research_service.py capture \
      --project-root "$PROJECT_ROOT" --backup "$backup_path" \
      --public-container "$public_container"
  fi
  docker compose -f "$backup_path/rollback-base.compose.json" -f "$rollback_override_path" config --quiet
  printf '%s\n' "$old_trading_image_id" >"$backup_path/trading-api.image-id"
  printf '%s\n' "$old_scheduler_image_id" >"$backup_path/trading-scheduler.image-id"
  printf '%s\n' "$old_commit" >"$backup_path/trading-api.commit"
  rollback_ready=1
}

write_rollback_retry_marker() {
  local status="$1" rollback_commit="$2" failed_steps="${3:-}"
  local marker_path="${4:-$rollback_retry_marker_path}"
  local service container actual_image expected_image marker_tmp marker_dir marker_name
  local -a marker_services=(trading-api trading-scheduler)
  if [[ "$stage_only" -eq 1 || "$SCOPE" == "all" ]]; then
    marker_services=(public-api trading-api trading-scheduler morning-pipeline)
  fi
  marker_dir="$(dirname -- "$marker_path")"
  marker_name="$(basename -- "$marker_path")"
  marker_tmp="$marker_dir/.${marker_name}.${STAMP}.$$.tmp"
  {
    printf '%s\n' \
      "rollback_status=$status" \
      "rollback_commit=$rollback_commit" \
      "rollback_backup=$backup_path" \
      "rollback_override=$rollback_override_path" \
      "failed_steps=$failed_steps" \
      "new_buy_brakes=retained" \
      "staged_activation_timer=disabled"
    for service in "${marker_services[@]}"; do
      expected_image=""
      actual_image=""
      if [[ -f "$backup_path/$service.image-id" ]]; then
        expected_image="$(tr -d '[:space:]' <"$backup_path/$service.image-id")"
      fi
      container="$(compose_service_container_id "$service" || true)"
      if [[ -n "$container" ]]; then
        actual_image="$(docker inspect --format '{{.Image}}' "$container" 2>/dev/null || true)"
      fi
      printf '%s\n' \
        "service.$service.expected_image=$expected_image" \
        "service.$service.actual_image=$actual_image"
    done
  } >"$marker_tmp"
  chmod 600 "$marker_tmp"
  mv -f -- "$marker_tmp" "$marker_path"
}

persist_rollback_retry_marker() {
  local status="$1" rollback_commit="$2" failed_steps="${3:-}"
  local fallback_marker="$backup_path/private_runtime_rollback.required"
  if write_rollback_retry_marker "$status" "$rollback_commit" "$failed_steps"; then
    return 0
  fi
  if write_rollback_retry_marker \
      "$status" "$rollback_commit" "$failed_steps" "$fallback_marker"; then
    echo "Primary rollback marker failed; durable fallback=$fallback_marker" >&2
    return 0
  fi
  echo "Rollback marker persistence failed at primary and fallback paths." >&2
  return 1
}

rollback_private_runtime() {
  local rollback_account_container="" rollback_account_prepare_valid=0
  local rollback_commit service container actual_image expected_image failed_steps
  local rollback_reconcile_ok=1
  local -a rollback_services rollback_failures=()
  [[ "$rollback_ready" -eq 1 && -f "$rollback_override_path" ]] || return 1
  [[ -f "$backup_path/trading-api.commit" ]] || {
    echo "Private rollback refused: saved execution commit is missing." >&2
    return 1
  }
  rollback_commit="$(tr -d '[:space:]' <"$backup_path/trading-api.commit")"
  [[ "$rollback_commit" =~ ^[0-9a-f]{40}$ ]] || {
    echo "Private rollback refused: saved execution commit is invalid." >&2
    return 1
  }
  rollback_services=(trading-api trading-scheduler)
  if [[ "$stage_only" -eq 1 || "$SCOPE" == "all" ]]; then
    rollback_services=(public-api trading-api trading-scheduler morning-pipeline)
  fi
  persist_rollback_retry_marker "in_progress" "$rollback_commit" "" || true

  engage_file_brake "$durable_buy_brake_path" \
    || rollback_failures+=("engage_durable_buy_brake")
  engage_file_brake "$pause_path" \
    || rollback_failures+=("engage_scheduler_pause")
  if [[ -f "$backup_path/candidate_score_deployment_profile.json" ]]; then
    install -m 600 "$backup_path/candidate_score_deployment_profile.json" "$deployment_profile_target" \
      || rollback_failures+=("restore_candidate_score_profile")
  elif [[ -f "$backup_path/candidate_score_deployment_profile.json.absent" ]]; then
    rm -f -- "$deployment_profile_target" \
      || rollback_failures+=("restore_candidate_score_profile_absence")
  else
    rollback_failures+=("missing_candidate_score_profile_backup")
  fi
  if ! python3 scripts/live_deploy_control.py rewrite-env-commit \
      --source-env-path "$backup_path/kiwoom.rest.execution.env" \
      --output-env-path "$PROJECT_ROOT/kiwoom.rest.execution.env" \
      --key KIWOOM_REST_TRADING_COMMIT_HASH \
      --commit "$rollback_commit"; then
    rollback_failures+=("restore_execution_env_commit")
  fi
  if [[ -f "$backup_path/kiwoom.rest.execution.allowlist.env" ]]; then
    if ! python3 scripts/live_deploy_control.py rewrite-env-commit \
        --source-env-path "$backup_path/kiwoom.rest.execution.allowlist.env" \
        --output-env-path "$authority_env_path" \
        --key KIWOOM_REST_TRADING_ALLOWLIST_SOURCE_COMMIT \
        --commit "$rollback_commit"; then
      rollback_failures+=("restore_allowlist_env_commit")
    fi
  elif [[ -f "$backup_path/kiwoom.rest.execution.allowlist.env.absent" ]]; then
    rm -f -- "$authority_env_path" \
      || rollback_failures+=("restore_allowlist_env_absence")
  else
    rollback_failures+=("missing_allowlist_env_backup_state")
  fi
  if [[ -f "$backup_path/linux_autotrade.env" ]]; then
    install -m 600 "$backup_path/linux_autotrade.env" \
      "$PROJECT_ROOT/linux_autotrade.env" \
      || rollback_failures+=("restore_scheduler_env")
  elif [[ -f "$backup_path/linux_autotrade.env.absent" ]]; then
    rm -f -- "$PROJECT_ROOT/linux_autotrade.env" \
      || rollback_failures+=("restore_scheduler_env_absence")
  else
    rollback_failures+=("missing_scheduler_env_backup_state")
  fi
  if [[ -f "$backup_path/runtime.env" ]]; then
    install -m 600 "$backup_path/runtime.env" "$RUNTIME_ENV_FILE" \
      || rollback_failures+=("restore_runtime_env")
  fi

  if ! python3 scripts/kstock_memory_pool.py --restore-selection "$backup_path" >/dev/null; then
    rollback_failures+=("restore_compose_selection")
  fi
  # All in-process rollback checks must inspect the same captured project and
  # overlays as recreation, even when the incoming process selector differed
  # from both saved files. Persistent selectors above retain the prior policy.
  export COMPOSE_FILE="$backup_path/rollback-base.compose.json:$rollback_override_path"

  # The previous source may predate the helper invoked by the new boot guard.
  # Restore its exact prior presence before the parent restores that source.
  if [[ -f "$backup_path/memory-pool.conf" ]]; then
    sudo -n install -m 0644 "$backup_path/memory-pool.conf" "$pool_boot_guard_path" \
      || rollback_failures+=("restore_pool_boot_guard")
  elif [[ -f "$backup_path/memory-pool.conf.absent" ]]; then
    sudo -n rm -f -- "$pool_boot_guard_path" \
      || rollback_failures+=("restore_pool_boot_guard_absence")
  else
    rollback_failures+=("missing_pool_boot_guard_backup")
  fi
  sudo -n systemctl daemon-reload || rollback_failures+=("reload_restored_pool_boot_guard")

  for service in "${rollback_services[@]}"; do
    if ! docker compose -f "$backup_path/rollback-base.compose.json" -f "$rollback_override_path" \
        up -d --no-build --force-recreate --no-deps --wait "$service"; then
      rollback_failures+=("restore_service:$service")
    fi
    if [[ "$service" == "trading-api" ]]; then
      if ! set_current_new_buys_pause true aws_deploy_rollback; then
        rollback_failures+=("restore_api_buy_pause")
      fi
      rollback_account_container="$(compose_service_container_id trading-api)"
      if ! capture_private_handoff_account_prepare "$rollback_account_container" \
          "$backup_path/rollback-account-prepare.log" \
        || ! account_prepare_report_ready "$backup_path/rollback-account-prepare.log"; then
        rollback_failures+=("rollback_account_auth")
      else
        rollback_account_prepare_valid=1
      fi
    fi
    failed_steps="$(IFS=,; echo "${rollback_failures[*]}")"
    persist_rollback_retry_marker "in_progress" "$rollback_commit" "$failed_steps" || true
  done

  for service in "${rollback_services[@]}"; do
    container="$(docker compose ps -q "$service" 2>/dev/null || true)"
    if [[ -z "$container" ]]; then
      rollback_failures+=("verify_container_missing:$service")
      continue
    fi
    actual_image="$(docker inspect --format '{{.Image}}' "$container" 2>/dev/null || true)"
    if [[ ! -f "$backup_path/$service.image-id" ]]; then
      rollback_failures+=("verify_expected_image_missing:$service")
      continue
    fi
    expected_image="$(tr -d '[:space:]' <"$backup_path/$service.image-id")"
    if [[ -z "$expected_image" || "$actual_image" != "$expected_image" ]]; then
      rollback_failures+=("verify_image_mismatch:$service")
    fi
  done
  if [[ -f "$backup_path/retired-public-research.json" ]]; then
    python3 scripts/retire_public_research_service.py rollback \
      --project-root "$PROJECT_ROOT" --backup "$backup_path" \
      || rollback_failures+=("restore_retired_public_research")
  fi
  if [[ -f "$handoff_engine_state_path" ]]; then
    rollback_trading_container_id="$(compose_service_container_id trading-api 2>/dev/null || true)"
    if [[ -z "$rollback_trading_container_id" ]]; then
      rollback_failures+=("rollback_exact_reconcile_container")
    elif [[ "$rollback_account_prepare_valid" -ne 1 ]] \
      || ! reconcile_private_handoff_order_store \
        "$backup_path/rollback-account-prepare.log" >>"$LOG_PATH" 2>&1 \
      || ! capture_private_handoff_control_state "$rollback_trading_container_id" \
        "$handoff_rollback_control_path" >>"$LOG_PATH" 2>&1; then
      rollback_reconcile_ok=0
    else
      if [[ ! -f "$handoff_pre_receipt_path" ]]; then
        # A later control snapshot/order journal cannot recreate the missing
        # pre-handoff instant. Keep fences until a separate recovery reconcile.
        rollback_reconcile_ok=0
        echo "private_handoff_pre_receipt=missing recovery_reconciliation=required" >>"$LOG_PATH"
      fi
      if [[ "$rollback_reconcile_ok" -eq 1 ]]; then
        if ! capture_private_handoff_receipt rollback \
            "$backup_path/rollback-account-prepare.log" \
            "$handoff_rollback_control_path" "$handoff_rollback_receipt_path" \
            >>"$LOG_PATH" 2>&1 \
          || ! compare_private_handoff_receipts "$handoff_pre_receipt_path" \
            "$handoff_rollback_receipt_path" >>"$LOG_PATH" 2>&1; then
          rollback_reconcile_ok=0
        fi
      fi
    fi
    if [[ "$rollback_reconcile_ok" -ne 1 ]]; then
      rollback_failures+=("rollback_exact_reconcile")
    fi
    if [[ "$stage_only" -eq 0 && "${#rollback_failures[@]}" -eq 0 ]] \
      && ! restore_guarded_monitoring_after_handoff_failure; then
      rollback_failures+=("restore_guarded_monitoring")
    fi
  fi
  failed_steps="$(IFS=,; echo "${rollback_failures[*]}")"
  if [[ "${#rollback_failures[@]}" -ne 0 ]]; then
    if ! persist_rollback_retry_marker \
        "retry_required" "$rollback_commit" "$failed_steps"; then
      echo "Private rollback incomplete and durable retry marker unavailable: $failed_steps" >&2
      return 1
    fi
    echo "Private rollback incomplete: $failed_steps" >&2
    return 1
  fi
  if ! persist_rollback_retry_marker \
      "restored_brakes_retained" "$rollback_commit" ""; then
    echo "Private rollback restored but durable status marker could not be written." >&2
    return 1
  fi
  rollback_succeeded=1
}

cleanup() {
  exit_code=$?
  echo "deploy_exit=$exit_code source=$deployed_commit succeeded=$deploy_succeeded" >>"$LOG_PATH" || true
  if [[ "$deploy_succeeded" -eq 1 ]]; then
    # Log/prune failures after the audited commit cannot undo the live runtime.
    cleanup_sealed_build_context >>"$LOG_PATH" 2>&1 || true
    cleanup_prebuild_image_pins >>"$LOG_PATH" 2>&1 || true
    trap - EXIT
    exit "$exit_code"
  fi
  prebuild_refs_restored=0
  prebuild_runtime_restored=0
  cleanup_sealed_build_context || true
  if [[ "$exit_code" -ne 0 ]]; then
    if [[ "${runtime_recreation_lock_held:-0}" -ne 1 ]]; then
      marker_tmp="$PROJECT_ROOT/tmp/.prebuild-image-tag-restore.${STAMP}.$$.tmp"
      printf '%s\n' \
        "status=restore_required" \
        "reason=runtime_recreation_lock_unavailable" \
        "deploy_stamp=$STAMP" \
        "deployed_commit=$deployed_commit" >"$marker_tmp"
      chmod 600 "$marker_tmp"
      mv -f -- "$marker_tmp" "$prebuild_tag_restore_marker_path"
      echo "prebuild_image_tag_restore=deferred pins=retained marker=$prebuild_tag_restore_marker_path" >&2
    elif restore_prebuild_service_image_refs 1 >>"$LOG_PATH" 2>&1; then
      prebuild_refs_restored=1
    else
      echo "prebuild_image_tag_restore=failed pins=retained marker=$prebuild_tag_restore_marker_path" >&2
    fi
  else
    cleanup_prebuild_image_pins || true
  fi
  if [[ "$exit_code" -ne 0 && "$private_scope" -eq 1 ]]; then
    set +e
    engage_file_brake "$durable_buy_brake_path" >>"$LOG_PATH" 2>&1
    if [[ "$activate_staged" -eq 1 ]]; then
      if [[ "$activation_guard_armed" -eq 1 ]] \
        || [[ -e "$activation_guard_path" ]]; then
        claim_stage_only_pause >>"$LOG_PATH" 2>&1
      fi
      rm -f -- "$activation_receipt_path"
    fi
    if [[ "$stage_only" -eq 0 && "$activate_staged" -eq 0 \
      && "$pause_was_present" -eq 0 ]]; then
      claim_transient_deploy_pause >>"$LOG_PATH" 2>&1
    else
      engage_file_brake "$pause_path" >>"$LOG_PATH" 2>&1
    fi
    set_current_new_buys_pause true aws_deploy_failure >>"$LOG_PATH" 2>&1
    if [[ "$prebuild_refs_restored" -eq 1 \
      && "${runtime_recreation_lock_held:-0}" -eq 1 \
      && "$rollback_needed" -eq 1 && "$rollback_ready" -eq 1 ]]; then
      if rollback_private_runtime >>"$LOG_PATH" 2>&1; then
        prebuild_runtime_restored=1
      fi
    elif [[ "$prebuild_refs_restored" -eq 1 \
      && "${runtime_recreation_lock_held:-0}" -eq 1 ]]; then
      if rollback_prebuild_runtime_from_restored_refs >>"$LOG_PATH" 2>&1; then
        prebuild_runtime_restored=1
      fi
    elif [[ "$rollback_needed" -eq 1 ]]; then
      echo "runtime_rollback=deferred reason=runtime_recreation_lock_unavailable marker=$prebuild_tag_restore_marker_path" \
        >>"$LOG_PATH"
    fi
    if [[ "$handoff_recovered_stopped_api" -eq 1 ]]; then
      docker compose stop trading-scheduler trading-api >>"$LOG_PATH" 2>&1 || true
      handoff_recovered_stopped_api=0
    fi
    set -e
    echo "deploy=failed safety=entry-brakes-retained rollback=$rollback_succeeded backup=$backup_path log=$LOG_PATH" >&2
  elif [[ "$exit_code" -ne 0 && "$prebuild_refs_restored" -eq 1 \
    && "${runtime_recreation_lock_held:-0}" -eq 1 ]]; then
    set +e
    if rollback_prebuild_runtime_from_restored_refs >>"$LOG_PATH" 2>&1; then
      prebuild_runtime_restored=1
    fi
    set -e
  fi
  if [[ "$exit_code" -ne 0 && "$prebuild_runtime_restored" -eq 1 ]]; then
    recovery_marker_finalized=0
    if [[ "$source_handoff_marker_owned" -eq 1 ]]; then
      if retain_source_handoff_marker_for_parent; then
        recovery_marker_finalized=1
      fi
    else
      rm -f -- "$prebuild_tag_restore_marker_path"
      [[ ! -e "$prebuild_tag_restore_marker_path" ]] \
        && recovery_marker_finalized=1
    fi
    if [[ "$recovery_marker_finalized" -eq 1 ]]; then
      cleanup_prebuild_image_pins || true
    else
      echo "prebuild_recovery_marker=retained pins=retained reason=marker_finalize_failed" >>"$LOG_PATH"
    fi
  fi
  trap - EXIT
  exit "$exit_code"
}
if [[ "$activate_staged" -eq 0 ]]; then
  trap cleanup_prebuild_artifacts EXIT
  verify_prebuild_runtime_coherence
  if [[ "$source_handoff_marker_owned" -eq 1 ]]; then
    # An owned source transition must keep its image pins; admit capacity only.
    python3 -c 'import json; from pathlib import Path; from scripts.prune_kstock_docker_artifacts import require_storage_capacity; print(json.dumps(require_storage_capacity(Path.cwd())))' >>"$LOG_PATH" 2>&1
  elif ! python3 scripts/prune_kstock_docker_artifacts.py \
      --project-root "$PROJECT_ROOT" --mode storage --execute >>"$LOG_PATH" 2>&1; then
    echo "deploy=failed phase=storage-admission log=$LOG_PATH" >&2
    exit 1
  fi
  pin_previous_runtime_images_for_build
  write_prebuild_mutation_marker
  prepare_sealed_build_context
  echo "deploy=${MODE} scope=${SCOPE} phase=build"
  if ! KSTOCK_DOCKER_BUILD_CONTEXT="$sealed_build_context" \
      docker compose config --quiet; then
    echo "deploy=failed phase=build-config log=$LOG_PATH" >&2
    exit 1
  fi
  if ! KSTOCK_DOCKER_BUILD_CONTEXT="$sealed_build_context" \
      docker compose build "${services[@]}" >>"$LOG_PATH" 2>&1; then
    echo "deploy=failed phase=build log=$LOG_PATH" >&2
    exit 1
  fi
  if ! verify_prebuild_containers_unchanged >>"$LOG_PATH" 2>&1; then
    echo "deploy=failed phase=postbuild-runtime-identity log=$LOG_PATH" >&2
    exit 1
  fi
  cleanup_sealed_build_context
else
  docker compose config --quiet
fi

memory_before_args=()
[[ "$activate_staged" -eq 1 ]] && memory_before_args+=(--runtime)
python3 scripts/kstock_memory_pool.py "${memory_before_args[@]}" \
  --output "$LOG_PATH.memory.before.json" >>"$LOG_PATH" 2>&1

trap cleanup EXIT
trap 'echo "deploy_signal=HUP" >>"$LOG_PATH" || true; exit 130' HUP
trap 'echo "deploy_signal=INT" >>"$LOG_PATH" || true; exit 130' INT
trap 'echo "deploy_signal=TERM" >>"$LOG_PATH" || true; exit 130' TERM

if [[ "$stage_only" -eq 1 ]]; then
  if ! disable_staged_activation_timer_for_restage >>"$LOG_PATH" 2>&1; then
    echo "deploy=failed phase=disable-staged-activation-timer safety=brakes-retained" >&2
    exit 1
  fi
fi

if [[ "$activate_staged" -eq 1 ]]; then
  if ! read -r activation_trading_container_id activation_scheduler_container_id \
    < <(current_private_container_ids); then
    echo "deploy=failed phase=activate-staged-container-identity-missing safety=fail-closed" >&2
    exit 1
  fi
  if [[ -e "$activation_guard_path" ]]; then
    activation_guard_armed=1
    engage_file_brake "$durable_buy_brake_path"
    claim_stage_only_pause
    engage_file_brake "$pause_path"
    set_current_new_buys_pause true aws_activate_staged_recovery \
      "$activation_trading_container_id" >>"$LOG_PATH" 2>&1
    rm -f -- "$activation_receipt_path"
    echo "activation_guard=recovered action=full-revalidation brakes=retained" \
      >>"$LOG_PATH"
  fi
  if [[ -f "$activation_receipt_path" ]]; then
    if activation_receipt_matches_current activated \
        "$activation_trading_container_id" "$activation_scheduler_container_id" \
      && verify_current_private_identity \
        "$activation_trading_container_id" "$activation_scheduler_container_id" \
        >>"$LOG_PATH" 2>&1 \
      && staged_runtime_source_identity_matches >>"$LOG_PATH" 2>&1; then
      if verify_activation_brakes_released \
          "$activation_trading_container_id" >>"$LOG_PATH" 2>&1; then
        deploy_succeeded=1
        echo "deploy=${MODE} scope=${SCOPE} result=already-activated action=no-op brakes=verified-released log=$LOG_PATH"
        exit 0
      fi
      # SIGKILL can land after the activated receipt and stage/durable brake
      # releases but before the final API BUY pause is cleared. That exact
      # one-fence state is safe and idempotent: complete only the final API
      # release instead of requiring an operator to rebuild provenance.
      if activation_can_resume_final_api_release \
          "$activation_trading_container_id" >>"$LOG_PATH" 2>&1; then
        set_current_new_buys_pause false aws_activate_staged_resume \
          "$activation_trading_container_id" >>"$LOG_PATH" 2>&1
        new_buys_pause_engaged=0
        if verify_activation_brakes_released \
            "$activation_trading_container_id" >>"$LOG_PATH" 2>&1 \
          && wait_for_scheduler_active_observation \
            "$activation_trading_container_id" >>"$LOG_PATH" 2>&1; then
          deploy_succeeded=1
          echo "deploy=${MODE} scope=${SCOPE} result=already-activated action=resumed-final-api-release brakes=verified-released log=$LOG_PATH"
          exit 0
        fi
        engage_file_brake "$durable_buy_brake_path"
        claim_stage_only_pause
        engage_file_brake "$pause_path"
        set_current_new_buys_pause true aws_activate_staged_resume_failed \
          "$activation_trading_container_id" >>"$LOG_PATH" 2>&1 || true
        rm -f -- "$activation_receipt_path"
        echo "deploy=failed phase=resume-final-api-release safety=brakes-retained" >&2
        exit 1
      fi
    fi
    if pause_owned_by_stage_only; then
      rm -f -- "$activation_receipt_path"
      echo "activation_receipt=stale action=full-revalidation brakes=retained" \
        >>"$LOG_PATH"
    else
      echo "deploy=failed phase=activate-staged-receipt-mismatch safety=fail-closed" >&2
      exit 1
    fi
  fi
  if ! pause_owned_by_stage_only; then
    echo "deploy=failed phase=activate-staged-provenance-missing safety=brakes-retained" >&2
    exit 1
  fi
  stage_only_submitted_before="$(submitted_order_count)"
  claim_stage_only_pause
  engage_file_brake "$durable_buy_brake_path"
  set_current_new_buys_pause true aws_activate_staged \
    "$activation_trading_container_id" >>"$LOG_PATH" 2>&1
  new_buys_pause_engaged=1
  stop_current_autotrade_engine "$activation_trading_container_id" \
    >>"$LOG_PATH" 2>&1
  if ! verify_stage_only_runtime 1 \
      "$activation_trading_container_id" "$activation_scheduler_container_id" \
      >>"$LOG_PATH" 2>&1; then
    echo "deploy=failed phase=verify-staged-runtime log=$LOG_PATH" >&2
    exit 1
  fi
  prepare_log="$LOG_DIR/kstock-account-prepare.${STAMP}.log"
  if ! capture_private_handoff_account_prepare "$activation_trading_container_id" "$prepare_log" \
    || ! account_prepare_report_ready "$prepare_log"; then
    retain_guarded_position_monitoring_after_gate_failure \
      account-reconcile "$activation_trading_container_id"
    echo "deploy=failed phase=account-reconcile log=$prepare_log" >&2
    exit 1
  fi
fi

if [[ "$private_scope" -eq 1 && "$activate_staged" -eq 0 ]]; then
  backup_root="${KSTOCK_DEPLOY_BACKUP_ROOT:-$HOME/kstock-deploy-backups}"
  install -d -m 700 "$backup_root"
  prune_old_deploy_backups "$backup_root" >>"$LOG_PATH" 2>&1
  backup_path="$backup_root/deploy-${STAMP}"
  install -d -m 700 "$backup_path"
  handoff_engine_state_path="$backup_path/private-handoff-engine.json"
  handoff_pre_control_path="$backup_path/private-handoff-pre-control.json"
  handoff_post_control_path="$backup_path/private-handoff-post-control.json"
  handoff_pre_receipt_path="$backup_path/private-handoff-pre.json"
  handoff_post_receipt_path="$backup_path/private-handoff-post.json"
  handoff_rollback_control_path="$backup_path/private-handoff-rollback-control.json"
  handoff_rollback_receipt_path="$backup_path/private-handoff-rollback.json"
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
  if [[ -f "$deployment_profile_target" && ! -L "$deployment_profile_target" ]]; then
    install -m 600 "$deployment_profile_target" "$backup_path/candidate_score_deployment_profile.json"
  elif [[ ! -e "$deployment_profile_target" ]]; then
    : >"$backup_path/candidate_score_deployment_profile.json.absent"
  else
    echo "Deployment profile target is not a regular owned file." >&2
    exit 1
  fi
  prune_old_deploy_backups "$backup_root" >>"$LOG_PATH" 2>&1
  if [[ -e "$pause_path" ]]; then
    if ! transient_pause_owned_by_deploy; then
      pause_was_present=1
    fi
  fi
  if pause_owned_by_stage_only; then
    stage_owned_pause_at_start=1
  fi
  if [[ "$stage_only" -eq 1 ]]; then
    stage_only_submitted_before="$(submitted_order_count)"
    engage_file_brake "$durable_buy_brake_path"
    claim_stage_only_pause
    if ! pause_owned_by_stage_only; then
      echo "deploy=failed phase=stage-only-pause-ownership safety=manual-pause-retained" >&2
      exit 1
    fi
    if set_current_new_buys_pause true aws_deploy_stage_only \
        >>"$LOG_PATH" 2>&1 \
      || { recover_stopped_trading_api_for_private_handoff >>"$LOG_PATH" 2>&1 \
        && set_current_new_buys_pause true aws_deploy_stage_only_recovered \
          >>"$LOG_PATH" 2>&1; }; then
      new_buys_pause_engaged=1
    else
      if [[ "$handoff_recovered_stopped_api" -eq 1 ]]; then
        docker stop --time 30 "$(compose_service_container_id trading-api)" \
          >/dev/null 2>&1 || true
        handoff_recovered_stopped_api=0
      fi
      echo "deploy=failed phase=stage-only-current-api-buy-pause safety=brakes-retained" >&2
      exit 1
    fi
    rm -f -- "$activation_receipt_path"
  fi
  capture_previous_private_runtime >>"$LOG_PATH" 2>&1
  if [[ -n "${KSTOCK_SOURCE_HANDOFF_EVIDENCE_DIR:-}" ]]; then
    printf '%s\n' "$backup_path" >"$KSTOCK_SOURCE_HANDOFF_EVIDENCE_DIR/deploy-backup.path"
    chmod 600 "$KSTOCK_SOURCE_HANDOFF_EVIDENCE_DIR/deploy-backup.path"
  fi
  # From this point on, any failure must restore the captured runtime and its
  # exact old commit-pinned host configuration. The authority env is mutated
  # below before runtime activation starts.
  rollback_needed=1
  if [[ "$stage_only" -eq 0 ]]; then
    if [[ "$pause_was_present" -eq 0 ]]; then
      claim_transient_deploy_pause
    else
      engage_file_brake "$pause_path"
    fi
    engage_file_brake "$durable_buy_brake_path"
    set_current_new_buys_pause true aws_deploy_prebuild >>"$LOG_PATH" 2>&1
    new_buys_pause_engaged=1
  fi
  if ! stop_private_scheduler_for_handoff >>"$LOG_PATH" 2>&1; then
    echo "deploy=failed phase=pre-handoff-stop-scheduler log=$LOG_PATH" >&2
    exit 1
  fi
  handoff_trading_container_id="$(compose_service_container_id trading-api)"
  echo "deploy=$MODE scope=$SCOPE phase=pre-handoff-quiesce" >>"$LOG_PATH"
  quiesce_private_runtime_for_handoff "$handoff_trading_container_id" \
    >>"$LOG_PATH" 2>&1
  pre_handoff_prepare_log="$backup_path/private-handoff-pre-prepare.json"
  if ! capture_private_handoff_account_prepare "$handoff_trading_container_id" "$pre_handoff_prepare_log"; then
    echo "deploy=failed phase=pre-handoff-account-read log=$LOG_PATH" >&2
    exit 1
  fi
  capture_private_handoff_control_state "$handoff_trading_container_id" \
    "$handoff_pre_control_path"
  # Release the old API's runtime ownership before the target client touches
  # canonical stores. Captured old containers remain available for rollback.
  docker stop --time 30 "$handoff_trading_container_id" >>"$LOG_PATH" 2>&1
  [[ "$(docker inspect --format '{{.State.Running}}' "$handoff_trading_container_id")" == "false" ]]
  # The old runtime may not know the dated cancellation endpoint. Use only
  # account reads from the sealed target image behind both fences; preserve
  # journal reservations and let canonical OrderStore apply exact evidence.
  enriched_prepare_log="$backup_path/private-handoff-pre-prepare.enriched.json"
  if ! docker compose run --rm --no-deps -T --entrypoint python trading-api \
      scripts/enrich_private_handoff_history.py "$deployed_commit" <"$pre_handoff_prepare_log" \
      >"$enriched_prepare_log" 2>>"$LOG_PATH"; then
    echo "deploy=failed phase=pre-handoff-dated-history log=$LOG_PATH" >&2
    exit 1
  fi
  chmod 600 "$enriched_prepare_log"
  mv -- "$enriched_prepare_log" "$pre_handoff_prepare_log"
  if ! account_prepare_report_ready "$pre_handoff_prepare_log"; then
    echo "deploy=failed phase=pre-handoff-account-reconcile log=$pre_handoff_prepare_log" >&2
    exit 1
  fi
  reconcile_private_handoff_order_store "$pre_handoff_prepare_log" \
    >>"$LOG_PATH" 2>&1
  capture_private_handoff_receipt pre "$pre_handoff_prepare_log" \
    "$handoff_pre_control_path" "$handoff_pre_receipt_path" >>"$LOG_PATH" 2>&1
  python3 scripts/seal_candidate_score_deployment_profile.py \
    --install "$deployment_profile_candidate" --output "$deployment_profile_target" \
    --source-commit "$deployed_commit" >>"$LOG_PATH" 2>&1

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
  # Forensic online backup, using the target container's configured research
  # root. Rollback switches source only; never restore ledgers/evidence in time.
  evidence_backup_name="entry-evidence-forensic.${STAMP}.sqlite3"
  docker compose run --rm --no-deps -T --entrypoint python trading-api \
    scripts/review_entry_evidence.py --project-root /app \
    --backup "/app/tmp/$evidence_backup_name" \
    >"$backup_path/entry-evidence-backup.json" 2>>"$LOG_PATH"
  chmod 600 "$backup_path/entry-evidence-backup.json"
  if [[ -f "$PROJECT_ROOT/tmp/$evidence_backup_name" ]]; then
    sudo install -m 600 -o "$(id -un)" -g "$(id -gn)" \
      "$PROJECT_ROOT/tmp/$evidence_backup_name" "$backup_path/entry_evidence.forensic.sqlite3"
    sudo rm -f -- "$PROJECT_ROOT/tmp/$evidence_backup_name"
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

echo "deploy=${MODE} scope=${SCOPE} phase=activate"
if [[ "$private_scope" -eq 1 && "$activate_staged" -eq 0 ]]; then
  initial_services=(trading-api)
  if [[ "$SCOPE" == "all" || "$stage_only" -eq 1 ]]; then
    initial_services=(public-api trading-api)
    python3 scripts/retire_public_research_service.py stop \
      --project-root "$PROJECT_ROOT" --backup "$backup_path" >>"$LOG_PATH" 2>&1
  fi
  if ! docker compose up -d --no-build --force-recreate --wait "${initial_services[@]}" >>"$LOG_PATH" 2>&1; then
    echo "deploy=failed phase=activate-trading-api log=$LOG_PATH" >&2
    exit 1
  fi
  activation_trading_container_id="$(compose_service_container_id trading-api)"
  set_current_new_buys_pause true aws_deploy_postactivate \
    >>"$LOG_PATH" 2>&1
  new_buys_pause_engaged=1
  prepare_log="$LOG_DIR/kstock-account-prepare.${STAMP}.log"
  if ! capture_private_handoff_account_prepare "$activation_trading_container_id" "$prepare_log" \
    || ! account_prepare_report_ready "$prepare_log"; then
    echo "deploy=failed phase=account-reconcile log=$prepare_log" >&2
    exit 1
  fi
  reconcile_private_handoff_order_store "$prepare_log" >>"$LOG_PATH" 2>&1
  capture_private_handoff_control_state "$activation_trading_container_id" \
    "$handoff_post_control_path"
  capture_private_handoff_receipt post "$prepare_log" \
    "$handoff_post_control_path" "$handoff_post_receipt_path" >>"$LOG_PATH" 2>&1
  compare_private_handoff_receipts >>"$LOG_PATH" 2>&1

  if ! docker compose up -d --no-build --force-recreate --wait trading-scheduler >>"$LOG_PATH" 2>&1; then
    echo "deploy=failed phase=activate-trading-scheduler log=$LOG_PATH" >&2
    exit 1
  fi
  activation_scheduler_container_id="$(compose_service_container_id trading-scheduler)"
  if [[ "$stage_only" -eq 1 ]]; then
    if ! docker compose up -d --no-build --force-recreate --wait morning-pipeline >>"$LOG_PATH" 2>&1; then
      echo "deploy=failed phase=activate-morning-pipeline log=$LOG_PATH" >&2
      exit 1
    fi
    verify_shared_public_network_namespace >>"$LOG_PATH" 2>&1 || {
      echo "deploy=failed phase=verify-public-network-namespace log=$LOG_PATH" >&2
      exit 1
    }
    echo "stage_public_runtime=active collection_and_gated_public_deploy=enabled" >>"$LOG_PATH"
  fi
  sleep 5
  if [[ "$stage_only" -eq 1 ]]; then
    if ! verify_stage_only_runtime >>"$LOG_PATH" 2>&1; then
      echo "deploy=failed phase=verify-stage-only log=$LOG_PATH" >&2
      exit 1
    fi
    if ! install_staged_activation_timer >>"$LOG_PATH" 2>&1; then
      echo "deploy=failed phase=install-staged-activation-timer log=$LOG_PATH" >&2
      exit 1
    fi
    rm -f -- "$rollback_retry_marker_path"
    if [[ -z "${KSTOCK_SOURCE_HANDOFF_EVIDENCE_DIR:-}" ]]; then
      python3 scripts/retire_public_research_service.py finalize \
        --project-root "$PROJECT_ROOT" --backup "$backup_path" >>"$LOG_PATH" 2>&1
    fi
    python3 scripts/kstock_memory_pool.py --runtime --persist-selection --before "$LOG_PATH.memory.before.json" \
      --output "$LOG_PATH.memory.after.json" >>"$LOG_PATH" 2>&1
    commit_completed_deployment
    cleanup_legacy_runtime_debug >>"$LOG_PATH" 2>&1 || true
    cleanup_longterm_review_log >>"$LOG_PATH" 2>&1 || true
    cleanup_order_attempt_log >>"$LOG_PATH" 2>&1 || true
    if ! cleanup_docker_artifacts_after_success >>"$LOG_PATH" 2>&1; then
      echo "docker_artifact_cleanup=warning log=$LOG_PATH" >&2
    fi
    echo "deploy=${MODE} scope=${SCOPE} result=staged orders_submitted=0 engine_active=false brakes=retained backup=$backup_path log=$LOG_PATH"
    exit 0
  fi
  if [[ "$SCOPE" == "all" ]]; then
    if ! docker compose up -d --no-build --force-recreate --wait morning-pipeline >>"$LOG_PATH" 2>&1; then
      echo "deploy=failed phase=activate-morning-pipeline log=$LOG_PATH" >&2
      exit 1
    fi
    verify_shared_public_network_namespace >>"$LOG_PATH" 2>&1 || {
      echo "deploy=failed phase=verify-public-network-namespace log=$LOG_PATH" >&2
      exit 1
    }
  fi
elif [[ "$private_scope" -eq 0 ]]; then
  if ! docker compose up -d --no-build --force-recreate --wait "${services[@]}" >>"$LOG_PATH" 2>&1; then
    echo "deploy=failed phase=activate log=$LOG_PATH" >&2
    exit 1
  fi
  verify_shared_public_network_namespace >>"$LOG_PATH" 2>&1 || {
    echo "deploy=failed phase=verify-public-network-namespace log=$LOG_PATH" >&2
    exit 1
  }
fi

if [[ "$MODE" == "full" ]]; then
  bash deployment/install_kstock_service.sh >>"$LOG_PATH" 2>&1
fi

if [[ "$private_scope" -eq 1 ]]; then
  # Normal deploys keep position monitoring alive behind the durable BUY
  # brake. Staged activation deliberately keeps the engine STOPPED until all
  # current-session gates pass and the release transaction begins below.
  if [[ "$activate_staged" -eq 0 ]]; then
    if [[ "$stage_owned_pause_at_start" -eq 1 ]]; then
      start_staged_guarded_position_monitoring >>"$LOG_PATH" 2>&1
    elif [[ "$stage_only" -eq 0 && "$pause_was_present" -eq 0 ]]; then
      handoff_monitoring_requirement="$(private_handoff_requires_monitoring)" || {
        echo "deploy=failed phase=handoff-monitoring-requirement" >&2
        exit 1
      }
      if [[ "$handoff_monitoring_requirement" == "required" ]]; then
        restore_guarded_monitoring_after_handoff_failure >>"$LOG_PATH" 2>&1
      elif [[ "$handoff_monitoring_requirement" == "not_required" ]]; then
        echo "guarded_position_monitoring=not_required source=predeploy-intent+live-obligations" \
          >>"$LOG_PATH"
      else
        echo "deploy=failed phase=handoff-monitoring-requirement-malformed" >&2
        exit 1
      fi
    else
      ensure_guarded_position_monitoring >>"$LOG_PATH" 2>&1
    fi
  fi
  if [[ "$refresh_public_data" == "1" ]]; then
    # Explicit recovery only, never an automatic conversion of a failed
    # collection into a long deploy. Four target images and exact private
    # reconciliation have passed; existing BUY fences remain engaged.
    [[ "$source_handoff_marker_owned" -eq 1 && "$SCOPE" == "all" ]]
    transient_pause_owned_by_deploy
    for service in public-api trading-api morning-pipeline trading-scheduler; do
      fresh_container_id="$(compose_service_container_id "$service")"
      [[ "$(docker inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$fresh_container_id")" == "$deployed_commit" ]]
      [[ "$(docker exec -i "$fresh_container_id" sh -c "tr -d '[:space:]' < /opt/kstock/source-commit")" == "$deployed_commit" ]]
      [[ "$(docker inspect --format '{{.State.Status}}' "$fresh_container_id")" == "running" ]]
      [[ "$(docker image inspect --format '{{.Id}}' "$(compose_image_ref_for_service "$service")")" == "$(docker inspect --format '{{.Image}}' "$fresh_container_id")" ]]
      if [[ "$service" != "trading-scheduler" ]]; then
        [[ "$(docker inspect --format '{{.State.Health.Status}}' "$fresh_container_id")" == "healthy" ]]
      else
        # This phase has an active fenced position-monitor, not the quiescent
        # prebuild runtime. A failed old public receipt cannot prohibit its
        # own repair; verify current private safety and scheduler liveness.
        if ! verify_fresh_collection_guard "$fresh_container_id" >>"$LOG_PATH" 2>&1; then
          echo "deploy=failed phase=fresh-public-private-guard log=$LOG_PATH" >&2
          exit 1
        fi
      fi
    done
    if ! docker compose exec -T \
        -e KIWOM_REST_LIVE_ORDERS=0 -e KIWOM_GATEWAY_ENABLE_LIVE_ORDERS=0 \
        -e KIWOOM_REST_TRADING_LIVE_ORDERS=0 -e KIWOM_LINUX_AUTOTRADE_ENABLED=0 \
        -e KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE=0 morning-pipeline \
        python scripts/recover_linux_publication.py --project-root /app --fresh-collection \
        --handoff-token "$KSTOCK_SOURCE_HANDOFF_TOKEN" --source-commit "$deployed_commit" \
        >>"$LOG_PATH" 2>&1; then
      echo "deploy=failed phase=fresh-public-collection log=$LOG_PATH" >&2
      exit 1
    fi
    # The existing scheduler constructor adopts its newer matching event
    # receipt. Never hand-write its success status or heartbeat.
    morning_container_id="$(compose_service_container_id morning-pipeline)"
    docker restart "$morning_container_id" >>"$LOG_PATH" 2>&1
    docker compose up -d --no-build --wait morning-pipeline >>"$LOG_PATH" 2>&1
    [[ "$(compose_service_container_id morning-pipeline)" == "$morning_container_id" ]]
    verify_shared_public_network_namespace >>"$LOG_PATH" 2>&1
  fi
  runtime_scan_path="$PROJECT_ROOT/cache/latest_scan.json"
  if [[ -f "$runtime_scan_path" ]]; then
    sudo chown "$(id -un):$(id -gn)" "$runtime_scan_path"
  fi
  if ! python3 scripts/live_deploy_control.py verify-execution-universe \
    --canonical-snapshot-path "$PROJECT_ROOT/public-web/public/data/scan-snapshot.json" \
    --runtime-scan-path "$runtime_scan_path" \
    --authority-env-path "$authority_env_path" \
    >>"$LOG_PATH" 2>&1; then
    retain_guarded_position_monitoring_after_gate_failure \
      execution-universe "$activation_trading_container_id"
    echo "deploy=failed phase=verify-execution-universe log=$LOG_PATH" >&2
    exit 1
  fi
  # Run the anomaly readiness check inside the sealed scheduler image.  A
  # fresh host intentionally has no Python application packages installed;
  # pandas and the exact runtime source belong to the verified container.
  if ! docker compose exec -T trading-scheduler python - <<'PY' >>"$LOG_PATH" 2>&1
from datetime import datetime, time
from pathlib import Path

from scripts.run_linux_autotrade_scheduler import KST, _anomaly_artifacts_ready, _json_load

root = Path.cwd()
scan = _json_load(root / "cache" / "latest_scan.json")
items = scan.get("items") if isinstance(scan.get("items"), list) else []
codes = [str(item.get("code") or "") for item in items if isinstance(item, dict)]
if not codes or len(codes) != len(items):
    raise SystemExit("active scan membership is missing before BUY-brake release")
now = datetime.now(KST)
ready, reason = _anomaly_artifacts_ready(
    root,
    active_codes=codes,
    now=now,
    max_age_minutes=240.0,
)
if not ready:
    after_start_window = now.weekday() >= 5 or now.timetz().replace(tzinfo=None) >= time(15, 45)
    provider_date_transition = (
        reason == "premarket data receipt mismatch: expected_as_of_date"
        or reason.startswith("anomaly as_of_date does not match the latest completed KRX session:")
    )
    if provider_date_transition and after_start_window:
        print("anomaly_provider_date_transition=deferred_until_next_premarket buys=closed")
    else:
        raise SystemExit(reason)
else:
    print(reason)
PY
  then
    retain_guarded_position_monitoring_after_gate_failure \
      anomaly-v2 "$activation_trading_container_id"
    echo "deploy=failed phase=verify-anomaly-v2 log=$LOG_PATH" >&2
    exit 1
  fi

  if ! python3 scripts/live_deploy_control.py verify-automatic-premarket \
    --scheduler-status-path "$PROJECT_ROOT/tmp/linux_trading_orchestrator.last.json" \
    --active-profile-path "$PROJECT_ROOT/cache/active_trading_parameter_profile.json" \
    --wait-seconds 90 \
    --poll-seconds 2 \
    >>"$LOG_PATH" 2>&1; then
    retain_guarded_position_monitoring_after_gate_failure \
      automatic-premarket "$activation_trading_container_id"
    echo "deploy=failed phase=verify-automatic-premarket log=$LOG_PATH" >&2
    exit 1
  fi

  # A staged activation starts from a deliberately stopped engine, but the
  # live audit requires existing positions to be actively monitored. Start
  # the engine only after all current-session data/profile gates pass and keep
  # that same audited engine alive through release; the API BUY pause remains
  # the final authority fence.
  if [[ "$activate_staged" -eq 1 ]]; then
    if ! start_staged_guarded_position_monitoring 1 >>"$LOG_PATH" 2>&1; then
      echo "deploy=failed phase=start-staged-position-monitoring safety=brakes-retained" >&2
      exit 1
    fi
  fi

  audit_args=(audit)
  [[ "$LIVE_REQUIREMENT" == "--require-live-orders" ]] && audit_args+=(--require-live-orders)
  # A release that repairs publication must be allowed to run that repair before
  # the all-scope audit evaluates the old failure. All four images are coherent,
  # exact private reconciliation has passed, and BUY fences remain held here.
  if [[ "$MODE" == "full" && "$SCOPE" == "all" ]]; then
    if ! docker compose exec -T morning-pipeline \
        python scripts/recover_linux_publication.py --project-root /app >>"$LOG_PATH" 2>&1; then
      echo "deploy=failed phase=public-publication-recovery log=$LOG_PATH" >&2
      exit 1
    fi
    # Obtain one current broker/auth observation after publication through the
    # owning API. Do not run the host OrderStore writer against guarded trading.
    # Any continuing broker error remains subject to the unchanged strict audit.
    preaudit_prepare_log="$LOG_DIR/kstock-account-preaudit.${STAMP}.json"
    if [[ ! -f "$pause_path" || -L "$pause_path" \
        || ! -f "$durable_buy_brake_path" || -L "$durable_buy_brake_path" ]] \
      || ! private_container_ids_unchanged \
        "$activation_trading_container_id" "$activation_scheduler_container_id" \
      || ! capture_private_handoff_account_prepare "$activation_trading_container_id" "$preaudit_prepare_log" \
      || ! account_prepare_report_ready "$preaudit_prepare_log" \
      || [[ ! -f "$pause_path" || -L "$pause_path" \
        || ! -f "$durable_buy_brake_path" || -L "$durable_buy_brake_path" ]] \
      || ! private_container_ids_unchanged \
        "$activation_trading_container_id" "$activation_scheduler_container_id"; then
      echo "deploy=failed phase=preaudit-account-prepare safety=brakes-retained log=$preaudit_prepare_log" >&2
      exit 1
    fi
  fi
  if [[ "$activate_staged" -eq 0 ]]; then
    if ! KSTOCK_AUDIT_SCOPE="$runtime_audit_scope" \
        ./scripts/run_real_kstock_harness.sh "${audit_args[@]}" >>"$LOG_PATH" 2>&1; then
      echo "deploy=failed phase=paused-live-audit log=$LOG_PATH" >&2
      exit 1
    fi
  else
    echo "activation_audit=compact phase=paused source=account-prepare+guarded-cycle+runtime-identity" \
      >>"$LOG_PATH"
  fi

  if [[ "$activate_staged" -eq 1 ]] \
    && ! private_container_ids_unchanged \
      "$activation_trading_container_id" "$activation_scheduler_container_id"; then
    echo "deploy=failed phase=activate-staged-container-identity-changed safety=brakes-retained" >&2
    exit 1
  fi
fi

python3 scripts/kstock_memory_pool.py --runtime --persist-selection --before "$LOG_PATH.memory.before.json" \
  --output "$LOG_PATH.memory.after.json" >>"$LOG_PATH" 2>&1

if [[ "$private_scope" -eq 1 ]]; then
  if [[ "$activate_staged" -eq 1 ]] \
    && ! private_container_ids_unchanged \
      "$activation_trading_container_id" "$activation_scheduler_container_id"; then
    echo "deploy=failed phase=activate-staged-container-identity-changed safety=brakes-retained" >&2
    exit 1
  fi
  if [[ "$activate_staged" -eq 1 ]]; then
    if [[ ! -e "$pause_path" \
      || ! -e "$stage_only_pause_marker_path" \
      || ! -e "$durable_buy_brake_path" ]]; then
      echo "deploy=failed phase=verify-guarded-cycle-brakes safety=brakes-retained" >&2
      exit 1
    fi
    echo "activation_release_gate=ready source=guarded-cycle-receipt+file-brakes" \
      >>"$LOG_PATH"
    if ! activation_window_status="$(activation_scheduler_window_status)"; then
      echo "deploy=failed phase=resolve-activation-scheduler-window safety=brakes-retained" >&2
      exit 1
    fi
    if [[ "$activation_window_status" == "closed" ]]; then
      # The guarded cycle has already reconciled held positions. Leaving the
      # engine alive after the scheduler window starts another quote warmup
      # that cannot trade, can stall on closed-market quotes, and can race the
      # final API BUY-pause mutation. Monday's scheduler heartbeat remains the
      # authority that starts the next live engine.
      if ! stop_current_autotrade_engine \
          "$activation_trading_container_id" >>"$LOG_PATH" 2>&1; then
        echo "deploy=failed phase=stop-afterhours-guarded-engine safety=brakes-retained" >&2
        exit 1
      fi
      echo "activation_afterhours_engine=STOPPED source=completed-guarded-cycle" \
        >>"$LOG_PATH"
    fi
    if ! private_container_ids_unchanged \
        "$activation_trading_container_id" "$activation_scheduler_container_id"; then
      echo "deploy=failed phase=activate-staged-container-identity-changed safety=brakes-retained" >&2
      exit 1
    fi
    arm_activation_guard >>"$LOG_PATH" 2>&1
    write_current_activation_receipt release_ready \
      "$activation_trading_container_id" "$activation_scheduler_container_id" \
      >>"$LOG_PATH" 2>&1
  fi
  sudo rm -- "$durable_buy_brake_path"
  if [[ "$activate_staged" -eq 1 ]]; then
    if [[ -e "$durable_buy_brake_path" ]]; then
      echo "deploy=failed phase=release-durable-buy-brake safety=fail-closed" >&2
      exit 1
    fi
    echo "durable_buy_brake=RELEASED source=authoritative-file-removal" \
      >>"$LOG_PATH"
  else
    docker compose exec -T trading-api python -c '
import json,urllib.request
with urllib.request.urlopen("http://127.0.0.1:8200/api/gateway/status",timeout=30) as response:
    envelope=json.loads(response.read().decode("utf-8"))
payload=envelope.get("data",envelope) if isinstance(envelope,dict) else {}
if payload.get("durable_buy_brake_engaged") is not False:
    raise SystemExit("execution adapter did not confirm durable BUY brake release")
    ' >>"$LOG_PATH" 2>&1
  fi
  if [[ "$activate_staged" -eq 1 ]]; then
    if ! activation_receipt_matches_current release_ready \
        "$activation_trading_container_id" "$activation_scheduler_container_id"; then
      echo "deploy=failed phase=verify-activation-release-receipt safety=fail-closed" >&2
      exit 1
    fi
    echo "activation_audit=compact phase=post-cycle source=guarded-cycle+gateway+activation-receipt" \
      >>"$LOG_PATH"
    if ! private_container_ids_unchanged \
        "$activation_trading_container_id" "$activation_scheduler_container_id"; then
      echo "deploy=failed phase=post-start-container-identity-changed safety=brakes-retained" >&2
      exit 1
    fi
  fi
  if [[ "$activate_staged" -eq 0 && "$stage_owned_pause_at_start" -eq 0 ]]; then
    if [[ "$pause_was_present" -eq 0 ]]; then
      release_transient_deploy_pause >>"$LOG_PATH" 2>&1
      if [[ -e "$pause_path" || -e "$transient_pause_marker_path" ]]; then
        echo "deploy=failed phase=release-deploy-owned-pause safety=brakes-retained" >&2
        exit 1
      fi
    fi
    if ! scheduler_data_gate="$(current_scheduler_trading_data_gate)"; then
      echo "deploy=failed phase=resolve-current-trading-data-readiness safety=api-pause-retained" >&2
      capture_failed_scheduler_log >>"$LOG_PATH" 2>&1 || true
      exit 1
    fi
    if [[ "$scheduler_data_gate" == "not_ready" ]]; then
      set_current_new_buys_pause true public_trading_data_not_ready "" \
        linux_autotrade_scheduler >>"$LOG_PATH" 2>&1
      new_buys_pause_engaged=1
      echo "api_buy_pause=RETAINED source=linux_autotrade_scheduler reason=public_trading_data_not_ready" \
        >>"$LOG_PATH"
    else
      set_current_new_buys_pause false aws_deploy_verified \
        >>"$LOG_PATH" 2>&1
      new_buys_pause_engaged=0
      sleep 35
    fi
  fi
  # A Friday stage-only pause may be released by Monday 08:30 quick private
  # only after account, profile, universe, audit, and both BUY-brake gates pass.
  if [[ "$stage_owned_pause_at_start" -eq 1 ]] \
    && { [[ "$activate_staged" -eq 1 ]] \
      || { [[ "$MODE" == "quick" ]] && [[ "$SCOPE" == "private" ]]; }; }; then
    if [[ "$activate_staged" -eq 1 ]] \
      && ! private_container_ids_unchanged \
        "$activation_trading_container_id" "$activation_scheduler_container_id"; then
      echo "deploy=failed phase=activate-staged-container-identity-changed safety=brakes-retained" >&2
      exit 1
    fi
    release_stage_owned_pause >>"$LOG_PATH" 2>&1
    if [[ -e "$pause_path" || -e "$stage_only_pause_marker_path" ]]; then
      echo "deploy=failed phase=release-stage-owned-pause safety=brakes-retained" >&2
      exit 1
    fi
    if [[ "$activate_staged" -eq 1 ]] \
      && ! private_container_ids_unchanged \
        "$activation_trading_container_id" "$activation_scheduler_container_id"; then
      echo "deploy=failed phase=activate-staged-container-identity-changed safety=brakes-retained" >&2
      exit 1
    fi
    if [[ "$activate_staged" -eq 0 ]]; then
      set_current_new_buys_pause false aws_deploy_verified \
        >>"$LOG_PATH" 2>&1
      new_buys_pause_engaged=0
      write_current_activation_receipt activated \
        "$activation_trading_container_id" "$activation_scheduler_container_id" \
        >>"$LOG_PATH" 2>&1
    else
      write_current_activation_receipt activated \
        "$activation_trading_container_id" "$activation_scheduler_container_id" \
        >>"$LOG_PATH" 2>&1
      # This is the key SIGKILL invariant: the unfinished guard disappears
      # immediately before the final API BUY authority is released. The
      # durable brake and stage-owned scheduler pause are already released,
      # but the API BUY pause remains the final fence until this point.
      clear_activation_guard
      set_current_new_buys_pause false aws_deploy_verified \
        "$activation_trading_container_id" >>"$LOG_PATH" 2>&1
      new_buys_pause_engaged=0
      if [[ -e "$durable_buy_brake_path" \
        || -e "$pause_path" \
        || -e "$stage_only_pause_marker_path" ]]; then
        echo "deploy=failed phase=verify-activation-brake-files-released safety=fail-closed" >&2
        exit 1
      fi
      echo "activation_brakes=RELEASED source=confirmed-mutations+file-state" \
        >>"$LOG_PATH"
      if ! wait_for_scheduler_active_observation \
          "$activation_trading_container_id" >>"$LOG_PATH" 2>&1; then
        set_current_new_buys_pause true aws_activate_staged_observation_failed \
          "$activation_trading_container_id" >>"$LOG_PATH" 2>&1 || true
        new_buys_pause_engaged=1
        engage_file_brake "$durable_buy_brake_path"
        claim_stage_only_pause
        echo "deploy=failed phase=verify-scheduler-active-observation safety=fail-closed" >&2
        exit 1
      fi
    fi
  fi
fi

if [[ "$activate_staged" -eq 0 ]]; then
  if ! run_final_live_audit; then
    exit 1
  fi
else
  if ! private_container_ids_unchanged \
      "$activation_trading_container_id" "$activation_scheduler_container_id"; then
    echo "deploy=failed phase=final-activation-container-identity safety=fail-closed" >&2
    exit 1
  fi
  echo "KSTOCK activation audit=OK ready=yes live-orders=yes source=bounded-deploy-gates"
fi

python3 scripts/kstock_memory_pool.py --runtime --before "$LOG_PATH.memory.before.json" \
  --output "$LOG_PATH.memory.after.json" >>"$LOG_PATH" 2>&1

rm -f -- "$rollback_retry_marker_path"
if [[ -z "${KSTOCK_SOURCE_HANDOFF_EVIDENCE_DIR:-}" \
  && -f "$backup_path/retired-public-research.json" ]]; then
  python3 scripts/retire_public_research_service.py finalize \
    --project-root "$PROJECT_ROOT" --backup "$backup_path" >>"$LOG_PATH" 2>&1
fi
commit_completed_deployment
cleanup_legacy_runtime_debug >>"$LOG_PATH" 2>&1 || true
cleanup_longterm_review_log >>"$LOG_PATH" 2>&1 || true
cleanup_order_attempt_log >>"$LOG_PATH" 2>&1 || true
if ! cleanup_docker_artifacts_after_success >>"$LOG_PATH" 2>&1; then
  echo "docker_artifact_cleanup=warning log=$LOG_PATH" >&2
fi
echo "deploy=${MODE} scope=${SCOPE} result=ok backup=$backup_path log=$LOG_PATH"
