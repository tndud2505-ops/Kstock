#!/usr/bin/env bash
set -euo pipefail

ACTION="${1:-install}"
if [[ "$ACTION" != "install" && "$ACTION" != "--render-only" ]]; then
  echo "Usage: $0 [--render-only]" >&2
  exit 2
fi

# Install the unit using this checkout's real path. The checked-in unit keeps
# /app/Kstock as a readable example; this installer removes that path assumption
# for AWS hosts that clone the project elsewhere.
ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
TEMPLATE="$ROOT_DIR/deployment/kstock-public-pipeline.service"
UNIT_PATH="/etc/systemd/system/kstock-public-pipeline.service"
DOCKER_BIN="$(command -v docker || true)"
DOCKERD_BIN="$(command -v dockerd || true)"
PYTHON_BIN="$(command -v python3 || true)"
FLOCK_BIN="$(command -v flock || true)"
BASH_BIN="$(command -v bash || true)"
CONFIG_HOME="${KSTOCK_CONFIG_HOME:-${XDG_CONFIG_HOME:-$HOME/.config}/kstock}"
RUNTIME_ENV="${KSTOCK_RUNTIME_ENV_FILE:-$CONFIG_HOME/runtime.env}"

if [[ -z "$DOCKER_BIN" ]]; then
  echo "docker is not installed or not on PATH." >&2
  exit 1
fi
if [[ -z "$PYTHON_BIN" ]]; then
  echo "python3 is not installed or not on PATH." >&2
  exit 1
fi
if [[ "$ACTION" == "install" && -z "$DOCKERD_BIN" ]]; then
  echo "dockerd is required to validate Docker daemon DNS configuration." >&2
  exit 1
fi
if [[ -z "$FLOCK_BIN" || -z "$BASH_BIN" ]]; then
  echo "flock and bash are required for deployment-safe service activation." >&2
  exit 1
fi

