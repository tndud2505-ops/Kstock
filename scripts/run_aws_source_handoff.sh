#!/usr/bin/env bash
set -euo pipefail

BUNDLE_PATH="${1:-}"
TARGET_REF="${2:-}"
MODE="${3:-}"
LIVE_REQUIREMENT=""
EXPECTED_TARGET_COMMIT=""
ADOPT_DURABLE_BUY_BRAKE=0
RESTAGE_OWNED_STAGE_BRAKES=0
RESUME_OWNED_FULL_BRAKES=0
ALLOW_DEGRADED_PUBLIC_SCHEDULER=0
RECOVER_STOPPED_PRIVATE=0
NO_AUTO_ACTIVATE=0
REFRESH_PUBLIC_DATA=0

if [[ -z "$BUNDLE_PATH" || -z "$TARGET_REF" ]]; then
  echo "Usage: $0 BUNDLE_PATH TARGET_REF {full|stage-only} [--require-live-orders] [--expected-target-commit=SHA] [--adopt-durable-buy-brake] [--restage-owned-stage-brakes] [--resume-owned-full-brakes] [--allow-degraded-public-scheduler] [--recover-stopped-private] [--no-auto-activate (stage-only)] [--refresh-public-data (full)]" >&2
  exit 2
fi
if [[ "$MODE" != "full" && "$MODE" != "stage-only" ]]; then
  echo "Source handoff supports only full or stage-only four-service deployment." >&2
  exit 2
fi
for option in "${@:4}"; do
  case "$option" in
    --require-live-orders)
      LIVE_REQUIREMENT="$option"
      ;;
    --expected-target-commit=*)
      EXPECTED_TARGET_COMMIT="${option#*=}"
      ;;
    --adopt-durable-buy-brake)
      ADOPT_DURABLE_BUY_BRAKE=1
      ;;
    --restage-owned-stage-brakes)
      RESTAGE_OWNED_STAGE_BRAKES=1
      ;;
    --resume-owned-full-brakes)
      RESUME_OWNED_FULL_BRAKES=1
      ;;
    --allow-degraded-public-scheduler)
      ALLOW_DEGRADED_PUBLIC_SCHEDULER=1
      ;;
    --recover-stopped-private)
      RECOVER_STOPPED_PRIVATE=1
      ;;
    --no-auto-activate)
      NO_AUTO_ACTIVATE=1
      ;;
    --refresh-public-data)
      REFRESH_PUBLIC_DATA=1
      ;;
    *)
      echo "Unknown option: $option" >&2
      exit 2
      ;;
  esac
done
if [[ "$REFRESH_PUBLIC_DATA" -eq 1 && "$MODE" != "full" ]]; then
  echo "--refresh-public-data requires full mode." >&2
  exit 2
fi
if [[ "$NO_AUTO_ACTIVATE" -eq 1 && "$MODE" != "stage-only" ]]; then
  echo "--no-auto-activate requires stage-only mode." >&2
  exit 2
fi
if [[ "$MODE" == "stage-only" && -n "$LIVE_REQUIREMENT" ]]; then
  echo "stage-only does not accept a live-order requirement." >&2
  exit 2
fi
if [[ "$RESTAGE_OWNED_STAGE_BRAKES" -eq 1 \
  && ( "$MODE" != "stage-only" || "$ADOPT_DURABLE_BUY_BRAKE" -eq 1 ) ]]; then
  echo "Owned stage-brake restaging is stage-only and mutually exclusive with direct adoption." >&2
  exit 2
fi
if [[ "$RESUME_OWNED_FULL_BRAKES" -eq 1 \
  && ( "$MODE" != "full" \
    || "$ADOPT_DURABLE_BUY_BRAKE" -eq 1 \
    || "$RESTAGE_OWNED_STAGE_BRAKES" -eq 1 ) ]]; then
  echo "Owned full-brake resume requires full mode and is mutually exclusive with other adoption paths." >&2
  exit 2
fi
if [[ "$ALLOW_DEGRADED_PUBLIC_SCHEDULER" -eq 1 \
  && "$ADOPT_DURABLE_BUY_BRAKE" -ne 1 \
  && "$RESTAGE_OWNED_STAGE_BRAKES" -ne 1 ]]; then
  echo "Degraded public-scheduler recovery requires owned durable BUY-brake adoption." >&2
  exit 2
fi
if [[ "$RECOVER_STOPPED_PRIVATE" -eq 1 \
  && ( "$MODE" != "stage-only" || "$RESTAGE_OWNED_STAGE_BRAKES" -ne 1 ) ]]; then
  echo "Stopped-private recovery requires stage-only with owned stage-brake restaging." >&2
  exit 2
fi
if [[ -n "$EXPECTED_TARGET_COMMIT" \
  && ! "$EXPECTED_TARGET_COMMIT" =~ ^[0-9a-f]{40}$ ]]; then
  echo "Expected target commit must be a full lowercase SHA-1." >&2
  exit 2
fi

if [[ -n "${KSTOCK_SOURCE_HANDOFF_PROJECT_ROOT:-}" ]]; then
  PROJECT_ROOT="$(readlink -f -- "$KSTOCK_SOURCE_HANDOFF_PROJECT_ROOT")"
  [[ -d "$PROJECT_ROOT" && ! -L "$KSTOCK_SOURCE_HANDOFF_PROJECT_ROOT" ]] || {
    echo "Source handoff refused: explicit project root is invalid." >&2
    exit 1
  }
else
  PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
fi
cd "$PROJECT_ROOT"
CONFIG_HOME="${KSTOCK_CONFIG_HOME:-${XDG_CONFIG_HOME:-$HOME/.config}/kstock}"
RUNTIME_ENV_FILE="${KSTOCK_RUNTIME_ENV_FILE:-$CONFIG_HOME/runtime.env}"
authority_env_path="$PROJECT_ROOT/kiwoom.rest.execution.allowlist.env"
prebuild_tag_restore_marker="$PROJECT_ROOT/tmp/prebuild_image_tag_restore.required"
[[ -f "$RUNTIME_ENV_FILE" ]] || {
  echo "Missing runtime env: $RUNTIME_ENV_FILE" >&2
  exit 1
}
[[ -f "$authority_env_path" && ! -L "$authority_env_path" ]] || {
  echo "Missing execution allowlist authority env: $authority_env_path" >&2
  exit 1
}
[[ ! -e "$prebuild_tag_restore_marker" ]] || {
  echo "Source handoff refused: prior service image-tag restoration is unresolved." >&2
  exit 1
}
invocation_compose_files="${COMPOSE_FILE:-}"
invocation_pool_requirement="${KSTOCK_DEPLOY_REQUIRE_MEMORY_POOL:-0}"
set -a
# shellcheck disable=SC1090
source "$RUNTIME_ENV_FILE"
set +a
# A reviewed process override takes precedence over persistent boot selection.
# Keep the old files untouched until the child proves the installed pool.
if [[ -n "$invocation_compose_files" ]]; then
  export COMPOSE_FILE="$invocation_compose_files"
