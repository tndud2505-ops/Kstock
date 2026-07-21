#!/usr/bin/env bash
set -euo pipefail

# One-time Linux host bootstrap for the public-data and optional private
# autotrade stack. It never asks for or prints a secret. Fill the files after
# this command and keep them owner-readable before starting Docker Compose.

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
umask 077

prepare_env_file() {
  local example="$1"
  local target="$2"
  if [[ ! -e "$target" ]]; then
    cp -- "$example" "$target"
    echo "created $target from $example"
  else
    echo "kept existing $target"
  fi
  chmod 600 -- "$target"
}

prepare_env_file "$ROOT_DIR/kiwoom.rest.env.example" "$ROOT_DIR/kiwoom.rest.env"
prepare_env_file "$ROOT_DIR/public_pipeline.env.example" "$ROOT_DIR/public_pipeline.env"
prepare_env_file "$ROOT_DIR/kiwoom.rest.execution.env.example" "$ROOT_DIR/kiwoom.rest.execution.env"
prepare_env_file "$ROOT_DIR/linux_autotrade.env.example" "$ROOT_DIR/linux_autotrade.env"

mkdir -p -- "$ROOT_DIR/cache" "$ROOT_DIR/tmp" "$ROOT_DIR/public-web/public/data"
chmod 700 -- "$ROOT_DIR/cache" "$ROOT_DIR/tmp"

echo
echo "Linux public-data configuration is ready."
echo "Edit kiwoom.rest.env with the REST App Key/Secret."
echo "Edit public_pipeline.env with the registered IPv4 and Cloudflare token."
echo "Keep kiwoom.rest.execution.env and linux_autotrade.env disabled until the REST general execution gates are verified."
echo "Then register and start the all-profile service:"
echo "  sudo cp deployment/kstock-public-pipeline.service /etc/systemd/system/"
echo "  sudo systemctl daemon-reload"
echo "  sudo systemctl enable --now kstock-public-pipeline"
