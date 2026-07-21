from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

from common.wiki_code_rag import WikiSeededCodeGraphRAG


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the wiki-seeded code GraphRAG MVP.")
    parser.add_argument("--query", required=True, help="Natural-language task or scenario")
    parser.add_argument("--top-k", type=int, default=8, help="Maximum primary code files to return")
    parser.add_argument("--graph-index", help="Optional static graph-index JSON path")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    graph_index_path = Path(args.graph_index).resolve() if args.graph_index else None
    retriever = WikiSeededCodeGraphRAG(
        PROJECT_ROOT,
        graph_index_path=graph_index_path,
    )
    result = retriever.retrieve(args.query, top_k=args.top_k)
    payload = {
        "query": result.query,
        "route_key": result.route_key,
        "route_title": result.route_title,
        "docs_to_read": list(result.docs_to_read),
        "primary_code_files": list(result.primary_code_files),
        "related_tests": list(result.related_tests),
        "related_scripts": list(result.related_scripts),
        "why_matched": list(result.why_matched),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
