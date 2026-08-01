from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.risk.premarket_parameter_policy import (
    load_premarket_parameter_config,
)
from domains.strategy_parameters.evidence_adapters import (
    DEFAULT_MAXIMUM_HOLDING_SESSIONS,
    build_longterm_point_in_time_evidence,
    load_shortterm_public_base_observations,
)
from domains.strategy_parameters.profile_search import (
    build_longterm_search_profiles,
    build_shortterm_search_profiles,
)
from domains.strategy_parameters.promotion_policy import canonical_fingerprint


DEFAULT_SHORTTERM_BASE = ROOT / "cache" / "public_shortterm_simulation_base.json"
DEFAULT_LONGTERM_REVIEW_LOG = ROOT / "cache" / "longterm_review_log.json"
DEFAULT_DAILY_CACHE = ROOT / "cache" / "daily"
DEFAULT_ORDERS = ROOT / "cache" / "orders.json"
DEFAULT_POSITIONS = ROOT / "cache" / "positions.json"
DEFAULT_OUTPUT = ROOT / "cache" / "trading_parameter_harness_input.json"


def _sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    try:
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def _file_evidence(path: Path) -> dict[str, Any]:
    fingerprint = _sha256_file(path)
    try:
        stat = path.stat()
    except OSError:
        stat = None
    return {
        "kind": "file",
        "path": str(path),
        "exists": path.is_file(),
        "sha256": fingerprint,
        "size_bytes": stat.st_size if stat is not None else None,
        "modified_at_ns": stat.st_mtime_ns if stat is not None else None,
    }


def _directory_evidence(path: Path) -> dict[str, Any]:
    files = sorted(path.glob("*.pkl")) if path.is_dir() else []
    digest = hashlib.sha256()
    total_bytes = 0
    readable = True
    for item in files:
        fingerprint = _sha256_file(item)
        try:
            size = item.stat().st_size
        except OSError:
            size = 0
            readable = False
        total_bytes += size
        if fingerprint is None:
            readable = False
        digest.update(item.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(size).encode("ascii"))
        digest.update(b"\0")
        digest.update(str(fingerprint or "unreadable").encode("ascii"))
        digest.update(b"\n")
    return {
        "kind": "directory",
        "path": str(path),
        "exists": path.is_dir(),
        "sha256": digest.hexdigest() if path.is_dir() and readable else None,
        "file_count": len(files),
        "size_bytes": total_bytes,
        "content_hash_mode": "sorted_filename_size_and_file_sha256",
    }


