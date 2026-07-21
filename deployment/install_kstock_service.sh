#!/usr/bin/env bash
set -euo pipefail

# Install the unit using this checkout's real path. The checked-in unit keeps
# /app/Kstock as a readable example; this installer removes that path assumption
# for AWS hosts that clone the project elsewhere.
ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
TEMPLATE="$ROOT_DIR/deployment/kstock-public-pipeline.service"
UNIT_PATH="/etc/systemd/system/kstock-public-pipeline.service"
DOCKER_BIN="$(command -v docker || true)"

if [[ -z "$DOCKER_BIN" ]]; then
  echo "docker is not installed or not on PATH." >&2
  exit 1
fi

TEMP_UNIT="$(mktemp)"
cleanup() { rm -f -- "$TEMP_UNIT"; }
trap cleanup EXIT

sed \
  -e "s|^WorkingDirectory=.*|WorkingDirectory=$ROOT_DIR|" \
  -e "s|^ExecStart=.*|ExecStart=$DOCKER_BIN compose up -d --build --wait|" \
  -e "s|^ExecStop=.*|ExecStop=$DOCKER_BIN compose down --remove-orphans|" \
  "$TEMPLATE" > "$TEMP_UNIT"

sudo install -m 0644 "$TEMP_UNIT" "$UNIT_PATH"
sudo systemctl daemon-reload
sudo systemctl enable --now kstock-public-pipeline
sudo systemctl --no-pager --full status kstock-public-pipeline