fi
if [[ "$invocation_pool_requirement" == "1" ]]; then
  export KSTOCK_DEPLOY_REQUIRE_MEMORY_POOL=1
fi

command -v flock >/dev/null 2>&1 || {
  echo "Source handoff requires flock." >&2
  exit 1
}
exec {handoff_lock_fd}>"$PROJECT_ROOT/tmp/aws_source_handoff.lock"
flock -n "$handoff_lock_fd" || {
  echo "Source handoff refused: another handoff is running." >&2
  exit 1
}
deploy_lock_path="$PROJECT_ROOT/tmp/aws_deploy_harness.lock"
if [[ "${KSTOCK_DEPLOY_LOCK_FD:-}" =~ ^[0-9]+$ ]] \
  && [[ -e "/proc/$$/fd/$KSTOCK_DEPLOY_LOCK_FD" ]]; then
  deploy_lock_fd="$KSTOCK_DEPLOY_LOCK_FD"
  inherited_deploy_lock_path="$(readlink -f -- "/proc/$$/fd/$deploy_lock_fd")"
  [[ "$inherited_deploy_lock_path" == "$(readlink -f -- "$deploy_lock_path")" ]] || {
    echo "Source handoff refused: inherited deployment lock does not match." >&2
    exit 1
  }
  flock -n "$deploy_lock_fd" || {
    echo "Source handoff refused: inherited deployment lock is not held." >&2
    exit 1
  }
else
  exec {deploy_lock_fd}>"$deploy_lock_path"
  flock -n "$deploy_lock_fd" || {
    echo "Source handoff refused: deployment harness is already running." >&2
    exit 1
  }
fi
export KSTOCK_DEPLOY_LOCK_FD="$deploy_lock_fd"
runtime_recreation_lock_path="$PROJECT_ROOT/tmp/aws_runtime_recreation.lock"
exec {runtime_recreation_lock_fd}>"$runtime_recreation_lock_path"
flock -n "$runtime_recreation_lock_fd" || {
  echo "Source handoff refused: another runtime recreation path is running." >&2
  exit 1
}
export KSTOCK_RUNTIME_RECREATION_LOCK_FD="$runtime_recreation_lock_fd"
[[ ! -e "$prebuild_tag_restore_marker" ]] || {
  echo "Source handoff refused: service image-tag restoration became unresolved." >&2
  exit 1
}

case "$BUNDLE_PATH" in
  /tmp/kstock-*.bundle) ;;
  *)
    echo "Source handoff accepts only /tmp/kstock-*.bundle." >&2
    exit 1
    ;;
esac
if [[ "${KSTOCK_SOURCE_HANDOFF_BUNDLE_FD:-}" =~ ^[0-9]+$ ]] \
  && [[ -e "/proc/$$/fd/$KSTOCK_SOURCE_HANDOFF_BUNDLE_FD" ]]; then
  resolved_bundle="/proc/$$/fd/$KSTOCK_SOURCE_HANDOFF_BUNDLE_FD"
  [[ -f "$resolved_bundle" ]] || {
    echo "Source handoff inherited bundle descriptor is not a regular file." >&2
    exit 1
  }
else
  resolved_bundle="$(readlink -f -- "$BUNDLE_PATH")"
  [[ -f "$resolved_bundle" && ! -L "$BUNDLE_PATH" ]] || {
    echo "Source handoff bundle must be a regular non-symlink file." >&2
    exit 1
  }
fi
[[ "$(stat -c '%U' "$resolved_bundle")" == "$(id -un)" ]] || {
  echo "Source handoff bundle must be owned by the deploy user." >&2
  exit 1
}

scope=(
  .
  ':(exclude)docs'
  ':(exclude).workbench'
  ':(exclude)tests'
  ':(exclude)public-web/public/data'
)
git diff --quiet -- "${scope[@]}"   && git diff --cached --quiet HEAD -- "${scope[@]}" || {
    echo "Source handoff refused: execution source is dirty." >&2
    exit 1
}
if git ls-files --others --exclude-standard -- "${scope[@]}" | grep -q .; then
  echo "Source handoff refused: untracked execution source exists." >&2
  exit 1
fi

current_commit="$(git rev-parse HEAD)"
[[ "$current_commit" =~ ^[0-9a-f]{40}$ ]] || {
  echo "Source handoff refused: current HEAD is invalid." >&2
  exit 1
}
production_branch="main"
previous_main_commit="$(git rev-parse "refs/heads/$production_branch")"
[[ "$previous_main_commit" == "$current_commit" ]] || {
  echo "Source handoff refused: detached HEAD and local main do not identify the same deployed commit." >&2
  exit 1
}

