from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from kiwoom_client import KiwoomClient

KST = timezone(timedelta(hours=9))


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh one live daily cache file from Kiwoom.")
    parser.add_argument("--code", required=True)
    parser.add_argument("--end-date", default=datetime.now(KST).strftime("%Y%m%d"))
    args = parser.parse_args()

    client = KiwoomClient()
    df = client.get_daily(args.code.upper(), args.end_date)
    rows = int(len(df)) if hasattr(df, "__len__") else 0
    print(f"code={args.code.upper()} rows={rows} end_date={args.end_date}")
    return 0 if rows > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
