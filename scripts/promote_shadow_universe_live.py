#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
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
    load_active_universe,
    repair_missing_industries,
    remove_approved_members,
    resolve_active_source_shadow_path,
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
REPAIR_CONFIRMATION = "REPAIR_MISSING_INDUSTRIES"
REMOVE_CONFIRMATION = "REMOVE_APPROVED_DELISTED_MEMBERS"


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


def repair_active_industries(
    *, active_root: Path, expected_artifact_id: str, approval_id: str,
    kind_html: Path | None = None, materialize: bool = False,
) -> dict[str, Any]:
    from scripts.collect_shadow_universe_sources import (
        KIND_LIST_URL, _canonical_sha256, _download_kind, parse_kind_company_list,
    )

    current_path = active_root / "current.json"
    original = load_active_universe(current_path)
    if original["artifact_id"] != expected_artifact_id:
        raise ValueError("active universe changed before industry repair")
    raw = kind_html.read_bytes() if kind_html is not None else _download_kind()
    rows = parse_kind_company_list(raw)
    receipt = {
        "provider": "krx", "url": KIND_LIST_URL,
        "raw_sha256": hashlib.sha256(raw).hexdigest(),
        "normalized_rows_sha256": _canonical_sha256(rows),
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "approval_id": approval_id,
    }
    candidate = repair_missing_industries(
        original, official_rows=rows, source_receipt=receipt,
        expected_artifact_id=expected_artifact_id,
    )
    repaired_codes = [
        old["code"] for old, new in zip(original["rows"], candidate["rows"])
        if old.get("industry") != new.get("industry")
    ]
    missing_codes = [row["code"] for row in candidate["rows"] if not row.get("industry")]
    result = {
        "status": "industry_metadata_repair_verified",
        "previous_artifact_id": original["artifact_id"],
        "artifact_id": candidate["artifact_id"],
        "membership_fingerprint": candidate["membership_fingerprint"],
        "universe_count": candidate["universe_count"],
        "repaired_codes": repaired_codes, "remaining_missing_codes": missing_codes,
        "source": receipt, "materialized": False, "orders_authorized": False,
        "broker_authority_granted": False,
    }
    if materialize:
        # Existing source selection/approval stays historical. This operation
        # does not promote that old shadow as newly selected membership.
        if load_active_universe(current_path)["artifact_id"] != expected_artifact_id:
            raise ValueError("active universe changed during industry repair")
        result.update(materialize_active_universe(candidate, active_root=active_root))
        result["materialized"] = True
    return result


