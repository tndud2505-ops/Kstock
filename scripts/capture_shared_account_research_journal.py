from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.strategy_parameters.research_journal import (
    produce_research_journal_capture,
)


def _read_capture(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"research journal capture input is unreadable: {path}") from exc
    if not isinstance(payload, dict):
        raise ValueError("research journal capture input must be a JSON object")
    return payload


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Validate and atomically persist a read-only shared-account research "
            "journal capture. This command has no broker or order-submit client."
        )
    )
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument(
        "--journal-root",
        type=Path,
        default=ROOT / "cache" / "strategy_parameter_research_journal",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        capture = _read_capture(args.input.resolve())
        result = produce_research_journal_capture(
            capture,
            journal_root=args.journal_root.resolve(),
        )
    except ValueError as exc:
        print(json.dumps({"ok": False, "status": "invalid_input", "error": str(exc)}))
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result.get("ok") is True else 2


if __name__ == "__main__":
    raise SystemExit(main())
