#!/usr/bin/env python3
"""Build and evaluate the maximum-safe partitioned universe, research-only."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.strategy_parameters.promotion_policy import write_json_atomic  # noqa: E402
from domains.risk.premarket_parameter_policy import (  # noqa: E402
    load_premarket_parameter_config,
)
from domains.strategy_parameters.profile_search import (  # noqa: E402
    build_default_shortterm_profile,
)
from scripts.build_partitioned_shortterm_feature_tape import (  # noqa: E402
    build_partitioned_shortterm_feature_tape,
)
from scripts.collect_shadow_universe_sources import (  # noqa: E402
    DEFAULT_TARGET_COUNT,
    KST,
    collect_shadow_universe,
)
from scripts.run_partitioned_internal_parameter_shadow import (  # noqa: E402
    run_partitioned_internal_shadow,
    write_partitioned_internal_shadow_report,
)


SCHEMA_VERSION = "maximum-safe-partitioned-research-run-v1"
DEFAULT_SCAN_PATH = ROOT / "cache" / "latest_scan.json"
DEFAULT_ACTIVE_METADATA = ROOT / "data" / "tradable_core_reference_kr.json"
_CODE = re.compile(r"[0-9]{6}")


def _is_link_or_reparse(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        attributes = getattr(path.lstat(), "st_file_attributes", 0)
    except OSError:
        return False
    return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def _assert_no_link_chain(path: Path) -> None:
    lexical = Path(path).absolute()
    current = Path(lexical.anchor)
    for part in lexical.parts[1:]:
        current /= part
        if current.exists() and _is_link_or_reparse(current):
            raise ValueError("partitioned research root must not use links or reparses")


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _sha256(value: Any) -> str:
    raw = value if isinstance(value, bytes) else _canonical_bytes(value)
    return hashlib.sha256(raw).hexdigest()


def _load_json(path: Path) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"partitioned research input is unreadable: {Path(path).name}") from exc


def resolve_selection_session(scan_path: Path, *, now: datetime) -> str:
    payload = _load_json(scan_path)
    if not isinstance(payload, Mapping):
        raise ValueError("partitioned research scan snapshot must be an object")
    raw = str(payload.get("scanned_at") or "").strip()
    try:
        scanned = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("partitioned research scan timestamp is invalid") from exc
    if scanned.tzinfo is None:
        raise ValueError("partitioned research scan timestamp must be timezone-aware")
    current = now.astimezone(KST)
    scanned_kst = scanned.astimezone(KST)
    age = current - scanned_kst
    if not timedelta(0) <= age <= timedelta(days=4):
        raise ValueError("partitioned research scan snapshot is stale or from the future")
    if scanned_kst.weekday() >= 5:
        raise ValueError("partitioned research selection session is not a weekday")
    return scanned_kst.strftime("%Y%m%d")


def _rows(payload: Any, *, label: str) -> list[dict[str, Any]]:
    rows = payload.get("rows") if isinstance(payload, Mapping) else payload
    if not isinstance(rows, list) or any(not isinstance(row, Mapping) for row in rows):
        raise ValueError(f"partitioned research {label} rows are invalid")
    return [dict(row) for row in rows]


def materialize_selected_daily_cache(
    source_root: Path,
    destination: Path,
    *,
    codes: list[str],
) -> dict[str, Any]:
    ordered = [str(code) for code in codes]
    if (
        not ordered
        or ordered != sorted(set(ordered))
        or any(_CODE.fullmatch(code) is None for code in ordered)
    ):
        raise ValueError("partitioned research selected daily membership is invalid")
    source = Path(source_root).resolve()
    target = Path(destination)
    if not source.is_dir() or source.is_symlink():
        raise ValueError("partitioned research daily source root is invalid")
    target.mkdir(parents=True, exist_ok=False)
    try:
        for code in ordered:
            origin = source / f"{code}.pkl"
            output = target / f"{code}.pkl"
            if (
                not origin.is_file()
                or origin.is_symlink()
                or source not in origin.resolve().parents
            ):
                raise ValueError(f"partitioned research daily cache is missing: {code}")
            try:
                os.link(origin, output)
            except OSError:
                with origin.open("rb") as reader, output.open("xb") as writer:
                    shutil.copyfileobj(reader, writer, length=1024 * 1024)
        observed = sorted(path.stem for path in target.glob("*.pkl"))
        if observed != ordered:
            raise ValueError("partitioned research selected daily inventory mismatch")
    except Exception:
        raise
    return {
        "count": len(ordered),
        "membership_fingerprint": hashlib.sha256(
            "\n".join(ordered).encode("ascii")
        ).hexdigest(),
        "storage": "hardlink_or_stream_copy",
    }


def _create_lock(path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        return os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise ValueError("partitioned research run lock exists") from exc


def run_partitioned_research(
    *,
    project_root: Path,
    research_root: Path,
    rest_env_file: Path,
    scan_path: Path,
    now: datetime,
    selection_session: str | None = None,
    target_count: int = DEFAULT_TARGET_COUNT,
    partition_limit: int = 625,
    window_sessions: int = 63,
) -> dict[str, Any]:
    project = Path(project_root).resolve()
    research_lexical = Path(research_root).absolute()
    _assert_no_link_chain(research_lexical)
    research = research_lexical.resolve()
    if research == project or project in research.parents:
        raise ValueError("partitioned research output must be outside the checkout")
    research.mkdir(parents=True, exist_ok=True)
    _assert_no_link_chain(research_lexical)
    current = now.astimezone(KST)
    session = str(selection_session or resolve_selection_session(scan_path, now=current))
    try:
        parsed_session = datetime.strptime(session, "%Y%m%d")
    except ValueError as exc:
        raise ValueError("partitioned research selection session is invalid") from exc
    if parsed_session.weekday() >= 5:
        raise ValueError("partitioned research selection session is not a weekday")
    as_of = current.strftime("%Y%m%d")
    lock_path = research / ".run.lock"
    lock_fd = _create_lock(lock_path)
    os.close(lock_fd)
    started = time.monotonic()
    run_key = f"{as_of}-{session}-{os.getpid()}-{int(time.time())}"
    attempt_root = research / "attempts" / run_key
    attempt_root.mkdir(parents=True, exist_ok=False)
    try:
        source_root = research / "sources"
        universe_root = research / "universes"
        collection = collect_shadow_universe(
            env_file=Path(rest_env_file).resolve(),
            as_of=as_of,
            selection_session=session,
            target_count=int(target_count),
            source_root_base=source_root,
            report_root_base=universe_root,
            reuse_daily_root=project / "cache" / "daily",
        )
        shadow_path = Path(str(collection["report_path"]))
        shadow = _load_json(shadow_path)
        if not isinstance(shadow, Mapping):
            raise ValueError("partitioned research shadow artifact is invalid")
        codes = [str(code) for code in shadow.get("codes") or []]
        selected_cache = attempt_root / "daily"
        daily_receipt = materialize_selected_daily_cache(
            source_root / as_of / "daily",
            selected_cache,
            codes=codes,
        )
        active_metadata = _rows(
            _load_json(project / "data" / "tradable_core_reference_kr.json"),
            label="active metadata",
        )
        official_metadata = _rows(
            _load_json(source_root / as_of / "kiwoom-master.json"),
            label="official metadata",
        )
        tape_root = attempt_root / "tape-set"
        tape_receipt = build_partitioned_shortterm_feature_tape(
            shadow_payload=shadow,
            metadata_references=[active_metadata, official_metadata],
            daily_cache_root=selected_cache,
            destination=tape_root,
            selected_profile=build_default_shortterm_profile(
                load_premarket_parameter_config()
            ),
            partition_limit=int(partition_limit),
        )
        shadow_report = run_partitioned_internal_shadow(
            tape_root / "manifest.json",
            expected_set_id=str(tape_receipt["set_id"]),
            window_sessions=int(window_sessions),
        )
        report_path = attempt_root / "partitioned-internal-shadow.json"
        write_partitioned_internal_shadow_report(report_path, shadow_report)
        receipt: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "status": "complete",
            "generated_at": current.isoformat(timespec="seconds"),
            "selection_session": session,
            "official_source_as_of": as_of,
            "research_only": True,
            "live_apply_allowed": False,
            "promotion_allowed": False,
            "orders_authorized": False,
            "runtime_connected": False,
            "partition_returns_combined": False,
            "universe_count": int(shadow.get("actual_count") or 0),
            "membership_fingerprint": shadow.get("membership_fingerprint"),
            "shadow_artifact_fingerprint": shadow.get("artifact_fingerprint"),
            "daily_cache_receipt": daily_receipt,
            "set_id": tape_receipt["set_id"],
            "set_build_receipt_id": tape_receipt["receipt_id"],
            "internal_shadow_report_id": shadow_report["report_id"],
            "selected_net_positive": shadow_report["selected_net_positive"],
            "promotion_blockers": list(shadow_report["promotion_blockers"]),
            "elapsed_seconds": round(time.monotonic() - started, 3),
            "paths": {
                "attempt_root": str(attempt_root),
                "shadow_universe": str(shadow_path),
                "set_manifest": str(tape_root / "manifest.json"),
                "internal_shadow_report": str(report_path),
            },
        }
        receipt["receipt_id"] = _sha256(receipt)
        write_json_atomic(attempt_root / "run-receipt.json", receipt)
        write_json_atomic(research / "latest.json", receipt)
        return receipt
    except Exception as exc:
        failure = {
            "schema_version": SCHEMA_VERSION,
            "status": "failed",
            "generated_at": current.isoformat(timespec="seconds"),
            "selection_session": session,
            "error_type": type(exc).__name__,
            "error": str(exc)[:500],
            "research_only": True,
            "live_apply_allowed": False,
            "orders_authorized": False,
            "attempt_root": str(attempt_root),
        }
        write_json_atomic(research / "last-failed.json", failure)
        raise
    finally:
        lock_path.unlink(missing_ok=True)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--research-root", type=Path, required=True)
    parser.add_argument("--rest-env-file", type=Path, required=True)
    parser.add_argument("--scan-path", type=Path, default=DEFAULT_SCAN_PATH)
    parser.add_argument("--selection-session")
    parser.add_argument("--target-count", type=int, default=DEFAULT_TARGET_COUNT)
    parser.add_argument("--partition-limit", type=int, default=625)
    parser.add_argument("--window-sessions", type=int, default=63)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    result = run_partitioned_research(
        project_root=args.project_root,
        research_root=args.research_root,
        rest_env_file=args.rest_env_file,
        scan_path=args.scan_path,
        now=datetime.now(KST),
        selection_session=args.selection_session,
        target_count=args.target_count,
        partition_limit=args.partition_limit,
        window_sessions=args.window_sessions,
    )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "SCHEMA_VERSION",
    "materialize_selected_daily_cache",
    "resolve_selection_session",
    "run_partitioned_research",
]
