#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

# This public-api-only rehearsal does not consume broker credentials. Compose
# still requires an explicit path while parsing the production model.
if [[ -z "${KSTOCK_KIWOOM_REST_ENV_FILE:-}" ]]; then
  KSTOCK_KIWOOM_REST_ENV_FILE="$PROJECT_ROOT/kiwoom.rest.env.example"
  export KSTOCK_KIWOOM_REST_ENV_FILE
fi

if [[ "${1:-}" != "--no-build" ]]; then
  docker compose build public-api
fi

docker compose run --rm --no-deps \
  --volume ./tests:/app/tests:ro \
  --volume /app/cache \
  --volume /app/tmp \
  -e KIWOM_RESEARCH_ONLY_API=1 \
  -e KIWOOM_REST_TRADING_LIVE_ORDERS=0 \
  -e KIWOM_LINUX_AUTOTRADE_ENABLED=0 \
  -e KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE=0 \
  public-api \
  python -m unittest -v \
  tests.test_linux_autotrade_day_cycle \
  tests.test_linux_autotrade_scheduler \
  tests.test_linux_pipeline_health \
  tests.test_strategy_instance_ledger \
  tests.test_strategy_paper_engine \
  tests.test_chart_live_strategy
