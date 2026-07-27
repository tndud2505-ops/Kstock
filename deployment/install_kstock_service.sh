#!/usr/bin/env bash
set -euo pipefail

# Install the unit using this checkout's real path. The checked-in unit keeps
# /app/Kstock as a readable example; this installer removes that path assumption
# for AWS hosts that clone the project elsewhere.
ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
TEMPLATE="$ROOT_DIR/deployment/kstock-public-pipeline.service"
UNIT_PATH="/etc/systemd/system/kstock-public-pipeline.service"
DOCKER_BIN="$(command -v docker || true)"
PYTHON_BIN="$(command -v python3 || true)"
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

"$PYTHON_BIN" "$ROOT_DIR/scripts/manage_kiwoom_credentials.py" verify \
  --runtime-env-file "$RUNTIME_ENV" \
  --project-root "$ROOT_DIR" >/dev/null
echo "credential_guard=ready"

TEMP_UNIT="$(mktemp)"
cleanup() { rm -f -- "$TEMP_UNIT"; }
trap cleanup EXIT

sed \
  -e "s|^WorkingDirectory=.*|WorkingDirectory=$ROOT_DIR|" \
  -e "s|^EnvironmentFile=.*|EnvironmentFile=$RUNTIME_ENV|" \
  -e "s|^ExecStartPre=.*|ExecStartPre=$PYTHON_BIN $ROOT_DIR/scripts/manage_kiwoom_credentials.py verify --runtime-env-file $RUNTIME_ENV --project-root $ROOT_DIR|" \
  -e "s|^ExecStart=.*|ExecStart=$DOCKER_BIN compose up -d --no-build --wait|" \
  -e "s|^ExecStop=.*|ExecStop=$DOCKER_BIN compose down --remove-orphans|" \
  "$TEMPLATE" > "$TEMP_UNIT"

sudo install -m 0644 "$TEMP_UNIT" "$UNIT_PATH"
sudo systemctl daemon-reload
sudo systemctl enable --now kstock-public-pipeline
SYSTEMD_STATE="$(sudo systemctl is-active kstock-public-pipeline)"
if [[ "$SYSTEMD_STATE" != "active" ]]; then
  echo "systemd=$SYSTEMD_STATE" >&2
  exit 1
fi
echo "systemd=$SYSTEMD_STATE"
