from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.rs.rs_lead_lag_store import (  # noqa: E402
    load_rs_lead_lag_payload,
    rs_lead_lag_industry_detail,
    rs_lead_lag_manifest,
)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(description="Split one validated RS lead-lag artifact for static delivery.")
    parser.add_argument("--input", type=Path, default=ROOT / "cache" / "latest_rs_analysis.json")
    parser.add_argument("--data-root", type=Path, default=ROOT / "public-web" / "public" / "data")
    args = parser.parse_args()

    payload = load_rs_lead_lag_payload(args.input)
    _write_json(args.data_root / "rs-analysis.json", rs_lead_lag_manifest(payload))
    for industry in payload["industries"]:
        key = str(industry["industry_key"])
        _write_json(
            args.data_root / "rs-analysis" / f"{key}.json",
            rs_lead_lag_industry_detail(payload, key),
        )
    print(json.dumps({
        "manifest": str((args.data_root / "rs-analysis.json").resolve()),
        "industry_count": len(payload["industries"]),
        "as_of_date": payload["as_of_date"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
