from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

from common.code_graph_index import build_code_graph_index, save_code_graph_index


DEFAULT_OUTPUT = PROJECT_ROOT / "cache" / "wiki_code_graph_index.json"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build the static wiki-seeded code graph index.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="JSON output path")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    output_path = Path(args.output)
    index = build_code_graph_index(PROJECT_ROOT)
    save_code_graph_index(index, output_path)
    print(
        json.dumps(
            {
                "output": str(output_path),
                "summary": index["summary"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
