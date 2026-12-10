"""Compatibility CLI for the current saved-analysis browser contract.

Examples come from the exact public bundle, not an older detector audit file.
The shared verifier uses one browser and never submits orders or publishes.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from verify_analysis_ux import run as verify_analysis_ux

ROOT = Path(__file__).resolve().parents[4]


def run(base: str, output: Path, audit: Path | None = None, data_root: Path | None = None) -> dict:
    # Keep the old call signature; the saved bundle now supplies real examples.
    return verify_analysis_ux(base, data_root or ROOT / "public-web/public/data", output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:4275")
    parser.add_argument("--output", type=Path, default=ROOT / "tmp/classic-patterns-browser")
    parser.add_argument("--audit", type=Path, help="Deprecated compatibility option; not read")
    parser.add_argument("--data-root", type=Path, default=ROOT / "public-web/public/data")
    args = parser.parse_args()
    print(json.dumps(run(args.base_url, args.output, args.audit, args.data_root), ensure_ascii=False))
