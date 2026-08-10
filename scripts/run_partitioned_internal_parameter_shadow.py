#!/usr/bin/env python3
"""Run exact outer/RS/quality learning on one sealed partitioned tape set."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.recommendation.shortterm_feature_tape_set import (  # noqa: E402
    read_feature_tape_set_manifest,
)
from domains.risk.premarket_parameter_policy import (  # noqa: E402
    load_premarket_parameter_config,
)
from domains.strategy_parameters.partitioned_shortterm_evaluator import (  # noqa: E402
    MAX_PROFILE_BATCH_SIZE,
    evaluate_partitioned_shortterm_profile_batch,
)
from domains.strategy_parameters.profile_search import (  # noqa: E402
    build_default_shortterm_profile,
)
from domains.strategy_parameters.promotion_policy import (  # noqa: E402
    canonical_fingerprint,
)
from scripts.run_shortterm_internal_parameter_shadow import (  # noqa: E402
    TOP_PROFILE_COUNT,
    _legacy_final_cross_profiles,
    _outer_profiles,
    _profile_body,
    _quality_profiles,
    _rs_profiles,
)


SCHEMA_VERSION = "partitioned-shortterm-internal-shadow-v1"
SEARCH_CONTRACT = "partitioned-exact-outer-rs-quality-v1"
SUPPORTED_WINDOWS = frozenset({21, 63, 126, 252})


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


def _selection_key(row: Mapping[str, Any]) -> tuple[float, float, float, int, str]:
    def metric(name: str) -> float:
        value = row.get(name)
        return float(value) if value is not None else -1e12

    return (
        metric("objective"),
        metric("cumulative_return_pct"),
        metric("max_drawdown_pct"),
        int(row.get("trade_count") or 0),
        str(row.get("profile_id") or ""),
    )


def _compact_result(result: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: deepcopy(result.get(key))
        for key in (
            "profile_id",
            "objective",
            "cumulative_return_pct",
            "max_drawdown_pct",
            "trade_count",
            "total_sessions",
            "traded_sessions",
            "no_trade_sessions",
            "win_rate_pct",
            "average_trade_return_pct",
            "cost_bps",
            "portfolio_contract",
        )
    }


def _evaluate_stage(
    *,
    name: str,
    manifest_path: Path,
    expected_set_id: str,
    profiles: Sequence[Mapping[str, Any]],
    window_sessions: int,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    candidates = [deepcopy(dict(profile)) for profile in profiles]
    if not candidates:
        raise ValueError(f"partitioned internal shadow stage is empty: {name}")
    profile_by_id: dict[str, dict[str, Any]] = {}
    for profile in candidates:
        profile_id = str(profile.get("profile_id") or "")
        if not profile_id or profile_id in profile_by_id:
            raise ValueError(f"partitioned internal shadow profiles are invalid: {name}")
        profile_by_id[profile_id] = profile
    baseline = candidates[0]
    remaining = candidates[1:]
    evaluated: dict[str, dict[str, Any]] = {}
    batch_count = 0
    batch_size = MAX_PROFILE_BATCH_SIZE - 1
    for offset in range(0, max(1, len(remaining)), batch_size):
        batch = remaining[offset : offset + batch_size]
        report = evaluate_partitioned_shortterm_profile_batch(
            manifest_path,
            baseline_profile=baseline,
            expected_set_id=expected_set_id,
            candidate_profiles=batch,
            window_sessions=window_sessions,
        )
        if (
            report.get("research_only") is not True
            or report.get("orders_authorized") is not False
            or report.get("instrumentation", {}).get("partition_summaries_combined")
            is not False
        ):
            raise ValueError("partitioned evaluator authority contract mismatch")
        batch_count += 1
        for result in report.get("results") or []:
            profile_id = str(result.get("profile_id") or "")
            if profile_id not in profile_by_id:
                raise ValueError("partitioned evaluator returned an unknown profile")
            compact = _compact_result(result)
            existing = evaluated.get(profile_id)
            if existing is not None and _canonical_bytes(existing) != _canonical_bytes(compact):
                raise ValueError("partitioned evaluator baseline result changed across batches")
            evaluated[profile_id] = compact
    if set(evaluated) != set(profile_by_id):
        raise ValueError("partitioned evaluator stage coverage mismatch")
    ranked = sorted(evaluated.values(), key=_selection_key, reverse=True)
    winner_result = ranked[0]
    baseline_result = evaluated[str(baseline["profile_id"])]
    winner = deepcopy(profile_by_id[str(winner_result["profile_id"])])
    top_profiles = [
        deepcopy(profile_by_id[str(result["profile_id"])])
        for result in ranked[:TOP_PROFILE_COUNT]
    ]
    return winner, top_profiles, {
        "stage": name,
        "candidate_count": len(candidates),
        "batch_count": batch_count,
        "winner_profile_id": winner_result["profile_id"],
        "winner_profile_fingerprint": canonical_fingerprint(_profile_body(winner)),
        "winner_result": winner_result,
        "baseline_result": baseline_result,
        "beats_stage_baseline": (
            float(winner_result["objective"])
            > float(baseline_result["objective"]) + 1e-12
        ),
        "top_results": [
            {"rank": index, **result}
            for index, result in enumerate(ranked[:TOP_PROFILE_COUNT], 1)
        ],
    }


def run_partitioned_internal_shadow(
    manifest_path: Path,
    *,
    expected_set_id: str,
    window_sessions: int = 63,
) -> dict[str, Any]:
    if int(window_sessions) not in SUPPORTED_WINDOWS:
        raise ValueError("partitioned internal shadow window is invalid")
    manifest = read_feature_tape_set_manifest(
        Path(manifest_path),
        expected_set_id=expected_set_id,
    )
    config = load_premarket_parameter_config()
    default_profile = build_default_shortterm_profile(config)
    outer_winner, outer_top, outer_report = _evaluate_stage(
        name="outer_weights",
        manifest_path=Path(manifest_path),
        expected_set_id=expected_set_id,
        profiles=_outer_profiles(config, default_profile),
        window_sessions=window_sessions,
    )
    rs_winner, rs_top, rs_report = _evaluate_stage(
        name="rs_gap_similarity",
        manifest_path=Path(manifest_path),
        expected_set_id=expected_set_id,
        profiles=_rs_profiles(config, outer_winner),
        window_sessions=window_sessions,
    )
    quality_winner, quality_top, quality_report = _evaluate_stage(
        name="quality_components",
        manifest_path=Path(manifest_path),
        expected_set_id=expected_set_id,
        profiles=_quality_profiles(config, rs_winner),
        window_sessions=window_sessions,
    )
    final_winner, _final_top, final_report = _evaluate_stage(
        name="exact_cross_replay",
        manifest_path=Path(manifest_path),
        expected_set_id=expected_set_id,
        profiles=_legacy_final_cross_profiles(
            default_profile=default_profile,
            outer_top=outer_top,
            rs_top=rs_top,
            quality_top=quality_top,
        ),
        window_sessions=window_sessions,
    )
    blockers = [
        "research_only_no_runtime_consumer",
        "point_in_time_membership_history_required",
        "point_in_time_anomaly_evidence_required",
        "pattern_component_raw_features_required",
        "walk_forward_and_sealed_oos_required",
        "account_cash_pending_order_replay_required",
        "physical_low_memory_android_required",
    ]
    selected_net_positive = (
        float(final_report["winner_result"]["cumulative_return_pct"]) > 0.0
    )
    if not selected_net_positive:
        blockers.append("selected_net_return_not_positive")
    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "search_contract": SEARCH_CONTRACT,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "research_only": True,
        "live_apply_allowed": False,
        "promotion_allowed": False,
        "orders_authorized": False,
        "runtime_connected": False,
        "set_id": manifest["set_id"],
        "universe_count": manifest["universe_count"],
        "partition_count": len(manifest["partitions"]),
        "window_sessions": int(window_sessions),
        "all_metrics_from_exact_global_replay": True,
        "partition_returns_combined": False,
        "pattern_components_learned": False,
        "anomaly_parameters_learned": False,
        "selected_net_positive": selected_net_positive,
        "selected_profile": final_winner,
        "selected_profile_fingerprint": canonical_fingerprint(
            _profile_body(final_winner)
        ),
        "stages": [outer_report, rs_report, quality_report, final_report],
        "promotion_blockers": blockers,
    }
    report["report_id"] = _sha256(report)
    return report


def write_partitioned_internal_shadow_report(
    destination: Path,
    report: Mapping[str, Any],
) -> None:
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise ValueError("partitioned internal shadow report is create-only")
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    try:
        with temporary.open("xb") as handle:
            handle.write(_canonical_bytes(dict(report)) + b"\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.rename(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--expected-set-id", required=True)
    parser.add_argument("--window-sessions", type=int, default=63)
    parser.add_argument("--output", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    report = run_partitioned_internal_shadow(
        args.manifest,
        expected_set_id=args.expected_set_id,
        window_sessions=args.window_sessions,
    )
    write_partitioned_internal_shadow_report(args.output, report)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "SCHEMA_VERSION",
    "SEARCH_CONTRACT",
    "run_partitioned_internal_shadow",
    "write_partitioned_internal_shadow_report",
]
