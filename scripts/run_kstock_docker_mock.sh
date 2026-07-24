#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ -z "${KSTOCK_KIWOOM_REST_ENV_FILE:-}" ]]; then
  KSTOCK_KIWOOM_REST_ENV_FILE="$ROOT_DIR/kiwoom.rest.env"
  export KSTOCK_KIWOOM_REST_ENV_FILE
fi
[[ -f "$KSTOCK_KIWOOM_REST_ENV_FILE" ]] || {
  echo "Mock credential fixture is missing: $KSTOCK_KIWOOM_REST_ENV_FILE" >&2
  exit 1
}

KEEP_UP=0
if [[ "${1:-}" == "--keep-up" ]]; then
  KEEP_UP=1
fi

COMPOSE=(docker compose -f compose.yaml -f compose.mock.yaml)
"${COMPOSE[@]}" config --quiet
"${COMPOSE[@]}" up -d --wait

cleanup() {
  if [[ "$KEEP_UP" -eq 0 ]]; then
    "${COMPOSE[@]}" down --remove-orphans
  fi
}
trap cleanup EXIT

live_orders="$("${COMPOSE[@]}" exec -T trading-api sh -c 'printenv KIWOOM_REST_TRADING_LIVE_ORDERS' | tr -d '\r\n')"
if [[ "$live_orders" != "0" ]]; then
  echo "Mock stack live-order gate is not disabled." >&2
  exit 1
fi

"${COMPOSE[@]}" ps
"${COMPOSE[@]}" logs --no-color --tail=80 morning-pipeline trading-api trading-scheduler