def _read_json_object(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _source_codes(payload: dict[str, Any] | None) -> set[str]:
    if not isinstance(payload, dict):
        return set()
    rows = payload.get("symbol_meta")
    if not isinstance(rows, list):
        rows = payload.get("replays")
    if not isinstance(rows, list):
        return set()
    return {
        str(row.get("code") or "").strip()
        for row in rows
        if isinstance(row, dict) and str(row.get("code") or "").strip()
    }


def _row_codes(payload: dict[str, Any] | None, key: str) -> set[str]:
    rows = payload.get(key) if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return set()
    return {
        str(row.get("code") or "").strip()
        for row in rows
        if isinstance(row, dict) and str(row.get("code") or "").strip()
    }


def _membership_fingerprint(codes: set[str]) -> str:
    return hashlib.sha256("\n".join(sorted(codes)).encode("utf-8")).hexdigest()


def _account_source_diagnostic(
    *,
    orders_payload: dict[str, Any] | None,
    positions_payload: dict[str, Any] | None,
    source_fingerprint: str,
) -> dict[str, Any]:
    orders = (
        orders_payload.get("orders")
        if isinstance(orders_payload, dict)
        and isinstance(orders_payload.get("orders"), list)
        else []
    )
    positions = (
        positions_payload.get("positions")
        if isinstance(positions_payload, dict)
        and isinstance(positions_payload.get("positions"), dict)
        else {}
    )
    return {
        "status": "diagnostic_only",
        "candidate_specific": False,
        "account_replay_executed": False,
        "order_snapshot_count": len(orders),
        "position_snapshot_count": len(positions),
        "source_fingerprint": source_fingerprint,
        "blockers": [
            "candidate_specific_account_replay_unavailable",
            "historical_cash_reservations_marks_and_pending_lifecycle_unavailable",
        ],
    }


def _incomplete_account_evidence(
    diagnostic: dict[str, Any],
) -> dict[str, Any]:
    return {
        "status": "incomplete",
        "completeness": False,
        "diagnostic_only": True,
        "candidate_specific": False,
        "account_pnl_evaluable": False,
        "source_fingerprint": diagnostic["source_fingerprint"],
        "blockers": list(diagnostic["blockers"]),
    }


def _incomplete_optimizer_evidence(candidate_count: int) -> dict[str, Any]:
    return {
        "status": "incomplete",
        "search_space_bounded": True,
        "bounded_candidate_count": max(0, int(candidate_count)),
        "evaluated_candidate_count": 0,
        "best_observed_objective": None,
        "selected_objective": None,
        "maximum_allowed_regret": None,
        "holdout_is_independent": False,
        "independent_holdout_passed": False,
        "independent_holdout_observation_count": 0,
        "holdout_selected_objective": None,
        "holdout_baseline_objective": None,
        "minimum_holdout_delta": None,
        "selected_profile_fingerprint": None,
        "holdout_profile_fingerprint": None,
        "blockers": [
            "optimizer_results_not_yet_evaluated",
            "independent_optimizer_holdout_unavailable",
            "candidate_specific_account_objective_unavailable",
        ],
    }


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
        text=True,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as target:
            json.dump(payload, target, ensure_ascii=False, separators=(",", ":"))
            target.write("\n")
            target.flush()
            os.fsync(target.fileno())
        temporary.chmod(0o600)
        os.replace(temporary, path)
        try:
            directory_descriptor = os.open(path.parent, os.O_RDONLY)
        except OSError:
            directory_descriptor = None
        if directory_descriptor is not None:
            try:
                os.fsync(directory_descriptor)
            except OSError:
                pass
            finally:
                os.close(directory_descriptor)
    finally:
        temporary.unlink(missing_ok=True)


def build_trading_parameter_harness_input(
    *,
    shortterm_base_path: str | Path = DEFAULT_SHORTTERM_BASE,
    longterm_review_log_path: str | Path = DEFAULT_LONGTERM_REVIEW_LOG,
    daily_cache_dir: str | Path = DEFAULT_DAILY_CACHE,
    orders_path: str | Path = DEFAULT_ORDERS,
    positions_path: str | Path = DEFAULT_POSITIONS,
    embed_shortterm_observations: bool = True,
) -> dict[str, Any]:
    shortterm_path = Path(shortterm_base_path)
    longterm_path = Path(longterm_review_log_path)
    daily_path = Path(daily_cache_dir)
    orders_source = Path(orders_path)
    positions_source = Path(positions_path)
    sources = {
        "shortterm_public_base": _file_evidence(shortterm_path),
        "longterm_review_log": _file_evidence(longterm_path),
        "longterm_daily_cache": _directory_evidence(daily_path),
        "order_snapshot": _file_evidence(orders_source),
        "position_snapshot": _file_evidence(positions_source),
    }
    blockers: list[dict[str, Any]] = []

    shortterm_payload = _read_json_object(shortterm_path)
    shortterm_observations: list[dict[str, Any]] = []
    if shortterm_payload is None:
        blockers.append({"scope": "shortterm", "code": "shortterm_source_unreadable"})
    else:
        config = load_premarket_parameter_config()
        research_contract = (
            config.get("shortterm", {})
            .get("trade", {})
            .get("research_contract", {})
        )
        holding_sessions = max(
            1,
            int(
                research_contract.get(
                    "maximum_holding_sessions",
                    DEFAULT_MAXIMUM_HOLDING_SESSIONS,
                )
            ),
        )
        try:
            shortterm_observations = load_shortterm_public_base_observations(
                shortterm_path,
                maximum_holding_sessions=holding_sessions,
            )
        except (OSError, UnicodeError, ValueError, TypeError) as exc:
            blockers.append(
                {
                    "scope": "shortterm",
                    "code": "shortterm_adapter_failed",
                    "detail": type(exc).__name__,
                }
            )
    if not shortterm_observations:
        blockers.append(
            {"scope": "shortterm", "code": "shortterm_observations_unavailable"}
        )

    try:
        longterm_evidence = build_longterm_point_in_time_evidence(
            longterm_path,
            daily_cache_dir=daily_path,
        )
    except (OSError, UnicodeError, ValueError, TypeError) as exc:
        longterm_evidence = {
            "status": "needs_evidence",
            "observations": [],
            "blockers": [
                {"code": "longterm_evidence_adapter_failed", "count": 1}
            ],
            "adapter_error": type(exc).__name__,
        }
    longterm_observations = [
        dict(row)
        for row in list(longterm_evidence.get("observations") or [])
        if isinstance(row, dict)
    ]
    for row in list(longterm_evidence.get("blockers") or []):
        if isinstance(row, dict):
            blockers.append({"scope": "longterm", **row})
    if not longterm_path.is_file():
        blockers.append(
            {"scope": "longterm", "code": "longterm_review_log_unreadable"}
        )
    if not longterm_observations:
        blockers.append(
            {"scope": "longterm", "code": "longterm_observations_unavailable"}
        )

    orders_payload = _read_json_object(orders_source)
    positions_payload = _read_json_object(positions_source)
    account_source_fingerprint = canonical_fingerprint(
        {
            "orders": sources["order_snapshot"],
            "positions": sources["position_snapshot"],
        }
    )
    account_diagnostic = _account_source_diagnostic(
        orders_payload=orders_payload,
        positions_payload=positions_payload,
        source_fingerprint=account_source_fingerprint,
    )
    blockers.extend(
        {
            "scope": "all",
            "code": code,
        }
        for code in account_diagnostic["blockers"]
    )

    config = load_premarket_parameter_config()
    short_profile_count = len(build_shortterm_search_profiles(config))
    long_profile_count = len(build_longterm_search_profiles(config))
    short_optimizer = _incomplete_optimizer_evidence(short_profile_count)
    long_optimizer = _incomplete_optimizer_evidence(long_profile_count)
    blockers.append(
        {"scope": "all", "code": "independent_optimizer_holdout_unavailable"}
    )

    short_meta = (
        shortterm_payload.get("meta")
        if isinstance(shortterm_payload, dict)
        and isinstance(shortterm_payload.get("meta"), dict)
        else {}
    )
    short_codes = _source_codes(shortterm_payload)
    short_replay_codes = _row_codes(shortterm_payload, "replays")
    computed_short_membership_fingerprint = _membership_fingerprint(short_codes)
    declared_short_membership_fingerprint = str(
        short_meta.get("membership_fingerprint") or ""
    )
    short_membership_valid = bool(
        short_codes
        and short_replay_codes == short_codes
        and declared_short_membership_fingerprint
        == computed_short_membership_fingerprint
    )
    if shortterm_payload is not None and not short_membership_valid:
        blockers.append(
            {
                "scope": "shortterm",
                "code": "shortterm_membership_identity_mismatch",
            }
        )
    long_codes = {
        str(row.get("code") or "").strip()
        for row in longterm_observations
        if str(row.get("code") or "").strip()
    }
    short_point_in_time = bool(
        short_membership_valid
        and (
            short_meta.get("point_in_time_membership") is True
            or str(short_meta.get("membership_mode") or "")
            in {"point_in_time", "point_in_time_membership"}
        )
    )
    long_point_in_time = bool(
        longterm_observations
        and all(
            row.get("point_in_time_membership") is True
            and row.get("point_in_time_features") is True
            and row.get("point_in_time_price") is True
            for row in longterm_observations
        )
    )
    long_lookahead_free = bool(
        longterm_observations
        and all(row.get("lookahead_free") is True for row in longterm_observations)
    )
    embedded_shortterm_observations = (
        shortterm_observations if embed_shortterm_observations else []
    )
    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "needs_evidence",
        "shortterm_observations": embedded_shortterm_observations,
        "longterm_observations": longterm_observations,
        "account_replay_evidence": {
            "shortterm": _incomplete_account_evidence(account_diagnostic),
            "longterm": _incomplete_account_evidence(account_diagnostic),
        },
        "optimizer_coverage_evidence": {
            "shortterm": short_optimizer,
            "longterm": long_optimizer,
        },
        "provenance": {
            "shortterm": {
                "point_in_time_membership": short_point_in_time,
                "fees_slippage_included": False,
                "point_in_time_anomaly": False,
                "lookahead_free": short_point_in_time,
                "source_artifact_fingerprint": sources[
                    "shortterm_public_base"
                ]["sha256"],
            },
            "longterm": {
                "point_in_time_membership": long_point_in_time,
                "fees_slippage_included": False,
                "point_in_time_anomaly": False,
                "lookahead_free": long_lookahead_free,
                "source_artifact_fingerprint": canonical_fingerprint(
                    {
                        "review_log": sources["longterm_review_log"],
                        "daily_cache": sources["longterm_daily_cache"],
                    }
                ),
            },
        },
        "builder_evidence": {
            "status": "needs_evidence",
            "generator": {
                "name": "build_trading_parameter_harness_input",
                "schema_version": 1,
            },
            "source_artifacts": sources,
            "universe": {
                "code_count_fixed": False,
                "shortterm_code_count": len(short_codes),
                "shortterm_membership_valid": short_membership_valid,
                "shortterm_declared_membership_fingerprint": (
                    declared_short_membership_fingerprint or None
                ),
                "shortterm_computed_membership_fingerprint": (
                    computed_short_membership_fingerprint
                ),
                "shortterm_observation_code_count": len(
                    {
                        str(row.get("code") or "")
                        for row in shortterm_observations
                        if str(row.get("code") or "")
                    }
                ),
                "longterm_code_count": len(long_codes),
                "common_observation_code_count": len(short_codes & long_codes),
            },
            "observation_counts": {
                "shortterm": len(shortterm_observations),
                "shortterm_embedded": len(embedded_shortterm_observations),
                "longterm": len(longterm_observations),
            },
            "shortterm_observations_embedded": bool(
                embed_shortterm_observations
            ),
            "longterm_point_in_time_evidence": {
                key: value
                for key, value in longterm_evidence.items()
                if key != "observations"
            },
            "account_replay_diagnostic": account_diagnostic,
            "optimizer_diagnostic": {
                "shortterm_profile_count": short_profile_count,
                "longterm_profile_count": long_profile_count,
                "candidate_specific_account_objective": False,
                "independent_holdout_available": False,
            },
            "blockers": blockers,
        },
        "safety": {
            "real_account_touched": False,
            "orders_sent": False,
            "deployment_performed": False,
            "promotion_authorized": False,
        },
    }


