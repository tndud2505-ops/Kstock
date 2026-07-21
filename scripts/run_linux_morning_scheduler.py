"""Keep the Linux public-data pipeline scheduled in KST."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
ROOT = Path(__file__).resolve().parents[1]


def _next_run(at: str) -> datetime:
    hour, minute = (int(item) for item in at.split(":", 1))
    now = datetime.now(KST)
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    while target.weekday() >= 5:
        target += timedelta(days=1)
    return target


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--at", default="06:20")
    parser.add_argument("--run-on-start", action="store_true")
    args = parser.parse_args()
    run_on_start = args.run_on_start or str(
        os.environ.get("KIWOM_PIPELINE_RUN_ON_START") or ""
    ).strip().lower() in {"1", "true", "yes", "on"}
    if run_on_start:
        subprocess.run([sys.executable, str(args.project_root / "scripts" / "run_linux_morning_pipeline.py"), "--project-root", str(args.project_root)], check=False)
    while True:
        target = _next_run(args.at)
        print(f"Next Linux REST pipeline run: {target.isoformat()}", flush=True)
        while datetime.now(KST) < target:
            time.sleep(min(60, max(1, (target - datetime.now(KST)).total_seconds())))
        subprocess.run([sys.executable, str(args.project_root / "scripts" / "run_linux_morning_pipeline.py"), "--project-root", str(args.project_root)], check=False)


if __name__ == "__main__":
    raise SystemExit(main())
