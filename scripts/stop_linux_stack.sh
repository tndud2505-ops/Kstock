#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd -- "$ROOT_DIR"

# Stop all KSTOCK containers without deleting cache, journals, or bind-mounted
# data. Autotrade remains disabled by default when the stack is started again.
docker compose \
  --profile private-execution \
  --profile data-pipeline \
  down --remove-orphans

echo "KSTOCK Docker stack stopped; persistent cache and journals were kept."
