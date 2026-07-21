#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

if [[ "${1:-}" != "--no-build" ]]; then
  docker compose build public-api
fi

docker compose run --rm --no-deps \
  -e KIWOM_RESEARCH_ONLY_API=1 \
  -e KIWOM_REST_TRADING_LIVE_ORDERS=0 \
  -e KIWOM_LINUX_AUTOTRADE_ENABLED=0 \
  -e KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE=0 \
  public-api \
  python -m unittest -v \
  tests.test_linux_autotrade_day_cycle \
  tests.test_linux_autotrade_scheduler \
  tests.test_linux_pipeline_health
