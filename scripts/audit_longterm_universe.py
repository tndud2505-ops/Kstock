from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.longterm.taxonomy_audit import audit_longterm_universe, load_json_file


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit long-term research universe and taxonomy coverage.")
    parser.add_argument("--universe", default=str(ROOT / "cache" / "universe_today.json"))
    parser.add_argument("--all-stocks", default=str(ROOT / "cache" / "all_stocks.json"))
    parser.add_argument("--taxonomy", default=str(ROOT / "config" / "longterm_industry_taxonomy.json"))
    parser.add_argument("--output", default="")
    args = parser.parse_args()

    report = audit_longterm_universe(
        current_universe=load_json_file(args.universe),
        all_stocks=load_json_file(args.all_stocks),
        taxonomy=load_json_file(args.taxonomy),
        daily_cache_dir=ROOT / "cache" / "daily",
    )
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
