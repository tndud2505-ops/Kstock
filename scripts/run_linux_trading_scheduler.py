"""Run private trading clocks independently from the long public-data pipeline.

This scheduler never runs the public collection or deployment pipeline. It
owns premarket weight selection, short-term autotrade recovery, preclose
current-price reranking, and long-term close/open events.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import pickle
import subprocess
import sys
import threading
import time
from copy import deepcopy
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from domains.execution.execution_cost_learning import build_execution_cost_report
from domains.risk.premarket_parameter_policy import (
    load_premarket_parameter_config,
)
from domains.strategy_parameters.promotion_policy import (
    build_atomic_promotion_decision,
    canonical_fingerprint,
    write_json_atomic,
)
from domains.strategy_parameters.deployment_profile import (
    DEFAULT_SEALED_PROFILE_PATH,
    build_deployment_runtime_profile,
    current_source_commit,
    load_deployment_score_profile,
)
from domains.strategy_parameters.runtime_profile import (
    RECENT_WINDOW_EXACT_CONTRACT_FIELDS,
    build_checked_in_runtime_profile,
    build_runtime_profile_from_harness,
    config_fingerprint,
    recent_window_selection_contract_valid,
    recent_window_profile_set_contract,
    validate_runtime_profile,
    write_runtime_profile_atomic,
)
from domains.strategy_parameters.selection_artifact import (
    current_scheduler_inputs as shared_current_scheduler_inputs,
    file_fingerprint as shared_file_fingerprint,
    harness_input_semantic_fingerprint as shared_harness_input_semantic_fingerprint,
    load_reusable_weekly_report,
    weekly_report_is_fresh,
)
from domains.strategy_parameters.weekly_search_catchup import (
    WeeklySearchCatchupCoordinator,
    WeeklySearchCatchupPolicy,
)
from domains.strategy_parameters.research_journal import (
    canonical_journal_path,
    canonical_fingerprint as research_fingerprint,
    membership_fingerprint,
    produce_research_journal_capture,
)
from domains.universe.tradable_core import load_runtime_tradable_core_codes
from scripts.build_trading_parameter_harness_input import (
    build_and_write_trading_parameter_harness_input,
)
from scripts import run_linux_autotrade_scheduler as base
from scripts.market_data_lifecycle import (
    latest_completed_session_date,
    parse_closed_dates,
)
from scripts.run_trading_parameter_harness import run_harness


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STATUS_PATH = ROOT / "tmp" / "linux_trading_orchestrator.last.json"
DEFAULT_HARNESS_INPUT_NAME = "trading_parameter_harness_input.json"
DEFAULT_SHORTTERM_BASE_NAME = "public_shortterm_simulation_base.json"
DEFAULT_HARNESS_REPORT_NAME = "trading_parameter_harness_latest.json"
DEFAULT_PROMOTION_ARTIFACT_NAME = "trading_parameter_promotion_latest.json"
DEFAULT_ACTIVE_PROFILE_NAME = "active_trading_parameter_profile.json"
DEFAULT_LAST_PROMOTED_ENVELOPE_NAME = (
    "trading_parameter_last_promoted_envelope.json"
)
DEFAULT_WEEKLY_CACHE_RECEIPT_NAME = "weekly_parameter_cache_receipt.json"
DEFAULT_RESEARCH_JOURNAL_DIR = "strategy_parameter_research_journal"
DEFAULT_INTERNAL_CANARY_DIR = "strategy-parameter-internal-canary"
DEFAULT_EXECUTION_COST_REPORT_NAME = "execution_cost_latest.json"
WEEKLY_PARAMETER_WORKER_ENV_KEYS = (
    "PATH",
    "PYTHONPATH",
    "PYTHONHOME",
    "VIRTUAL_ENV",
    "LD_LIBRARY_PATH",
    "LANG",
    "LC_ALL",
    "TZ",
    "TMPDIR",
    "TMP",
    "TEMP",
    "SYSTEMROOT",
    "WINDIR",
)


def _clock_minutes(value: str) -> int:
    hour, minute = base._parse_clock(value)
    return hour * 60 + minute


def _minutes_now(now: datetime) -> int:
    current = now.astimezone(base.KST)
    return current.hour * 60 + current.minute


def _next_weekly_clock(now: datetime, weekday: int, value: str) -> datetime:
    current = now.astimezone(base.KST)
    hour, minute = base._parse_clock(value)
    days_ahead = (weekday - current.weekday()) % 7
    candidate = (current + timedelta(days=days_ahead)).replace(
        hour=hour,
        minute=minute,
        second=0,
        microsecond=0,
    )
    if candidate <= current:
        candidate += timedelta(days=7)
    return candidate


def _is_first_krx_trading_session_of_week(
    now: datetime,
    *,
    closed_dates: frozenset[str],
) -> bool:
    current = now.astimezone(base.KST)
    monday = current.date() - timedelta(days=current.weekday())
    candidate = monday
    for _ in range(5):
        if (
            candidate.weekday() < 5
            and candidate.strftime("%Y%m%d") not in closed_dates
        ):
            return current.date() == candidate
        candidate += timedelta(days=1)
    return False


def _response_value(payload: dict[str, Any]) -> Any:
    return payload.get("data") if "data" in payload else payload


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed == parsed and abs(parsed) != float("inf") else None


def _source_as_of(payload: Any, *candidates: Any) -> str:
    values = [
        *candidates,
        payload.get("generated_at") if isinstance(payload, dict) else None,
        payload.get("snapshot_at") if isinstance(payload, dict) else None,
        payload.get("scanned_at") if isinstance(payload, dict) else None,
        payload.get("last_updated_at") if isinstance(payload, dict) else None,
    ]
    for value in values:
        token = str(value or "").strip()
        if not token:
            continue
        try:
            parsed = datetime.fromisoformat(token.replace("Z", "+00:00"))
        except ValueError:
            continue
        if parsed.tzinfo is not None and parsed.utcoffset() is not None:
            return parsed.isoformat(timespec="seconds")
    return ""


def _source_fingerprint(
    payload: Any,
    *,
    as_of: str,
    maximum_age_seconds: int,
) -> dict[str, Any]:
    return {
        "fingerprint": research_fingerprint(payload),
        "as_of": as_of,
        "maximum_age_seconds": int(maximum_age_seconds),
    }


def _working_buy_reservations(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    working_statuses = {"SUBMITTED", "PARTIAL", "ACCEPTED", "PENDING", "WORKING"}
    output: list[dict[str, Any]] = []
    for row in rows:
        side = str(row.get("side") or row.get("action") or "").upper()
        source_status = str(row.get("status") or row.get("order_status") or "").upper()
        if side != "BUY":
            continue
        status = source_status if source_status in working_statuses else "WORKING"
        quantity = _number(row.get("remaining_qty"))
        if quantity is None or quantity <= 0:
            quantity = _number(
                row.get("qty") or row.get("quantity") or row.get("order_qty")
            )
        price = _number(
            row.get("submitted_price")
            or row.get("limit_price")
            or row.get("price")
        )
        notional = _number(row.get("reserved_notional_krw"))
        if notional is None and quantity is not None and price is not None:
            notional = quantity * price
        output.append(
            {
                "order_id": str(
                    row.get("order_id")
                    or row.get("broker_order_no")
                    or row.get("order_no")
                    or row.get("id")
                    or ""
                ),
                "code": str(row.get("code") or "").strip(),
                "side": "BUY",
                "status": status,
                "source_status": source_status or None,
                "quantity": quantity,
                "limit_price": price,
                "reserved_notional_krw": notional,
                "strategy_scope": str(
                    row.get("strategy_scope") or row.get("lane") or ""
                ),
                "submitted_at": row.get("submitted_at") or row.get("ts"),
                "source_row_fingerprint": research_fingerprint(row),
            }
        )
    return output


def _validated_shortterm_research_candidates(
    value: Any,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Validate the unpaginated research candidate contract fail closed."""

    if not isinstance(value, dict):
        return [], ["shortterm_research_candidate_contract_missing"]
    blockers: list[str] = []
    if value.get("schema") != "kiwom.strategy-parameter-shortterm-candidates.v1":
        blockers.append("shortterm_research_candidate_schema_mismatch")
    if value.get("schema_version") != 1:
        blockers.append("shortterm_research_candidate_schema_version_mismatch")
    if value.get("status") != "complete" or value.get("research_only") is not True:
        blockers.append("shortterm_research_candidate_status_incomplete")
    raw_candidates = value.get("candidates")
    candidates = (
        [dict(row) for row in raw_candidates if isinstance(row, dict)]
        if isinstance(raw_candidates, list)
        else []
    )
    try:
        declared_count = int(value.get("candidate_count"))
    except (TypeError, ValueError, OverflowError):
        declared_count = -1
    complete_zero = bool(
        declared_count == 0
        and not candidates
        and isinstance(value.get("source"), dict)
        and value["source"].get("source_scan_complete") is True
        and int(value["source"].get("source_universe_count") or 0) > 0
        and len(str(value["source"].get("source_universe_membership_fingerprint") or ""))
        == 64
        and len(str(value["source"].get("source_scan_fingerprint") or "")) == 64
    )
    if declared_count < 0 or (declared_count == 0 and not complete_zero):
        blockers.append("shortterm_research_candidate_zero_without_complete_scan")
    if declared_count != len(candidates) or (
        isinstance(raw_candidates, list) and len(candidates) != len(raw_candidates)
    ):
        blockers.append("shortterm_research_candidate_count_mismatch")

    codes = [str(row.get("code") or "").strip().removeprefix("A") for row in candidates]
    if any(len(code) != 6 or not code.isdigit() for code in codes):
        blockers.append("shortterm_research_candidate_code_invalid")
    expected_codes = sorted(codes)
    declared_codes = value.get("membership_codes")
    if not isinstance(declared_codes, list) or [str(code) for code in declared_codes] != expected_codes:
        blockers.append("shortterm_research_candidate_membership_codes_mismatch")
    if len(set(codes)) != len(codes):
        blockers.append("shortterm_research_candidate_membership_duplicate")
    if str(value.get("membership_fingerprint") or "") != membership_fingerprint(codes):
        blockers.append("shortterm_research_candidate_membership_fingerprint_mismatch")
    if str(value.get("candidate_payload_fingerprint") or "") != research_fingerprint(
        candidates
    ):
        blockers.append("shortterm_research_candidate_payload_fingerprint_mismatch")
    source = value.get("source")
    if not isinstance(source, dict) or str(value.get("source_fingerprint") or "") != research_fingerprint(
        source if isinstance(source, dict) else {}
    ):
        blockers.append("shortterm_research_candidate_source_fingerprint_mismatch")
    if (
        not isinstance(source, dict)
        or str(source.get("candidate_payload_fingerprint") or "")
        != str(value.get("candidate_payload_fingerprint") or "")
    ):
        blockers.append("shortterm_research_candidate_source_payload_mismatch")
    freshness = value.get("freshness")
    scan_age = _number(freshness.get("scan_age_minutes")) if isinstance(freshness, dict) else None
    maximum_scan_age = (
        _number(freshness.get("maximum_scan_age_minutes"))
        if isinstance(freshness, dict)
        else None
    )
    if (
        not isinstance(freshness, dict)
        or freshness.get("status") != "fresh"
        or not str(freshness.get("scanned_at") or "")
        or not str(freshness.get("built_at") or "")
        or scan_age is None
        or maximum_scan_age is None
        or scan_age < 0
        or maximum_scan_age <= 0
        or scan_age > maximum_scan_age
    ):
        blockers.append("shortterm_research_candidate_freshness_invalid")
    if (
        not isinstance(source, dict)
        or not isinstance(freshness, dict)
        or str(source.get("scanned_at") or "")
        != str(freshness.get("scanned_at") or "")
        or str(source.get("built_at") or "")
        != str(freshness.get("built_at") or "")
    ):
        blockers.append("shortterm_research_candidate_freshness_source_mismatch")
    safety = value.get("safety")
    if not isinstance(safety, dict) or any(
        (
            safety.get("state_mutated") is not False,
            safety.get("broker_read_performed") is not False,
            safety.get("broker_write_authority") is not False,
            safety.get("orders_authorized") is not False,
            safety.get("orders_submitted") != 0,
        )
    ):
        blockers.append("shortterm_research_candidate_safety_contract_invalid")
    return candidates, sorted(set(blockers))