if [[ "$ACTION" == "install" ]]; then
  "$PYTHON_BIN" "$ROOT_DIR/scripts/manage_kiwoom_credentials.py" verify \
    --runtime-env-file "$RUNTIME_ENV" \
    --project-root "$ROOT_DIR" >/dev/null
  echo "credential_guard=ready"

  # Installed host helpers are paired and independent of checkout transitions.
  sudo install -d -m 755 /usr/local/lib/kstock
  sudo install -m 644 "$ROOT_DIR/scripts/prune_kstock_docker_artifacts.py" \
    /usr/local/lib/kstock/prune_kstock_docker_artifacts.py
  sudo install -m 644 "$ROOT_DIR/scripts/reconcile_public_browser.py" \
    /usr/local/lib/kstock/reconcile_public_browser.py
  sudo install -m 644 "$ROOT_DIR/deployment/systemd/kstock-public-browser.service" \
    /etc/systemd/system/kstock-public-browser.service

  RUNTIME_LOCK_PATH="$ROOT_DIR/tmp/aws_runtime_recreation.lock"
  RUNTIME_LOCK_INHERITED=0
  RUNTIME_LOCK_FD=""
  if [[ -n "${KSTOCK_RUNTIME_RECREATION_LOCK_FD:-}" ]]; then
    [[ "$KSTOCK_RUNTIME_RECREATION_LOCK_FD" =~ ^[0-9]+$ \
      && -e "/proc/$$/fd/$KSTOCK_RUNTIME_RECREATION_LOCK_FD" ]] || {
      echo "inherited runtime recreation lock is invalid." >&2
      exit 1
    }
    inherited_lock_path="$(readlink -f -- "/proc/$$/fd/$KSTOCK_RUNTIME_RECREATION_LOCK_FD")"
    expected_lock_path="$(readlink -f -- "$RUNTIME_LOCK_PATH")"
    [[ "$inherited_lock_path" == "$expected_lock_path" ]] || {
      echo "inherited runtime recreation lock path does not match." >&2
      exit 1
    }
    "$FLOCK_BIN" -n "$KSTOCK_RUNTIME_RECREATION_LOCK_FD" || {
      echo "inherited runtime recreation lock is not held." >&2
      exit 1
    }
    RUNTIME_LOCK_INHERITED=1
    RUNTIME_LOCK_FD="$KSTOCK_RUNTIME_RECREATION_LOCK_FD"
  else
    mkdir -p -- "$ROOT_DIR/tmp"
    exec {RUNTIME_LOCK_FD}>"$RUNTIME_LOCK_PATH"
    "$FLOCK_BIN" -n "$RUNTIME_LOCK_FD" || {
      echo "runtime recreation lock is already held." >&2
      exit 1
    }
  fi
  echo "runtime_lock=acquired inherited=$RUNTIME_LOCK_INHERITED"

  POOL_PLAN="$("$PYTHON_BIN" "$ROOT_DIR/scripts/kstock_memory_pool.py" --project-root "$ROOT_DIR")"
  POOL_REQUESTED="$("$PYTHON_BIN" -c 'import json,sys; print(json.loads(sys.argv[1])["requested"])' "$POOL_PLAN")"
  if [[ "$POOL_REQUESTED" == "True" && "$RUNTIME_LOCK_INHERITED" != "1" ]]; then
    echo "Pool setup requires the existing guarded private deployment; standalone service activation is refused." >&2
    exit 1
  fi

  DOCKER_DNS_PRIMARY="${KSTOCK_DOCKER_DNS_PRIMARY:-169.254.169.253}"
  DOCKER_DNS_SECONDARY="${KSTOCK_DOCKER_DNS_SECONDARY:-}"
  DOCKER_DNS_ARGS=(
    --config-path /etc/docker/daemon.json
    --backup-dir /var/backups/kstock/docker
    --primary-resolver "$DOCKER_DNS_PRIMARY"
    --validator "$DOCKERD_BIN"
    --status-only
  )
  if [[ -n "$DOCKER_DNS_SECONDARY" ]]; then
    DOCKER_DNS_ARGS+=(--secondary-resolver "$DOCKER_DNS_SECONDARY")
  fi
  DOCKER_DNS_RESULT="$(
    sudo "$PYTHON_BIN" "$ROOT_DIR/scripts/configure_aws_docker_dns.py" \
      "${DOCKER_DNS_ARGS[@]}"
  )"
  DOCKER_DNS_BACKUP=""
  IFS=$'\t' read -r DOCKER_DNS_STATUS DOCKER_DNS_BACKUP \
    <<< "$DOCKER_DNS_RESULT"
  case "$DOCKER_DNS_STATUS" in
    changed-with-backup)
      [[ -n "$DOCKER_DNS_BACKUP" ]] || {
        echo "Docker DNS transaction did not report its backup path." >&2
        exit 1
      }
      if ! sudo systemctl restart docker; then
        RESTORE_STATUS=0
        OLD_DAEMON_RESTART_STATUS=0
        sudo "$PYTHON_BIN" "$ROOT_DIR/scripts/configure_aws_docker_dns.py" \
          --config-path /etc/docker/daemon.json \
          --validator "$DOCKERD_BIN" \
          --restore-backup "$DOCKER_DNS_BACKUP" >/dev/null \
          || RESTORE_STATUS=$?
        sudo systemctl restart docker || OLD_DAEMON_RESTART_STATUS=$?
        echo "Docker restart failed after DNS change; original config restored. restore_status=$RESTORE_STATUS old_daemon_restart_status=$OLD_DAEMON_RESTART_STATUS" >&2
        exit 1
      fi
      echo "docker_dns=changed docker_restart=complete"
      ;;
    changed-new)
      if ! sudo systemctl restart docker; then
        RESTORE_STATUS=0
        OLD_DAEMON_RESTART_STATUS=0
        sudo "$PYTHON_BIN" "$ROOT_DIR/scripts/configure_aws_docker_dns.py" \
          --config-path /etc/docker/daemon.json \
          --validator "$DOCKERD_BIN" \
          --restore-created >/dev/null \
          || RESTORE_STATUS=$?
        sudo systemctl restart docker || OLD_DAEMON_RESTART_STATUS=$?
        echo "Docker restart failed after DNS config creation; created config removed. restore_status=$RESTORE_STATUS old_daemon_restart_status=$OLD_DAEMON_RESTART_STATUS" >&2
        exit 1
      fi
      echo "docker_dns=created docker_restart=complete"
      ;;
    unchanged)
      [[ -z "$DOCKER_DNS_BACKUP" ]] || {
        echo "Unexpected backup path for unchanged Docker DNS config." >&2
        exit 1
      }
      echo "docker_dns=unchanged"
      ;;
    *)
      echo "unexpected Docker DNS configuration status: $DOCKER_DNS_RESULT" >&2
      exit 1
      ;;
  esac