def remove_active_delisted_members(
    *, active_root: Path, expected_artifact_id: str, approval_id: str,
    codes: list[str], evidence_path: Path, materialize: bool = False,
) -> dict[str, Any]:
    current_path = active_root / "current.json"
    original = load_active_universe(current_path)
    evidence = _json(evidence_path)
    today = datetime.now(timezone.utc).date()
    if (not isinstance(evidence, list) or not evidence
            or any(not isinstance(row, dict) for row in evidence)
            or sorted(row.get("code", "") for row in evidence) != sorted(codes)):
        raise ValueError("delisting evidence must match the exact removal codes")
    for row in evidence:
        if (not str(row.get("url") or "").startswith("https://kind.krx.co.kr/")
                or datetime.strptime(str(row.get("delisting_date") or ""), "%Y-%m-%d").date() > today):
            raise ValueError("delisting requires effective official KIND evidence")
    receipt = {
        "provider": "krx", "reason": "official_delisting", "codes": sorted(codes),
        "approval_id": approval_id, "observed_at": datetime.now(timezone.utc).isoformat(),
        "evidence": evidence, "raw_sha256": hashlib.sha256(evidence_path.read_bytes()).hexdigest(),
    }
    source_shadow = _json(resolve_active_source_shadow_path(original, active_path=current_path))
    candidate, amended_shadow = remove_approved_members(
        original, codes=codes, source_receipt=receipt, expected_artifact_id=expected_artifact_id,
        source_shadow=source_shadow)
    result = {
        "status": "delisted_members_removal_verified", "previous_artifact_id": original["artifact_id"],
        "artifact_id": candidate["artifact_id"], "universe_count": candidate["universe_count"],
        "membership_fingerprint": candidate["membership_fingerprint"], "removed_codes": sorted(codes),
        "source": receipt, "materialized": False, "orders_authorized": False,
        "broker_authority_granted": False,
    }
    if materialize:
        if load_active_universe(current_path)["artifact_id"] != expected_artifact_id:
            raise ValueError("active universe changed during membership removal")
        result.update(materialize_active_universe(candidate, active_root=active_root, source_shadow=amended_shadow))
        result["materialized"] = True
    return result


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Promote a sealed current-membership shadow universe to the live universe pointer."
    )
    parser.add_argument("--shadow", type=Path)
    parser.add_argument("--expected-shadow-artifact-fingerprint")
    parser.add_argument("--expected-count", type=int)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--repair-missing-industries", action="store_true")
    mode.add_argument("--remove-codes", nargs="+")
    parser.add_argument("--removal-evidence", type=Path)
    parser.add_argument("--expected-active-artifact-id")
    parser.add_argument("--kind-html", type=Path)
    parser.add_argument("--approval-id", required=True)
    parser.add_argument("--active-root", type=Path, default=DEFAULT_ACTIVE_UNIVERSE_ROOT)
    parser.add_argument("--status-path", type=Path, default=DEFAULT_STATUS_PATH)
    parser.add_argument("--confirm", choices=[CONFIRMATION, REPAIR_CONFIRMATION, REMOVE_CONFIRMATION])
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    materialize = not bool(args.dry_run)
    enabled = (
        str(os.environ.get("KIWOM_MAXIMUM_SAFE_LIVE_UNIVERSE_ENABLED") or "").strip()
        == "1"
    )
    confirmation = (REMOVE_CONFIRMATION if args.remove_codes else
                    REPAIR_CONFIRMATION if args.repair_missing_industries else CONFIRMATION)
    if materialize and args.confirm != confirmation:
        raise SystemExit(f"--confirm={confirmation} is required")
    if materialize and not enabled:
        raise SystemExit("KIWOM_MAXIMUM_SAFE_LIVE_UNIVERSE_ENABLED=1 is required")
    if args.remove_codes:
        if (not args.expected_active_artifact_id or not args.removal_evidence
                or args.shadow or args.expected_count or args.expected_shadow_artifact_fingerprint or args.kind_html):
            raise SystemExit("membership removal requires exact active identity, codes and delisting evidence")
        result = remove_active_delisted_members(
            active_root=args.active_root.absolute(), expected_artifact_id=args.expected_active_artifact_id,
            approval_id=args.approval_id, codes=args.remove_codes,
            evidence_path=args.removal_evidence.resolve(), materialize=materialize)
    elif args.removal_evidence:
        raise SystemExit("--removal-evidence requires --remove-codes")
    elif args.repair_missing_industries:
        if not args.expected_active_artifact_id or args.shadow or args.expected_count or args.expected_shadow_artifact_fingerprint:
            raise SystemExit("industry repair requires only the exact active artifact identity")
        result = repair_active_industries(
            active_root=args.active_root.absolute(),
            expected_artifact_id=args.expected_active_artifact_id,
            approval_id=args.approval_id, kind_html=args.kind_html,
            materialize=materialize,
        )
    else:
        if not all((args.shadow, args.expected_shadow_artifact_fingerprint, args.expected_count)) or args.kind_html or args.expected_active_artifact_id:
            raise SystemExit("membership promotion requires shadow, fingerprint and expected count")
        result = promote_shadow_universe(
            shadow_path=args.shadow.resolve(),
            expected_shadow_artifact_fingerprint=str(args.expected_shadow_artifact_fingerprint),
            expected_count=int(args.expected_count), approval_id=str(args.approval_id),
            active_root=args.active_root.absolute(), approved_at=datetime.now(timezone.utc),
            materialize=materialize,
        )
    result["approved_by_environment"] = enabled
    write_json_atomic(args.status_path, result)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["CONFIRMATION", "main", "promote_shadow_universe"]
