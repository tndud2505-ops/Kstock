from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.market_data.provider_factory import create_market_data_client

KST = timezone(timedelta(hours=9))


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh one live daily cache file from Kiwoom.")
    parser.add_argument("--code", required=True)
    parser.add_argument("--end-date", default=datetime.now(KST).strftime("%Y%m%d"))
    parser.add_argument(
        "--provider",
        choices=("rest", "openapi_gateway", "openapi_inprocess"),
        default=os.environ.get("KIWOOM_MARKET_DATA_PROVIDER", "rest"),
    )
    parser.add_argument("--env-file", type=Path, default=ROOT / "kiwoom.rest.env")
    args = parser.parse_args()

    client = create_market_data_client(args.provider, env_file=args.env_file.resolve())
    client.ensure_login()
    try:
        df = client.get_daily(args.code.upper(), args.end_date, force_refresh=True)
    except TypeError:
        df = client.get_daily(args.code.upper(), args.end_date)
    rows = int(len(df)) if hasattr(df, "__len__") else 0
    print(f"code={args.code.upper()} rows={rows} end_date={args.end_date} provider={args.provider}")
    return 0 if rows > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