def build_and_write_trading_parameter_harness_input(
    *,
    output_path: str | Path = DEFAULT_OUTPUT,
    shortterm_base_path: str | Path = DEFAULT_SHORTTERM_BASE,
    longterm_review_log_path: str | Path = DEFAULT_LONGTERM_REVIEW_LOG,
    daily_cache_dir: str | Path = DEFAULT_DAILY_CACHE,
    orders_path: str | Path = DEFAULT_ORDERS,
    positions_path: str | Path = DEFAULT_POSITIONS,
    embed_shortterm_observations: bool = True,
) -> dict[str, Any]:
    payload = build_trading_parameter_harness_input(
        shortterm_base_path=shortterm_base_path,
        longterm_review_log_path=longterm_review_log_path,
        daily_cache_dir=daily_cache_dir,
        orders_path=orders_path,
        positions_path=positions_path,
        embed_shortterm_observations=embed_shortterm_observations,
    )
    _atomic_write_json(Path(output_path), payload)
    return payload


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build fail-closed weekly trading parameter evidence input."
    )
    parser.add_argument("--shortterm-base", type=Path, default=DEFAULT_SHORTTERM_BASE)
    parser.add_argument(
        "--longterm-review-log",
        type=Path,
        default=DEFAULT_LONGTERM_REVIEW_LOG,
    )
    parser.add_argument("--daily-cache-dir", type=Path, default=DEFAULT_DAILY_CACHE)
    parser.add_argument("--orders", type=Path, default=DEFAULT_ORDERS)
    parser.add_argument("--positions", type=Path, default=DEFAULT_POSITIONS)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--reference-shortterm-base",
        action="store_true",
        help="record short-term evidence counts but let the harness read the base directly",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_and_write_trading_parameter_harness_input(
        shortterm_base_path=args.shortterm_base,
        longterm_review_log_path=args.longterm_review_log,
        daily_cache_dir=args.daily_cache_dir,
        orders_path=args.orders,
        positions_path=args.positions,
        output_path=args.output,
        embed_shortterm_observations=not args.reference_shortterm_base,
    )
    print(
        json.dumps(
            {
                "status": payload["status"],
                "output": str(args.output),
                "observation_counts": payload["builder_evidence"][
                    "observation_counts"
                ],
                "blocker_count": len(payload["builder_evidence"]["blockers"]),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
