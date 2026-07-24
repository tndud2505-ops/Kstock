#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd -- "$ROOT_DIR"

CONFIG_HOME="${KSTOCK_CONFIG_HOME:-${XDG_CONFIG_HOME:-$HOME/.config}/kstock}"
RUNTIME_ENV_FILE="${KSTOCK_RUNTIME_ENV_FILE:-$CONFIG_HOME/runtime.env}"
if [[ -z "${KSTOCK_KIWOOM_REST_ENV_FILE:-}" ]]; then
  [[ -f "$RUNTIME_ENV_FILE" ]] || {
    echo "Missing $RUNTIME_ENV_FILE; cannot resolve the production Compose model." >&2
    exit 1
  }
  KSTOCK_KIWOOM_REST_ENV_FILE="$(
    awk -F= '$1 == "KSTOCK_KIWOOM_REST_ENV_FILE" {sub(/^[^=]*=/, ""); print; exit}' "$RUNTIME_ENV_FILE"
  )"
  export KSTOCK_KIWOOM_REST_ENV_FILE
fi

# Stop all KSTOCK containers without deleting cache, journals, or bind-mounted
# data. Autotrade remains disabled by default when the stack is started again.
docker compose down --remove-orphans

echo "KSTOCK Docker stack stopped; persistent cache and journals were kept."