degraded_public_scheduler_is_safe() {
  local service="$1" container="$2" health="$3"
  [[ "$ALLOW_DEGRADED_PUBLIC_SCHEDULER" -eq 1 \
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

authenticated_trading_scheduler_health_is_safe() {
  local service="$1" container="$2" health="$3" attempt
  [[ "$service" == "trading-scheduler" && "$health" == "unhealthy" ]] || return 1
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
        headers={"Accept": "application/json", "User-Agent": "kstock-source-handoff/1"},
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

current_runtime_health_is_acceptable() {
  local service="$1" container="$2" health="$3"
  [[ "$health" == "healthy" ]] \
    || degraded_public_scheduler_is_safe "$service" "$container" "$health" \
    || authenticated_trading_scheduler_health_is_safe "$service" "$container" "$health"
}

compose_service_container_id() {
  local service="$1" candidate oneoff container_number selected=""
  while IFS= read -r candidate; do
    [[ -n "$candidate" ]] || continue
    oneoff="$(docker inspect --format '{{index .Config.Labels "com.docker.compose.oneoff"}}' "$candidate" 2>/dev/null || true)"
    container_number="$(docker inspect --format '{{index .Config.Labels "com.docker.compose.container-number"}}' "$candidate" 2>/dev/null || true)"
    if [[ "${oneoff,,}" == "false" && "$container_number" == "1" ]]; then
      [[ -z "$selected" ]] || return 1
      selected="$candidate"
    fi
  done < <(docker compose ps -aq "$service" 2>/dev/null || true)
  [[ -n "$selected" ]] || return 1
  printf '%s\n' "$selected"
}

read_handoff_embedded_revision() {
  local service="$1" container="$2" status="$3"
  if [[ "$status" == "running" ]]; then
    docker exec -i "$container" sh -c "tr -d '[:space:]' < /opt/kstock/source-commit"
    return
  fi
  [[ "$RECOVER_STOPPED_PRIVATE" -eq 1 \
    && "$status" == "exited" \
    && ( "$service" == "trading-api" || "$service" == "trading-scheduler" ) ]] \
    || return 1
  docker cp "$container:/opt/kstock/source-commit" - \
    | tar --extract --to-stdout --file=- source-commit \
    | tr -d '[:space:]'
}

configured_private_commit="$(
  sed -n 's/^KIWOOM_REST_TRADING_COMMIT_HASH=//p' \
    "$PROJECT_ROOT/kiwoom.rest.execution.env" | head -n 1
)"
recovery_private_revision=""

declare -A current_runtime_revisions=()
for service in public-api trading-api morning-pipeline trading-scheduler; do
  container="$(compose_service_container_id "$service" || true)"
  [[ -n "$container" ]] || {
    echo "Source handoff refused: $service primary container is missing." >&2
    exit 1
  }
  revision="$(docker inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$container")"
  status="$(docker inspect --format '{{.State.Status}}' "$container")"
  embedded_revision="$(read_handoff_embedded_revision "$service" "$container" "$status")"
  image_id="$(docker inspect --format '{{.Image}}' "$container")"
  health="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$container")"
  if [[ "$RECOVER_STOPPED_PRIVATE" -eq 1 \
    && ( "$service" == "trading-api" || "$service" == "trading-scheduler" ) ]]; then
    [[ "$status" == "exited" \
      && "$revision" =~ ^[0-9a-f]{40}$ \
      && "$embedded_revision" == "$revision" \
      && "$revision" == "$configured_private_commit" ]] || {
      echo "Source handoff refused: stopped $service recovery identity is invalid." >&2
      exit 1
    }
    if [[ -z "$recovery_private_revision" ]]; then
      recovery_private_revision="$revision"
    elif [[ "$revision" != "$recovery_private_revision" ]]; then
      echo "Source handoff refused: stopped private services contain mixed revisions." >&2
      exit 1
    fi
  else
  [[ "$revision" =~ ^[0-9a-f]{40}$ ]] || {
    echo "Source handoff refused: $service revision is invalid." >&2
    exit 1
  }
  [[ "$embedded_revision" == "$revision" ]] \
    && current_runtime_health_is_acceptable "$service" "$container" "$health" || {
    echo "Source handoff refused: $service runtime identity or health is invalid." >&2
    exit 1
  }
  current_runtime_revisions["$service"]="$revision"
  fi
  docker image inspect "$image_id" >/dev/null || {
    echo "Source handoff refused: $service image is unavailable for rollback." >&2
    exit 1
  }
done

git bundle verify "$resolved_bundle" >/dev/null
git fetch --quiet "$resolved_bundle" "$TARGET_REF"
target_commit="$(git rev-parse 'FETCH_HEAD^{commit}')"
[[ "$target_commit" =~ ^[0-9a-f]{40}$ ]] || {
  echo "Source handoff refused: target commit is invalid." >&2
  exit 1
}
if [[ -n "$EXPECTED_TARGET_COMMIT" \
  && "$target_commit" != "$EXPECTED_TARGET_COMMIT" ]]; then
  echo "Source handoff refused: bundle target differs from the expected commit." >&2
  exit 1
fi
git merge-base --is-ancestor "$current_commit" "$target_commit" || {
  echo "Source handoff refused: target is not a fast-forward descendant." >&2
  exit 1
}
git merge-base --is-ancestor "$previous_main_commit" "$target_commit" || {
  echo "Source handoff refused: target is not a fast-forward production main update." >&2
  exit 1
}
for service in "${!current_runtime_revisions[@]}"; do
  revision="${current_runtime_revisions[$service]}"
  # The public-only publisher keeps its projection objects in its import.git,
  # outside main ancestry. Execute the validator sealed in this exact target,
  # since the old checkout need not contain the updated admission code yet.
  git merge-base --is-ancestor "$revision" "$target_commit" 2>/dev/null || {
    [[ "$service" == "morning-pipeline" ]] \
      && projection_validator="$(git show "$target_commit:scripts/aws_public_source_snapshot.py")" \
      && python3 -c "$projection_validator" --verify-runtime-projection "$revision" "$target_commit"
  } || {
    echo "Source handoff refused: $service revision is not an ancestor of the target." >&2
    exit 1
  }
done

# Probe broker reads before owning brakes or stopping either engine. This uses
# the current image's adapter without acquiring runtime ownership or writing
# account/order stores. The frozen target reconciliation below remains mandatory.
if [[ "$RECOVER_STOPPED_PRIVATE" -eq 0 ]]; then
  preflight_container="$(compose_service_container_id trading-api)"
  account_preflight_source="$(git show "$target_commit:scripts/enrich_private_handoff_history.py")"
  if ! timeout --kill-after=5s 55s docker exec -i "$preflight_container" python -c \
      '__file__="scripts/enrich_private_handoff_history.py"; import sys; exec(compile(sys.stdin.read(), __file__, "exec"))' \
      "${current_runtime_revisions[trading-api]}" --read-only-preflight <<<"$account_preflight_source"; then
    echo "Source handoff refused: read-only broker preflight failed before brakes." >&2
    exit 1
  fi
fi
checkout_source_preserving_public_data() {
  local destination="$1"
  # Generated files are runtime-owned, including files also tracked by Git.
  # Keep their directory/inodes intact for existing Docker bind mounts. Restore
  # source before resetting the index so removed source paths are removed too.
  git checkout --quiet --detach HEAD || return 1
  git restore --source="$destination" --staged --worktree -- \
    . ':(exclude)public-web/public/data' || return 1
  git reset --quiet --mixed "$destination" || return 1
}

pause_path="$PROJECT_ROOT/tmp/linux_autotrade.paused"
deploy_pause_marker="$PROJECT_ROOT/tmp/linux_autotrade.paused.deploy-owned"
stage_pause_marker="$PROJECT_ROOT/tmp/linux_autotrade.paused.stage-only-owned"
if [[ "$MODE" == "stage-only" ]]; then
  pause_marker="$stage_pause_marker"
  pause_token_prefix="kstock-stage-only-pause-v1"
else
  pause_marker="$deploy_pause_marker"
  pause_token_prefix="kstock-deploy-pause-v1"
fi
durable_brake="$PROJECT_ROOT/tmp/live_new_buys.paused"
durable_adoption_marker="$PROJECT_ROOT/tmp/live_new_buys.paused.source-handoff-owned"
durable_adoption_token=""
if [[ "$RESTAGE_OWNED_STAGE_BRAKES" -eq 1 ]]; then
  [[ -f "$pause_path" && ! -L "$pause_path" \
    && -f "$stage_pause_marker" && ! -L "$stage_pause_marker" \
    && ! -e "$deploy_pause_marker" && ! -L "$deploy_pause_marker" \
    && "$(stat -c '%U' "$pause_path")" == "$(id -un)" \
    && "$(stat -c '%U' "$stage_pause_marker")" == "$(id -un)" \
    && -s "$pause_path" ]] \
    && cmp -s "$pause_path" "$stage_pause_marker" \
    && grep -Eq '^kstock-stage-only-pause-v1:[0-9a-f]{40}:[0-9]{8}T[0-9]{6}Z$' "$pause_path" || {
      echo "Source handoff refused: existing stage-only brake provenance is invalid." >&2
      exit 1
    }
elif [[ "$RESUME_OWNED_FULL_BRAKES" -eq 1 ]]; then
  [[ -f "$pause_path" && ! -L "$pause_path" \
    && -f "$deploy_pause_marker" && ! -L "$deploy_pause_marker" \
    && ! -e "$stage_pause_marker" && ! -L "$stage_pause_marker" \
    && "$(stat -c '%U' "$pause_path")" == "$(id -un)" \
    && "$(stat -c '%U' "$deploy_pause_marker")" == "$(id -un)" \
    && -s "$pause_path" ]] \
    && cmp -s "$pause_path" "$deploy_pause_marker" \
    && grep -Eq '^kstock-deploy-pause-v1:[0-9a-f]{40}:[0-9]{8}T[0-9]{6}Z$' "$pause_path" || {
      echo "Source handoff refused: existing full deploy-brake provenance is invalid." >&2
      exit 1
    }
else
  [[ ! -e "$pause_path" && ! -L "$pause_path" \
    && ! -e "$deploy_pause_marker" && ! -L "$deploy_pause_marker" \
    && ! -e "$stage_pause_marker" && ! -L "$stage_pause_marker" ]] || {
      echo "Source handoff refused: a manual or prior scheduler brake already exists." >&2
      exit 1
    }
fi
retire_owned_adoption_marker() {
  local marker_path="$1" expected_token="$2" retired_path="$3"
  python3 - "$marker_path" "$expected_token" "$retired_path" <<'PY'
import ctypes
import errno
import os
import stat
import sys

marker_path, expected_token, retired_path = sys.argv[1:]
libc = ctypes.CDLL(None, use_errno=True)
renameat2 = libc.renameat2
renameat2.argtypes = [
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.c_uint,
]
renameat2.restype = ctypes.c_int
AT_FDCWD = -100
RENAME_NOREPLACE = 1


def rename_noreplace(source: str, target: str) -> None:
    result = renameat2(
        AT_FDCWD,
        os.fsencode(source),
        AT_FDCWD,
        os.fsencode(target),
        RENAME_NOREPLACE,
    )
    if result != 0:
        error_number = ctypes.get_errno()
        raise OSError(error_number, os.strerror(error_number), source, target)


if os.path.lexists(retired_path):
    raise SystemExit("refused: adoption-marker retirement target already exists")
try:
    rename_noreplace(marker_path, retired_path)
except FileNotFoundError:
    raise SystemExit("refused: adoption marker disappeared before retirement")

valid = False
try:
    marker_stat = os.lstat(retired_path)
    valid = (
        stat.S_ISREG(marker_stat.st_mode)
        and marker_stat.st_uid == os.getuid()
        and open(retired_path, "r", encoding="utf-8").read().strip()
        == expected_token
    )
except (OSError, UnicodeError):
    valid = False

if valid:
    print(f"source_handoff=adoption_marker_retired evidence={retired_path}")
    raise SystemExit(0)

try:
    rename_noreplace(retired_path, marker_path)
except OSError as exc:
    if exc.errno == errno.EEXIST:
        raise SystemExit(
            "refused: foreign adoption marker retained and active marker changed"
        )
    raise
raise SystemExit("refused: adoption marker changed before retirement and was restored")
PY
}

restore_retired_durable_adoption_marker() {
  python3 - "$PROJECT_ROOT/tmp" "$durable_brake" "$durable_adoption_marker" <<'PY'
import os
import re
import stat
import sys

tmp_root, brake_path, marker_path = sys.argv[1:]
token_pattern = re.compile(
    rb"kstock-source-handoff-durable-v1:[0-9a-f]{40}:[0-9]{8}T[0-9]{6}Z\n?"
)


def regular_owned(path: str) -> bool:
    try:
        observed = os.lstat(path)
    except FileNotFoundError:
        return False
    return stat.S_ISREG(observed.st_mode) and observed.st_uid == os.getuid()


root_stat = os.lstat(tmp_root)
if (
    not stat.S_ISDIR(root_stat.st_mode)
    or root_stat.st_uid not in {0, os.getuid()}
):
    raise SystemExit("refused: source-handoff evidence root is invalid")
if not regular_owned(brake_path):
    raise SystemExit("refused: durable BUY brake is not an owned regular file")
brake_bytes = open(brake_path, "rb").read()
if token_pattern.fullmatch(brake_bytes) is None:
    raise SystemExit("refused: durable BUY brake token is invalid")
if os.path.lexists(marker_path):
    if regular_owned(marker_path) and open(marker_path, "rb").read() == brake_bytes:
        print(f"source_handoff=active_adoption_reused evidence={marker_path}")
        raise SystemExit(0)
    raise SystemExit("refused: active durable adoption marker already exists")

matching_evidence: list[str] = []
for entry in os.scandir(tmp_root):
    if not entry.name.startswith("source-handoff.") or not entry.is_dir(follow_symlinks=False):
        continue
    candidate = os.path.join(entry.path, "durable_adoption_marker.retired")
    if not regular_owned(candidate):
        continue
    try:
        if open(candidate, "rb").read() == brake_bytes:
            matching_evidence.append(candidate)
    except OSError:
        continue
if not matching_evidence:
    raise SystemExit(
        "refused: exact retired durable adoption evidence is missing"
    )
matching_evidence.sort()

flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
if hasattr(os, "O_NOFOLLOW"):
    flags |= os.O_NOFOLLOW
descriptor = os.open(marker_path, flags, 0o600)
try:
    os.write(descriptor, brake_bytes)
    os.fsync(descriptor)
finally:
    os.close(descriptor)
if not regular_owned(marker_path) or open(marker_path, "rb").read() != brake_bytes:
    raise SystemExit("refused: restored durable adoption marker failed verification")
print(f"source_handoff=retired_adoption_restored evidence={matching_evidence[-1]}")
PY
}

upgrade_empty_owned_stage_brake_for_restage() {
  python3 - \
    "$PROJECT_ROOT/tmp" \
    "$durable_brake" \
    "$durable_adoption_marker" \
    "$pause_path" \
    "$stage_pause_marker" \
    "$target_commit" <<'PY'
from datetime import datetime, timezone
import os
import re
import stat
import sys

tmp_root, brake_path, marker_path, pause_path, stage_path, target_commit = sys.argv[1:]
stage_pattern = re.compile(
    rb"kstock-stage-only-pause-v1:([0-9a-f]{40}):[0-9]{8}T[0-9]{6}Z\n?"
)
durable_pattern = re.compile(
    rb"kstock-source-handoff-durable-v1:[0-9a-f]{40}:[0-9]{8}T[0-9]{6}Z\n?"
)


def owned_regular(path: str) -> os.stat_result:
    observed = os.lstat(path)
    if not stat.S_ISREG(observed.st_mode) or observed.st_uid != os.getuid():
        raise SystemExit(f"refused: owned stage-brake path is invalid: {path}")
    return observed


brake_stat = owned_regular(brake_path)
owned_regular(pause_path)
owned_regular(stage_path)
pause_bytes = open(pause_path, "rb").read()
if pause_bytes != open(stage_path, "rb").read():
    raise SystemExit("refused: stage-only brake provenance changed during restage")
stage_match = stage_pattern.fullmatch(pause_bytes)
if stage_match is None:
    raise SystemExit("refused: stage-only brake token is invalid during restage")
if brake_stat.st_size != 0:
    raise SystemExit("refused: non-empty durable brake has no adoption evidence")

evidence_matches = []
for entry in os.scandir(tmp_root):
    if not entry.name.startswith("source-handoff.") or not entry.is_dir(follow_symlinks=False):
        continue
    evidence_pause = os.path.join(entry.path, "pause-token")
    evidence_target = os.path.join(entry.path, "target-commit")
    try:
        if (
            open(evidence_pause, "rb").read() == pause_bytes
            and open(evidence_target, "r", encoding="ascii").read().strip()
            == stage_match.group(1).decode("ascii")
        ):
            evidence_matches.append(entry.path)
    except (FileNotFoundError, OSError, UnicodeError):
        continue
if not evidence_matches:
    raise SystemExit("refused: exact empty stage-brake handoff evidence is missing")

stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
token = f"kstock-source-handoff-durable-v1:{target_commit}:{stamp}\n".encode("ascii")
if durable_pattern.fullmatch(token) is None:
    raise SystemExit("refused: generated durable adoption token is invalid")
flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
if hasattr(os, "O_NOFOLLOW"):
    flags |= os.O_NOFOLLOW
try:
    descriptor = os.open(marker_path, flags, 0o600)
except FileExistsError:
    marker_bytes = open(marker_path, "rb").read()
    marker_match = durable_pattern.fullmatch(marker_bytes)
    if (
        marker_match is None
        or marker_bytes.split(b":", 2)[1].decode("ascii") != target_commit
    ):
        raise SystemExit("refused: active durable adoption marker is invalid")
    token = marker_bytes
else:
    try:
        os.write(descriptor, token)
        os.fsync(descriptor)
    finally:
        os.close(descriptor)

current_brake_stat = owned_regular(brake_path)
if (
    current_brake_stat.st_dev != brake_stat.st_dev
    or current_brake_stat.st_ino != brake_stat.st_ino
    or current_brake_stat.st_size != 0
):
    raise SystemExit("refused: empty durable brake changed during provenance upgrade")
temporary_path = os.path.join(tmp_root, f".durable-brake-upgrade.{os.getpid()}")
temporary_flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
if hasattr(os, "O_NOFOLLOW"):
    temporary_flags |= os.O_NOFOLLOW
descriptor = os.open(temporary_path, temporary_flags, 0o600)
try:
    os.write(descriptor, token)
    os.fsync(descriptor)
finally:
    os.close(descriptor)
os.replace(temporary_path, brake_path)
if open(brake_path, "rb").read() != open(marker_path, "rb").read():
    raise SystemExit("refused: durable brake provenance upgrade did not persist")
print(f"source_handoff=empty_stage_brake_upgraded evidence={sorted(evidence_matches)[-1]}")
PY
}

upgrade_empty_owned_full_brake_for_resume() {
  python3 - \
    "$PROJECT_ROOT/tmp" \
    "$durable_brake" \
    "$durable_adoption_marker" \
    "$pause_path" \
    "$deploy_pause_marker" \
    "$target_commit" <<'PY'
from datetime import datetime, timezone
import os
import re
import stat
import sys

tmp_root, brake_path, marker_path, pause_path, deploy_path, target_commit = sys.argv[1:]
deploy_pattern = re.compile(
    rb"kstock-deploy-pause-v1:([0-9a-f]{40}):[0-9]{8}T[0-9]{6}Z\n?"
)
durable_pattern = re.compile(
    rb"kstock-source-handoff-durable-v1:[0-9a-f]{40}:[0-9]{8}T[0-9]{6}Z\n?"
)


def owned_regular(path: str) -> os.stat_result:
    observed = os.lstat(path)
    if not stat.S_ISREG(observed.st_mode) or observed.st_uid != os.getuid():
        raise SystemExit(f"refused: owned full-brake path is invalid: {path}")
    return observed


brake_stat = owned_regular(brake_path)
owned_regular(pause_path)
owned_regular(deploy_path)
pause_bytes = open(pause_path, "rb").read()
if pause_bytes != open(deploy_path, "rb").read():
    raise SystemExit("refused: full deploy-brake provenance changed during resume")
deploy_match = deploy_pattern.fullmatch(pause_bytes)
if deploy_match is None:
    raise SystemExit("refused: full deploy-brake token is invalid during resume")
if brake_stat.st_size != 0:
    raise SystemExit("refused: non-empty durable brake has no adoption evidence")

evidence_matches = []
for entry in os.scandir(tmp_root):
    if not entry.name.startswith("source-handoff.") or not entry.is_dir(follow_symlinks=False):
        continue
    evidence_pause = os.path.join(entry.path, "pause-token")
    evidence_target = os.path.join(entry.path, "target-commit")
    try:
        if (
            open(evidence_pause, "rb").read() == pause_bytes
            and open(evidence_target, "r", encoding="ascii").read().strip()
            == deploy_match.group(1).decode("ascii")
        ):
            evidence_matches.append(entry.path)
    except (FileNotFoundError, OSError, UnicodeError):
        continue
if not evidence_matches:
    raise SystemExit("refused: exact empty full-brake handoff evidence is missing")

stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
token = f"kstock-source-handoff-durable-v1:{target_commit}:{stamp}\n".encode("ascii")
if durable_pattern.fullmatch(token) is None:
    raise SystemExit("refused: generated durable adoption token is invalid")
flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
if hasattr(os, "O_NOFOLLOW"):
    flags |= os.O_NOFOLLOW
descriptor = os.open(marker_path, flags, 0o600)
try:
    os.write(descriptor, token)
    os.fsync(descriptor)
finally:
    os.close(descriptor)

current_brake_stat = owned_regular(brake_path)
if (
    current_brake_stat.st_dev != brake_stat.st_dev
    or current_brake_stat.st_ino != brake_stat.st_ino
    or current_brake_stat.st_size != 0
):
    raise SystemExit("refused: empty full brake changed during provenance upgrade")
temporary_path = os.path.join(tmp_root, f".durable-full-brake-upgrade.{os.getpid()}")
temporary_flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
if hasattr(os, "O_NOFOLLOW"):
    temporary_flags |= os.O_NOFOLLOW
descriptor = os.open(temporary_path, temporary_flags, 0o600)
try:
    os.write(descriptor, token)
    os.fsync(descriptor)
finally:
    os.close(descriptor)
os.replace(temporary_path, brake_path)
if open(brake_path, "rb").read() != open(marker_path, "rb").read():
    raise SystemExit("refused: full-brake adoption token did not persist")
print(f"source_handoff=empty_full_brake_upgraded evidence={sorted(evidence_matches)[-1]}")
PY
}

if [[ "$RESTAGE_OWNED_STAGE_BRAKES" -eq 1 ]]; then
  if [[ -f "$durable_brake" && ! -s "$durable_brake" ]]; then
    upgrade_empty_owned_stage_brake_for_restage
  fi
  restore_retired_durable_adoption_marker
  ADOPT_DURABLE_BUY_BRAKE=1
fi
if [[ "$RESUME_OWNED_FULL_BRAKES" -eq 1 ]]; then
  if [[ -f "$durable_brake" && ! -s "$durable_brake" ]]; then
    upgrade_empty_owned_full_brake_for_resume
  fi
  restore_retired_durable_adoption_marker
  ADOPT_DURABLE_BUY_BRAKE=1
fi

if [[ "$ADOPT_DURABLE_BUY_BRAKE" -eq 1 ]]; then
  if ! [[ -f "$durable_brake" && ! -L "$durable_brake" \
    && -f "$durable_adoption_marker" && ! -L "$durable_adoption_marker" \
    && "$(stat -c '%U' "$durable_brake")" == "$(id -un)" \
    && "$(stat -c '%U' "$durable_adoption_marker")" == "$(id -un)" \
    && -s "$durable_brake" ]] \
    || ! cmp -s "$durable_brake" "$durable_adoption_marker" \
    || ! grep -q '^kstock-source-handoff-durable-v1:' "$durable_brake"; then
      echo "Source handoff refused: durable BUY-brake adoption provenance is invalid." >&2
      exit 1
  fi
  durable_adoption_token="$(tr -d '\r\n' <"$durable_adoption_marker")"
else
  [[ ! -e "$durable_brake" && ! -L "$durable_brake" \
    && ! -e "$durable_adoption_marker" && ! -L "$durable_adoption_marker" ]] || {
    echo "Source handoff refused: a manual or prior durable BUY brake already exists." >&2
    exit 1
  }
fi

claim_current_api_buy_pause() {
  docker compose exec -T trading-api python - "$durable_adoption_token" <<'PY'
import json
import sys
import urllib.request

token = sys.argv[1]
reason = f"aws_source_handoff_adoption:{token}"
source = "aws_source_handoff"
body = json.dumps(
    {"enabled": True, "reason": reason, "source": source}
).encode("utf-8")
request = urllib.request.Request(
    "http://127.0.0.1:8200/api/autotrade/new-buys-pause",
    data=body,
    headers={"Content-Type": "application/json"},
    method="POST",
)
with urllib.request.urlopen(request, timeout=30) as response:
    envelope = json.loads(response.read().decode("utf-8"))
payload = envelope.get("data", envelope) if isinstance(envelope, dict) else {}
if payload.get("new_buys_paused") is not True:
    raise SystemExit("trading API did not confirm adopted BUY pause")
if payload.get("new_buys_paused_reason") != reason:
    raise SystemExit("trading API BUY-pause reason does not match adoption token")
if payload.get("new_buys_paused_updated_by") != source:
    raise SystemExit("trading API BUY-pause owner does not match source handoff")
PY
}

if [[ "$ADOPT_DURABLE_BUY_BRAKE" -eq 1 ]]; then
  if [[ "$RECOVER_STOPPED_PRIVATE" -eq 1 ]]; then
    echo "source_handoff=api_buy_pause_deferred reason=trading_api_stopped"
  else
    claim_current_api_buy_pause
  fi
fi

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
handoff_dir="$PROJECT_ROOT/tmp/source-handoff.$stamp"
install -d -m 700 "$handoff_dir"
# A caller/SSH pipe may disappear during a long publication. Operational
# diagnostics must not deliver SIGPIPE between runtime and source commit.
(umask 077; set -o noclobber; : >"$handoff_dir/source-handoff.log")
exec >>"$handoff_dir/source-handoff.log" 2>&1
install -m 600 "$PROJECT_ROOT/kiwoom.rest.execution.env" "$handoff_dir/kiwoom.rest.execution.env"
install -m 600 "$authority_env_path" "$handoff_dir/kiwoom.rest.execution.allowlist.env"
if [[ "$ADOPT_DURABLE_BUY_BRAKE" -eq 1 ]]; then
  install -m 600 "$durable_brake" "$handoff_dir/adopted-durable-buy-brake"
fi
printf '%s\n' "$current_commit" >"$handoff_dir/previous-commit"
printf '%s\n' "$previous_main_commit" >"$handoff_dir/previous-main-commit"
printf '%s\n' "$target_commit" >"$handoff_dir/target-commit"
token="$pause_token_prefix:$target_commit:$stamp"
printf '%s\n' "$token" >"$handoff_dir/pause-token"
source_marker_tmp="$PROJECT_ROOT/tmp/.source-transition.$stamp.$$.tmp"
printf '%s\n' \
  "status=source_transition_in_progress" \
  "token=$token" \
  "previous_commit=$current_commit" \
  "target_commit=$target_commit" >"$source_marker_tmp"
chmod 600 "$source_marker_tmp"
mv -f -- "$source_marker_tmp" "$prebuild_tag_restore_marker"
export KSTOCK_SOURCE_HANDOFF_TOKEN="$token"
if [[ "$ALLOW_DEGRADED_PUBLIC_SCHEDULER" -eq 1 ]]; then
  export KSTOCK_SOURCE_HANDOFF_ALLOW_DEGRADED_PUBLIC_SCHEDULER=1
fi
if [[ "$RECOVER_STOPPED_PRIVATE" -eq 1 ]]; then
  export KSTOCK_SOURCE_HANDOFF_ALLOW_STOPPED_PRIVATE_RECOVERY=1
fi
install -m 600 "$handoff_dir/pause-token" "$pause_path"
install -m 600 "$handoff_dir/pause-token" "$pause_marker"
if [[ "$ADOPT_DURABLE_BUY_BRAKE" -eq 0 ]]; then
  install -m 600 /dev/null "$durable_brake"
fi

handoff_succeeded=0
child_deploy_completed=0
pause_current_new_buys() {
  docker compose exec -T trading-api python -c '
import json,urllib.request
body=json.dumps({"enabled":True,"reason":"aws_source_handoff_failure","source":"aws_source_handoff"}).encode("utf-8")
request=urllib.request.Request("http://127.0.0.1:8200/api/autotrade/new-buys-pause",data=body,headers={"Content-Type":"application/json"},method="POST")
with urllib.request.urlopen(request,timeout=30) as response:
    envelope=json.loads(response.read().decode("utf-8"))
payload=envelope.get("data",envelope) if isinstance(envelope,dict) else {}
if payload.get("new_buys_paused") is not True:
    raise SystemExit("trading API did not confirm source-handoff failure pause")
' >/dev/null 2>&1
}

write_source_failure_marker() {
  local status="$1" marker_tmp
  marker_tmp="$PROJECT_ROOT/tmp/.source-transition.$stamp.$$.tmp"
  printf '%s\n' \
    "status=$status" \
    "token=$token" \
    "previous_commit=$current_commit" \
    "target_commit=$target_commit" >"$marker_tmp"
  chmod 600 "$marker_tmp"
  mv -f -- "$marker_tmp" "$prebuild_tag_restore_marker"
}

source_marker_runtime_is_safe_to_clear() {
  [[ -f "$prebuild_tag_restore_marker" ]] || return 1
  grep -Eq '^status=(source_transition_in_progress|source_child_failed_runtime_restored)$' \
    "$prebuild_tag_restore_marker" \
    && grep -Fxq "token=$token" "$prebuild_tag_restore_marker" \
    && grep -Fxq "previous_commit=$current_commit" "$prebuild_tag_restore_marker" \
    && grep -Fxq "target_commit=$target_commit" "$prebuild_tag_restore_marker"
}

source_runtime_commit_is_recorded() {
  [[ -f "$prebuild_tag_restore_marker" && ! -L "$prebuild_tag_restore_marker" \
    && "$(stat -c '%U' "$prebuild_tag_restore_marker")" == "$(id -un)" ]] \
    && grep -Fxq 'status=source_runtime_committed' "$prebuild_tag_restore_marker" \
    && grep -Fxq "token=$token" "$prebuild_tag_restore_marker" \
    && grep -Fxq "previous_commit=$current_commit" "$prebuild_tag_restore_marker" \
    && grep -Fxq "target_commit=$target_commit" "$prebuild_tag_restore_marker"
}

restore_handoff() {
  exit_code=$?
  # The existing transition marker is the durable commit boundary. A child
  # interrupted after committing must never restore old source over new images.
  if source_runtime_commit_is_recorded; then
    child_deploy_completed=1
  fi
  printf 'source_handoff_exit=%s child_completed=%s succeeded=%s\n' \
    "$exit_code" "$child_deploy_completed" "$handoff_succeeded" \
    >>"$handoff_dir/result.log" || true
  if [[ "$handoff_succeeded" -eq 0 ]]; then
    install -m 600 "$handoff_dir/pause-token" "$pause_path" || true
    install -m 600 "$handoff_dir/pause-token" "$pause_marker" || true
    if [[ "$ADOPT_DURABLE_BUY_BRAKE" -eq 1 ]]; then
      install -m 600 "$handoff_dir/adopted-durable-buy-brake" "$durable_brake" || true
    else
      install -m 600 /dev/null "$durable_brake" || true
    fi
    pause_current_new_buys || true
    if [[ "$child_deploy_completed" -eq 1 ]]; then
      write_source_failure_marker source_postcheck_failed_target_retained || true
      echo "source_handoff=postcheck_failed target_retained=$target_commit brakes=engaged evidence=$handoff_dir" >&2
    else
      source_restored=1
      install -m 600 "$handoff_dir/kiwoom.rest.execution.env" \
        "$PROJECT_ROOT/kiwoom.rest.execution.env" || source_restored=0
      install -m 600 "$handoff_dir/kiwoom.rest.execution.allowlist.env" \
        "$authority_env_path" || source_restored=0
      checkout_source_preserving_public_data "$current_commit" || source_restored=0
      observed_main_commit="$(git rev-parse "refs/heads/$production_branch" 2>/dev/null || true)"
      if [[ "$observed_main_commit" == "$target_commit" ]]; then
        git update-ref "refs/heads/$production_branch" "$previous_main_commit" "$target_commit" \
          || source_restored=0
      elif [[ "$observed_main_commit" != "$previous_main_commit" ]]; then
        source_restored=0
      fi
      git checkout --quiet "$production_branch" || source_restored=0
      [[ "$(git rev-parse HEAD 2>/dev/null || true)" == "$current_commit" \
        && "$(git symbolic-ref --quiet --short HEAD 2>/dev/null || true)" == "$production_branch" ]] \
        || source_restored=0
      if [[ "$source_restored" -eq 1 ]] \
        && source_marker_runtime_is_safe_to_clear; then
        rm -f -- "$prebuild_tag_restore_marker"
      elif [[ "$source_restored" -eq 1 ]]; then
        source_restored=0
        if [[ ! -e "$prebuild_tag_restore_marker" ]]; then
          write_source_failure_marker source_runtime_marker_missing || true
        fi
        echo "source_handoff=runtime_recovery_marker_retained marker=$prebuild_tag_restore_marker" >&2
      else
        if source_marker_runtime_is_safe_to_clear \
          || [[ ! -e "$prebuild_tag_restore_marker" ]]; then
          write_source_failure_marker source_restore_required || true
        fi
      fi
      echo "source_handoff=failed previous_commit=$current_commit source_restored=$source_restored brakes=retained evidence=$handoff_dir" >&2
    fi
  fi
  trap - EXIT
  exit "$exit_code"
}
trap restore_handoff EXIT
trap 'exit 130' HUP INT TERM

python3 scripts/live_deploy_control.py rewrite-env-commit   --source-env-path "$PROJECT_ROOT/kiwoom.rest.execution.env"   --output-env-path "$PROJECT_ROOT/kiwoom.rest.execution.env"   --key KIWOOM_REST_TRADING_COMMIT_HASH   --commit "$target_commit"
python3 scripts/live_deploy_control.py rewrite-env-commit \
  --source-env-path "$authority_env_path" \
  --output-env-path "$authority_env_path" \
  --key KIWOOM_REST_TRADING_ALLOWLIST_SOURCE_COMMIT \
  --commit "$target_commit"
git checkout --quiet --detach "$current_commit"
checkout_source_preserving_public_data "$target_commit"
git update-ref "refs/heads/$production_branch" "$target_commit" "$previous_main_commit"
git checkout --quiet "$production_branch"
[[ "$(git rev-parse HEAD)" == "$target_commit" ]]
[[ "$(git symbolic-ref --quiet --short HEAD)" == "$production_branch" ]]

if [[ "$MODE" == "full" ]]; then
  KSTOCK_SOURCE_HANDOFF_EVIDENCE_DIR="$handoff_dir" \
    KSTOCK_DEPLOY_REFRESH_PUBLIC_DATA="$REFRESH_PUBLIC_DATA" \
    ./scripts/run_aws_deploy_harness.sh full "$LIVE_REQUIREMENT"
else
  stage_options=()
  [[ "$NO_AUTO_ACTIVATE" -eq 1 ]] && stage_options+=(--no-auto-activate)
  KSTOCK_SOURCE_HANDOFF_EVIDENCE_DIR="$handoff_dir" \
    ./scripts/run_aws_deploy_harness.sh stage-only "${stage_options[@]}"
fi
child_deploy_completed=1

[[ "$(git rev-parse HEAD)" == "$target_commit" ]]
source_runtime_commit_is_recorded
for service in public-api trading-api morning-pipeline trading-scheduler; do
  container="$(docker compose ps -q "$service")"
  revision="$(docker inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$container")"
  embedded_revision="$(docker exec -i "$container" sh -c "tr -d '[:space:]' < /opt/kstock/source-commit")"
  health="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$container")"
  [[ "$revision" == "$target_commit" ]] || {
    echo "Source handoff postcheck failed: $service revision mismatch." >&2
    exit 1
  }
  [[ "$embedded_revision" == "$target_commit" && "$health" == "healthy" ]] || {
    echo "Source handoff postcheck failed: $service runtime identity or health mismatch." >&2
    exit 1
  }
