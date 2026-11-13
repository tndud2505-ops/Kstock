"""Run the read-only KRW50m paper evaluation once and print its summary."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.execution.paper_50m_evaluation import run_evaluation, summary  # noqa: E402
from scripts.market_data_lifecycle import latest_completed_session_date  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--as-of", default="")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)
    as_of = args.as_of or latest_completed_session_date(datetime.now(timezone(timedelta(hours=9))))
    output = args.output or args.project_root / "cache/paper_50m/report.json"
    print(json.dumps(summary(run_evaluation(args.project_root, as_of=as_of, output_path=output)), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

