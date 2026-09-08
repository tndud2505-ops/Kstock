"""Generate a local GPT seal, or verify/install it without calling GPT on AWS."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.strategy_parameters.deployment_profile import (
    DEFAULT_SEALED_PROFILE_PATH,
    load_deployment_score_profile,
    write_sealed_deployment_score_profile,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_SEALED_PROFILE_PATH)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--decision-data", type=Path)
    parser.add_argument("--previous-profile", type=Path)
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--verify", type=Path)
    operation.add_argument("--install", type=Path)
    args = parser.parse_args()
    if args.verify or args.install:
        sealed = load_deployment_score_profile(
            args.verify or args.install, expected_source_commit=args.source_commit,
            require_decision_context=True,
        )
    else:
        from scripts.generate_candidate_score_deployment_profile import generate_deployment_profile
        if not args.decision_data:
            parser.error("local generation requires --decision-data")
        previous = None
        if args.previous_profile and args.previous_profile.is_file():
            try:
                previous = load_deployment_score_profile(args.previous_profile, require_decision_context=True)
            except (OSError, ValueError, TypeError):
                pass
        sealed = generate_deployment_profile(
            args.decision_data.read_bytes(), source_commit=args.source_commit, previous=previous,
        )
    path = args.verify or write_sealed_deployment_score_profile(sealed, args.output)
    print(json.dumps({"ok": True, "path": str(path), "profile_fingerprint": sealed["profile_fingerprint"],
                      "weights": sealed["weights"], "selection_status": sealed.get("selection_status")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