done
if [[ "$MODE" == "full" ]]; then
  [[ ! -e "$pause_path" && ! -L "$pause_path" \
    && ! -e "$deploy_pause_marker" && ! -L "$deploy_pause_marker" \
    && ! -e "$stage_pause_marker" && ! -L "$stage_pause_marker" \
    && ! -e "$durable_brake" && ! -L "$durable_brake" ]] || {
    echo "Source handoff postcheck failed: deployment brakes were not released." >&2
    exit 1
  }
else
  [[ -f "$pause_path" \
    && -f "$stage_pause_marker" \
    && ! -e "$deploy_pause_marker" && ! -L "$deploy_pause_marker" \
    && -f "$durable_brake" ]] \
    && cmp -s "$pause_path" "$stage_pause_marker" \
    && grep -q '^kstock-stage-only-pause-v1:' "$pause_path" || {
      echo "Source handoff postcheck failed: staged brake provenance is invalid." >&2
      exit 1
    }
fi
if [[ "$ADOPT_DURABLE_BUY_BRAKE" -eq 1 ]]; then
  [[ -f "$durable_adoption_marker" && ! -L "$durable_adoption_marker" \
    && "$(stat -c '%U' "$durable_adoption_marker")" == "$(id -un)" \
    && "$(tr -d '\r\n' <"$durable_adoption_marker")" == "$durable_adoption_token" ]] || {
      echo "Source handoff postcheck failed: adopted durable BUY-brake provenance changed." >&2
      exit 1
    }
  if [[ "$MODE" == "stage-only" ]]; then
    [[ -f "$durable_brake" && ! -L "$durable_brake" \
      && "$(stat -c '%U' "$durable_brake")" == "$(id -un)" ]] \
      && cmp -s "$durable_brake" "$durable_adoption_marker" || {
        echo "Source handoff postcheck failed: staged durable BUY brake changed." >&2
        exit 1
      }
  fi
  # Adoption ownership exists only for the source transition. A full release
  # has removed the brake; stage-only deliberately leaves it engaged under
  # the stage pause contract. Atomically move the exact owned marker into the
  # handoff evidence directory. Never unlink a path that another operator may
  # have replaced after the provenance check.
  retire_owned_adoption_marker \
    "$durable_adoption_marker" \
    "$durable_adoption_token" \
    "$handoff_dir/durable_adoption_marker.retired"
fi
[[ -f "$handoff_dir/deploy-backup.path" && ! -L "$handoff_dir/deploy-backup.path" ]]
deployment_backup="$(cat -- "$handoff_dir/deploy-backup.path")"
python3 scripts/retire_public_research_service.py finalize \
  --project-root "$PROJECT_ROOT" --backup "$deployment_backup"
source_runtime_commit_is_recorded
rm -- "$prebuild_tag_restore_marker"
# Each immutable source bundle arrives as a separate pack. Compact duplicate
# reachable objects while the source/deploy/runtime locks are still held so
# repeated handoffs cannot recreate multi-gigabyte Git pack accumulation.
if ! git -C "$PROJECT_ROOT" \
    -c gc.autoPackLimit=1 \
    -c gc.autoDetach=false \
    gc --auto; then
  echo "Source handoff warning: Git pack compaction failed; deployment remains complete." >&2
fi
handoff_succeeded=1
printf '%s\n' "source_handoff=ok target_commit=$target_commit evidence=$handoff_dir"
