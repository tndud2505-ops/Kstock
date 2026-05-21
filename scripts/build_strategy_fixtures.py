from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shared.testing.strategy_fixture_utils import StrategyFixtureSpec, build_fixture_set, load_fixture_config


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build fixed strategy fixtures from daily-cache pickle files.")
    parser.add_argument("--config", default="tests/fixtures/strategy/fixture_config.json")
    parser.add_argument("--source-dir", default="cache/daily")
    parser.add_argument("--output-dir", default="tests/fixtures/strategy/daily")
    parser.add_argument("--codes", default="")
    parser.add_argument("--start", default="")
    parser.add_argument("--end", default="")
    return parser.parse_args()


def _apply_overrides(
    specs: list[StrategyFixtureSpec],
    *,
    codes_csv: str,
    start: str,
    end: str,
) -> list[StrategyFixtureSpec]:
    selected_codes = {code.strip() for code in codes_csv.split(",") if code.strip()}
    filtered = [spec for spec in specs if not selected_codes or spec.code in selected_codes]
    if not start and not end:
        return filtered
    return [
        StrategyFixtureSpec(
            code=spec.code,
            name=spec.name,
            group_key=spec.group_key,
            start_date=start or spec.start_date,
            end_date=end or spec.end_date,
            rs_score=spec.rs_score,
        )
        for spec in filtered
    ]


def main() -> int:
    args = _parse_args()
    config = load_fixture_config(args.config)
    effective = _apply_overrides(config, codes_csv=args.codes, start=args.start, end=args.end)
    manifest = build_fixture_set(
        config=effective,
        source_dir=Path(args.source_dir),
        output_dir=Path(args.output_dir),
    )
    print(f"built {len(manifest['fixtures'])} fixture(s) into {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
