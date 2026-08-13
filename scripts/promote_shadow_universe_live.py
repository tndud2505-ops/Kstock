#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.strategy_parameters.promotion_policy import write_json_atomic  # noqa: E402
from domains.universe.active_universe import (  # noqa: E402
    DEFAULT_ACTIVE_UNIVERSE_ROOT,
    build_active_universe_candidate,
    materialize_active_universe,
)
from domains.universe.tradable_core import (  # noqa: E402
    TRADABLE_CORE_REFERENCE_PATH,
    load_tradable_core_reference_rows,
)


DEFAULT_LEGACY_METADATA_REFERENCE = (
    ROOT / "data" / "reference" / "manual_universe_kr_2000_reference.json"
)
DEFAULT_STATUS_PATH = ROOT / "tmp" / "active_universe_promotion.last.json"
CONFIRMATION = "PROMOTE_CURRENT_MEMBERSHIP_ONLY"


def _json(path: Path) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"active universe input is unreadable: {Path(path).name}") from exc


def promote_shadow_universe(
    *,
    shadow_path: Path,
    expected_shadow_artifact_fingerprint: str,
    expected_count: int,
    approval_id: str,
    active_root: Path,
    approved_at: datetime,
    materialize: bool,
) -> dict[str, Any]:
    shadow = _json(shadow_path)
    if not isinstance(shadow, dict):
        raise ValueError("active universe shadow payload must be an object")
    static_rows = load_tradable_core_reference_rows(TRADABLE_CORE_REFERENCE_PATH)
    legacy_rows = _json(DEFAULT_LEGACY_METADATA_REFERENCE)
    if not isinstance(legacy_rows, list):
        raise ValueError("active universe legacy metadata reference is invalid")
    candidate = build_active_universe_candidate(
        shadow,
        metadata_references=[static_rows, legacy_rows],
        expected_shadow_artifact_fingerprint=expected_shadow_artifact_fingerprint,
        expected_count=expected_count,
        approval_id=approval_id,
        approved_at=approved_at,
    )
    result: dict[str, Any] = {
        "status": "active_universe_candidate_verified",
        "artifact_id": candidate["artifact_id"],
        "universe_count": candidate["universe_count"],
        "membership_fingerprint": candidate["membership_fingerprint"],
        "source_shadow_artifact_fingerprint": candidate[
            "source_shadow_artifact_fingerprint"
        ],
        "materialized": False,
        "orders_authorized": False,
        "broker_authority_granted": False,
    }
    if materialize:
        result.update(
            materialize_active_universe(
                candidate,
                active_root=active_root,
                source_shadow=shadow,
            )
        )
        result["materialized"] = True
    return result


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Promote a sealed current-membership shadow universe to the live universe pointer."
    )
    parser.add_argument("--shadow", type=Path, required=True)
    parser.add_argument("--expected-shadow-artifact-fingerprint", required=True)
    parser.add_argument("--expected-count", type=int, required=True)
    parser.add_argument("--approval-id", required=True)
    parser.add_argument("--active-root", type=Path, default=DEFAULT_ACTIVE_UNIVERSE_ROOT)
    parser.add_argument("--status-path", type=Path, default=DEFAULT_STATUS_PATH)
    parser.add_argument("--confirm", choices=[CONFIRMATION])
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    materialize = not bool(args.dry_run)
    enabled = (
        str(os.environ.get("KIWOM_MAXIMUM_SAFE_LIVE_UNIVERSE_ENABLED") or "").strip()
        == "1"
    )
    if materialize and args.confirm != CONFIRMATION:
        raise SystemExit(f"--confirm={CONFIRMATION} is required")
    if materialize and not enabled:
        raise SystemExit("KIWOM_MAXIMUM_SAFE_LIVE_UNIVERSE_ENABLED=1 is required")
    result = promote_shadow_universe(
        shadow_path=args.shadow.resolve(),
        expected_shadow_artifact_fingerprint=str(
            args.expected_shadow_artifact_fingerprint
        ),
        expected_count=int(args.expected_count),
        approval_id=str(args.approval_id),
        active_root=args.active_root.absolute(),
        approved_at=datetime.now(timezone.utc),
        materialize=materialize,
    )
    result["approved_by_environment"] = enabled
    write_json_atomic(args.status_path, result)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["CONFIRMATION", "main", "promote_shadow_universe"]
