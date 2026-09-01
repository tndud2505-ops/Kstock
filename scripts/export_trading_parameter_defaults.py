"""Export the sanitized public trading-parameter defaults artifact."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from copy import deepcopy
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.risk.premarket_parameter_policy import (  # noqa: E402
    build_public_anomaly_score_parameters,
    build_public_parameter_defaults,
    load_premarket_parameter_config,
)
from domains.strategy_parameters.runtime_profile import (  # noqa: E402
    build_checked_in_runtime_profile,
    build_runtime_profile_from_harness,
    validate_runtime_profile,
    write_runtime_profile_atomic,
)
from domains.strategy_parameters.selection_artifact import (  # noqa: E402
    load_reusable_weekly_report,
)
from domains.rs.rs_logic_domain import INDUSTRY_MOMENTUM_MODEL_VERSION  # noqa: E402
from domains.rs.rs_model_policy import (  # noqa: E402
    build_public_rs_model_contract,
    load_rs_model_policy,
)


DEFAULT_OUTPUT = ROOT / "public-web" / "public" / "data" / "parameter-defaults.json"
DEFAULT_RUNTIME_PROFILE = ROOT / "cache" / "active_trading_parameter_profile.json"
DEFAULT_HARNESS_REPORT = ROOT / "cache" / "trading_parameter_harness_latest.json"
DEFAULT_PROMOTION_ARTIFACT = ROOT / "cache" / "trading_parameter_promotion_latest.json"
DEFAULT_HARNESS_INPUT = ROOT / "cache" / "trading_parameter_harness_input.json"
DEFAULT_SHORTTERM_BASE = ROOT / "cache" / "public_shortterm_simulation_base.json"
KST = ZoneInfo("Asia/Seoul")
FORBIDDEN_PUBLIC_KEYS = {
    "account_equity_krw",
    "reference_equity_krw",
    "target_budget_krw",
    "daily_budget_krw",
    "daily_cap_krw",
    "order_amount",
    "order_price",
    "broker_account",
    "account_number",
    "positions",
    "holdings",
    "orders",
}


def _config_fingerprint() -> str:
    config = load_premarket_parameter_config()
    return hashlib.sha256(
        json.dumps(
            config,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _walk_keys(value: Any, *, path: tuple[str, ...] = ()) -> list[tuple[tuple[str, ...], str]]:
    found: list[tuple[tuple[str, ...], str]] = []
    if isinstance(value, dict):
        for raw_key, child in value.items():
            key = str(raw_key)
            child_path = (*path, key)
            found.append((child_path, key))
            found.extend(_walk_keys(child, path=child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(_walk_keys(child, path=(*path, str(index))))
    return found


def validate_public_parameter_defaults(payload: dict[str, Any]) -> None:
    expected_fingerprint = _config_fingerprint()
    if payload.get("config_fingerprint") != expected_fingerprint:
        raise ValueError("parameter defaults fingerprint does not match canonical config")
    if payload.get("schema_version") != 2:
        raise ValueError("parameter defaults schema_version must be 2")
    if payload.get("mode") != "research_default":
        raise ValueError("parameter defaults must remain research_default")

    public_scope = payload.get("public_scope")
    if not isinstance(public_scope, dict):
        raise ValueError("parameter defaults public_scope is missing")
    if public_scope.get("account_values_included") is not False:
        raise ValueError("public parameter defaults must exclude account values")
    if public_scope.get("live_order_controls_included") is not False:
        raise ValueError("public parameter defaults must exclude live order controls")

    forbidden_paths = []
    for path, key in _walk_keys(payload):
        normalized = key.strip().lower()
        if normalized in FORBIDDEN_PUBLIC_KEYS or normalized.endswith("_krw"):
            forbidden_paths.append(".".join(path))
    if forbidden_paths:
        raise ValueError(
            "public parameter defaults contain account/order values: "
            + ", ".join(sorted(forbidden_paths))
        )


def _public_pattern_parameters(parameters: dict[str, Any]) -> dict[str, Any]:
    full_volume_weight = float(parameters.get("volume_full_weight") or 0.0)
    partial_volume_weight = float(parameters.get("volume_partial_weight") or 0.0)
    adjustments = deepcopy(parameters.get("pattern_adjustments") or {})
    adjustments["MA_MIXED"] = parameters.get("mixed_ma_adjustment", -3.0)
    return {
        "component_weights": {
            "slope20": parameters.get("slope20_weight"),
            "slope60": parameters.get("slope60_weight"),
            "gap20": parameters.get("gap20_weight"),
            "gap60": parameters.get("gap60_weight"),
            "pullback": parameters.get("pullback_weight"),
            "rebound": parameters.get("rebound_weight"),
            "atr": parameters.get("atr_weight"),
            "volume": parameters.get("volume_full_weight"),
        },
        "pattern_adjustments": adjustments,
        "ranges": {
            "slope20_cap": parameters.get("slope20_cap"),
            "slope60_cap": parameters.get("slope60_cap"),
            "gap20_min": parameters.get("gap20_min"),
            "gap20_max": parameters.get("gap20_max"),
            "gap20_ideal": parameters.get("gap20_ideal"),
            "gap20_distance": parameters.get("gap20_distance"),
            "gap60_min": parameters.get("gap60_min"),
            "pullback_min": parameters.get("pullback_min"),
            "pullback_max": parameters.get("pullback_max"),
            "rebound_min": parameters.get("rebound_min"),
            "rebound_cap": parameters.get("rebound_cap"),
            "atr_min": parameters.get("atr_min"),
            "atr_max": parameters.get("atr_max"),
            "volume_full_min": parameters.get("volume_full_min"),
            "volume_full_max": parameters.get("volume_full_max"),
            "volume_partial_low_min": parameters.get("volume_partial_low_min"),
            "volume_partial_high_max": parameters.get("volume_partial_high_max"),
            "volume_partial_ratio": (
                partial_volume_weight / full_volume_weight
                if full_volume_weight > 0.0
                else 0.0
            ),
            "score_min": parameters.get("score_min"),
            "score_max": parameters.get("score_max"),
        },
    }


def _public_quality_parameters(parameters: dict[str, Any]) -> dict[str, Any]:
    return {
        "component_weights": {
            "atr": parameters.get("atr_weight"),
            "gap20": parameters.get("gap20_weight"),
            "gap60": parameters.get("gap60_weight"),
            "volume": parameters.get("volume_weight"),
        },
        "ranges": {
            "atr_min": parameters.get("atr_min"),
            "atr_max": parameters.get("atr_max"),
            "gap20_ideal": parameters.get("gap20_ideal"),
            "gap20_span": parameters.get("gap20_distance"),
            "gap60_min": parameters.get("gap60_min"),
            "gap60_max": parameters.get("gap60_max"),
            "gap60_ideal": parameters.get("gap60_ideal"),
            "gap60_span": parameters.get("gap60_distance"),
            "volume_min": parameters.get("volume_min"),
            "volume_max": parameters.get("volume_max"),
            "volume_ideal": parameters.get("volume_ideal"),
            "volume_span": parameters.get("volume_distance"),
            "score_min": parameters.get("score_min"),
            "score_max": parameters.get("score_max"),
        },
    }


def _load_valid_runtime_profile(path: Path | None) -> dict[str, Any] | None:
    if path is None:
        return None
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        return validate_runtime_profile(
            payload,
            expected_session_date=datetime.now(KST).date(),
        )
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _load_projected_weekly_profile(
    *,
    harness_report_path: Path | None,
    promotion_artifact_path: Path | None,
    harness_input_path: Path | None,
    shortterm_base_path: Path | None,
) -> dict[str, Any] | None:
    paths = (
        harness_report_path,
        promotion_artifact_path,
        harness_input_path,
        shortterm_base_path,
    )
    if any(path is None for path in paths):
        return None
    now = datetime.now(KST)
    report = load_reusable_weekly_report(
        now=now,
        harness_report_path=Path(harness_report_path),
        promotion_artifact_path=Path(promotion_artifact_path),
        harness_input_path=Path(harness_input_path),
        shortterm_base_path=Path(shortterm_base_path),
    )
    if report is None:
        return None
    profile = build_runtime_profile_from_harness(
        report,
        session_date=now.date(),
        generated_at=now,
        source_report=str(Path(harness_report_path)),
    )
    profile["parameter_refresh_mode"] = "weekly_reused"
    profile["weekly_search_date"] = str(
        report.get("scheduler_weekly_search_date")
        or report.get("scheduler_session_date")
        or ""
    )
    try:
        return validate_runtime_profile(
            profile,
            expected_session_date=now.date(),
        )
    except (TypeError, ValueError):
        return None


def _apply_runtime_profile(
    payload: dict[str, Any],
    runtime_profile: dict[str, Any],
) -> dict[str, Any]:
    result = deepcopy(payload)
    lanes = runtime_profile["lanes"]
    shortterm = lanes["shortterm"]["profile"]
    longterm = lanes["longterm"]["profile"]

    result["selection"] = {
        "requested_profile_id": str(shortterm.get("profile_id") or result["profile_id"]),
        "effective_profile_id": str(runtime_profile["profile_fingerprint"]),
        "shortterm_profile_fingerprint": str(
            runtime_profile["lanes"]["shortterm"]["profile_fingerprint"]
        ),
        "evidence_fingerprint": runtime_profile.get("evidence_fingerprint"),
        "weekly_search_date": str(runtime_profile.get("weekly_search_date") or ""),
        "status": (
            "checked_in_fallback_automatically_applied"
            if runtime_profile.get("fallback_used")
            else "validated_runtime_profile_automatically_applied"
        ),
        "fallback_profile_id": result["profile_id"],
        "source": (
            "sealed_weekly_parameter_selection"
            if runtime_profile.get("source_report")
            else "automatic_premarket_runtime_profile"
        ),
    }
    result["shortterm"]["score"] = {
        "rs": build_public_rs_model_contract(shortterm["rs_parameters"]),
        "pattern": _public_pattern_parameters(shortterm["pattern_parameters"]),
        "quality": _public_quality_parameters(shortterm["quality_parameters"]),
        "outer": deepcopy(shortterm["outer_weights"]),
        "anomaly_max_penalty": float(shortterm["max_penalty"]),
    }
    shortterm_trade_fields = (
        "minimum_total_score",
        "minimum_risk_reward",
        "wait_now_tolerance_pct",
        "maximum_positions",
        "maximum_new_buys_per_day",
        "maximum_new_buys_per_cycle",
    )
    result["shortterm"]["trade"] = {
        field: shortterm[field] for field in shortterm_trade_fields
    }
    result["longterm"]["score"] = deepcopy(
        longterm["longterm_scoring_parameters"]
    )
    longterm_trade_fields = (
        "watch_score",
        "core_score",
        "add_score",
        "hold_score",
        "trim_score",
        "exit_score",
        "maximum_positions",
        "maximum_single_position_ratio",
        "maximum_sector_ratio",
        "rebalance_sessions",
        "minimum_holding_sessions",
    )
    result["longterm"]["trade"] = {
        field: longterm[field] for field in longterm_trade_fields
    }
    result["anomaly"]["max_penalty"] = float(shortterm["max_penalty"])
    result["anomaly"]["score_parameters"] = (
        build_public_anomaly_score_parameters(shortterm["anomaly_parameters"])
    )
    return result


def export_parameter_defaults(
    output_path: Path = DEFAULT_OUTPUT,
    runtime_profile_path: Path | None = None,
    harness_report_path: Path | None = None,
    promotion_artifact_path: Path | None = None,
    harness_input_path: Path | None = None,
    shortterm_base_path: Path | None = None,
) -> dict[str, Any]:
    payload = build_public_parameter_defaults()
    runtime_profile = _load_valid_runtime_profile(runtime_profile_path)
    materialized_runtime_profile = False
    if runtime_profile is None:
        runtime_profile = _load_projected_weekly_profile(
            harness_report_path=harness_report_path,
            promotion_artifact_path=promotion_artifact_path,
            harness_input_path=harness_input_path,
            shortterm_base_path=shortterm_base_path,
        )
        materialized_runtime_profile = runtime_profile is not None
    if runtime_profile is None and runtime_profile_path is not None:
        now = datetime.now(KST)
        runtime_profile = build_checked_in_runtime_profile(
            config=load_premarket_parameter_config(),
            session_date=now.date(),
            generated_at=now,
            fallback_reasons=[
                "weekly_parameter_cache_missing_stale_or_changed"
            ],
        )
        runtime_profile["parameter_refresh_mode"] = "premarket_safe_fallback"
        runtime_profile["weekly_search_date"] = ""
        materialized_runtime_profile = True
    if materialized_runtime_profile and runtime_profile_path is not None:
        write_runtime_profile_atomic(
            runtime_profile,
            path=Path(runtime_profile_path),
        )
    if runtime_profile is not None:
        payload = _apply_runtime_profile(payload, runtime_profile)
    else:
        current_rs = dict(payload.get("shortterm", {}).get("score", {}).get("rs") or {})
        payload["shortterm"]["score"]["rs"] = build_public_rs_model_contract(current_rs)
    if load_rs_model_policy().active_model == INDUSTRY_MOMENTUM_MODEL_VERSION:
        payload["shortterm"]["score"]["quality"]["component_weights"] = {
            "atr": 100 / 3,
            "gap20": 100 / 3,
            "gap60": 100 / 3,
            "volume": 0,
        }
    validate_public_parameter_defaults(payload)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.with_name(f".{output_path.name}.{os.getpid()}.tmp")
    temporary_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary_path.replace(output_path)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--runtime-profile-path", type=Path, default=None)
    parser.add_argument("--harness-report-path", type=Path, default=None)
    parser.add_argument("--promotion-artifact-path", type=Path, default=None)
    parser.add_argument("--harness-input-path", type=Path, default=None)
    parser.add_argument("--shortterm-base-path", type=Path, default=None)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate the existing artifact without rewriting it.",
    )
    args = parser.parse_args()

    output_path = args.output.resolve()
    if args.check:
        payload = json.loads(output_path.read_text(encoding="utf-8-sig"))
        validate_public_parameter_defaults(payload)
    else:
        export_parameter_defaults(
            output_path,
            runtime_profile_path=args.runtime_profile_path,
            harness_report_path=args.harness_report_path,
            promotion_artifact_path=args.promotion_artifact_path,
            harness_input_path=args.harness_input_path,
            shortterm_base_path=args.shortterm_base_path,
        )
    print(output_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