fi

TEMP_UNIT="$(mktemp)"
cleanup() { rm -f -- "$TEMP_UNIT"; }
trap cleanup EXIT

sed \
  -e "s|^WorkingDirectory=.*|WorkingDirectory=$ROOT_DIR|" \
  -e "s|^EnvironmentFile=.*|EnvironmentFile=$RUNTIME_ENV|" \
  -e "s|^ExecStartPre=.*manage_kiwoom_credentials.py.*|ExecStartPre=$PYTHON_BIN $ROOT_DIR/scripts/manage_kiwoom_credentials.py verify --runtime-env-file $RUNTIME_ENV --project-root $ROOT_DIR|" \
  -e "s|^ExecStart=.*|ExecStart=$FLOCK_BIN -n $ROOT_DIR/tmp/aws_runtime_recreation.lock $BASH_BIN -c '/usr/bin/test ! -e $ROOT_DIR/tmp/prebuild_image_tag_restore.required \&\& exec $DOCKER_BIN compose up -d --no-build --wait'|" \
  "$TEMPLATE" > "$TEMP_UNIT"

if [[ "$ACTION" == "--render-only" ]]; then
  cat -- "$TEMP_UNIT"
  exit 0
fi

sudo install -m 0644 "$TEMP_UNIT" "$UNIT_PATH"
# This does not install/start the parent. The separately approved private
# rollout must already have installed and verified it before recreation.
# Keep the drop-in once installed: it requires the pool even if an interrupted
# deployment has not yet persisted its selector. Rollback restores prior state.
if [[ "$POOL_REQUESTED" == "True" ]]; then
  sudo install -d -m 0755 "$UNIT_PATH.d"
  sudo install -m 0644 "$ROOT_DIR/deployment/systemd/kstock-public-pipeline.memory-pool.conf" \
    "$UNIT_PATH.d/memory-pool.conf"
fi
sudo systemctl daemon-reload
if [[ "$RUNTIME_LOCK_INHERITED" == "1" ]]; then
  # The deploy harness already owns and reconciles the running stack. Enabling
  # the boot unit must not invoke a competing Compose operation under that lock.
  sudo systemctl enable kstock-public-pipeline
  # A stale failed oneshot state does not describe the containers that the
  # deploy harness currently owns. Reset only that stale unit state; starting
  # the unit here would immediately collide with the inherited non-blocking
  # runtime lock. Enabled+inactive is the expected deferred boot-owner state.
  sudo systemctl reset-failed kstock-public-pipeline || true
  SYSTEMD_STATE="$(sudo systemctl is-active kstock-public-pipeline || true)"
  SYSTEMD_ENABLED="$(sudo systemctl is-enabled kstock-public-pipeline || true)"
  if [[ "$SYSTEMD_ENABLED" != "enabled" ]] \
    || [[ "$SYSTEMD_STATE" != "active" && "$SYSTEMD_STATE" != "inactive" ]]; then
    echo "systemd=$SYSTEMD_STATE enabled=$SYSTEMD_ENABLED" >&2
    exit 1
  fi
  echo "systemd=$SYSTEMD_STATE enabled=$SYSTEMD_ENABLED activation=deferred_by_deploy_lock"
else
  # The unit acquires the same non-blocking lock in ExecStart. Release our
  # installer-owned descriptor only after DNS recovery and unit installation,
  # immediately before handing activation ownership to systemd.
  echo "runtime_lock=handoff_to_systemd"
  eval "exec ${RUNTIME_LOCK_FD}>&-"
  RUNTIME_LOCK_FD=""
  sudo systemctl enable --now kstock-public-pipeline
  SYSTEMD_STATE="$(sudo systemctl is-active kstock-public-pipeline || true)"
  if [[ "$SYSTEMD_STATE" != "active" ]]; then
    echo "systemd=$SYSTEMD_STATE" >&2
    exit 1
  fi
  echo "systemd=$SYSTEMD_STATE"
fi