def _validated_longterm_research_candidates(
    value: Any,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Validate the full-board point-in-time long-term contract fail closed."""

    prefix = "longterm_research_candidate"
    if not isinstance(value, dict):
        return [], [f"{prefix}_contract_missing"]
    blockers: list[str] = []
    if value.get("schema") != "kiwom.strategy-parameter-longterm-candidates.v1":
        blockers.append(f"{prefix}_schema_mismatch")
    if value.get("schema_version") != 1:
        blockers.append(f"{prefix}_schema_version_mismatch")
    if value.get("status") != "complete" or value.get("research_only") is not True:
        blockers.append(f"{prefix}_status_incomplete")

    raw_candidates = value.get("candidates")
    candidates = (
        [dict(row) for row in raw_candidates if isinstance(row, dict)]
        if isinstance(raw_candidates, list)
        else []
    )
    try:
        declared_count = int(value.get("candidate_count"))
    except (TypeError, ValueError, OverflowError):
        declared_count = -1
    if declared_count < 0 or declared_count != len(candidates) or (
        isinstance(raw_candidates, list) and len(candidates) != len(raw_candidates)
    ):
        blockers.append(f"{prefix}_count_mismatch")

    codes = [str(row.get("code") or "").strip().removeprefix("A") for row in candidates]
    if any(len(code) != 6 or not code.isdigit() for code in codes):
        blockers.append(f"{prefix}_code_invalid")
    declared_codes = value.get("membership_codes")
    if not isinstance(declared_codes, list) or [str(code) for code in declared_codes] != sorted(codes):
        blockers.append(f"{prefix}_membership_codes_mismatch")
    if len(set(codes)) != len(codes):
        blockers.append(f"{prefix}_membership_duplicate")
    if str(value.get("membership_fingerprint") or "") != membership_fingerprint(codes):
        blockers.append(f"{prefix}_membership_fingerprint_mismatch")
    if str(value.get("candidate_payload_fingerprint") or "") != research_fingerprint(candidates):
        blockers.append(f"{prefix}_payload_fingerprint_mismatch")

    source = value.get("source")
    if not isinstance(source, dict) or str(value.get("source_fingerprint") or "") != research_fingerprint(
        source if isinstance(source, dict) else {}
    ):
        blockers.append(f"{prefix}_source_fingerprint_mismatch")
    source_codes = (
        [str(code).strip().removeprefix("A") for code in source.get("source_universe_codes", [])]
        if isinstance(source, dict) and isinstance(source.get("source_universe_codes"), list)
        else []
    )
    try:
        source_count = int(source.get("source_universe_count")) if isinstance(source, dict) else 0
    except (TypeError, ValueError, OverflowError):
        source_count = 0
    source_membership_fingerprint = membership_fingerprint(source_codes)
    if (
        not isinstance(source, dict)
        or source.get("source_scan_status") != "complete"
        or source_count <= 0
        or source_count != len(source_codes)
        or len(set(source_codes)) != len(source_codes)
        or any(len(code) != 6 or not code.isdigit() for code in source_codes)
        or str(source.get("source_universe_membership_fingerprint") or "")
        != source_membership_fingerprint
        or len(str(source.get("source_scan_fingerprint") or "")) != 64
        or not set(codes).issubset(set(source_codes))
    ):
        blockers.append(f"{prefix}_full_board_proof_invalid")
    if (
        not isinstance(source, dict)
        or str(source.get("candidate_payload_fingerprint") or "")
        != str(value.get("candidate_payload_fingerprint") or "")
    ):
        blockers.append(f"{prefix}_source_payload_mismatch")

    freshness = value.get("freshness")
    freshness_fields = (
        "generated_at",
        "snapshot_scanned_at",
        "research_updated_at",
    )
    parsed_freshness: dict[str, datetime] = {}
    if isinstance(freshness, dict):
        for field in freshness_fields:
            try:
                parsed = datetime.fromisoformat(
                    str(freshness.get(field) or "").replace("Z", "+00:00")
                )
            except ValueError:
                continue
            if parsed.tzinfo is not None and parsed.utcoffset() is not None:
                parsed_freshness[field] = parsed
    if (
        not isinstance(freshness, dict)
        or freshness.get("status") != "fresh"
        or len(parsed_freshness) != len(freshness_fields)
        or not isinstance(source, dict)
        or any(str(source.get(field) or "") != str(freshness.get(field) or "") for field in freshness_fields)
        or (
            len(parsed_freshness) == len(freshness_fields)
            and parsed_freshness["snapshot_scanned_at"] > parsed_freshness["generated_at"]
        )
    ):
        blockers.append(f"{prefix}_freshness_invalid")

    point_in_time = value.get("point_in_time")
    valid_zero = declared_count == 0 and not candidates
    if (
        not isinstance(point_in_time, dict)
        or point_in_time.get("membership_verified") is not True
        or str(point_in_time.get("source_scan_fingerprint") or "")
        != str(source.get("source_scan_fingerprint") or "")
        or (
            not valid_zero
            and (
                point_in_time.get("status") != "verified"
                or point_in_time.get("features_verified") is not True
                or point_in_time.get("price_verified") is not True
                or point_in_time.get("lookahead_free") is not True
            )
        )
        or (
            valid_zero
            and point_in_time.get("status")
            != "membership_verified_empty_candidate_set"
        )
    ):
        blockers.append(f"{prefix}_point_in_time_invalid")

    safety = value.get("safety")
    if not isinstance(safety, dict) or any(
        (
            safety.get("state_mutated") is not False,
            safety.get("broker_read_performed") is not False,
            safety.get("broker_write_authority") is not False,
            safety.get("orders_authorized") is not False,
            safety.get("orders_submitted") != 0,
        )
    ):
        blockers.append(f"{prefix}_safety_contract_invalid")
    return candidates, sorted(set(blockers))


def _candidate_templates(
    rows: list[dict[str, Any]],
    *,
    lane: str,
    longterm_actions: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    action_by_code = longterm_actions or {}
    for index, row in enumerate(rows):
        code = str(row.get("code") or "").strip()
        explicit_template = next(
            (
                row.get(key)
                for key in (
                    "order_template",
                    "trade_plan",
                    "order_plan",
                    "next_session_order",
                )
                if isinstance(row.get(key), dict)
            ),
            None,
        )
        if lane == "longterm":
            explicit_template = action_by_code.get(code) or explicit_template
        if explicit_template is None:
            explicit_template = {
                "action": "NO_ORDER",
                "reason": "candidate_has_no_planned_order",
            }
        raw_template = deepcopy(explicit_template)
        explicit_action = str(raw_template.get("action") or "").upper()
        execution_status = str(
            raw_template.get("execution_status")
            or row.get("runtime_execution_status")
            or row.get("execution_status")
            or ""
        ).upper()
        trade_side = str(
            raw_template.get("trade_side") or row.get("trade_side") or ""
        ).upper()
        if not explicit_action:
            explicit_action = (
                "BUY"
                if lane == "shortterm"
                and execution_status == "NOW"
                and trade_side not in {"AVOID", "SHORT", "SELL"}
                else "NO_ORDER"
            )
        if explicit_action not in {"BUY", "ADD"}:
            explicit_template = {
                **raw_template,
                "action": "NO_ORDER",
                "replay_eligible": False,
                "reason": str(
                    raw_template.get("reason")
                    or f"non_buy_action_or_status:{explicit_action or execution_status or 'missing'}"
                ),
            }
        else:
            explicit_template = {
                "action": "RESEARCH_BUY_INTENT",
                "requested_action": explicit_action,
                "replay_eligible": True,
                "hypothetical": True,
                "broker_order": False,
                "broker_order_status": None,
                "entry_min": _row_value(raw_template, "entry_min"),
                "entry_max": _row_value(
                    raw_template,
                    "entry_max",
                    "limit_price",
                    "submitted_price",
                    "price",
                ),
                "stop_loss": raw_template.get("stop_loss"),
                "signal_quantity": _row_value(
                    raw_template,
                    "quantity",
                    "qty",
                    "order_qty",
                ),
                "execution_status": execution_status or None,
                "trade_side": trade_side or None,
                "source_intent": raw_template,
            }
        output.append(
            {
                "lane": lane,
                "code": code,
                "rank": row.get("rank") or row.get("watch_rank") or index + 1,
                "score": row.get("runtime_total_score")
                or row.get("total_score")
                or row.get("score"),
                "order_template": deepcopy(explicit_template),
                "order_template_fingerprint": research_fingerprint(
                    explicit_template
                ),
                "candidate": deepcopy(row),
                "candidate_fingerprint": research_fingerprint(row),
            }
        )
    return output


def _row_value(row: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            return value
    return None


def _normalized_session_token(value: Any) -> str:
    token = str(value or "").strip().replace("-", "")[:8]
    return token if len(token) == 8 and token.isdigit() else ""


def _daily_frame_rows(path: Path) -> list[dict[str, Any]]:
    try:
        with path.open("rb") as source:
            frame = pickle.load(source)
    except (
        OSError,
        pickle.PickleError,
        EOFError,
        AttributeError,
        ImportError,
        ValueError,
    ):
        return []
    if not hasattr(frame, "columns") or not hasattr(frame, "to_dict"):
        return []
    try:
        return [dict(row) for row in frame.to_dict(orient="records")]
    except (TypeError, ValueError):
        return []


def _session_bar_from_cache(
    cache_root: Path,
    *,
    code: str,
    session_date: str,
) -> dict[str, Any] | None:
    target = session_date.replace("-", "")
    for row in _daily_frame_rows(cache_root / f"{code}.pkl"):
        if _normalized_session_token(_row_value(row, "date", "Date")) != target:
            continue
        bar = {
            "code": code,
            "open": _number(_row_value(row, "open", "Open")),
            "high": _number(_row_value(row, "high", "High")),
            "low": _number(_row_value(row, "low", "Low")),
            "close": _number(_row_value(row, "close", "Close")),
        }
        values = [bar[field] for field in ("open", "high", "low", "close")]
        if any(value is None or value <= 0 for value in values):
            return None
        if bar["low"] > min(bar["open"], bar["close"]):
            return None
        if bar["high"] < max(bar["open"], bar["close"]):
            return None
        bar["source_fingerprint"] = research_fingerprint(row)
        return bar
    return None


def _prior_session_dates_from_cache(
    cache_root: Path,
    *,
    codes: list[str],
    session_date: str,
    count: int = 20,
) -> list[str]:
    target = session_date.replace("-", "")
    for code in codes:
        dates = sorted(
            {
                _normalized_session_token(_row_value(row, "date", "Date"))
                for row in _daily_frame_rows(cache_root / f"{code}.pkl")
            }
            - {""}
        )
        prior = [value for value in dates if value < target]
        if len(prior) >= count:
            return [f"{value[:4]}-{value[4:6]}-{value[6:]}" for value in prior[-count:]]
    return []


def _order_identifier(row: dict[str, Any]) -> str:
    return str(
        _row_value(row, "order_id", "broker_order_no", "order_no", "id") or ""
    ).strip()


def _order_session(row: dict[str, Any]) -> str:
    token = str(_row_value(row, "submitted_at", "created_at", "ts", "date") or "")
    return token[:10]


def _prior_committed_buys(
    orders: list[dict[str, Any]],
    *,
    prior_session_dates: list[str],
) -> tuple[list[dict[str, Any]], list[str]]:
    amounts = {session: 0.0 for session in prior_session_dates}
    blockers: list[str] = []
    excluded = {"CANCELLED", "CANCELED", "REJECTED", "FAILED"}
    for row in orders:
        if str(_row_value(row, "side", "action") or "").upper() != "BUY":
            continue
        session = _order_session(row)
        if session not in amounts:
            continue
        if str(_row_value(row, "status", "order_status") or "").upper() in excluded:
            continue
        quantity = _number(_row_value(row, "qty", "quantity", "order_qty"))
        price = _number(
            _row_value(row, "submitted_price", "limit_price", "price")
        )
        if quantity is None or quantity <= 0 or price is None or price <= 0:
            blockers.append(f"prior_committed_order_incomplete:{_order_identifier(row)}")
            continue
        amounts[session] += quantity * price
    return (
        [
            {"date": session, "amount": round(amounts[session], 4)}
            for session in prior_session_dates
        ],
        blockers,
    )


class LinuxTradingScheduler:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        previous_status = base._json_load(args.status_path)
        delegate_args = base.parse_args(
            [
                "--project-root",
                str(args.project_root),
                "--trading-api-base",
                str(args.trading_api_base),
                "--status-path",
                str(args.status_path),
                "--skip-deploy",
            ]
        )
        delegate_args.preclose_prepare_at = args.preclose_prepare_at
        delegate_args.preclose_rerank_at = args.preclose_rerank_at
        delegate_args.preclose_submit_deadline = args.preclose_submit_deadline
        delegate_args.autotrade_start_at = args.autotrade_start_at
        delegate_args.autotrade_start_window_end = args.autotrade_start_window_end
        self.delegate = base.LinuxAutotradeScheduler(delegate_args)
        self.root = args.project_root.resolve()
        self.harness_input_path = self._configured_path(
            args.parameter_harness_input,
            DEFAULT_HARNESS_INPUT_NAME,
        )
        self.shortterm_base_path = self._configured_path(
            args.shortterm_simulation_base,
            DEFAULT_SHORTTERM_BASE_NAME,
        )
        self.harness_report_path = self._configured_path(
            args.parameter_harness_report,
            DEFAULT_HARNESS_REPORT_NAME,
        )
        self.promotion_artifact_path = self._configured_path(
            args.parameter_promotion_artifact,
            DEFAULT_PROMOTION_ARTIFACT_NAME,
        )
        self.active_profile_path = self._configured_path(
            args.active_parameter_profile,
            DEFAULT_ACTIVE_PROFILE_NAME,
        )
        self.deployment_score_profile_path = self.root / "cache" / DEFAULT_SEALED_PROFILE_PATH.name
        self.last_promoted_envelope_path = (
            self.root / "cache" / DEFAULT_LAST_PROMOTED_ENVELOPE_NAME
        )
        self.weekly_cache_receipt_path = (
            self.root / "cache" / DEFAULT_WEEKLY_CACHE_RECEIPT_NAME
        )
        self.research_journal_root = self._configured_directory(
            args.research_journal_root,
            DEFAULT_RESEARCH_JOURNAL_DIR,
        )
        self.internal_canary_root = self._configured_directory(
            args.internal_canary_root,
            DEFAULT_INTERNAL_CANARY_DIR,
        )
        self.internal_canary_report_path = self.internal_canary_root / "latest.json"
        self.execution_cost_report_path = (
            self.root / "cache" / DEFAULT_EXECUTION_COST_REPORT_NAME
        )
        self.weekly_catchup = WeeklySearchCatchupCoordinator(
            state_root=self.root / "cache" / "weekly_search_catchup",
            policy=WeeklySearchCatchupPolicy(),
        )
        self.now = lambda: datetime.now(base.KST)
        self._status_lock = threading.Lock()
        self._evening_thread: threading.Thread | None = None
        self.runtime_status: dict[str, Any] = {
            "scheduler": "linux_trading_scheduler",
            "status": "running",
            "ok": True,
            "started_at": self.now().isoformat(timespec="seconds"),
            "last_premarket_weights": None,
            "last_weekly_parameter_cache": None,
            "last_weekly_parameter_catchup": None,
            "last_weekly_internal_canary": None,
            "last_execution_cost_learning": None,
            "last_longterm_review_capture": None,
            "last_longterm_close": None,
            "last_longterm_open": None,
            "last_preclose_outcome": None,
            "last_research_journal_premarket": None,
            "last_research_journal_close": None,
            "event_attempts": {},
        }
        # The per-day success marker prevents duplicate premarket work after a
        # container restart. Preserve the matching result evidence as well so
        # deploy activation can still verify what the marker represents.
        if (
            isinstance(previous_status, dict)
            and previous_status.get("scheduler") == "linux_trading_scheduler"
            and isinstance(previous_status.get("last_premarket_weights"), dict)
        ):
            self.runtime_status["last_premarket_weights"] = dict(
                previous_status["last_premarket_weights"]
            )
        if isinstance(previous_status, dict) and previous_status.get("scheduler") == "linux_trading_scheduler":
            for key in ("last_longterm_review_capture", "last_longterm_close", "last_longterm_open"):
                if isinstance(previous_status.get(key), dict):
                    self.runtime_status[key] = dict(previous_status[key])
            if isinstance(previous_status.get("event_attempts"), dict):
                self.runtime_status["event_attempts"] = {
                    event: at for event, at in previous_status["event_attempts"].items()
                    if (age := base._age_minutes(at, now=self.now())) is not None and age >= 0
                }
        restored_weekly_cache = self._load_weekly_parameter_cache_receipt()
        if restored_weekly_cache is not None:
            self.runtime_status["last_weekly_parameter_cache"] = (
                restored_weekly_cache
            )

    def _configured_path(
        self,
        configured: Path | None,
        default_name: str,
    ) -> Path:
        if configured is None:
            return self.root / "cache" / default_name
        path = Path(configured)
        return path if path.is_absolute() else self.root / path

    def _configured_directory(
        self,
        configured: Path | None,
        default_name: str,
    ) -> Path:
        if configured is None:
            return self.root / "cache" / default_name
        path = Path(configured)
        return path if path.is_absolute() else self.root / path

    @staticmethod
    def _compact_status_reviews(payload: dict[str, Any]) -> dict[str, Any]:
        # Capture persists the full candidate evidence in the review journal
        # before returning. Keep its identity/counts here, not two copies of
        # that evidence in every scheduler heartbeat. Copy only these branches
        # so callers and the journal response retain their complete data.
        def compact(capture: Any) -> Any:
            if not isinstance(capture, dict):
                return capture
            response = capture.get("response")
            if not isinstance(response, dict) or not (
                response.get("review_id") and response.get("review_snapshot_fingerprint")
            ):
                return capture
            return {**capture, "response": {
                key: value for key, value in response.items() if key != "candidates"
            }}

        body = dict(payload)
        if "last_longterm_review_capture" in body:
            body["last_longterm_review_capture"] = compact(body["last_longterm_review_capture"])
        close = body.get("last_longterm_close")
        if isinstance(close, dict) and "review_capture" in close:
            body["last_longterm_close"] = {**close, "review_capture": compact(close["review_capture"])}
        return body

    def _write_status(self, payload: dict[str, Any]) -> dict[str, Any]:
        body = self._compact_status_reviews(payload)
        with self._status_lock:
            # A heartbeat writer may hold this lock while serializing status.
            # Timestamp this write after that wait so it cannot publish an
            # older heartbeat over the writer that just released the lock.
            body["heartbeat_at"] = self.now().isoformat(timespec="seconds")
            base._write_json_atomic(self.args.status_path, body)
        return body

    def _refresh_heartbeat(self) -> dict[str, Any]:
        with self._status_lock:
            payload = base._json_load(self.args.status_path)
            if not isinstance(payload, dict):
                payload = {
                    **self.runtime_status,
                    "now": self.now().isoformat(timespec="seconds"),
                }
            payload = self._compact_status_reviews(payload)
            payload["heartbeat_at"] = self.now().isoformat(timespec="seconds")
            base._write_json_atomic(self.args.status_path, payload)
        return payload

    def _heartbeat_loop(self, stop_event: threading.Event) -> None:
        interval = min(30, max(5, int(self.args.poll_seconds)))
        while not stop_event.wait(interval):
            self._refresh_heartbeat()

    def _api_url(self, path: str) -> str:
        return self.args.trading_api_base.rstrip("/") + "/" + path.lstrip("/")

    def _marker(self, event: str, now: datetime) -> Path:
        return base._marker_path(self.root, event, now)

    def _retry_due(self, event: str, now: datetime, *, record: bool = True) -> bool:
        attempts = self.runtime_status.setdefault("event_attempts", {})
        previous = attempts.get(event) if isinstance(attempts, dict) else None
        age = base._age_minutes(previous, now=now)
        if age is not None and age < float(self.args.retry_seconds) / 60.0:
            return False
        if record and isinstance(attempts, dict):
            attempts[event] = now.isoformat(timespec="seconds")
        return True

    def _research_api_get(self, path: str, *, timeout_seconds: float = 30.0) -> tuple[Any, dict[str, Any]]:
        response = base._http_json(
            "GET",
            self._api_url(path),
            timeout_seconds=timeout_seconds,
        )
        return _response_value(response), response

    def _previous_research_overlay_state(
        self,
        *,
        session_date: str,
        expected_previous_session: str,
    ) -> tuple[dict[str, Any] | None, str | None]:
        if not expected_previous_session or not expected_previous_session < session_date:
            return None, "expected_previous_completed_session_invalid"
        path = (
            self.research_journal_root
            / expected_previous_session
            / "close.json"
        )
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return None, "expected_previous_close_journal_missing"
        if not isinstance(payload, dict) or payload.get("status") != "complete":
            return None, "expected_previous_close_journal_incomplete"
        declared = str(payload.get("entry_fingerprint") or "")
        body = deepcopy(payload)
        body.pop("entry_fingerprint", None)
        if declared != research_fingerprint(body):
            return None, "expected_previous_close_journal_fingerprint_mismatch"
        source_session = expected_previous_session
        state = {
            "source_session_date": source_session,
            "source_window_end": source_session,
            "source_entry_fingerprint": payload.get("entry_fingerprint"),
            "overlay_state": deepcopy(payload.get("overlay_state") or {}),
        }
        state["source_fingerprint"] = research_fingerprint(state)
        return state, None

    def _previous_research_universe_transition(
        self,
        *,
        session_date: str,
        target_membership_fingerprint: str,
        observed_at: str,
        expected_previous_session: str,
    ) -> dict[str, Any] | None:
        if not expected_previous_session or not expected_previous_session < session_date:
            return None
        source_session = expected_previous_session
        path = self.research_journal_root / source_session / "close.json"
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return None
        if isinstance(payload, dict) and payload.get("status") == "complete":
            declared_entry = str(payload.get("entry_fingerprint") or "")
            entry_body = deepcopy(payload)
            entry_body.pop("entry_fingerprint", None)
            if declared_entry != research_fingerprint(entry_body):
                return None
            window = payload.get("account_replay_window")
            if not isinstance(window, dict) or window.get("status") != "complete":
                return None
            declared_window = str(window.get("window_fingerprint") or "")
            window_body = deepcopy(window)
            window_body.pop("window_fingerprint", None)
            if declared_window != research_fingerprint(window_body):
                return None
            if str(window.get("session_date") or "") != source_session:
                return None
            source_membership = str(
                window.get("end_universe_membership_fingerprint") or ""
            )
            if len(source_membership) != 64:
                return None
            transition = {
                        "source_session_date": source_session,
                        "target_session_date": session_date,
                        "source_membership_fingerprint": source_membership,
                        "target_membership_fingerprint": target_membership_fingerprint,
                        "source_window_fingerprint": declared_window,
                        "source_entry_fingerprint": declared_entry,
                        "observed_at": observed_at,
                        "no_hindsight": True,
                    }
        else:
            return None
        transition["transition_fingerprint"] = research_fingerprint(transition)
        return transition

    def _bootstrap_research_overlay_state(
        self,
        *,
        policy: dict[str, Any],
        effective: dict[str, Any],
        session_date: str,
        expected_previous_session: str,
    ) -> tuple[dict[str, Any] | None, str | None]:
        if any(self.research_journal_root.glob("*/close.json")):
            return None, "expected_previous_close_journal_missing"
        source_session = str(policy.get("session_date") or "")
        as_of = str(policy.get("generated_at") or "")
        try:
            parsed_as_of = datetime.fromisoformat(as_of)
        except ValueError:
            return None, "bootstrap_runtime_overlay_as_of_invalid"
        try:
            current_session_start = datetime.fromisoformat(
                f"{session_date}T00:00:00+09:00"
            )
        except ValueError:
            return None, "bootstrap_runtime_overlay_current_session_invalid"
        if (
            source_session != expected_previous_session
            or parsed_as_of.tzinfo is None
            or parsed_as_of.astimezone(base.KST).date().isoformat()
            != expected_previous_session
            or parsed_as_of.astimezone(base.KST) >= current_session_start
            or not expected_previous_session < session_date
        ):
            return None, "bootstrap_runtime_overlay_not_prior_completed_session"
        effective_profile_fp = str(
            effective.get("runtime_profile_fingerprint") or ""
        )
        policy_effective = (
            policy.get("effective")
            if isinstance(policy.get("effective"), dict)
            else {}
        )
        policy_profile_fp = str(
            policy_effective.get("runtime_profile_fingerprint") or ""
        )
        if (
            len(effective_profile_fp) != 64
            or effective_profile_fp != policy_profile_fp
        ):
            return None, "bootstrap_runtime_profile_fingerprint_mismatch"
        stability = (
            effective.get("market_strength_stability")
            if isinstance(effective.get("market_strength_stability"), dict)
            else {}
        )
        smoothed_market_strength = stability.get("smoothed_market_strength")
        if smoothed_market_strength is None:
            smoothed_market_strength = effective.get("market_strength")
        overlay_payload = {
            "smoothed_market_strength": smoothed_market_strength,
            "shortterm": deepcopy(effective.get("shortterm_profile") or {}),
            "longterm": deepcopy(effective.get("longterm_profile") or {}),
            "daily_overlay": deepcopy(effective.get("daily_overlay") or {}),
        }
        bootstrap_source = {
            "source_session_date": source_session,
            "as_of": as_of,
            "policy_id": policy.get("policy_id"),
            "runtime_profile_fingerprint": effective_profile_fp,
            "overlay_payload_fingerprint": research_fingerprint(overlay_payload),
        }
        bootstrap_source_fingerprint = research_fingerprint(bootstrap_source)
        state = {
            "source_session_date": source_session,
            "source_window_end": source_session,
            "source_entry_fingerprint": bootstrap_source_fingerprint,
            "overlay_state": overlay_payload,
            "bootstrap": True,
            "bootstrap_as_of": as_of,
            "bootstrap_profile_fingerprint": effective_profile_fp,
            "bootstrap_source": bootstrap_source,
            "bootstrap_source_fingerprint": bootstrap_source_fingerprint,
        }
        state["source_fingerprint"] = research_fingerprint(state)
        return state, None

    @staticmethod
    def _ledger_policy(
        *,
        effective: dict[str, Any],
    ) -> tuple[dict[str, Any], list[str]]:
        blockers: list[str] = []
        short_profile = (
            effective.get("shortterm_profile")
            if isinstance(effective.get("shortterm_profile"), dict)
            else {}
        )
        allocation = (
            effective.get("allocation")
            if isinstance(effective.get("allocation"), dict)
            else {}
        )
        policy = {
            "max_positions": int(short_profile.get("maximum_positions") or 0),
            "daily_committed_buy_cap": _number(
                allocation.get("daily_new_buy_hard_krw")
                if "daily_new_buy_hard_krw" in allocation
                else allocation.get("effective_ramp_daily_buy_cap_krw")
            ),
            "rolling_5_session_committed_buy_cap": _number(
                allocation.get("rolling_5_session_buy_cap_krw")
            ),
            "rolling_20_session_committed_buy_cap": _number(
                allocation.get("rolling_20_session_buy_cap_krw")
            ),
            "buy_cost_bps": 0.0,
            "sell_cost_bps": 0.0,
            "target_1_sell_fraction": 0.5,
        }
        if policy["max_positions"] <= 0:
            blockers.append("replay_policy_max_positions_missing")
        caps = [
            policy["daily_committed_buy_cap"],
            policy["rolling_5_session_committed_buy_cap"],
            policy["rolling_20_session_committed_buy_cap"],
        ]
        if any(value is None or value <= 0 for value in caps):
            blockers.append("replay_policy_buy_caps_missing")
        elif not caps[0] <= caps[1] <= caps[2]:
            blockers.append("replay_policy_buy_caps_nonmonotonic")
        return policy, blockers

    @staticmethod
    def _ledger_position_rows(
        rows: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[str]]:
        required = (
            "code",
            "quantity",
            "avg_price",
            "stop_loss",
            "target_1",
            "target_2",
            "trailing_stop_pct",
            "max_holding_sessions",
            "opened_on",
        )
        output: list[dict[str, Any]] = []
        blockers: list[str] = []
        for row in rows:
            normalized = deepcopy(row)
            normalized["quantity"] = _row_value(row, "quantity", "qty")
            opened = str(_row_value(row, "opened_on", "opened_at") or "")[:10]
            normalized["opened_on"] = opened
            normalized.setdefault("holding_sessions", 0)
            normalized.setdefault("highest_price", normalized.get("avg_price"))
            normalized.setdefault("partial_taken", False)
            normalized.setdefault("remaining_buy_cost", 0)
            missing = [field for field in required if normalized.get(field) in (None, "")]
            if missing:
                blockers.append(
                    f"initial_position_replay_fields_missing:{normalized.get('code')}:{','.join(missing)}"
                )
            output.append(normalized)
        return output, blockers

    @staticmethod
    def _ledger_buy_orders(
        templates: dict[str, list[dict[str, Any]]],
        *,
        session_date: str,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        output: list[dict[str, Any]] = []
        blockers: list[str] = []
        for lane in ("shortterm", "longterm"):
            for index, row in enumerate(templates.get(lane) or []):
                template = row.get("order_template")
                if not isinstance(template, dict):
                    blockers.append(f"buy_order_template_missing:{lane}:{index}")
                    continue
                action = str(template.get("action") or "NO_ORDER").upper()
                if action in {
                    "NO_ORDER",
                    "HOLD",
                    "WAIT",
                    "SKIP",
                    "RESEARCH_BUY_INTENT",
                }:
                    continue
                if action not in {"BUY", "ADD"}:
                    continue
                if template.get("replay_eligible") is not True:
                    blockers.append(f"buy_order_template_not_normalized:{lane}:{index}")
                    continue
                code = str(row.get("code") or "")
                order = {
                    "order_id": str(
                        template.get("order_id")
                        or f"journal:{session_date}:{lane}:{code}"
                    ),
                    "code": code,
                    "quantity": _row_value(
                        template,
                        "quantity",
                        "qty",
                        "order_qty",
                    ),
                    "limit_price": _row_value(
                        template,
                        "limit_price",
                        "submitted_price",
                        "price",
                        "entry_max",
                    ),
                    "stop_loss": template.get("stop_loss"),
                    "target_1": template.get("target_1"),
                    "target_2": template.get("target_2"),
                    "trailing_stop_pct": template.get("trailing_stop_pct"),
                    "max_holding_sessions": template.get("max_holding_sessions"),
                    "status": str(template.get("status") or "pending").lower(),
                    "priority": int(row.get("rank") or index),
                }
                missing = [
                    field
                    for field in (
                        "quantity",
                        "limit_price",
                        "stop_loss",
                        "target_1",
                        "target_2",
                        "trailing_stop_pct",
                        "max_holding_sessions",
                    )
                    if order.get(field) in (None, "")
                ]
                if missing:
                    blockers.append(
                        f"buy_order_replay_fields_missing:{lane}:{code}:{','.join(missing)}"
                    )
                output.append(order)
        return output, blockers

    @staticmethod
    def _initial_pending_buys(
        reservations: list[dict[str, Any]],
        orders: list[dict[str, Any]],
        *,
        session_date: str,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        source_by_id = {_order_identifier(row): row for row in orders}
        output: list[dict[str, Any]] = []
        blockers: list[str] = []
        for reservation in reservations:
            order_id = str(reservation.get("order_id") or "")
            source = source_by_id.get(order_id, {})
            merged = {**source, **reservation}
            normalized = {
                **merged,
                "order_id": order_id,
                "code": str(merged.get("code") or ""),
                "quantity": _row_value(merged, "quantity", "qty", "order_qty"),
                "limit_price": _row_value(
                    merged,
                    "limit_price",
                    "submitted_price",
                    "price",
                ),
                "submitted_on": _order_session(merged) or session_date,
                "status": "pending",
                "priority": int(merged.get("priority") or 0),
            }
            missing = [
                field
                for field in (
                    "order_id",
                    "code",
                    "quantity",
                    "limit_price",
                    "stop_loss",
                    "target_1",
                    "target_2",
                    "trailing_stop_pct",
                    "max_holding_sessions",
                )
                if normalized.get(field) in (None, "")
            ]
            if missing:
                blockers.append(
                    f"initial_pending_replay_fields_missing:{order_id}:{','.join(missing)}"
                )
            output.append(normalized)
        return output, blockers

    @staticmethod
    def _pending_updates(
        initial_pending: list[dict[str, Any]],
        close_orders: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[str]]:
        close_by_id = {_order_identifier(row): row for row in close_orders}
        updates: list[dict[str, Any]] = []
        blockers: list[str] = []
        for initial in initial_pending:
            order_id = str(initial.get("order_id") or "")
            current = close_by_id.get(order_id)
            if current is None:
                blockers.append(f"pending_order_close_state_missing:{order_id}")
                continue
            status = str(_row_value(current, "status", "order_status") or "").upper()
            if status in {"FILLED", "COMPLETED", "EXECUTED"}:
                fill_price = _number(
                    _row_value(current, "fill_price", "executed_price", "price")
                )
                if fill_price is None or fill_price <= 0:
                    blockers.append(f"pending_fill_price_missing:{order_id}")
                else:
                    updates.append(
                        {"order_id": order_id, "status": "filled", "fill_price": fill_price}
                    )
            elif status in {"CANCELLED", "CANCELED", "REJECTED", "FAILED"}:
                updates.append({"order_id": order_id, "status": "cancelled"})
            elif status not in {"SUBMITTED", "PARTIAL", "ACCEPTED", "PENDING", "WORKING"}:
                blockers.append(f"pending_order_close_status_unknown:{order_id}:{status}")
        return updates, blockers

    def _build_research_journal_capture(
        self,
        *,
        phase: str,
        now: datetime,
    ) -> dict[str, Any]:
        captured_at = now.astimezone(base.KST).isoformat(timespec="seconds")
        session_date = now.astimezone(base.KST).date().isoformat()
        expected_previous_session = datetime.strptime(
            latest_completed_session_date(
                now,
                closed_dates=parse_closed_dates(),
            ),
            "%Y%m%d",
        ).date().isoformat()
        state_value, state_response = self._research_api_get("api/autotrade/state")
        account_value, account_response = self._research_api_get("api/account/overview")
        gateway_value, gateway_response = self._research_api_get(
            "api/gateway/account-snapshot"
        )
        positions_value, positions_response = self._research_api_get(
            "api/autotrade/positions"
        )
        orders_value, orders_response = self._research_api_get(
            "api/autotrade/orders?limit=200"
        )
        short_value, short_response = self._research_api_get(
            "api/research/strategy-parameters/shortterm-candidates",
            timeout_seconds=60,
        )
        long_value, long_response = self._research_api_get(
            "api/research/strategy-parameters/longterm-candidates",
            timeout_seconds=60,
        )

        blockers: list[str] = []
        state = state_value if isinstance(state_value, dict) else {}
        account_overview = account_value if isinstance(account_value, dict) else {}
        gateway = gateway_value if isinstance(gateway_value, dict) else {}
        positions = (
            [dict(row) for row in positions_value if isinstance(row, dict)]
            if isinstance(positions_value, list)
            else []
        )
        orders = (
            [dict(row) for row in orders_value if isinstance(row, dict)]
            if isinstance(orders_value, list)
            else []
        )
        short_candidates, short_contract_blockers = (
            _validated_shortterm_research_candidates(short_value)
        )
        long_candidates, long_contract_blockers = (
            _validated_longterm_research_candidates(long_value)
        )
        if not isinstance(state_value, dict):
            blockers.append("autotrade_state_missing")
        if not isinstance(account_value, dict):
            blockers.append("account_overview_missing")
        if not isinstance(gateway_value, dict):
            blockers.append("gateway_account_snapshot_missing")
        if not isinstance(positions_value, list):
            blockers.append("positions_missing")
        if not isinstance(orders_value, list):
            blockers.append("orders_missing")
        blockers.extend(short_contract_blockers)
        blockers.extend(long_contract_blockers)
        if len(orders) >= 200:
            blockers.append("order_page_may_be_truncated")
        if gateway.get("stale") is True:
            blockers.append("gateway_account_snapshot_stale")
        if gateway.get("holdings_available") is not True:
            blockers.append("gateway_holdings_unavailable")
        if gateway.get("open_orders_available") is not True:
            blockers.append("gateway_open_orders_unavailable")
        sync_errors = [str(item) for item in list(gateway.get("sync_errors") or []) if str(item)]
        blockers.extend(f"gateway_sync_error:{item}" for item in sync_errors)

        gateway_holdings = gateway.get("holdings")
        if isinstance(gateway_holdings, list):
            position_codes = sorted(
                str(row.get("code") or "").strip().removeprefix("A")
                for row in positions
                if isinstance(row, dict)
            )
            gateway_holding_codes = sorted(
                str(row.get("code") or "").strip().removeprefix("A")
                for row in gateway_holdings
                if isinstance(row, dict)
            )
            if (
                len(gateway_holdings) != len(positions)
                or not all(code.isdigit() and len(code) == 6 for code in position_codes)
                or position_codes != gateway_holding_codes
            ):
                blockers.append("position_membership_or_count_mismatch")
        gateway_open_orders = gateway.get("open_orders")
        authoritative_orders = (
            [dict(row) for row in gateway_open_orders if isinstance(row, dict)]
            if isinstance(gateway_open_orders, list)
            else orders
        )
        reservations = _working_buy_reservations(authoritative_orders)

        universe_codes = load_runtime_tradable_core_codes(project_root=self.root)
        normalized_universe_codes = sorted(
            {str(code).strip() for code in universe_codes if str(code).strip()}
        )
        if not normalized_universe_codes:
            blockers.append("active_universe_zero")
        current_universe_fingerprint = membership_fingerprint(
            normalized_universe_codes
        )
        universe_transition = self._previous_research_universe_transition(
            session_date=session_date,
            target_membership_fingerprint=current_universe_fingerprint,
            observed_at=captured_at,
            expected_previous_session=expected_previous_session,
        )

        longterm_state = state.get("longterm") if isinstance(state.get("longterm"), dict) else {}
        rebalance_plan = (
            longterm_state.get("last_rebalance_plan")
            if isinstance(longterm_state.get("last_rebalance_plan"), dict)
            else {}
        )
        longterm_actions = {
            str(row.get("code") or "").strip(): dict(row)
            for row in list(rebalance_plan.get("actions") or [])
            if isinstance(row, dict) and str(row.get("code") or "").strip()
        }

        cycle_summary = (
            state.get("last_cycle_summary")
            if isinstance(state.get("last_cycle_summary"), dict)
            else {}
        )
        market_regime = (
            cycle_summary.get("market_regime")
            if isinstance(cycle_summary.get("market_regime"), dict)
            else {}
        )
        market_as_of = _source_as_of(
            market_regime,
            state.get("last_cycle_at"),
            state.get("snapshot_scanned_at"),
        )
        market_context = {
            "market_risk_off_score": market_regime.get("market_risk_off_score"),
            "breadth_weakness_score": market_regime.get(
                "group_breadth_weakness_score"
            ),
            "context_weakness_score": market_regime.get(
                "context_weakening_score"
            ),
            "regime": market_regime.get("name"),
            "as_of": market_as_of,
            "raw": deepcopy(market_regime),
        }

        policy = (
            state.get("premarket_parameter_policy")
            if isinstance(state.get("premarket_parameter_policy"), dict)
            else {}
        )
        effective = policy.get("effective") if isinstance(policy.get("effective"), dict) else {}
        stability = (
            effective.get("market_strength_stability")
            if isinstance(effective.get("market_strength_stability"), dict)
            else {}
        )
        overlay_as_of = _source_as_of(policy, policy.get("generated_at"), state.get("generated_at"))
        overlay_identity = {
            "runtime_profile_fingerprint": effective.get("runtime_profile_fingerprint"),
            "shortterm": effective.get("shortterm_profile"),
            "longterm": effective.get("longterm_profile"),
            "daily_overlay": effective.get("daily_overlay"),
        }
        overlay_profile_fingerprint = str(
            effective.get("runtime_profile_fingerprint")
            or policy.get("runtime_profile_fingerprint")
            or research_fingerprint(overlay_identity)
        )
        overlay_state = {
            "source": str(policy.get("policy_id") or ""),
            "profile_fingerprint": overlay_profile_fingerprint,
            "smoothed_market_strength": stability.get(
                "smoothed_market_strength",
                effective.get("market_strength"),
            ),
            "shortterm": deepcopy(effective.get("shortterm_profile") or {}),
            "longterm": deepcopy(effective.get("longterm_profile") or {}),
            "daily_overlay": deepcopy(effective.get("daily_overlay") or {}),
            "as_of": overlay_as_of,
            "policy_id": policy.get("policy_id"),
            "policy_session_date": policy.get("session_date"),
        }

        templates = {
            "shortterm": _candidate_templates(
                short_candidates,
                lane="shortterm",
            ),
            "longterm": _candidate_templates(
                long_candidates,
                lane="longterm",
                longterm_actions=longterm_actions,
            ),
        }
        candidate_scan_proof: dict[str, dict[str, Any]] = {}
        for lane, contract, response in (
            ("shortterm", short_value, short_response),
            ("longterm", long_value, long_response),
        ):
            contract_value = contract if isinstance(contract, dict) else {}
            source_value = (
                contract_value.get("source")
                if isinstance(contract_value.get("source"), dict)
                else {}
            )
            candidate_scan_proof[lane] = {
                "status": "complete",
                "candidate_count": int(contract_value.get("candidate_count") or 0),
                "membership_fingerprint": contract_value.get(
                    "membership_fingerprint"
                ),
                "candidate_payload_fingerprint": contract_value.get(
                    "candidate_payload_fingerprint"
                ),
                "source_fingerprint": contract_value.get("source_fingerprint"),
                "contract_fingerprint": research_fingerprint(contract_value),
                "response_fingerprint": research_fingerprint(response),
                "source_scan_complete": bool(
                    source_value.get("source_scan_complete") is True
                    or source_value.get("source_scan_status") == "complete"
                ),
                "source_universe_count": int(
                    source_value.get("source_universe_count") or 0
                ),
                "source_universe_membership_fingerprint": source_value.get(
                    "source_universe_membership_fingerprint"
                ),
                "source_scan_fingerprint": source_value.get(
                    "source_scan_fingerprint"
                ),
            }

        cash = _number(account_overview.get("orderable_cash"))
        deposit = _number(account_overview.get("deposit")) or 0.0
        evaluated = _number(account_overview.get("total_eval_amount")) or 0.0
        equity = max(cash or 0.0, deposit + evaluated, evaluated)
        account_as_of = _source_as_of(
            account_overview,
            gateway.get("snapshot_at"),
            state.get("last_account_sync_at"),
        )
        if cash is None:
            blockers.append("account_orderable_cash_missing")
        if equity <= 0.0:
            blockers.append("account_equity_missing_or_zero")
        account = {
            "equity_krw": equity,
            "cash_krw": cash,
            "deposit_krw": deposit,
            "position_evaluation_krw": evaluated,
            "as_of": account_as_of,
            "source": str(gateway.get("source") or "account_overview_and_gateway_snapshot"),
            "mode": state.get("mode"),
        }

        short_as_of = _source_as_of(
            short_value if isinstance(short_value, dict) else {},
            (
                short_value.get("freshness", {}).get("scanned_at")
                if isinstance(short_value, dict)
                and isinstance(short_value.get("freshness"), dict)
                else None
            ),
        )
        long_as_of = _source_as_of(
            long_value if isinstance(long_value, dict) else {},
            (
                long_value.get("freshness", {}).get("generated_at")
                if isinstance(long_value, dict)
                and isinstance(long_value.get("freshness"), dict)
                else None
            ),
        )
        # Friday close remains valid for Monday premarket, while older candidate
        # and market snapshots fail closed instead of silently becoming backfill.
        freshness = 259_200
        shortterm_maximum_age_seconds = max(
            1.0,
            float(
                _number(
                    (
                        short_value.get("freshness", {}).get(
                            "maximum_scan_age_minutes"
                        )
                        if isinstance(short_value, dict)
                        and isinstance(short_value.get("freshness"), dict)
                        else None
                    )
                )
                or 0.0
            )
            * 60.0,
        )
        account_freshness = 1_800
        sources = {
            "account": _source_fingerprint(
                account_response,
                as_of=account_as_of,
                maximum_age_seconds=account_freshness,
            ),
            "positions": _source_fingerprint(
                positions_response,
                as_of=_source_as_of(gateway, gateway.get("snapshot_at")),
                maximum_age_seconds=account_freshness,
            ),
            "pending_orders": _source_fingerprint(
                orders_response,
                as_of=_source_as_of(gateway, gateway.get("snapshot_at")),
                maximum_age_seconds=account_freshness,
            ),
            "shortterm_candidates": _source_fingerprint(
                short_response,
                as_of=short_as_of,
                maximum_age_seconds=shortterm_maximum_age_seconds,
            ),
            "longterm_candidates": _source_fingerprint(
                long_response,
                as_of=long_as_of,
                maximum_age_seconds=freshness,
            ),
            "market_context": _source_fingerprint(
                market_context,
                as_of=market_as_of,
                maximum_age_seconds=freshness,
            ),
            "overlay_state": _source_fingerprint(
                policy,
                as_of=overlay_as_of,
                maximum_age_seconds=freshness,
            ),
            "universe": _source_fingerprint(
                normalized_universe_codes,
                as_of=captured_at,
                maximum_age_seconds=300,
            ),
        }
        replay_seed: dict[str, Any] | None = None
        close_replay_evidence: dict[str, Any] | None = None
        if phase == "premarket":
            seed_blockers: list[str] = []
            replay_positions, position_blockers = self._ledger_position_rows(positions)
            seed_blockers.extend(position_blockers)
            initial_pending, pending_blockers = self._initial_pending_buys(
                reservations,
                orders,
                session_date=session_date,
            )
            seed_blockers.extend(pending_blockers)
            buy_orders, buy_order_blockers = self._ledger_buy_orders(
                templates,
                session_date=session_date,
            )
            seed_blockers.extend(buy_order_blockers)
            ledger_policy, policy_blockers = self._ledger_policy(effective=effective)
            seed_blockers.extend(policy_blockers)
            overlay_prior, overlay_blocker = self._previous_research_overlay_state(
                session_date=session_date,
                expected_previous_session=expected_previous_session,
            )
            if overlay_prior is None and overlay_blocker == "expected_previous_close_journal_missing":
                overlay_prior, overlay_blocker = self._bootstrap_research_overlay_state(
                    policy=policy,
                    effective=effective,
                    session_date=session_date,
                    expected_previous_session=expected_previous_session,
                )
            if overlay_blocker:
                seed_blockers.append(overlay_blocker)
            candidate_codes = [
                str(row.get("code") or "")
                for lane in ("shortterm", "longterm")
                for row in templates[lane]
            ]
            prior_sessions = _prior_session_dates_from_cache(
                self.root / "cache" / "daily",
                codes=candidate_codes,
                session_date=session_date,
            )
            if len(prior_sessions) != 20:
                seed_blockers.append("prior_committed_session_window_incomplete")
            prior_committed, prior_blockers = _prior_committed_buys(
                orders,
                prior_session_dates=prior_sessions,
            )
            seed_blockers.extend(prior_blockers)
            replay_seed = {
                "status": "ready" if not seed_blockers else "incomplete",
                "blockers": sorted(set(seed_blockers)),
                "initial_cash": cash,
                "initial_positions": replay_positions,
                "initial_pending_buys": initial_pending,
                "prior_committed_buys": prior_committed,
                "prior_committed_session_membership_fingerprint": research_fingerprint(
                    prior_sessions
                ),
                "buy_orders": buy_orders,
                "candidate_template_fingerprint": research_fingerprint(templates),
                "policy": ledger_policy,
                "policy_fingerprint": research_fingerprint(ledger_policy),
                "initial_overlay_state": overlay_prior,
            }
        else:
            evidence_blockers: list[str] = []
            premarket_path = canonical_journal_path(
                self.research_journal_root,
                session_date=session_date,
                capture_phase="premarket",
            )
            try:
                premarket_entry = json.loads(
                    premarket_path.read_text(encoding="utf-8-sig")
                )
            except (OSError, UnicodeError, json.JSONDecodeError):
                premarket_entry = {}
                evidence_blockers.append("premarket_anchor_unreadable")
            premarket_templates = (
                premarket_entry.get("candidate_order_templates")
                if isinstance(premarket_entry, dict)
                and isinstance(premarket_entry.get("candidate_order_templates"), dict)
                else {}
            )
            premarket_seed = (
                premarket_entry.get("replay_seed")
                if isinstance(premarket_entry, dict)
                and isinstance(premarket_entry.get("replay_seed"), dict)
                else {}
            )
            required_codes = sorted(
                {
                    str(row.get("code") or "")
                    for lane in ("shortterm", "longterm")
                    for row in list(premarket_templates.get(lane) or [])
                    if isinstance(row, dict) and str(row.get("code") or "")
                }
                | {
                    str(row.get("code") or "")
                    for key in ("initial_positions", "initial_pending_buys")
                    for row in list(premarket_seed.get(key) or [])
                    if isinstance(row, dict) and str(row.get("code") or "")
                }
            )
            bars: list[dict[str, Any]] = []
            for code in required_codes:
                bar = _session_bar_from_cache(
                    self.root / "cache" / "daily",
                    code=code,
                    session_date=session_date,
                )
                if bar is None:
                    evidence_blockers.append(f"session_bar_missing:{code}")
                else:
                    bars.append(bar)
            pending_updates, update_blockers = self._pending_updates(
                list(premarket_seed.get("initial_pending_buys") or []),
                orders,
            )
            evidence_blockers.extend(update_blockers)
            close_replay_evidence = {
                "session_bars": bars,
                "pending_updates": pending_updates,
                "bar_membership_fingerprint": membership_fingerprint(
                    [str(row.get("code") or "") for row in bars]
                ),
                "blockers": sorted(set(evidence_blockers)),
            }
        return {
            "session_date": session_date,
            "capture_phase": phase,
            "captured_at": captured_at,
            "source_fingerprints": sources,
            "universe_identity": {
                "count": len(normalized_universe_codes),
                "codes": normalized_universe_codes,
                "membership_fingerprint": current_universe_fingerprint,
                "source": "domains.universe.tradable_core",
            },
            **(
                {"universe_transition": universe_transition}
                if universe_transition is not None
                else {}
            ),
            "account": account,
            "positions": positions,
            "pending_buy_reservations": reservations,
            "candidate_order_templates": templates,
            "candidate_scan_proof": candidate_scan_proof,
            "market_context": market_context,
            "overlay_state": overlay_state,
            **({"replay_seed": replay_seed} if replay_seed is not None else {}),
            **(
                {"close_replay_evidence": close_replay_evidence}
                if close_replay_evidence is not None
                else {}
            ),
            "provenance": {
                "capture_mode": "read_only",
                "producer": "linux_trading_scheduler",
                "api_methods": [
                    "GET /api/autotrade/state",
                    "GET /api/account/overview",
                    "GET /api/gateway/account-snapshot",
                    "GET /api/autotrade/positions",
                    "GET /api/autotrade/orders?limit=200",
                    "GET /api/research/strategy-parameters/shortterm-candidates",
                    "GET /api/research/strategy-parameters/longterm-candidates",
                ],
                "broker_write_authority": False,
                "orders_authorized": False,
                "orders_submitted": 0,
                "fabricated_backfill": False,
            },
            "collection_blockers": blockers,
        }

    def _research_journal_tick(self, *, phase: str, now: datetime) -> None:
        event = f"research_journal_{phase}"
        marker = self._marker(event, now)
        session_date = now.astimezone(base.KST).date().isoformat()
        canonical = canonical_journal_path(
            self.research_journal_root,
            session_date=session_date,
            capture_phase=phase,
        )
        def validated_canonical_entry() -> dict[str, Any] | None:
            if not canonical.is_file():
                return None
            try:
                candidate = json.loads(canonical.read_text(encoding="utf-8-sig"))
            except (OSError, UnicodeError, json.JSONDecodeError):
                return None
            if isinstance(candidate, dict) and candidate.get("status") == "complete":
                declared = str(candidate.get("entry_fingerprint") or "")
                body = deepcopy(candidate)
                body.pop("entry_fingerprint", None)
                if declared == research_fingerprint(body):
                    return candidate
            return None

        canonical_entry = validated_canonical_entry()
        if canonical_entry is not None:
            recovered = {
                "ok": True,
                "status": "complete",
                "phase": phase,
                "at": now.isoformat(timespec="seconds"),
                "read_only": True,
                "orders_submitted": 0,
                "recovered_from_canonical": True,
                "entry_fingerprint": canonical_entry.get("entry_fingerprint"),
            }
            self.runtime_status[f"last_research_journal_{phase}"] = recovered
            base._write_json_atomic(marker, recovered)
            return
        if marker.is_file():
            marker.unlink(missing_ok=True)
        if canonical.is_file():
            quarantine = canonical.with_name(
                f"{canonical.name}.invalid-{int(now.timestamp())}"
            )
            canonical.replace(quarantine)
        if not self._retry_due(event, now):
            return
        status_key = f"last_research_journal_{phase}"
        try:
            capture = self._build_research_journal_capture(phase=phase, now=now)
            result = produce_research_journal_capture(
                capture,
                journal_root=self.research_journal_root,
                now=now,
            )
            result = {
                **result,
                "phase": phase,
                "at": now.isoformat(timespec="seconds"),
                "read_only": True,
                "orders_submitted": 0,
            }
            self.runtime_status[status_key] = result
            if (
                result.get("ok") is True
                and result.get("status") == "complete"
            ):
                written_entry = validated_canonical_entry()
                if written_entry is None:
                    result = {
                        **result,
                        "ok": False,
                        "status": "capture_failed",
                        "blockers": sorted(
                            {
                                *list(result.get("blockers") or []),
                                "canonical_journal_missing_or_invalid_after_capture",
                            }
                        ),
                    }
                    self.runtime_status[status_key] = result
                    marker.unlink(missing_ok=True)
                else:
                    base._write_json_atomic(marker, result)
        except Exception as exc:
            self.runtime_status[status_key] = {
                "ok": False,
                "status": "capture_failed",
                "phase": phase,
                "at": now.isoformat(timespec="seconds"),
                "reason": f"{type(exc).__name__}: {str(exc)[:500]}",
                "read_only": True,
                "orders_submitted": 0,
            }

    @staticmethod
    def _read_object(path: Path) -> dict[str, Any]:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(value, dict):
            raise ValueError(f"JSON object required: {path}")
        return value

    def _rejected_harness_report(
        self,
        *,
        now: datetime,
        reason: str,
        simulation_status: str,
        detail: str | None = None,
    ) -> dict[str, Any]:
        config = load_premarket_parameter_config()
        resolved_config_fingerprint = config_fingerprint(config)
        lane_results = {
            lane: {
                "scope": lane,
                "status": "rejected",
                "shadow_eligible": False,
                "auto_live_allowed": False,
                "profile_payload": None,
                "profile_fingerprint": None,
                "blockers": [{"code": reason}],
                "auto_live_blockers": [],
                "metrics": {},
            }
            for lane in ("shortterm", "longterm")
        }
        generated_at = now.isoformat(timespec="seconds")
        promotion_artifact = build_atomic_promotion_decision(
            policy_key=str(config.get("policy_key") or ""),
            generated_at=generated_at,
            config_fingerprint=resolved_config_fingerprint,
            shortterm=lane_results["shortterm"],
            longterm=lane_results["longterm"],
        )
        evidence_fingerprint = canonical_fingerprint(
            {
                "session_date": now.date().isoformat(),
                "reason": reason,
                "detail": detail,
            }
        )
        automatic_promotion = {
            "status": "rejected",
            "live_apply_allowed": False,
            "blockers": [
                *promotion_artifact["blockers"],
                *promotion_artifact["auto_live_blockers"],
            ],
            "config_fingerprint": resolved_config_fingerprint,
            "evidence_fingerprint": evidence_fingerprint,
            "lanes": {
                lane: {
                    "eligible": False,
                    "selected_profile": None,
                    "selected_profile_fingerprint": None,
                    "status": "rejected",
                    "blockers": lane_results[lane]["blockers"],
                    "auto_live_blockers": [],
                    "metrics": {},
                }
                for lane in ("shortterm", "longterm")
            },
        }
        return {
            "schema_version": 1,
            "generated_at": generated_at,
            "scheduler_session_date": now.date().isoformat(),
            "status": "needs_evidence",
            "scheduler_simulation_status": simulation_status,
            "simulation_detail": detail,
            "live_apply_allowed": False,
            "promotion_allowed": False,
            "config_policy_key": str(config.get("policy_key") or ""),
            "config_fingerprint": resolved_config_fingerprint,
            "evidence_fingerprints": {
                "combined": evidence_fingerprint,
            },
            "evidence_counts": {
                "shortterm_observations": 0,
                "longterm_observations": 0,
            },
            "promotion_blockers": automatic_promotion["blockers"],
            "automatic_promotion": automatic_promotion,
            "promotion_artifact": promotion_artifact,
            "safety": {
                "real_account_touched": False,
                "orders_sent": False,
                "deployment_performed": False,
            },
        }

    @staticmethod
    def _file_fingerprint(path: Path) -> str | None:
        return shared_file_fingerprint(path)

    @staticmethod
    def _artifact_identity(path: Path) -> dict[str, Any]:
        resolved = path.resolve()
        if not resolved.is_file():
            return {
                "path": str(resolved),
                "exists": False,
                "sha256": None,
                "size": None,
                "mtime_ns": None,
            }
        before = resolved.stat()
        sha256 = shared_file_fingerprint(resolved)
        after = resolved.stat()
        if (
            before.st_size != after.st_size
            or before.st_mtime_ns != after.st_mtime_ns
        ):
            raise RuntimeError(
                f"weekly cache artifact changed while sealing: {resolved}"
            )
        return {
            "path": str(resolved),
            "exists": True,
            "sha256": sha256,
            "size": after.st_size,
            "mtime_ns": after.st_mtime_ns,
        }

    def _weekly_cache_artifact_identities(self) -> dict[str, dict[str, Any]]:
        return {
            "harness_input": self._artifact_identity(
                self.harness_input_path
            ),
            "shortterm_base": self._artifact_identity(
                self.shortterm_base_path
            ),
            "harness_report": self._artifact_identity(
                self.harness_report_path
            ),
            "promotion_artifact": self._artifact_identity(
                self.promotion_artifact_path
            ),
            "active_profile": self._artifact_identity(
                self.active_profile_path
            ),
            "last_promoted_envelope": self._artifact_identity(
                self.last_promoted_envelope_path
            ),
        }

    def _runtime_source_commit(self) -> str:
        embedded = Path("/opt/kstock/source-commit")
        try:
            value = embedded.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError):
            value = ""
        if value:
            return value
        try:
            result = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=self.root,
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
        except (OSError, subprocess.SubprocessError):
            return "unknown"
        commit = result.stdout.strip()
        return commit if result.returncode == 0 and commit else "unknown"

    @staticmethod
    def _weekly_cache_selection_evidence(
        report: dict[str, Any],
    ) -> dict[str, Any]:
        shortterm = (
            report.get("shortterm")
            if isinstance(report.get("shortterm"), dict)
            else {}
        )
        window = (
            shortterm.get("window")
            if isinstance(shortterm.get("window"), dict)
            else {}
        )
        return {
            "selection_contract": deepcopy(
                report.get("selection_contract")
                if isinstance(report.get("selection_contract"), dict)
                else {}
            ),
            "selected_weights": deepcopy(report.get("selected_weights")),
            "profile_counts": deepcopy(report.get("profile_counts")),
            "window_required_session_count": window.get(
                "required_session_count"
            ),
            "window_session_count": len(list(window.get("sessions") or [])),
            "window_start_session": window.get("start_session"),
            "window_end_session": window.get("end_session"),
            "evaluated_candidate_count": shortterm.get(
                "evaluated_candidate_count"
            ),
            "baseline_objective": shortterm.get("baseline_objective"),
            "selected_objective": shortterm.get("selected_objective"),
            "objective_improvement": shortterm.get("objective_improvement"),
            "evidence_fingerprint": (
                (report.get("evidence_fingerprints") or {}).get("combined")
                if isinstance(report.get("evidence_fingerprints"), dict)
                else None
            ),
            "promotion_artifact_fingerprint": (
                (report.get("promotion_artifact") or {}).get(
                    "artifact_fingerprint"
                )
                if isinstance(report.get("promotion_artifact"), dict)
                else None
            ),
        }

    def _write_weekly_parameter_cache_receipt(
        self,
        *,
        now: datetime,
        result: dict[str, Any],
    ) -> dict[str, Any]:
        report = self._read_object(self.harness_report_path)
        promotion = self._read_object(self.promotion_artifact_path)
        if report.get("promotion_artifact") != promotion:
            raise RuntimeError(
                "weekly cache report and promotion artifact do not match"
            )
        body = {
            "schema_version": 1,
            "kind": "weekly_parameter_cache_receipt",
            "scheduler": "linux_trading_scheduler",
            "ok": True,
            "status": str(result.get("status") or "unknown"),
            "at": now.astimezone(base.KST).isoformat(timespec="seconds"),
            "weekly_search_date": str(
                result.get("weekly_search_date")
                or report.get("scheduler_weekly_search_date")
                or ""
            ),
            "simulation_status": str(
                result.get("simulation_status")
                or report.get("scheduler_simulation_status")
                or report.get("status")
                or "unknown"
            ),
            "optimizer_executed": bool(result.get("optimizer_executed")),
            "live_apply_allowed": (
                result.get("live_apply_allowed")
                if "live_apply_allowed" in result
                else (
                    (report.get("automatic_promotion") or {}).get(
                        "live_apply_allowed"
                    )
                    if isinstance(report.get("automatic_promotion"), dict)
                    else False
                )
            ),
            "fallback_reason": result.get("fallback_reason"),
            "source_commit": self._runtime_source_commit(),
            "artifacts": self._weekly_cache_artifact_identities(),
            "selection_evidence": self._weekly_cache_selection_evidence(
                report
            ),
            "completion_marker_policy": "write_after_receipt",
            "orders_authorized": False,
        }
        receipt = {
            **body,
            "receipt_fingerprint": canonical_fingerprint(body),
        }
        write_json_atomic(self.weekly_cache_receipt_path, receipt)
        return receipt

    def _load_weekly_parameter_cache_receipt(
        self,
    ) -> dict[str, Any] | None:
        if not self.weekly_cache_receipt_path.is_file():
            return None
        try:
            receipt = self._read_object(self.weekly_cache_receipt_path)
            fingerprint = str(receipt.get("receipt_fingerprint") or "")
            body = dict(receipt)
            body.pop("receipt_fingerprint", None)
            if (
                receipt.get("schema_version") != 1
                or receipt.get("kind") != "weekly_parameter_cache_receipt"
                or receipt.get("scheduler") != "linux_trading_scheduler"
                or receipt.get("ok") is not True
                or fingerprint != canonical_fingerprint(body)
            ):
                return None
            artifacts = receipt.get("artifacts")
            if not isinstance(artifacts, dict):
                return None
            current_artifacts = self._weekly_cache_artifact_identities()
        except (
            OSError,
            UnicodeError,
            json.JSONDecodeError,
            TypeError,
            ValueError,
            RuntimeError,
        ):
            return None
        changed_artifacts = sorted(
            key
            for key in set(artifacts) | set(current_artifacts)
            if artifacts.get(key) != current_artifacts.get(key)
        )
        return {
            **receipt,
            "restored_from_receipt": True,
            "artifacts_current_match": not changed_artifacts,
            "changed_artifacts": changed_artifacts,
        }

    @staticmethod
    def _harness_input_semantic_fingerprint(payload: Any) -> str | None:
        return shared_harness_input_semantic_fingerprint(payload)

    def _current_scheduler_inputs(self) -> dict[str, Any]:
        return shared_current_scheduler_inputs(
            harness_input_path=self.harness_input_path,
            shortterm_base_path=self.shortterm_base_path,
        )

    def _existing_premarket_profile(
        self,
        now: datetime,
        *,
        scheduler_inputs: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        if not self.active_profile_path.is_file():
            return None
        if load_premarket_parameter_config()["daily_overlay"].get("weekly_search_enabled") is False:
            try:
                expected = self._current_deployment_runtime_profile(now)
                profile = validate_runtime_profile(self._read_object(self.active_profile_path), expected_session_date=now.date())
                if profile["profile_fingerprint"] != expected["profile_fingerprint"]:
                    return None
                return self._profile_preparation_summary(
                    report={"status": "deployment_profile_validated", "scheduler_simulation_status": "disabled"},
                    profile=profile, reused=True, refresh_mode="deployment_gpt_profile",
                )
            except (OSError, TypeError, ValueError):
                return None
        # Deployment GPT seals do not consume weekly simulation inputs. Read
        # those potentially large files only for the weekly-profile path.
        if scheduler_inputs is None:
            scheduler_inputs = self._current_scheduler_inputs()
        try:
            profile = validate_runtime_profile(
                self._read_object(self.active_profile_path),
                expected_session_date=now.date(),
            )
            source_report = str(profile.get("source_report") or "").strip()
            if not source_report:
                if (
                    not bool(profile.get("fallback_used"))
                    or str(profile.get("parameter_refresh_mode") or "")
                    not in {
                        "premarket_safe_fallback",
                        "same_session_safe_fallback",
                    }
                ):
                    return None
                fallback_reasons = {
                    str(reason)
                    for reason in list(profile.get("fallback_reasons") or [])
                }
                report = {
                    "status": "needs_evidence",
                    "scheduler_simulation_status": (
                        "skipped_missed_window"
                        if "premarket_event_missed_safe_fallback"
                        in fallback_reasons
                        else "skipped_no_reusable_weekly_cache"
                    ),
                    "scheduler_inputs": scheduler_inputs,
                }
            else:
                resolved_source_report = Path(source_report).resolve()
                allowed_sources = {
                    self.harness_report_path.resolve(),
                    self.last_promoted_envelope_path.resolve(),
                    self.internal_canary_report_path.resolve(),
                }
                if resolved_source_report not in allowed_sources:
                    return None
                if (
                    resolved_source_report
                    == self.last_promoted_envelope_path.resolve()
                    and self._last_promoted_weekly_report(now=now) is None
                ):
                    return None
                # The active profile is a self-validating, session-dated seal.
                # Once prepared, later weekly artifacts are research evidence
                # for a future session and must not replace today's identity.
                report = {
                    "status": str(profile.get("status") or "sealed"),
                    "scheduler_simulation_status": (
                        "sealed_current_session_profile"
                    ),
                    "scheduler_inputs": scheduler_inputs,
                }
        except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError):
            return None
        return self._profile_preparation_summary(
            report=report,
            profile=profile,
            reused=True,
            refresh_mode=str(
                profile.get("parameter_refresh_mode")
                or report.get("scheduler_refresh_mode")
                or "full_search"
            ),
        )

    def _profile_preparation_summary(
        self,
        *,
        report: dict[str, Any],
        profile: dict[str, Any],
        reused: bool,
        refresh_mode: str,
    ) -> dict[str, Any]:
        fallback_reasons = [
            str(reason)
            for reason in list(profile.get("fallback_reasons") or [])
            if str(reason)
        ]
        scheduler_inputs = (
            report.get("scheduler_inputs")
            if isinstance(report.get("scheduler_inputs"), dict)
            else {}
        )
        return {
            "ok": True,
            "simulation_status": str(
                report.get("scheduler_simulation_status")
                or report.get("status")
                or "unknown"
            ),
            "harness_status": str(report.get("status") or "unknown"),
            "profile_status": str(profile.get("status") or "unknown"),
            "profile_fingerprint": str(
                profile.get("profile_fingerprint") or ""
            ),
            "fallback_used": bool(profile.get("fallback_used")),
            "fallback_reasons": fallback_reasons,
            "reused": reused,
            "parameter_refresh_mode": refresh_mode,
            "daily_policy_refresh": (
                "premarket_api_current_market_and_account"
            ),
            "weekly_search_date": str(
                profile.get("weekly_search_date")
                or report.get("scheduler_weekly_search_date")
                or ""
            ),
            "harness_input_used": bool(
                scheduler_inputs.get("harness_input_used")
            ),
            "shortterm_base_used": bool(
                scheduler_inputs.get("shortterm_base_used")
            ),
            "harness_report_path": str(self.harness_report_path),
            "promotion_artifact_path": str(self.promotion_artifact_path),
            "active_profile_path": str(self.active_profile_path),
            "last_promoted_envelope_path": str(
                self.last_promoted_envelope_path
            ),
        }

    def _last_promoted_weekly_report(
        self,
        *,
        now: datetime,
    ) -> dict[str, Any] | None:
        if not self.last_promoted_envelope_path.is_file():
            return None
        try:
            envelope = self._read_object(self.last_promoted_envelope_path)
            envelope_fingerprint = str(
                envelope.get("envelope_fingerprint") or ""
            )
            envelope_body = dict(envelope)
            envelope_body.pop("envelope_fingerprint", None)
            report = envelope.get("report")
            source_report = deepcopy(report) if isinstance(report, dict) else {}
            source_report.pop("last_promoted_saved_at", None)
            source_report.pop("last_promoted_source_report_sha256", None)
            source_report_fingerprint = canonical_fingerprint(source_report)
            if (
                envelope.get("schema_version") != 1
                or envelope.get("kind")
                != "last_promoted_parameter_report"
                or envelope_fingerprint
                != canonical_fingerprint(envelope_body)
                or not isinstance(report, dict)
                or not isinstance(report.get("promotion_artifact"), dict)
                or envelope.get("source_report_fingerprint")
                != source_report_fingerprint
                or report.get("last_promoted_source_report_sha256")
                != source_report_fingerprint
                or not weekly_report_is_fresh(report, now=now)
            ):
                return None
            profile = build_runtime_profile_from_harness(
                report,
                session_date=now.date(),
                generated_at=now,
                source_report=str(self.last_promoted_envelope_path),
            )
            if (
                profile.get("status") != "recent_window_best_applied"
                or profile.get("fallback_used") is not False
            ):
                return None
            validate_runtime_profile(
                profile,
                expected_session_date=now.date(),
            )
        except (
            OSError,
            UnicodeError,
            json.JSONDecodeError,
            TypeError,
            ValueError,
        ):
            return None
        return report

    def _persist_last_promoted_report(
        self,
        *,
        report: dict[str, Any],
        now: datetime,
    ) -> bool:
        promotion = report.get("promotion_artifact")
        if not isinstance(promotion, dict):
            return False
        try:
            profile = build_runtime_profile_from_harness(
                report,
                session_date=now.date(),
                generated_at=now,
                source_report=str(self.last_promoted_envelope_path),
            )
            if (
                profile.get("status") != "recent_window_best_applied"
                or profile.get("fallback_used") is not False
            ):
                return False
            validate_runtime_profile(
                profile,
                expected_session_date=now.date(),
            )
            retained = deepcopy(report)
            retained["last_promoted_saved_at"] = now.astimezone(
                base.KST
            ).isoformat(timespec="seconds")
            retained["last_promoted_source_report_sha256"] = (
                canonical_fingerprint(report)
            )
            envelope_body = {
                "schema_version": 1,
                "kind": "last_promoted_parameter_report",
                "saved_at": retained["last_promoted_saved_at"],
                "source_report_fingerprint": retained[
                    "last_promoted_source_report_sha256"
                ],
                "report": retained,
            }
            write_json_atomic(
                self.last_promoted_envelope_path,
                {
                    **envelope_body,
                    "envelope_fingerprint": canonical_fingerprint(
                        envelope_body
                    ),
                },
            )
            observed = self._last_promoted_weekly_report(now=now)
            return observed is not None
        except (
            OSError,
            UnicodeError,
            json.JSONDecodeError,
            TypeError,
            ValueError,
        ):
            return False

    def _reusable_weekly_report(
        self,
        *,
        now: datetime,
        scheduler_inputs: dict[str, Any],
    ) -> dict[str, Any] | None:
        report = load_reusable_weekly_report(
            now=now,
            harness_report_path=self.harness_report_path,
            promotion_artifact_path=self.promotion_artifact_path,
            harness_input_path=self.harness_input_path,
            shortterm_base_path=self.shortterm_base_path,
        )
        if report is None:
            return None
        prior_inputs = report.get("scheduler_inputs")
        if not isinstance(prior_inputs, dict) or str(
            prior_inputs.get("evidence_fingerprint") or ""
        ) != str(scheduler_inputs.get("evidence_fingerprint") or ""):
            return None
        return report

    def _recent_unsealed_weekly_report_for_fallback(
        self,
        *,
        now: datetime,
        scheduler_inputs: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Recognize recent legacy evidence but never promote or rerun it."""

        if not (
            self.harness_report_path.is_file()
            and self.promotion_artifact_path.is_file()
        ):
            return None
        try:
            expected_profile_count = int(
                recent_window_profile_set_contract(
                    load_premarket_parameter_config()
                )["expected_profile_count"]
            )
            report = self._read_object(self.harness_report_path)
            promotion = self._read_object(self.promotion_artifact_path)
            automatic = report.get("automatic_promotion")
            contract = report.get("selection_contract")
            shortterm = report.get("shortterm")
            window = (
                shortterm.get("window")
                if isinstance(shortterm, dict)
                and isinstance(shortterm.get("window"), dict)
                else {}
            )
            prior_inputs = report.get("scheduler_inputs")
            weekly_search_date = datetime.fromisoformat(
                str(
                    report.get("scheduler_weekly_search_date")
                    or report.get("scheduler_session_date")
                    or ""
                )
            ).date()
            age_days = (now.date() - weekly_search_date).days
            baseline_objective = float(
                shortterm.get("baseline_objective")
            )
            selected_objective = float(
                shortterm.get("selected_objective")
            )
            if not (
                report.get("promotion_artifact") == promotion
                and isinstance(automatic, dict)
                and isinstance(contract, dict)
                and contract.get("mode") == "latest_63_session_best"
                and not recent_window_selection_contract_valid(contract)
                and all(
                    field not in contract
                    for field in RECENT_WINDOW_EXACT_CONTRACT_FIELDS
                )
                and isinstance(prior_inputs, dict)
                and prior_inputs.get("evidence_fingerprint")
                == scheduler_inputs.get("evidence_fingerprint")
                and 0 <= age_days < 7
                and isinstance(report.get("profile_counts"), dict)
                and int(report["profile_counts"].get("shortterm") or 0)
                == expected_profile_count
                and isinstance(shortterm, dict)
                and int(shortterm.get("evaluated_candidate_count") or 0)
                == expected_profile_count
                and int(window.get("required_session_count") or 0) == 63
                and len(list(window.get("sessions") or [])) == 63
                and math.isfinite(baseline_objective)
                and math.isfinite(selected_objective)
                and selected_objective > baseline_objective
            ):
                return None
        except (
            OSError,
            UnicodeError,
            json.JSONDecodeError,
            TypeError,
            ValueError,
        ):
            return None
        return report

    def prepare_weekly_parameter_cache(
        self,
        now: datetime | None = None,
        *,
        force: bool = False,
    ) -> dict[str, Any]:
        """Run the expensive search outside the market-start critical path."""

        current = (now or self.now()).astimezone(base.KST)
        if load_premarket_parameter_config()["daily_overlay"].get("weekly_search_enabled") is False:
            return {
                "ok": True,
                "status": "disabled_deployment_profile",
                "weekly_search_date": "",
                "simulation_status": "disabled",
                "optimizer_executed": False,
                "orders_authorized": False,
            }
        if not force:
            scheduler_inputs = self._current_scheduler_inputs()
            reusable = self._reusable_weekly_report(
                now=current,
                scheduler_inputs=scheduler_inputs,
            )
            if reusable is not None:
                last_promoted_saved = self._persist_last_promoted_report(
                    report=reusable,
                    now=current,
                )
                return {
                    "ok": True,
                    "status": "reused",
                    "weekly_search_date": str(
                        reusable.get("scheduler_weekly_search_date") or ""
                    ),
                    "simulation_status": str(
                        reusable.get("scheduler_simulation_status")
                        or reusable.get("status")
                        or "unknown"
                    ),
                    "harness_report_path": str(self.harness_report_path),
                    "promotion_artifact_path": str(
                        self.promotion_artifact_path
                    ),
                    "optimizer_executed": False,
                    "last_promoted_saved": last_promoted_saved,
                }
            retained_unsealed = self._recent_unsealed_weekly_report_for_fallback(
                now=current,
                scheduler_inputs=scheduler_inputs,
            )
            if retained_unsealed is not None:
                return {
                    "ok": True,
                    "status": "recent_unsealed_report_retained_fallback",
                    "weekly_search_date": str(
                        retained_unsealed.get(
                            "scheduler_weekly_search_date"
                        )
                        or ""
                    ),
                    "simulation_status": str(
                        retained_unsealed.get("status") or "unknown"
                    ),
                    "harness_report_path": str(self.harness_report_path),
                    "promotion_artifact_path": str(
                        self.promotion_artifact_path
                    ),
                    "optimizer_executed": False,
                    "live_apply_allowed": False,
                    "fallback_reason": (
                        "recent_report_missing_exact_profile_ledger"
                    ),
                }

        input_builder: dict[str, Any]
        try:
            built_input = build_and_write_trading_parameter_harness_input(
                output_path=self.harness_input_path,
                shortterm_base_path=self.shortterm_base_path,
                longterm_review_log_path=self.root
                / "cache"
                / "longterm_review_log.json",
                daily_cache_dir=self.root / "cache" / "daily",
                orders_path=self.root / "cache" / "orders.json",
                positions_path=self.root / "cache" / "positions.json",
                embed_shortterm_observations=False,
            )
            builder_evidence = (
                built_input.get("builder_evidence")
                if isinstance(built_input.get("builder_evidence"), dict)
                else {}
            )
            input_builder = {
                "status": str(built_input.get("status") or "unknown"),
                "observation_counts": dict(
                    builder_evidence.get("observation_counts") or {}
                ),
                "blocker_count": len(
                    list(builder_evidence.get("blockers") or [])
                ),
                "shortterm_observations_embedded": bool(
                    builder_evidence.get("shortterm_observations_embedded")
                ),
            }
        except Exception as exc:
            input_builder = {
                "status": "failed",
                "reason": f"{type(exc).__name__}: {str(exc)[:400]}",
            }
        scheduler_inputs = self._current_scheduler_inputs()

        harness_input_exists = bool(scheduler_inputs["harness_input_used"])
        shortterm_base_exists = bool(scheduler_inputs["shortterm_base_used"])
        weekly_run_failed = False
        optimizer_executed = False
        if input_builder["status"] == "failed":
            weekly_run_failed = True
            report = self._rejected_harness_report(
                now=current,
                reason="parameter_harness_input_build_failed",
                simulation_status="failed_input_build",
                detail=str(input_builder.get("reason") or ""),
            )
        elif not harness_input_exists and not shortterm_base_exists:
            report = self._rejected_harness_report(
                now=current,
                reason="parameter_harness_inputs_missing",
                simulation_status="skipped_no_inputs",
            )
        else:
            try:
                harness_payload = (
                    self._read_object(self.harness_input_path)
                    if harness_input_exists
                    else {}
                )
                optimizer_executed = True
                report = run_harness(
                    harness_payload,
                    shortterm_base_path=(
                        self.shortterm_base_path
                        if shortterm_base_exists
                        and not input_builder.get(
                            "shortterm_observations_embedded"
                        )
                        else None
                    ),
                )
                report["scheduler_simulation_status"] = str(
                    report.get("status") or "unknown"
                )
            except Exception as exc:
                weekly_run_failed = True
                report = self._rejected_harness_report(
                    now=current,
                    reason="parameter_harness_execution_failed",
                    simulation_status="failed",
                    detail=f"{type(exc).__name__}: {str(exc)[:400]}",
                )

        promotion_artifact = report.get("promotion_artifact")
        if not isinstance(promotion_artifact, dict):
            weekly_run_failed = True
            report = self._rejected_harness_report(
                now=current,
                reason="parameter_promotion_artifact_missing",
                simulation_status="failed_contract",
            )
            promotion_artifact = report["promotion_artifact"]

        report["scheduler_session_date"] = current.date().isoformat()
        report["scheduler_weekly_search_date"] = current.date().isoformat()
        report["scheduler_refresh_mode"] = "weekly_precomputed"
        report["scheduler_inputs"] = scheduler_inputs
        report["scheduler_input_builder"] = input_builder
        write_json_atomic(self.harness_report_path, report)
        write_json_atomic(self.promotion_artifact_path, promotion_artifact)
        last_promoted_saved = self._persist_last_promoted_report(
            report=report,
            now=current,
        )
        input_build_ok = (
            input_builder["status"] != "failed"
            and not weekly_run_failed
        )
        return {
            "ok": input_build_ok,
            "status": "computed" if input_build_ok else "failed",
            "weekly_search_date": current.date().isoformat(),
            "simulation_status": str(
                report.get("scheduler_simulation_status")
                or report.get("status")
                or "unknown"
            ),
            "input_builder": input_builder,
            "harness_report_path": str(self.harness_report_path),
            "promotion_artifact_path": str(self.promotion_artifact_path),
            "optimizer_executed": optimizer_executed,
            "last_promoted_saved": last_promoted_saved,
        }

    def _current_deployment_runtime_profile(self, now: datetime) -> dict[str, Any]:
        expected_commit = current_source_commit()
        if not expected_commit:
            raise ValueError("runtime source identity is missing")
        sealed = load_deployment_score_profile(
            self.deployment_score_profile_path, expected_source_commit=expected_commit,
            require_decision_context=True,
        )
        return build_deployment_runtime_profile(sealed, session_date=now.date(), generated_at=now)

    def _deployment_profile_for_session(
        self,
        now: datetime,
        *,
        refresh_mode: str,
    ) -> dict[str, Any]:
        profile = self._current_deployment_runtime_profile(now)
        sealed = profile["deployment_score_profile"]
        profile["parameter_refresh_mode"] = refresh_mode
        profile["deployment_reference_trading_date"] = sealed[
            "reference_trading_date"
        ]
        write_runtime_profile_atomic(profile, path=self.active_profile_path)
        return self._profile_preparation_summary(
            report={
                "status": "deployment_profile_validated",
                "scheduler_simulation_status": "disabled",
                "optimizer_executed": False,
                "deployment_score_profile_fingerprint": sealed[
                    "profile_fingerprint"
                ],
                "source_commit": sealed["source_commit"],
                "decision_data_fingerprint": sealed[
                    "decision_data_fingerprint"
                ],
            },
            profile=profile,
            reused=False,
            refresh_mode=refresh_mode,
        )

    def _prepare_premarket_runtime_profile(
        self,
        now: datetime,
    ) -> dict[str, Any]:
        existing = self._existing_premarket_profile(
            now,
        )
        if existing is not None:
            return existing
        return self._deployment_profile_for_session(
            now,
            refresh_mode="deployment_gpt_profile",
        )

    def _prepare_safe_same_session_catchup_profile(
        self,
        now: datetime,
    ) -> dict[str, Any]:
        existing = self._existing_premarket_profile(
            now,
        )
        if existing is not None:
            return existing
        return self._deployment_profile_for_session(
            now,
            refresh_mode="same_session_deployment_gpt_profile",
        )

    def _premarket_apply_timeout_seconds(self, now: datetime) -> float:
        """Bound profile application so one hung call cannot cross start gates."""

        configured = max(0.0, float(self.args.weights_timeout_seconds))
        current = now.astimezone(base.KST)
        start_hour, start_minute = base._parse_clock(self.args.autotrade_start_at)
        start_at = current.replace(
            hour=start_hour,
            minute=start_minute,
            second=0,
            microsecond=0,
        )
        buy_open_at = current.replace(
            hour=9,
            minute=15,
            second=0,
            microsecond=0,
        )
        boundary = (
            start_at
            if current < start_at
            else buy_open_at if current < buy_open_at else None
        )
        if boundary is not None:
            # Reserve transport/exception-handling time. When less than this
            # remains, skip the call instead of rounding up across a gate.
            safe_budget = (boundary - current).total_seconds() - 0.25
            if safe_budget <= 0.0:
                return 0.0
            return min(configured, safe_budget)
        if configured <= 0.0:
            return 0.0
        remaining = max(
            0.001,
            min(
                float(self.args.retry_seconds),
                float(self.args.poll_seconds),
            ),
        )
        return min(configured, remaining)

    @staticmethod
    def _weekly_parameter_worker_environment() -> dict[str, str]:
        environment = {
            key: value
            for key in WEEKLY_PARAMETER_WORKER_ENV_KEYS
            if (value := os.environ.get(key)) is not None
        }
        environment.update(
            {
                "PYTHONUNBUFFERED": "1",
                "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE": "0",
                "KIWOM_LONGTERM_SCHEDULER_ENABLED": "0",
                "KIWOM_LONGTERM_LIVE_EXECUTION_ENABLED": "0",
                "KIWOM_LONGTERM_CONFIRM_LIVE": "0",
            }
        )
        return environment

    @staticmethod
    def _available_memory_mib() -> float | None:
        try:
            for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
                if line.startswith("MemAvailable:"):
                    return float(line.split()[1]) / 1024.0
        except (OSError, UnicodeError, ValueError, IndexError):
            return None
        return None

    @staticmethod
    def _process_rss_mib(pid: int) -> float | None:
        try:
            for line in Path(f"/proc/{pid}/status").read_text(encoding="ascii").splitlines():
                if line.startswith("VmRSS:"):
                    return float(line.split()[1]) / 1024.0
        except (OSError, UnicodeError, ValueError, IndexError):
            return None
        return None

    def _run_internal_canary_subprocess(
        self,
        *,
        now: datetime,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        available = self._available_memory_mib()
        if os.name != "nt" and available is None:
            return {
                "ok": False,
                "status": "resource_preflight_unavailable",
                "orders_authorized": False,
                "broker_credentials_inherited": False,
            }
        if available is not None and available < float(self.args.internal_canary_min_available_mib):
            return {
                "ok": False,
                "status": "resource_preflight_failed",
                "available_memory_mib": round(available, 2),
                "orders_authorized": False,
                "broker_credentials_inherited": False,
            }
        command = [
            sys.executable,
            str(self.root / "scripts" / "run_internal_parameter_canary.py"),
            "--shortterm-base",
            str(self.shortterm_base_path),
            "--orders",
            str(self.root / "cache" / "orders.json"),
            "--policy",
            str(self.root / "config" / "internal_parameter_canary_policy.json"),
            "--output-root",
            str(self.internal_canary_root),
            "--session-date",
            now.date().isoformat(),
        ]
        try:
            process = subprocess.Popen(
                command,
                cwd=str(self.root),
                env=self._weekly_parameter_worker_environment(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            return {
                "ok": False,
                "status": "launch_failed",
                "reason": f"{type(exc).__name__}: {str(exc)[:300]}",
                "orders_authorized": False,
                "broker_credentials_inherited": False,
            }
        deadline = time.monotonic() + max(1.0, float(timeout_seconds))
        peak_rss_mib = 0.0
        killed_for_memory = False
        stdout = ""
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                process.terminate()
                try:
                    process.communicate(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.communicate()
                return {
                    "ok": False,
                    "status": "timed_out",
                    "orders_authorized": False,
                    "broker_credentials_inherited": False,
                    "peak_rss_mib": round(peak_rss_mib, 2),
                }
            try:
                stdout, _stderr = process.communicate(timeout=min(1.0, remaining))
                break
            except subprocess.TimeoutExpired:
                rss = self._process_rss_mib(process.pid)
                if rss is not None:
                    peak_rss_mib = max(peak_rss_mib, rss)
                    if rss > float(self.args.internal_canary_max_rss_mib):
                        killed_for_memory = True
                        process.terminate()
                        try:
                            process.communicate(timeout=10)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.communicate()
                        break
        if killed_for_memory:
            return {
                "ok": False,
                "status": "memory_limit_exceeded",
                "orders_authorized": False,
                "broker_credentials_inherited": False,
                "peak_rss_mib": round(peak_rss_mib, 2),
            }
        if process.returncode != 0:
            return {
                "ok": False,
                "status": "failed",
                "exit_code": process.returncode,
                "orders_authorized": False,
                "broker_credentials_inherited": False,
                "peak_rss_mib": round(peak_rss_mib, 2),
            }
        try:
            payload = json.loads(str(stdout or "").strip())
        except json.JSONDecodeError:
            payload = {"ok": False, "status": "invalid_worker_output"}
        return {
            **payload,
            "subprocess": True,
            "orders_authorized": False,
            "broker_credentials_inherited": False,
            "peak_rss_mib": round(peak_rss_mib, 2),
        }

    def _weekly_internal_canary_tick(self, now: datetime) -> None:
        if load_premarket_parameter_config()["daily_overlay"].get("weekly_search_enabled") is False:
            return
        current = now.astimezone(base.KST)
        if current.weekday() != 6:
            return
        current_minute = _minutes_now(current)
        if not (
            _clock_minutes(self.args.internal_canary_at)
            <= current_minute
            < _clock_minutes(self.args.internal_canary_window_end)
        ):
            return
        partitioned_research_lock = (
            self.root / "tmp" / "partitioned_research.active.lock"
        )
        if partitioned_research_lock.exists():
            self.runtime_status["last_weekly_internal_canary"] = {
                "ok": False,
                "status": "deferred_partitioned_research_active",
                "orders_authorized": False,
                "at": current.isoformat(timespec="seconds"),
            }
            return
        marker = self._marker("weekly_internal_canary", current)
        if marker.is_file() or not self._retry_due("weekly_internal_canary", current):
            return
        result = self._run_internal_canary_subprocess(
            now=current,
            timeout_seconds=float(self.args.internal_canary_timeout_seconds),
        )
        self.runtime_status["last_weekly_internal_canary"] = {
            **result,
            "at": current.isoformat(timespec="seconds"),
        }
        if result.get("ok") is True:
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text(f"{current.isoformat(timespec='seconds')}\n", encoding="utf-8")

    def _execution_cost_learning_tick(self, now: datetime) -> None:
        current = now.astimezone(base.KST)
        if current.weekday() >= 5 or _minutes_now(current) < _clock_minutes(self.args.execution_cost_learning_at):
            return
        marker = self._marker("execution_cost_learning", current)
        if marker.is_file() or not self._retry_due("execution_cost_learning", current):
            return
        try:
            orders_payload = self._read_object(self.root / "cache" / "orders.json")
            orders = list(orders_payload.get("orders") or [])
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
            orders = []
        report = build_execution_cost_report(
            orders,
            generated_at=current.isoformat(timespec="seconds"),
        )
        write_json_atomic(self.execution_cost_report_path, report)
        self.runtime_status["last_execution_cost_learning"] = {
            "ok": True,
            "at": current.isoformat(timespec="seconds"),
            "status": report["status"],
            "sample_count": report["sample_count"],
            "effective_round_trip_cost_bps": report["effective_round_trip_cost_bps"],
            "orders_authorized": False,
        }
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(f"{current.isoformat(timespec='seconds')}\n", encoding="utf-8")

    def _reusable_internal_canary_report(self, *, now: datetime) -> dict[str, Any] | None:
        try:
            report = self._read_object(self.internal_canary_report_path)
            generated = datetime.fromisoformat(str(report.get("generated_at") or "").replace("Z", "+00:00"))
            if generated.tzinfo is None:
                return None
            age = now.astimezone(base.KST) - generated.astimezone(base.KST)
            if not (timedelta(0) <= age < timedelta(days=8)):
                return None
            if (
                report.get("schema_version")
                != "weekly-internal-parameter-canary-v2"
                or report.get("mode")
                != "relative-winner-internal-weights-canary-v2"
                or report.get("orders_authorized") is not False
                or report.get("automatic_promotion", {}).get("live_apply_allowed") is not True
            ):
                return None
            development_lock = report.get("development_lock")
            sealed_oos = report.get("sealed_oos_report")
            operator_canary = report.get("operator_canary")
            automatic_promotion = report.get("automatic_promotion")
            if not all(
                isinstance(value, dict)
                for value in (
                    development_lock,
                    sealed_oos,
                    operator_canary,
                    automatic_promotion,
                )
            ):
                return None
            lock_fingerprint = str(
                development_lock.get("development_lock_fingerprint") or ""
            )
            lock_body = {
                key: deepcopy(value)
                for key, value in development_lock.items()
                if key != "development_lock_fingerprint"
            }
            oos_fingerprint = str(sealed_oos.get("artifact_fingerprint") or "")
            oos_body = {
                key: deepcopy(value)
                for key, value in sealed_oos.items()
                if key != "artifact_fingerprint"
            }
            current_base_fingerprint = shared_file_fingerprint(
                self.shortterm_base_path
            )
            locked_source_fingerprint = str(
                development_lock.get("source_base_file_fingerprint") or ""
            )
            if (
                not isinstance(development_lock.get("base_identity"), dict)
                or not isinstance(sealed_oos.get("base_identity"), dict)
                or canonical_fingerprint(lock_body) != lock_fingerprint
                or canonical_fingerprint(oos_body) != oos_fingerprint
                or sealed_oos.get("development_lock_fingerprint")
                != lock_fingerprint
                or development_lock.get("base_identity")
                != sealed_oos.get("base_identity")
                or current_base_fingerprint != locked_source_fingerprint
                or operator_canary.get("development_lock_fingerprint")
                != lock_fingerprint
                or operator_canary.get("sealed_oos_artifact_fingerprint")
                != oos_fingerprint
                or operator_canary.get("source_base_file_fingerprint")
                != locked_source_fingerprint
                or operator_canary.get("base_identity_fingerprint")
                != canonical_fingerprint(development_lock["base_identity"])
                or operator_canary.get("selected_result")
                != sealed_oos.get("selected_result")
            ):
                return None
            promotion_evidence = {
                key: deepcopy(value)
                for key, value in operator_canary.items()
                if key not in {"risk_limits", "selected_result"}
            }
            if automatic_promotion.get(
                "evidence_fingerprint"
            ) != canonical_fingerprint(promotion_evidence):
                return None
            profile = build_runtime_profile_from_harness(
                report,
                session_date=now.date(),
                generated_at=now,
                source_report=str(self.internal_canary_report_path),
            )
            shortterm = profile.get("lanes", {}).get("shortterm", {}).get("profile", {})
            if (
                profile.get("status") != "auto_validated_applied"
                or profile.get("fallback_used") is not False
                or shortterm.get("maximum_positions") != 4
                or shortterm.get("maximum_new_buys_per_day") != 1
                or shortterm.get("maximum_new_buys_per_cycle") != 1
            ):
                return None
            validate_runtime_profile(profile, expected_session_date=now.date())
            return report
        except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError):
            return None

    def _run_weekly_parameter_worker_subprocess(
        self,
        *,
        worker_flag: str,
        success_status: str | tuple[str, ...],
        timeout_seconds: float,
    ) -> dict[str, Any]:
        command = [
            sys.executable,
            str(Path(__file__).resolve()),
            "--project-root",
            str(self.root),
            "--trading-api-base",
            "http://127.0.0.1:9",
            "--parameter-harness-input",
            str(self.harness_input_path),
            "--shortterm-simulation-base",
            str(self.shortterm_base_path),
            "--parameter-harness-report",
            str(self.harness_report_path),
            "--parameter-promotion-artifact",
            str(self.promotion_artifact_path),
            worker_flag,
        ]
        failure = {
            "ok": False,
            "status": "failed",
            "subprocess": True,
            "fallback_available": True,
            "orders_authorized": False,
            "broker_credentials_inherited": False,
            "timed_out": False,
            "exit_code": None,
        }
        try:
            process = subprocess.Popen(
                command,
                cwd=str(self.root),
                env=self._weekly_parameter_worker_environment(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            return {
                **failure,
                "reason": (
                    "harness subprocess launch failed: "
                    f"{type(exc).__name__}: {str(exc)[:300]}"
                ),
            }

        try:
            stdout, _stderr = process.communicate(
                timeout=max(1.0, float(timeout_seconds))
            )
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                try:
                    process.communicate(timeout=10)
                except subprocess.TimeoutExpired:
                    pass
            return {
                **failure,
                "timed_out": True,
                "reason": "harness subprocess timed out",
            }

        return_code = process.returncode
        if return_code != 0:
            return {
                **failure,
                "exit_code": return_code,
                "reason": f"harness subprocess exited {return_code}",
            }
        try:
            result = json.loads(str(stdout or "").strip())
        except json.JSONDecodeError:
            return {
                **failure,
                "exit_code": return_code,
                "reason": "harness subprocess result is invalid JSON",
            }
        if not isinstance(result, dict):
            return {
                **failure,
                "exit_code": return_code,
                "reason": "harness subprocess result must be an object",
            }
        accepted_statuses = (
            {success_status}
            if isinstance(success_status, str)
            else set(success_status)
        )
        if (
            result.get("ok") is not True
            or result.get("status") not in accepted_statuses
        ):
            return {
                **failure,
                "exit_code": return_code,
                "reason": "harness subprocess reported failure",
            }
        return {
            **result,
            "subprocess": True,
            "fallback_available": True,
            "orders_authorized": False,
            "broker_credentials_inherited": False,
            "timed_out": False,
            "exit_code": return_code,
        }

    def _run_weekly_parameter_cache_subprocess(
        self,
        *,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        return self._run_weekly_parameter_worker_subprocess(
            worker_flag="--prepare-weekly-parameter-cache",
            success_status=(
                "computed",
                "reused",
                "recent_unsealed_report_retained_fallback",
            ),
            timeout_seconds=timeout_seconds,
        )

    def _run_weekly_parameter_input_subprocess(
        self,
        *,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        return self._run_weekly_parameter_worker_subprocess(
            worker_flag="--build-weekly-parameter-input",
            success_status="built",
            timeout_seconds=timeout_seconds,
        )

    def _weekly_parameter_cache_tick(self, now: datetime) -> None:
        if load_premarket_parameter_config()["daily_overlay"].get("weekly_search_enabled") is False:
            return
        current = now.astimezone(base.KST)
        if current.weekday() != 6:
            return
        current_minute = _minutes_now(current)
        if not (
            _clock_minutes(self.args.weekly_parameter_search_at)
            <= current_minute
            < _clock_minutes(self.args.weekly_parameter_search_window_end)
        ):
            return
        marker = self._marker("weekly_parameter_cache", current)
        if marker.is_file() or not self._retry_due(
            "weekly_parameter_cache",
            current,
        ):
            return
        try:
            end_hour, end_minute = base._parse_clock(
                self.args.weekly_parameter_search_window_end
            )
            window_deadline = current.replace(
                hour=end_hour,
                minute=end_minute,
                second=0,
                microsecond=0,
            )
            timeout_seconds = max(
                1.0,
                (window_deadline - current).total_seconds(),
            )
            result = self._run_weekly_parameter_cache_subprocess(
                timeout_seconds=timeout_seconds,
            )
            if bool(result.get("ok")):
                receipt = self._write_weekly_parameter_cache_receipt(
                    now=current,
                    result=result,
                )
                self.runtime_status["last_weekly_parameter_cache"] = receipt
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text(
                    f"{current.isoformat(timespec='seconds')}\n",
                    encoding="utf-8",
                )
            else:
                self.runtime_status["last_weekly_parameter_cache"] = {
                    **result,
                    "at": current.isoformat(timespec="seconds"),
                }
        except Exception as exc:
            self.runtime_status["last_weekly_parameter_cache"] = {
                "ok": False,
                "status": "failed",
                "at": current.isoformat(timespec="seconds"),
                "reason": str(exc)[:500],
                "subprocess": True,
                "fallback_available": True,
                "orders_authorized": False,
                "broker_credentials_inherited": False,
            }

    def _weekly_parameter_catchup_tick(self, now: datetime) -> None:
        if load_premarket_parameter_config()["daily_overlay"].get("weekly_search_enabled") is False:
            return
        current = now.astimezone(base.KST)
        closed_dates = parse_closed_dates()
        trading_day = bool(
            current.weekday() < 5
            and current.strftime("%Y%m%d") not in closed_dates
        )
        if not trading_day or not _is_first_krx_trading_session_of_week(
            current,
            closed_dates=closed_dates,
        ):
            return
        current_minute = _minutes_now(current)
        if not (
            _clock_minutes(self.weekly_catchup.policy.start_at)
            <= current_minute
            < _clock_minutes(self.weekly_catchup.policy.hard_cutoff_at)
        ):
            return
        try:
            cutoff_hour, cutoff_minute = base._parse_clock(
                self.weekly_catchup.policy.hard_cutoff_at
            )
            cutoff = current.replace(
                hour=cutoff_hour,
                minute=cutoff_minute,
                second=0,
                microsecond=0,
            )
            input_result = self._run_weekly_parameter_input_subprocess(
                timeout_seconds=max(
                    1.0,
                    min(600.0, (cutoff - current).total_seconds()),
                )
            )
            if input_result.get("ok") is not True:
                raise RuntimeError(
                    "weekly catch-up input subprocess failed: "
                    f"{str(input_result.get('reason') or 'unknown failure')[:300]}"
                )
            current = self.now().astimezone(base.KST)
            scheduler_inputs = self._current_scheduler_inputs()
            expected_fingerprint = str(
                scheduler_inputs.get("evidence_fingerprint") or ""
            )
            owner_id = f"linux-trading-scheduler:{os.getpid()}"
            decision = self.weekly_catchup.claim(
                now=current,
                trading_day=True,
                expected_evidence_fingerprint=expected_fingerprint,
                report_path=self.harness_report_path,
                promotion_artifact_path=self.promotion_artifact_path,
                owner_id=owner_id,
            )
            if decision.get("launch") is not True:
                self.runtime_status["last_weekly_parameter_catchup"] = {
                    **decision,
                    "at": current.isoformat(timespec="seconds"),
                    "orders_authorized": False,
                }
                return

            deadline = datetime.fromisoformat(
                str(decision.get("state", {}).get("deadline_at") or "")
            )
            timeout_seconds = max(
                1.0,
                (deadline.astimezone(base.KST) - current).total_seconds(),
            )
            search_result = self._run_weekly_parameter_cache_subprocess(
                timeout_seconds=timeout_seconds,
            )
            search_succeeded = search_result.get("ok") is True
            failure_reason = (
                None
                if search_succeeded
                else str(search_result.get("reason") or "harness subprocess failed")
            )
            finished = self.weekly_catchup.finish(
                now=self.now().astimezone(base.KST),
                expected_evidence_fingerprint=expected_fingerprint,
                report_path=self.harness_report_path,
                promotion_artifact_path=self.promotion_artifact_path,
                owner_id=owner_id,
                search_succeeded=search_succeeded,
                failure_reason=failure_reason,
            )
            self.runtime_status["last_weekly_parameter_catchup"] = {
                **finished,
                "at": self.now().astimezone(base.KST).isoformat(timespec="seconds"),
                "subprocess": True,
                "broker_credentials_inherited": False,
                "orders_authorized": False,
            }
        except Exception as exc:
            self.runtime_status["last_weekly_parameter_catchup"] = {
                "status": "failed",
                "at": current.isoformat(timespec="seconds"),
                "reason": f"{type(exc).__name__}: {str(exc)[:500]}",
                "subprocess": True,
                "fallback_available": True,
                "broker_credentials_inherited": False,
                "orders_authorized": False,
            }

    def _premarket_weights_tick(self, now: datetime) -> None:
        if not base._truthy(os.environ.get("KIWOM_LINUX_AUTOTRADE_ENABLED")):
            return
        current_minute = _minutes_now(now)
        premarket_minute = _clock_minutes(self.args.premarket_weights_at)
        autotrade_start_minute = _clock_minutes(self.args.autotrade_start_at)
        if not (
            premarket_minute
            <= current_minute
            < _clock_minutes(self.args.autotrade_start_window_end)
        ):
            return
        marker = self._marker("premarket_weights", now)
        if marker.is_file() and self._premarket_marker_matches_runtime(now):
            return
        if not self._retry_due("premarket_weights", now):
            return
        try:
            pipeline_ready, _reason, _status = base._trading_data_success_from_events(
                (
                    ("morning", self.delegate._event_status_path("morning")),
                    ("startup", self.delegate._event_status_path("startup")),
                ),
                self.root / "cache" / "latest_scan.json",
                now=now,
                max_age_minutes=float(self.delegate.args.pipeline_max_age_minutes),
            )
            self.delegate._refresh_private_account(
                now,
                pipeline_ok=pipeline_ready,
                require_prepare=True,
            )
            account_refresh = self.delegate.runtime_status.get(
                "last_account_refresh"
            )
            account_action = (
                account_refresh.get("action")
                if isinstance(account_refresh, dict)
                else None
            )
            if account_action not in {"refreshed", "already_done"}:
                account_reason = (
                    account_refresh.get("reason")
                    if isinstance(account_refresh, dict)
                    else None
                )
                raise RuntimeError(
                    str(account_reason or "premarket account prepare is not ready")
                )
            profile_preparation = (
                self._prepare_safe_same_session_catchup_profile(now)
                if current_minute >= autotrade_start_minute
                else self._prepare_premarket_runtime_profile(now)
            )
            prepared_fingerprint = str(
                profile_preparation["profile_fingerprint"]
            )
            # Account preparation and profile loading may have consumed most
            # of the original tick budget. Re-read the clock at the transport
            # boundary; the stale run_once timestamp is not a safe timeout.
            apply_timeout_seconds = self._premarket_apply_timeout_seconds(
                self.now().astimezone(base.KST)
            )
            if apply_timeout_seconds <= 0.0:
                raise RuntimeError(
                    "no safe premarket profile apply budget before the next "
                    "trading gate"
                )
            payload = base._response_data(
                base._http_json(
                    "POST",
                    self._api_url("api/autotrade/premarket/weights"),
                    payload={
                        "prepared_profile_fingerprint": prepared_fingerprint,
                    },
                    timeout_seconds=apply_timeout_seconds,
                )
            )
            api_status = str(payload.get("status") or "")
            ok = bool(payload.get("ok")) and api_status == "ready"
            active_fingerprint = str(
                payload.get("runtime_parameter_profile_fingerprint") or ""
            )
            consumer_fingerprint = str(
                payload.get("consumer_profile_fingerprint") or ""
            )
            if ok and (
                active_fingerprint != prepared_fingerprint
                or consumer_fingerprint != prepared_fingerprint
            ):
                raise RuntimeError(
                    "trading API active and consumer profile fingerprints do "
                    "not both match the prepared runtime profile"
                )
            result = {
                "ok": ok,
                "at": now.isoformat(timespec="seconds"),
                "status": api_status,
                "response": payload,
                "automatic_simulation_status": profile_preparation[
                    "simulation_status"
                ],
                "profile_status": profile_preparation["profile_status"],
                "profile_fingerprint": profile_preparation[
                    "profile_fingerprint"
                ],
                "runtime_parameter_profile_fingerprint": (
                    active_fingerprint or None
                ),
                "consumer_profile_fingerprint": (
                    consumer_fingerprint or None
                ),
                "fallback_used": profile_preparation["fallback_used"],
                "fallback_reasons": profile_preparation["fallback_reasons"],
                "parameter_refresh_mode": profile_preparation[
                    "parameter_refresh_mode"
                ],
                "weekly_search_date": profile_preparation[
                    "weekly_search_date"
                ],
                "daily_policy_refresh": profile_preparation[
                    "daily_policy_refresh"
                ],
                "runtime_profile": profile_preparation,
            }
            self.runtime_status["last_premarket_weights"] = result
            if ok:
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text(f"{now.isoformat(timespec='seconds')}\n", encoding="utf-8")
        except Exception as exc:
            self.runtime_status["last_premarket_weights"] = {
                "ok": False,
                "at": now.isoformat(timespec="seconds"),
                "status": "failed",
                "reason": str(exc)[:500],
            }

    def _premarket_buy_gate_status(self, now: datetime) -> dict[str, Any]:
        enabled = base._truthy(os.environ.get("KIWOM_LINUX_AUTOTRADE_ENABLED"))
        current_minute = _minutes_now(now)
        gate_active = bool(
            enabled
            and current_minute >= _clock_minutes(self.args.premarket_weights_at)
        )
        marker = self._marker("premarket_weights", now)
        ready = bool(
            gate_active
            and marker.is_file()
            and self._premarket_marker_matches_runtime(now)
        )
        result = self.runtime_status.get("last_premarket_weights")
        result_value = result if isinstance(result, dict) else {}
        return {
            "active": gate_active,
            "ready": ready,
            "new_buys_fail_closed": bool(gate_active and not ready),
            "monitoring_and_sells_allowed": True,
            "reason": (
                None
                if ready or not gate_active
                else str(
                    result_value.get("reason")
                    or "current_session_runtime_profile_consumer_not_ready"
                )[:500]
            ),
            "profile_fingerprint": result_value.get("profile_fingerprint"),
            "consumer_profile_fingerprint": result_value.get(
                "consumer_profile_fingerprint"
            ),
        }

    def _premarket_marker_matches_runtime(self, now: datetime) -> bool:
        """Only trust a daily marker for the exact active config/profile."""
        result = self.runtime_status.get("last_premarket_weights")
        if not isinstance(result, dict):
            return False
        response = result.get("response")
        if not isinstance(response, dict):
            return False
        try:
            profile = validate_runtime_profile(
                self._read_object(self.active_profile_path),
                expected_session_date=now.date(),
            )
            if load_premarket_parameter_config()["daily_overlay"].get("weekly_search_enabled") is False:
                expected = self._current_deployment_runtime_profile(now)
                if profile["profile_fingerprint"] != expected["profile_fingerprint"]:
                    return False
            source_report = str(profile.get("source_report") or "").strip()
            if (
                source_report
                and Path(source_report).resolve()
                == self.last_promoted_envelope_path.resolve()
                and self._last_promoted_weekly_report(now=now) is None
            ):
                return False
            applied_at = datetime.fromisoformat(str(result.get("at") or ""))
            if applied_at.tzinfo is None:
                return False
            shortterm = profile["lanes"]["shortterm"]["profile"]
            expected_weights = shortterm["outer_weights"]
        except (
            KeyError,
            OSError,
            UnicodeError,
            json.JSONDecodeError,
            TypeError,
            ValueError,
        ):
            return False
        profile_fingerprint = str(profile.get("profile_fingerprint") or "")
        consumer_fingerprint = str(
            response.get("consumer_profile_fingerprint") or ""
        )
        active_fingerprint = str(
            response.get("runtime_parameter_profile_fingerprint") or ""
        )
        return bool(
            result.get("ok") is True
            and str(result.get("status") or "") == "ready"
            and applied_at.astimezone(base.KST).date() == now.astimezone(base.KST).date()
            and str(result.get("profile_fingerprint") or "")
            == profile_fingerprint
            and str(result.get("consumer_profile_fingerprint") or "")
            == profile_fingerprint
            and str(
                result.get("runtime_parameter_profile_fingerprint") or ""
            )
            == profile_fingerprint
            and active_fingerprint == profile_fingerprint
            and consumer_fingerprint == profile_fingerprint
            and response.get("selected_weights") == expected_weights
        )

    def _longterm_close_tick(self, now: datetime) -> None:
        """Request the plan as soon as its inputs exist, independently of research."""
        if not base._truthy(os.environ.get("KIWOM_LONGTERM_SCHEDULER_ENABLED", "1")):
            return
        if not (_clock_minutes(self.args.longterm_close_at) <= _minutes_now(now)
                < _clock_minutes(self.args.longterm_close_window_end)):
            return
        marker = self._marker("longterm_close", now)
        if marker.is_file():
            try:
                expected = self._current_deployment_runtime_profile(now)
                plan = (base._json_load(self.root / "cache/longterm_engine_state.json") or {}).get("last_rebalance_plan") or {}
                expected_lane = expected["lanes"]["longterm"]["profile_id"]
                session = str(plan.get("source_session_date") or "").replace("-", "")[:8]
                if (plan.get("identity_version") in {2, 3, 4} and plan.get("plan_id")
                    and (session == latest_completed_session_date(now)
                         or (not session and plan.get("identity_version") in {2, 3}))
                    and plan.get("runtime_commit") == current_source_commit()
                    and (plan.get("runtime_parameter_profile") or {}).get("profile_id") == expected_lane):
                    return
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                return
        self._request_longterm_close_cycle(now, event="longterm_close", status_key="last_longterm_close")

    def _longterm_review_capture_inputs(self) -> tuple[dict[str, Any], dict[str, Any]]:
        # Refresh rewrites board/universe clocks; broker sync rewrites position
        # clocks and quotes. Compare captured evidence, not those write events.
        inputs = {"evidence": self._file_fingerprint(
            self.root / "config/longterm_research_evidence.json"
        )}
        board = base._json_load(self.root / "cache/longterm_research.json") or {}
        provenance = board.get("point_in_time_provenance") or {}
        inputs["board"] = canonical_fingerprint({
            **{key: board.get(key) for key in (
                "source_session_date", "score_calculation_profile_fingerprint",
                "capture_readiness", "snapshot_stale", "portfolio_parameters",
            )},
            "provenance": {key: value for key, value in provenance.items()
                           if key not in {"created_at", "snapshot_scanned_at", "source_snapshot_fingerprint"}},
        })
        for name, path, clock in (
            ("snapshot", "cache/longterm_universe_snapshot.json", "generated_at"),
            ("ready", "cache/premarket_data_ready.json", "verified_at"),
        ):
            payload = base._json_load(self.root / path) or {}
            inputs[name] = canonical_fingerprint({key: value for key, value in payload.items() if key != clock})
        positions = (base._json_load(self.root / "cache/positions.json") or {}).get("positions") or {}
        inputs["positions"] = canonical_fingerprint({
            code: {key: row.get(key) for key in (
                "code", "strategy_scope", "qty", "opened_at", "holding_sessions", "held_sessions",
            )}
            for code, row in positions.items() if isinstance(row, dict)
            and str(row.get("strategy_scope") or "").strip().lower() == "longterm"
        })
        engine = base._json_load(self.root / "cache/longterm_engine_state.json") or {}
        inputs["cycle"] = canonical_fingerprint({
            key: engine.get(key) for key in (
                "last_close_cycle_at", "last_rebalance_session_date",
                "last_cycle_summary", "last_rebalance_plan",
                "last_rebalance_cadence", "portfolio_parameters",
            )
        })
        return inputs, board

    def _longterm_review_capture_tick(self, now: datetime) -> None:
        if not base._truthy(os.environ.get("KIWOM_LONGTERM_SCHEDULER_ENABLED", "1")):
            return
        current_minute = _minutes_now(now)
        if not (
            _clock_minutes(self.args.longterm_close_at)
            <= current_minute
            < _clock_minutes(self.args.longterm_close_window_end)
        ):
            return
        review_marker = self._marker("longterm_review_capture", now)
        if not review_marker.is_file() and self._retry_due(
            "longterm_review_capture", now
        ):
            try:
                inputs, board = self._longterm_review_capture_inputs()
                previous = self.runtime_status.get("last_longterm_review_capture") or {}
                same_day = str(previous.get("at") or "")[:10] == now.date().isoformat()
                if (same_day and previous.get("status") == "evidence_blocked"
                        and previous.get("inputs") == inputs):
                    return
                # A newer cached board already incorporates the daily rebuild.
                # If only upstream inputs advanced, retain one forced recovery.
                cached_session = str(board.get("source_session_date") or "").replace("-", "")[:8]
                previous_inputs = previous.get("inputs") or {}
                reuse_board = bool(
                    cached_session == latest_completed_session_date(now)
                    and board.get("snapshot_stale") is False
                    and (not previous_inputs or inputs["board"] != previous_inputs.get("board"))
                )
                review_capture = base._response_data(
                    base._http_json(
                        "POST",
                        self._api_url("api/longterm/reviews/capture"),
                        payload={
                            "note": "scheduled close-cycle PIT evidence",
                            "capture_all_eligible": True,
                            "scheduled_auto_capture": True,
                            "force_refresh_board": not reuse_board,
                        },
                        timeout_seconds=float(
                            self.args.longterm_close_timeout_seconds
                        ),
                    )
                )
                provenance = (
                    review_capture.get("provenance")
                    if isinstance(review_capture.get("provenance"), dict)
                    else {}
                )
                candidate_count = int(
                    review_capture.get("candidate_count") or 0
                )
                eligible_candidate_count = int(
                    review_capture.get("eligible_candidate_count") or 0
                )
                captured_membership_count = int(
                    review_capture.get(
                        "captured_eligible_membership_count"
                    )
                    or 0
                )
                evidence_ready_candidate_count = int(
                    review_capture.get("evidence_ready_candidate_count")
                    or 0
                )
                capture_ok = bool(
                    provenance.get("verification_status") == "verified"
                    and provenance.get("lookahead_free") is True
                    and review_capture.get("snapshot_stale") is False
                    and str(
                        review_capture.get("evidence_session_date") or ""
                    ).strip()
                    and review_capture.get("capture_policy")
                    == "all_dynamic_outcome_eligible_candidates"
                    and candidate_count > 0
                    and candidate_count == eligible_candidate_count
                    and candidate_count == captured_membership_count
                    and candidate_count == evidence_ready_candidate_count
                    and int(
                        review_capture.get(
                            "position_engine_context_blocked_count"
                        )
                        or 0
                    )
                    == 0
                    and int(
                        review_capture.get(
                            "evidence_blocked_candidate_count"
                        )
                        or 0
                    )
                    == 0
                )
                # Refresh changes the board itself. Remember only that output;
                # keep the original upstream identities so concurrent progress
                # during the HTTP request remains eligible for the next retry.
                current_inputs, current_board = self._longterm_review_capture_inputs()
                captured_source = provenance.get("source_snapshot_fingerprint")
                if (captured_source and captured_source
                        == (current_board.get("point_in_time_provenance") or {}).get("source_snapshot_fingerprint")):
                    inputs["board"] = current_inputs["board"]
                self.runtime_status["last_longterm_review_capture"] = {
                    "ok": capture_ok,
                    "at": now.isoformat(timespec="seconds"),
                    "status": (
                        "captured" if capture_ok else "evidence_blocked"
                    ),
                    "response": review_capture,
                    "inputs": inputs,
                }
                if capture_ok:
                    review_marker.parent.mkdir(
                        parents=True, exist_ok=True
                    )
                    review_marker.write_text(
                        f"{now.isoformat(timespec='seconds')}\n",
                        encoding="utf-8",
                    )
            except Exception as exc:
                self.runtime_status["last_longterm_review_capture"] = {
                    "ok": False,
                    "at": now.isoformat(timespec="seconds"),
                    "status": "failed",
                    "reason": str(exc)[:500],
                }

        close = self.runtime_status.get("last_longterm_close")
        if isinstance(close, dict):
            close["review_capture"] = self.runtime_status.get("last_longterm_review_capture")

    def _longterm_plan_matches_latest_session(self, now: datetime) -> bool:
        """True when the stored plan is sealed for this source, profile and latest completed session."""
        try:
            expected = self._current_deployment_runtime_profile(now)
            plan = (base._json_load(self.root / "cache/longterm_engine_state.json") or {}).get("last_rebalance_plan") or {}
            expected_lane = expected["lanes"]["longterm"]["profile_id"]
            latest = latest_completed_session_date(now)
            expected_session = f"{latest[:4]}-{latest[4:6]}-{latest[6:8]}"
            return bool(
                plan.get("plan_id")
                and str(plan.get("source_session_date") or "")[:10] == expected_session
                and plan.get("runtime_commit") == current_source_commit()
                and (plan.get("runtime_parameter_profile") or {}).get("profile_id") == expected_lane
            )
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            # Unverifiable source/profile evidence must not trigger a replan.
            return True

    def _longterm_morning_catchup_tick(self, now: datetime) -> None:
        """Rebuild a missed close plan from the latest completed session before the open.

        The evening close window can pass before that session's research exists
        (skipped post-close collection) or a deployment can retire the evening
        plan. Morning collection still produces the same completed-session
        evidence, so the unchanged close cycle runs once more before 09:01.
        """
        if not base._truthy(os.environ.get("KIWOM_LONGTERM_SCHEDULER_ENABLED", "1")):
            return
        if now.astimezone(base.KST).weekday() >= 5:
            return
        current_minute = _minutes_now(now)
        if not (
            _clock_minutes(self.args.longterm_catchup_at)
            <= current_minute
            < _clock_minutes(self.args.longterm_open_at)
        ):
            return
        if self._longterm_plan_matches_latest_session(now):
            return
        self._request_longterm_close_cycle(now, event="longterm_catchup", status_key="last_longterm_catchup")

    def _request_longterm_close_cycle(self, now: datetime, *, event: str, status_key: str) -> None:
        marker = self._marker(event, now)
        if not self._retry_due(event, now):
            return
        try:
            state = base._response_data(
                base._http_json("GET", self._api_url("api/longterm/state"), timeout_seconds=30)
            )
            if not bool(state.get("is_active")):
                base._http_json(
                    "POST",
                    self._api_url("api/longterm/start"),
                    payload={},
                    timeout_seconds=120,
                )
            payload = base._response_data(
                base._http_json(
                    "POST",
                    self._api_url("api/longterm/run-close-cycle"),
                    payload={},
                    timeout_seconds=float(self.args.longterm_close_timeout_seconds),
                )
            )
            close_completed = bool(
                (
                    payload.get("ran")
                    and str(payload.get("engine_state") or "")
                    == "READY_FOR_NEXT_SESSION"
                )
                or (
                    not payload.get("ran")
                    and str(payload.get("reason") or "")
                    == "rebalance_interval_not_reached"
                    and str(payload.get("engine_state") or "") == "RUNNING"
                )
            )
            ok = close_completed
            result = {
                "ok": ok,
                "at": now.isoformat(timespec="seconds"),
                "status": payload.get("engine_state"),
                "response": payload,
                "review_capture": self.runtime_status.get(
                    "last_longterm_review_capture"
                ),
            }
            self.runtime_status[status_key] = result
            if ok:
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text(f"{now.isoformat(timespec='seconds')}\n", encoding="utf-8")
        except Exception as exc:
            self.runtime_status[status_key] = {
                "ok": False,
                "at": now.isoformat(timespec="seconds"),
                "status": "failed",
                "reason": str(exc)[:500],
            }

    def _longterm_open_tick(self, now: datetime) -> None:
        current_minute = _minutes_now(now)
        if not (
            _clock_minutes(self.args.longterm_open_at)
            <= current_minute
            < _clock_minutes(self.args.longterm_open_window_end)
        ):
            return
        if not (
            base._truthy(os.environ.get("KIWOM_LONGTERM_LIVE_EXECUTION_ENABLED"))
            and base._truthy(os.environ.get("KIWOM_LONGTERM_CONFIRM_LIVE"))
        ):
            self.runtime_status["last_longterm_open"] = {
                "ok": False,
                "at": now.isoformat(timespec="seconds"),
                "status": "disabled",
                "reason": "longterm live execution requires both explicit flags",
            }
            return
        if self.delegate.pause_path.exists():
            self.runtime_status["last_longterm_open"] = {
                "ok": False,
                "at": now.isoformat(timespec="seconds"),
                "status": "paused",
                "reason": f"pause file exists: {self.delegate.pause_path}",
            }
            return
        marker = self._marker("longterm_open", now)
        if marker.is_file() or not self._retry_due("longterm_open", now):
            return
        try:
            payload = base._response_data(
                base._http_json(
                    "POST",
                    self._api_url("api/longterm/run-next-session-orders"),
                    payload={},
                    timeout_seconds=float(self.args.longterm_open_timeout_seconds),
                )
            )
            ok = bool(payload.get("ran"))
            result = {
                "ok": ok,
                "at": now.isoformat(timespec="seconds"),
                "status": payload.get("engine_state"),
                "submitted_count": int(payload.get("submitted_count") or 0),
                "rejected_count": int(payload.get("rejected_count") or 0),
                "response": payload,
            }
            self.runtime_status["last_longterm_open"] = result
            if ok:
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text(f"{now.isoformat(timespec='seconds')}\n", encoding="utf-8")
        except Exception as exc:
            self.runtime_status["last_longterm_open"] = {
                "ok": False,
                "at": now.isoformat(timespec="seconds"),
                "status": "failed",
                "reason": str(exc)[:500],
            }

    @contextmanager
    def _evening_pipeline_slot(self):
        """Borrow the existing pipeline lock, without truncating its owner's PID."""
        try:
            import fcntl
        except ImportError:
            fcntl = None
        path = self.root / "tmp/linux_morning_pipeline.lock"
        if fcntl is None:
            path = path.with_name(path.name + ".windows")
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = None
        acquired = False
        try:
            try:
                handle = path.open("a+" if fcntl is not None else "x", encoding="utf-8")
                if fcntl is not None:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                else:
                    handle.write(f"{os.getpid()}\n")
                    handle.flush()
                acquired = True
            except (BlockingIOError, FileExistsError):
                pass
            yield handle if acquired else None
        finally:
            if handle is not None:
                handle.close()
            if acquired and fcntl is None:
                path.unlink(missing_ok=True)

    def _evening_publication_pending(self, now: datetime, session: datetime) -> bool:
        """A reconcile attempted marker is deliberately not completion evidence."""
        status = base._json_load(self.root / "tmp/linux_pipeline_post_close.last.json") or {}
        started = base._parse_timestamp(status.get("started_at"))
        finished = base._parse_timestamp(status.get("finished_at"))
        close = base._kst_clock(session, os.environ.get("KIWOM_LINUX_REGULAR_CLOSE_AT", "15:30"))
        deterministic = base._is_terminal_production_failure(status, now=session)
        if finished is None or not close <= finished <= now:
            return True
        if status.get("status") not in {"ok", "failed"}:
            return True
        if not deterministic and not (started is not None and close <= started <= finished):
            return True
        # The owner announces queued work before entering the child flock.
        owner = base._json_load(self.root / "tmp/linux_orchestrator.last.json") or {}
        active_at = base._parse_timestamp(owner.get("active_pipeline_started_at"))
        if owner.get("active_event") and active_at is not None and finished <= active_at <= now:
            return True
        ready = base._json_load(self.root / "cache/premarket_data_ready.json") or {}
        reconcile = base._kst_clock(session, self.delegate.args.post_close_reconcile_at)
        try:
            text = self._marker("post_close_reconcile", session).read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            text = ""
        kind, separator, stamp = text.partition("=")
        reconciliation_at = base._parse_timestamp(stamp if separator else text)
        if separator:
            matched_reconciliation = (kind in {"attempted_at", "reused_collection_at"}
                and reconciliation_at is not None and started is not None
                and reconcile <= reconciliation_at <= started <= finished)
        else:
            # Legacy plain timestamps represent completion/adoption, not a
            # queued attempt. A terminal late collection must already exist.
            matched_reconciliation = (reconciliation_at is not None and started is not None
                and reconcile <= started <= finished <= reconciliation_at <= now)
        reconciled = (self._marker("post_close", session).exists()
                      and matched_reconciliation)
        # Yesterday's post-close is no longer due in the public scheduler.
        # The caller's window ends before today's morning/weekly preparation.
        past_session_window = now.date() > session.date()
        if (status.get("status") == "failed" and not deterministic
                and not reconciled and not past_session_window):
            return True  # A normal retry can still be queued today.
        if (ready.get("schema_version") == 2 and ready.get("status") == "ready"
                and ready.get("trading_session_ready") is False and int(ready.get("session_lag") or 0) == 1):
            if now >= reconcile and not deterministic and not past_session_window and not reconciled:
                return True
        return False

    def _evening_window(self, now: datetime) -> tuple[datetime, datetime] | None:
        # The full source handoff can launch public collection after it starts
        # the new scheduler. Leave the shared lock available until it finishes.
        if os.path.lexists(self.root / "tmp/prebuild_image_tag_restore.required"):
            return None
        current = now.astimezone(base.KST)
        if current.weekday() == 6:
            return None  # Sunday belongs to the existing weekly jobs.
        token = latest_completed_session_date(current)
        session = datetime.strptime(token, "%Y%m%d").replace(tzinfo=base.KST)
        closed = parse_closed_dates(years=(current.year,))
        trading_day = current.weekday() < 5 and current.strftime("%Y%m%d") not in closed
        end = base._kst_clock(current, "23:30")
        if current.date() != session.date() and trading_day:
            # Finish before either public collection or first-session weekly
            # catchup, rather than competing with any preopen preparation.
            end = min(base._kst_clock(current, self.delegate.args.pipeline_at),
                      base._kst_clock(current, self.weekly_catchup.policy.start_at))
        elif current.date() == session.date() and _minutes_now(current) < _clock_minutes(self.args.longterm_close_at):
            return None
        if current >= end:
            return None
        ready = base._json_load(self.root / "cache/premarket_data_ready.json") or {}
        if (ready.get("trading_session_ready") is False and int(ready.get("session_lag") or 0) == 1):
            reconcile = base._kst_clock(session, self.delegate.args.post_close_reconcile_at)
            if current < reconcile:
                end = min(end, reconcile)
        return session, end

    def _run_evening_evaluation(self, event: str, *, now: datetime, session: datetime,
                                deadline: datetime, handle: Any) -> dict[str, Any]:
        # Leave time to reap the child before the next protected window.
        budget = (deadline - now).total_seconds() - 10.0
        if budget <= 0:
            return {"ok": False, "status": "deferred"}
        command = [sys.executable, "-m", "scripts._evening_research_worker",
                   "--project-root", str(self.root), "--journal-root", str(self.research_journal_root),
                   "--event", event, "--session", session.strftime("%Y%m%d"),
                   "--timeout-seconds", str(budget)]
        kwargs = {"pass_fds": (handle.fileno(),)} if os.name != "nt" else {}
        process = subprocess.Popen(command, cwd=str(ROOT),
            env=self._weekly_parameter_worker_environment(), stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", **kwargs)
        if os.name == "nt":
            # The existing Windows fallback must name the child, so a parent
            # restart cannot reclaim the lock while that child is still alive.
            handle.seek(0)
            handle.truncate()
            handle.write(f"{process.pid}\n")
            handle.flush()
        try:
            stdout, _stderr = process.communicate(timeout=budget)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.communicate(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate(timeout=3)
            return {"ok": False, "status": "timed_out"}
        if process.returncode not in {0, 1}:
            return {"ok": False, "status": "failed", "exit_code": process.returncode}
        result = json.loads(stdout)
        if not isinstance(result, dict):
            raise ValueError("evening worker result must be an object")
        if process.returncode:
            result = {**result, "ok": False, "exit_code": process.returncode}
        return result

    def _evening_research_tick(self, clock) -> None:
        if self._evening_thread is not None and self._evening_thread.is_alive():
            return
        now = clock()
        window = self._evening_window(now)
        if window is None or not any(self._evening_event_due(event, now, *window)
                for event in ("preclose_outcome", "paper_50m", "longterm_review_capture")):
            return
        if self.args.once:
            self._run_evening_research(clock)
            return
        self._evening_thread = threading.Thread(target=self._run_evening_research,
            args=(clock,), name="evening-research", daemon=True)
        self._evening_thread.start()

    def _evening_event_due(self, event: str, now: datetime, session: datetime, deadline: datetime) -> bool:
        if self._marker(event, session).exists() or not self._retry_due(event, now, record=False):
            return False
        if event == "longterm_review_capture":
            return (base._truthy(os.environ.get("KIWOM_LONGTERM_SCHEDULER_ENABLED", "1"))
                    and now.date() == session.date()
                    and _clock_minutes(self.args.longterm_close_at) <= _minutes_now(now) < _clock_minutes(self.args.longterm_close_window_end)
                    and (deadline - now).total_seconds() > float(self.args.longterm_close_timeout_seconds) + 10)
        if now.date() == session.date():
            start = self.args.preclose_outcome_at if event == "preclose_outcome" else self.args.paper_50m_at
            end = self.args.preclose_outcome_window_end if event == "preclose_outcome" else self.args.paper_50m_window_end
            if not _clock_minutes(start) <= _minutes_now(now) < _clock_minutes(end):
                return False
        if event == "paper_50m" and not self._marker("preclose_outcome", session).exists():
            prior = self.runtime_status.get("last_preclose_outcome") or {}
            if not (prior.get("ok") is True and prior.get("session_date") == session.date().isoformat()):
                return False
        return (deadline - now).total_seconds() > 10

    def _run_evening_research(self, clock) -> None:
        # One owner, no persistent queue: per-session markers survive restarts.
        # Reacquire/recheck between jobs so a newly queued publication wins.
        for event in ("preclose_outcome", "paper_50m", "longterm_review_capture"):
            try:
                now = clock().astimezone(base.KST)
                window = self._evening_window(now)
                if window is None:
                    return
                if not self._evening_event_due(event, now, *window):
                    continue
                with self._evening_pipeline_slot() as handle:
                    now = clock().astimezone(base.KST)
                    window = self._evening_window(now)
                    if handle is None or window is None:
                        return
                    session, deadline = window
                    if not self._evening_event_due(event, now, session, deadline):
                        continue
                    if self._evening_publication_pending(now, session):
                        return
                    if event in {"preclose_outcome", "paper_50m"}:
                        if not self._retry_due(event, now):
                            continue
                        self._write_status(self._status_payload(now))
                        result = self._run_evening_evaluation(event, now=now, session=session,
                            deadline=deadline, handle=handle)
                        self.runtime_status[f"last_{event}"] = {**result,
                            "at": now.isoformat(timespec="seconds"), "session_date": session.date().isoformat()}
                    else:
                        # Live PIT captures must keep their real observation
                        # clock; never fabricate yesterday's journal at midnight.
                        self._longterm_review_capture_tick(now)
            except Exception as exc:
                self.runtime_status[f"last_{event}"] = {"ok": False, "status": "failed",
                    "at": clock().isoformat(timespec="seconds"), "reason": f"{type(exc).__name__}: {str(exc)[:300]}"}
        self._write_status(self._status_payload(clock()))

    def _status_payload(self, current: datetime) -> dict[str, Any]:
        return {
            **self.runtime_status,
            "now": current.isoformat(timespec="seconds"),
            "last_autotrade": self.delegate.runtime_status.get("last_autotrade"),
            "last_account_refresh": self.delegate.runtime_status.get(
                "last_account_refresh"
            ),
            "last_preclose": self.delegate.runtime_status.get("last_preclose"),
            "premarket_buy_gate": self._premarket_buy_gate_status(current),
            "pause_path": str(self.delegate.pause_path),
            "autotrade_enabled": base._truthy(os.environ.get("KIWOM_LINUX_AUTOTRADE_ENABLED")),
            "live_confirmation_enabled": base._truthy(
                os.environ.get("KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE")
            ),
            "longterm_scheduler_enabled": base._truthy(
                os.environ.get("KIWOM_LONGTERM_SCHEDULER_ENABLED", "1")
            ),
            "longterm_live_execution_enabled": base._truthy(
                os.environ.get("KIWOM_LONGTERM_LIVE_EXECUTION_ENABLED")
            ),
            "longterm_live_confirmation_enabled": base._truthy(
                os.environ.get("KIWOM_LONGTERM_CONFIRM_LIVE")
            ),
            "next_events": {
                "weekly_parameter_search": _next_weekly_clock(
                    current,
                    6,
                    self.args.weekly_parameter_search_at,
                ).isoformat(timespec="seconds"),
                "weekly_internal_canary": _next_weekly_clock(
                    current,
                    6,
                    self.args.internal_canary_at,
                ).isoformat(timespec="seconds"),
                "research_journal_premarket": base._next_kst_clock(
                    current,
                    self.args.research_journal_premarket_at,
                ).isoformat(timespec="seconds"),
                "premarket_weights": base._next_kst_clock(current, self.args.premarket_weights_at).isoformat(timespec="seconds"),
                "longterm_open": base._next_kst_clock(current, self.args.longterm_open_at).isoformat(timespec="seconds"),
                "preclose_prepare": base._next_kst_clock(current, self.args.preclose_prepare_at).isoformat(timespec="seconds"),
                "preclose_rerank": base._next_kst_clock(current, self.args.preclose_rerank_at).isoformat(timespec="seconds"),
                "longterm_close": base._next_kst_clock(current, self.args.longterm_close_at).isoformat(timespec="seconds"),
                "research_journal_close": base._next_kst_clock(
                    current,
                    self.args.research_journal_close_at,
                ).isoformat(timespec="seconds"),
                "preclose_outcome": base._next_kst_clock(current, self.args.preclose_outcome_at).isoformat(timespec="seconds"),
                "execution_cost_learning": base._next_kst_clock(
                    current,
                    self.args.execution_cost_learning_at,
                ).isoformat(timespec="seconds"),
            },
        }

    RESTART_RECONNECT_COOLDOWN_MINUTES = 15.0

    def _restart_account_reconnect_tick(self, now: datetime) -> None:
        """Reopen the read-only broker session after a trading-api restart.

        Outside the premarket/execution window nothing else calls account
        prepare, so a host reboot or container restart left the gateway
        disconnected (and this scheduler unhealthy) until the next weekday
        08:20. Reconnect an idle engine with the existing read-only prepare.
        This never starts the engine or submits an order.
        """
        if not base._truthy(os.environ.get("KIWOM_LINUX_AUTOTRADE_ENABLED")):
            return
        minute = _minutes_now(now)
        if now.weekday() < 5 and (
            _clock_minutes(self.args.premarket_weights_at)
            <= minute
            < _clock_minutes(self.args.autotrade_start_window_end)
        ):
            return  # The premarket/execution path owns account preparation.
        if self.delegate.pause_path.exists():
            return  # Deployment or operator pause owns the private runtime.
        previous = self.runtime_status.get("last_restart_account_reconnect")
        if isinstance(previous, dict):
            age = base._age_minutes(previous.get("at"), now=now)
            if age is not None and age < self.RESTART_RECONNECT_COOLDOWN_MINUTES:
                return
        try:
            gateway = base._response_data(base._http_json(
                "GET", self.delegate._trading_api_url("api/gateway/status"), timeout_seconds=15,
            ))
            control = base._response_data(base._http_json(
                "GET", self.delegate._trading_api_url("api/autotrade/control-state"), timeout_seconds=15,
            ))
        except Exception:
            return  # API not up yet; retry on the next poll without a cooldown.
        if gateway.get("connected") is True or control.get("is_engine_active") is not False:
            return
        at = now.isoformat(timespec="seconds")
        try:
            prepared = base._response_data(base._http_json(
                "POST", self.delegate._trading_api_url("api/account/prepare"),
                payload={}, timeout_seconds=180,
            ))
            ready = base._account_prepare_ready(prepared)
            self.runtime_status["last_restart_account_reconnect"] = {
                "action": "reconnected" if ready else "incomplete",
                "at": at,
                "ok": bool(ready),
                "reason": None if ready else str(
                    prepared.get("last_error") or prepared.get("next_step") or "prepare returned incomplete readiness"
                )[:300],
            }
        except Exception as exc:
            self.runtime_status["last_restart_account_reconnect"] = {
                "action": "failed", "at": at, "ok": False, "reason": str(exc)[:300],
            }

    def run_once(self, now: datetime | None = None) -> dict[str, Any]:
        current = (now or self.now()).astimezone(base.KST)
        # Explicit clocks remain useful for replay/tests, but elapsed work must
        # still advance admission. Do not replace the journal's observation clock.
        began = time.monotonic()
        clock = self.now if now is None else lambda: current + timedelta(seconds=time.monotonic() - began)
        self._write_status(self._status_payload(current))
        self._weekly_parameter_cache_tick(current)
        self._weekly_parameter_catchup_tick(current)
        self._weekly_internal_canary_tick(current)
        self._restart_account_reconnect_tick(current)
        autotrade_ticked = False
        if current.weekday() < 5:
            if (
                _clock_minutes(self.args.research_journal_premarket_at)
                <= _minutes_now(current)
                < _clock_minutes(self.args.premarket_weights_at)
            ):
                self._research_journal_tick(phase="premarket", now=current)
            current_minute = _minutes_now(current)
            if _clock_minutes(self.args.autotrade_start_at) <= current_minute:
                # Seal today's exact profile on disk before the engine observes
                # it, but always give protective monitoring/SELL scheduling
                # priority over the potentially blocking apply HTTP request.
                # BUY authority remains owned by WebShell's consumer fingerprint
                # contract and the existing 09:15 risk window.
                try:
                    self._prepare_safe_same_session_catchup_profile(current)
                except Exception as exc:
                    self.runtime_status["last_premarket_weights"] = {
                        "ok": False,
                        "at": current.isoformat(timespec="seconds"),
                        "status": "failed",
                        "reason": str(exc)[:500],
                    }
                self.delegate._autotrade_tick(current)
                autotrade_ticked = True
                # Publish the completed observation before profile application
                # or another scheduled event can block this loop. Heartbeats
                # alone must not leave deployment reading the prior pause.
                self._write_status(self._status_payload(current))
            self._premarket_weights_tick(current)
            self._longterm_morning_catchup_tick(current)
            self._longterm_open_tick(current)
            if (
                _clock_minutes(self.args.preclose_prepare_at)
                <= _minutes_now(current)
                < _clock_minutes(self.args.preclose_rerank_at)
            ):
                self.delegate._run_preclose_event("prepare", current)
            if (
                _clock_minutes(self.args.preclose_rerank_at)
                <= _minutes_now(current)
                < _clock_minutes(self.args.preclose_submit_deadline)
            ):
                self.delegate._run_preclose_event("rerank", current)
            self._longterm_close_tick(clock())
            journal_now = clock()
            if (
                _clock_minutes(self.args.research_journal_close_at)
                <= _minutes_now(journal_now)
                < _clock_minutes(self.args.research_journal_close_window_end)
            ):
                self._research_journal_tick(phase="close", now=journal_now)
            self._execution_cost_learning_tick(current)
        if not autotrade_ticked:
            self.delegate._autotrade_tick(current)
        self._evening_research_tick(clock)
        payload = self._status_payload(current)
        return self._write_status(payload)

    def run_forever(self) -> int:
        self.args.status_path.parent.mkdir(parents=True, exist_ok=True)
        stop_event = threading.Event()
        heartbeat_thread = threading.Thread(
            target=self._heartbeat_loop,
            args=(stop_event,),
            name="linux-trading-scheduler-heartbeat",
            daemon=True,
        )
        heartbeat_thread.start()
        try:
            while True:
                payload = self.run_once()
                print(json.dumps({"now": payload["now"], "next_events": payload["next_events"]}, ensure_ascii=False), flush=True)
                time.sleep(max(10, int(self.args.poll_seconds)))
        finally:
            stop_event.set()
            heartbeat_thread.join(timeout=2)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--trading-api-base", default=os.environ.get("KIWOM_LINUX_AUTOTRADE_API_BASE", "http://trading-api:8200"))
    parser.add_argument("--status-path", type=Path, default=DEFAULT_STATUS_PATH)
    parser.add_argument(
        "--parameter-harness-input",
        type=Path,
        default=(
            Path(os.environ["KIWOM_TRADING_PARAMETER_HARNESS_INPUT"])
            if os.environ.get("KIWOM_TRADING_PARAMETER_HARNESS_INPUT")
            else None
        ),
    )
    parser.add_argument(
        "--shortterm-simulation-base",
        type=Path,
        default=(
            Path(os.environ["KIWOM_SHORTTERM_SIMULATION_BASE"])
            if os.environ.get("KIWOM_SHORTTERM_SIMULATION_BASE")
            else None
        ),
    )
    parser.add_argument(
        "--parameter-harness-report",
        type=Path,
        default=(
            Path(os.environ["KIWOM_TRADING_PARAMETER_HARNESS_REPORT"])
            if os.environ.get("KIWOM_TRADING_PARAMETER_HARNESS_REPORT")
            else None
        ),
    )
    parser.add_argument(
        "--parameter-promotion-artifact",
        type=Path,
        default=(
            Path(os.environ["KIWOM_TRADING_PARAMETER_PROMOTION_ARTIFACT"])
            if os.environ.get("KIWOM_TRADING_PARAMETER_PROMOTION_ARTIFACT")
            else None
        ),
    )
    parser.add_argument(
        "--active-parameter-profile",
        type=Path,
        default=(
            Path(os.environ["KIWOM_ACTIVE_TRADING_PARAMETER_PROFILE"])
            if os.environ.get("KIWOM_ACTIVE_TRADING_PARAMETER_PROFILE")
            else None
        ),
    )
    parser.add_argument(
        "--research-journal-root",
        type=Path,
        default=(
            Path(os.environ["KIWOM_STRATEGY_RESEARCH_JOURNAL_ROOT"])
            if os.environ.get("KIWOM_STRATEGY_RESEARCH_JOURNAL_ROOT")
            else None
        ),
    )
    parser.add_argument(
        "--internal-canary-root",
        type=Path,
        default=(
            Path(os.environ["KIWOM_INTERNAL_PARAMETER_CANARY_ROOT"])
            if os.environ.get("KIWOM_INTERNAL_PARAMETER_CANARY_ROOT")
            else None
        ),
    )
    parser.add_argument(
        "--research-journal-premarket-at",
        default=os.environ.get("KIWOM_RESEARCH_JOURNAL_PREMARKET_AT", "08:10"),
    )
    parser.add_argument(
        "--research-journal-close-at",
        default=os.environ.get("KIWOM_RESEARCH_JOURNAL_CLOSE_AT", "18:10"),
    )
    parser.add_argument(
        "--research-journal-close-window-end",
        default=os.environ.get("KIWOM_RESEARCH_JOURNAL_CLOSE_WINDOW_END", "23:00"),
    )
    parser.add_argument("--premarket-weights-at", default=os.environ.get("KIWOM_LINUX_PREMARKET_WEIGHTS_AT", "08:20"))
    parser.add_argument("--weekly-parameter-search-at", default=os.environ.get("KIWOM_WEEKLY_PARAMETER_SEARCH_AT", "07:00"))
    parser.add_argument("--weekly-parameter-search-window-end", default=os.environ.get("KIWOM_WEEKLY_PARAMETER_SEARCH_WINDOW_END", "12:00"))
    parser.add_argument("--internal-canary-at", default=os.environ.get("KIWOM_INTERNAL_PARAMETER_CANARY_AT", "21:00"))
    parser.add_argument("--internal-canary-window-end", default=os.environ.get("KIWOM_INTERNAL_PARAMETER_CANARY_WINDOW_END", "23:30"))
    parser.add_argument("--internal-canary-timeout-seconds", type=float, default=float(os.environ.get("KIWOM_INTERNAL_PARAMETER_CANARY_TIMEOUT_SECONDS", "7200")))
    parser.add_argument("--internal-canary-min-available-mib", type=float, default=float(os.environ.get("KIWOM_INTERNAL_PARAMETER_CANARY_MIN_AVAILABLE_MIB", "512")))
    parser.add_argument("--internal-canary-max-rss-mib", type=float, default=float(os.environ.get("KIWOM_INTERNAL_PARAMETER_CANARY_MAX_RSS_MIB", "700")))
    parser.add_argument("--autotrade-start-at", default=os.environ.get("KIWOM_LINUX_AUTOTRADE_START_AT", "08:40"))
    parser.add_argument("--autotrade-start-window-end", default=os.environ.get("KIWOM_LINUX_AUTOTRADE_START_WINDOW_END", "15:45"))
    parser.add_argument("--longterm-open-at", default=os.environ.get("KIWOM_LONGTERM_OPEN_AT", "09:01"))
    parser.add_argument("--longterm-open-window-end", default=os.environ.get("KIWOM_LONGTERM_OPEN_WINDOW_END", "09:10"))
    parser.add_argument("--longterm-catchup-at", default=os.environ.get("KIWOM_LONGTERM_CATCHUP_AT", "07:30"))
    parser.add_argument("--preclose-prepare-at", default=os.environ.get("KIWOM_LINUX_PRECLOSE_PREPARE_AT", "13:50"))
    parser.add_argument("--preclose-rerank-at", default=os.environ.get("KIWOM_LINUX_PRECLOSE_RERANK_AT", "14:40"))
    parser.add_argument("--preclose-submit-deadline", default=os.environ.get("KIWOM_LINUX_PRECLOSE_SUBMIT_DEADLINE", "15:15"))
    parser.add_argument("--longterm-close-at", default=os.environ.get("KIWOM_LONGTERM_CLOSE_AT", "18:05"))
    parser.add_argument("--longterm-close-window-end", default=os.environ.get("KIWOM_LONGTERM_CLOSE_WINDOW_END", "23:00"))
    parser.add_argument("--preclose-outcome-at", default=os.environ.get("KIWOM_PRECLOSE_OUTCOME_AT", "20:30"))
    parser.add_argument("--preclose-outcome-window-end", default=os.environ.get("KIWOM_PRECLOSE_OUTCOME_WINDOW_END", "23:30"))
    parser.add_argument("--paper-50m-at", default=os.environ.get("KIWOM_PAPER_50M_AT", "20:50"))
    parser.add_argument("--paper-50m-window-end", default=os.environ.get("KIWOM_PAPER_50M_WINDOW_END", "23:30"))
    parser.add_argument("--execution-cost-learning-at", default=os.environ.get("KIWOM_EXECUTION_COST_LEARNING_AT", "20:45"))
    parser.add_argument("--retry-seconds", type=int, default=int(os.environ.get("KIWOM_LINUX_TRADING_RETRY_SECONDS", "120")))
    parser.add_argument("--weights-timeout-seconds", type=float, default=float(os.environ.get("KIWOM_LINUX_PREMARKET_WEIGHTS_TIMEOUT_SECONDS", "2400")))
    parser.add_argument("--longterm-open-timeout-seconds", type=float, default=float(os.environ.get("KIWOM_LONGTERM_OPEN_TIMEOUT_SECONDS", "300")))
    parser.add_argument("--longterm-close-timeout-seconds", type=float, default=float(os.environ.get("KIWOM_LONGTERM_CLOSE_TIMEOUT_SECONDS", "1800")))
    parser.add_argument("--poll-seconds", type=int, default=int(os.environ.get("KIWOM_LINUX_TRADING_POLL_SECONDS", "30")))
    parser.add_argument("--once", action="store_true")
    parser.add_argument(
        "--prepare-weekly-parameter-cache",
        action="store_true",
        help=(
            "run the expensive weekly parameter search and exit without "
            "calling trading APIs or starting the scheduler"
        ),
    )
    parser.add_argument(
        "--build-weekly-parameter-input",
        action="store_true",
        help=(
            "build the weekly parameter input and exit without calling "
            "trading APIs or starting the scheduler"
        ),
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    for clock in (
        args.weekly_parameter_search_at,
        args.weekly_parameter_search_window_end,
        args.internal_canary_at,
        args.internal_canary_window_end,
        args.research_journal_premarket_at,
        args.premarket_weights_at,
        args.autotrade_start_at,
        args.autotrade_start_window_end,
        args.longterm_catchup_at,
        args.longterm_open_at,
        args.longterm_open_window_end,
        args.preclose_prepare_at,
        args.preclose_rerank_at,
        args.preclose_submit_deadline,
        args.longterm_close_at,
        args.research_journal_close_at,
        args.research_journal_close_window_end,
        args.longterm_close_window_end,
        args.preclose_outcome_at,
        args.paper_50m_at,
        args.paper_50m_window_end,
        args.preclose_outcome_window_end,
        args.execution_cost_learning_at,
    ):
        base._parse_clock(clock)
    if args.retry_seconds <= 0 or args.poll_seconds <= 0:
        raise SystemExit("scheduler retry and poll settings must be positive")
    if (
        args.internal_canary_timeout_seconds <= 0
        or args.internal_canary_min_available_mib <= 0
        or args.internal_canary_max_rss_mib <= 0
    ):
        raise SystemExit("internal canary resource settings must be positive")
    if _clock_minutes(args.internal_canary_at) >= _clock_minutes(args.internal_canary_window_end):
        raise SystemExit("internal canary window is invalid")
    if _clock_minutes(args.research_journal_premarket_at) >= _clock_minutes(
        args.premarket_weights_at
    ):
        raise SystemExit("research journal premarket capture must run before premarket weights")
    if _clock_minutes(args.research_journal_close_at) >= _clock_minutes(
        args.research_journal_close_window_end
    ):
        raise SystemExit("research journal close capture window is invalid")
    scheduler = LinuxTradingScheduler(args)
    if args.build_weekly_parameter_input:
        built_input = build_and_write_trading_parameter_harness_input(
            output_path=scheduler.harness_input_path,
            shortterm_base_path=scheduler.shortterm_base_path,
            longterm_review_log_path=scheduler.root
            / "cache"
            / "longterm_review_log.json",
            daily_cache_dir=scheduler.root / "cache" / "daily",
            orders_path=scheduler.root / "cache" / "orders.json",
            positions_path=scheduler.root / "cache" / "positions.json",
            embed_shortterm_observations=False,
        )
        result = {
            "ok": isinstance(built_input, dict),
            "status": "built" if isinstance(built_input, dict) else "failed",
            "orders_authorized": False,
        }
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result["ok"] else 2
    if args.prepare_weekly_parameter_cache:
        result = scheduler.prepare_weekly_parameter_cache(force=False)
        print(
            json.dumps(
                result,
                ensure_ascii=False,
            )
        )
        return 0 if result.get("ok") is True else 2
    if args.once:
        print(json.dumps(scheduler.run_once(), ensure_ascii=False, indent=2))
        return 0
    return scheduler.run_forever()


if __name__ == "__main__":
    raise SystemExit(main())
