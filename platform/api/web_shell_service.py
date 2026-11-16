from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import math
import os
import re
from collections import deque
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
from copy import deepcopy
from dataclasses import asdict, replace
from domains.execution.kiwoom_rest_execution_adapter import KiwoomRestOrderIntent
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

from common.debug_utils import append_jsonl_debug
from domains.analysis_gateway.view_models_domain import AutoTradeCandidateView
from domains.anomaly.scoring_policy import (
    ANOMALY_RISK_SCORING_VERSION,
    compute_anomaly_risk_penalty,
    compute_anomaly_risk_score,
    load_anomaly_risk_by_code,
    normalize_anomaly_risk_weights,
)
from domains.execution.account_service_application import AccountService, AccountSnapshot
from domains.execution.order_logic_domain import compute_stop_width_pct
from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.execution.broker_client_infra import (
    BrokerClient,
    broker_payload_identity_conflicts,
    broker_payload_order_no,
    exact_live_order_identity,
)
from domains.execution.execution_service_application import ExecutionService
from domains.execution.strategy_instance_ledger import CHART, LEGACY, _identity as _strategy_order_key, order_owner
from domains.execution.strategy_registry import resolve_instances
from domains.execution.preclose_rerank_contract import (
    DEFAULT_MAX_SELECTED,
    DEFAULT_QUOTE_BATCH_SIZE,
    build_preclose_rerank_decision,
    save_preclose_rerank_decision,
)
from domains.execution.kiwoom_session_port import KiwoomSessionPort, ensure_kiwoom_session_port
from domains.execution.order_store_infra import OrderStore, summarize_operational_orders
from domains.longterm.execution_policy_domain import (
    SHORTTERM_STRATEGY_SCOPE,
    is_shortterm_owned,
    normalize_strategy_scope,
)
from domains.position.position_service_application import PositionService
from domains.recommendation.query_service_application import (
    get_snapshot_meta,
    get_top_recommendations,
    snapshot_metadata,
)
from domains.recommendation.recommendation_service_application import RecommendationService
from domains.recommendation import chart_live_strategy
from domains.recommendation.scoring_logic_domain import (
    compute_quality_score,
    compute_total_score,
)
from domains.recommendation.strategy_runtime_version import next_runtime_generation, runtime_metadata, strategy_code_version
from domains.universe.tradable_core import load_tradable_core_codes, tradable_core_count
from domains.risk.risk_service_application import FUNDED_MAX_OPEN_POSITIONS, RiskService
from domains.risk.daily_buy_budget_policy import daily_buy_budget_usage_today
from domains.risk.premarket_parameter_policy import (
    build_premarket_parameter_policy,
    derive_market_strength,
)
from domains.rs.daily_lead_lag_score import DAILY_LEAD_LAG_SCORE_VERSION
from domains.rs.rs_service_application import RSService
from domains.scan.market_data_collector_infra import MarketDataCollector
from domains.scan.scan_service_application import ScanService
from domains.strategy_parameters.runtime_profile import (
    lane_profile,
    validate_runtime_profile,
)
from domains.strategy_parameters.deployment_profile import (
    build_deployment_runtime_profile,
    current_source_commit,
    load_deployment_score_profile,
    load_current_runtime_profile,
)
from domains.strategy_parameters.profile_search import build_default_shortterm_profile
from domains.watchlist.watchlist_store_infra import WatchlistStore
from kiwoom_client import KiwoomClient
from shared.config.presets import FILTER_PRESETS, WEIGHT_PRESETS
from shared.api_privacy import (
    mask_account_number as _mask_account_number,
    mask_order_account_numbers as _mask_order_account_numbers,
)
from shared.models import RecommendationWeights, RSComputedData, RSItem
from storage.snapshot_store import DEFAULT_SNAPSHOT_PATH, SCORING_VERSION, load_snapshot_json, merge_snapshots

_KST = timezone(timedelta(hours=9))
_RUNTIME_PARTIAL_SNAPSHOT_PATH = DEFAULT_SNAPSHOT_PATH.with_name("latest_scan_partial.json")
_DEFAULT_PAPER_CASH = 50_000_000.0
_SNAPSHOT_REFRESH_MINUTES = 15
_LIVE_SYNC_MIN_INTERVAL_SEC = 120.0
_ACCOUNT_OVERVIEW_REFRESH_MIN_INTERVAL_SEC = 180.0
_RUNNING_ENGINE_LOOP_INTERVAL_IDLE_SEC = 120.0
_PAUSED_ENGINE_LOOP_INTERVAL_SEC = 180.0
_PAUSED_ENGINE_LOOP_INTERVAL_WITH_EXPOSURE_SEC = 60.0
_ACCOUNT_REFRESH_WAIT_TIMEOUT_SEC = 6.0
_ACCOUNT_BUNDLE_TIMEOUT_SEC = 70.0
_ACCOUNT_AUTH_CACHE_TTL_SEC = 15.0
_AUTOTRADE_SUMMARY_CACHE_TTL_SEC = 10.0
_AUTOTRADE_SUMMARY_CACHE_ACTIVE_TTL_SEC = 2.0
_ACTIVE_CYCLE_STALL_THRESHOLD_SEC = 180.0
# Keep the live CTX watch universe compact because Gateway quotes are still fetched per symbol.
_LIVE_WATCH_SET_LIMIT = 48
_CONTEXT_WATCH_SET_LIMIT = _LIVE_WATCH_SET_LIMIT
_CONTEXT_WATCH_GROUP_SAMPLE = 2
_CONTEXT_MARKET_PROXY_CODES = ("069500", "229200")
_CONTEXT_LIVE_HISTORY_WINDOW_SEC = 900
_CONTEXT_LIVE_SIGNAL_WINDOW_SEC = 180
_CONTEXT_LIVE_MIN_BASELINE_SEC = 60
_CONTEXT_LIVE_MIN_GROUP_LIVE_COUNT = 2
_CONTEXT_OPTIONAL_LIVE_COVERAGE_MIN_PCT = 95.0
_GROUP_SURGE_SCORE_THRESHOLD = 65.0
_GROUP_BREAKDOWN_SCORE_THRESHOLD = 65.0
_REAL_SCAN_MAX_AGE_MINUTES = 30.0
_PRECLOSE_SCAN_REFRESH_MAX_AGE_MINUTES = 15.0
_PRECLOSE_INTRADAY_PRICE_LIMIT = 48
_PRECLOSE_QUOTE_ERROR_CODE_LIMIT = 24
_START_SCAN_REFRESH_COOLDOWN_SEC = 600.0
_START_SCAN_REFRESH_TIMEOUT_SEC = 900.0
_PUBLIC_WEB_REFRESH_COOLDOWN_SEC = 300.0
_CAPITAL_DEPLOYMENT_PROFILE_DEFAULT = "seed_15m_fast"
_MINIMUM_ORDER_NOTIONAL_DEFAULT_KRW = 300_000.0
_STRATEGY_PLANNING_CAPITAL_DEFAULT_KRW = 50_000_000.0
_STRATEGY_REMAINING_CAPITAL_STOP_DEFAULT_KRW = 500_000.0
_STRATEGY_PLANNING_CAPITAL_ENV = "KIWOM_STRATEGY_PLANNING_CAPITAL_KRW"
_STRATEGY_REMAINING_CAPITAL_STOP_ENV = (
    "KIWOM_STRATEGY_REMAINING_CAPITAL_STOP_KRW"
)
_FAST_SEED_CAPITAL_PROFILES = frozenset(
    {"small_seed_10m", "seed_15m", "seed_30m", "seed_50m"}
)
_SIMULATION_SERVER_MESSAGE = (
    "Kiwoom is connected to the simulation server. Close the current Kiwoom/OpenAPI "
    "session and log in to the live server before real trading."
)
_WORKSPACE_ROOT = Path(__file__).resolve().parents[2]
_UNIVERSE_CACHE_PATH = _WORKSPACE_ROOT / "cache" / "universe_today.json"
_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH = (
    _WORKSPACE_ROOT / "cache" / "active_trading_parameter_profile.json"
)
_DEPLOYMENT_SCORE_PROFILE_PATH = (
    _WORKSPACE_ROOT / "cache" / "candidate_score_deployment_profile.json"
)

_PUBLIC_WEB_MANIFEST_PATH = _WORKSPACE_ROOT / "public-web" / "public" / "data" / "manifest.json"
_PRECLOSE_SNAPSHOT_PATH = DEFAULT_SNAPSHOT_PATH.with_name(f"{DEFAULT_SNAPSHOT_PATH.stem}_preclose{DEFAULT_SNAPSHOT_PATH.suffix}")
_AUTO_PREPARE_PAUSE_PATH = _WORKSPACE_ROOT / "tmp" / "auto_prepare.paused"
_ACCOUNT_BUNDLE_HELPER = Path(__file__).resolve().with_name("account_bundle_cli.py")
_ACTIVE_ENGINE_STATES = {
    "INIT_DATA_LOADING",
    "ACCOUNT_SYNCING",
    "BUILDING_SNAPSHOT",
    "PRICE_WARMUP",
    "READY",
    "RUNNING",
    "PAUSED",
}
_IN_PROGRESS_ENGINE_STATES = {
    "INIT_DATA_LOADING",
    "ACCOUNT_SYNCING",
    "BUILDING_SNAPSHOT",
    "PRICE_WARMUP",
    "READY",
}
_WATCH_LEVEL_RANK = {"FAST": 0, "MEDIUM": 1, "WATCH_EXIT": 2, "WATCH_TIGHT": 3, "SLOW": 4, "NONE": 5}
_ACCOUNT_FINANCIAL_KEYS = (
    "account_no",
    "deposit",
    "orderable_cash",
    "withdrawable_cash",
    "d2_estimated_cash",
    "total_eval_amount",
    "total_buy_amount",
    "total_pnl_amount",
    "total_return_pct",
)
_ACCOUNT_FINANCIAL_REQUIRED_KEYS = (
    "deposit",
    "orderable_cash",
    "withdrawable_cash",
    "d2_estimated_cash",
    "total_eval_amount",
    "total_buy_amount",
    "total_pnl_amount",
)
_AUTO_MANAGED_POSITION_ACTIONS = {
    "BUY",
    "RULE_ENGINE_BUY",
    "TARGET_1",
    "TARGET_2",
    "STOP_LOSS",
    "TRAILING_STOP",
    "BREAK_EVEN_STOP",
}


def _sell_action_blocks_new_buys(action: dict[str, Any]) -> bool:
    label = str(action.get("action") or "").strip().upper()
    reason = str(action.get("reason") or "").strip().lower()
    if bool(action.get("fill_pending")):
        return True
    if label in {
        "SELL_ALL",
        "SELL_PART",
        "SELL_REPRICE_CANCEL_SUBMITTED",
        "SELL_BLOCKED_ACTIVE_INTENT",
    }:
        return True
    return reason == "active_gateway_intent_pending"
_ACTIVE_GATEWAY_INTENT_BLOCK_TEXT = "active gateway order intent already exists"
_NON_COUNTING_RUNTIME_ORDER_STATUSES = {
    "BLOCKED",
    "IDEMPOTENCY_KEY_CONFLICT",
    "LIVE_SUBMIT_BLOCKED",
    "NOT_IMPLEMENTED",
    "ORDER_NOT_AUTHORIZED",
    "ORDER_REQUEST_TIMEOUT_NOT_SUBMITTED",
    "PREVIEW_BLOCKED",
    "PREVIEW_OK",
    "REJECTED",
    "RISK_BLOCKED",
}


def _env_flag_enabled(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return bool(default)
    return str(raw).strip().lower() in {"1", "true", "yes", "y", "on"}


def _looks_like_full_account_no(value: Any) -> bool:
    text = str(value or "").strip()
    return len(text) >= 8 and text.isdigit()


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return float(default)
    try:
        return float(str(raw).strip())
    except (TypeError, ValueError):
        return float(default)


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return int(default)
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return int(default)


def _infer_server_mode_from_backend_status(backend_status: dict[str, Any], *, connected: bool) -> str:
    server_mode = str(backend_status.get("server_mode") or "").strip()
    if server_mode:
        return server_mode
    backend_name = str(backend_status.get("backend") or "").strip().lower()
    if connected and backend_name == "real":
        return "real"
    return "unknown"


def _now_iso() -> str:
    return datetime.now(_KST).isoformat(timespec="seconds")


def _auto_prepare_pause_path() -> Path:
    configured_path = str(os.getenv("KIWOM_AUTOSTART_PAUSE_PATH") or "").strip()
    return Path(configured_path) if configured_path else _AUTO_PREPARE_PAUSE_PATH


def _auto_prepare_paused() -> bool:
    return _auto_prepare_pause_path().exists()


def _is_auto_prepare_pause_error(value: Any) -> bool:
    text = str(value or "")
    return "auto-prepare is paused" in text or "자동 로그인/계좌 준비가 일시정지" in text


def _now_kst() -> datetime:
    return datetime.now(_KST)


def _financial_snapshot_ready(payload: dict[str, Any] | None) -> bool:
    if not isinstance(payload, dict):
        return False
    return all(payload.get(key) is not None for key in _ACCOUNT_FINANCIAL_REQUIRED_KEYS)


def _missing_financial_fields(payload: dict[str, Any] | None) -> list[str]:
    if not isinstance(payload, dict):
        return list(_ACCOUNT_FINANCIAL_REQUIRED_KEYS)
    return [key for key in _ACCOUNT_FINANCIAL_REQUIRED_KEYS if payload.get(key) is None]


def _safe_number(value: Any, digits: int = 4) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return round(number, digits)


def _default_candidate_score_weights() -> dict[str, float]:
    return {
        "lead_lag": 45.0,
        "chart_type": 10.0,
        "trend_structure": 30.0,
        "quality": 15.0,
    }


def _default_anomaly_risk_weights() -> dict[str, float]:
    return normalize_anomaly_risk_weights(None)


def _anomaly_risk_weights_from_state(state: dict[str, Any] | None) -> dict[str, float]:
    try:
        return normalize_anomaly_risk_weights(
            (state or {}).get("anomaly_risk_weights")
        )
    except ValueError:
        return _default_anomaly_risk_weights()


def _live_anomaly_risk_weights(
    runtime_profile: dict[str, Any],
    requested: dict[str, Any] | None,
) -> dict[str, float]:
    """Apply the sealed live cap while leaving research/simulation inputs intact."""

    normalized = normalize_anomaly_risk_weights(requested)
    safety = (
        runtime_profile.get("safety")
        if isinstance(runtime_profile.get("safety"), dict)
        else {}
    )
    try:
        live_cap = float(safety.get("anomaly_live_max_penalty", 0.0))
    except (TypeError, ValueError):
        live_cap = 0.0
    if not math.isfinite(live_cap):
        live_cap = 0.0
    return {"max_penalty": min(normalized["max_penalty"], max(0.0, live_cap))}


def _normalize_candidate_score_weights(value: Any | None) -> dict[str, float]:
    if value is None:
        return _default_candidate_score_weights()
    if isinstance(value, RecommendationWeights):
        raw = {
            "lead_lag": value.lead_lag,
            "chart_type": value.chart_type,
            "trend_structure": value.trend_structure,
            "quality": value.quality,
        }
    elif isinstance(value, dict):
        if all(key in value for key in ("lead_lag", "chart_type", "trend_structure", "quality")):
            raw = {key: value.get(key) for key in ("lead_lag", "chart_type", "trend_structure", "quality")}
        elif all(key in value for key in ("rs", "quality")) and ("pattern" in value or "chart" in value):
            raw = {
                "lead_lag": value.get("rs"),
                "chart_type": 0.0,
                "trend_structure": value.get("pattern", value.get("chart")),
                "quality": value.get("quality"),
            }
        else:
            raise ValueError("score_weights must use the four-factor score keys.")
    else:
        raise ValueError("score_weights must be an object with four-factor score keys.")

    normalized: dict[str, float] = {}
    for key in ("lead_lag", "chart_type", "trend_structure", "quality"):
        try:
            parsed = float(raw.get(key))
        except (TypeError, ValueError):
            raise ValueError(f"score_weights.{key} must be a number.")
        if parsed < 0.0 or parsed > 100.0:
            raise ValueError(f"score_weights.{key} must be between 0 and 100.")
        normalized[key] = round(parsed, 4)

    total = sum(normalized.values())
    if abs(total - 100.0) > 0.001:
        raise ValueError("score_weights must sum to 100.")
    return normalized


def _candidate_weight_state_is_live_eligible(state: Any | None) -> bool:
    if not isinstance(state, dict):
        return False
    source = str(state.get("candidate_score_source") or "").strip()
    if not source.startswith("runtime_profile:"):
        return False
    if not _same_kst_trading_date(state.get("candidate_score_weights_applied_at"), now=_now_kst()):
        return False
    profile = state.get("active_runtime_parameter_profile")
    if not isinstance(profile, dict):
        return False
    try:
        validated = validate_runtime_profile(
            profile,
            expected_session_date=_now_kst().date(),
        )
        shortterm = lane_profile(validated, "shortterm")
        stored = _normalize_candidate_score_weights(state.get("candidate_score_weights"))
        selected = _normalize_candidate_score_weights(
            shortterm.get("outer_weights")
        )
    except (TypeError, ValueError):
        return False
    return bool(
        stored == selected
        and str(state.get("runtime_parameter_profile_fingerprint") or "")
        == str(validated.get("profile_fingerprint") or "")
    )

def _candidate_weight_state_is_ready_for_current_session(state: Any | None) -> bool:
    if not isinstance(state, dict):
        return False
    if not _same_kst_trading_date(state.get("candidate_score_weights_applied_at"), now=_now_kst()):
        return False
    if not _candidate_weight_state_is_live_eligible(state):
        return False

    return True



def _candidate_score_weights_from_state(state: dict[str, Any] | None) -> dict[str, float]:
    if not isinstance(state, dict):
        return _default_candidate_score_weights()
    source = str(state.get("candidate_score_source") or "").strip()
    if not source or source.startswith("fixed_safety"):
        return _default_candidate_score_weights()
    if not _candidate_weight_state_is_live_eligible(state):
        return _default_candidate_score_weights()
    try:
        return _normalize_candidate_score_weights(state.get("candidate_score_weights"))
    except ValueError:
        return _default_candidate_score_weights()


def _candidate_score_weights_model(weights: dict[str, float]) -> RecommendationWeights:
    safe = _normalize_candidate_score_weights(weights)
    return RecommendationWeights(**safe)


def _load_current_runtime_parameter_profile(
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    return load_current_runtime_profile(
        now=now or _now_kst(),
        sealed_profile_path=_DEPLOYMENT_SCORE_PROFILE_PATH,
        active_profile_path=_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH,
    )


def _current_session_sealed_runtime_profile_fingerprint(
    *,
    now: datetime | None = None,
) -> str | None:
    """Return only a valid current-session fingerprint from the sealed file.

    Unlike ``load_runtime_profile``, this deliberately has no checked-in
    fallback.  A missing, unreadable, invalid, or stale seal cannot authorize
    live BUY consumers.
    """

    current = (now or _now_kst()).astimezone(_KST)
    expected_commit = current_source_commit()
    if not expected_commit:
        return None
    try:
        sealed = load_deployment_score_profile(
            _DEPLOYMENT_SCORE_PROFILE_PATH,
            expected_source_commit=expected_commit,
            require_decision_context=True,
        )
        validated = validate_runtime_profile(
            build_deployment_runtime_profile(
                sealed,
                session_date=current.date(),
                generated_at=current,
            ),
            expected_session_date=current.date(),
        )
    except (OSError, TypeError, ValueError):
        return None
    fingerprint = str(validated.get("profile_fingerprint") or "").strip()
    return (
        fingerprint
        if re.fullmatch(r"[0-9a-f]{64}", fingerprint)
        else None
    )


def _bounded_runtime_shortterm_profile(
    profile: dict[str, Any],
) -> dict[str, Any]:
    shortterm = deepcopy(profile)

    def bounded_number(
        key: str,
        *,
        fallback: float,
        minimum: float,
        maximum: float,
    ) -> float:
        try:
            parsed = float(shortterm.get(key, fallback))
        except (TypeError, ValueError):
            parsed = float(fallback)
        if not math.isfinite(parsed):
            parsed = float(fallback)
        return max(minimum, min(maximum, parsed))

    def bounded_count(
        key: str,
        *,
        fallback: int,
        minimum: int,
        maximum: int,
    ) -> int:
        return max(
            minimum,
            min(
                maximum,
                int(
                    bounded_number(
                        key,
                        fallback=float(fallback),
                        minimum=float(minimum),
                        maximum=float(maximum),
                    )
                ),
            ),
        )

    # Runtime consumers share one bounded trade contract. Strategy research
    # may retain wider candidates, but live recommendation/execution never
    # lowers the approved 1.5R admission floor.
    shortterm["minimum_total_score"] = bounded_number(
        "minimum_total_score",
        fallback=55.0,
        minimum=50.0,
        maximum=70.0,
    )
    shortterm["minimum_risk_reward"] = bounded_number(
        "minimum_risk_reward",
        fallback=1.5,
        minimum=1.5,
        maximum=2.2,
    )
    shortterm["wait_now_tolerance_pct"] = bounded_number(
        "wait_now_tolerance_pct",
        fallback=0.0,
        minimum=0.0,
        maximum=1.0,
    )
    shortterm["maximum_positions"] = bounded_count(
        "maximum_positions",
        fallback=12,
        minimum=1,
        maximum=FUNDED_MAX_OPEN_POSITIONS,
    )
    shortterm["maximum_new_buys_per_day"] = bounded_count(
        "maximum_new_buys_per_day",
        fallback=8,
        minimum=0,
        maximum=8,
    )
    shortterm["maximum_new_buys_per_cycle"] = bounded_count(
        "maximum_new_buys_per_cycle",
        fallback=4,
        minimum=0,
        maximum=4,
    )
    return shortterm


def _runtime_parameter_context(
    runtime_profile: dict[str, Any],
) -> dict[str, Any]:
    shortterm = _bounded_runtime_shortterm_profile(
        lane_profile(runtime_profile, "shortterm")
    )
    longterm = lane_profile(runtime_profile, "longterm")
    lanes = (
        runtime_profile.get("lanes")
        if isinstance(runtime_profile.get("lanes"), dict)
        else {}
    )
    shortterm_lane = (
        lanes.get("shortterm")
        if isinstance(lanes.get("shortterm"), dict)
        else {}
    )
    candidate_score_weights = _normalize_candidate_score_weights(
        shortterm.get("outer_weights")
    )
    anomaly_risk_weights = _live_anomaly_risk_weights(
        runtime_profile,
        {"max_penalty": shortterm.get("max_penalty")},
    )
    anomaly_parameters = deepcopy(
        shortterm.get("anomaly_parameters") or {}
    )
    anomaly_parameters["max_penalty"] = anomaly_risk_weights[
        "max_penalty"
    ]
    return {
        "runtime_profile": deepcopy(runtime_profile),
        "profile_status": str(runtime_profile.get("status") or ""),
        "profile_fingerprint": str(
            runtime_profile.get("profile_fingerprint") or ""
        ),
        "fallback_used": bool(runtime_profile.get("fallback_used")),
        "fallback_reasons": [
            str(reason)
            for reason in list(
                runtime_profile.get("fallback_reasons") or []
            )
            if str(reason)
        ],
        "candidate_score_source": (
            "runtime_profile:"
            + str(shortterm_lane.get("source") or "checked_in_default")
        ),
        "candidate_score_weights": candidate_score_weights,
        "anomaly_risk_weights": anomaly_risk_weights,
        "anomaly_parameters": anomaly_parameters,
        "shortterm_profile": shortterm,
        "longterm_profile": longterm,
    }


def _effective_premarket_runtime_context(
    runtime_context: dict[str, Any],
    state: dict[str, Any],
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Overlay today's applied entry policy without replacing its weekly anchor."""

    policy = state.get("premarket_parameter_policy")
    policy_status = str(
        state.get("premarket_parameter_policy_status") or ""
    )
    current_session = (now or _now_kst()).astimezone(_KST).date().isoformat()
    if (
        not isinstance(policy, dict)
        or policy_status not in {"ready", "fallback_ready"}
        or str(policy.get("session_date") or "") != current_session
    ):
        return runtime_context

    policy_id = str(policy.get("policy_id") or "")
    overlay = policy.get("daily_overlay")
    overlay_fingerprint = (
        str(overlay.get("overlay_fingerprint") or "")
        if isinstance(overlay, dict)
        else ""
    )
    overlay_identity = (
        {
            key: deepcopy(value)
            for key, value in overlay.items()
            if key != "overlay_fingerprint"
        }
        if isinstance(overlay, dict)
        else {}
    )
    calculated_overlay_fingerprint = hashlib.sha256(
        json.dumps(
            overlay_identity,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    effective = (
        policy.get("effective")
        if isinstance(policy.get("effective"), dict)
        else {}
    )
    if (
        not re.fullmatch(r"[0-9a-f]{64}", policy_id)
        or not re.fullmatch(r"[0-9a-f]{64}", overlay_fingerprint)
        or overlay_fingerprint != calculated_overlay_fingerprint
        or str(effective.get("runtime_profile_fingerprint") or "")
        != str(runtime_context.get("profile_fingerprint") or "")
    ):
        return runtime_context

    shortterm_policy = (
        policy.get("shortterm")
        if isinstance(policy.get("shortterm"), dict)
        else {}
    )
    longterm_policy = (
        policy.get("longterm")
        if isinstance(policy.get("longterm"), dict)
        else {}
    )
    effective_shortterm = shortterm_policy.get("effective_profile")
    effective_longterm = longterm_policy.get("effective_profile")
    if not isinstance(effective_shortterm, dict) or not isinstance(
        effective_longterm,
        dict,
    ):
        return runtime_context

    try:
        shortterm = _bounded_runtime_shortterm_profile(
            effective_shortterm
        )
        candidate_score_weights = _normalize_candidate_score_weights(
            shortterm.get("outer_weights")
        )
        anomaly_risk_weights = _live_anomaly_risk_weights(
            runtime_context["runtime_profile"],
            {"max_penalty": shortterm.get("max_penalty")},
        )
    except (TypeError, ValueError):
        return runtime_context
    anomaly_parameters = deepcopy(
        shortterm.get("anomaly_parameters") or {}
    )
    anomaly_parameters["max_penalty"] = anomaly_risk_weights[
        "max_penalty"
    ]

    return {
        **runtime_context,
        # The dated runtime profile remains the weekly authority. Daily policy
        # provenance is additive so an overlay cannot masquerade as a newly
        # optimized weekly profile.
        "weekly_shortterm_profile": deepcopy(
            runtime_context["shortterm_profile"]
        ),
        "weekly_longterm_profile": deepcopy(
            runtime_context["longterm_profile"]
        ),
        "shortterm_profile": shortterm,
        "longterm_profile": deepcopy(effective_longterm),
        "candidate_score_weights": candidate_score_weights,
        "anomaly_risk_weights": anomaly_risk_weights,
        "anomaly_parameters": anomaly_parameters,
        "premarket_parameter_policy_id": policy_id,
        "premarket_parameter_policy_status": policy_status,
        "daily_overlay_fingerprint": overlay_fingerprint,
        "daily_overlay_provenance": deepcopy(
            overlay.get("provenance") or {}
        ),
        "effective_profile_source": "premarket_parameter_policy",
    }


def _apply_runtime_anomaly_parameters(
    rows: dict[str, dict[str, Any]],
    *,
    anomaly_parameters: dict[str, Any],
    anomaly_risk_weights: dict[str, float],
) -> dict[str, dict[str, Any]]:
    output: dict[str, dict[str, Any]] = {}
    for code, source in rows.items():
        item = dict(source)
        scored = compute_anomaly_risk_score(
            short_trade_ratio=item.get("short_trade_ratio"),
            short_trade_ratio_5d=item.get("short_trade_ratio_5d"),
            short_trade_ratio_20d=item.get("short_trade_ratio_20d"),
            short_trade_value_ratio=item.get("short_trade_value_ratio"),
            short_trade_value_40d_multiple=item.get(
                "short_trade_value_40d_multiple"
            ),
            loan_change_5d_pct=item.get("loan_change_5d_pct"),
            risk_policy_version=item.get("anomaly_source_risk_policy_version")
            or item.get("risk_policy_version"),
            parameters=anomaly_parameters,
        )
        item.update(scored)
        item["anomaly_risk_penalty"] = compute_anomaly_risk_penalty(
            anomaly_risk_score=scored.get("anomaly_risk_score"),
            weights=anomaly_risk_weights,
            horizon="shortterm",
        )
        output[code] = item
    return output
def _candidate_preclose_entry_score(*, row: Any, total_score: float) -> float:
    score = float(total_score)
    plan = getattr(row, "trade_plan", None)
    trade_setup = str(getattr(plan, "trade_setup", "") or "").lower()
    if trade_setup != "pullback":
        score -= 6.0
    weakening_penalty = max(0.0, float(getattr(row, "context_weakening_score", 0.0) or 0.0) - 35.0) * 0.35
    market_penalty = max(0.0, float(getattr(row, "market_risk_off_score", 0.0) or 0.0) - 45.0) * 0.15
    return round(max(0.0, min(100.0, score - weakening_penalty - market_penalty)), 2)


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return int(default)


def _is_working_open_order(row: Any) -> bool:
    if not isinstance(row, dict):
        return False
    status = str(
        row.get("status")
        or row.get("order_status")
        or row.get("order_status_text")
        or row.get("state")
        or ""
    ).strip()
    normalized_status = status.upper()
    if normalized_status in {"FILLED", "CANCELLED", "CANCELED", "REJECTED", "EXPIRED", "DONE"}:
        return False
    if status == "체결":
        # Kiwoom also labels partial fills as 체결. Do not infer a remainder
        # from the original order quantity; malformed evidence stays unresolved.
        remaining_qty, error = _strict_open_order_remaining_qty(row)
        return error is not None or remaining_qty > 0
    if status in {"취소", "취소완료", "거부", "만료"}:
        return False
    remaining_qty = _safe_int(
        row.get("remaining_qty", row.get("unfilled_qty", row.get("qty_remaining", row.get("qty", 0))))
    )
    if remaining_qty > 0:
        return True
    return not normalized_status


def _open_order_status_kind(row: dict[str, Any]) -> str:
    terminal_statuses = {
        "FILLED",
        "CANCELLED",
        "CANCELED",
        "REJECTED",
        "EXPIRED",
        "DONE",
        "COMPLETED",
    }
    working_statuses = {
        "SUBMITTED",
        "ACCEPTED",
        "PARTIAL",
        "PARTIALLY_FILLED",
        "PENDING",
        "WORKING",
        "OPEN",
        "NEW",
        "RECEIVED",
    }
    kinds: set[str] = set()
    for field in ("status", "order_status", "order_status_text", "state"):
        status = str(row.get(field) or "").strip()
        if not status:
            continue
        normalized = status.upper().replace(" ", "_").replace("-", "_")
        if status == "체결":
            remaining_qty, error = _strict_open_order_remaining_qty(row)
            kinds.add("unknown" if error else "working" if remaining_qty > 0 else "terminal")
        elif normalized in terminal_statuses or status in {
            "취소",
            "취소완료",
            "거부",
            "만료",
        }:
            kinds.add("terminal")
        elif normalized in working_statuses or status in {
            "접수",
            "주문접수",
            "부분체결",
            "미체결",
        }:
            kinds.add("working")
        else:
            kinds.add("unknown")
    if "working" in kinds:
        return "working"
    if kinds == {"terminal"}:
        return "terminal"
    return "unknown"


def _strict_open_order_remaining_qty(row: dict[str, Any]) -> tuple[int | None, str | None]:
    def parse_quantity(value: Any, field: str) -> tuple[int | None, str | None]:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None, f"{field} is missing"
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None, f"{field} is invalid"
        if not math.isfinite(number) or number < 0.0 or not number.is_integer():
            return None, f"{field} is invalid"
        return int(number), None

    order_qty: int | None = None
    if "order_qty" in row or "qty" in row:
        order_field = "order_qty" if "order_qty" in row else "qty"
        order_qty, order_error = parse_quantity(row.get(order_field), order_field)
        if order_error:
            return None, order_error

    remaining_field = next(
        (
            field
            for field in ("remaining_qty", "unfilled_qty", "qty_remaining")
            if field in row
        ),
        "",
    )
    if remaining_field:
        remaining_qty, remaining_error = parse_quantity(
            row.get(remaining_field),
            remaining_field,
        )
        if remaining_error:
            return None, remaining_error
    else:
        return None, "remaining_qty is missing"

    if order_qty is not None and remaining_qty is not None and remaining_qty > order_qty:
        return None, "remaining_qty exceeds order_qty"
    return remaining_qty, None


def _count_working_open_orders(rows: Any) -> int | None:
    if not isinstance(rows, list):
        return None
    return sum(1 for row in rows if _is_working_open_order(row))


def _conservative_invested_notional_krw(
    rows: Any,
    *,
    unknown_position_fallback_krw: float = 0.0,
) -> float:
    if not isinstance(rows, list):
        return max(0.0, float(unknown_position_fallback_krw))
    total = 0.0
    unknown_position = False
    for row in rows:
        if not isinstance(row, dict):
            unknown_position = True
            continue
        qty = max(0, _safe_int(row.get("qty"), 0))
        direct_values = [
            float(_safe_number(row.get(key), 4) or 0.0)
            for key in (
                "market_value",
                "evaluation_amount",
                "eval_amount",
                "current_value",
                "purchase_amount",
            )
        ]
        prices = [
            float(_safe_number(row.get(key), 4) or 0.0)
            for key in ("current_price", "mark_price", "avg_price")
        ]
        estimated = max([0.0, *direct_values, qty * max([0.0, *prices])])
        if qty > 0 and estimated <= 0.0:
            unknown_position = True
        total += estimated
    if unknown_position:
        total += max(0.0, float(unknown_position_fallback_krw))
    return round(total, 4)


def _conservative_pending_buy_notional_krw(
    rows: Any,
    *,
    unknown_order_fallback_krw: float = 0.0,
) -> float:
    if not isinstance(rows, list):
        return max(0.0, float(unknown_order_fallback_krw))
    total = 0.0
    unknown_working_buy = False
    for row in rows:
        if not isinstance(row, dict):
            unknown_working_buy = True
            continue
        if not _is_working_open_order(row):
            continue
        side = str(row.get("action") or row.get("side") or "").strip().upper()
        if side in {"SELL", "매도"}:
            continue
        if side not in {"BUY", "매수"}:
            unknown_working_buy = True
            continue
        qty = max(
            0,
            _safe_int(
                row.get(
                    "remaining_qty",
                    row.get(
                        "unfilled_qty",
                        row.get("qty_remaining", row.get("order_qty", row.get("qty"))),
                    ),
                ),
                0,
            ),
        )
        prices = [
            float(_safe_number(row.get(key), 4) or 0.0)
            for key in (
                "submitted_price",
                "limit_price",
                "price",
                "current_price",
            )
        ]
        direct_values = [
            float(_safe_number(row.get(key), 4) or 0.0)
            for key in (
                "remaining_notional",
                "submitted_notional",
                "order_notional",
                "notional",
            )
        ]
        estimated = max([0.0, *direct_values, qty * max([0.0, *prices])])
        if estimated <= 0.0:
            unknown_working_buy = True
        total += estimated
    if unknown_working_buy:
        total += max(0.0, float(unknown_order_fallback_krw))
    return round(total, 4)


def _strict_strategy_capital_env_value(
    name: str,
    default: float,
    *,
    allow_zero: bool,
) -> tuple[float | None, str | None]:
    raw = os.getenv(name)
    source = str(default) if raw is None else str(raw).strip()
    try:
        value = float(source)
    except (TypeError, ValueError):
        return None, f"{name} must be a finite KRW number."
    if not math.isfinite(value):
        return None, f"{name} must be a finite KRW number."
    if value < 0.0 or (not allow_zero and value <= 0.0):
        comparator = "non-negative" if allow_zero else "positive"
        return None, f"{name} must be {comparator}."
    return value, None


def _exact_strategy_capital_commitments(
    *,
    positions: Any,
    pending_orders: Any,
) -> dict[str, Any]:
    errors: list[str] = []
    holdings_cost = 0.0
    working_buy_reservations = 0.0
    holding_count = 0
    working_buy_count = 0

    if not isinstance(positions, list):
        errors.append("strategy positions snapshot is unavailable")
    else:
        for index, row in enumerate(positions):
            if not isinstance(row, dict):
                errors.append(f"strategy position row {index} is invalid")
                continue
            qty = max(0, _safe_int(row.get("qty"), 0))
            if qty <= 0:
                continue
            avg_price = _safe_number(row.get("avg_price"), 4)
            if avg_price is None or not math.isfinite(float(avg_price)) or float(avg_price) <= 0.0:
                code = _normalize_symbol_code(row.get("code")) or str(index)
                errors.append(f"strategy position {code} has no exact average price")
                continue
            holding_count += 1
            holdings_cost += float(qty) * float(avg_price)

    if not isinstance(pending_orders, list):
        errors.append("working-order snapshot is unavailable")
    else:
        for index, row in enumerate(pending_orders):
            if not isinstance(row, dict):
                errors.append(f"working-order row {index} is invalid")
                continue
            if not _is_working_open_order(row):
                continue
            side = str(row.get("action") or row.get("side") or "").strip().upper()
            if side in {"SELL", "매도"}:
                continue
            if side not in {"BUY", "매수"}:
                errors.append(f"working-order row {index} has no exact side")
                continue
            remaining_qty = max(
                0,
                _safe_int(
                    row.get(
                        "remaining_qty",
                        row.get(
                            "unfilled_qty",
                            row.get(
                                "qty_remaining",
                                row.get("order_qty", row.get("qty")),
                            ),
                        ),
                    ),
                    0,
                ),
            )
            submitted_price = next(
                (
                    float(value)
                    for value in (
                        _safe_number(row.get("submitted_price"), 4),
                        _safe_number(row.get("limit_price"), 4),
                        _safe_number(row.get("price"), 4),
                    )
                    if value is not None
                    and math.isfinite(float(value))
                    and float(value) > 0.0
                ),
                0.0,
            )
            if remaining_qty <= 0 or submitted_price <= 0.0:
                code = _normalize_symbol_code(row.get("code")) or str(index)
                errors.append(
                    f"working BUY {code} has no exact remaining quantity and limit price"
                )
                continue
            working_buy_count += 1
            working_buy_reservations += float(remaining_qty) * submitted_price

    return {
        "ready": not errors,
        "holdings_cost_krw": round(holdings_cost, 4),
        "working_buy_reservations_krw": round(working_buy_reservations, 4),
        "deployed_capital_krw": round(
            holdings_cost + working_buy_reservations,
            4,
        ),
        "holding_count": holding_count,
        "working_buy_count": working_buy_count,
        "errors": errors,
    }


def _account_snapshot_list(payload: Any, key: str) -> list[Any] | None:
    if not isinstance(payload, dict):
        return None
    value = payload.get(key)
    if isinstance(value, list):
        return list(value)
    snapshot = payload.get("snapshot") if isinstance(payload.get("snapshot"), dict) else {}
    value = snapshot.get(key)
    if isinstance(value, list):
        return list(value)
    return None


def _capital_account_no(payload: Any) -> str:
    if not isinstance(payload, dict):
        return ""
    snapshot = payload.get("snapshot") if isinstance(payload.get("snapshot"), dict) else {}
    return str(
        payload.get("resolved_account_no")
        or payload.get("account_no")
        or snapshot.get("resolved_account_no")
        or snapshot.get("account_no")
        or ""
    ).strip()


def _merge_strategy_capital_snapshots(
    *,
    account_payload: Any,
    local_positions: Any,
    local_pending_orders: Any,
) -> tuple[list[dict[str, Any]] | None, list[dict[str, Any]] | None, list[str]]:
    """Merge fresh broker and local commitments once, failing closed on conflicts."""
    errors: list[str] = []
    account_no = _capital_account_no(account_payload)
    broker_holdings = _account_snapshot_list(account_payload, "holdings")
    broker_open_orders = _account_snapshot_list(account_payload, "open_orders")
    if not account_no:
        errors.append("force-refreshed broker account identity is unavailable")
    if broker_holdings is None:
        errors.append("force-refreshed broker holdings snapshot is unavailable")
    if broker_open_orders is None:
        errors.append("force-refreshed broker open-orders snapshot is unavailable")
    if not isinstance(local_positions, list):
        errors.append("local strategy positions snapshot is unavailable")
    if not isinstance(local_pending_orders, list):
        errors.append("local working-order snapshot is unavailable")
    if errors:
        return None, None, errors

    merged_positions: dict[str, dict[str, Any]] = {}
    assert broker_holdings is not None
    assert broker_open_orders is not None
    assert isinstance(local_positions, list)
    assert isinstance(local_pending_orders, list)
    for source, rows in (("broker", broker_holdings), ("local", local_positions)):
        for index, raw in enumerate(rows):
            if not isinstance(raw, dict):
                errors.append(f"{source} position row {index} is invalid")
                continue
            row = dict(raw)
            code = _normalize_symbol_code(row.get("code") or row.get("stock_code"))
            raw_qty = row.get("qty", row.get("holding_qty"))
            try:
                qty_number = float(raw_qty)
                quantity_valid = bool(
                    math.isfinite(qty_number)
                    and qty_number >= 0.0
                    and qty_number.is_integer()
                )
            except (TypeError, ValueError):
                qty_number = 0.0
                quantity_valid = False
            if source == "broker" and not quantity_valid:
                errors.append(f"broker position row {index} has invalid quantity")
                continue
            qty = max(0, int(qty_number)) if quantity_valid else max(
                0,
                _safe_int(raw_qty, 0),
            )
            avg_price = next(
                (
                    float(value)
                    for value in (
                        _safe_number(row.get("avg_price"), 4),
                        _safe_number(row.get("average_price"), 4),
                        _safe_number(row.get("purchase_price"), 4),
                    )
                    if value is not None and float(value) > 0.0
                ),
                0.0,
            )
            if qty == 0:
                if source == "broker" and not code:
                    errors.append(
                        f"broker zero-holding row {index} has no exact symbol identity"
                    )
                continue
            if not code or avg_price <= 0.0:
                errors.append(f"{source} position row {index} has no exact identity/cost")
                continue
            normalized = {
                **row,
                "code": code,
                "qty": qty,
                "avg_price": avg_price,
                "account_no": str(row.get("account_no") or account_no).strip(),
            }
            if normalized["account_no"] != account_no:
                errors.append(f"{source} position account conflicts for {code}")
                continue
            existing = merged_positions.get(code)
            if existing is None:
                merged_positions[code] = normalized
                continue
            if (
                int(existing.get("qty") or 0) != qty
                or float(existing.get("avg_price") or 0.0) != avg_price
                or str(existing.get("account_no") or "") != normalized["account_no"]
            ):
                errors.append(f"broker/local position identity conflicts for {code}")

    merged_orders: dict[tuple[Any, ...], dict[str, Any]] = {}
    unique_sequence = 0
    for source, rows in (("broker", broker_open_orders), ("local", local_pending_orders)):
        for index, raw in enumerate(rows):
            if not isinstance(raw, dict):
                errors.append(f"{source} working-order row {index} is invalid")
                continue
            broker_remaining_qty: int | None = None
            if source == "broker":
                status_kind = _open_order_status_kind(raw)
                if status_kind == "terminal":
                    continue
                broker_remaining_qty, quantity_error = _strict_open_order_remaining_qty(raw)
                if quantity_error:
                    errors.append(
                        f"broker working-order row {index} has invalid quantity: {quantity_error}"
                    )
                    continue
                if broker_remaining_qty == 0:
                    continue
            elif not _is_working_open_order(raw):
                continue
            row = dict(raw)
            side = str(row.get("action") or row.get("side") or "").strip().upper()
            if side in {"매수"}:
                side = "BUY"
            elif side in {"매도"}:
                side = "SELL"
            code = _normalize_symbol_code(row.get("code") or row.get("stock_code"))
            remaining_qty = (
                int(broker_remaining_qty)
                if broker_remaining_qty is not None
                else max(
                    0,
                    _safe_int(
                        row.get(
                            "remaining_qty",
                            row.get("unfilled_qty", row.get("order_qty", row.get("qty"))),
                        ),
                        0,
                    ),
                )
            )
            submitted_price = next(
                (
                    float(value)
                    for value in (
                        _safe_number(row.get("submitted_price"), 4),
                        _safe_number(row.get("limit_price"), 4),
                        _safe_number(row.get("order_price"), 4),
                        _safe_number(row.get("price"), 4),
                    )
                    if value is not None and float(value) > 0.0
                ),
                0.0,
            )
            row_account = str(row.get("account_no") or account_no).strip()
            if row_account != account_no:
                errors.append(f"{source} working-order account conflicts at row {index}")
                continue
            raw_order_no = str(row.get("order_no") or row.get("ord_no") or "").strip()
            order_number = int(raw_order_no) if raw_order_no.isdigit() and int(raw_order_no) > 0 else None
            raw_date = str(row.get("order_date") or row.get("ts") or _now_iso()).replace("-", "")
            order_date = raw_date[:8] if len(raw_date) >= 8 and raw_date[:8].isdigit() else ""
            metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
            idempotency = str(row.get("idempotency_key") or metadata.get("idempotency_key") or "").strip()
            if order_number is not None:
                identity: tuple[Any, ...] = ("order", row_account, order_date, order_number)
            elif idempotency:
                identity = ("intent", row_account, idempotency)
            else:
                unique_sequence += 1
                identity = (source, index, unique_sequence)
            normalized = {
                **row,
                "account_no": row_account,
                "code": code,
                "action": side,
                "remaining_qty": remaining_qty,
                "submitted_price": submitted_price,
                "order_no": raw_order_no,
                "order_date": order_date,
            }
            existing = merged_orders.get(identity)
            if existing is None:
                merged_orders[identity] = normalized
                continue
            exact_fields = ("account_no", "code", "action", "remaining_qty", "submitted_price")
            if any(existing.get(key) != normalized.get(key) for key in exact_fields):
                errors.append(
                    f"broker/local working-order identity conflicts for {raw_order_no or idempotency}"
                )
                continue
            if len(raw_order_no) > len(str(existing.get("order_no") or "")):
                existing["order_no"] = raw_order_no

    return list(merged_positions.values()), list(merged_orders.values()), errors


def _strategy_capital_policy_trace(
    *,
    mode: str,
    positions: Any,
    pending_orders: Any,
    broker_orderable_cash_krw: float,
) -> dict[str, Any]:
    normalized_mode = str(mode or "paper").strip().lower()
    broker_cash = max(0.0, float(broker_orderable_cash_krw or 0.0))
    if normalized_mode != "real":
        return {
            "policy_version": "fixed-strategy-capital-v1",
            "enabled": False,
            "ready": True,
            "mode": normalized_mode,
            "strategy_planning_capital_krw": None,
            "strategy_holdings_cost_krw": None,
            "working_buy_reservations_krw": None,
            "strategy_deployed_capital_krw": None,
            "strategy_remaining_capital_krw": None,
            "stop_new_buys_at_or_below_krw": None,
            "broker_orderable_cash_krw": round(broker_cash, 4),
            "executable_cash_krw": round(broker_cash, 4),
            "new_buys_allowed": True,
            "block_reason": None,
            "errors": [],
        }

    planning_capital, planning_error = _strict_strategy_capital_env_value(
        _STRATEGY_PLANNING_CAPITAL_ENV,
        _STRATEGY_PLANNING_CAPITAL_DEFAULT_KRW,
        allow_zero=False,
    )
    stop_floor, stop_error = _strict_strategy_capital_env_value(
        _STRATEGY_REMAINING_CAPITAL_STOP_ENV,
        _STRATEGY_REMAINING_CAPITAL_STOP_DEFAULT_KRW,
        allow_zero=True,
    )
    errors = [error for error in (planning_error, stop_error) if error]
    if (
        planning_capital is not None
        and stop_floor is not None
        and stop_floor >= planning_capital
    ):
        errors.append(
            f"{_STRATEGY_REMAINING_CAPITAL_STOP_ENV} must be below "
            f"{_STRATEGY_PLANNING_CAPITAL_ENV}."
        )

    commitments = _exact_strategy_capital_commitments(
        positions=positions,
        pending_orders=pending_orders,
    )
    errors.extend(str(error) for error in commitments.get("errors") or [])
    shortterm_commitments = _exact_strategy_capital_commitments(
        positions=[row for row in (positions if isinstance(positions, list) else []) if isinstance(row, dict) and is_shortterm_owned(row, include_unscoped=True)],
        pending_orders=[row for row in (pending_orders if isinstance(pending_orders, list) else []) if isinstance(row, dict) and is_shortterm_owned(row, include_unscoped=True)],
    )
    errors.extend(str(error) for error in shortterm_commitments.get("errors") or [])
    ready = bool(not errors and planning_capital is not None and stop_floor is not None)
    deployed = float(commitments.get("deployed_capital_krw") or 0.0)
    remaining = (
        max(0.0, float(planning_capital) - deployed)
        if ready and planning_capital is not None
        else 0.0
    )
    executable_cash = min(broker_cash, remaining) if ready else 0.0
    if not ready:
        block_reason = "strategy_capital_policy_invalid"
    elif remaining <= float(stop_floor or 0.0):
        block_reason = "strategy_remaining_capital_at_or_below_stop_floor"
    elif broker_cash <= 0.0:
        block_reason = "broker_orderable_cash_exhausted"
    else:
        block_reason = None
    return {
        "policy_version": "fixed-strategy-capital-v1",
        "enabled": True,
        "ready": ready,
        "mode": normalized_mode,
        "strategy_planning_capital_krw": (
            round(float(planning_capital), 4)
            if planning_capital is not None
            else None
        ),
        "strategy_holdings_cost_krw": commitments.get("holdings_cost_krw"),
        "working_buy_reservations_krw": commitments.get(
            "working_buy_reservations_krw"
        ),
        "strategy_deployed_capital_krw": round(deployed, 4),
        "shortterm_deployed_capital_krw": shortterm_commitments.get("deployed_capital_krw"),
        "strategy_remaining_capital_krw": round(remaining, 4),
        "stop_new_buys_at_or_below_krw": (
            round(float(stop_floor), 4) if stop_floor is not None else None
        ),
        "broker_orderable_cash_krw": round(broker_cash, 4),
        "executable_cash_krw": round(executable_cash, 4),
        "holding_count": int(commitments.get("holding_count") or 0),
        "working_buy_count": int(commitments.get("working_buy_count") or 0),
        "new_buys_allowed": block_reason is None,
        "block_reason": block_reason,
        "errors": errors,
    }


def _reserve_strategy_capital_for_cycle(
    trace: dict[str, Any],
    *,
    reserved_notional_krw: float,
) -> dict[str, Any]:
    result = dict(trace)
    if not bool(result.get("enabled")) or not bool(result.get("ready")):
        return result
    reservation = max(0.0, float(reserved_notional_krw or 0.0))
    deployed = max(
        0.0,
        float(result.get("strategy_deployed_capital_krw") or 0.0)
        + reservation,
    )
    planning_capital = max(
        0.0,
        float(result.get("strategy_planning_capital_krw") or 0.0),
    )
    remaining = max(0.0, planning_capital - deployed)
    broker_cash = max(
        0.0,
        float(result.get("broker_orderable_cash_krw") or 0.0) - reservation,
    )
    stop_floor = max(
        0.0,
        float(result.get("stop_new_buys_at_or_below_krw") or 0.0),
    )
    result.update(
        {
            "strategy_deployed_capital_krw": round(deployed, 4),
            "strategy_remaining_capital_krw": round(remaining, 4),
            "broker_orderable_cash_krw": round(broker_cash, 4),
            "executable_cash_krw": round(min(broker_cash, remaining), 4),
            "new_buys_allowed": bool(remaining > stop_floor and broker_cash > 0.0),
            "block_reason": (
                "strategy_remaining_capital_at_or_below_stop_floor"
                if remaining <= stop_floor
                else (
                    "broker_orderable_cash_exhausted"
                    if broker_cash <= 0.0
                    else None
                )
            ),
            "cycle_reserved_notional_krw": round(
                float(result.get("cycle_reserved_notional_krw") or 0.0)
                + reservation,
                4,
            ),
        }
    )
    if "shortterm_deployed_capital_krw" in trace:
        result["shortterm_deployed_capital_krw"] = round(
            float(trace["shortterm_deployed_capital_krw"] or 0.0) + reservation, 4,
        )
    return result


def _overlay_conservative_allocation_gap(
    allocation: Any,
    *,
    account_equity_krw: float,
    current_invested_notional_krw: float,
    pending_buy_notional_krw: float,
) -> dict[str, Any]:
    result = deepcopy(allocation) if isinstance(allocation, dict) else {}
    equity = max(0.0, float(account_equity_krw))
    invested = max(0.0, float(current_invested_notional_krw))
    pending = max(0.0, float(pending_buy_notional_krw))
    committed = invested + pending
    target = max(0.0, float(result.get("target_exposure_krw") or 0.0))
    ceiling = max(target, float(result.get("exposure_ceiling_krw") or 0.0))
    target_gap = max(0.0, target - committed)
    ceiling_remaining = max(0.0, ceiling - committed)
    ramp_sessions = max(1, int(result.get("ramp_sessions") or 1))
    soft = min(
        max(0.0, float(result.get("daily_new_buy_soft_krw") or 0.0)),
        target_gap / ramp_sessions,
        ceiling_remaining,
    )
    hard = min(
        max(0.0, float(result.get("daily_new_buy_hard_krw") or 0.0)),
        target_gap,
        ceiling_remaining,
    )
    result.update(
        {
            "current_invested_notional_krw": round(invested, 4),
            "pending_buy_notional_krw": round(pending, 4),
            "committed_exposure_krw": round(committed, 4),
            "committed_exposure_ratio": round(committed / equity, 6) if equity else 0.0,
            "target_gap_krw": round(target_gap, 4),
            "target_gap_ratio": round(target_gap / equity, 6) if equity else 0.0,
            "ceiling_remaining_krw": round(ceiling_remaining, 4),
            "ceiling_remaining_ratio": round(ceiling_remaining / equity, 6) if equity else 0.0,
            "daily_new_buy_soft_krw": round(soft, 4),
            "daily_new_buy_hard_krw": round(hard, 4),
            "daily_turnover_buy_cap_krw": round(hard, 4),
            "daily_new_buy_soft_ratio": round(soft / equity, 6) if equity else 0.0,
            "daily_new_buy_hard_ratio": round(hard / equity, 6) if equity else 0.0,
            "daily_hard_buy_ratio": round(hard / equity, 6) if equity else 0.0,
            "daily_turnover_buy_cap_ratio": round(hard / equity, 6) if equity else 0.0,
        }
    )
    return result


def _parse_iso_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_KST)
    return parsed.astimezone(_KST)


def _age_minutes(value: Any, *, now: datetime | None = None) -> float | None:
    parsed = _parse_iso_datetime(value)
    if parsed is None:
        return None
    current = now or _now_kst()
    delta = current - parsed
    age = delta.total_seconds() / 60.0
    return None if age < 0.0 else age


_PREMARKET_MARKET_SCORE_KEYS = (
    "market_risk_off_score",
    "group_breadth_weakness_score",
    "context_weakening_score",
)


def _premarket_market_context(
    state: dict[str, Any] | None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return fresh, observed market inputs without weakening readiness gates."""
    current = (now or _now_kst()).astimezone(_KST)
    payload = state if isinstance(state, dict) else {}
    last_cycle_summary = (
        payload.get("last_cycle_summary")
        if isinstance(payload.get("last_cycle_summary"), dict)
        else {}
    )
    cycle_regime = (
        last_cycle_summary.get("market_regime")
        if isinstance(last_cycle_summary.get("market_regime"), dict)
        else {}
    )
    last_cycle_at = _parse_iso_datetime(payload.get("last_cycle_at"))
    cycle_age_days = (
        (current.date() - last_cycle_at.astimezone(_KST).date()).days
        if last_cycle_at is not None
        else None
    )
    if (
        all(cycle_regime.get(key) is not None for key in _PREMARKET_MARKET_SCORE_KEYS)
        and cycle_age_days is not None
        and 0 <= cycle_age_days <= 4
    ):
        return {
            "ready": True,
            "source": "last_cycle_summary",
            "age_days": cycle_age_days,
            "regime": dict(cycle_regime),
        }

    candidate_snapshot = (
        payload.get("candidate_snapshot")
        if isinstance(payload.get("candidate_snapshot"), dict)
        else {}
    )
    snapshot_at = _parse_iso_datetime(
        candidate_snapshot.get("scanned_at")
        or candidate_snapshot.get("built_at")
    )
    snapshot_age_days = (
        (current.date() - snapshot_at.astimezone(_KST).date()).days
        if snapshot_at is not None
        else None
    )
    candidates = [
        row
        for row in list(candidate_snapshot.get("candidates") or [])
        if isinstance(row, dict)
    ]
    observed: dict[str, float] = {}
    for key in _PREMARKET_MARKET_SCORE_KEYS:
        values = [
            value
            for row in candidates
            if (
                value := _safe_number(
                    row.get("effective_context_weakening_score")
                    if key == "context_weakening_score"
                    and row.get("effective_context_weakening_score") is not None
                    else row.get(key),
                    4,
                )
            )
            is not None
        ]
        if values:
            observed[key] = max(0.0, max(values))
    if (
        len(observed) == len(_PREMARKET_MARKET_SCORE_KEYS)
        and snapshot_age_days is not None
        and 0 <= snapshot_age_days <= 4
    ):
        return {
            "ready": True,
            "source": "candidate_snapshot_conservative_max",
            "age_days": snapshot_age_days,
            "regime": {
                "name": str(cycle_regime.get("name") or "defensive"),
                **observed,
            },
        }
    return {
        "ready": False,
        "source": "unavailable",
        "age_days": snapshot_age_days,
        "regime": dict(cycle_regime),
    }


def _autotrade_cycle_stall_context(state: dict[str, Any] | None, *, now: datetime | None = None) -> dict[str, Any]:
    if not isinstance(state, dict):
        return {
            "stalled": False,
            "engine_state": "STOPPED",
            "cycle_started_at": None,
            "stalled_for_seconds": None,
            "threshold_seconds": float(_ACTIVE_CYCLE_STALL_THRESHOLD_SEC),
            "reason": None,
        }
    engine_state = str(state.get("engine_state") or "STOPPED").upper()
    cycle_started_at = state.get("cycle_started_at")
    started_dt = _parse_iso_datetime(cycle_started_at)
    threshold_seconds = float(
        _env_float("KIWOM_ACTIVE_CYCLE_STALL_THRESHOLD_SEC", _ACTIVE_CYCLE_STALL_THRESHOLD_SEC)
    )
    if engine_state not in _IN_PROGRESS_ENGINE_STATES or started_dt is None:
        return {
            "stalled": False,
            "engine_state": engine_state,
            "cycle_started_at": cycle_started_at,
            "stalled_for_seconds": None,
            "threshold_seconds": threshold_seconds,
            "reason": None,
        }
    current = now or _now_kst()
    stalled_for_seconds = max(0.0, (current - started_dt).total_seconds())
    if stalled_for_seconds < threshold_seconds:
        return {
            "stalled": False,
            "engine_state": engine_state,
            "cycle_started_at": cycle_started_at,
            "stalled_for_seconds": round(stalled_for_seconds, 3),
            "threshold_seconds": threshold_seconds,
            "reason": None,
        }
    return {
        "stalled": True,
        "engine_state": engine_state,
        "cycle_started_at": cycle_started_at,
        "stalled_for_seconds": round(stalled_for_seconds, 3),
        "threshold_seconds": threshold_seconds,
        "reason": (
            f"Autotrade cycle appears stalled in {engine_state} for "
            f"{int(stalled_for_seconds)} seconds."
        ),
    }


def _count_fresh_daily_cache_codes(client: Any, codes: list[str]) -> int:
    cache_dir = getattr(client, "_daily_cache_dir", _WORKSPACE_ROOT / "cache" / "daily")
    is_cache_fresh = getattr(client, "_is_cache_fresh", None)
    count = 0
    for code in codes:
        cache_path = Path(cache_dir) / f"{code}.pkl"
        if not cache_path.is_file():
            continue
        try:
            if callable(is_cache_fresh):
                fresh = bool(is_cache_fresh(cache_path))
            else:
                cached_date = datetime.fromtimestamp(cache_path.stat().st_mtime, tz=_KST).date()
                fresh = cached_date >= _now_kst().date()
        except Exception:
            fresh = False
        if fresh:
            count += 1
    return count


def _daily_cache_age_minutes(client: Any, code: str, *, now: datetime | None = None) -> float | None:
    cache_dir = getattr(client, "_daily_cache_dir", _WORKSPACE_ROOT / "cache" / "daily")
    cache_path = Path(cache_dir) / f"{code}.pkl"
    if not cache_path.is_file():
        return None
    try:
        cached_at = datetime.fromtimestamp(cache_path.stat().st_mtime, tz=_KST)
    except Exception:
        return None
    current = now or _now_kst()
    return max(0.0, (current - cached_at).total_seconds() / 60.0)


def _scan_freshness_reason(scanned_at: Any, *, max_age_minutes: float = _REAL_SCAN_MAX_AGE_MINUTES) -> tuple[bool, str | None, float | None]:
    age = _age_minutes(scanned_at)
    if age is None:
        return False, "Candidate scan time is unknown.", None
    if age > float(max_age_minutes):
        return False, f"Candidate scan is older than {int(max_age_minutes)} minutes.", age
    return True, None, age


def _scan_freshness_note(*, snapshot_age_minutes: float | None, real_scan_fresh: bool) -> str | None:
    cache_refresh_due = bool(
        snapshot_age_minutes is not None and snapshot_age_minutes >= float(_SNAPSHOT_REFRESH_MINUTES)
    )
    if cache_refresh_due and bool(real_scan_fresh):
        return "candidate_snapshot_cache_older_than_refresh_window_but_real_scan_still_trade_fresh"
    return None


def _previous_trading_day(current_date) -> Any:
    candidate = current_date - timedelta(days=1)
    while candidate.weekday() >= 5:
        candidate -= timedelta(days=1)
    return candidate


def _premarket_start_window_open(
    *,
    now: datetime | None = None,
    buy_start_hour: int = 9,
    buy_start_minute: int = 15,
) -> bool:
    current = (now or _now_kst()).astimezone(_KST)
    if current.weekday() >= 5:
        return False
    premarket_start = _intraday_scan_window_start(current)
    buy_window_start = current.replace(hour=buy_start_hour, minute=buy_start_minute, second=0, microsecond=0)
    return premarket_start <= current < buy_window_start


def _live_quote_session_open(
    *,
    now: datetime | None = None,
    start_hour: int = 9,
    start_minute: int = 0,
    end_hour: int = 15,
    end_minute: int = 30,
) -> bool:
    current = (now or _now_kst()).astimezone(_KST)
    if current.weekday() >= 5:
        return False
    session_open = current.replace(hour=start_hour, minute=start_minute, second=0, microsecond=0)
    session_close = current.replace(hour=end_hour, minute=end_minute, second=0, microsecond=0)
    return session_open <= current < session_close


def _classify_live_quote_error(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text == "missing_live_quote":
        return "missing"
    if any(
        token in text
        for token in (
            "name resolution",
            "getaddrinfo",
            "127.0.0.53",
            "dns",
        )
    ):
        return "dns"
    if any(
        token in text
        for token in (
            "8005",
            "authentication",
            "unauthorized",
            "forbidden",
            "token expired",
        )
    ):
        return "auth"
    if any(
        token in text
        for token in (
            "1700",
            "rate limit",
            "too many requests",
            "overload",
            "http 429",
        )
    ):
        return "rate_limit"
    if "timeout" in text or "timed out" in text:
        return "timeout"
    return "provider"


def _summarize_live_quote_errors(
    errors: list[dict[str, Any]],
) -> dict[str, Any]:
    counts: dict[str, int] = {}
    codes: list[str] = []
    for row in errors:
        if not isinstance(row, dict):
            continue
        category = _classify_live_quote_error(row.get("error"))
        counts[category] = counts.get(category, 0) + 1
        code = str(row.get("code") or "").strip().upper()
        if (
            code
            and code not in codes
            and len(codes) < _PRECLOSE_QUOTE_ERROR_CODE_LIMIT
        ):
            codes.append(code)
    return {
        "count": sum(counts.values()),
        "counts_by_class": dict(sorted(counts.items())),
        "codes": codes,
    }


def _reference_snapshot_start_reason() -> str:
    return "Premarket start can use the previous close snapshot. New buys stay blocked until today's first refresh."


def _reference_snapshot_start_ready(
    scanned_at: Any,
    *,
    now: datetime | None = None,
    buy_start_hour: int = 9,
    buy_start_minute: int = 15,
    min_close_hour: int = 15,
    min_close_minute: int = 20,
) -> tuple[bool, str | None]:
    current = (now or _now_kst()).astimezone(_KST)
    if not _premarket_start_window_open(
        now=current,
        buy_start_hour=buy_start_hour,
        buy_start_minute=buy_start_minute,
    ):
        return False, None
    scanned_at_dt = _parse_iso_datetime(scanned_at)
    if scanned_at_dt is None:
        return False, None
    previous_session_date = _previous_trading_day(current.date())
    if scanned_at_dt.astimezone(_KST).date() != previous_session_date:
        return False, None
    previous_close_cutoff = datetime.combine(
        previous_session_date,
        datetime.strptime(f"{min_close_hour:02d}:{min_close_minute:02d}", "%H:%M").time(),
        tzinfo=_KST,
    )
    if scanned_at_dt.astimezone(_KST) < previous_close_cutoff:
        return False, None
    return True, _reference_snapshot_start_reason()


def _public_web_refresh_status_path(project_root: Path) -> Path:
    return Path(project_root) / "tmp" / "public_web_refresh.last.json"


def _current_common_universe_size() -> int:
    try:
        return tradable_core_count()
    except RuntimeError:
        return 0


def _latest_public_web_refresh_status(project_root: Path) -> dict[str, Any] | None:
    status_path = _public_web_refresh_status_path(project_root)
    payload: dict[str, Any] | None = None
    if status_path.is_file():
        try:
            raw_payload = json.loads(status_path.read_text(encoding="utf-8"))
        except Exception:
            raw_payload = None
        if isinstance(raw_payload, dict):
            payload = raw_payload

    if _PUBLIC_WEB_MANIFEST_PATH.is_file():
        try:
            manifest_payload = json.loads(_PUBLIC_WEB_MANIFEST_PATH.read_text(encoding="utf-8"))
        except Exception:
            manifest_payload = None
        if isinstance(manifest_payload, dict):
            try:
                scan_rows = int(manifest_payload.get("scan_rows") or 0)
            except (TypeError, ValueError):
                scan_rows = 0
            try:
                min_scan_rows = int(manifest_payload.get("min_scan_rows") or 0)
            except (TypeError, ValueError):
                min_scan_rows = 0
            generated_at = manifest_payload.get("generated_at")
            manifest_ok = scan_rows > 0 and (min_scan_rows <= 0 or scan_rows >= min_scan_rows)
            if manifest_ok:
                manifest_status = {
                    "ok": True,
                    "status": "ok",
                    "started_at": generated_at,
                    "finished_at": generated_at,
                    "api_base": manifest_payload.get("api_base"),
                    "project_root": str(project_root),
                    "script_path": str(Path(project_root) / "scripts" / "export_public_pages_static_snapshots.ps1"),
                    "source": "public-web-manifest",
                    "scan_rows": scan_rows,
                    "min_scan_rows": min_scan_rows,
                }
                if payload is None:
                    return manifest_status
                failed_reason = str(payload.get("error") or payload.get("reason") or "")
                if (
                    str(payload.get("status") or "").strip().lower() == "failed"
                    and "Static scanner snapshot is too small for launch." in failed_reason
                ):
                    return manifest_status

    return payload if isinstance(payload, dict) else None


def _normalize_scan_refresh_payload(
    payload: Any,
    *,
    common_universe_size: int,
    latest_public_refresh: dict[str, Any] | None = None,
) -> Any:
    if not isinstance(payload, dict):
        return payload

    normalized = dict(payload)
    try:
        full_universe_size = int(normalized.get("full_universe_size") or 0)
    except (TypeError, ValueError):
        full_universe_size = 0
    if common_universe_size > 0 and (full_universe_size <= 0 or full_universe_size > common_universe_size):
        normalized["full_universe_size"] = common_universe_size
        full_universe_size = common_universe_size

    try:
        target_universe_size = int(normalized.get("target_universe_size") or normalized.get("universe_size") or 0)
    except (TypeError, ValueError):
        target_universe_size = 0
    if target_universe_size > 0 and full_universe_size > 0:
        coverage_scope, coverage_scope_reason = _scan_refresh_coverage_scope_for_target(
            target_universe_size=target_universe_size,
            full_universe_size=full_universe_size,
        )
        if coverage_scope is not None:
            normalized["coverage_scope"] = coverage_scope
        if coverage_scope_reason is not None:
            normalized["coverage_scope_reason"] = coverage_scope_reason

    public_refresh = normalized.get("public_web_refresh")
    if isinstance(public_refresh, dict):
        refresh_status = str(public_refresh.get("status") or "").strip().lower()
        refresh_reason = str(public_refresh.get("reason") or "").strip()
        latest_status = str((latest_public_refresh or {}).get("status") or "").strip().lower()
        if refresh_status == "failed" and "Static scanner snapshot is too small for launch." in refresh_reason and latest_status == "ok":
            normalized["public_web_refresh"] = {
                "status": "ok",
                "reason": "latest_manual_universe_static_refresh_ok",
                "script_path": (latest_public_refresh or {}).get("script_path"),
                "api_base": (latest_public_refresh or {}).get("api_base"),
                "finished_at": (latest_public_refresh or {}).get("finished_at"),
            }

    for nested_key in ("scan_result", "previous_result"):
        if isinstance(normalized.get(nested_key), dict):
            normalized[nested_key] = _normalize_scan_refresh_payload(
                normalized.get(nested_key),
                common_universe_size=common_universe_size,
                latest_public_refresh=latest_public_refresh,
            )
    return normalized


def _public_web_refresh_cooldown_state(
    project_root: Path,
    *,
    now: datetime | None = None,
    cooldown_sec: float | None = None,
) -> dict[str, Any]:
    status_path = _public_web_refresh_status_path(project_root)
    effective_cooldown_sec = float(
        cooldown_sec
        if cooldown_sec is not None
        else _env_float("KIWOM_PUBLIC_WEB_REFRESH_COOLDOWN_SEC", _PUBLIC_WEB_REFRESH_COOLDOWN_SEC)
    )
    result = {
        "status_path": str(status_path),
        "cooldown_sec": effective_cooldown_sec,
        "active": False,
        "remaining_sec": 0.0,
    }
    if effective_cooldown_sec <= 0 or not status_path.is_file():
        return result
    try:
        payload = json.loads(status_path.read_text(encoding="utf-8"))
    except Exception:
        return result
    finished_at = _parse_iso_datetime(payload.get("finished_at"))
    started_at = _parse_iso_datetime(payload.get("started_at"))
    anchor = finished_at or started_at
    if anchor is None:
        return result
    current = (now or _now_kst()).astimezone(_KST)
    elapsed_sec = max(0.0, (current - anchor).total_seconds())
    remaining_sec = max(0.0, effective_cooldown_sec - elapsed_sec)
    result["active"] = remaining_sec > 0.0
    result["remaining_sec"] = round(remaining_sec, 3)
    result["last_status"] = payload.get("status")
    result["last_finished_at"] = payload.get("finished_at")
    result["last_started_at"] = payload.get("started_at")
    return result


def _normalize_capital_deployment_profile(value: Any) -> str:
    normalized = str(value or _CAPITAL_DEPLOYMENT_PROFILE_DEFAULT).strip()
    if normalized == "current_safe":
        return "current_safe"
    if normalized == "seed_15m_fast":
        return "seed_15m_fast"
    return _CAPITAL_DEPLOYMENT_PROFILE_DEFAULT


def _minimum_order_notional_from_state(state: dict[str, Any] | None) -> float:
    if not isinstance(state, dict):
        return float(_MINIMUM_ORDER_NOTIONAL_DEFAULT_KRW)
    value = _safe_number(state.get("minimum_order_notional_krw"), 4)
    if value is None:
        value = _safe_number(state.get("minimum_order_notional"), 4)
    if value is None:
        return float(_MINIMUM_ORDER_NOTIONAL_DEFAULT_KRW)
    return max(0.0, float(value))


def _capital_deployment_profile_from_state(state: dict[str, Any] | None) -> str:
    return _normalize_capital_deployment_profile((state or {}).get("capital_deployment_profile"))


def _capital_deployment_trace(
    *,
    capital_profile: Any,
    capital_deployment_profile: str,
    actionable_count: int,
    actionable_top_score: float,
    market_regime: Any,
    cycle_buy_cap: int,
    current_investment_ratio: float | None,
) -> dict[str, Any]:
    profile_name = str(getattr(capital_profile, "name", "") or "")
    requested_profile = _normalize_capital_deployment_profile(capital_deployment_profile)
    fast_overlay_requested = requested_profile == "seed_15m_fast"
    fast_overlay_applied = bool(
        fast_overlay_requested and profile_name in _FAST_SEED_CAPITAL_PROFILES
    )
    fast_overlay_blocked_reason = None
    if fast_overlay_requested and not fast_overlay_applied:
        fast_overlay_blocked_reason = (
            "seed_15m_fast only applies to seed capital profiles through seed_50m; "
            f"current capital_profile.name={profile_name or 'unknown'}"
        )
    return {
        "capital_base": _safe_number(getattr(capital_profile, "capital_base", None), 2),
        "capital_profile": profile_name,
        "capital_deployment_profile": requested_profile,
        "fast_overlay_requested": fast_overlay_requested,
        "fast_overlay_applied": fast_overlay_applied,
        "fast_overlay_blocked_reason": fast_overlay_blocked_reason,
        "current_investment_ratio": _safe_number(current_investment_ratio, 4),
        "actionable_count": int(actionable_count),
        "top_candidate_score": _safe_number(actionable_top_score, 2),
        "market_regime_name": str(getattr(market_regime, "name", "") or ""),
        "target_investment_ratio": _safe_number(getattr(market_regime, "target_investment_ratio", None), 4),
        "target_position_count": int(getattr(market_regime, "target_position_count", 0) or 0),
        "market_regime_max_new_buys_per_cycle": int(getattr(market_regime, "max_new_buys_per_cycle", 0) or 0),
        "cycle_buy_cap": int(cycle_buy_cap),
        "allow_new_buys": bool(getattr(market_regime, "allow_new_buys", False)),
        "market_regime_reason": str(getattr(market_regime, "reason", "") or ""),
    }


def _effective_cycle_buy_cap(
    *,
    configured_cycle_cap: int,
    market_regime_cycle_cap: int,
    gateway_cycle_cap: int | None,
    capital_deployment_profile: str,
    capital_profile_name: str,
    preclose_snapshot_active: bool,
) -> int:
    fast_seed_profile = bool(
        _normalize_capital_deployment_profile(capital_deployment_profile)
        == "seed_15m_fast"
        and str(capital_profile_name or "").strip() in _FAST_SEED_CAPITAL_PROFILES
    )
    cycle_buy_cap = max(0, int(market_regime_cycle_cap))
    if not fast_seed_profile:
        cycle_buy_cap = min(cycle_buy_cap, max(0, int(configured_cycle_cap)))
    if gateway_cycle_cap is not None:
        cycle_buy_cap = min(cycle_buy_cap, max(0, int(gateway_cycle_cap)))
    if preclose_snapshot_active:
        cycle_buy_cap = min(cycle_buy_cap, 2)
    return cycle_buy_cap


def _operator_runtime_warning(
    *,
    engine_state: str,
    mode: str,
    real_scan_fresh: bool,
    live_sync_stale: bool,
    cycle_stalled: bool = False,
    under_minimum_partial_fill_count: int = 0,
) -> dict[str, Any]:
    codes: list[str] = []
    if str(mode or "").lower() == "real" and str(engine_state or "").upper() == "STOPPED":
        codes.append("engine_stopped")
    if str(mode or "").lower() == "real" and not bool(real_scan_fresh):
        codes.append("scan_stale")
    if str(mode or "").lower() == "real" and bool(live_sync_stale):
        codes.append("live_sync_stale")
    if str(mode or "").lower() == "real" and bool(cycle_stalled):
        codes.append("cycle_stalled")
    if str(mode or "").lower() == "real" and int(under_minimum_partial_fill_count or 0) > 0:
        codes.append("under_minimum_partial_fill")
    messages_by_code = {
        "engine_stopped": "Autotrade engine is stopped in real mode.",
        "scan_stale": "Candidate scan is stale before real trading.",
        "live_sync_stale": "Live account sync is stale before real trading.",
        "cycle_stalled": "Autotrade cycle appears stalled in an in-progress engine state.",
        "under_minimum_partial_fill": "A live partial fill is below the configured minimum order notional and needs cleanup.",
    }
    return {
        "active": bool(codes),
        "codes": codes,
        "messages_by_code": {code: messages_by_code[code] for code in codes},
        "messages": [messages_by_code[code] for code in codes],
    }


def _summarize_autotrade_candidate_blockers(candidates: list[dict[str, Any]]) -> dict[str, Any]:
    preflight_counts: dict[str, int] = {}
    block_reason_counts: dict[str, int] = {}
    blocked_codes: list[str] = []
    total_blocked = 0
    for item in candidates:
        blockers = [str(reason) for reason in list(item.get("preflight_blockers") or []) if str(reason or "").strip()]
        block_reason = str(item.get("block_reason") or "").strip()
        blocked = bool(blockers or block_reason or (item.get("preflight_ready") is False))
        if not blocked:
            continue
        total_blocked += 1
        code = str(item.get("code") or "").upper()
        if code:
            blocked_codes.append(code)
        for reason in blockers:
            preflight_counts[reason] = preflight_counts.get(reason, 0) + 1
        if block_reason:
            block_reason_counts[block_reason] = block_reason_counts.get(block_reason, 0) + 1
    top_reasons = sorted(
        (
            {"reason": reason, "count": count, "source": "preflight_blocker"}
            for reason, count in preflight_counts.items()
        ),
        key=lambda row: (-int(row["count"]), str(row["reason"])),
    )
    top_reasons.extend(
        sorted(
            (
                {"reason": reason, "count": count, "source": "block_reason"}
                for reason, count in block_reason_counts.items()
            ),
            key=lambda row: (-int(row["count"]), str(row["reason"])),
        )
    )
    return {
        "total_blocked": total_blocked,
        "blocked_codes": blocked_codes[:50],
        "preflight_blockers": preflight_counts,
        "block_reasons": block_reason_counts,
        "top_reasons": sorted(top_reasons, key=lambda row: (-int(row["count"]), str(row["reason"])))[:10],
    }


def _scan_refresh_coverage_scope_for_target(
    *,
    target_universe_size: int | None,
    full_universe_size: int | None,
) -> tuple[str | None, str | None]:
    try:
        target = int(target_universe_size or 0)
        full = int(full_universe_size or 0)
    except (TypeError, ValueError):
        return None, None
    if target <= 0 or full <= 0:
        return None, None
    if target < full:
        return "partial", "target_is_subset_of_full_universe"
    return "full", "target_matches_full_universe"


def _intraday_scan_data_window_open(now: datetime | None = None) -> bool:
    current = (now or _now_kst()).astimezone(_KST)
    if current.weekday() >= 5:
        return False
    current_time = current.timetz().replace(tzinfo=None)
    return datetime.strptime("08:30", "%H:%M").time() <= current_time <= datetime.strptime("15:45", "%H:%M").time()


def _intraday_scan_window_start(now: datetime | None = None) -> datetime:
    current = (now or _now_kst()).astimezone(_KST)
    return current.replace(hour=8, minute=30, second=0, microsecond=0)


def _preopen_intraday_scan_refresh_due(
    scanned_at: Any,
    *,
    now: datetime | None = None,
    buy_start_hour: int = 9,
    buy_start_minute: int = 15,
) -> bool:
    current = (now or _now_kst()).astimezone(_KST)
    if current.weekday() >= 5 or not _intraday_scan_data_window_open(current):
        return False
    buy_window_start = current.replace(hour=buy_start_hour, minute=buy_start_minute, second=0, microsecond=0)
    if current >= buy_window_start:
        return False
    scanned_at_dt = _parse_iso_datetime(scanned_at)
    if scanned_at_dt is None:
        return True
    return scanned_at_dt.astimezone(_KST) < _intraday_scan_window_start(current)


def _is_scan_freshness_blocker(value: Any) -> bool:
    text = str(value or "").strip()
    return text.startswith("Candidate scan is older than ") or text == "Candidate scan time is unknown."


def _is_start_autofixable_blocker(value: Any) -> bool:
    text = str(value or "").strip()
    return _is_scan_freshness_blocker(text) or text in {
        "A successful live account sync is required before real trading.",
        "A fresh live account sync is required before real trading.",
    }


def _is_gateway_order_history_cache_mismatch_error(value: Any) -> bool:
    text = str(value or "").strip()
    return (
        "gateway_snapshot_unavailable" in text
        and "order history belongs to a different order_date" in text
    )


def _only_start_autofixable_blockers(blockers: list[Any] | tuple[Any, ...]) -> bool:
    return bool(blockers) and all(_is_start_autofixable_blocker(item) for item in blockers)


def _real_scan_command(*, scan_limit: int = 0) -> list[str]:
    command = [sys.executable, str(_WORKSPACE_ROOT / "scripts" / "run_real_scan.py")]
    if int(scan_limit or 0) > 0:
        command.extend(["--limit", str(int(scan_limit)), "--publish-partial"])
    return command


def _same_kst_trading_date(value: Any, *, now: datetime | None = None) -> bool:
    parsed = _parse_iso_datetime(value)
    if parsed is None:
        return False
    current = (now or _now_kst()).astimezone(_KST)
    return parsed.astimezone(_KST).date() == current.date()


def _resolve_runtime_scan_snapshot_path(
    *,
    default_path: Path = DEFAULT_SNAPSHOT_PATH,
    universe_size: int,
    full_universe_size: int,
    preclose_mode: bool = False,
) -> Path:
    if not preclose_mode and 0 < universe_size < full_universe_size:
        return Path(default_path).with_name(_RUNTIME_PARTIAL_SNAPSHOT_PATH.name)
    return Path(default_path)


def _runtime_scan_publish_mode(
    *,
    universe_size: int,
    full_universe_size: int,
    preclose_mode: bool = False,
) -> str:
    if preclose_mode:
        return "replace"
    if full_universe_size <= 0 or universe_size >= full_universe_size:
        return "replace"
    return "append"


def _runtime_scan_interval_ms(
    *,
    universe_size: int,
    full_universe_size: int,
    preclose_mode: bool = False,
) -> int:
    is_full_scan = bool(preclose_mode or (full_universe_size > 0 and universe_size >= full_universe_size))
    default_value = "1200" if is_full_scan else "350"
    env_name = "KIWOM_FULL_SCAN_INTERVAL_MS" if is_full_scan else "KIWOM_APPEND_SCAN_INTERVAL_MS"
    try:
        return max(50, int(str(os.environ.get(env_name, default_value)).strip() or default_value))
    except (TypeError, ValueError):
        return int(default_value)


def _save_runtime_scan_snapshot(
    recommendation_service: RecommendationService,
    snapshot: Any,
    *,
    path: Path,
    universe_size: int,
    full_universe_size: int,
    preclose_mode: bool = False,
) -> tuple[Path, str]:
    publish_mode = _runtime_scan_publish_mode(
        universe_size=universe_size,
        full_universe_size=full_universe_size,
        preclose_mode=preclose_mode,
    )
    if publish_mode == "append" and Path(path).resolve() == DEFAULT_SNAPSHOT_PATH.resolve():
        raise ValueError("Partial scans cannot replace the canonical full snapshot.")
    # Persist only this scan's rows. The runtime overlays them on the current
    # full scan when reading, so a concurrent full publication cannot regress.
    saved_path = recommendation_service.save_snapshot_json(snapshot, path)
    return saved_path, publish_mode


def _load_runtime_partial_snapshot(path: Path):
    base = load_snapshot_json(DEFAULT_SNAPSHOT_PATH)
    partial = load_snapshot_json(path)
    if partial is None:
        return base
    if base is None:
        return partial
    base_times = {row.code: _parse_iso_datetime(row.scanned_at) for row in base.items}
    partial.items = [
        row for row in partial.items
        if _parse_iso_datetime(row.scanned_at) is not None
        and (base_times.get(row.code) is None
             or _parse_iso_datetime(row.scanned_at) > base_times[row.code])
    ]
    if not partial.items:
        return base
    return merge_snapshots(base, partial)


def _trigger_public_web_refresh(*, project_root: Path, snapshot_path: Path, force: bool = False) -> dict[str, Any]:
    normalized_snapshot = Path(snapshot_path)
    if normalized_snapshot.name != DEFAULT_SNAPSHOT_PATH.name:
        return {"status": "skipped", "reason": "non_default_snapshot"}
    if "unittest" in sys.modules and os.environ.get("KIWOM_SCAN_AUTO_REFRESH_PUBLIC_WEB") is None:
        return {"status": "skipped", "reason": "unittest_default"}
    if str(os.environ.get("KIWOM_SCAN_AUTO_REFRESH_PUBLIC_WEB", "1")).strip().lower() in {"0", "false", "off", "no"}:
        return {"status": "disabled", "reason": "env_disabled"}
    script_path = project_root / "scripts" / "refresh_public_web_static_data.ps1"
    if not script_path.is_file():
        return {"status": "skipped", "reason": "refresh_script_missing", "script_path": str(script_path)}
    if not force:
        cooldown_state = _public_web_refresh_cooldown_state(project_root)
        if bool(cooldown_state.get("active")):
            return {
                "status": "deferred",
                "reason": "cooldown_active",
                "status_path": cooldown_state.get("status_path"),
                "cooldown_sec": cooldown_state.get("cooldown_sec"),
                "retry_after_sec": cooldown_state.get("remaining_sec"),
            }
    public_api_base = (
        str(os.environ.get("KIWOM_PUBLIC_SCAN_REFRESH_API_BASE", "http://127.0.0.1:8100")).strip()
        or "http://127.0.0.1:8100"
    )
    command = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script_path),
        "-ProjectRoot",
        str(project_root),
        "-PublicApiBase",
        public_api_base,
    ]
    completed = subprocess.run(command, cwd=str(project_root), capture_output=True, text=True, timeout=180)
    if completed.returncode != 0:
        message = (completed.stderr or completed.stdout or "").strip() or f"exit_code={completed.returncode}"
        return {
            "status": "failed",
            "reason": message,
            "script_path": str(script_path),
            "api_base": public_api_base,
        }
    return {
        "status": "ok",
        "script_path": str(script_path),
        "api_base": public_api_base,
        "forced": bool(force),
    }


class _ExistingSessionOnlyKiwoomClient:
    def __init__(self, delegate: Any) -> None:
        self._delegate = delegate
        self._login_verified = False

    def ensure_login(self) -> None:
        if self._login_verified:
            return
        if not bool(self._delegate.is_connected()):
            raise RuntimeError("Existing Kiwoom session is not connected. Run account prepare before scanning.")
        self._login_verified = True

    def __getattr__(self, name: str) -> Any:
        return getattr(self._delegate, name)


def _normalized_live_sync_context(state: dict[str, Any] | None) -> dict[str, str | None]:
    if not isinstance(state, dict):
        return {"status": None, "at": None, "error": None}

    status = str(state.get("last_live_sync_status") or "").strip().upper()
    at = str(state.get("last_live_sync_at") or "").strip()
    error = str(state.get("last_live_sync_error") or "").strip()

    fallback_pairs = (
        ("last_holdings_sync_at", "last_holdings_sync_error"),
        ("last_live_positions_sync_at", "last_holdings_sync_error"),
        ("last_live_orders_sync_at", None),
        ("last_live_order_history_sync_at", None),
        ("last_live_chejan_sync_at", None),
    )
    for at_key, err_key in fallback_pairs:
        candidate_at = str(state.get(at_key) or "").strip()
        if not candidate_at:
            continue
        candidate_error = str(state.get(err_key) or "").strip() if err_key else ""
        if candidate_error:
            continue
        if not at:
            at = candidate_at
        if status in {"", "SYNCING", "ERROR"}:
            status = "OK"
        if not error:
            error = ""
        break

    return {
        "status": status or None,
        "at": at or None,
        "error": error or None,
    }


def _live_sync_context_is_fresh(sync_context: dict[str, Any] | None) -> bool:
    if not isinstance(sync_context, dict):
        return False
    status = str(sync_context.get("status") or "").strip().upper()
    if status == "ERROR":
        return False
    at = str(sync_context.get("at") or "").strip()
    if not at:
        return False
    live_sync_age = _age_minutes(at)
    if live_sync_age is None:
        return False
    max_live_sync_age = (_LIVE_SYNC_MIN_INTERVAL_SEC * 2.0) / 60.0
    return live_sync_age <= max_live_sync_age


def _shortterm_profile_requires_source_scan_refresh(
    profile: dict[str, Any] | None,
) -> bool:
    if not isinstance(profile, dict):
        return False
    current_pattern = profile.get("pattern_parameters")
    checked_in_pattern = build_default_shortterm_profile().get(
        "pattern_parameters"
    )
    return current_pattern != checked_in_pattern


def _resolve_cycle_live_sync_result(
    state: dict[str, Any] | None,
    result: dict[str, Any] | None,
    *,
    fallback_status: str,
    fallback_error: str | None = None,
    failure_status: str = "holdings_sync_failed",
    failure_error: str = "Live account synchronization failed.",
) -> dict[str, Any]:
    live_sync_result = result if isinstance(result, dict) else {}
    reason = str(live_sync_result.get("reason") or "").strip()
    sync_context = _normalized_live_sync_context(state)
    cached_status = str(sync_context.get("status") or "").strip() or fallback_status
    cached_error = str(sync_context.get("error") or "").strip() or fallback_error
    cached_fresh = _live_sync_context_is_fresh(sync_context)

    if bool(live_sync_result.get("ok")):
        if not bool(live_sync_result.get("skipped")):
            return {"ok_for_trading": True, "status": "holdings_synced", "error": None}
        if reason == "sync_recent":
            return {"ok_for_trading": True, "status": "live_sync_recent", "error": None}
        if reason == "sync_in_progress" and cached_fresh:
            return {"ok_for_trading": True, "status": cached_status or "OK", "error": None}
        return {"ok_for_trading": False, "status": cached_status, "error": cached_error}

    error = str(live_sync_result.get("error") or reason or failure_error).strip() or failure_error
    return {"ok_for_trading": False, "status": failure_status, "error": error}


def _normalize_symbol_code(value: Any) -> str:
    text = str(value or "").strip().upper()
    if text.startswith("A") and len(text) >= 7:
        text = text[1:]
    return text[-6:] if len(text) >= 6 else text


def _row_value(row: Any, key: str, default: Any = None) -> Any:
    if isinstance(row, dict):
        return row.get(key, default)
    return getattr(row, key, default)


def _row_trade_setup(row: Any) -> str:
    trade_plan = _row_value(row, "trade_plan")
    if isinstance(trade_plan, dict):
        return str(trade_plan.get("trade_setup") or "").lower()
    return str(getattr(trade_plan, "trade_setup", "") or "").lower()


def _select_targeted_daily_refresh_codes(
    *,
    provisional_recs: list[Any],
    positions: list[dict[str, Any]] | None,
    pending_orders: list[dict[str, Any]] | None,
    limit: int,
    preclose_mode: bool,
    per_group_sample: int = _CONTEXT_WATCH_GROUP_SAMPLE,
) -> list[str]:
    cap = max(0, int(limit or 0))
    if cap <= 0:
        return []
    codes: list[str] = []

    def add(code_value: Any) -> None:
        code = _normalize_symbol_code(code_value)
        if not code or code in codes or len(codes) >= cap:
            return
        codes.append(code)

    for row in positions or []:
        add(row.get("code") or row.get("symbol") or row.get("ticker"))
    for row in pending_orders or []:
        add(row.get("code") or row.get("symbol") or row.get("ticker"))

    rows = [row for row in provisional_recs or [] if _normalize_symbol_code(_row_value(row, "code"))]
    bullish_rows = [
        row
        for row in rows
        if str(_row_value(row, "signal_state", "") or "") == "BULLISH_CANDIDATE"
    ]

    def total_key(row: Any) -> tuple[float, float, float, str]:
        return (
            -float(_safe_number(_row_value(row, "total_score"), 4) or 0.0),
            -float(_safe_number(_row_value(row, "rs_score"), 4) or 0.0),
            -float(_safe_number(_row_value(row, "quality_score"), 4) or 0.0),
            str(_row_value(row, "code") or ""),
        )

    if preclose_mode:
        preclose_rows = sorted(
            [
                row
                for row in bullish_rows
                if _row_trade_setup(row) == "pullback"
            ],
            key=lambda row: (
                -float(_safe_number(_row_value(row, "preclose_entry_score"), 4) or 0.0),
                *total_key(row),
            ),
        )
        for row in preclose_rows:
            add(_row_value(row, "code"))

    grouped: dict[str, list[Any]] = {}
    for row in bullish_rows:
        group = str(_row_value(row, "group_key", "UNSET") or "UNSET").strip() or "UNSET"
        grouped.setdefault(group, []).append(row)
    group_leaders: list[Any] = []
    for group_rows in grouped.values():
        group_leaders.extend(sorted(group_rows, key=total_key)[: max(1, int(per_group_sample or 1))])
    for row in sorted(group_leaders, key=total_key):
        add(_row_value(row, "code"))

    for row in sorted(bullish_rows, key=total_key):
        add(_row_value(row, "code"))

    return codes


def _select_preclose_rerank_universe_codes(provisional_recs: list[Any]) -> list[str]:
    eligible: list[Any] = []
    for row in provisional_recs or []:
        code = _normalize_symbol_code(_row_value(row, "code"))
        if not code or str(_row_value(row, "signal_state", "") or "") != "BULLISH_CANDIDATE":
            continue
        trade_plan = _row_value(row, "trade_plan")
        if isinstance(trade_plan, dict):
            plan = trade_plan
        else:
            plan = {
                "trade_setup": getattr(trade_plan, "trade_setup", None),
                "entry_min": getattr(trade_plan, "entry_min", None),
                "entry_max": getattr(trade_plan, "entry_max", None),
                "stop_loss": getattr(trade_plan, "stop_loss", None),
                "target_1": getattr(trade_plan, "target_1", None),
            }
        if str(plan.get("trade_setup") or "").strip().lower() not in {"pullback", "breakout", "rebound"}:
            continue
        if any(_safe_number(plan.get(field), 4) in {None, 0.0} for field in ("entry_min", "entry_max", "stop_loss", "target_1")):
            continue
        eligible.append(row)
    eligible.sort(
        key=lambda row: (
            -float(_safe_number(_row_value(row, "preclose_entry_score"), 4) or 0.0),
            -float(_safe_number(_row_value(row, "total_score"), 4) or 0.0),
            -float(_safe_number(_row_value(row, "rs_score"), 4) or 0.0),
            _normalize_symbol_code(_row_value(row, "code")),
        )
    )
    return list(
        dict.fromkeys(
            _normalize_symbol_code(_row_value(row, "code")) for row in eligible
        )
    )


def _preclose_quote_batch_size() -> int:
    configured = max(
        0,
        int(
            _env_int(
                "KIWOM_PRECLOSE_INTRADAY_PRICE_LIMIT",
                DEFAULT_QUOTE_BATCH_SIZE,
            )
        ),
    )
    return min(configured, DEFAULT_QUOTE_BATCH_SIZE)


def _code_membership_fingerprint(codes: list[str]) -> str:
    normalized = sorted(
        {
            _normalize_symbol_code(code)
            for code in codes
            if _normalize_symbol_code(code)
        }
    )
    return hashlib.sha256("\n".join(normalized).encode("ascii")).hexdigest()


def _preclose_order_trace(
    payload: dict[str, Any] | None,
    *,
    now: datetime,
) -> dict[str, Any]:
    source = dict(payload or {})
    source_session = str(
        source.get("session_date") or source.get("started_at") or ""
    )[:10]
    if source_session != now.date().isoformat():
        return {
            "order_attempt_codes": [],
            "order_attempt_groups": [],
            "order_attempt_count": 0,
            "order_accepted_count": 0,
            "order_ids": [],
        }
    attempt_codes = list(
        dict.fromkeys(
            str(code or "").strip().upper()
            for code in list(source.get("order_attempt_codes") or [])
            if str(code or "").strip()
        )
    )
    return {
        "order_attempt_codes": attempt_codes,
        "order_attempt_groups": list(
            dict.fromkeys(
                str(group or "").strip()
                for group in list(source.get("order_attempt_groups") or [])
                if str(group or "").strip()
            )
        ),
        "order_attempt_count": len(attempt_codes),
        "order_accepted_count": int(source.get("order_accepted_count") or 0),
        "order_ids": list(
            dict.fromkeys(
                str(value).strip()
                for value in list(source.get("order_ids") or [])
                if str(value or "").strip()
            )
        ),
    }


def _preserve_preclose_order_trace(
    payload: dict[str, Any],
    *,
    previous: dict[str, Any] | None,
    now: datetime,
) -> dict[str, Any]:
    result = dict(payload)
    previous_trace = _preclose_order_trace(previous, now=now)
    current_trace = _preclose_order_trace(result, now=now)
    attempt_codes = list(
        dict.fromkeys(
            list(previous_trace["order_attempt_codes"])
            + list(current_trace["order_attempt_codes"])
        )
    )
    attempt_groups = list(
        dict.fromkeys(
            list(previous_trace["order_attempt_groups"])
            + list(current_trace["order_attempt_groups"])
        )
    )
    result.update(
        {
            "session_date": now.date().isoformat(),
            "order_attempt_codes": attempt_codes,
            "order_attempt_groups": attempt_groups,
            "order_attempt_count": len(attempt_codes),
            "order_accepted_count": max(
                int(previous_trace["order_accepted_count"]),
                int(current_trace["order_accepted_count"]),
            ),
            "order_ids": list(
                dict.fromkeys(
                    list(previous_trace["order_ids"])
                    + list(current_trace["order_ids"])
                )
            ),
        }
    )
    return result


def _preclose_attempt_identity(item: dict[str, Any]) -> tuple[str, str]:
    code = str(item.get("code") or "").strip().upper()
    group = str(item.get("group_key") or "").strip() or code
    return code, group


def _preclose_candidate_not_attempted(
    item: dict[str, Any],
    *,
    attempted_codes: set[str],
    attempted_groups: set[str],
) -> bool:
    code, group = _preclose_attempt_identity(item)
    return code not in attempted_codes and group not in attempted_groups


def _position_label(row: dict[str, Any]) -> str:
    code = _normalize_symbol_code(row.get("code") or row.get("symbol") or row.get("ticker")) or "UNKNOWN"
    name = str(row.get("name") or "").strip()
    return f"{code}({name})" if name else code


def _is_auto_managed_position(row: dict[str, Any]) -> bool:
    group_key = str(row.get("group_key") or "").strip()
    if group_key:
        return True
    last_action = str(row.get("last_action") or "").strip().upper()
    return last_action in _AUTO_MANAGED_POSITION_ACTIONS


def _first_present(*values: Any) -> Any:
    for value in values:
        if isinstance(value, str):
            if value.strip():
                return value.strip()
            continue
        if value is not None:
            return value
    return None


def _latest_engine_buy_orders_by_code(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for row in reversed(list(rows or [])):
        if str(row.get("action") or "").upper() != "BUY":
            continue
        code = _normalize_symbol_code(row.get("code"))
        if not code or code in latest:
            continue
        latest[code] = dict(row)
    return latest


def _strategy_context_order_rows(order_store: Any) -> list[dict[str, Any]]:
    if hasattr(order_store, "list_all"):
        try:
            return list(order_store.list_all() or [])
        except Exception:
            pass
    return list(order_store.list_recent(5000) or [])


def _legacy_shortterm_scope_from_sources(
    *,
    prev: dict[str, Any] | None = None,
    buy_order: dict[str, Any] | None = None,
    candidate_seed: dict[str, Any] | None = None,
) -> str | None:
    explicit_scope = normalize_strategy_scope(
        _first_present(
            (prev or {}).get("strategy_scope"),
            (buy_order or {}).get("strategy_scope"),
            (candidate_seed or {}).get("strategy_scope"),
        )
    )
    if explicit_scope:
        return explicit_scope
    if any(
        str(_first_present((source or {}).get("engine_id"), (source or {}).get("scenario_id")) or "").strip()
        for source in (prev, buy_order, candidate_seed)
        if isinstance(source, dict)
    ):
        return None
    buy_reason = str((buy_order or {}).get("reason") or "").strip().lower()
    if buy_reason == "rule_engine_buy":
        return SHORTTERM_STRATEGY_SCOPE
    return None


def _order_requested_qty(row: dict[str, Any] | None) -> int:
    if not isinstance(row, dict):
        return 0
    return _safe_int(row.get("order_qty", row.get("qty")), 0)


def _order_remaining_qty(row: dict[str, Any] | None) -> int:
    if not isinstance(row, dict):
        return 0
    return _safe_int(row.get("remaining_qty", row.get("unfilled_qty", row.get("qty_remaining"))), 0)


def _order_price(row: dict[str, Any] | None) -> float:
    if not isinstance(row, dict):
        return 0.0
    return float(_safe_number(row.get("submitted_price", row.get("price", row.get("fill_price"))), 4) or 0.0)


def _holding_qty(row: dict[str, Any] | None) -> int:
    if not isinstance(row, dict):
        return 0
    return _safe_int(row.get("qty"), 0)


def _holding_price(row: dict[str, Any] | None) -> float:
    if not isinstance(row, dict):
        return 0.0
    return float(_safe_number(row.get("avg_price", row.get("current_price")), 4) or 0.0)


def _under_minimum_partial_fill_context(
    *,
    holding: dict[str, Any],
    buy_order: dict[str, Any] | None,
    minimum_order_notional_krw: float,
) -> dict[str, Any] | None:
    if not isinstance(buy_order, dict) or not buy_order:
        return None
    if str(buy_order.get("reason") or "").strip() != "rule_engine_buy":
        return None
    minimum_notional = float(minimum_order_notional_krw or 0.0)
    if minimum_notional <= 0.0:
        return None

    requested_qty = _order_requested_qty(buy_order)
    remaining_qty = _order_remaining_qty(buy_order)
    submitted_price = _order_price(buy_order)
    filled_qty = _holding_qty(holding)
    fill_price = _holding_price(holding)
    submitted_notional = float(requested_qty) * float(submitted_price)
    filled_notional = float(filled_qty) * float(fill_price)
    if requested_qty <= 0 or filled_qty <= 0:
        return None
    if submitted_notional < minimum_notional:
        return None
    if filled_qty >= requested_qty:
        return None
    if remaining_qty > 0 or _is_working_open_order(buy_order):
        return None
    if filled_notional >= minimum_notional:
        return None

    return {
        "partial_fill_below_minimum_notional": True,
        "partial_fill_cleanup_required": True,
        "partial_fill_guard_reason": "under_minimum_partial_fill",
        "minimum_order_notional_krw": round(minimum_notional, 4),
        "submitted_buy_qty": int(requested_qty),
        "filled_buy_qty": int(filled_qty),
        "remaining_buy_qty": max(0, int(requested_qty) - int(filled_qty)),
        "submitted_buy_notional": round(submitted_notional, 4),
        "filled_buy_notional": round(filled_notional, 4),
    }


def _candidate_strategy_by_code(candidate_snapshot: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if not isinstance(candidate_snapshot, dict):
        return {}

    mapped: dict[str, dict[str, Any]] = {}
    for item in list(candidate_snapshot.get("candidates") or []):
        if not isinstance(item, dict):
            continue
        code = _normalize_symbol_code(item.get("code"))
        if not code:
            continue
        trade_plan = item.get("trade_plan") if isinstance(item.get("trade_plan"), dict) else {}
        mapped[code] = {
            "group_key": _first_present(item.get("group_key")),
            "stop_loss": _first_present(item.get("stop_loss"), trade_plan.get("stop_loss")),
            "target_1": _first_present(item.get("target_1"), trade_plan.get("target_1")),
            "target_2": _first_present(item.get("target_2"), trade_plan.get("target_2")),
            "partial_taken": False,
            "atr": _first_present(item.get("atr")),
            "trade_setup": _first_present(item.get("trade_setup"), trade_plan.get("trade_setup")),
            "strategy_scope": _first_present(item.get("strategy_scope")),
            "engine_id": _first_present(item.get("engine_id")),
            "scenario_id": _first_present(item.get("scenario_id")),
            "target_weight_pct": _first_present(item.get("target_weight_pct")),
        }
    return mapped


def _trade_setup_priority(value: Any) -> int:
    trade_setup = str(value or "").strip().lower()
    if trade_setup == "pullback":
        return 0
    if trade_setup == "breakout":
        return 1
    if trade_setup == "rebound":
        return 2
    return 3


def _trade_plan_to_dict(trade_plan: Any | None) -> dict[str, Any] | None:
    if trade_plan is None:
        return None
    return {
        "trade_side": getattr(trade_plan, "trade_side", None),
        "trade_setup": getattr(trade_plan, "trade_setup", None),
        "entry_min": _safe_number(getattr(trade_plan, "entry_min", None), 2),
        "entry_max": _safe_number(getattr(trade_plan, "entry_max", None), 2),
        "stop_loss": _safe_number(getattr(trade_plan, "stop_loss", None), 2),
        "target_1": _safe_number(getattr(trade_plan, "target_1", None), 2),
        "target_2": _safe_number(getattr(trade_plan, "target_2", None), 2),
        "risk_reward_1": _safe_number(getattr(trade_plan, "risk_reward_1", None), 2),
        "risk_reward_2": _safe_number(getattr(trade_plan, "risk_reward_2", None), 2),
        "suggested_position_pct": _safe_number(getattr(trade_plan, "suggested_position_pct", None), 2),
        "execution_status": getattr(trade_plan, "execution_status", None),
        "execution_reason": getattr(trade_plan, "execution_reason", None),
        "warning_text": getattr(trade_plan, "warning_text", None),
    }


def _recommendation_to_dict(row: Any) -> dict[str, Any]:
    trade_plan = getattr(row, "trade_plan", None)
    return {
        "rank": getattr(row, "rank", 0),
        "code": getattr(row, "code", ""),
        "name": getattr(row, "name", ""),
        "group_key": getattr(row, "group_key", ""),
        "signal_state": getattr(row, "signal_state", ""),
        "pattern_name": getattr(row, "pattern_name", ""),
        "pattern_score": _safe_number(getattr(row, "pattern_score", None), 2),
        "rs_score": _safe_number(getattr(row, "rs_score", None), 2),
        "lead_lag_score": _safe_number(
            getattr(row, "lead_lag_score", getattr(row, "rs_score", None)), 2
        ),
        "lead_lag_correlation": _safe_number(getattr(row, "lead_lag_correlation", None)),
        "chart_type_score": _safe_number(getattr(row, "chart_type_score", None), 2),
        "trend_structure_score": _safe_number(
            getattr(row, "trend_structure_score", None), 2
        ),
        "quality_score": _safe_number(getattr(row, "quality_score", None), 2),
        "short_sale_risk_score": _safe_number(getattr(row, "short_sale_risk_score", None), 2),
        "loan_risk_score": _safe_number(getattr(row, "loan_risk_score", None), 2),
        "anomaly_risk_score": _safe_number(getattr(row, "anomaly_risk_score", None), 2),
        "anomaly_risk_coverage_ratio": _safe_number(getattr(row, "anomaly_risk_coverage_ratio", None), 4),
        "anomaly_risk_confidence": getattr(row, "anomaly_risk_confidence", None),
        "anomaly_risk_penalty": _safe_number(getattr(row, "anomaly_risk_penalty", None), 2),
        "anomaly_risk_flags": list(getattr(row, "anomaly_risk_flags", []) or []),
        "short_trade_ratio": _safe_number(getattr(row, "short_trade_ratio", None), 2),
        "short_trade_ratio_5d": _safe_number(getattr(row, "short_trade_ratio_5d", None), 2),
        "short_trade_ratio_20d": _safe_number(getattr(row, "short_trade_ratio_20d", None), 2),
        "short_trade_qty": getattr(row, "short_trade_qty", None),
        "short_trade_qty_5d": getattr(row, "short_trade_qty_5d", None),
        "short_trade_qty_20d": getattr(row, "short_trade_qty_20d", None),
        "short_trade_value_krw": _safe_number(getattr(row, "short_trade_value_krw", None), 0),
        "short_trade_value_ratio": _safe_number(getattr(row, "short_trade_value_ratio", None), 2),
        "short_trade_value_40d_avg_krw": _safe_number(getattr(row, "short_trade_value_40d_avg_krw", None), 0),
        "short_trade_value_40d_multiple": _safe_number(getattr(row, "short_trade_value_40d_multiple", None), 2),
        "short_avg_price_krw": _safe_number(getattr(row, "short_avg_price_krw", None), 0),
        "net_short_balance_ratio": _safe_number(getattr(row, "net_short_balance_ratio", None), 4),
        "net_short_balance_change_5d_pct": _safe_number(getattr(row, "net_short_balance_change_5d_pct", None), 2),
        "net_short_as_of_date": getattr(row, "net_short_as_of_date", None),
        "loan_balance": getattr(row, "loan_balance", None),
        "loan_change_5d_pct": _safe_number(getattr(row, "loan_change_5d_pct", None), 2),
        "short_component_status": getattr(row, "short_component_status", None),
        "net_short_component_status": getattr(row, "net_short_component_status", None),
        "loan_component_status": getattr(row, "loan_component_status", None),
        "anomaly_as_of_date": getattr(row, "anomaly_as_of_date", None),
        "anomaly_risk_scoring_version": getattr(row, "anomaly_risk_scoring_version", None),
        "total_score": _safe_number(getattr(row, "total_score", None), 2),
        "reason": getattr(row, "reason", ""),
        "trade_plan": _trade_plan_to_dict(trade_plan),
    }


def _candidate_block_reason(
    row: Any,
    *,
    minimum_total_score: float = 55.0,
    minimum_risk_reward: float = 1.5,
) -> str | None:
    trade_plan = getattr(row, "trade_plan", None)
    trade_setup = str(getattr(trade_plan, "trade_setup", "none") or "none")
    execution_status = str(getattr(trade_plan, "execution_status", "wait") or "wait")
    pattern_name = str(getattr(row, "pattern_name", "") or "")
    signal_state = str(getattr(row, "signal_state", "") or "")
    total_score = _safe_number(getattr(row, "total_score", None), 2) or 0.0
    risk_reward_1 = _safe_number(getattr(trade_plan, "risk_reward_1", None), 2)

    if signal_state != "BULLISH_CANDIDATE":
        return "bullish signal only"
    if trade_setup not in {"pullback", "breakout", "rebound"}:
        return "unsupported trade setup"
    if execution_status not in {"now", "wait"}:
        return "execution status blocked"
    if total_score < float(minimum_total_score):
        return "score below threshold"
    if (
        risk_reward_1 is None
        or risk_reward_1 < float(minimum_risk_reward)
    ):
        return "risk/reward below threshold"
    if pattern_name == "EXTENDED":
        return "extended pattern blocked"
    return None


def _derive_snapshot_price(row: Any) -> float | None:
    ma20 = getattr(row, "ma20", None)
    gap20 = getattr(row, "gap20", None)
    if ma20 is None or gap20 is None:
        trade_plan = getattr(row, "trade_plan", None)
        entry_min = _safe_number(getattr(trade_plan, "entry_min", None), 2)
        entry_max = _safe_number(getattr(trade_plan, "entry_max", None), 2)
        if entry_min is not None and entry_max is not None:
            return round((entry_min + entry_max) / 2.0, 2)
        if entry_min is not None:
            return entry_min
        if entry_max is not None:
            return entry_max
        return None
    try:
        return float(ma20) * (1.0 + float(gap20) / 100.0)
    except Exception:
        return None


def _autotrade_candidate_to_dict(
    row: Any,
    *,
    snapshot_scanned_at: str | None = None,
    snapshot_built_at: str | None = None,
    minimum_total_score: float = 55.0,
    minimum_risk_reward: float = 1.5,
    wait_now_tolerance_pct: float = 0.0,
) -> dict[str, Any]:
    trade_plan = getattr(row, "trade_plan", None)
    current_price = _safe_number(_derive_snapshot_price(row), 2)
    entry_min = _safe_number(getattr(trade_plan, "entry_min", None), 2)
    entry_max = _safe_number(getattr(trade_plan, "entry_max", None), 2)
    entry_mid = None
    if entry_min is not None and entry_max is not None:
        entry_mid = round((entry_min + entry_max) / 2.0, 2)
    elif entry_min is not None:
        entry_mid = entry_min
    elif entry_max is not None:
        entry_mid = entry_max
    stop_loss = _safe_number(getattr(trade_plan, "stop_loss", None), 2)
    stop_width_pct = None
    anchor_price = entry_mid or current_price
    if anchor_price is not None and stop_loss is not None:
        stop_width_pct = _safe_number(compute_stop_width_pct(current_price=float(anchor_price), stop_loss=float(stop_loss)), 4)
    entry_window_pct = None
    if entry_min is not None and entry_max is not None and entry_mid not in (None, 0):
        entry_window_pct = _safe_number(((entry_max - entry_min) / entry_mid) * 100.0, 4)
    suggested_position_pct = _safe_number(getattr(trade_plan, "suggested_position_pct", None), 2)
    candidate = AutoTradeCandidateView(
        code=getattr(row, "code", ""),
        name=getattr(row, "name", ""),
        group_key=getattr(row, "group_key", ""),
        signal_state=getattr(row, "signal_state", ""),
        pattern_name=getattr(row, "pattern_name", ""),
        total_score=_safe_number(getattr(row, "total_score", None), 2) or 0.0,
        rs_score=_safe_number(getattr(row, "rs_score", None), 2) or 0.0,
        quality_score=_safe_number(getattr(row, "quality_score", None), 2) or 0.0,
        lead_lag_score=_safe_number(
            getattr(row, "lead_lag_score", getattr(row, "rs_score", None)), 2
        ) or 0.0,
        chart_type_score=_safe_number(getattr(row, "chart_type_score", None), 2) or 0.0,
        trend_structure_score=_safe_number(
            getattr(row, "trend_structure_score", None), 2
        ) or 0.0,
        pattern_score=_safe_number(getattr(row, "pattern_score", None), 2),
        bullish_score=_safe_number(getattr(row, "bullish_score", None), 2),
        bearish_score=_safe_number(getattr(row, "bearish_score", None), 2),
        breakdown_score=_safe_number(getattr(row, "breakdown_score", None), 2),
        trade_setup=str(getattr(trade_plan, "trade_setup", "none") or "none"),
        execution_status=str(getattr(trade_plan, "execution_status", "wait") or "wait"),
        entry_min=entry_min,
        entry_max=entry_max,
        stop_loss=stop_loss,
        target_1=_safe_number(getattr(trade_plan, "target_1", None), 2),
        target_2=_safe_number(getattr(trade_plan, "target_2", None), 2),
        risk_reward_1=_safe_number(getattr(trade_plan, "risk_reward_1", None), 2),
        risk_reward_2=_safe_number(getattr(trade_plan, "risk_reward_2", None), 2),
        suggested_position_pct=suggested_position_pct,
        atr=_safe_number(getattr(row, "atr", None), 2),
        gap20=_safe_number(getattr(row, "gap20", None), 2),
        gap60=_safe_number(getattr(row, "gap60", None), 2),
        vol_ratio=_safe_number(getattr(row, "vol_ratio", None), 2),
        box_upper=_safe_number(getattr(row, "box_upper", None), 2),
        box_lower=_safe_number(getattr(row, "box_lower", None), 2),
        box_status=getattr(row, "box_status", None),
        pullback20=_safe_number(getattr(row, "pullback20", None), 2),
        rebound20=_safe_number(getattr(row, "rebound20", None), 2),
        group_leader_weakness_score=_safe_number(getattr(row, "group_leader_weakness_score", None), 2),
        group_breadth_weakness_score=_safe_number(getattr(row, "group_breadth_weakness_score", None), 2),
        market_risk_off_score=_safe_number(getattr(row, "market_risk_off_score", None), 2),
        context_weakening_score=_safe_number(getattr(row, "context_weakening_score", None), 2),
        short_sale_risk_score=_safe_number(getattr(row, "short_sale_risk_score", None), 2),
        loan_risk_score=_safe_number(getattr(row, "loan_risk_score", None), 2),
        anomaly_risk_score=_safe_number(getattr(row, "anomaly_risk_score", None), 2),
        anomaly_risk_coverage_ratio=_safe_number(getattr(row, "anomaly_risk_coverage_ratio", None), 4),
        anomaly_risk_confidence=getattr(row, "anomaly_risk_confidence", None),
        anomaly_risk_penalty=_safe_number(getattr(row, "anomaly_risk_penalty", None), 2),
        anomaly_risk_flags=list(getattr(row, "anomaly_risk_flags", []) or []),
        short_trade_ratio=_safe_number(getattr(row, "short_trade_ratio", None), 2),
        short_trade_ratio_5d=_safe_number(getattr(row, "short_trade_ratio_5d", None), 2),
        short_trade_ratio_20d=_safe_number(getattr(row, "short_trade_ratio_20d", None), 2),
        short_trade_qty=getattr(row, "short_trade_qty", None),
        short_trade_qty_5d=getattr(row, "short_trade_qty_5d", None),
        short_trade_qty_20d=getattr(row, "short_trade_qty_20d", None),
        short_trade_value_krw=_safe_number(getattr(row, "short_trade_value_krw", None), 0),
        short_trade_value_ratio=_safe_number(getattr(row, "short_trade_value_ratio", None), 2),
        short_trade_value_40d_avg_krw=_safe_number(getattr(row, "short_trade_value_40d_avg_krw", None), 0),
        short_trade_value_40d_multiple=_safe_number(getattr(row, "short_trade_value_40d_multiple", None), 2),
        short_avg_price_krw=_safe_number(getattr(row, "short_avg_price_krw", None), 0),
        net_short_balance_ratio=_safe_number(getattr(row, "net_short_balance_ratio", None), 4),
        net_short_balance_change_5d_pct=_safe_number(getattr(row, "net_short_balance_change_5d_pct", None), 2),
        net_short_as_of_date=getattr(row, "net_short_as_of_date", None),
        loan_balance=getattr(row, "loan_balance", None),
        loan_change_5d_pct=_safe_number(getattr(row, "loan_change_5d_pct", None), 2),
        short_component_status=getattr(row, "short_component_status", None),
        net_short_component_status=getattr(row, "net_short_component_status", None),
        loan_component_status=getattr(row, "loan_component_status", None),
        anomaly_as_of_date=getattr(row, "anomaly_as_of_date", None),
        anomaly_risk_scoring_version=getattr(row, "anomaly_risk_scoring_version", None),
        preclose_entry_score=_safe_number(getattr(row, "preclose_entry_score", None), 2),
        preclose_entry_ready=False,
        warning_text=str(getattr(trade_plan, "warning_text", "") or ""),
        block_reason=_candidate_block_reason(
            row,
            minimum_total_score=minimum_total_score,
            minimum_risk_reward=minimum_risk_reward,
        ),
        snapshot_price=current_price,
        current_price=current_price,
        latest_price=current_price,
        latest_price_time=_now_iso(),
        distance_to_entry_pct=_distance_to_entry_pct_v2(current_price=current_price, entry_min=entry_min, entry_max=entry_max),
        watch_level="NONE",
        watch_reason="",
        watch_interval_sec=None,
        last_checked_at=_now_iso(),
    )
    payload = asdict(candidate)
    payload["reason"] = getattr(row, "reason", "")
    payload["trade_plan"] = _trade_plan_to_dict(trade_plan)
    payload["pattern_name"] = getattr(row, "pattern_name", "")
    payload["watch_level"] = "NONE"
    payload["watch_reason"] = ""
    payload["watch_interval_sec"] = None
    payload["entry_mid"] = entry_mid
    payload["entry_window_pct"] = entry_window_pct
    payload["stop_width_pct"] = stop_width_pct
    payload["suggested_position_pct"] = suggested_position_pct
    payload["snapshot_scanned_at"] = getattr(row, "scanned_at", None)
    payload["snapshot_built_at"] = snapshot_built_at
    payload["preclose_rank"] = getattr(row, "preclose_rank", None)
    payload["preclose_price"] = _safe_number(getattr(row, "preclose_price", None), 4)
    payload["preclose_price_at"] = getattr(row, "preclose_price_at", None)
    payload["preclose_price_source"] = getattr(row, "preclose_price_source", None)
    payload["minimum_total_score"] = float(minimum_total_score)
    payload["minimum_risk_reward"] = float(minimum_risk_reward)
    payload["wait_now_tolerance_pct"] = max(
        0.0,
        float(wait_now_tolerance_pct),
    )
    payload["candidate_tier"] = "monitor" if payload.get("block_reason") is None else "blocked"
    return payload


def _distance_to_entry_pct_v2(*, current_price: float | None, entry_min: float | None, entry_max: float | None) -> float | None:
    if current_price is None or current_price <= 0 or entry_min is None or entry_max is None:
        return None
    if entry_min <= current_price <= entry_max:
        return 0.0
    target = entry_min if current_price < entry_min else entry_max
    return round(abs(float(current_price) - float(target)) / float(target) * 100.0, 4)


def _watch_interval_for_level(level: str) -> int | None:
    return {
        "FAST": 3,
        "MEDIUM": 10,
        "WATCH_EXIT": 10,
        "WATCH_TIGHT": 20,
        "SLOW": 30,
    }.get(level)


def _count_by_key(rows: list[dict[str, Any]], key: str, *, default: str = "UNKNOWN") -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        value = str(row.get(key) or default).strip() or default
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


def _gross_order_notional(row: dict[str, Any]) -> float:
    qty = _safe_int(row.get("qty", row.get("order_qty", 0)))
    price = _safe_number(row.get("price", row.get("submitted_price", row.get("fill_price"))), 4)
    if qty <= 0 or price is None or price <= 0:
        return 0.0
    return float(qty) * float(price)


def _is_active_gateway_intent_blocked_row(row: dict[str, Any]) -> bool:
    if str(row.get("status") or "").strip().upper() != "LIVE_SUBMIT_BLOCKED":
        return False
    metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    blockers = [
        str(blocker).strip().lower()
        for blocker in list(metadata.get("blockers") or [])
        if str(blocker).strip()
    ]
    return any(_ACTIVE_GATEWAY_INTENT_BLOCK_TEXT in blocker for blocker in blockers)


def _position_management_metrics(
    *,
    positions: list[dict[str, Any]],
    orders_today: list[dict[str, Any]],
    account_equity: float | None,
    now: datetime | None = None,
) -> dict[str, Any]:
    current = now or _now_kst()
    deployed_capital = 0.0
    winner_hold_minutes: list[float] = []
    residual_retention_values: list[float] = []

    for pos in positions:
        qty = _safe_int(pos.get("qty"), 0)
        avg_price = _safe_number(pos.get("avg_price"), 4) or 0.0
        if qty > 0 and avg_price > 0:
            deployed_capital += float(qty) * float(avg_price)

        current_price = _safe_number(pos.get("current_price"), 4)
        opened_at = _parse_iso_datetime(pos.get("opened_at"))
        if qty > 0 and avg_price > 0 and current_price is not None and current_price > avg_price and opened_at is not None:
            winner_hold_minutes.append(max(0.0, (current - opened_at).total_seconds() / 60.0))

        peak_qty = max(qty, _safe_int(pos.get("peak_qty"), qty))
        if bool(pos.get("partial_taken")) and peak_qty > 0:
            residual_retention_values.append(max(0.0, min(1.0, float(qty) / float(peak_qty))))

    realized_pnl_today = 0.0
    gross_turnover_today = 0.0
    blocked_active_sell_codes: set[str] = set()
    for row in orders_today:
        action = str(row.get("action") or "").strip().upper()
        if action in {"BUY", "SELL"}:
            gross_turnover_today += _gross_order_notional(row)
        realized_pnl_today += float(row.get("realized_pnl") or 0.0)
        if action == "SELL" and _is_active_gateway_intent_blocked_row(row):
            code = _normalize_symbol_code(row.get("code"))
            if code:
                blocked_active_sell_codes.add(code)

    equity_base = max(float(account_equity or 0.0), deployed_capital)
    deployed_ratio = None if equity_base <= 0 else deployed_capital / equity_base
    rotation_efficiency_pct = None if gross_turnover_today <= 0 else (realized_pnl_today / gross_turnover_today) * 100.0

    return {
        "total_deployed_capital": round(deployed_capital, 4),
        "total_deployed_ratio": round(deployed_ratio, 4) if deployed_ratio is not None else None,
        "winner_avg_hold_minutes": round(sum(winner_hold_minutes) / len(winner_hold_minutes), 2) if winner_hold_minutes else None,
        "winner_position_count": len(winner_hold_minutes),
        "residual_retention_ratio": round(sum(residual_retention_values) / len(residual_retention_values), 4)
        if residual_retention_values
        else None,
        "partial_residual_position_count": len(residual_retention_values),
        "gross_turnover_today": round(gross_turnover_today, 4),
        "realized_pnl_today": round(realized_pnl_today, 4),
        "rotation_efficiency_pct": round(rotation_efficiency_pct, 4) if rotation_efficiency_pct is not None else None,
        "blocked_active_sell_intent_count": len(blocked_active_sell_codes),
        "blocked_active_sell_codes": sorted(blocked_active_sell_codes),
    }


def _safe_list_recent_orders(order_store: Any, limit: int = 1000) -> list[dict[str, Any]]:
    if order_store is None or not hasattr(order_store, "list_recent"):
        return []
    try:
        rows = order_store.list_recent(limit)
    except Exception:
        return []
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict)]


def _safe_list_orders_for_date(order_store: Any, date_prefix: str) -> list[dict[str, Any]]:
    if order_store is None:
        return []
    if hasattr(order_store, "list_for_date"):
        try:
            rows = order_store.list_for_date(date_prefix)
        except Exception:
            rows = []
        if isinstance(rows, list):
            return [row for row in rows if isinstance(row, dict)]
    return [
        row
        for row in _safe_list_recent_orders(order_store, 5000)
        if str(row.get("ts") or "").startswith(date_prefix)
    ]


def _preclose_readiness_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    ready_count = 0
    ready_pullback_count = 0
    ready_actionable_count = 0
    scored_count = 0
    for row in list(rows or []):
        if not isinstance(row, dict):
            continue
        if row.get("preclose_entry_score") is not None:
            scored_count += 1
        ready = bool(row.get("preclose_entry_ready"))
        if not ready:
            continue
        ready_count += 1
        if str(row.get("trade_setup") or "").strip().lower() == "pullback":
            ready_pullback_count += 1
        runtime_status = str(row.get("runtime_execution_status") or row.get("execution_status") or "").strip().lower()
        if bool(row.get("actionable")) or (bool(row.get("preflight_ready")) and runtime_status == "now"):
            ready_actionable_count += 1
    return {
        "preclose_scored_count": scored_count,
        "preclose_ready_count": ready_count,
        "preclose_ready_pullback_count": ready_pullback_count,
        "preclose_ready_actionable_count": ready_actionable_count,
    }


def _dominant_share(counts: dict[str, int]) -> tuple[str | None, float]:
    if not counts:
        return None, 0.0
    name, count = max(counts.items(), key=lambda item: item[1])
    total = sum(int(value) for value in counts.values())
    if total <= 0:
        return None, 0.0
    return name, float(count) / float(total)


class WebShellService:
    def __init__(
        self,
        *,
        watchlist_store: WatchlistStore | None = None,
        position_service: PositionService | None = None,
        order_store: OrderStore | None = None,
        state_store: AutoTradeStateStore | None = None,
        client: KiwoomSessionPort | KiwoomClient | None = None,
        account_service: AccountService | None = None,
        risk_service: RiskService | None = None,
        broker_client: BrokerClient | None = None,
        execution_service: ExecutionService | None = None,
    ) -> None:
        self.watchlist_store = watchlist_store or WatchlistStore()
        self.position_service = position_service or PositionService()
        self.order_store = order_store or OrderStore()
        self.state_store = state_store or AutoTradeStateStore()
        self.client = ensure_kiwoom_session_port(client or KiwoomClient())
        self.session_port = self.client
        self.account_service = account_service or AccountService(self.client)
        self.risk_service = risk_service or RiskService()
        self.broker_client = broker_client or BrokerClient(
            mode=str(self.state_store.load().get("mode", "real") or "real"),
            client=self.client,
            account_context_provider=self._get_broker_account_context,
        )
        self.execution_service = execution_service or ExecutionService(
            position_service=self.position_service,
            risk_service=self.risk_service,
            broker_client=self.broker_client,
            order_store=self.order_store,
            state_store=self.state_store,
        )
        self._strategy_sell_services: tuple[ExecutionService, ...] = ()
        self._chart_exit_frame_time: datetime | None = None
        self._chart_exit_frames: dict[str, Any] = {}
        registry = getattr(self.client, "_strategy_registry", None)
        if (execution_service is None and isinstance(registry, dict)
            and registry.get("enabled") is True):
            instances = resolve_instances(registry)
            self.position_service.configure_strategy_instances(registry)
            # Keep legacy BUY keys and one account's settings/lifecycle unchanged.
            self._strategy_sell_services = tuple(ExecutionService(
                position_service=self.position_service, risk_service=self.risk_service,
                broker_client=self.broker_client, order_store=self.order_store,
                state_store=self.state_store, config=self.execution_service.config,
                clock=self.execution_service._clock, strategy_instance_id=instance.id,
                strategy_registry=registry,
                chart_frame_provider=self._chart_exit_frame if instance.is_chart else None,
                state_writer=self.execution_service._save_state,
            ) for instance in instances)
        self._chart_decision_worker = (
            chart_live_strategy.ChartDecisionWorker(
                root=Path(getattr(self.client, "project_root", chart_live_strategy.ROOT)))
            if any(service.is_chart_strategy for service in self._strategy_sell_services) else None
        )
        self._last_account_overview: dict[str, Any] | None = None
        self._last_account_error: str | None = None
        self._runtime_account_hint: str | None = None
        self._runtime_account_password: str | None = None
        self._runtime_credentials_updated_at: str | None = None
        self._runtime_task: asyncio.Task[Any] | None = None
        self._rest_live_start_confirmed_this_boot = False
        self._account_refresh_lock = threading.Lock()
        self._live_sync_lock = threading.Lock()
        self._account_bundle_service_lock = threading.Lock()
        self._account_bundle_service_proc: subprocess.Popen[str] | None = None
        self._account_bundle_service_stdout_queue: queue.Queue[str] = queue.Queue()
        self._account_bundle_service_stderr_lines: list[str] = []
        self._account_bundle_service_stdout_thread: threading.Thread | None = None
        self._account_bundle_service_stderr_thread: threading.Thread | None = None
        self._account_refresh_worker: threading.Thread | None = None
        self._account_refresh_started_at: str | None = None
        self._account_refresh_result_payload: dict[str, Any] | None = None
        self._account_auth_cache_payload: dict[str, Any] | None = None
        self._account_auth_cache_expires_at: float = 0.0
        self._autotrade_summary_cache_payload: dict[str, Any] | None = None
        self._autotrade_summary_cache_limit: int | None = None
        self._autotrade_summary_cache_expires_at: float = 0.0
        self._start_scan_refresh_lock = threading.Lock()
        self._candidate_snapshot_lock = threading.Lock()
        self._engine_start_lock = threading.Lock()
        self._gateway_buy_submit_lock = threading.Lock()
        self._gateway_buy_reservation_error: str | None = None
        self._runtime_profile_lock = threading.Lock()
        # Runtime risk/execution settings live in memory and must be restored
        # after every process restart even when today's profile is persisted.
        self._runtime_parameter_consumer_policy_id: str | None = None
        self._context_live_price_history: dict[str, deque[dict[str, Any]]] = {}

    def _chart_exit_frame(self, code: str, now: datetime) -> dict[str, Any] | None:
        if self._chart_exit_frame_time != now:
            self._chart_exit_frame_time = now
            self._chart_exit_frames = {}
            payload, error = chart_live_strategy.load_signals(
                now, root=Path(getattr(self.client, "project_root", chart_live_strategy.ROOT)),
                require_enabled=False,  # Existing holdings still need exits when new BUYs are off.
            )
            if error is None:
                self._chart_exit_frames = payload["frames"]
        return self._chart_exit_frames.get(code)

    def _monitor_cycle_sells(self, **kwargs: Any) -> list[dict[str, Any]]:
        services = getattr(self, "_strategy_sell_services", ())
        if not services:
            return self.execution_service.monitor_and_sell(**kwargs)
        actions = []
        for service in services:
            actions.extend(service.monitor_and_sell(**kwargs))
        return actions

    def _strategy_buy_services(self, *, chart: bool) -> tuple[ExecutionService, ...]:
        registry = getattr(getattr(self, "client", None), "_strategy_registry", None)
        if not isinstance(registry, dict) or registry.get("enabled") is not True:
            return ()
        enabled = {item.id for item in resolve_instances(registry) if item.new_buys and item.is_chart == chart}
        return tuple(service for service in getattr(self, "_strategy_sell_services", ())
                     if service.strategy_instance_id in enabled)

    def _chart_buy_service(self) -> ExecutionService | None:
        # Compatibility accessor for diagnostics; routing uses all consumers.
        return next(iter(self._strategy_buy_services(chart=True)), None)

    @staticmethod
    def _scoped_strategy_owner(owner) -> bool:
        return bool(owner and owner not in {LEGACY, "longterm"})

    def _chart_entry_watch(self, reference_candidates: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str | None]:
        services = self._strategy_buy_services(chart=True)
        if not services:
            return [], "strategy_disabled"
        now = _now_kst()
        config = self.risk_service.config
        start = config.buy_start_hour * 60 + config.buy_start_minute
        if not start <= now.hour * 60 + now.minute < start + 4:
            return [], "chart_opening_window_closed"
        payload, error = chart_live_strategy.load_signals(
            now, root=Path(getattr(self.client, "project_root", chart_live_strategy.ROOT)), require_enabled=False)
        if error:
            return [], error
        references = {row.get("code"): row for row in reference_candidates}
        source_rows = chart_live_strategy.watch_candidates(payload)
        rows = []
        for service in services:
            observed = [{**row, "engine_id": service.strategy_instance_id,
                         "entry_block_reason": service.strategy_instance.entry_block(row, check_reward=False)}
                        for row in source_rows]
            observed = self._record_entry_candidates(observed, owner=service.strategy_instance_id,
                context={"policy_id": payload.get("policy_id"), "calculation_id": payload.get("source_commit"),
                         "source_session_date": payload.get("as_of")})
            rows.extend(row for row in observed if not row.get("entry_block_reason"))
        if not rows:
            return [], None
        # Chart signals are independent of the legacy bullish filter. Read
        # shared metadata from the existing complete/partial scan owner.
        snapshot_path = self._active_runtime_snapshot_path(now=now)
        snapshot = (_load_runtime_partial_snapshot(snapshot_path)
                    if self._snapshot_source_kind(snapshot_path) == "runtime_partial"
                    else load_snapshot_json(snapshot_path))
        metadata = {item.code: item for item in getattr(snapshot, "items", [])}
        for row in rows:
            reference = references.get(row["code"], {})
            item = metadata.get(row["code"])
            row["group_key"] = str(reference.get("group_key") or getattr(item, "group_key", "") or "").strip()
            for key in ("market_risk_off_score", "group_breadth_weakness_score", "context_weakening_score"):
                row[key] = reference.get(key) if reference.get(key) is not None else getattr(item, key, None)
            # Completed-session validity comes from the sealed loader; freshness
            # here is the actual worker heartbeat, never a fabricated scan time.
            row["snapshot_scanned_at"] = payload["heartbeat_at"]
        return rows, None

    def _chart_cycle_entries(self, *, reference_candidates: list[dict[str, Any]],
                             price_map: dict[str, float], price_sources: dict[str, str],
                             mode: str, cash_balance: float, account_equity: float,
                             live_group_context: dict[str, Any] | None = None,
                             context_brake_enabled: bool = True,
                             ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str | None]:
        # Revalidate the seal/session/heartbeat after potentially slow quote IO.
        rows, error = self._chart_entry_watch(reference_candidates)
        accepted, skipped = [], []
        now = _now_kst()
        config = self.risk_service.config
        services = {service.strategy_instance_id: service for service in self._strategy_buy_services(chart=True)}
        for row in rows:
            service = services[row["engine_id"]]
            code = row["code"]
            price = price_map.get(code)
            quote_at = (getattr(self, "_last_live_quote_batch_metadata", {}).get("quoted_at_by_code") or {}).get(code)
            if not row["group_key"] or row["group_key"] in {"UNSET", "unknown"}:
                candidate, reason = None, "chart_group_mapping_missing"
            elif mode == "real" and price_sources.get(code) != "live":
                candidate, reason = None, "Live quote is required for real trading."
            elif mode == "real" and not chart_live_strategy.quote_is_fresh(quote_at, now):
                candidate, reason = None, "chart_live_quote_stale_or_missing"
            else:
                candidate, reason = chart_live_strategy.entry_candidate(
                    row, price, now,
                    entry_start_minute=config.buy_start_hour * 60 + config.buy_start_minute,
                    parameters=service.strategy_instance.parameters)
            if candidate is not None:
                reason = service.strategy_instance.entry_block(candidate)
                if reason:
                    candidate = None
            if candidate is None:
                self._record_entry_candidates([{**row, "entry_block_reason": reason}], owner=row["engine_id"])
                skipped.append({"code": code, "engine_id": row["engine_id"], "reason": reason})
                continue
            profile = self.risk_service.build_capital_profile(
                account_equity=account_equity, available_cash=cash_balance,
                current_price=price)
            candidate["suggested_position_pct"] = 100 * profile.position_pct_cap
            candidate["price_source"] = price_sources.get(code)
            candidate["quote_at"] = quote_at
            # Reuse only existing context brakes/size reductions. Their legacy
            # score adjustments must not become chart rank or entry geometry.
            context = self._apply_live_group_overlay({
                **candidate, "effective_current_price": price,
                "context_brake_enabled": context_brake_enabled,
                "trade_setup": {"breakout": "breakout", "reversal": "rebound",
                                "trend_pullback": "pullback"}[row["chart_signal"]["family"]],
            }, live_group_context=live_group_context)
            if self._runtime_execution_status(context) != "now":
                self._record_entry_candidates([{**row, "entry_block_reason":
                    context.get("group_live_block_reason") or "chart_context_brake"}], owner=row["engine_id"])
                skipped.append({"code": code, "engine_id": row["engine_id"],
                                "reason": context.get("group_live_block_reason") or "chart_context_brake"})
                continue
            candidate["suggested_position_pct"] = context["suggested_position_pct"]
            accepted.append(candidate)
        return accepted, skipped, error

    def _is_engine_active_state(self, state: str | None) -> bool:
        return str(state or "").upper() in _ACTIVE_ENGINE_STATES

    def _context_brake_enabled_from_state(self, state: dict[str, Any] | None) -> bool:
        if not isinstance(state, dict):
            return True
        return state.get("context_brake_enabled") is not False

    def _new_buys_paused_context(self, state: dict[str, Any] | None) -> tuple[bool, str]:
        if not isinstance(state, dict):
            return False, ""
        paused = bool(state.get("new_buys_paused") or state.get("sell_only"))
        reason = str(
            state.get("new_buys_paused_reason")
            or state.get("sell_only_reason")
            or ("new_buys_paused" if paused else "")
        ).strip()
        return paused, reason

    def _set_engine_state(self, state: str, **updates: Any) -> None:
        if hasattr(self.execution_service, "set_engine_state"):
            self.execution_service.set_engine_state(state)
        else:
            self._save_state_patch(engine_state=str(state or "").upper())
        for service in getattr(self, "_strategy_sell_services", ()):
            # One persistent writer; scoped consumers still need the same
            # in-memory lifecycle for evaluate_and_buy's active-engine check.
            service._engine_state = str(state or "").upper()
        if updates:
            self._save_state_patch(**updates)

    def _stop_requested_since(self, cycle_started_at: str | None) -> bool:
        if not cycle_started_at:
            return False
        state = self.state_store.load()
        stop_requested_at = _parse_iso_datetime(state.get("stop_requested_at"))
        cycle_started_dt = _parse_iso_datetime(cycle_started_at)
        if stop_requested_at and cycle_started_dt and stop_requested_at >= cycle_started_dt:
            return True
        current_engine_state = str(state.get("engine_state") or "").upper()
        if current_engine_state in {"STOPPING", "STOPPED"}:
            append_jsonl_debug(
                "autotrade_loop",
                "ignored_stop_state_without_current_request",
                {
                    "engine_state": current_engine_state,
                    "cycle_started_at": cycle_started_at,
                    "stop_requested_at": state.get("stop_requested_at"),
                },
            )
        return False

    def _finish_stopped_cycle(self, *, cycle_started_at: str, mode: str, reason: str = "stop_requested") -> dict[str, Any]:
        state = self.state_store.load()
        stop_requested_at = state.get("stop_requested_at")
        stop_requested_source = state.get("stop_requested_source")
        stop_requested_reason = state.get("stop_requested_reason")
        self.execution_service.stop()
        summary = {
            "ran": True,
            "cycle_at": _now_iso(),
            "mode": mode,
            "engine_state": "STOPPED",
            "reason": reason,
            "stop_requested_during_cycle": True,
            "stop_requested_at": stop_requested_at,
            "stop_requested_source": stop_requested_source,
            "stop_requested_reason": stop_requested_reason,
        }
        self._set_engine_state("STOPPED")
        self._save_state_patch(
            last_cycle_at=summary["cycle_at"],
            last_cycle_status="STOPPED",
            last_cycle_error=None,
            last_cycle_summary=summary,
            pause_reason=None,
        )
        append_jsonl_debug(
            "autotrade_loop",
            "cycle_stopped",
            {
                "mode": mode,
                "cycle_started_at": cycle_started_at,
                "reason": reason,
                "stop_requested_at": stop_requested_at,
                "stop_requested_source": stop_requested_source,
                "stop_requested_reason": stop_requested_reason,
            },
        )
        return summary

    def attach_runtime_loop(self) -> None:
        if self._runtime_task is not None and not self._runtime_task.done():
            return
        self._block_unconfirmed_rest_runtime()
        loop = asyncio.get_running_loop()
        self._runtime_task = loop.create_task(self._runtime_loop(), name="kiwoom-autotrade-loop")

    def _block_unconfirmed_rest_runtime(self) -> bool:
        state = self.state_store.load()
        engine_state = str(state.get("engine_state", "STOPPED")).upper()
        if not self._is_engine_active_state(engine_state):
            return False
        if self._execution_provider_source() != "kiwoom_rest":
            return False
        if bool(getattr(self, "_rest_live_start_confirmed_this_boot", False)):
            return False
        self.execution_service.stop()
        self._save_state_patch(
            last_cycle_status="STOPPED",
            last_cycle_error=None,
            pause_reason="REST live runtime requires explicit confirm_live start after process boot.",
            start_requested_at=None,
        )
        return True

    async def shutdown_runtime_loop(self) -> None:
        task = self._runtime_task
        self._runtime_task = None
        self._stop_account_bundle_service()
        worker = getattr(self, "_chart_decision_worker", None)
        if worker is not None:
            worker.close()
        if task is None:
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    def _runtime_loop_delay(self, state: dict[str, Any], cycle_summary: dict[str, Any] | None = None) -> int:
        engine_state = str(state.get("engine_state", "STOPPED")).upper()
        if not self._is_engine_active_state(engine_state):
            return 1
        if engine_state != "PAUSED":
            mode = self._normalize_autotrade_mode(state.get("mode", "paper"))
            summary = cycle_summary if isinstance(cycle_summary, dict) else None
            pending_orders = int((summary or {}).get("pending_orders", state.get("pending_orders_count", 0)) or 0)
            positions_open = int((summary or {}).get("positions_open", state.get("positions_open", 0)) or 0)
            actionable_count = int((summary or {}).get("actionable_count", 0) or 0)
            buy_actions = len(list((summary or {}).get("buy_actions") or []))
            sell_actions = len(list((summary or {}).get("sell_actions") or []))
            if mode == "real" and pending_orders <= 0 and positions_open <= 0 and actionable_count <= 0 and buy_actions <= 0 and sell_actions <= 0:
                return int(_RUNNING_ENGINE_LOOP_INTERVAL_IDLE_SEC)
            return max(5, int(self.execution_service.config.monitor_interval_sec))

        pending_orders = int(state.get("pending_orders_count", 0) or 0)
        positions_open = int(state.get("positions_open", 0) or 0)
        if pending_orders > 0 or positions_open > 0:
            return int(_PAUSED_ENGINE_LOOP_INTERVAL_WITH_EXPOSURE_SEC)

        summary = cycle_summary if isinstance(cycle_summary, dict) else None
        live_sync_status = str((summary or {}).get("live_sync_status") or state.get("last_live_sync_status") or "").lower()
        if live_sync_status in {"account_sync_failed", "holdings_sync_failed", "error"}:
            return int(_PAUSED_ENGINE_LOOP_INTERVAL_WITH_EXPOSURE_SEC)

        return int(_PAUSED_ENGINE_LOOP_INTERVAL_SEC)

    async def _runtime_loop(self) -> None:
        while True:
            try:
                state = self.state_store.load()
                engine_state = str(state.get("engine_state", "STOPPED")).upper()
                if self._is_engine_active_state(engine_state) and self._block_unconfirmed_rest_runtime():
                    latest_state = self.state_store.load()
                    delay = self._runtime_loop_delay(latest_state)
                elif self._is_engine_active_state(engine_state):
                    summary = await asyncio.to_thread(self.run_autotrade_cycle)
                    latest_state = self.state_store.load()
                    delay = self._runtime_loop_delay(latest_state, summary if isinstance(summary, dict) else None)
                else:
                    delay = self._runtime_loop_delay(state)
            except Exception as exc:
                append_jsonl_debug("autotrade_loop", "cycle_failed", {"error": str(exc)})
                self._set_engine_state("ERROR")
                self._save_state_patch(
                    last_cycle_at=_now_iso(),
                    last_cycle_status="ERROR",
                    last_cycle_error=str(exc),
                )
                delay = 3
            await asyncio.sleep(delay)

    def _save_state_patch(self, **updates: Any) -> dict[str, Any]:
        update = getattr(self.state_store, "update", None)
        if callable(update):
            state = update(updates)
        else:
            state = self.state_store.load()
            state.update(updates)
            self.state_store.save(state)
        self._invalidate_autotrade_summary_cache()
        return state

    def _cached_account_payload(self) -> dict[str, Any] | None:
        memory_payload = dict(self._last_account_overview) if isinstance(self._last_account_overview, dict) else None
        state = self.state_store.load()
        cached = state.get("account_snapshot")
        state_payload = dict(cached) if isinstance(cached, dict) else None
        if memory_payload is not None and _financial_snapshot_ready(memory_payload):
            return memory_payload
        if state_payload is not None and _financial_snapshot_ready(state_payload):
            return state_payload
        return memory_payload or state_payload

    def _background_account_refresh_due(
        self,
        payload: dict[str, Any] | None,
        *,
        force: bool = False,
    ) -> bool:
        if force:
            return True
        if not isinstance(payload, dict):
            return True
        last_sync_at = payload.get("generated_at") or payload.get("last_account_sync_at")
        age_sec = None
        parsed = _parse_iso_datetime(last_sync_at)
        if parsed is not None:
            age_sec = max(0.0, (_now_kst() - parsed).total_seconds())
        if age_sec is None:
            return True
        if age_sec >= float(_ACCOUNT_OVERVIEW_REFRESH_MIN_INTERVAL_SEC):
            return True
        return False

    def _account_snapshot_matches_auth(
        self,
        auth_payload: dict[str, Any] | None,
        snapshot_payload: dict[str, Any] | None,
    ) -> bool:
        if not isinstance(auth_payload, dict) or not isinstance(snapshot_payload, dict):
            return False
        snapshot_ready = _financial_snapshot_ready(snapshot_payload)
        auth_status = str(auth_payload.get("auth_status") or "")
        if snapshot_ready and auth_status == "disconnected":
            resolved_account_no = str(
                snapshot_payload.get("resolved_account_no")
                or snapshot_payload.get("account_no")
                or ""
            ).strip()
            if not resolved_account_no:
                return False
            auth_hint = str(auth_payload.get("account_hint") or "").strip()
            snapshot_hint = str(snapshot_payload.get("account_hint") or "").strip()
            if auth_hint and snapshot_hint and auth_hint != snapshot_hint and auth_hint not in resolved_account_no:
                return False
            auth_credential = str(auth_payload.get("credential_source") or "").strip()
            snapshot_credential = str(snapshot_payload.get("credential_source") or "").strip()
            if auth_credential and snapshot_credential and auth_credential != snapshot_credential:
                return False
            return True
        checks = (
            "backend",
            "connected",
            "server_mode",
            "account_hint",
            "resolved_account_no",
            "password_configured",
            "credential_source",
            "runtime_credentials_active",
        )
        for key in checks:
            if auth_payload.get(key) != snapshot_payload.get(key):
                return False
        resolved_account_no = str(auth_payload.get("resolved_account_no") or "").strip()
        if not resolved_account_no:
            return False
        if str(auth_payload.get("auth_status") or "") == "disconnected":
            return False
        return True

    @staticmethod
    def _ready_account_payload(payload: dict[str, Any]) -> bool:
        if not bool(payload.get("connected")):
            return False
        if str(payload.get("auth_status") or "") != "ready":
            return False
        if not bool(payload.get("financial_snapshot_ready")):
            return False
        if str(payload.get("server_mode") or "") == "real" and not bool(payload.get("primary_connected")):
            return False
        return True

    @staticmethod
    def _normalize_ready_account_next_step(payload: dict[str, Any]) -> None:
        if not bool(payload.get("primary_connected")):
            return
        payload["primary_connection_required"] = False
        if WebShellService._ready_account_payload(payload) and not str(payload.get("last_error") or "").strip():
            payload["next_step"] = "Account session is ready."

    def _merge_current_auth_with_snapshot(
        self,
        auth_payload: dict[str, Any],
        snapshot_payload: dict[str, Any] | None,
    ) -> dict[str, Any]:
        if not self._account_snapshot_matches_auth(auth_payload, snapshot_payload):
            return dict(auth_payload)
        merged = dict(auth_payload)
        assert isinstance(snapshot_payload, dict)
        snapshot_ready = _financial_snapshot_ready(snapshot_payload)
        auth_disconnected = str(auth_payload.get("auth_status") or "") == "disconnected"
        if auth_disconnected and snapshot_ready:
            for key in (
                "backend",
                "connected",
                "server_gubun",
                "server_mode",
                "account_hint",
                "resolved_account_no",
                "accounts_total",
                "account_options",
                "password_configured",
                "credential_source",
                "runtime_credentials_active",
                "runtime_credentials_updated_at",
            ):
                value = snapshot_payload.get(key)
                if value is not None and value != "" and value != []:
                    merged[key] = value
            merged["primary_connected"] = bool(
                auth_payload.get("primary_connected")
                if auth_payload.get("primary_connected") is not None
                else snapshot_payload.get("primary_connected", False)
            )
            if not bool(merged.get("primary_connected")):
                merged["primary_connection_required"] = True
        for key in _ACCOUNT_FINANCIAL_KEYS:
            if snapshot_payload.get(key) is not None:
                merged[key] = snapshot_payload.get(key)
        for key in ("primary_connected", "primary_connection_required"):
            if key in snapshot_payload and key not in merged:
                merged[key] = snapshot_payload.get(key)
        if bool(merged.get("primary_connected")):
            merged["primary_connection_required"] = False
        if snapshot_ready and snapshot_payload.get("account_pipeline"):
            merged["account_pipeline"] = snapshot_payload.get("account_pipeline")
        if str(merged.get("server_mode") or "") == "real" and "primary_connected" not in auth_payload:
            merged["primary_connected"] = False
        for key in ("sync_errors", "account_pipeline", "next_step"):
            if not merged.get(key) and snapshot_payload.get(key):
                merged[key] = snapshot_payload.get(key)
        if not merged.get("last_error") and snapshot_payload.get("last_error"):
            merged["last_error"] = snapshot_payload.get("last_error")
        merged["financial_snapshot_ready"] = _financial_snapshot_ready(merged)
        if str(snapshot_payload.get("auth_status") or "") == "ready" or bool(merged["financial_snapshot_ready"]):
            merged["auth_status"] = "ready"
        elif str(snapshot_payload.get("auth_status") or "") == "error" and merged.get("last_error"):
            merged["auth_status"] = "error"
        if snapshot_ready and not bool(merged.get("primary_connected")):
            merged["primary_connection_required"] = True
            merged["next_step"] = (
                "Account/deposit inquiry is available from the helper session; "
                "reconnect the primary Kiwoom session before live autotrade."
            )
        else:
            self._normalize_ready_account_next_step(merged)
        return merged

    def _paper_cash_balance(self) -> float:
        state = self.state_store.load()
        try:
            return float(state.get("paper_cash_balance", _DEFAULT_PAPER_CASH) or _DEFAULT_PAPER_CASH)
        except (TypeError, ValueError):
            return _DEFAULT_PAPER_CASH

    def _candidate_namespace(self, payload: dict[str, Any]) -> Any:
        return SimpleNamespace(**payload)

    def _record_entry_candidates(self, rows, *, owner, context=None):
        from domains.execution.entry_evidence import EntryEvidenceStore, evidence_path, record_candidates
        from domains.longterm.entry_risk_policy import (
            ADJUSTED_DAILY_BASIS, NOT_FINAL_SOURCE_BAR, final_session_close, session_date)
        from scripts.market_data_lifecycle import latest_completed_session_date
        import pandas as pd
        order_path = Path(self.order_store.path)
        rows = [dict(row) for row in rows]
        for row in rows:
            source = session_date(row.get("price_as_of_date") or (row.get("chart_signal") or {}).get("signal_date")
                                  or (context or {}).get("source_session_date") or latest_completed_session_date(_now_kst()))
            row.setdefault("source_session_date", source)
            try:
                frame = pd.read_pickle(order_path.parent / "daily" / f"{row['code']}.pkl")
                # Only a settled close is an anchor. An intraday capture is
                # marked so the evening outcome run can confirm the final close.
                close = final_session_close(frame, source)
                if close is not None:
                    row.update(price_basis=ADJUSTED_DAILY_BASIS, source_close=close)
                    row.setdefault("close", close)
                else:
                    row.setdefault("price_basis_reason", NOT_FINAL_SOURCE_BAR)
            except (OSError, ValueError, TypeError, KeyError, EOFError):
                pass
        return record_candidates(EntryEvidenceStore(lambda: evidence_path(order_path.parent.parent,
            cache_root=order_path.parent)), rows, owner=owner, context=context, observed_at=_now_kst())

    def _available_cash_from_account(self, payload: dict[str, Any] | None) -> float:
        if not isinstance(payload, dict):
            return 0.0
        try:
            return float(payload.get("orderable_cash") or 0.0)
        except (TypeError, ValueError):
            return 0.0

    def _price_seed_from_positions(self) -> dict[str, float]:
        seeds: dict[str, float] = {}
        for pos in self.position_service.list_positions():
            code = str(pos.get("code") or "").upper()
            if not code:
                continue
            for key in ("current_price", "avg_price"):
                try:
                    value = float(pos.get(key) or 0.0)
                except (TypeError, ValueError):
                    value = 0.0
                if value > 0:
                    seeds[code] = value
                    break
        return seeds

    def _build_context_live_watch_set(
        self,
        *,
        candidates: list[dict[str, Any]] | None = None,
        positions: list[dict[str, Any]] | None = None,
        pending_orders: list[dict[str, Any]] | None = None,
        strategy_candidates: list[dict[str, Any]] | None = None,
        market_proxy_codes: list[str] | tuple[str, ...] | None = None,
        limit: int = _CONTEXT_WATCH_SET_LIMIT,
        per_group_sample: int = _CONTEXT_WATCH_GROUP_SAMPLE,
    ) -> dict[str, Any]:
        cap = max(1, int(limit or _CONTEXT_WATCH_SET_LIMIT))
        per_group = max(1, int(per_group_sample or _CONTEXT_WATCH_GROUP_SAMPLE))
        codes: list[str] = []
        categories: dict[str, str] = {}

        def add(code_value: Any, category: str) -> None:
            code = _normalize_symbol_code(code_value)
            if not code or code in categories or len(codes) >= cap:
                return
            codes.append(code)
            categories[code] = category

        for row in positions or []:
            add(row.get("code"), "position")
        for row in pending_orders or []:
            add(row.get("code"), "pending_order")

        for code in market_proxy_codes or _CONTEXT_MARKET_PROXY_CODES:
            add(code, "market_proxy")

        sorted_candidates = sorted(
            [item for item in candidates or [] if isinstance(item, dict)],
            key=lambda item: (
                0 if not str(item.get("block_reason") or "").strip() else 1,
                {
                    "now": 0,
                    "wait": 1,
                    "chase_forbidden": 2,
                }.get(
                    str(item.get("execution_status") or "").strip().lower(),
                    3,
                ),
                {
                    "pullback": 0,
                    "breakout": 1,
                    "rebound": 2,
                }.get(
                    str(item.get("trade_setup") or "").strip().lower(),
                    3,
                ),
                -float(_safe_number(item.get("total_score"), 4) or 0.0),
                -float(_safe_number(item.get("rs_score"), 4) or 0.0),
                -float(_safe_number(item.get("quality_score"), 4) or 0.0),
                str(item.get("code") or ""),
            ),
        )
        # Keep incomparable strategy ranks separate. Interleave their watch
        # lists within the existing cap, after holdings/pending/proxy priority.
        strategy_rows = list(strategy_candidates or [])
        for index in range(max(len(sorted_candidates), len(strategy_rows))):
            if index < len(sorted_candidates):
                add(sorted_candidates[index].get("code"), "candidate")
            if index < len(strategy_rows):
                add(strategy_rows[index].get("code"), "strategy_candidate")

        grouped: dict[str, list[dict[str, Any]]] = {}
        for item in sorted_candidates:
            group = str(item.get("group_key") or "UNSET").strip() or "UNSET"
            grouped.setdefault(group, []).append(item)
        for group_rows in grouped.values():
            leaders = sorted(
                group_rows,
                key=lambda item: (
                    -float(_safe_number(item.get("rs_score"), 4) or 0.0),
                    -float(_safe_number(item.get("total_score"), 4) or 0.0),
                    str(item.get("code") or ""),
                ),
            )
            for item in leaders[:per_group]:
                add(item.get("code"), "group_sample")

        mode = "LIMITED" if codes else "OFF"
        return {
            "generated_at": _now_iso(),
            "codes": codes,
            "count": len(codes),
            "limit": cap,
            "mode": mode,
            "categories": categories,
            "source": "positions_pending_candidates_group_samples_market",
            "group_sample_size": per_group,
            "market_proxy_codes": list(market_proxy_codes or _CONTEXT_MARKET_PROXY_CODES),
        }

    def _live_price_watch_codes(
        self,
        *,
        candidates: list[dict[str, Any]] | None = None,
        positions: list[dict[str, Any]] | None = None,
        pending_orders: list[dict[str, Any]] | None = None,
        limit: int = _LIVE_WATCH_SET_LIMIT,
    ) -> list[str]:
        return list(
            self._build_context_live_watch_set(
                candidates=candidates,
                positions=positions,
                pending_orders=pending_orders,
                limit=limit,
            ).get("codes")
            or []
        )

    def _context_feed_status(
        self,
        *,
        watch_set: dict[str, Any] | None,
        price_sources: dict[str, str] | None,
        snapshot_age_minutes: float | None,
        allow_live_prices: bool,
    ) -> dict[str, Any]:
        codes = [
            _normalize_symbol_code(code)
            for code in list((watch_set or {}).get("codes") or [])
            if _normalize_symbol_code(code)
        ]
        sources = price_sources or {}
        live_count = sum(1 for code in codes if str(sources.get(code) or "").lower() == "live")
        covered_count = sum(1 for code in codes if code in sources)
        category_by_code = dict((watch_set or {}).get("categories") or {})
        required_categories = {"position", "pending_order", "market_proxy"}
        required_codes = [
            code
            for code in codes
            if str(category_by_code.get(code) or "").strip().lower() in required_categories
        ]
        required_live_count = sum(
            1 for code in required_codes if str(sources.get(code) or "").lower() == "live"
        )
        required_missing_count = max(0, len(required_codes) - required_live_count)
        optional_count = max(0, len(codes) - len(required_codes))
        optional_live_count = max(0, live_count - required_live_count)
        optional_missing_count = max(0, optional_count - optional_live_count)
        optional_live_coverage_pct = (
            round(optional_live_count / optional_count * 100.0, 2)
            if optional_count
            else 100.0
        )
        if not codes:
            status = "OFF"
            reason = "No context watch symbols are registered."
        elif allow_live_prices and live_count == len(codes):
            status = "LIVE"
            reason = "All context watch symbols are using live quotes."
        elif (
            allow_live_prices
            and required_codes
            and required_missing_count == 0
            and optional_live_coverage_pct >= float(_CONTEXT_OPTIONAL_LIVE_COVERAGE_MIN_PCT)
            and live_count > 0
        ):
            status = "READY"
            reason = (
                "All position, pending-order, and market-proxy context quotes are live; "
                "one or more optional candidate samples are unavailable."
            )
        elif allow_live_prices and live_count > 0:
            status = "LIMITED"
            reason = "Only part of the context watch universe has live quotes."
        elif snapshot_age_minutes is not None and snapshot_age_minutes >= float(_SNAPSHOT_REFRESH_MINUTES):
            status = "STALE"
            reason = "Context watch symbols are falling back to stale snapshot prices."
        else:
            status = "OFF"
            reason = "Live context quotes are not enabled."
        return {
            "status": status,
            "reason": reason,
            "code_count": len(codes),
            "live_count": live_count,
            "covered_count": covered_count,
            "required_count": len(required_codes),
            "required_live_count": required_live_count,
            "required_missing_count": required_missing_count,
            "optional_count": optional_count,
            "optional_live_count": optional_live_count,
            "optional_missing_count": optional_missing_count,
            "optional_live_coverage_pct": optional_live_coverage_pct,
            "optional_live_coverage_min_pct": float(_CONTEXT_OPTIONAL_LIVE_COVERAGE_MIN_PCT),
            "snapshot_age_minutes": _safe_number(snapshot_age_minutes, 3),
        }

    def _record_context_live_prices(
        self,
        *,
        price_map: dict[str, float] | None,
        price_sources: dict[str, str] | None,
        recorded_at: datetime | None = None,
    ) -> dict[str, Any]:
        current = recorded_at or _now_kst()
        cutoff = current - timedelta(seconds=float(_CONTEXT_LIVE_HISTORY_WINDOW_SEC))
        updated = 0

        for raw_code, raw_price in (price_map or {}).items():
            code = _normalize_symbol_code(raw_code)
            if not code:
                continue
            if str((price_sources or {}).get(code) or "").lower() != "live":
                continue
            price = _safe_number(raw_price, 6)
            if price is None or price <= 0:
                continue

            history = self._context_live_price_history.setdefault(code, deque())
            if history and history[-1]["at"] == current:
                history[-1]["price"] = float(price)
            else:
                history.append({"at": current, "price": float(price)})
            while history and history[0]["at"] < cutoff:
                history.popleft()
            updated += 1

        stale_codes = [
            code
            for code, history in list(self._context_live_price_history.items())
            if not history or history[-1]["at"] < cutoff
        ]
        for code in stale_codes:
            self._context_live_price_history.pop(code, None)

        return {
            "updated_count": updated,
            "tracked_codes": len(self._context_live_price_history),
            "recorded_at": current.isoformat(timespec="seconds"),
        }

    def _recent_live_return_pct(
        self,
        code: Any,
        *,
        recorded_at: datetime | None = None,
        horizon_sec: int = _CONTEXT_LIVE_SIGNAL_WINDOW_SEC,
        min_baseline_sec: int = _CONTEXT_LIVE_MIN_BASELINE_SEC,
    ) -> float | None:
        normalized = _normalize_symbol_code(code)
        if not normalized:
            return None
        history = self._context_live_price_history.get(normalized)
        if not history or len(history) < 2:
            return None

        current = recorded_at or _now_kst()
        latest = history[-1]
        latest_at = latest.get("at")
        latest_price = _safe_number(latest.get("price"), 6)
        if not isinstance(latest_at, datetime) or latest_price is None or latest_price <= 0:
            return None
        if latest_at > current + timedelta(seconds=1):
            return None

        horizon_cutoff = current - timedelta(seconds=int(horizon_sec))
        baseline_cutoff = current - timedelta(seconds=int(min_baseline_sec))
        baseline: dict[str, Any] | None = None
        for entry in reversed(history):
            entry_at = entry.get("at")
            if not isinstance(entry_at, datetime):
                continue
            if entry_at <= baseline_cutoff:
                baseline = entry
                if entry_at <= horizon_cutoff:
                    break
        if baseline is None:
            oldest = history[0]
            oldest_at = oldest.get("at")
            if isinstance(oldest_at, datetime) and oldest_at <= baseline_cutoff:
                baseline = oldest
        if baseline is None:
            return None

        baseline_price = _safe_number(baseline.get("price"), 6)
        if baseline_price is None or baseline_price <= 0:
            return None
        return _safe_number(((float(latest_price) - float(baseline_price)) / float(baseline_price)) * 100.0, 4)

    def _build_context_symbol_meta(
        self,
        *,
        candidates: list[dict[str, Any]] | None = None,
        positions: list[dict[str, Any]] | None = None,
        pending_orders: list[dict[str, Any]] | None = None,
        market_proxy_codes: list[str] | tuple[str, ...] | None = None,
    ) -> dict[str, dict[str, Any]]:
        meta: dict[str, dict[str, Any]] = {}

        def ensure(code_value: Any) -> dict[str, Any] | None:
            code = _normalize_symbol_code(code_value)
            if not code:
                return None
            payload = meta.setdefault(
                code,
                {
                    "code": code,
                    "group_key": "",
                    "name": code,
                    "rs_score": 0.0,
                    "total_score": 0.0,
                    "categories": set(),
                },
            )
            return payload

        for row in candidates or []:
            payload = ensure(row.get("code"))
            if payload is None:
                continue
            payload["name"] = str(row.get("name") or payload["name"] or payload["code"])
            group_key = str(row.get("group_key") or "").strip()
            if group_key:
                payload["group_key"] = group_key
            payload["rs_score"] = float(_safe_number(row.get("rs_score"), 4) or payload["rs_score"] or 0.0)
            payload["total_score"] = float(_safe_number(row.get("total_score"), 4) or payload["total_score"] or 0.0)
            payload["categories"].add("candidate")

        for row in positions or []:
            payload = ensure(row.get("code"))
            if payload is None:
                continue
            group_key = str(row.get("group_key") or "").strip()
            if group_key and not payload.get("group_key"):
                payload["group_key"] = group_key
            payload["categories"].add("position")

        for row in pending_orders or []:
            payload = ensure(row.get("code"))
            if payload is None:
                continue
            group_key = str(row.get("group_key") or "").strip()
            if group_key and not payload.get("group_key"):
                payload["group_key"] = group_key
            payload["categories"].add("pending_order")

        for raw_code in market_proxy_codes or _CONTEXT_MARKET_PROXY_CODES:
            payload = ensure(raw_code)
            if payload is None:
                continue
            payload["group_key"] = "MARKET_PROXY"
            payload["categories"].add("market_proxy")

        return meta

    def _build_live_group_context(
        self,
        *,
        candidates: list[dict[str, Any]] | None = None,
        positions: list[dict[str, Any]] | None = None,
        pending_orders: list[dict[str, Any]] | None = None,
        watch_set: dict[str, Any] | None = None,
        price_sources: dict[str, str] | None = None,
        recorded_at: datetime | None = None,
    ) -> dict[str, Any]:
        current = recorded_at or _now_kst()
        watch_codes = [
            _normalize_symbol_code(code)
            for code in list((watch_set or {}).get("codes") or [])
            if _normalize_symbol_code(code)
        ]
        meta = self._build_context_symbol_meta(
            candidates=candidates,
            positions=positions,
            pending_orders=pending_orders,
            market_proxy_codes=(watch_set or {}).get("market_proxy_codes") or _CONTEXT_MARKET_PROXY_CODES,
        )
        returns_by_code: dict[str, float] = {}
        for code in watch_codes:
            if str((price_sources or {}).get(code) or "").lower() != "live":
                continue
            recent_return = self._recent_live_return_pct(code, recorded_at=current)
            if recent_return is None:
                continue
            returns_by_code[code] = float(recent_return)

        market_proxy_codes = [
            _normalize_symbol_code(code)
            for code in list((watch_set or {}).get("market_proxy_codes") or _CONTEXT_MARKET_PROXY_CODES)
            if _normalize_symbol_code(code)
        ]
        market_returns = [returns_by_code[code] for code in market_proxy_codes if code in returns_by_code]
        market_return_pct = _safe_number(sum(market_returns) / len(market_returns), 4) if market_returns else 0.0

        grouped_codes: dict[str, list[str]] = {}
        for code in watch_codes:
            group_key = str((meta.get(code) or {}).get("group_key") or "").strip()
            if not group_key or group_key == "MARKET_PROXY":
                continue
            grouped_codes.setdefault(group_key, []).append(code)

        groups: dict[str, dict[str, Any]] = {}
        for group_key, codes in grouped_codes.items():
            live_codes = [code for code in codes if code in returns_by_code]
            if len(live_codes) < int(_CONTEXT_LIVE_MIN_GROUP_LIVE_COUNT):
                groups[group_key] = {
                    "signal": "NONE",
                    "reason": "Not enough live symbols are available for the group.",
                    "leader_code": None,
                    "leader_return_pct": None,
                    "market_return_pct": market_return_pct,
                    "leader_relative_pct": None,
                    "average_return_pct": None,
                    "average_relative_pct": None,
                    "live_count": len(live_codes),
                    "up_ratio": 0.0,
                    "down_ratio": 0.0,
                    "alignment_ratio": 0.0,
                    "surge_score": 0.0,
                    "breakdown_score": 0.0,
                    "codes": live_codes,
                }
                continue

            leader_code = max(
                live_codes,
                key=lambda code: (
                    float(_safe_number((meta.get(code) or {}).get("rs_score"), 4) or 0.0),
                    float(_safe_number((meta.get(code) or {}).get("total_score"), 4) or 0.0),
                    code,
                ),
            )
            leader_return_pct = float(returns_by_code.get(leader_code) or 0.0)
            average_return_pct = float(sum(returns_by_code[code] for code in live_codes) / len(live_codes))
            leader_relative_pct = float(leader_return_pct - float(market_return_pct or 0.0))
            average_relative_pct = float(average_return_pct - float(market_return_pct or 0.0))
            up_ratio = float(sum(1 for code in live_codes if returns_by_code[code] >= 0.25) / len(live_codes))
            down_ratio = float(sum(1 for code in live_codes if returns_by_code[code] <= -0.25) / len(live_codes))
            if leader_return_pct >= 0.0:
                aligned = sum(1 for code in live_codes if returns_by_code[code] >= 0.1)
            else:
                aligned = sum(1 for code in live_codes if returns_by_code[code] <= -0.1)
            alignment_ratio = float(aligned / len(live_codes))

            surge_score = max(
                0.0,
                min(
                    100.0,
                    (max(0.0, leader_relative_pct) * 18.0)
                    + (max(0.0, average_relative_pct) * 18.0)
                    + (up_ratio * 30.0)
                    + (alignment_ratio * 20.0),
                ),
            )
            breakdown_score = max(
                0.0,
                min(
                    100.0,
                    (abs(min(0.0, leader_relative_pct)) * 18.0)
                    + (abs(min(0.0, average_relative_pct)) * 18.0)
                    + (down_ratio * 30.0)
                    + (alignment_ratio * 20.0),
                ),
            )

            if breakdown_score >= float(_GROUP_BREAKDOWN_SCORE_THRESHOLD) and breakdown_score >= surge_score + 5.0:
                signal = "GROUP_BREAKDOWN"
                reason = "Leader and follower names are weakening together in live trade."
            elif surge_score >= float(_GROUP_SURGE_SCORE_THRESHOLD) and surge_score >= breakdown_score + 5.0:
                signal = "GROUP_SURGE"
                reason = "Leader and follower names are strengthening together in live trade."
            elif breakdown_score >= 45.0 and breakdown_score > surge_score:
                signal = "GROUP_WEAKENING"
                reason = "The group is softening, but not yet at breakdown severity."
            elif surge_score >= 45.0 and surge_score > breakdown_score:
                signal = "GROUP_BUILDING"
                reason = "The group is improving, but the live surge is not yet decisive."
            else:
                signal = "NONE"
                reason = "No decisive live group signal."

            groups[group_key] = {
                "signal": signal,
                "reason": reason,
                "leader_code": leader_code,
                "leader_return_pct": _safe_number(leader_return_pct, 4),
                "market_return_pct": _safe_number(market_return_pct, 4),
                "leader_relative_pct": _safe_number(leader_relative_pct, 4),
                "average_return_pct": _safe_number(average_return_pct, 4),
                "average_relative_pct": _safe_number(average_relative_pct, 4),
                "live_count": len(live_codes),
                "up_ratio": _safe_number(up_ratio, 4),
                "down_ratio": _safe_number(down_ratio, 4),
                "alignment_ratio": _safe_number(alignment_ratio, 4),
                "surge_score": _safe_number(surge_score, 2),
                "breakdown_score": _safe_number(breakdown_score, 2),
                "codes": live_codes,
            }

        return {
            "generated_at": current.isoformat(timespec="seconds"),
            "market_return_pct": _safe_number(market_return_pct, 4),
            "returns_by_code": returns_by_code,
            "groups": groups,
        }

    def _apply_live_group_overlay(
        self,
        payload: dict[str, Any],
        *,
        live_group_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        item = dict(payload)
        code = _normalize_symbol_code(item.get("code"))
        group_key = str(item.get("group_key") or "").strip()
        base_total_score = float(_safe_number(item.get("runtime_total_score"), 4) or _safe_number(item.get("total_score"), 4) or 0.0)
        base_position_pct = _safe_number(item.get("suggested_position_pct"), 2)
        group_context = ((live_group_context or {}).get("groups") or {}).get(group_key) or {}
        candidate_return_pct = _safe_number(((live_group_context or {}).get("returns_by_code") or {}).get(code), 4)
        signal = str(group_context.get("signal") or "NONE").strip().upper() or "NONE"
        leader_return_pct = _safe_number(group_context.get("leader_return_pct"), 4)
        market_return_pct = _safe_number(group_context.get("market_return_pct"), 4)
        trade_setup = str(item.get("trade_setup") or ((item.get("trade_plan") or {}).get("trade_setup") if isinstance(item.get("trade_plan"), dict) else "") or "").lower()

        item["runtime_total_score"] = _safe_number(base_total_score, 4)
        item["group_live_signal"] = signal
        item["group_live_reason"] = str(group_context.get("reason") or "")
        item["group_live_adjustment"] = 0.0
        item["group_live_block"] = False
        item["group_live_block_reason"] = ""
        item["group_live_candidate_return_pct"] = candidate_return_pct
        item["group_live_leader_return_pct"] = leader_return_pct
        item["group_live_market_return_pct"] = market_return_pct
        item["group_live_alignment_ratio"] = _safe_number(group_context.get("alignment_ratio"), 4)
        item["group_live_strength_score"] = _safe_number(
            group_context.get("breakdown_score") if signal in {"GROUP_BREAKDOWN", "GROUP_WEAKENING"} else group_context.get("surge_score"),
            2,
        )

        positive_alignment = (
            signal in {"GROUP_SURGE", "GROUP_BUILDING"}
            and candidate_return_pct is not None
            and candidate_return_pct >= 0.15
            and (leader_return_pct or 0.0) >= 0.15
        )
        negative_alignment = (
            signal in {"GROUP_BREAKDOWN", "GROUP_WEAKENING"}
            and candidate_return_pct is not None
            and candidate_return_pct <= -0.15
            and (leader_return_pct or 0.0) <= -0.15
        )

        if positive_alignment:
            surge_score = float(_safe_number(group_context.get("surge_score"), 2) or 0.0)
            adjustment = min(4.0, max(2.0, surge_score / 25.0))
            item["group_live_adjustment"] = _safe_number(adjustment, 2)
            item["runtime_total_score"] = _safe_number(base_total_score + adjustment, 4)
        elif negative_alignment:
            breakdown_score = float(_safe_number(group_context.get("breakdown_score"), 2) or 0.0)
            adjustment = -min(12.0, max(8.0, breakdown_score / 8.0))
            item["group_live_adjustment"] = _safe_number(adjustment, 2)
            item["runtime_total_score"] = _safe_number(base_total_score + adjustment, 4)
            if base_position_pct is not None:
                item["suggested_position_pct"] = min(float(base_position_pct), 4.0)
            if trade_setup in {"breakout", "rebound"}:
                item["group_live_block"] = True
                item["group_live_block_reason"] = "Live group breakdown is active. Delay new breakout or rebound entries."
            elif breakdown_score >= 85.0 and (candidate_return_pct or 0.0) <= -1.0:
                item["group_live_block"] = True
                item["group_live_block_reason"] = "Live group breakdown is severe enough to pause the pullback entry."

        return item

    def _pending_buy_group_count(self, *, group_key: str) -> int:
        group = str(group_key or "").strip()
        if not group:
            return 0
        count = 0
        for row in self.order_store.list_pending(500):
            if not is_shortterm_owned(row, include_unscoped=True):
                continue
            if str(row.get("action") or "").upper() != "BUY":
                continue
            if str(row.get("group_key") or "").strip() == group:
                count += 1
        return count

    def _collect_current_prices(
        self,
        *,
        mode: str,
        candidates: list[dict[str, Any]],
        allow_live_prices: bool = True,
        live_price_codes: list[str] | None = None,
    ) -> tuple[dict[str, float], dict[str, str], list[dict[str, Any]]]:
        self._last_live_quote_batch_metadata = {
            "quoted_at_by_code": {},
            "batch_count": 0,
            "completed_batch_count": 0,
        }
        price_map = self._price_seed_from_positions()
        source_by_code = {code: "position_cache" for code in price_map}
        candidate_by_code = {str(item.get("code") or "").upper(): item for item in candidates}
        errors: list[dict[str, Any]] = []
        effective_allow_live_prices = bool(allow_live_prices) and _live_quote_session_open(now=_now_kst())

        for code, item in candidate_by_code.items():
            try:
                candidate_price = float(item.get("current_price") or 0.0)
            except (TypeError, ValueError):
                candidate_price = 0.0
            if candidate_price > 0:
                price_map[code] = candidate_price
                source_by_code[code] = "snapshot"

        if effective_allow_live_prices and mode == "real" and self.client.is_connected():
            tracked_codes = list(dict.fromkeys([str(code or "").upper().strip() for code in (live_price_codes or []) if str(code or "").strip()]))
            live_price_map, live_errors, batch_metadata = self._get_live_price_map_in_batches(
                tracked_codes,
                batch_size=_preclose_quote_batch_size(),
            )
            self._last_live_quote_batch_metadata = dict(batch_metadata)
            errors.extend(live_errors)
            for code, live_price in live_price_map.items():
                if live_price is None:
                    continue
                try:
                    normalized_price = float(live_price)
                except (TypeError, ValueError):
                    continue
                if normalized_price > 0:
                    price_map[code] = normalized_price
                    source_by_code[code] = "live"

        return price_map, source_by_code, errors

    def _get_live_price_map(
        self,
        codes: list[str],
    ) -> tuple[dict[str, float | None], list[dict[str, Any]]]:
        normalized_codes = list(
            dict.fromkeys(
                [str(code or "").strip().upper()[-6:] for code in codes if str(code or "").strip()]
            )
        )
        if not normalized_codes:
            return {}, []

        price_map: dict[str, float | None] = {}
        errors: list[dict[str, Any]] = []
        if bool(getattr(getattr(self, "client", None), "external_session_gateway", False)):
            try:
                payload = self.get_gateway_quotes(codes=normalized_codes, mode="live", require_live=True)
                for gateway_error in list(payload.get("errors") or []):
                    if isinstance(gateway_error, dict):
                        errors.append(
                            {
                                "code": str(gateway_error.get("code") or "*").strip().upper()[-6:] or "*",
                                "error": str(
                                    gateway_error.get("error")
                                    or gateway_error.get("message")
                                    or "gateway_quote_error"
                                ),
                            }
                        )
                    elif str(gateway_error or "").strip():
                        errors.append({"code": "*", "error": str(gateway_error).strip()})
                for row in list(payload.get("quotes") or []):
                    if not isinstance(row, dict):
                        continue
                    code = str(row.get("code") or "").strip().upper()[-6:]
                    if not code:
                        continue
                    price = row.get("price")
                    error = str(row.get("error") or "").strip()
                    if error:
                        errors.append({"code": code, "error": error})
                    if price is None:
                        price_map[code] = None
                        continue
                    try:
                        price_map[code] = float(price)
                    except (TypeError, ValueError):
                        price_map[code] = None
                for code in normalized_codes:
                    if code not in price_map:
                        errors.append({"code": code, "error": "missing_live_quote"})
                return price_map, errors
            except Exception as exc:
                errors.append({"code": "*", "error": str(exc)})

        if hasattr(self.client, "get_current_prices"):
            try:
                raw_map = dict(self.client.get_current_prices(normalized_codes) or {})
                for code in normalized_codes:
                    if code not in raw_map:
                        errors.append({"code": code, "error": "missing_live_quote"})
                    price_map[code] = raw_map.get(code)
                return price_map, errors
            except Exception as exc:
                errors.append({"code": "*", "error": str(exc)})

        for code in normalized_codes:
            try:
                live_price = self.client.get_current_price(code)
            except Exception as exc:
                errors.append({"code": code, "error": str(exc)})
                continue
            price_map[code] = live_price
        return price_map, errors

    def _get_live_price_map_in_batches(
        self,
        codes: list[str],
        *,
        batch_size: int,
        deadline_at: datetime | None = None,
    ) -> tuple[dict[str, float | None], list[dict[str, Any]], dict[str, Any]]:
        normalized_codes = list(
            dict.fromkeys(
                [
                    str(code or "").strip().upper()[-6:]
                    for code in codes
                    if str(code or "").strip()
                ]
            )
        )
        safe_batch_size = max(0, int(batch_size or 0))
        batch_count = (
            (len(normalized_codes) + safe_batch_size - 1) // safe_batch_size
            if safe_batch_size > 0
            else 0
        )
        metadata = {
            "batch_size": safe_batch_size,
            "batch_count": batch_count,
            "completed_batch_count": 0,
            "deadline_reached": False,
            "quoted_at_by_code": {},
        }
        if not normalized_codes:
            return {}, [], metadata
        if safe_batch_size <= 0:
            return (
                {},
                [{"code": "*", "error": "live_quote_cap_disabled"}],
                metadata,
            )

        price_map: dict[str, float | None] = {}
        errors: list[dict[str, Any]] = []
        normalized_deadline = deadline_at
        if normalized_deadline is not None:
            if normalized_deadline.tzinfo is None:
                normalized_deadline = normalized_deadline.replace(tzinfo=_KST)
            else:
                normalized_deadline = normalized_deadline.astimezone(_KST)
        for offset in range(0, len(normalized_codes), safe_batch_size):
            current = _now_kst()
            if normalized_deadline is not None and current >= normalized_deadline:
                metadata["deadline_reached"] = True
                errors.append({"code": "*", "error": "preclose_quote_deadline_reached"})
                break
            batch = normalized_codes[offset : offset + safe_batch_size]
            batch_prices, batch_errors = self._get_live_price_map(batch)
            price_map.update(batch_prices)
            errors.extend(batch_errors)
            batch_started_at = current.isoformat(timespec="seconds")
            for code in batch_prices:
                metadata["quoted_at_by_code"][code] = batch_started_at
            metadata["completed_batch_count"] += 1
            if normalized_deadline is not None and _now_kst() >= normalized_deadline:
                metadata["deadline_reached"] = True
                errors.append({"code": "*", "error": "preclose_quote_deadline_reached"})
                break
        return price_map, errors, metadata

    def _refresh_account_for_loop(self, *, force: bool = False) -> dict[str, Any] | None:
        cached = self._cached_account_payload()
        live_auth = self.get_account_auth_status()
        if not force:
            merged_cached = self._merge_current_auth_with_snapshot(live_auth, cached)
            if isinstance(cached, dict) and merged_cached == cached:
                return cached
            if str(live_auth.get("auth_status") or "") != "ready":
                return live_auth
            if not self._background_account_refresh_due(merged_cached, force=False):
                return merged_cached
        try:
            payload = self.refresh_account_overview() if self.client.is_connected() else live_auth
        except Exception as exc:
            payload = self._build_account_overview_payload(last_error=str(exc))
        if isinstance(payload, dict):
            payload = self._merge_current_auth_with_snapshot(payload, cached)
        self._save_state_patch(
            account_snapshot=payload,
            last_account_sync_at=payload.get("generated_at"),
            last_account_sync_error=payload.get("last_error"),
        )
        return payload

    def _is_preclose_window_active(self, *, now: datetime | None = None) -> bool:
        current = now or _now_kst()
        try:
            return bool(self.execution_service._is_preclose_window(current))
        except Exception:
            return False

    def _preclose_snapshot_buy_block_reason(
        self,
        candidate_snapshot: dict[str, Any] | None,
        *,
        now: datetime | None = None,
    ) -> str | None:
        current = (now or _now_kst()).astimezone(_KST)
        if not self._is_preclose_window_active(now=current):
            return None
        snapshot = candidate_snapshot or {}
        if str(snapshot.get("source_kind") or "") != "preclose_intraday":
            return "The scheduled preclose candidate snapshot is not active."
        scanned_at = _parse_iso_datetime(snapshot.get("scanned_at"))
        if scanned_at is None or not _same_kst_trading_date(scanned_at, now=current):
            return "The scheduled preclose candidate snapshot is not from the current session."
        max_age_minutes = _env_float(
            "KIWOM_PRECLOSE_SCAN_REFRESH_MAX_AGE_MINUTES",
            _PRECLOSE_SCAN_REFRESH_MAX_AGE_MINUTES,
        )
        age_minutes = _age_minutes(scanned_at, now=current)
        if age_minutes is None or age_minutes > float(max_age_minutes):
            return f"The scheduled preclose candidate snapshot is older than {int(max_age_minutes)} minutes."
        return None

    def _snapshot_source_kind(self, path: str | Path | None) -> str:
        candidate_path = Path(path or DEFAULT_SNAPSHOT_PATH)
        if candidate_path.resolve() == _RUNTIME_PARTIAL_SNAPSHOT_PATH.resolve():
            return "runtime_partial"
        return "preclose_intraday" if candidate_path.stem.startswith(_PRECLOSE_SNAPSHOT_PATH.stem) else "default"

    def _active_runtime_snapshot_path(self, *, now: datetime | None = None) -> Path:
        current = (now or _now_kst()).astimezone(_KST)
        default_meta = get_snapshot_meta(path=DEFAULT_SNAPSHOT_PATH)
        default_scanned_at = default_meta.get("scanned_at")
        default_scanned_dt = _parse_iso_datetime(default_scanned_at)
        default_path = DEFAULT_SNAPSHOT_PATH
        partial_dt = _parse_iso_datetime(get_snapshot_meta(path=_RUNTIME_PARTIAL_SNAPSHOT_PATH).get("scanned_at"))
        if (partial_dt is not None and partial_dt <= current
                and _same_kst_trading_date(partial_dt, now=current)
                and (default_scanned_dt is None or partial_dt > default_scanned_dt)):
            default_path = _RUNTIME_PARTIAL_SNAPSHOT_PATH
            default_scanned_dt = partial_dt
        preclose_meta = get_snapshot_meta(path=_PRECLOSE_SNAPSHOT_PATH)
        preclose_scanned_at = preclose_meta.get("scanned_at")
        preclose_scanned_dt = _parse_iso_datetime(preclose_scanned_at)
        max_age_minutes = _env_float(
            "KIWOM_PRECLOSE_SCAN_REFRESH_MAX_AGE_MINUTES",
            _PRECLOSE_SCAN_REFRESH_MAX_AGE_MINUTES,
        )
        if preclose_scanned_dt is None or not _same_kst_trading_date(preclose_scanned_dt, now=current):
            return default_path
        if self._is_preclose_window_active(now=current):
            age = _age_minutes(preclose_scanned_dt, now=current)
            if age is None or age > float(max_age_minutes):
                return default_path
            return _PRECLOSE_SNAPSHOT_PATH
        if default_scanned_dt is None or not _same_kst_trading_date(default_scanned_dt, now=current):
            return _PRECLOSE_SNAPSHOT_PATH
        if preclose_scanned_dt < default_scanned_dt:
            return default_path
        return _PRECLOSE_SNAPSHOT_PATH

    def _scan_snapshot_base_path(self, *, preclose_mode: bool = False) -> Path:
        return _PRECLOSE_SNAPSHOT_PATH if preclose_mode else DEFAULT_SNAPSHOT_PATH

    def _load_candidate_snapshot(self, *, limit: int = 50, force: bool = False) -> dict[str, Any]:
        candidate_snapshot_lock = getattr(self, "_candidate_snapshot_lock", None)
        if candidate_snapshot_lock is None:
            candidate_snapshot_lock = threading.Lock()
            self._candidate_snapshot_lock = candidate_snapshot_lock
        with candidate_snapshot_lock:
            return self._load_candidate_snapshot_unlocked(limit=limit, force=force)

    def _load_candidate_snapshot_unlocked(self, *, limit: int = 50, force: bool = False) -> dict[str, Any]:
        state = self.state_store.load()
        runtime_context = self._runtime_context_for_consumers(state)
        shortterm_profile = runtime_context["shortterm_profile"]
        deployment_seal = runtime_context["runtime_profile"].get("deployment_score_profile") or {}
        deployment_score_identity = {
            key: deployment_seal.get(key)
            for key in ("source_commit", "score_model_version", "decision_data_fingerprint", "profile_fingerprint")
        }
        candidate_score_weights = runtime_context[
            "candidate_score_weights"
        ]
        requested_anomaly_risk_weights = (
            _anomaly_risk_weights_from_state(state)
            if _candidate_weight_state_is_live_eligible(state)
            else runtime_context["anomaly_risk_weights"]
        )
        anomaly_risk_weights = _live_anomaly_risk_weights(
            runtime_context["runtime_profile"],
            requested_anomaly_risk_weights,
        )
        candidate_score_source = runtime_context[
            "candidate_score_source"
        ]
        cached = state.get("candidate_snapshot")
        snapshot_path = self._active_runtime_snapshot_path()
        runtime_partial = self._snapshot_source_kind(snapshot_path) == "runtime_partial"
        runtime_snapshot = _load_runtime_partial_snapshot(snapshot_path) if runtime_partial else None
        meta = snapshot_metadata(runtime_snapshot) if runtime_partial else get_snapshot_meta(path=snapshot_path)
        scanned_at = meta.get("scanned_at")
        signal_counts = meta.get("signal_counts") if isinstance(meta.get("signal_counts"), dict) else {}
        bullish_available = max(0, int(signal_counts.get("BULLISH_CANDIDATE", 0) or 0))
        meta_universe_codes = meta.get("universe_codes")
        legacy_source_rows: list[Any] = []
        if isinstance(meta_universe_codes, list):
            source_universe_codes = [
                _normalize_symbol_code(code)
                for code in meta_universe_codes
            ]
        else:
            source_snapshot = load_snapshot_json(snapshot_path)
            legacy_source_rows = list(getattr(source_snapshot, "items", []) or [])
            source_universe_codes = [
                _normalize_symbol_code(getattr(row, "code", ""))
                for row in legacy_source_rows
            ]
        try:
            active_universe_codes = sorted(
                {_normalize_symbol_code(code) for code in load_tradable_core_codes()}
            )
        except (OSError, RuntimeError, TypeError, ValueError):
            active_universe_codes = []
        source_codes_valid = bool(
            source_universe_codes
            and all(re.fullmatch(r"\d{6}", code) for code in source_universe_codes)
            and len(source_universe_codes) == len(set(source_universe_codes))
        )
        sorted_source_universe_codes = sorted(source_universe_codes) if source_codes_valid else []
        source_universe_membership_fingerprint = (
            hashlib.sha256(
                "\n".join(sorted_source_universe_codes).encode("ascii")
            ).hexdigest()
            if sorted_source_universe_codes
            else None
        )
        source_rows_match_scan_time = (
            bool(meta.get("rows_match_scanned_at"))
            if "rows_match_scanned_at" in meta
            else bool(
                legacy_source_rows
                and scanned_at
                and all(
                    str(getattr(row, "scanned_at", "") or "") == str(scanned_at)
                    for row in legacy_source_rows
                )
            )
        )
        source_scan_complete = bool(
            not runtime_partial
            and source_codes_valid
            and active_universe_codes
            and sorted_source_universe_codes == active_universe_codes
            and int(meta.get("total_items") or 0) == len(sorted_source_universe_codes)
            and source_rows_match_scan_time
            and str(meta.get("universe_fingerprint") or "")
            == source_universe_membership_fingerprint
            and bool(re.fullmatch(r"[0-9a-f]{64}", str(meta.get("scan_fingerprint") or "")))
        )
        from scripts.market_data_lifecycle import latest_completed_session_date
        from shared.analysis.chart_factors import has_chart_factors, scoring_identity
        now = _now_kst()
        chart_session = latest_completed_session_date(now)
        chart_calculation_id = scoring_identity()
        cached_age = _age_minutes((cached or {}).get("built_at"), now=now) if isinstance(cached, dict) else None
        cached_candidates = list((cached or {}).get("candidates") or []) if isinstance(cached, dict) else []
        legacy_warning_block_cache = any(
            str(item.get("block_reason") or "") == "warning text blocked"
            for item in cached_candidates
            if isinstance(item, dict)
        )
        missing_context_contract_cache = any(
            (
                "context_weakening_score" not in item
                or "preclose_entry_score" not in item
                or "market_risk_off_score" not in item
                or "anomaly_risk_penalty" not in item
            )
            for item in cached_candidates
            if isinstance(item, dict)
        )
        refresh_due = (
            force
            or not isinstance(cached, dict)
            or cached_age is None
            or cached_age >= float(_SNAPSHOT_REFRESH_MINUTES)
            or cached.get("scanned_at") != scanned_at
            or str(cached.get("source_path") or "") != str(snapshot_path)
            or cached.get("candidate_score_weights") != candidate_score_weights
            or cached.get("anomaly_risk_weights") != anomaly_risk_weights
            or cached.get("runtime_parameter_profile_fingerprint")
            != runtime_context["profile_fingerprint"]
            or cached.get("premarket_parameter_policy_id")
            != runtime_context.get("premarket_parameter_policy_id")
            or cached.get("daily_overlay_fingerprint")
            != runtime_context.get("daily_overlay_fingerprint")
            or cached.get("anomaly_risk_scoring_version") != ANOMALY_RISK_SCORING_VERSION
            or cached.get("rs_scoring_version") != DAILY_LEAD_LAG_SCORE_VERSION
            or cached.get("score_model_version") != SCORING_VERSION
            or cached.get("deployment_score_identity") != deployment_score_identity
            or cached.get("chart_session") != chart_session
            or cached.get("chart_calculation_id") != chart_calculation_id
            or cached.get("source_scan_fingerprint") != meta.get("scan_fingerprint")
            or cached.get("source_scan_complete") is not source_scan_complete
            or cached.get("source_universe_membership_fingerprint")
            != source_universe_membership_fingerprint
            or legacy_warning_block_cache
            or missing_context_contract_cache
        )
        if not refresh_due and isinstance(cached, dict):
            return cached

        candidate_limit = max(int(limit or 0), bullish_available, 100)
        if runtime_partial:
            rows = [row for row in getattr(runtime_snapshot, "items", [])
                    if row.signal_state == "BULLISH_CANDIDATE"
                    and row.total_score is not None and has_chart_factors(row)]
            rows = sorted(rows, key=lambda row: row.total_score, reverse=True)[:candidate_limit]
        else:
            rows = get_top_recommendations(n=candidate_limit, signal_filter="bullish", path=snapshot_path)
        # Stale daily factors must not become fresh BUY evidence when a scan or
        # intraday rerank timestamp advances. Held-position monitoring is separate.
        rows = [row for row in rows if has_chart_factors(row, as_of=chart_session)]
        weights_model = _candidate_score_weights_model(candidate_score_weights)
        scoring_model_mismatch = any(
            getattr(row, "rs_scoring_version", None) != DAILY_LEAD_LAG_SCORE_VERSION
            or getattr(row, "score_model_version", None) != SCORING_VERSION
            or getattr(row, "rs_gap", None) is not None
            or getattr(row, "similarity", None) is not None
            for row in rows
        )
        if scoring_model_mismatch:
            # Keep state/held-position monitoring available, but expose no BUY
            # candidates from an incompatible scan. Never relabel old RS values.
            rows = []
            source_scan_complete = False
        for row in rows:
            row.lead_lag_score = float(getattr(row, "rs_score", 0.0) or 0.0)
            # Chart/trend are the completed-session vector produced by scan.
            row.quality_score = compute_quality_score(
                atr=getattr(row, "atr", None),
                gap20=getattr(row, "gap20", None),
                gap60=getattr(row, "gap60", None),
                vol_ratio=getattr(row, "vol_ratio", None),
                parameters=shortterm_profile.get("quality_parameters"),
            )
            row.anomaly_risk_penalty = compute_anomaly_risk_penalty(
                getattr(row, "short_sale_risk_score", None),
                getattr(row, "loan_risk_score", None),
                anomaly_risk_score=getattr(row, "anomaly_risk_score", None),
                weights=anomaly_risk_weights,
                horizon="shortterm",
            )
            row.total_score = compute_total_score(
                lead_lag_score=getattr(row, "lead_lag_score", None),
                chart_type_score=getattr(row, "chart_type_score", None),
                trend_structure_score=getattr(row, "trend_structure_score", None),
                quality_score=getattr(row, "quality_score", None),
                weights=weights_model,
                anomaly_risk_penalty=getattr(row, "anomaly_risk_penalty", 0.0),
                lead_lag_status=getattr(row, "lead_lag_status", None),
            )
            row.preclose_entry_score = _candidate_preclose_entry_score(row=row, total_score=float(row.total_score or 0.0))
        rows.sort(key=lambda row: float(getattr(row, "total_score", 0.0) or 0.0), reverse=True)
        for rank, row in enumerate(rows, start=1):
            row.rank = rank
        built_at = _now_iso()
        source_age_minutes = _age_minutes(scanned_at)
        candidates = [
            _autotrade_candidate_to_dict(
                row,
                snapshot_scanned_at=scanned_at,
                snapshot_built_at=built_at,
                minimum_total_score=float(
                    shortterm_profile.get("minimum_total_score", 55.0)
                ),
                minimum_risk_reward=float(
                    shortterm_profile.get("minimum_risk_reward", 1.5)
                ),
                wait_now_tolerance_pct=float(
                    shortterm_profile.get(
                        "wait_now_tolerance_pct",
                        0.0,
                    )
                ),
            )
            for row in rows
        ]
        payload = {
            "built_at": built_at,
            "scanned_at": scanned_at,
            "source_path": str(snapshot_path),
            "source_kind": self._snapshot_source_kind(snapshot_path),
            "source_age_minutes": _safe_number(source_age_minutes, 3),
            "source_stale": bool(source_age_minutes is None or source_age_minutes >= float(self.risk_service.config.snapshot_refresh_minutes)),
            "refresh_minutes": _SNAPSHOT_REFRESH_MINUTES,
            "candidate_score_weights": candidate_score_weights,
            "anomaly_risk_weights": anomaly_risk_weights,
            "anomaly_risk_scoring_version": ANOMALY_RISK_SCORING_VERSION,
            "rs_scoring_version": DAILY_LEAD_LAG_SCORE_VERSION,
            "score_model_version": SCORING_VERSION,
            "deployment_score_identity": deployment_score_identity,
            "chart_session": chart_session,
            "chart_calculation_id": chart_calculation_id,
            "source_scan_fingerprint": meta.get("scan_fingerprint"),
            "scoring_model_mismatch": scoring_model_mismatch,
            "candidate_score_weights_applied_at": state.get("candidate_score_weights_applied_at"),
            "candidate_score_source": candidate_score_source,
            "runtime_parameter_profile_status": runtime_context[
                "profile_status"
            ],
            "runtime_parameter_profile_fingerprint": runtime_context[
                "profile_fingerprint"
            ],
            "runtime_parameter_profile_fallback_used": runtime_context[
                "fallback_used"
            ],
            "runtime_parameter_profile_fallback_reasons": runtime_context[
                "fallback_reasons"
            ],
            "premarket_parameter_policy_id": runtime_context.get(
                "premarket_parameter_policy_id"
            ),
            "premarket_parameter_policy_status": runtime_context.get(
                "premarket_parameter_policy_status"
            ),
            "daily_overlay_fingerprint": runtime_context.get(
                "daily_overlay_fingerprint"
            ),
            "daily_overlay_provenance": runtime_context.get(
                "daily_overlay_provenance"
            ),
            "shortterm_parameter_profile": shortterm_profile,
            "candidate_count": len(candidates),
            "candidates": candidates,
            "source_scan_status": "complete" if source_scan_complete else "incomplete",
            "source_scan_complete": source_scan_complete,
            "source_candidate_signal_count": bullish_available,
            "source_signal_counts": dict(signal_counts),
            "source_universe_count": len(sorted_source_universe_codes),
            "source_universe_codes": sorted_source_universe_codes,
            "source_universe_membership_fingerprint": source_universe_membership_fingerprint,
            "source_scan_fingerprint": meta.get("scan_fingerprint"),
        }
        supported = [row for row in payload.get("candidates", [])
                     if row.get("trade_setup") in {"rebound", "pullback", "breakout"}]
        recorded = self._record_entry_candidates(supported, owner="legacy",
            context={key: payload.get(key) for key in (
                "candidate_score_weights", "score_model", "deployment_score_identity",
                "source_scan_fingerprint", "runtime_parameter_profile_fingerprint", "scanned_at")})
        by_code = {row["code"]: row for row in recorded}
        payload["candidates"] = [by_code.get(row.get("code"), row) for row in payload.get("candidates", [])]
        self._save_state_patch(
            candidate_snapshot=payload,
            last_snapshot_built_at=built_at,
            last_snapshot_scanned_at=scanned_at,
            last_snapshot_refresh_due=bool(source_age_minutes is None or source_age_minutes >= float(self.risk_service.config.snapshot_refresh_minutes)),
        )
        return payload

    def _refresh_scan_daily_candidates_if_needed(
        self,
        *,
        collector: Any,
        scan_service: Any,
        scan_items_by_code: dict[str, Any],
        target_codes: list[str],
        meta_by_code: dict[str, Any],
        max_age_minutes: float,
    ) -> dict[str, Any]:
        attempted = 0
        refreshed = 0
        skipped_fresh = 0
        failed = 0
        refreshed_codes: list[str] = []
        skipped_non_universe_codes: list[str] = []
        for code in target_codes:
            normalized = _normalize_symbol_code(code)
            if not normalized:
                continue
            if normalized not in meta_by_code:
                skipped_non_universe_codes.append(normalized)
                continue
            age = _daily_cache_age_minutes(getattr(collector, "client", None), normalized)
            if age is not None and age <= float(max_age_minutes):
                skipped_fresh += 1
                continue
            attempted += 1
            try:
                collected = collector.collect_daily(
                    normalized,
                    end_yyyymmdd=_now_kst().strftime("%Y%m%d"),
                    meta=meta_by_code.get(normalized),
                    force_refresh=True,
                )
                refreshed_item = scan_service.build_scan_item_result(collected)
                scan_items_by_code[normalized] = refreshed_item
                scan_service.collected_cache_all[normalized] = collected
                if getattr(collected, "ok", False):
                    scan_service.daily_cache_all[normalized] = collected.daily_df
                else:
                    scan_service.daily_cache_all.pop(normalized, None)
                if getattr(refreshed_item, "ok", False):
                    scan_service.collected_cache_pass[normalized] = collected
                    scan_service.daily_cache_pass[normalized] = collected.daily_df
                else:
                    scan_service.collected_cache_pass.pop(normalized, None)
                    scan_service.daily_cache_pass.pop(normalized, None)
                refreshed += 1
                refreshed_codes.append(normalized)
            except Exception:
                failed += 1
        return {
            "attempted": attempted,
            "refreshed": refreshed,
            "skipped_fresh": skipped_fresh,
            "failed": failed,
            "codes": refreshed_codes,
            "skipped_non_universe_codes": skipped_non_universe_codes,
            "target_codes": [
                normalized
                for normalized in (_normalize_symbol_code(code) for code in target_codes)
                if normalized
            ],
            "max_age_minutes": _safe_number(max_age_minutes, 3),
        }

    def _run_real_scan_with_existing_session(
        self,
        *,
        scan_limit: int = 0,
        scan_codes: list[str] | None = None,
        preclose_mode: bool = False,
        preclose_quote_deadline: datetime | None = None,
        scan_deadline: datetime | None = None,
    ) -> dict[str, Any]:
        if not bool(self.client.is_connected()):
            raise RuntimeError("Existing Kiwoom session is not connected. Run account prepare before scanning.")

        client = _ExistingSessionOnlyKiwoomClient(self.client)
        collector = MarketDataCollector(client)
        runtime_context = self._runtime_context_for_consumers()
        shortterm_profile = runtime_context["shortterm_profile"]
        # Daily lead/lag internals are fixed; learned outer weights are applied
        # by the recommendation consumer, not by legacy gap/similarity config.
        rs_service = RSService()
        try:
            recommendation_service = RecommendationService(
                quality_scoring_parameters=shortterm_profile.get(
                    "quality_parameters"
                ),
                chart_type_scoring_parameters=shortterm_profile.get(
                    "chart_type_parameters"
                ),
                trend_structure_scoring_parameters=shortterm_profile.get(
                    "trend_structure_parameters"
                ),
            )
        except TypeError:
            recommendation_service = RecommendationService()
            setattr(
                recommendation_service,
                "quality_scoring_parameters",
                shortterm_profile.get("quality_parameters"),
            )
            setattr(
                recommendation_service,
                "chart_type_scoring_parameters",
                shortterm_profile.get("chart_type_parameters"),
            )
            setattr(
                recommendation_service,
                "trend_structure_scoring_parameters",
                shortterm_profile.get("trend_structure_parameters"),
            )
        recommendation_weights = _candidate_score_weights_model(
            runtime_context["candidate_score_weights"]
        )

        default_universe = list(collector.build_default_universe())
        full_universe_size = len(default_universe)
        state_store = getattr(self, "state_store", None)
        state = state_store.load() if state_store is not None else {}
        requested_anomaly_risk_weights = (
            _anomaly_risk_weights_from_state(state)
            if _candidate_weight_state_is_live_eligible(state)
            else runtime_context["anomaly_risk_weights"]
        )
        anomaly_risk_weights = _live_anomaly_risk_weights(
            runtime_context["runtime_profile"],
            requested_anomaly_risk_weights,
        )
        anomaly_risk_by_code = load_anomaly_risk_by_code(
            expected_codes=[str(getattr(meta, "code", "") or "") for meta in default_universe],
            path=_WORKSPACE_ROOT / "cache" / "anomaly_scoring_latest.json",
            weights=anomaly_risk_weights,
            horizon="shortterm",
        )
        anomaly_risk_by_code = _apply_runtime_anomaly_parameters(
            anomaly_risk_by_code,
            anomaly_parameters=runtime_context["anomaly_parameters"],
            anomaly_risk_weights=anomaly_risk_weights,
        )
        skipped_non_universe_codes: list[str] = []
        requested_codes: list[str] = []
        if scan_codes:
            for code in scan_codes:
                normalized = _normalize_symbol_code(code)
                if normalized and normalized not in requested_codes:
                    requested_codes.append(normalized)
            default_meta_by_code = {
                _normalize_symbol_code(getattr(meta, "code", "")): meta
                for meta in default_universe
            }
            universe = []
            for normalized in requested_codes:
                meta = default_meta_by_code.get(normalized)
                if meta is None:
                    skipped_non_universe_codes.append(normalized)
                    continue
                universe.append(meta)
        else:
            universe = list(default_universe)
            if int(scan_limit or 0) > 0:
                universe = universe[: int(scan_limit)]
        if not universe:
            raise RuntimeError("No symbols resolved for start-time scan.")

        coverage_scope, coverage_scope_reason = _scan_refresh_coverage_scope_for_target(
            target_universe_size=len(universe),
            full_universe_size=full_universe_size,
        )
        publish_mode = _runtime_scan_publish_mode(
            universe_size=len(universe),
            full_universe_size=full_universe_size,
            preclose_mode=preclose_mode,
        )
        scan_interval_ms = _runtime_scan_interval_ms(
            universe_size=len(universe),
            full_universe_size=full_universe_size,
            preclose_mode=preclose_mode,
        )
        try:
            scan_service = ScanService(
                client,
                collector=collector,
                interval_ms=scan_interval_ms,
                pattern_scoring_parameters=shortterm_profile.get(
                    "pattern_parameters"
                ),
            )
        except TypeError:
            try:
                scan_service = ScanService(
                    client,
                    collector=collector,
                    interval_ms=scan_interval_ms,
                )
            except TypeError:
                scan_service = ScanService(client, collector=collector)
            if hasattr(scan_service, "_interval_ms"):
                setattr(scan_service, "_interval_ms", scan_interval_ms)
            setattr(
                scan_service,
                "pattern_scoring_parameters",
                shortterm_profile.get("pattern_parameters"),
            )
            if hasattr(scan_service, "stock_service"):
                setattr(
                    scan_service.stock_service,
                    "pattern_scoring_parameters",
                    shortterm_profile.get("pattern_parameters"),
                )
        if hasattr(scan_service, "include_foreign_metrics"):
            setattr(scan_service, "include_foreign_metrics", False)
        if hasattr(scan_service, "stock_service"):
            setattr(scan_service.stock_service, "include_foreign_metrics", False)
        setattr(scan_service, "abort_on_provider_overload", True)
        setattr(scan_service, "overload_failure_threshold", 3)
        if hasattr(scan_service, "_provider_overload_failures"):
            setattr(scan_service, "_provider_overload_failures", 0)
        if hasattr(scan_service, "abort_reason"):
            setattr(scan_service, "abort_reason", None)
        scan_service._timer = None

        def _scan_service_diagnostics() -> dict[str, Any]:
            if hasattr(scan_service, "build_runtime_diagnostics"):
                try:
                    payload = scan_service.build_runtime_diagnostics()
                    if isinstance(payload, dict):
                        return dict(payload)
                except Exception:
                    pass
            return {
                "base_interval_ms": getattr(scan_service, "_base_interval_ms", scan_interval_ms),
                "current_interval_ms": getattr(scan_service, "_interval_ms", scan_interval_ms),
                "include_foreign_metrics": getattr(scan_service, "include_foreign_metrics", None),
                "abort_on_provider_overload": getattr(scan_service, "abort_on_provider_overload", None),
                "overload_failure_threshold": getattr(scan_service, "overload_failure_threshold", None),
                "provider_overload_failures": getattr(scan_service, "_provider_overload_failures", 0),
                "provider_overload_events": getattr(scan_service, "_provider_overload_events", 0),
                "abort_reason": getattr(scan_service, "abort_reason", None),
            }

        meta_by_code = {_normalize_symbol_code(getattr(meta, "code", "")): meta for meta in universe}
        universe_codes = [str(meta.code) for meta in universe]
        cached_count = _count_fresh_daily_cache_codes(self.client, universe_codes)
        missing_count = max(0, len(universe_codes) - cached_count)
        if len(universe) >= 100 and cached_count <= 0 and not _intraday_scan_data_window_open():
            raise RuntimeError(
                "Candidate scan cannot refresh now: market data window is closed and no fresh daily cache exists. "
                "Try again during the KRX data window or prepare daily cache first."
            )
        self._save_state_patch(
            last_start_scan_refresh_progress={
                "done": 0,
                "total": len(universe),
                "pass": 0,
                "cached": cached_count,
                "missing": missing_count,
                "coverage_scope": coverage_scope,
                "coverage_scope_reason": coverage_scope_reason,
                "target_universe_size": len(universe),
                "full_universe_size": full_universe_size,
                "fresh_cache_count": cached_count,
                "stale_cache_count_estimate": missing_count,
                "publish_mode": publish_mode,
                "scan_diagnostics": _scan_service_diagnostics(),
                "skipped_non_universe_codes": list(skipped_non_universe_codes),
                "updated_at": _now_iso(),
            }
        )
        scan_items_by_code: dict[str, Any] = {}

        def on_item_done(item: Any) -> None:
            scan_items_by_code[str(item.code)] = item
            done = len(scan_items_by_code)
            if scan_deadline is not None and _now_kst() >= scan_deadline:
                scan_service.abort_reason = "preclose_prepare_scan_deadline_reached"
                scan_service.stop()
            if done == len(universe) or done % 10 == 0:
                self._save_state_patch(
                    last_start_scan_refresh_progress={
                        "done": done,
                        "total": len(universe),
                        "pass": len(scan_service.collected_cache_pass),
                        "cached": cached_count,
                        "missing": missing_count,
                        "coverage_scope": coverage_scope,
                        "coverage_scope_reason": coverage_scope_reason,
                        "target_universe_size": len(universe),
                        "full_universe_size": full_universe_size,
                        "fresh_cache_count": cached_count,
                        "stale_cache_count_estimate": missing_count,
                        "publish_mode": publish_mode,
                        "scan_diagnostics": _scan_service_diagnostics(),
                        "skipped_non_universe_codes": list(skipped_non_universe_codes),
                        "updated_at": _now_iso(),
                    }
                )

        scan_service.on_item_done = on_item_done
        if scan_deadline is not None and _now_kst() >= scan_deadline:
            raise RuntimeError("preclose_prepare_scan_deadline_reached")
        started = time.time()
        scan_service.start(universe)
        elapsed = round(time.time() - started, 3)
        abort_reason = getattr(scan_service, "abort_reason", None)
        if abort_reason:
            self._save_state_patch(
                last_start_scan_refresh_progress={
                    "done": len(scan_items_by_code),
                    "total": len(universe),
                    "pass": len(scan_service.collected_cache_pass),
                    "cached": cached_count,
                    "missing": missing_count,
                    "coverage_scope": coverage_scope,
                    "coverage_scope_reason": coverage_scope_reason,
                    "target_universe_size": len(universe),
                    "full_universe_size": full_universe_size,
                    "fresh_cache_count": cached_count,
                    "stale_cache_count_estimate": missing_count,
                    "publish_mode": publish_mode,
                    "scan_diagnostics": _scan_service_diagnostics(),
                    "skipped_non_universe_codes": list(skipped_non_universe_codes),
                    "updated_at": _now_iso(),
                }
            )
            raise RuntimeError(str(abort_reason))

        collected_by_code = dict(scan_service.collected_cache_all)
        if not collected_by_code:
            raise RuntimeError(
                "Candidate scan collected 0 symbols, so RS calculation cannot run. "
                "This usually means market data was unavailable or daily cache is missing."
            )

        def _has_valid_daily_data(collected: Any) -> bool:
            if isinstance(collected, dict):
                status = collected.get("ok")
            else:
                status = getattr(collected, "ok", None)
            return True if status is None else bool(status)

        valid_collected_by_code = {
            code: collected
            for code, collected in collected_by_code.items()
            if _has_valid_daily_data(collected)
        }
        if not valid_collected_by_code:
            raise RuntimeError(
                "Candidate scan collected 0 symbols with valid daily data, so RS calculation cannot run. "
                "This usually means market data was unavailable or daily cache is missing."
            )
        def _resolve_rs_results(collected: dict[str, Any]) -> RSComputedData:
            if not (preclose_mode and scan_codes):
                return rs_service.compute_from_collected(collected)
            reference_snapshot = load_snapshot_json(DEFAULT_SNAPSHOT_PATH)
            reference_items = list(getattr(reference_snapshot, "items", []) or [])
            reference_by_code = {
                _normalize_symbol_code(getattr(item, "code", "")): item
                for item in reference_items
                if _normalize_symbol_code(getattr(item, "code", ""))
            }
            missing_reference_codes = [
                code
                for code in collected
                if _normalize_symbol_code(code) not in reference_by_code
            ]
            if missing_reference_codes:
                raise RuntimeError(
                    "Preclose RS reference is incomplete for the common-core candidates: "
                    + ",".join(missing_reference_codes[:10])
                )
            by_code: dict[str, RSItem] = {}
            for raw_code in collected:
                code = _normalize_symbol_code(raw_code)
                item = reference_by_code[code]
                if not _has_valid_daily_data(collected[raw_code]):
                    by_code[code] = RSItem(
                        code=code,
                        name=str(getattr(item, "name", code) or code),
                        group_key=str(getattr(item, "rs_group_key", "") or ""),
                        leader_code=None,
                        leader_name=None,
                        rs_value=None,
                        rs_gap=None,
                        similarity=None,
                        trend_score=None,
                        total_score=0.0,
                        rs_scoring_version=DAILY_LEAD_LAG_SCORE_VERSION,
                        lead_lag_status="insufficient_sample",
                        lead_lag_days=None,
                        is_leader=False,
                        is_laggard_candidate=False,
                        notes=[
                            DAILY_LEAD_LAG_SCORE_VERSION,
                            "insufficient_sample",
                            "preclose_collection_unavailable",
                        ],
                    )
                    continue
                if (getattr(item, "rs_scoring_version", None) != DAILY_LEAD_LAG_SCORE_VERSION
                    or getattr(item, "rs_gap", None) is not None
                    or getattr(item, "similarity", None) is not None):
                    raise RuntimeError("Preclose daily lead/lag reference is incompatible; rebuild full scan")
                by_code[code] = RSItem(
                    code=code,
                    name=str(getattr(item, "name", code) or code),
                    group_key=str(getattr(item, "rs_group_key", "") or ""),
                    leader_code=getattr(item, "leader_code", None),
                    leader_name=getattr(item, "leader_name", None),
                    rs_value=None,
                    rs_gap=None,
                    similarity=None,
                    trend_score=None,
                    total_score=_safe_number(getattr(item, "rs_score", None), 4),
                    rs_scoring_version=getattr(item, "rs_scoring_version", None),
                    lead_lag_status=getattr(item, "lead_lag_status", None),
                    lead_lag_days=getattr(item, "lead_lag_days", None),
                    lead_lag_correlation=getattr(item, "lead_lag_correlation", None),
                    is_leader=bool(getattr(item, "is_leader", False)),
                    is_laggard_candidate=bool(getattr(item, "is_laggard_candidate", False)),
                    notes=["preserved_from_full_common_core_snapshot"],
                )
            return RSComputedData(groups=[], by_code=by_code)

        # RSService assigns an explicit daily-model insufficient-sample row to
        # failed/unavailable symbols. Passing only valid rows leaves those
        # full-universe scan items without a scoring version and makes the
        # recommendation contract reject the entire preclose preparation.
        rs_results = _resolve_rs_results(collected_by_code)
        all_main_rows = scan_service.build_all_main_rows(scan_items_by_code, rs_results)
        targeted_daily_refresh = {
            "attempted": 0,
            "refreshed": 0,
            "skipped_fresh": 0,
            "failed": 0,
            "codes": [],
            "target_codes": [],
            "selected_count": 0,
        }
        intraday_price_by_code: dict[str, float] = {}
        intraday_target_count = 0
        preclose_universe_codes: list[str] = []
        preclose_quote_blockers: list[str] = []
        preclose_quote_errors: list[dict[str, Any]] = []
        preclose_price_at_by_code: dict[str, str] = {}
        preclose_quote_batch_metadata: dict[str, Any] = {
            "batch_size": 0,
            "batch_count": 0,
            "completed_batch_count": 0,
            "deadline_reached": False,
            "quoted_at_by_code": {},
        }
        preclose_price_at: str | None = None
        provisional_recs = recommendation_service.build_recommendations(
            all_main_rows,
            weights=recommendation_weights,
            anomaly_risk_by_code=anomaly_risk_by_code,
        )
        try:
            refresh_positions = list(self.position_service.list_positions())
        except Exception:
            refresh_positions = []
        try:
            refresh_pending_orders = list(self.order_store.list_pending(100))
        except Exception:
            refresh_pending_orders = []
        targeted_daily_refresh_limit = max(
            0,
            int(
                _env_int(
                    "KIWOM_SCAN_TARGETED_DAILY_REFRESH_LIMIT",
                    _PRECLOSE_INTRADAY_PRICE_LIMIT if preclose_mode else 24,
                )
            ),
        )
        targeted_daily_refresh_codes = _select_targeted_daily_refresh_codes(
            provisional_recs=list(provisional_recs),
            positions=refresh_positions,
            pending_orders=refresh_pending_orders,
            limit=targeted_daily_refresh_limit,
            preclose_mode=preclose_mode,
        )
        targeted_daily_refresh["target_codes"] = list(targeted_daily_refresh_codes)
        targeted_daily_refresh["selected_count"] = len(targeted_daily_refresh_codes)
        targeted_daily_refresh_max_age_minutes = _env_float(
            "KIWOM_SCAN_TARGETED_DAILY_REFRESH_MAX_AGE_MINUTES",
            20.0 if preclose_mode else 45.0,
        )
        if targeted_daily_refresh_codes and _intraday_scan_data_window_open():
            targeted_daily_refresh = self._refresh_scan_daily_candidates_if_needed(
                collector=collector,
                scan_service=scan_service,
                scan_items_by_code=scan_items_by_code,
                target_codes=targeted_daily_refresh_codes,
                meta_by_code=meta_by_code,
                max_age_minutes=targeted_daily_refresh_max_age_minutes,
            )
            if targeted_daily_refresh.get("refreshed"):
                collected_by_code = dict(scan_service.collected_cache_all)
                valid_collected_by_code = {
                    code: collected
                    for code, collected in collected_by_code.items()
                    if _has_valid_daily_data(collected)
                }
                rs_results = _resolve_rs_results(collected_by_code)
                all_main_rows = scan_service.build_all_main_rows(scan_items_by_code, rs_results)
                provisional_recs = recommendation_service.build_recommendations(
                    all_main_rows,
                    weights=recommendation_weights,
                    anomaly_risk_by_code=anomaly_risk_by_code,
                )
        if preclose_mode:
            intraday_price_limit = _preclose_quote_batch_size()
            preclose_universe_codes = _select_preclose_rerank_universe_codes(list(provisional_recs))
            if requested_codes:
                resolved_codes = [
                    _normalize_symbol_code(getattr(meta, "code", ""))
                    for meta in universe
                ]
                if set(resolved_codes) != set(requested_codes):
                    preclose_quote_blockers.append("preclose_quote_universe_mismatch")
                preclose_universe_codes = list(requested_codes)
            intraday_target_count = len(preclose_universe_codes)
            if intraday_price_limit <= 0 and preclose_universe_codes:
                preclose_quote_blockers.append("live_quote_cap_disabled")
            if intraday_price_limit > 0:
                (
                    live_price_map,
                    preclose_quote_errors,
                    preclose_quote_batch_metadata,
                ) = self._get_live_price_map_in_batches(
                    preclose_universe_codes,
                    batch_size=intraday_price_limit,
                    deadline_at=preclose_quote_deadline,
                )
                if preclose_quote_batch_metadata.get("deadline_reached"):
                    preclose_quote_blockers.append("preclose_quote_deadline_reached")
                preclose_price_at_by_code = dict(
                    preclose_quote_batch_metadata.get("quoted_at_by_code") or {}
                )
                preclose_price_at = max(
                    preclose_price_at_by_code.values(),
                    default=None,
                )
                for code, live_price in live_price_map.items():
                    try:
                        normalized_price = float(live_price)
                    except (TypeError, ValueError):
                        continue
                    if normalized_price > 0:
                        intraday_price_by_code[code] = normalized_price
                if intraday_price_by_code:
                    all_main_rows = scan_service.build_all_main_rows(
                        scan_items_by_code,
                        rs_results,
                        current_price_by_code=intraday_price_by_code,
                    )
        preclose_quote_error_summary = _summarize_live_quote_errors(
            preclose_quote_errors
        )
        preclose_quote_blockers.extend(
            f"live_quote_{category}"
            for category in preclose_quote_error_summary["counts_by_class"]
        )
        recs = recommendation_service.build_recommendations(
            all_main_rows,
            weights=recommendation_weights,
            anomaly_risk_by_code=anomaly_risk_by_code,
        )
        if preclose_mode:
            preclose_code_set = set(preclose_universe_codes)
            ranked_preclose_rows = sorted(
                [row for row in recs if _normalize_symbol_code(getattr(row, "code", "")) in preclose_code_set],
                key=lambda row: (
                    -float(getattr(row, "preclose_entry_score", 0.0) or 0.0),
                    -float(getattr(row, "total_score", 0.0) or 0.0),
                    -float(getattr(row, "rs_score", 0.0) or 0.0),
                    _normalize_symbol_code(getattr(row, "code", "")),
                ),
            )
            for preclose_rank, row in enumerate(ranked_preclose_rows, start=1):
                code = _normalize_symbol_code(getattr(row, "code", ""))
                setattr(row, "preclose_rank", preclose_rank)
                setattr(row, "preclose_price", intraday_price_by_code.get(code))
                setattr(
                    row,
                    "preclose_price_at",
                    preclose_price_at_by_code.get(code),
                )
                setattr(
                    row,
                    "preclose_price_source",
                    "live" if code in intraday_price_by_code else "unavailable",
                )
        snapshot = recommendation_service.build_snapshot(recs)
        snapshot_path = _resolve_runtime_scan_snapshot_path(
            default_path=self._scan_snapshot_base_path(preclose_mode=preclose_mode),
            universe_size=len(universe),
            full_universe_size=full_universe_size,
            preclose_mode=preclose_mode,
        )
        if scan_deadline is not None and _now_kst() >= scan_deadline:
            raise RuntimeError("preclose_prepare_scan_deadline_reached")
        path, publish_mode = _save_runtime_scan_snapshot(
            recommendation_service,
            snapshot,
            path=snapshot_path,
            universe_size=len(universe),
            full_universe_size=full_universe_size,
            preclose_mode=preclose_mode,
        )
        self._save_state_patch(
            last_real_scan_runtime_profile_fingerprint=runtime_context[
                "profile_fingerprint"
            ],
            last_real_scan_runtime_profile_status=runtime_context[
                "profile_status"
            ],
            last_real_scan_runtime_profile_source=runtime_context[
                "candidate_score_source"
            ],
        )
        public_web_refresh = _trigger_public_web_refresh(
            project_root=_WORKSPACE_ROOT,
            snapshot_path=path,
            force=publish_mode == "replace",
        )
        return {
            "path": str(path),
            "duration_sec": elapsed,
            "scanned_at": snapshot.scanned_at,
            "scan_profile": "preclose_intraday" if preclose_mode else "default",
            "snapshot_kind": self._snapshot_source_kind(path),
            "publish_mode": publish_mode,
            "scan_interval_ms": scan_interval_ms,
            "public_web_refresh": public_web_refresh,
            "skipped_non_universe_codes": skipped_non_universe_codes,
            "intraday_price_target_count": intraday_target_count,
            "intraday_price_count": len(intraday_price_by_code),
            "preclose_universe_count": len(preclose_universe_codes),
            "preclose_price_coverage_pct": (
                round(len(intraday_price_by_code) / len(preclose_universe_codes) * 100.0, 2)
                if preclose_universe_codes
                else 100.0
            ),
            "preclose_quote_blockers": preclose_quote_blockers,
            "preclose_quote_error_count": preclose_quote_error_summary[
                "count"
            ],
            "preclose_quote_error_counts_by_class": (
                preclose_quote_error_summary["counts_by_class"]
            ),
            "preclose_quote_error_codes": preclose_quote_error_summary[
                "codes"
            ],
            "preclose_quote_batch_size": preclose_quote_batch_metadata[
                "batch_size"
            ],
            "preclose_quote_batch_count": preclose_quote_batch_metadata[
                "batch_count"
            ],
            "preclose_quote_completed_batch_count": preclose_quote_batch_metadata[
                "completed_batch_count"
            ],
            "preclose_quote_deadline_reached": preclose_quote_batch_metadata[
                "deadline_reached"
            ],
            "preclose_expected_universe_count": len(requested_codes),
            "preclose_expected_universe_fingerprint": _code_membership_fingerprint(
                requested_codes
            ),
            "preclose_resolved_universe_count": len(universe),
            "preclose_resolved_universe_fingerprint": _code_membership_fingerprint(
                [
                    _normalize_symbol_code(getattr(meta, "code", ""))
                    for meta in universe
                ]
            ),
            "preclose_price_at": preclose_price_at,
            "targeted_daily_refresh": targeted_daily_refresh,
            "items": len(snapshot.items),
            "coverage_scope": coverage_scope,
            "coverage_scope_reason": coverage_scope_reason,
            "target_universe_size": len(universe),
            "universe_size": len(universe),
            "full_universe_size": full_universe_size,
            "fresh_cache_count": cached_count,
            "stale_cache_count_estimate": missing_count,
            "collected": len(valid_collected_by_code),
            "pass": len(scan_service.collected_cache_pass),
            "scan_diagnostics": _scan_service_diagnostics(),
            "runtime_parameter_profile_fingerprint": runtime_context[
                "profile_fingerprint"
            ],
            "runtime_parameter_profile_status": runtime_context[
                "profile_status"
            ],
        }

    def _refresh_scan_before_real_start_if_needed(
        self,
        *,
        max_age_minutes: float | None = None,
        ignore_cooldown: bool = False,
    ) -> dict[str, Any]:
        candidate_snapshot = self._load_candidate_snapshot(limit=100, force=False)
        freshness_minutes = float(max_age_minutes) if max_age_minutes is not None else float(_REAL_SCAN_MAX_AGE_MINUTES)
        scan_fresh, scan_reason, scan_age = _scan_freshness_reason(
            candidate_snapshot.get("scanned_at"),
            max_age_minutes=freshness_minutes,
        )
        state = self.state_store.load()
        active_profile_fingerprint = str(
            candidate_snapshot.get(
                "runtime_parameter_profile_fingerprint"
            )
            or state.get("runtime_parameter_profile_fingerprint")
            or ""
        )
        profile_scan_refresh_due = bool(
            active_profile_fingerprint
            and _shortterm_profile_requires_source_scan_refresh(
                candidate_snapshot.get("shortterm_parameter_profile")
            )
            and str(
                state.get(
                    "last_real_scan_runtime_profile_fingerprint"
                )
                or ""
            )
            != active_profile_fingerprint
        )
        if profile_scan_refresh_due:
            scan_fresh = False
            scan_reason = (
                "Candidate scan does not use the active runtime profile."
            )
        now = _now_kst()
        preclose_refresh_minutes = _env_float(
            "KIWOM_PRECLOSE_SCAN_REFRESH_MAX_AGE_MINUTES",
            _PRECLOSE_SCAN_REFRESH_MAX_AGE_MINUTES,
        )
        preclose_window = self._is_preclose_window_active(now=now)
        using_preclose_snapshot = str(candidate_snapshot.get("source_kind") or "") == "preclose_intraday"
        preclose_refresh_due = bool(
            preclose_window
            and (
                scan_age is None
                or scan_age > float(preclose_refresh_minutes)
                or not using_preclose_snapshot
            )
        )
        if preclose_refresh_due and not using_preclose_snapshot:
            scan_reason = "Preclose intraday candidate scan is not ready."
        elif preclose_refresh_due:
            scan_reason = f"Preclose candidate scan is older than {int(preclose_refresh_minutes)} minutes."
        if scan_fresh and not preclose_refresh_due:
            result = {
                "ok": True,
                "refreshed": False,
                "reason": "scan_already_fresh",
                "coverage_scope": "skip",
                "coverage_scope_reason": "fresh_snapshot",
                "fresh_cache_count": 0,
                "stale_cache_count_estimate": 0,
                "snapshot_scanned_at": candidate_snapshot.get("scanned_at"),
                "snapshot_age_minutes": _safe_number(scan_age, 3),
            }
            self._save_state_patch(
                last_start_scan_refresh_status="ok",
                last_start_scan_refresh_error=None,
                last_start_scan_refresh_result=result,
                last_start_scan_refresh_progress={
                    "done": 0,
                    "total": 0,
                    "pass": 0,
                    "cached": 0,
                    "missing": 0,
                    "coverage_scope": "skip",
                    "coverage_scope_reason": "fresh_snapshot",
                    "target_universe_size": 0,
                    "full_universe_size": 0,
                    "fresh_cache_count": 0,
                    "stale_cache_count_estimate": 0,
                    "updated_at": _now_iso(),
                },
            )
            return result

        last_attempt_at = state.get("last_start_scan_refresh_attempt_at")
        last_attempt_age = _age_minutes(last_attempt_at)
        cooldown_minutes = _env_float(
            "KIWOM_START_SCAN_REFRESH_COOLDOWN_SEC",
            _START_SCAN_REFRESH_COOLDOWN_SEC,
        ) / 60.0
        last_status = str(state.get("last_start_scan_refresh_status") or "").lower()
        if last_status == "running" and self._start_scan_refresh_lock.locked():
            result = {
                "ok": False,
                "refreshed": False,
                "reason": "start_scan_refresh_in_progress",
                "scan_blocker": scan_reason,
            }
            self._save_state_patch(
                last_start_scan_refresh_status="running",
                last_start_scan_refresh_error=None,
                last_start_scan_refresh_result=result,
            )
            return result
        if last_status == "running":
            interrupted_result = {
                "ok": False,
                "refreshed": False,
                "reason": "start_scan_refresh_interrupted",
                "scan_blocker": scan_reason,
                "error": "Previous scan refresh was interrupted before completion.",
            }
            self._save_state_patch(
                last_start_scan_refresh_status="interrupted",
                last_start_scan_refresh_error=interrupted_result["error"],
                last_start_scan_refresh_result=interrupted_result,
            )
            last_status = "interrupted"
            last_attempt_age = None
        if (not ignore_cooldown) and last_attempt_age is not None and last_attempt_age < cooldown_minutes:
            result = {
                "ok": False,
                "refreshed": False,
                "reason": "start_scan_refresh_cooldown",
                "scan_blocker": scan_reason,
                "last_status": last_status or None,
                "last_attempt_age_minutes": _safe_number(last_attempt_age, 3),
            }
            self._save_state_patch(
                last_start_scan_refresh_status="cooldown",
                last_start_scan_refresh_error=None,
                last_start_scan_refresh_result=result,
            )
            return result

        if not self._start_scan_refresh_lock.acquire(blocking=False):
            result = {
                "ok": False,
                "refreshed": False,
                "reason": "start_scan_refresh_in_progress",
                "scan_blocker": scan_reason,
            }
            self._save_state_patch(
                last_start_scan_refresh_status="running",
                last_start_scan_refresh_error=None,
                last_start_scan_refresh_result=result,
            )
            return result

        attempted_at = _now_iso()
        started = time.time()
        refresh_mode = (
            "full"
            if profile_scan_refresh_due
            else str(
                os.environ.get(
                    "KIWOM_START_SCAN_REFRESH_MODE",
                    "append",
                )
            ).strip().lower()
            or "append"
        )
        scan_limit = (
            0
            if profile_scan_refresh_due
            else _env_int("KIWOM_START_SCAN_REFRESH_LIMIT", 0)
        )
        timeout_sec = _env_float("KIWOM_START_SCAN_REFRESH_TIMEOUT_SEC", _START_SCAN_REFRESH_TIMEOUT_SEC)
        targeted_scan_codes: list[str] = []
        if not preclose_refresh_due and refresh_mode != "full":
            start_scan_append_limit = max(0, int(_env_int("KIWOM_START_SCAN_REFRESH_APPEND_LIMIT", 120)))
            if start_scan_append_limit > 0:
                try:
                    refresh_positions = list(self.position_service.list_positions())
                except Exception:
                    refresh_positions = []
                try:
                    refresh_pending_orders = list(self.order_store.list_pending(100))
                except Exception:
                    refresh_pending_orders = []
                snapshot_rows = []
                for key in ("candidates", "rows", "items"):
                    value = candidate_snapshot.get(key)
                    if isinstance(value, list) and value:
                        snapshot_rows = list(value)
                        break
                targeted_scan_codes = _select_targeted_daily_refresh_codes(
                    provisional_recs=snapshot_rows,
                    positions=refresh_positions,
                    pending_orders=refresh_pending_orders,
                    limit=start_scan_append_limit,
                    preclose_mode=False,
                )
        scan_target_label = (
            f"codes={len(targeted_scan_codes)} append"
            if targeted_scan_codes
            else f"limit={scan_limit or 'FULL'}"
        )
        command_label = (
            f"in-process existing Kiwoom session "
            f"{'preclose_intraday ' if preclose_refresh_due else ''}scan "
            f"{scan_target_label} "
            f"timeout={timeout_sec:g}s"
        )
        self._save_state_patch(
            last_start_scan_refresh_attempt_at=attempted_at,
            last_start_scan_refresh_status="running",
            last_start_scan_refresh_error=None,
            last_start_scan_refresh_command=command_label,
            last_start_scan_refresh_progress={
                "done": 0,
                "total": None,
                "pass": 0,
                "cached": None,
                "missing": None,
                "coverage_scope": None,
                "coverage_scope_reason": None,
                "target_universe_size": None,
                "full_universe_size": None,
                "fresh_cache_count": None,
                "stale_cache_count_estimate": None,
                "updated_at": attempted_at,
            },
        )
        try:
            scan_kwargs: dict[str, Any] = {"scan_limit": scan_limit}
            if targeted_scan_codes:
                scan_kwargs["scan_codes"] = targeted_scan_codes
            if preclose_refresh_due:
                scan_kwargs["preclose_mode"] = True
            scan_result = self._run_real_scan_with_existing_session(**scan_kwargs)
            duration_sec = round(time.time() - started, 3)
            candidate_snapshot = self._load_candidate_snapshot(limit=100, force=True)
            fresh_after, fresh_reason_after, age_after = _scan_freshness_reason(candidate_snapshot.get("scanned_at"))
            result = {
                "ok": fresh_after,
                "refreshed": True,
                "reason": "start_scan_refresh_done" if fresh_after else "start_scan_refresh_still_stale",
                "duration_sec": duration_sec,
                "scan_result": scan_result,
                "coverage_scope": scan_result.get("coverage_scope"),
                "coverage_scope_reason": scan_result.get("coverage_scope_reason"),
                "target_universe_size": scan_result.get("target_universe_size", scan_result.get("universe_size")),
                "full_universe_size": scan_result.get("full_universe_size"),
                "fresh_cache_count": scan_result.get("fresh_cache_count"),
                "stale_cache_count_estimate": scan_result.get("stale_cache_count_estimate"),
                "publish_mode": scan_result.get("publish_mode"),
                "scan_interval_ms": scan_result.get("scan_interval_ms"),
                "scan_diagnostics": scan_result.get("scan_diagnostics"),
                "public_web_refresh": scan_result.get("public_web_refresh"),
                "snapshot_scanned_at": candidate_snapshot.get("scanned_at"),
                "snapshot_age_minutes": _safe_number(age_after, 3),
                "scan_blocker": fresh_reason_after,
            }
            self._save_state_patch(
                last_start_scan_refresh_status="ok" if fresh_after else "stale",
                last_start_scan_refresh_error=fresh_reason_after,
                last_start_scan_refresh_result=result,
            )
            append_jsonl_debug("autotrade_loop", "start_scan_refresh_done", result)
            return result
        except Exception as exc:
            duration_sec = round(time.time() - started, 3)
            error = str(exc)
            result = {
                "ok": False,
                "refreshed": True,
                "reason": "start_scan_refresh_failed",
                "duration_sec": duration_sec,
                "error": error,
                "previous_scan_blocker": scan_reason,
            }
            self._save_state_patch(
                last_start_scan_refresh_status="failed",
                last_start_scan_refresh_error=error,
                last_start_scan_refresh_result=result,
            )
            append_jsonl_debug("autotrade_loop", "start_scan_refresh_failed", result)
            return result
        finally:
            self._start_scan_refresh_lock.release()

    def _refresh_scan_during_real_cycle_if_needed(
        self,
        *,
        candidate_snapshot: dict[str, Any] | None,
        mode: str,
        buy_window_open: bool,
    ) -> dict[str, Any]:
        if self._normalize_autotrade_mode(mode) != "real":
            return {"ok": True, "attempted": False, "reason": "not_real_mode"}
        now = _now_kst()
        scan_fresh, scan_reason, scan_age = _scan_freshness_reason((candidate_snapshot or {}).get("scanned_at"))
        reference_snapshot_ready, reference_snapshot_reason = _reference_snapshot_start_ready(
            (candidate_snapshot or {}).get("scanned_at"),
            now=now,
        )
        preclose_refresh_minutes = _env_float(
            "KIWOM_PRECLOSE_SCAN_REFRESH_MAX_AGE_MINUTES",
            _PRECLOSE_SCAN_REFRESH_MAX_AGE_MINUTES,
        )
        try:
            preclose_window = bool(self.execution_service._is_preclose_window(_now_kst()))
        except Exception:
            preclose_window = False
        using_preclose_snapshot = str((candidate_snapshot or {}).get("source_kind") or "") == "preclose_intraday"
        candidate_snapshot_cache_refresh_due = bool(
            scan_fresh
            and not using_preclose_snapshot
            and scan_age is not None
            and scan_age >= float(_SNAPSHOT_REFRESH_MINUTES)
        )
        preclose_refresh_due = bool(
            preclose_window
            and (
                scan_age is None
                or scan_age > float(preclose_refresh_minutes)
                or not using_preclose_snapshot
            )
        )
        if preclose_refresh_due:
            if not using_preclose_snapshot:
                scan_reason = "Preclose intraday candidate scan is not ready."
            else:
                scan_reason = f"Preclose candidate scan is older than {int(preclose_refresh_minutes)} minutes."
            return {
                "ok": False,
                "attempted": False,
                "refreshed": False,
                "reason": "preclose_scheduler_snapshot_required",
                "scan_blocker": scan_reason,
                "snapshot_scanned_at": (candidate_snapshot or {}).get("scanned_at"),
                "snapshot_age_minutes": _safe_number(scan_age, 3),
                "preclose_refresh_max_age_minutes": _safe_number(preclose_refresh_minutes, 3),
            }
        if scan_fresh and not preclose_refresh_due:
            result = {
                "ok": True,
                "attempted": False,
                "reason": "scan_already_fresh",
                "snapshot_scanned_at": (candidate_snapshot or {}).get("scanned_at"),
                "snapshot_age_minutes": _safe_number(scan_age, 3),
                "real_scan_fresh": True,
                "real_scan_max_age_minutes": float(_REAL_SCAN_MAX_AGE_MINUTES),
                "candidate_snapshot_cache_refresh_due": candidate_snapshot_cache_refresh_due,
                "candidate_snapshot_cache_refresh_minutes": float(_SNAPSHOT_REFRESH_MINUTES),
            }
            result["freshness_note"] = _scan_freshness_note(
                snapshot_age_minutes=scan_age,
                real_scan_fresh=True,
            )
            if result["freshness_note"]:
                append_jsonl_debug("autotrade_loop", "scan_refresh_dual_threshold_state", dict(result))
            return result
        if not buy_window_open and reference_snapshot_ready:
            return {
                "ok": True,
                "attempted": False,
                "reason": "premarket_reference_snapshot",
                "scan_blocker": scan_reason,
                "snapshot_scanned_at": (candidate_snapshot or {}).get("scanned_at"),
                "snapshot_age_minutes": _safe_number(scan_age, 3),
                "real_scan_fresh": False,
                "reference_snapshot_ready": True,
                "reference_snapshot_reason": reference_snapshot_reason,
            }
        if preclose_refresh_due:
            if not using_preclose_snapshot:
                scan_reason = "Preclose intraday candidate scan is not ready."
            else:
                scan_reason = f"Preclose candidate scan is older than {int(preclose_refresh_minutes)} minutes."
        elif candidate_snapshot_cache_refresh_due:
            scan_reason = f"Candidate snapshot cache is older than {int(_SNAPSHOT_REFRESH_MINUTES)} minutes."
        if not buy_window_open:
            premarket_wait = _premarket_start_window_open(now=now)
            return {
                "ok": bool(premarket_wait),
                "attempted": False,
                "reason": "buy_window_closed",
                "scan_blocker": scan_reason,
                "snapshot_age_minutes": _safe_number(scan_age, 3),
            }
        if not bool(self.client.is_connected()):
            return {
                "ok": False,
                "attempted": False,
                "reason": "primary_session_disconnected",
                "scan_blocker": scan_reason,
                "snapshot_age_minutes": _safe_number(scan_age, 3),
            }

        refresh_kwargs: dict[str, Any] = {
            "max_age_minutes": (
                preclose_refresh_minutes
                if preclose_refresh_due
                else float(_SNAPSHOT_REFRESH_MINUTES)
                if candidate_snapshot_cache_refresh_due
                else None
            ),
        }
        result = dict(self._refresh_scan_before_real_start_if_needed(**refresh_kwargs))
        result["attempted"] = True
        if preclose_refresh_due:
            result["trigger"] = "runtime_preclose_scan_due"
        elif candidate_snapshot_cache_refresh_due:
            result["trigger"] = "runtime_buy_candidate_cache_due"
        else:
            result["trigger"] = "runtime_buy_scan_stale"
        result["previous_scan_blocker"] = scan_reason
        result["previous_snapshot_age_minutes"] = _safe_number(scan_age, 3)
        if preclose_refresh_due:
            result["preclose_refresh_max_age_minutes"] = _safe_number(preclose_refresh_minutes, 3)
        return result

    def prepare_preclose_current_price_rerank(self) -> dict[str, Any]:
        now = _now_kst()
        state = self.state_store.load()
        previous_preclose = (
            dict(state.get("preclose_rerank"))
            if isinstance(state.get("preclose_rerank"), dict)
            else {}
        )
        minute_of_day = now.hour * 60 + now.minute
        if not (13 * 60 + 50 <= minute_of_day < 14 * 60 + 35):
            result = {
                "ok": False,
                "phase": "prepare",
                "status": "blocked",
                "reason": "outside_preclose_prepare_window",
                "at": now.isoformat(timespec="seconds"),
            }
            result = _preserve_preclose_order_trace(
                result, previous=previous_preclose, now=now
            )
            self._save_state_patch(preclose_rerank=result)
            return result
        if not bool(self.client.is_connected()):
            result = {
                "ok": False,
                "phase": "prepare",
                "status": "blocked",
                "reason": "primary_session_disconnected",
                "at": now.isoformat(timespec="seconds"),
            }
            result = _preserve_preclose_order_trace(
                result, previous=previous_preclose, now=now
            )
            self._save_state_patch(preclose_rerank=result)
            return result
        if not self._start_scan_refresh_lock.acquire(blocking=False):
            result = {
                "ok": False,
                "phase": "prepare",
                "status": "running",
                "reason": "scan_refresh_in_progress",
                "at": now.isoformat(timespec="seconds"),
            }
            result = _preserve_preclose_order_trace(
                result, previous=previous_preclose, now=now
            )
            self._save_state_patch(preclose_rerank=result)
            return result
        started_at = now.isoformat(timespec="seconds")
        running_result = _preserve_preclose_order_trace(
            {
                "strategy_id": "shortterm_preclose_current_price_rerank",
                "phase": "prepare",
                "status": "running",
                "started_at": started_at,
                "orders_allowed": False,
            },
            previous=previous_preclose,
            now=now,
        )
        self._save_state_patch(preclose_rerank=running_result)
        try:
            scan_result = self._run_real_scan_with_existing_session(
                scan_limit=0,
                preclose_mode=False,
                scan_deadline=now.replace(hour=14, minute=35, second=0, microsecond=0),
            )
            result = {
                "ok": True,
                "strategy_id": "shortterm_preclose_current_price_rerank",
                "phase": "prepare",
                "status": "prepared",
                "started_at": started_at,
                "finished_at": _now_iso(),
                "snapshot_path": scan_result.get("path"),
                "snapshot_scanned_at": scan_result.get("scanned_at"),
                "universe_count": scan_result.get("universe_size"),
                "orders_allowed": False,
                "scan_result": scan_result,
            }
        except Exception as exc:
            result = {
                "ok": False,
                "strategy_id": "shortterm_preclose_current_price_rerank",
                "phase": "prepare",
                "status": "failed",
                "started_at": started_at,
                "finished_at": _now_iso(),
                "reason": "preclose_prepare_scan_failed",
                "error": str(exc),
                "orders_allowed": False,
            }
        finally:
            self._start_scan_refresh_lock.release()
        result = _preserve_preclose_order_trace(
            result,
            previous=previous_preclose,
            now=now,
        )
        self._save_state_patch(preclose_rerank=result)
        return result

    def run_preclose_current_price_rerank(self) -> dict[str, Any]:
        now = _now_kst()
        state = self.state_store.load()
        previous_preclose = (
            dict(state.get("preclose_rerank"))
            if isinstance(state.get("preclose_rerank"), dict)
            else {}
        )
        carried_order_trace = _preclose_order_trace(previous_preclose, now=now)
        carried_order_attempt_codes = list(
            carried_order_trace["order_attempt_codes"]
        )
        carried_order_attempt_groups = list(
            carried_order_trace["order_attempt_groups"]
        )
        carried_order_ids = list(carried_order_trace["order_ids"])
        carried_order_accepted_count = int(
            carried_order_trace["order_accepted_count"]
        )
        minute_of_day = now.hour * 60 + now.minute
        if not (14 * 60 + 40 <= minute_of_day < 15 * 60 + 15):
            result = {
                "ok": False,
                "phase": "rerank",
                "status": "blocked",
                "reason": "outside_preclose_submit_window",
                "at": now.isoformat(timespec="seconds"),
                "orders_allowed": False,
            }
            result = _preserve_preclose_order_trace(
                result,
                previous=previous_preclose,
                now=now,
            )
            self._save_state_patch(preclose_rerank=result)
            return result
        if not self._is_engine_active_state(str(state.get("engine_state") or "")):
            result = {
                "ok": False,
                "phase": "rerank",
                "status": "blocked",
                "reason": "autotrade_engine_inactive",
                "at": now.isoformat(timespec="seconds"),
                "orders_allowed": False,
            }
            result = _preserve_preclose_order_trace(
                result, previous=previous_preclose, now=now
            )
            self._save_state_patch(preclose_rerank=result)
            return result
        if not bool(self.client.is_connected()):
            result = {
                "ok": False,
                "phase": "rerank",
                "status": "blocked",
                "reason": "primary_session_disconnected",
                "at": now.isoformat(timespec="seconds"),
                "orders_allowed": False,
            }
            result = _preserve_preclose_order_trace(
                result, previous=previous_preclose, now=now
            )
            self._save_state_patch(preclose_rerank=result)
            return result
        candidate_snapshot = self._load_candidate_snapshot(limit=500, force=True)
        raw_candidates = list(candidate_snapshot.get("candidates") or [])
        candidate_universe_codes = _select_preclose_rerank_universe_codes(raw_candidates)
        quote_batch_size = _preclose_quote_batch_size()
        quote_universe_codes = list(candidate_universe_codes)
        candidate_code_set = set(candidate_universe_codes)
        live_setup_count = sum(
            1
            for row in raw_candidates
            if _normalize_symbol_code(_row_value(row, "code")) in candidate_code_set
            and _row_trade_setup(row) == "pullback"
        )
        shadow_universe_count = max(
            0,
            len(candidate_universe_codes) - live_setup_count,
        )
        if candidate_universe_codes and quote_batch_size <= 0:
            decision = build_preclose_rerank_decision(
                candidates=raw_candidates,
                snapshot_scanned_at=candidate_snapshot.get("scanned_at"),
                now=now,
                weights=_candidate_score_weights_from_state(state),
                scoring_version=SCORING_VERSION,
                runtime_commit=strategy_code_version(),
                quote_batch_size=quote_batch_size,
            )
            result = {
                **decision,
                "ok": False,
                "reason": "live_quote_cap_disabled",
                "candidate_universe_count": len(candidate_universe_codes),
                "quote_universe_count": len(quote_universe_codes),
                "shadow_universe_count": shadow_universe_count,
            }
            result = _preserve_preclose_order_trace(
                result, previous=previous_preclose, now=now
            )
            save_preclose_rerank_decision(result)
            self._save_state_patch(preclose_rerank=result)
            return result
        if not candidate_universe_codes:
            decision = build_preclose_rerank_decision(
                candidates=[],
                snapshot_scanned_at=candidate_snapshot.get("scanned_at"),
                now=now,
                weights=_candidate_score_weights_from_state(state),
                scoring_version=SCORING_VERSION,
                runtime_commit=strategy_code_version(),
                quote_batch_size=quote_batch_size,
            )
            result = {**decision, "ok": True, "reason": "no_eligible_candidates"}
            result = _preserve_preclose_order_trace(
                result, previous=previous_preclose, now=now
            )
            save_preclose_rerank_decision(result)
            self._save_state_patch(preclose_rerank=result)
            return result
        if not self._start_scan_refresh_lock.acquire(blocking=False):
            result = {
                "ok": False,
                "phase": "rerank",
                "status": "running",
                "reason": "scan_refresh_in_progress",
                "at": now.isoformat(timespec="seconds"),
                "orders_allowed": False,
            }
            result = _preserve_preclose_order_trace(
                result, previous=previous_preclose, now=now
            )
            self._save_state_patch(preclose_rerank=result)
            return result
        started_at = now.isoformat(timespec="seconds")
        self._save_state_patch(
            preclose_rerank={
                "strategy_id": "shortterm_preclose_current_price_rerank",
                "phase": "rerank",
                "status": "running",
                "started_at": started_at,
                "candidate_universe_count": len(candidate_universe_codes),
                "quote_universe_count": len(quote_universe_codes),
                "shadow_universe_count": shadow_universe_count,
                "order_attempt_codes": carried_order_attempt_codes,
                "order_attempt_groups": carried_order_attempt_groups,
                "order_attempt_count": len(carried_order_attempt_codes),
                "order_accepted_count": carried_order_accepted_count,
                "order_ids": carried_order_ids,
                "quote_batch_size": quote_batch_size,
                "orders_allowed": False,
            }
        )
        try:
            scan_result = self._run_real_scan_with_existing_session(
                scan_codes=quote_universe_codes,
                preclose_mode=True,
                preclose_quote_deadline=now.replace(
                    hour=15,
                    minute=15,
                    second=0,
                    microsecond=0,
                ),
            )
            blockers = list(scan_result.get("preclose_quote_blockers") or [])
            coverage_pct = float(scan_result.get("preclose_price_coverage_pct") or 0.0)
            expected_fingerprint = _code_membership_fingerprint(quote_universe_codes)
            actual_fingerprint = str(
                scan_result.get("preclose_resolved_universe_fingerprint") or ""
            )
            actual_count = int(
                scan_result.get("preclose_resolved_universe_count") or 0
            )
            if (
                actual_count != len(quote_universe_codes)
                or actual_fingerprint != expected_fingerprint
            ):
                blockers.append("preclose_quote_universe_mismatch")
            if coverage_pct < 100.0:
                blockers.append("live_price_coverage_incomplete")
            result = {
                "ok": not blockers,
                "strategy_id": "shortterm_preclose_current_price_rerank",
                "phase": "rerank",
                "status": "snapshot_ready" if not blockers else "blocked",
                "started_at": started_at,
                "finished_at": _now_iso(),
                "snapshot_path": scan_result.get("path"),
                "snapshot_scanned_at": scan_result.get("scanned_at"),
                "universe_count": len(quote_universe_codes),
                "candidate_universe_count": len(candidate_universe_codes),
                "quote_universe_count": len(quote_universe_codes),
                "shadow_universe_count": shadow_universe_count,
                "live_price_count": scan_result.get("intraday_price_count"),
                "price_coverage_pct": coverage_pct,
                "quote_batch_size": scan_result.get(
                    "preclose_quote_batch_size"
                ),
                "quote_batch_count": scan_result.get(
                    "preclose_quote_batch_count"
                ),
                "quote_completed_batch_count": scan_result.get(
                    "preclose_quote_completed_batch_count"
                ),
                "quote_deadline_reached": scan_result.get(
                    "preclose_quote_deadline_reached"
                ),
                "expected_universe_fingerprint": expected_fingerprint,
                "resolved_universe_count": actual_count,
                "resolved_universe_fingerprint": actual_fingerprint,
                "order_attempt_codes": carried_order_attempt_codes,
                "order_attempt_groups": carried_order_attempt_groups,
                "order_attempt_count": len(carried_order_attempt_codes),
                "order_accepted_count": carried_order_accepted_count,
                "order_ids": carried_order_ids,
                "quote_error_count": scan_result.get(
                    "preclose_quote_error_count"
                ),
                "quote_error_counts_by_class": scan_result.get(
                    "preclose_quote_error_counts_by_class"
                ),
                "quote_error_codes": scan_result.get(
                    "preclose_quote_error_codes"
                ),
                "blockers": sorted(set(blockers)),
                "orders_allowed": False,
                "scan_result": scan_result,
            }
        except Exception as exc:
            result = {
                "ok": False,
                "strategy_id": "shortterm_preclose_current_price_rerank",
                "phase": "rerank",
                "status": "failed",
                "started_at": started_at,
                "finished_at": _now_iso(),
                "reason": "preclose_rerank_scan_failed",
                "error": str(exc),
                "orders_allowed": False,
            }
        finally:
            self._start_scan_refresh_lock.release()
        result = _preserve_preclose_order_trace(
            result,
            previous=previous_preclose,
            now=now,
        )
        self._save_state_patch(preclose_rerank=result)
        return result

    def _runtime_context_for_consumers(
        self,
        state: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        state_store = getattr(self, "state_store", None)
        current_state = (
            dict(state)
            if isinstance(state, dict)
            else (
                state_store.load()
                if state_store is not None
                else {}
            )
        )
        active_profile = current_state.get(
            "active_runtime_parameter_profile"
        )
        engine_state = str(
            current_state.get("engine_state") or "STOPPED"
        ).upper()
        runtime_context: dict[str, Any] | None = None
        if isinstance(active_profile, dict):
            expected_session = (
                str(active_profile.get("session_date") or "")
                if self._is_engine_active_state(engine_state)
                else _now_kst().date()
            )
            try:
                validated = validate_runtime_profile(
                    active_profile,
                    expected_session_date=expected_session,
                )
                if (
                    str(
                        current_state.get(
                            "runtime_parameter_profile_fingerprint"
                        )
                        or ""
                    )
                    == str(validated.get("profile_fingerprint") or "")
                ):
                    runtime_context = _runtime_parameter_context(validated)
            except (TypeError, ValueError):
                pass
        if runtime_context is None:
            runtime_context = _runtime_parameter_context(
                _load_current_runtime_parameter_profile()
            )
        return _effective_premarket_runtime_context(
            runtime_context,
            current_state,
        )

    def _runtime_parameter_consumers_current(
        self,
        state: dict[str, Any] | None = None,
    ) -> bool:
        current_state = (
            dict(state)
            if isinstance(state, dict)
            else self.state_store.load()
        )
        policy = current_state.get("premarket_parameter_policy")
        if not isinstance(policy, dict):
            return False
        policy_id = str(policy.get("policy_id") or "")
        policy_status = str(
            current_state.get("premarket_parameter_policy_status") or ""
        )
        profile_fingerprint = str(
            current_state.get("runtime_parameter_profile_fingerprint") or ""
        )
        consumer_profile_fingerprint = str(
            current_state.get(
                "runtime_parameter_consumer_profile_fingerprint"
            )
            or ""
        )
        expected_profile_fingerprint = (
            self._current_expected_premarket_profile_fingerprint(current_state)
        )
        sealed_profile_fingerprint = (
            _current_session_sealed_runtime_profile_fingerprint()
        )
        return bool(
            policy_id
            and sealed_profile_fingerprint
            and re.fullmatch(r"[0-9a-f]{64}", profile_fingerprint)
            and consumer_profile_fingerprint == profile_fingerprint
            and consumer_profile_fingerprint == sealed_profile_fingerprint
            and (
                not expected_profile_fingerprint
                or consumer_profile_fingerprint
                == expected_profile_fingerprint
            )
            and str(policy.get("session_date") or "")
            == _now_kst().date().isoformat()
            and policy_status in {"ready", "fallback_ready"}
            and str(
                getattr(
                    self,
                    "_runtime_parameter_consumer_policy_id",
                    "",
                )
                or ""
            )
            == policy_id
        )

    @staticmethod
    def _current_expected_premarket_profile_fingerprint(
        state: dict[str, Any],
    ) -> str | None:
        expected = str(
            state.get("premarket_expected_runtime_profile_fingerprint") or ""
        ).strip()
        expected_session = str(
            state.get("premarket_expected_runtime_profile_session_date") or ""
        ).strip()
        if (
            expected_session == _now_kst().date().isoformat()
            and re.fullmatch(r"[0-9a-f]{64}", expected)
        ):
            return expected
        return None

    def _block_premarket_profile_fingerprint_contract(
        self,
        *,
        expected_profile_fingerprint: str,
        observed_profile_fingerprint: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        generated_at = _now_iso()
        reason = (
            "prepared runtime profile fingerprint does not match the "
            "trading API runtime profile"
        )
        self._runtime_parameter_consumer_policy_id = None
        self._save_state_patch(
            premarket_expected_runtime_profile_fingerprint=(
                expected_profile_fingerprint
            ),
            premarket_expected_runtime_profile_session_date=(
                _now_kst().date().isoformat()
            ),
            premarket_parameter_policy=None,
            premarket_parameter_policy_status="profile_fingerprint_mismatch",
            premarket_parameter_policy_error=reason,
            premarket_parameter_policy_generated_at=generated_at,
            runtime_parameter_consumer_profile_fingerprint=None,
            runtime_parameter_consumer_application=None,
            runtime_parameter_consumer_error=reason,
        )
        return {
            **dict(payload or {}),
            "ok": False,
            "status": "blocked",
            "apply_status": "profile_fingerprint_mismatch",
            "expected_profile_fingerprint": expected_profile_fingerprint,
            "runtime_parameter_profile_fingerprint": (
                observed_profile_fingerprint or None
            ),
            "consumer_profile_fingerprint": None,
            "premarket_parameter_policy": None,
            "premarket_parameter_policy_status": (
                "profile_fingerprint_mismatch"
            ),
            "premarket_parameter_policy_error": reason,
            "runtime_parameter_consumer_application": None,
            "runtime_parameter_consumer_error": reason,
        }

    def _activate_runtime_parameter_profile(
        self,
        runtime_profile: dict[str, Any],
        *,
        applied_at: str | None = None,
    ) -> dict[str, Any]:
        validated = validate_runtime_profile(
            runtime_profile,
            expected_session_date=_now_kst().date(),
        )
        context = _runtime_parameter_context(validated)
        effective_at = str(applied_at or _now_iso())
        lock = getattr(self, "_runtime_profile_lock", None)
        lock_context = lock if lock is not None else contextlib.nullcontext()
        with lock_context:
            self._save_state_patch(
                active_runtime_parameter_profile=context[
                    "runtime_profile"
                ],
                runtime_parameter_profile_status=context[
                    "profile_status"
                ],
                runtime_parameter_profile_source=context[
                    "candidate_score_source"
                ],
                runtime_parameter_profile_fingerprint=context[
                    "profile_fingerprint"
                ],
                runtime_parameter_profile_fallback_used=context[
                    "fallback_used"
                ],
                runtime_parameter_profile_fallback_reasons=context[
                    "fallback_reasons"
                ],
                runtime_parameter_profile_applied_at=effective_at,
                active_shortterm_parameter_profile=context[
                    "shortterm_profile"
                ],
                active_longterm_parameter_profile=context[
                    "longterm_profile"
                ],
                candidate_score_weights=context[
                    "candidate_score_weights"
                ],
                candidate_score_weights_applied_at=effective_at,
                candidate_score_source=context["candidate_score_source"],
                candidate_score_manual_approved_at=None,
                anomaly_risk_weights=context["anomaly_risk_weights"],
                anomaly_risk_weights_applied_at=effective_at,
                active_anomaly_parameters=context[
                    "anomaly_parameters"
                ],
                pending_candidate_score_weights=None,
                pending_runtime_parameter_profile=None,
                last_candidate_weight_optimization_at=effective_at,
                last_candidate_weight_optimization_status=(
                    "runtime_profile_applied"
                ),
                last_candidate_weight_optimization_error=None,
                last_candidate_weight_optimization_result={
                    "ok": True,
                    "status": "runtime_profile_applied",
                    "session_ready": True,
                    "rs_scoring_version": context["shortterm_profile"].get("rs_scoring_version"),
                    "profile_status": context["profile_status"],
                    "profile_fingerprint": context[
                        "profile_fingerprint"
                    ],
                    "fallback_used": context["fallback_used"],
                    "fallback_reasons": context["fallback_reasons"],
                    "selected_weights": context[
                        "candidate_score_weights"
                    ],
                },
                candidate_snapshot=None,
            )
        return context

    def _stage_runtime_parameter_profile(
        self,
        runtime_profile: dict[str, Any],
    ) -> dict[str, Any]:
        validated = validate_runtime_profile(
            runtime_profile,
            expected_session_date=_now_kst().date(),
        )
        context = _runtime_parameter_context(validated)
        staged_at = _now_iso()
        self._save_state_patch(
            pending_runtime_parameter_profile=context["runtime_profile"],
            pending_runtime_parameter_profile_fingerprint=context[
                "profile_fingerprint"
            ],
            pending_runtime_parameter_profile_staged_at=staged_at,
            last_candidate_weight_optimization_at=staged_at,
            last_candidate_weight_optimization_status=(
                "pending_cycle_boundary"
            ),
            last_candidate_weight_optimization_error=None,
            last_candidate_weight_optimization_result={
                "ok": True,
                "status": "staged",
                "apply_status": "pending_cycle_boundary",
                "rs_scoring_version": context["shortterm_profile"].get("rs_scoring_version"),
                "profile_status": context["profile_status"],
                "profile_fingerprint": context["profile_fingerprint"],
                "fallback_used": context["fallback_used"],
                "fallback_reasons": context["fallback_reasons"],
                "selected_weights": context["candidate_score_weights"],
            },
        )
        return context

    def refresh_candidate_scan(
        self,
        *,
        score_weights: dict[str, Any] | RecommendationWeights | None = None,
        anomaly_risk_weights: dict[str, Any] | None = None,
        source: str = "api",
    ) -> dict[str, Any]:
        current_state = self.state_store.load()
        engine_state = str(current_state.get("engine_state", "STOPPED")).upper()
        if self._is_engine_active_state(engine_state):
            result = {
                "ok": False,
                "refreshed": False,
                "reason": "scan_refresh_blocked_engine_active",
                "error": "Stop the autotrade engine before refreshing the candidate scan.",
            }
            self._save_state_patch(
                last_start_scan_refresh_status="blocked",
                last_start_scan_refresh_error=result["error"],
                last_start_scan_refresh_result=result,
            )
            state = self.get_autotrade_state()
            return {
                "ok": False,
                "message": result["error"],
                "scan_refresh": result,
                "state": state,
            }

        if score_weights is not None:
            raise ValueError(
                "Manual recommendation score weights are disabled; "
                "the current-session runtime profile is authoritative."
            )
        runtime_context = self._activate_runtime_parameter_profile(
            _load_current_runtime_parameter_profile()
        )
        applied_weights = runtime_context["candidate_score_weights"]
        applied_anomaly_risk_weights = _live_anomaly_risk_weights(
            runtime_context["runtime_profile"],
            anomaly_risk_weights
            if anomaly_risk_weights is not None
            else runtime_context["anomaly_risk_weights"],
        )
        applied_at = _now_iso()
        source_text = runtime_context["candidate_score_source"]
        self._save_state_patch(
            candidate_score_weights=applied_weights,
            candidate_score_weights_applied_at=applied_at,
            candidate_score_source=source_text,
            candidate_score_manual_approved_at=None,
            anomaly_risk_weights=applied_anomaly_risk_weights,
            anomaly_risk_weights_applied_at=applied_at,
            candidate_snapshot=None,
        )
        scan_result = self._refresh_scan_before_real_start_if_needed(ignore_cooldown=True)
        candidate_snapshot = self._load_candidate_snapshot(limit=100, force=True)
        candidate_snapshot_scanned_at = candidate_snapshot.get("scanned_at")
        self._save_state_patch(
            candidate_score_weights=applied_weights,
            candidate_score_weights_applied_at=applied_at,
            candidate_score_source=source_text,
            candidate_score_manual_approved_at=None,
            anomaly_risk_weights=applied_anomaly_risk_weights,
            anomaly_risk_weights_applied_at=applied_at,
            candidate_snapshot_scanned_at=candidate_snapshot_scanned_at,
            candidate_snapshot_count=int(candidate_snapshot.get("candidate_count", 0) or 0),
        )
        state = self.get_autotrade_state()
        reason = str(scan_result.get("error") or scan_result.get("scan_blocker") or scan_result.get("reason") or "").strip()
        return {
            "ok": bool(scan_result.get("ok")),
            "message": (
                "최신 후보 스캔 갱신이 완료되었습니다."
                if scan_result.get("ok")
                else reason or "후보 스캔 갱신을 완료하지 못했습니다."
            ),
            "scan_refresh": scan_result,
            "candidate_score_weights": applied_weights,
            "candidate_score_weights_applied_at": applied_at,
            "candidate_score_source": source_text,
            "runtime_parameter_profile_status": runtime_context[
                "profile_status"
            ],
            "runtime_parameter_profile_fingerprint": runtime_context[
                "profile_fingerprint"
            ],
            "runtime_parameter_profile_fallback_reasons": runtime_context[
                "fallback_reasons"
            ],
            "anomaly_risk_weights": applied_anomaly_risk_weights,
            "anomaly_risk_weights_applied_at": applied_at,
            "candidate_snapshot_scanned_at": candidate_snapshot_scanned_at,
            "candidate_snapshot_count": int(candidate_snapshot.get("candidate_count", 0) or 0),
            "state": state,
        }

    def _auto_optimize_candidate_weights_before_start(
        self,
        *,
        refresh_scan: bool = True,
        stage_for_cycle_boundary: bool = False,
    ) -> dict[str, Any]:
        # Compatibility entrypoint only. Public simulation artifacts are
        # research evidence and never authorize runtime scoring parameters.
        del refresh_scan, stage_for_cycle_boundary
        return self.optimize_candidate_weights_before_market()

    def _sanitize_candidate_weight_state(
        self,
        state: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        current_state = dict(state) if isinstance(state, dict) else self.state_store.load()
        expected_profile_fingerprint = (
            self._current_expected_premarket_profile_fingerprint(current_state)
        )
        active_profile_fingerprint = str(
            current_state.get("runtime_parameter_profile_fingerprint") or ""
        )
        if (
            expected_profile_fingerprint
            and active_profile_fingerprint != expected_profile_fingerprint
        ):
            blocked = self._block_premarket_profile_fingerprint_contract(
                expected_profile_fingerprint=expected_profile_fingerprint,
                observed_profile_fingerprint=active_profile_fingerprint,
            )
            return self.state_store.load(), {
                "remediated": False,
                "reason": "runtime_profile_fingerprint_contract_mismatch",
                "apply_status": blocked["apply_status"],
                "error": blocked["premarket_parameter_policy_error"],
            }
        source = str(current_state.get("candidate_score_source") or "").strip()
        if _candidate_weight_state_is_live_eligible(current_state):
            if self._runtime_parameter_consumers_current(current_state):
                return current_state, {
                    "remediated": False,
                    "reason": "weight_state_eligible",
                }
            context = self._runtime_context_for_consumers(current_state)
            finalized = self._finalize_premarket_parameter_policy(
                {
                    "ok": True,
                    "status": "ready",
                    "phase": "runtime_consumer_restore",
                    "apply_status": "runtime_consumers_restored",
                },
                runtime_profile=context["runtime_profile"],
            )
            return self.state_store.load(), {
                "remediated": bool(finalized.get("ok")),
                "reason": (
                    "runtime_consumers_restored"
                    if finalized.get("ok")
                    else "runtime_consumer_restore_blocked"
                ),
                "apply_status": finalized.get("apply_status"),
                "error": finalized.get(
                    "premarket_parameter_policy_error"
                ),
            }

        prior_weights = current_state.get("candidate_score_weights")
        context = self._activate_runtime_parameter_profile(
            _load_current_runtime_parameter_profile(),
            applied_at=_now_iso(),
        )
        finalized = self._finalize_premarket_parameter_policy(
            {
                "ok": True,
                "status": "ready",
                "phase": "runtime_profile_remediation",
                "apply_status": "runtime_profile_applied",
            },
            runtime_profile=context["runtime_profile"],
        )
        if not finalized.get("ok"):
            self._save_state_patch(
                pending_runtime_parameter_profile=context[
                    "runtime_profile"
                ],
                pending_runtime_parameter_profile_fingerprint=context[
                    "profile_fingerprint"
                ],
            )
        return self.state_store.load(), {
            "remediated": True,
            "reason": (
                "non_runtime_score_state_replaced"
                if finalized.get("ok")
                else "runtime_profile_remediation_blocked"
            ),
            "prior_source": source or None,
            "prior_weights": prior_weights,
            "effective_weights": context["candidate_score_weights"],
            "profile_fingerprint": context["profile_fingerprint"],
            "apply_status": finalized.get("apply_status"),
            "error": finalized.get(
                "premarket_parameter_policy_error"
            ),
        }

    def _apply_pending_candidate_weights_at_cycle_boundary(
        self,
        state: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        current_state = dict(state) if isinstance(state, dict) else self.state_store.load()
        pending = current_state.get(
            "pending_runtime_parameter_profile"
        )
        if not isinstance(pending, dict):
            if isinstance(
                current_state.get("pending_candidate_score_weights"),
                dict,
            ):
                self._save_state_patch(
                    pending_candidate_score_weights=None,
                )
                return self.state_store.load(), {
                    "applied": False,
                    "reason": "legacy_pending_weights_removed",
                }
            return current_state, {
                "applied": False,
                "reason": "no_pending_runtime_profile",
            }
        try:
            context = self._activate_runtime_parameter_profile(
                pending,
                applied_at=_now_iso(),
            )
        except (TypeError, ValueError) as exc:
            self._save_state_patch(
                pending_runtime_parameter_profile=None,
                pending_runtime_parameter_profile_fingerprint=None,
                last_candidate_weight_optimization_status=(
                    "pending_runtime_profile_rejected"
                ),
                last_candidate_weight_optimization_error=str(exc),
            )
            return self.state_store.load(), {
                "applied": False,
                "reason": "pending_runtime_profile_invalid",
                "error": str(exc),
            }
        finalized = self._finalize_premarket_parameter_policy(
            {
                "ok": True,
                "status": "ready",
                "phase": "cycle_boundary_profile_apply",
                "apply_status": "runtime_profile_applied",
            },
            runtime_profile=context["runtime_profile"],
        )
        if not finalized.get("ok"):
            self._save_state_patch(
                pending_runtime_parameter_profile=pending,
                pending_runtime_parameter_profile_fingerprint=context[
                    "profile_fingerprint"
                ],
                last_candidate_weight_optimization_status=(
                    str(finalized.get("apply_status") or "apply_blocked")
                ),
                last_candidate_weight_optimization_error=(
                    finalized.get("premarket_parameter_policy_error")
                ),
            )
            return self.state_store.load(), {
                "applied": False,
                "reason": str(
                    finalized.get("apply_status") or "apply_blocked"
                ),
                "error": finalized.get(
                    "premarket_parameter_policy_error"
                ),
                "profile_fingerprint": context["profile_fingerprint"],
            }
        return self.state_store.load(), {
            "applied": True,
            "applied_at": _now_iso(),
            "profile_fingerprint": context["profile_fingerprint"],
            "weights": context["candidate_score_weights"],
            "consumer_application": finalized.get(
                "runtime_parameter_consumer_application"
            ),
        }

    def _finalize_premarket_parameter_policy(
        self,
        payload: dict[str, Any],
        *,
        runtime_profile: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        state = self.state_store.load()
        effective_runtime_profile = (
            runtime_profile
            if isinstance(runtime_profile, dict)
            else (
                state.get("active_runtime_parameter_profile")
                if isinstance(
                    state.get("active_runtime_parameter_profile"),
                    dict,
                )
                else _load_current_runtime_parameter_profile()
            )
        )
        runtime_context = _runtime_parameter_context(
            effective_runtime_profile
        )
        expected_profile_fingerprint = (
            self._current_expected_premarket_profile_fingerprint(state)
        )
        if (
            expected_profile_fingerprint
            and runtime_context["profile_fingerprint"]
            != expected_profile_fingerprint
        ):
            return self._block_premarket_profile_fingerprint_contract(
                expected_profile_fingerprint=expected_profile_fingerprint,
                observed_profile_fingerprint=runtime_context[
                    "profile_fingerprint"
                ],
                payload=payload,
            )
        selected_weights = runtime_context["candidate_score_weights"]
        candidate_score_source = runtime_context[
            "candidate_score_source"
        ]
        now_kst = _now_kst()
        market_context = _premarket_market_context(state, now=now_kst)
        if not market_context["ready"]:
            try:
                refreshed_candidate_snapshot = self._load_candidate_snapshot(
                    force=False
                )
            except (OSError, RuntimeError, TypeError, ValueError):
                refreshed_candidate_snapshot = None
            if isinstance(refreshed_candidate_snapshot, dict):
                state = {
                    **state,
                    "candidate_snapshot": refreshed_candidate_snapshot,
                }
                market_context = _premarket_market_context(
                    state,
                    now=now_kst,
                )
        market_regime = market_context["regime"]
        selected_regime = str(market_regime.get("name") or "defensive")
        market_inputs_ready = bool(market_context["ready"])
        market_data_fresh = market_inputs_ready
        market_strength = (
            derive_market_strength(
                market_risk_off_score=market_regime.get(
                    "market_risk_off_score"
                ),
                breadth_weakness_score=market_regime.get(
                    "group_breadth_weakness_score"
                ),
                context_weakness_score=market_regime.get(
                    "context_weakening_score"
                ),
            )
            if market_inputs_ready
            else None
        )
        position_service = getattr(self, "position_service", None)
        try:
            positions = (
                position_service.list_positions()
                if position_service is not None
                else []
            )
            position_snapshot_ready = bool(
                position_service is not None
                and isinstance(positions, list)
            )
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            positions = []
            position_snapshot_ready = False
        mode = str(state.get("mode") or "paper").strip().lower()
        try:
            account_payload = self._cached_account_payload()
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            account_payload = None
        cash_balance = float(state.get("paper_cash_balance") or 0.0)
        if mode == "real":
            cash_balance = float(
                self._available_cash_from_account(account_payload)
            )
        account_equity = self._account_equity(
            account_payload,
            cash_balance=cash_balance,
        )
        if mode != "real":
            account_equity = max(
                account_equity,
                cash_balance
                + sum(
                    max(0, _safe_int(row.get("qty"), 0))
                    * float(_safe_number(row.get("avg_price"), 4) or 0.0)
                    for row in positions
                ),
            )
        try:
            order_store = getattr(self, "order_store", None)
            if order_store is None:
                pending_orders = [] if mode != "real" else None
            else:
                raw_pending_orders = order_store.list_pending(200)
                pending_orders = (
                    list(raw_pending_orders)
                    if raw_pending_orders is not None
                    else None
                )
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            pending_orders = None
        strategy_capital = _strategy_capital_policy_trace(
            mode=mode,
            positions=positions if position_snapshot_ready else None,
            pending_orders=pending_orders,
            broker_orderable_cash_krw=cash_balance,
        )
        if mode == "real":
            account_equity = float(
                strategy_capital.get("strategy_planning_capital_krw") or 0.0
            )
            current_invested_notional = float(
                strategy_capital.get("strategy_holdings_cost_krw") or 0.0
            )
            pending_buy_notional = float(
                strategy_capital.get("working_buy_reservations_krw") or 0.0
            )
        else:
            current_invested_notional = _conservative_invested_notional_krw(
                positions,
                unknown_position_fallback_krw=account_equity,
            )
            pending_buy_notional = _conservative_pending_buy_notional_krw(
                pending_orders,
                unknown_order_fallback_krw=account_equity,
            )
        account_equity_ready = bool(account_equity > 0.0)
        if mode == "real":
            account_equity_ready = bool(
                account_equity_ready
                and strategy_capital.get("ready") is True
                and _financial_snapshot_ready(account_payload)
                and not self._background_account_refresh_due(
                    account_payload
                )
            )
            position_snapshot_ready = bool(
                position_snapshot_ready
                and _live_sync_context_is_fresh(
                    _normalized_live_sync_context(state)
                )
            )
        previous_policy = (
            state.get("premarket_parameter_policy")
            if isinstance(state.get("premarket_parameter_policy"), dict)
            else None
        )
        sessions_in_regime = max(
            0,
            int(state.get("premarket_profile_sessions_in_regime") or 0),
        )
        previous_session = (
            str(previous_policy.get("session_date") or "")
            if previous_policy
            else ""
        )
        generated_at = _now_iso()
        try:
            policy = build_premarket_parameter_policy(
                runtime_profile=effective_runtime_profile,
                candidate_score_weights=selected_weights,
                anomaly_risk_weights=(
                    _anomaly_risk_weights_from_state(state)
                    if _candidate_weight_state_is_live_eligible(state)
                    else runtime_context["anomaly_risk_weights"]
                ),
                account_equity_krw=(
                    account_equity
                    if account_equity > 0.0
                    else None
                ),
                current_invested_notional_krw=current_invested_notional,
                pending_buy_notional_krw=pending_buy_notional,
                market_strength=market_strength,
                market_risk_off_score=market_regime.get(
                    "market_risk_off_score"
                ),
                breadth_weakness_score=market_regime.get(
                    "group_breadth_weakness_score"
                ),
                context_weakness_score=market_regime.get(
                    "context_weakening_score"
                ),
                selected_regime=selected_regime,
                readiness={
                    "profile_fresh": bool(
                        runtime_context["profile_fingerprint"]
                        and (
                            mode != "real"
                            or runtime_context["profile_fingerprint"]
                            == _current_session_sealed_runtime_profile_fingerprint(now=now_kst)
                        )
                    ),
                    "market_data_fresh": market_data_fresh,
                    "account_equity_ready": account_equity_ready,
                    "position_snapshot_ready": position_snapshot_ready,
                },
                previous_policy=previous_policy,
                sessions_in_regime=sessions_in_regime,
                candidate_score_source=candidate_score_source,
                session_date=now_kst.date(),
                generated_at=generated_at,
            )
        except (TypeError, ValueError, OSError) as exc:
            error_text = str(exc)
            self._save_state_patch(
                premarket_parameter_policy_status="config_error",
                premarket_parameter_policy_error=error_text,
                premarket_parameter_policy_generated_at=generated_at,
                premarket_market_data_source=market_context["source"],
            )
            return {
                **payload,
                "premarket_parameter_policy": None,
                "premarket_parameter_policy_status": "config_error",
                "premarket_parameter_policy_error": error_text,
            }
        current_regime = str(policy.get("selected_regime") or "defensive")
        previous_regime = (
            str(previous_policy.get("selected_regime") or "")
            if previous_policy
            else ""
        )
        next_sessions_in_regime = (
            sessions_in_regime
            if previous_session == now_kst.date().isoformat()
            else (
                sessions_in_regime + 1
                if previous_regime == current_regime
                else 0
            )
        )
        policy_status = (
            "fallback_ready"
            if policy.get("fallback_used")
            else "ready"
        )
        atomic_application = (
            policy.get("atomic_application")
            if isinstance(policy.get("atomic_application"), dict)
            else {}
        )
        readiness_state = (
            atomic_application.get("readiness")
            if isinstance(
                atomic_application.get("readiness"),
                dict,
            )
            else {}
        )
        required_readiness = [
            str(key)
            for key in list(
                atomic_application.get("required_readiness") or []
            )
            if str(key)
        ]
        readiness_blockers = [
            key
            for key in required_readiness
            if readiness_state.get(key) is not True
        ]
        real_readiness_blocked = bool(
            mode == "real" and readiness_blockers
        )
        requested_status = str(payload.get("status") or "")
        policy_shortterm = (
            policy.get("shortterm", {}).get("effective_profile")
            if isinstance(policy.get("shortterm"), dict)
            else None
        )
        if not isinstance(policy_shortterm, dict):
            policy_shortterm = runtime_context["shortterm_profile"]
        policy_shortterm = _bounded_runtime_shortterm_profile(
            policy_shortterm
        )
        active_allocation = (
            deepcopy(policy.get("active_allocation_parameters"))
            if isinstance(
                policy.get("active_allocation_parameters"),
                dict,
            )
            else {}
        )
        consumer_result: dict[str, Any] | None = None
        consumer_error: str | None = None
        if requested_status != "staged":
            try:
                execution_apply = getattr(
                    getattr(self, "execution_service", None),
                    "apply_runtime_parameters",
                    None,
                )
                risk_apply = getattr(
                    getattr(self, "risk_service", None),
                    "apply_runtime_parameters",
                    None,
                )
                if callable(execution_apply):
                    consumer_result = execution_apply(
                        shortterm_profile=policy_shortterm,
                        active_allocation_parameters=active_allocation,
                    )
                elif callable(risk_apply):
                    consumer_result = risk_apply(
                        shortterm_profile=policy_shortterm,
                        active_allocation_parameters=active_allocation,
                    )
                else:
                    raise RuntimeError(
                        "runtime parameter trade consumer is unavailable"
                    )
                if not isinstance(consumer_result, dict) or (
                    consumer_result.get("applied") is not True
                ):
                    raise RuntimeError(
                        "runtime parameter trade consumer did not apply"
                    )
                if consumer_result.get("orders_authorized") is True or int(
                    consumer_result.get("orders_submitted") or 0
                ) != 0:
                    raise RuntimeError(
                        "parameter application must not authorize or submit orders"
                    )
            except (
                AttributeError,
                KeyError,
                OSError,
                RuntimeError,
                TypeError,
                ValueError,
            ) as exc:
                consumer_error = str(exc)
        consumer_apply_blocked = bool(
            requested_status != "staged" and consumer_error
        )
        application_blocked = bool(
            real_readiness_blocked or consumer_apply_blocked
        )
        blocked_error = (
            "missing readiness: " + ", ".join(readiness_blockers)
            if real_readiness_blocked
            else consumer_error
        )
        if requested_status != "staged":
            self._runtime_parameter_consumer_policy_id = (
                str(policy.get("policy_id") or "")
                if not application_blocked
                else None
            )
        if application_blocked:
            policy_status = (
                "blocked_readiness"
                if real_readiness_blocked
                else "consumer_apply_failed"
            )
            self._save_state_patch(
                premarket_parameter_policy=None,
                premarket_parameter_policy_status=policy_status,
                premarket_parameter_policy_error=blocked_error,
                premarket_parameter_policy_generated_at=generated_at,
                premarket_market_data_source=market_context["source"],
                premarket_parameter_policy_readiness_blockers=(
                    readiness_blockers
                ),
                runtime_parameter_consumer_application=consumer_result,
                runtime_parameter_consumer_error=consumer_error,
                runtime_parameter_consumer_profile_fingerprint=None,
                strategy_capital_policy=strategy_capital,
            )
        elif requested_status != "staged":
            self._save_state_patch(
                premarket_parameter_policy=policy,
                premarket_parameter_policy_status=policy_status,
                premarket_parameter_policy_error=None,
                premarket_parameter_policy_generated_at=generated_at,
                premarket_market_data_source=market_context["source"],
                premarket_profile_sessions_in_regime=(
                    next_sessions_in_regime
                ),
                runtime_parameter_consumer_application=consumer_result,
                runtime_parameter_consumer_error=None,
                runtime_parameter_consumer_profile_fingerprint=runtime_context[
                    "profile_fingerprint"
                ],
                strategy_capital_policy=strategy_capital,
            )
        return {
            **payload,
            "ok": (
                False
                if application_blocked
                else bool(payload.get("ok"))
            ),
            "status": (
                "blocked"
                if application_blocked
                else payload.get("status")
            ),
            "apply_status": (
                (
                    "readiness_blocked"
                    if real_readiness_blocked
                    else "consumer_apply_failed"
                )
                if application_blocked
                else payload.get("apply_status")
            ),
            "premarket_parameter_policy": policy,
            "premarket_parameter_policy_status": (
                "staged"
                if requested_status == "staged"
                and not application_blocked
                else policy_status
            ),
            "premarket_parameter_policy_error": blocked_error,
            "strategy_capital_policy": strategy_capital,
            "premarket_parameter_policy_readiness_blockers": (
                readiness_blockers
            ),
            "runtime_parameter_profile_status": runtime_context[
                "profile_status"
            ],
            "runtime_parameter_profile_source": runtime_context[
                "candidate_score_source"
            ],
            "runtime_parameter_profile_fingerprint": runtime_context[
                "profile_fingerprint"
            ],
            "runtime_parameter_profile_fallback_used": runtime_context[
                "fallback_used"
            ],
            "runtime_parameter_profile_fallback_reasons": runtime_context[
                "fallback_reasons"
            ],
            "shortterm_parameter_profile": policy_shortterm,
            "longterm_parameter_profile": runtime_context[
                "longterm_profile"
            ],
            "runtime_parameter_consumer_application": consumer_result,
            "runtime_parameter_consumer_error": consumer_error,
            "expected_profile_fingerprint": expected_profile_fingerprint,
            "consumer_profile_fingerprint": (
                runtime_context["profile_fingerprint"]
                if requested_status != "staged" and not application_blocked
                else None
            ),
        }

    def optimize_candidate_weights_before_market(
        self,
        *,
        expected_profile_fingerprint: str | None = None,
    ) -> dict[str, Any]:
        state = self.state_store.load()
        engine_state = str(state.get("engine_state") or "STOPPED").upper()
        runtime_profile = _load_current_runtime_parameter_profile()
        runtime_context = _runtime_parameter_context(runtime_profile)
        active_fingerprint = str(
            state.get("runtime_parameter_profile_fingerprint") or ""
        )
        requested_fingerprint = runtime_context["profile_fingerprint"]
        explicit_expected_fingerprint = str(
            expected_profile_fingerprint or ""
        ).strip()
        if explicit_expected_fingerprint and not re.fullmatch(
            r"[0-9a-f]{64}",
            explicit_expected_fingerprint,
        ):
            raise ValueError(
                "expected_profile_fingerprint must be a lowercase SHA-256"
            )
        sealed_expected_fingerprint = (
            explicit_expected_fingerprint
            or self._current_expected_premarket_profile_fingerprint(state)
        )
        if explicit_expected_fingerprint:
            self._save_state_patch(
                premarket_expected_runtime_profile_fingerprint=(
                    explicit_expected_fingerprint
                ),
                premarket_expected_runtime_profile_session_date=(
                    _now_kst().date().isoformat()
                ),
            )
            state = self.state_store.load()
        if (
            sealed_expected_fingerprint
            and requested_fingerprint != sealed_expected_fingerprint
        ):
            return self._block_premarket_profile_fingerprint_contract(
                expected_profile_fingerprint=sealed_expected_fingerprint,
                observed_profile_fingerprint=requested_fingerprint,
            )
        if self._is_engine_active_state(engine_state):
            if (
                active_fingerprint == requested_fingerprint
                and _candidate_weight_state_is_live_eligible(state)
            ):
                return self._finalize_premarket_parameter_policy(
                    {
                    "ok": True,
                    "status": "ready",
                    "phase": "premarket_weights",
                    "apply_status": "already_active_profile",
                    "selected_weights": runtime_context[
                        "candidate_score_weights"
                    ],
                    "candidate_score_source": runtime_context[
                        "candidate_score_source"
                    ],
                    "runtime_profile": runtime_profile,
                    "profile_status": runtime_context["profile_status"],
                    "profile_fingerprint": requested_fingerprint,
                    "fallback_used": runtime_context["fallback_used"],
                    "fallback_reasons": runtime_context[
                        "fallback_reasons"
                    ],
                    },
                    runtime_profile=runtime_profile,
                )
            self._stage_runtime_parameter_profile(runtime_profile)
            return self._finalize_premarket_parameter_policy(
                {
                    "ok": True,
                    "status": "staged",
                    "phase": "premarket_weights",
                    "apply_status": "pending_cycle_boundary",
                    "selected_weights": runtime_context[
                        "candidate_score_weights"
                    ],
                    "candidate_score_source": runtime_context[
                        "candidate_score_source"
                    ],
                    "runtime_profile": runtime_profile,
                    "profile_status": runtime_context["profile_status"],
                    "profile_fingerprint": requested_fingerprint,
                    "fallback_used": runtime_context["fallback_used"],
                    "fallback_reasons": runtime_context[
                        "fallback_reasons"
                    ],
                },
                runtime_profile=runtime_profile,
            )

        applied = self._activate_runtime_parameter_profile(
            runtime_profile
        )
        return self._finalize_premarket_parameter_policy({
            "ok": True,
            "status": "ready",
            "phase": "premarket_weights",
            "apply_status": "runtime_profile_applied",
            "selected_weights": applied["candidate_score_weights"],
            "candidate_score_source": applied["candidate_score_source"],
            "runtime_profile": applied["runtime_profile"],
            "profile_status": applied["profile_status"],
            "profile_fingerprint": applied["profile_fingerprint"],
            "fallback_used": applied["fallback_used"],
            "fallback_reasons": applied["fallback_reasons"],
        })

    def _buy_window_status(self) -> tuple[bool, str | None]:
        return self.risk_service.buy_window_status(now=_now_kst())

    def _runtime_execution_status(self, payload: dict[str, Any]) -> str:
        base_status = str(payload.get("execution_status") or "wait")
        current_price = _safe_number(payload.get("effective_current_price"), 2)
        entry_min = _safe_number(payload.get("entry_min"), 2)
        entry_max = _safe_number(payload.get("entry_max"), 2)
        context_brake_enabled = payload.get("context_brake_enabled") is not False
        context_weakening = _safe_number(payload.get("context_weakening_score"), 2) or 0.0
        effective_context_weakening = context_weakening if context_brake_enabled else 0.0
        trade_plan = payload.get("trade_plan") if isinstance(payload.get("trade_plan"), dict) else {}
        trade_setup = str(payload.get("trade_setup") or trade_plan.get("trade_setup") or "").lower()
        if base_status == "chase_forbidden":
            return "chase_forbidden"
        if payload.get("group_live_block"):
            return "wait"
        if current_price is None or entry_min is None or entry_max is None:
            return base_status
        wait_tolerance_pct = max(
            0.0,
            float(
                _safe_number(
                    payload.get("wait_now_tolerance_pct"),
                    4,
                )
                or 0.0
            ),
        )
        distance_to_entry_pct = _distance_to_entry_pct_v2(
            current_price=current_price,
            entry_min=entry_min,
            entry_max=entry_max,
        )
        within_wait_tolerance = bool(
            base_status == "wait"
            and distance_to_entry_pct is not None
            and distance_to_entry_pct <= wait_tolerance_pct
        )
        if (
            current_price > entry_max
            and not within_wait_tolerance
        ):
            return "chase_forbidden"
        if effective_context_weakening >= 70.0:
            return "wait"
        if effective_context_weakening >= 58.0 and trade_setup in {"breakout", "rebound"}:
            return "wait"
        if entry_min <= current_price <= entry_max or within_wait_tolerance:
            return "now"
        return "wait"

    def _candidate_tier_for_runtime(self, payload: dict[str, Any]) -> str:
        if payload.get("block_reason"):
            return "blocked"
        if payload.get("actionable"):
            return "ready"
        if str(payload.get("runtime_execution_status") or "") == "now" or payload.get("preflight_ready"):
            return "priority"
        return "monitor"

    def _watch_level_for_candidate(self, payload: dict[str, Any]) -> tuple[str, str]:
        if payload.get("block_reason"):
            return "NONE", str(payload.get("block_reason"))
        blockers = list(payload.get("preflight_blockers") or [])
        if payload.get("group_live_block"):
            return "WATCH_EXIT", str(payload.get("group_live_block_reason") or payload.get("group_live_reason") or "Live group breakdown is active.")
        group_live_signal = str(payload.get("group_live_signal") or "").upper()
        if group_live_signal == "GROUP_BREAKDOWN":
            return "WATCH_TIGHT", str(payload.get("group_live_reason") or "Live group breakdown is active.")
        context_brake_enabled = payload.get("context_brake_enabled") is not False
        context_weakening = (_safe_number(payload.get("context_weakening_score"), 2) or 0.0) if context_brake_enabled else 0.0
        if context_weakening >= 70.0:
            return "WATCH_EXIT", "Leader and breadth weakness are severe."
        if context_weakening >= 58.0:
            return "WATCH_TIGHT", "Late follow-through risk is elevated."
        current_price = _safe_number(payload.get("effective_current_price"), 2)
        runtime_execution_status = str(payload.get("runtime_execution_status") or payload.get("execution_status") or "wait")
        if runtime_execution_status == "chase_forbidden":
            return "NONE", "Price is above the allowed chase range."
        if blockers:
            return "SLOW", blockers[0]
        if runtime_execution_status == "now" and payload.get("preflight_ready") and current_price is not None:
            return "FAST", "Entry conditions are live now."
        if payload.get("preflight_ready"):
            if payload.get("buy_window_open") is False:
                return "MEDIUM", str(payload.get("buy_gate_reason") or "Candidate is eligible but not in the live entry window yet.")
            return "MEDIUM", "Candidate is eligible and waiting for the entry range."
        return "SLOW", "Candidate is watch-only for now."

    def _decorate_candidate_for_runtime(
        self,
        payload: dict[str, Any],
        *,
        mode: str,
        available_cash: float,
        account_equity: float,
        price_map: dict[str, float] | None = None,
        source_by_code: dict[str, str] | None = None,
        buy_window_open: bool,
        buy_gate_reason: str | None,
        snapshot_built_at: str | None,
        snapshot_scanned_at: str | None,
        context_watch_set: dict[str, Any] | None = None,
        context_feed: dict[str, Any] | None = None,
        live_group_context: dict[str, Any] | None = None,
        context_brake_enabled: bool = True,
        capital_deployment_profile: str = _CAPITAL_DEPLOYMENT_PROFILE_DEFAULT,
        minimum_order_notional_krw: float = _MINIMUM_ORDER_NOTIONAL_DEFAULT_KRW,
        runtime_context: dict[str, Any] | None = None,
        strategy_capital_policy: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        item = dict(payload)
        code = str(item.get("code") or "").upper()
        capital_deployment_profile = _normalize_capital_deployment_profile(capital_deployment_profile)
        item["capital_deployment_profile"] = capital_deployment_profile
        item["minimum_order_notional_krw"] = round(float(minimum_order_notional_krw or 0.0), 4)
        if isinstance(strategy_capital_policy, dict):
            item["strategy_capital_policy"] = dict(strategy_capital_policy)
        item["context_brake_enabled"] = bool(context_brake_enabled)
        raw_context_weakening = _safe_number(item.get("context_weakening_score"), 2) or 0.0
        item["effective_context_weakening_score"] = raw_context_weakening if context_brake_enabled else 0.0
        effective_price = None
        if price_map is not None:
            effective_price = _safe_number(price_map.get(code), 2)
        if effective_price is None:
            effective_price = _safe_number(item.get("current_price"), 2)
        item["effective_current_price"] = effective_price
        item["latest_price"] = effective_price
        item["latest_price_time"] = _now_iso() if effective_price is not None else item.get("latest_price_time")
        item["price_source"] = (source_by_code or {}).get(code, "snapshot")
        item["context_watch_category"] = ((context_watch_set or {}).get("categories") or {}).get(code)
        item["context_feed_status"] = (context_feed or {}).get("status", "OFF")
        item["context_feed_reason"] = (context_feed or {}).get("reason", "")
        row_scanned_at = item.get("snapshot_scanned_at")
        snapshot_age_minutes = _age_minutes(row_scanned_at if mode == "real" else (row_scanned_at or snapshot_scanned_at))
        built_age_minutes = _age_minutes(snapshot_built_at or item.get("snapshot_built_at"))
        item["snapshot_age_minutes"] = _safe_number(snapshot_age_minutes, 3)
        item["snapshot_built_age_minutes"] = _safe_number(built_age_minutes, 3)
        item["snapshot_refresh_due"] = bool(snapshot_age_minutes is not None and snapshot_age_minutes >= float(_SNAPSHOT_REFRESH_MINUTES))
        item["buy_window_open"] = buy_window_open
        item["buy_gate_reason"] = buy_gate_reason
        item["distance_to_entry_pct"] = _distance_to_entry_pct_v2(
            current_price=effective_price,
            entry_min=_safe_number(item.get("entry_min"), 2),
            entry_max=_safe_number(item.get("entry_max"), 2),
        )
        item = self._apply_live_group_overlay(item, live_group_context=live_group_context)

        runtime_context = runtime_context or {}
        if "positions" in runtime_context:
            positions_for_preflight = list(runtime_context.get("positions") or [])
        else:
            positions_for_preflight = self.position_service.list_positions()
        has_position_index = isinstance(runtime_context.get("position_by_code"), dict)
        position_by_code = runtime_context.get("position_by_code") if has_position_index else {}
        group_position_counts = (
            runtime_context.get("group_position_counts")
            if isinstance(runtime_context.get("group_position_counts"), dict)
            else None
        )
        pending_buy_group_counts = (
            runtime_context.get("pending_buy_group_counts")
            if isinstance(runtime_context.get("pending_buy_group_counts"), dict)
            else None
        )
        pending_buy_codes = (
            runtime_context.get("pending_buy_codes")
            if isinstance(runtime_context.get("pending_buy_codes"), set)
            else None
        )
        if "reserved_new_position_buy_slots" in runtime_context:
            reserved_new_position_buy_slots = max(
                0,
                int(runtime_context.get("reserved_new_position_buy_slots") or 0),
            )
        else:
            reserved_slots_fn = getattr(
                self.execution_service,
                "_reserved_new_position_buy_slots",
                None,
            )
            reserved_new_position_buy_slots = (
                int(reserved_slots_fn(positions=positions_for_preflight))
                if callable(reserved_slots_fn)
                else 0
            )
        buy_count_by_code = (
            runtime_context.get("buy_count_by_code")
            if isinstance(runtime_context.get("buy_count_by_code"), dict)
            else None
        )
        if isinstance(runtime_context.get("stop_loss_summary"), dict):
            stop_loss_summary = dict(runtime_context["stop_loss_summary"])
        else:
            stop_loss_summary_fn = getattr(self.execution_service, "_stop_loss_summary_today", None)
            if callable(stop_loss_summary_fn):
                stop_loss_summary = stop_loss_summary_fn(now=_now_kst())
            else:
                stop_loss_summary = {
                    "daily_stop_loss_count": 0,
                    "recent_stop_loss_count": 0,
                    "stop_loss_symbol_count": 0,
                    "stop_loss_group_count": 0,
                }
        if "daily_unrealized_pnl" in runtime_context:
            daily_unrealized_pnl = float(runtime_context.get("daily_unrealized_pnl") or 0.0)
        else:
            unrealized_pnl_fn = getattr(self.execution_service, "_portfolio_unrealized_pnl", None)
            daily_unrealized_pnl = (
                unrealized_pnl_fn(positions_for_preflight)
                if callable(unrealized_pnl_fn)
                else 0.0
            )
        current_group_key = str(item.get("group_key") or "")
        current_group_count = (
            int(group_position_counts.get(current_group_key, 0))
            if group_position_counts is not None
            else sum(1 for pos in positions_for_preflight if str(pos.get("group_key") or "") == current_group_key)
        )
        pending_group_buy_count = (
            int(pending_buy_group_counts.get(current_group_key, 0))
            if pending_buy_group_counts is not None
            else self._pending_buy_group_count(group_key=current_group_key)
        )
        current_group_count += pending_group_buy_count
        today_buy_count_total = (
            int(runtime_context.get("buy_count_today_total") or 0)
            if "buy_count_today_total" in runtime_context
            else self.execution_service._buy_count_today_total()
        )
        today_symbol_buy_count = (
            int(buy_count_by_code.get(_normalize_symbol_code(code), 0))
            if buy_count_by_code is not None
            else self.execution_service._buy_count_today(code=code)
        )
        has_position = (
            _normalize_symbol_code(code) in position_by_code
            if has_position_index
            else self.position_service.get_position(code) is not None
        )
        has_pending_buy = (
            _normalize_symbol_code(code) in pending_buy_codes
            if pending_buy_codes is not None
            else self.execution_service._has_pending_order(code=code, action="BUY")
        )
        daily_realized_pnl = (
            runtime_context.get("daily_realized_pnl")
            if "daily_realized_pnl" in runtime_context
            else self.order_store.realized_pnl_today()
        )
        consecutive_stop_losses = (
            runtime_context.get("consecutive_stop_losses")
            if "consecutive_stop_losses" in runtime_context
            else self.execution_service._consecutive_stop_loss_count()
        )
        # This row can supply one entry candidate BEFORE loss reassessment.
        # Counting only rows that already passed that same preflight makes its
        # isolated-loss recovery branch circular (and the omitted score was 0).
        # All account, freshness, ownership and order checks still run below;
        # the cycle/executor recheck the final accepted candidate population.
        entry_candidate_count = int(
            not item.get("block_reason")
            and self._runtime_execution_status(item) == "now"
        )
        preflight = self.risk_service.build_buy_preflight(
            daily_realized_pnl=daily_realized_pnl,
            current_group_count=current_group_count,
            current_open_positions=(
                len(positions_for_preflight) + reserved_new_position_buy_slots
            ),
            today_buy_count_total=today_buy_count_total,
            today_symbol_buy_count=today_symbol_buy_count,
            max_buys_per_symbol_per_day=int(self.execution_service.config.max_buys_per_symbol_per_day),
            consecutive_stop_losses=consecutive_stop_losses,
            daily_stop_loss_count=int(stop_loss_summary.get("daily_stop_loss_count") or 0),
            recent_stop_loss_count=int(stop_loss_summary.get("recent_stop_loss_count") or 0),
            stop_loss_symbol_count=int(stop_loss_summary.get("stop_loss_symbol_count") or 0),
            stop_loss_group_count=int(stop_loss_summary.get("stop_loss_group_count") or 0),
            daily_unrealized_pnl=daily_unrealized_pnl,
            actionable_candidates_count=entry_candidate_count,
            top_candidate_score=item.get("runtime_total_score", item.get("total_score")),
            current_price=float(effective_price or 0.0),
            available_cash=float(available_cash),
            account_equity=float(account_equity),
            stop_loss=item.get("stop_loss"),
            target_1=item.get("target_1"),
            risk_reward_1=item.get("risk_reward_1"),
            suggested_position_pct=item.get("suggested_position_pct"),
            snapshot_age_minutes=snapshot_age_minutes,
            has_position=has_position,
            has_pending_buy=has_pending_buy,
            trade_setup=item.get("trade_setup"),
            market_risk_off_score=item.get("market_risk_off_score"),
            group_breadth_weakness_score=item.get("group_breadth_weakness_score"),
            context_weakening_score=item.get("context_weakening_score"),
            now=_now_kst(),
            capital_deployment_profile=capital_deployment_profile,
        )
        item["loss_reassessment"] = preflight.get("loss_reassessment")
        item["stop_loss_summary"] = stop_loss_summary
        blockers = list(preflight.get("blockers") or [])
        if (
            mode == "real"
            and isinstance(strategy_capital_policy, dict)
            and not bool(strategy_capital_policy.get("new_buys_allowed"))
        ):
            blockers.append(
                str(
                    strategy_capital_policy.get("block_reason")
                    or "strategy_capital_policy_invalid"
                )
            )
        if mode == "real":
            scan_fresh, scan_reason, scan_age = _scan_freshness_reason(row_scanned_at)
            item["real_scan_fresh"] = scan_fresh
            item["real_scan_age_minutes"] = _safe_number(scan_age, 3)
            if not scan_fresh and scan_reason:
                blockers.append(scan_reason)
            if item["price_source"] != "live":
                blockers.append("Live quote is required for real trading.")
        item["preflight_ready"] = bool(preflight.get("ok")) and not blockers and not item.get("block_reason")
        item["preclose_entry_ready"] = bool(
            item["preflight_ready"]
            and str(item.get("trade_setup") or "").lower() == "pullback"
            and not item.get("group_live_block")
            and _safe_number(item.get("preclose_entry_score"), 2) is not None
            and float(_safe_number(item.get("preclose_entry_score"), 2) or 0.0) >= 60.0
            and (not context_brake_enabled or float(_safe_number(item.get("context_weakening_score"), 2) or 0.0) < 58.0)
            and float(_safe_number(item.get("market_risk_off_score"), 2) or 0.0) < 65.0
            and effective_price is not None
            and self.execution_service._is_preclose_window(_now_kst())
            and item.get("entry_min") is not None
            and item.get("stop_loss") is not None
            and float(effective_price) <= float(item.get("entry_min")) * 1.01
            and float(effective_price) > float(item.get("stop_loss")) * 1.02
        )
        item["runtime_execution_status"] = self._runtime_execution_status(item)
        if item["preclose_entry_ready"] and str(item["runtime_execution_status"]) == "wait":
            item["runtime_execution_status"] = "now"
        item["actionable"] = bool(
            item["preflight_ready"] and str(item.get("runtime_execution_status") or "") == "now"
        )
        item["preflight_blockers"] = blockers
        item["preflight"] = preflight
        item["preflight"]["blockers"] = blockers
        item["preflight"]["ok"] = not blockers
        item["current_group_count"] = current_group_count
        item["pending_buy_group_count"] = pending_group_buy_count
        item["candidate_tier"] = self._candidate_tier_for_runtime(item)
        watch_level, watch_reason = self._watch_level_for_candidate(item)
        item["watch_level"] = watch_level
        item["watch_reason"] = watch_reason
        item["watch_rank"] = _WATCH_LEVEL_RANK.get(watch_level, _WATCH_LEVEL_RANK["NONE"])
        item["watch_interval_sec"] = _watch_interval_for_level(watch_level)
        item["live_mode"] = mode == "real"
        return item

    def _account_equity(self, account_payload: dict[str, Any] | None, *, cash_balance: float) -> float:
        if not isinstance(account_payload, dict):
            return float(cash_balance)
        deposit = _safe_number(account_payload.get("deposit"), 4) or 0.0
        total_eval_amount = _safe_number(account_payload.get("total_eval_amount"), 4) or 0.0
        orderable_cash = _safe_number(account_payload.get("orderable_cash"), 4) or 0.0
        return max(float(cash_balance), float(orderable_cash), float(deposit + total_eval_amount))

    def _sync_positions_from_live_account(self) -> dict[str, Any]:
        chejan_events: list[dict[str, Any]] = []
        open_orders: list[dict[str, Any]] = []
        order_history: list[dict[str, Any]] = []
        holdings: list[dict[str, Any]] = []
        order_history_warning: str | None = None
        sync_at = _now_iso()
        try:
            if hasattr(self.client, "drain_chejan_events"):
                chejan_events = list(self.client.drain_chejan_events(limit=200) or [])
            if chejan_events:
                self.order_store.apply_chejan_events(chejan_events)
            account_hint, password, _credential_source = self._load_account_credentials()
            cached_account = self._cached_account_payload() or {}
            resolved_account_no = str(cached_account.get("resolved_account_no") or "").strip()
            live_account_service = AccountService(
                self.client,
                account_no=resolved_account_no or account_hint or None,
                password=password or "",
            )
            open_orders = list(live_account_service.get_open_orders() or [])
            if open_orders:
                self.order_store.apply_open_orders(open_orders)
            holdings = list(live_account_service.get_holdings() or [])
            try:
                order_history = list(
                    live_account_service.get_recent_order_history(order_date=_now_kst().strftime("%Y%m%d")) or []
                )
            except Exception as exc:
                if not _is_gateway_order_history_cache_mismatch_error(exc):
                    raise
                order_history_warning = str(exc)
            else:
                if order_history:
                    self.order_store.apply_order_history(order_history)
            # A restart can miss the entry/partial's day. Query only dates of
            # orders bound to currently held chart cycles, using the existing
            # dated-history owner; receipt time is never the fill session.
            chart_entries = {row.get("position_entry_key") for row in holdings
                             if self._scoped_strategy_owner(row.get("engine_id")) and row.get("position_entry_key")}
            recovery_dates = set()
            for saved in _strategy_context_order_rows(self.order_store):
                if (not chart_entries or not self._scoped_strategy_owner(saved.get("engine_id"))
                        or saved.get("account_no") != str(getattr(live_account_service, "account_no", None) or resolved_account_no or "").strip()
                        or saved.get("broker_fill_session")):
                    continue
                try:
                    key = _strategy_order_key(saved)
                    belongs = key in chart_entries if saved.get("action") == "BUY" else saved.get("position_entry_key") in chart_entries
                    day = str(saved.get("order_date") or str(saved.get("ts") or "")[:10]).replace("-", "")
                    datetime.strptime(day, "%Y%m%d")
                    if belongs and day < _now_kst().strftime("%Y%m%d"):
                        recovery_dates.add(day)
                except (ValueError, TypeError):
                    continue
            for day in sorted(recovery_dates):
                try:
                    historical = live_account_service.get_recent_order_history(order_date=day)
                    self.order_store.apply_order_history(historical)
                except Exception as exc:
                    # Keep monitoring known stops when older evidence is not
                    # available; missing session data does not grant an exit.
                    order_history_warning = str(exc)
            self.order_store.expire_missing_live_open_orders(
                live_order_nos=[
                    str(row.get("order_no") or "").strip()
                    for row in open_orders
                    if isinstance(row, dict)
                ],
                as_of=sync_at,
            )
        except Exception as exc:
            self._save_state_patch(
                last_holdings_sync_at=_now_iso(),
                last_holdings_sync_error=str(exc),
            )
            return {"ok": False, "error": str(exc), "count": 0}

        state = self.state_store.load()
        minimum_order_notional_krw = _minimum_order_notional_from_state(state)
        existing_positions = {
            _normalize_symbol_code(row.get("code")): dict(row)
            for row in self.position_service.list_positions()
            if _normalize_symbol_code(row.get("code"))
        }
        from domains.execution.holding_evidence import holding_entry_evidence

        try:
            holding_order_rows = list(self.order_store.list_all() or [])
            holding_history_complete = True
        except Exception:
            holding_order_rows = list(self.order_store.list_recent(5000) or [])
            holding_history_complete = False
        latest_buy_orders = _latest_engine_buy_orders_by_code(holding_order_rows)
        chart_buy_orders = {}
        for saved in holding_order_rows:
            try:
                if saved.get("action") == "BUY" and self._scoped_strategy_owner(order_owner(saved)):
                    chart_buy_orders[_strategy_order_key(saved)] = saved
            except ValueError:
                continue
        candidate_strategy = _candidate_strategy_by_code(state.get("candidate_snapshot"))
        enriched_holdings: list[dict[str, Any]] = []
        synchronized_account_no = str(getattr(live_account_service, "account_no", None) or resolved_account_no or "").strip()
        for row in holdings:
            enriched = dict(row)
            if synchronized_account_no:
                if enriched.get("account_no") and enriched["account_no"] != synchronized_account_no:
                    raise ValueError("holding account does not match synchronized account")
                enriched["account_no"] = synchronized_account_no
            code = _normalize_symbol_code(enriched.get("code"))
            if not code:
                enriched_holdings.append(enriched)
                continue

            prev = existing_positions.get(code, {})
            if self._scoped_strategy_owner(enriched.get("engine_id")) or self._scoped_strategy_owner(prev.get("engine_id")):
                entry_key = enriched.get("position_entry_key")
                exact_buy = chart_buy_orders.get(entry_key, {})
                if (exact_buy.get("engine_id") == enriched.get("engine_id")
                        and exact_buy.get("account_no") == synchronized_account_no
                        and exact_buy.get("code") == code
                        and exact_buy.get("broker_mode") == "real"
                        and (not self.position_service.is_chart_owner(enriched.get("engine_id")) or exact_buy.get("scenario_id"))
                        and (_safe_number(exact_buy.get("broker_confirmed_filled_qty")) or 0) > 0):
                    # Explicit None targets matter for structural pullbacks.
                    for key in ("group_key", "stop_loss", "target_1", "target_2", "atr",
                                "trade_setup", "scenario_id", "strategy_scope"):
                        if key in exact_buy:
                            enriched[key] = exact_buy[key]
                enriched["entry_evidence_ids"] = holding_entry_evidence(
                    {**prev, **enriched}, holding_order_rows, account_no=synchronized_account_no,
                    previous=prev, history_complete=holding_history_complete)
                enriched_holdings.append(enriched)
                continue
            buy_order = latest_buy_orders.get(code, {})
            candidate_seed = candidate_strategy.get(code, {}) if buy_order else {}

            group_key = _first_present(
                prev.get("group_key"),
                buy_order.get("group_key"),
                candidate_seed.get("group_key"),
            )
            stop_loss = _first_present(
                prev.get("stop_loss"),
                buy_order.get("stop_loss"),
                candidate_seed.get("stop_loss"),
            )
            target_1 = _first_present(
                prev.get("target_1"),
                buy_order.get("target_1"),
                candidate_seed.get("target_1"),
            )
            target_2 = _first_present(
                prev.get("target_2"),
                buy_order.get("target_2"),
                candidate_seed.get("target_2"),
            )
            strategy_scope = _first_present(
                prev.get("strategy_scope"),
                buy_order.get("strategy_scope"),
                candidate_seed.get("strategy_scope"),
            )
            if not str(strategy_scope or "").strip():
                strategy_scope = _legacy_shortterm_scope_from_sources(
                    prev=prev,
                    buy_order=buy_order,
                    candidate_seed=candidate_seed,
                )

            if group_key is not None:
                enriched["group_key"] = group_key
            if stop_loss is not None:
                enriched["stop_loss"] = stop_loss
            if target_1 is not None:
                enriched["target_1"] = target_1
            if target_2 is not None:
                enriched["target_2"] = target_2
            if str(strategy_scope or "").strip():
                enriched["strategy_scope"] = str(strategy_scope).strip()
            if prev.get("partial_taken") is not None:
                enriched["partial_taken"] = bool(prev.get("partial_taken"))
            elif "partial_taken" in buy_order:
                enriched["partial_taken"] = bool(buy_order.get("partial_taken"))
            partial_fill_context = _under_minimum_partial_fill_context(
                holding=enriched,
                buy_order=buy_order,
                minimum_order_notional_krw=minimum_order_notional_krw,
            )
            if partial_fill_context is not None:
                enriched.update(partial_fill_context)

            enriched["entry_evidence_ids"] = holding_entry_evidence(
                {**prev, **enriched}, holding_order_rows, account_no=synchronized_account_no,
                previous=prev, history_complete=holding_history_complete)
            enriched_holdings.append(enriched)

        holdings = enriched_holdings
        # PositionService's general merge retains cached BUY refs. This account
        # projection instead owns the reconstructed current episode, including
        # an empty set when history is ambiguous. Keep the metadata correction
        # within the existing reentrant position-store mutation lock.
        position_store = self.position_service._store
        with position_store.mutation_lock():
            synced_positions = self.position_service.replace_positions_from_account(holdings)
            evidence_by_code = {str(row.get("code") or "").upper(): row.get("entry_evidence_ids", [])
                                for row in holdings}
            db = position_store.load()
            changed = False
            for code, position in db.get("positions", {}).items():
                refs = evidence_by_code.get(code, [])
                if position.get("entry_evidence_ids") != refs:
                    position["entry_evidence_ids"] = refs
                    changed = True
            if changed:
                position_store.save(db)
            synced_positions = list(db.get("positions", {}).values())
        partial_restored = self.position_service.apply_confirmed_chart_partials(
            _strategy_context_order_rows(self.order_store), account_no=synchronized_account_no)
        if partial_restored:
            synced_positions = self.position_service.list_positions()
        for row in holdings:
            code = str(row.get("code") or "").upper()
            if not code:
                continue
            if self._scoped_strategy_owner(row.get("engine_id")):
                continue  # Quantity alone cannot reconcile a chart order/cycle.
            buy_order = latest_buy_orders.get(code, {})
            partial_fill_context = _under_minimum_partial_fill_context(
                holding=row,
                buy_order=buy_order,
                minimum_order_notional_krw=minimum_order_notional_krw,
            )
            if partial_fill_context is not None:
                continue
            if _is_working_open_order(buy_order):
                continue
            fill_price = _safe_number(row.get("current_price"), 2) or _safe_number(row.get("avg_price"), 2)
            self.order_store.mark_submitted_filled(
                code=code,
                action="BUY",
                fill_price=fill_price,
                metadata={"source": "account_holdings_sync"},
            )

        live_codes = {str(row.get("code") or "").upper() for row in holdings if str(row.get("code") or "").strip()}
        for pending in self.order_store.list_pending(200):
            if str(pending.get("action", "")).upper() != "SELL":
                continue
            if self._scoped_strategy_owner(pending.get("engine_id")):
                continue
            code = str(pending.get("code") or "").upper()
            if code and code not in live_codes:
                self.order_store.mark_submitted_filled(
                    code=code,
                    action="SELL",
                    fill_price=_safe_number(pending.get("submitted_price"), 2),
                    metadata={"source": "account_holdings_sync"},
                )

        state_patch = {
            "last_holdings_sync_at": sync_at,
            "last_holdings_sync_error": None,
            "last_live_sync_at": sync_at,
            "last_live_chejan_sync_at": sync_at,
            "last_live_orders_sync_at": sync_at,
            "last_live_positions_sync_at": sync_at,
            "live_positions_count": len(synced_positions),
            "live_open_orders_count": _count_working_open_orders(open_orders) or 0,
            "live_chejan_events_count": len(chejan_events),
        }
        if order_history_warning is None:
            state_patch["last_live_order_history_sync_at"] = sync_at
            state_patch["live_order_history_count"] = len(order_history)
        self._save_state_patch(**state_patch)
        result = {
            "ok": True,
            "count": len(synced_positions),
            "open_orders": _count_working_open_orders(open_orders) or 0,
            "order_history": len(order_history),
            "chejan_events": len(chejan_events),
        }
        if order_history_warning:
            result["order_history_warning"] = order_history_warning
        return result

    def _resolve_account_credentials(self) -> tuple[str, str, str]:
        runtime_hint = str(self._runtime_account_hint or "").strip()
        runtime_password = str(self._runtime_account_password or "").strip()
        if runtime_hint or runtime_password:
            return runtime_hint, runtime_password, "runtime"

        state = self.state_store.load()
        persisted_hint = str(state.get("runtime_account_hint") or "").strip()
        persisted_password = str(state.get("runtime_account_password") or "").strip()
        persisted_updated_at = str(state.get("runtime_credentials_updated_at") or "").strip() or None
        if persisted_hint or persisted_password:
            self._runtime_account_hint = persisted_hint
            self._runtime_account_password = persisted_password
            self._runtime_credentials_updated_at = persisted_updated_at
            return persisted_hint, persisted_password, "runtime"

        account_hint = os.getenv("KIWOM_ACCOUNT_HINT", "").strip()
        password = os.getenv("KIWOM_ACCOUNT_PW", "").strip()
        if account_hint or password:
            return account_hint, password, "env"
        return "", "", "none"

    def _load_account_credentials(self) -> tuple[str, str, str]:
        account_hint, password, source = self._resolve_account_credentials()
        self.account_service.account_no = account_hint
        self.account_service.password = password
        return account_hint, password, source

    def _account_bundle_python(self) -> str:
        return str(Path(sys.executable).resolve())

    def _account_bundle_service_command(self) -> list[str]:
        return [self._account_bundle_python(), "-u", str(_ACCOUNT_BUNDLE_HELPER), "serve"]

    def _drain_account_bundle_stdout_queue(self) -> None:
        while True:
            try:
                self._account_bundle_service_stdout_queue.get_nowait()
            except queue.Empty:
                return

    def _account_bundle_service_pipe_reader(self, stream: Any, *, is_stdout: bool) -> None:
        try:
            for raw in iter(stream.readline, ""):
                line = str(raw or "").strip()
                if not line:
                    continue
                if is_stdout:
                    self._account_bundle_service_stdout_queue.put(line)
                else:
                    self._account_bundle_service_stderr_lines.append(line)
                    if len(self._account_bundle_service_stderr_lines) > 50:
                        self._account_bundle_service_stderr_lines = self._account_bundle_service_stderr_lines[-50:]
        except Exception:
            return

    def _stop_account_bundle_service(self) -> None:
        proc = self._account_bundle_service_proc
        self._account_bundle_service_proc = None
        if proc is not None:
            try:
                self._terminate_process_tree(proc.pid)
            except Exception:
                with contextlib.suppress(Exception):
                    proc.kill()
        self._account_bundle_service_stdout_thread = None
        self._account_bundle_service_stderr_thread = None
        self._drain_account_bundle_stdout_queue()
        self._account_bundle_service_stderr_lines = []

    def reset_account_session(self) -> dict[str, Any]:
        self._stop_account_bundle_service()
        with self._account_refresh_lock:
            self._account_refresh_worker = None
            self._account_refresh_started_at = None
            self._account_refresh_result_payload = None
        self._last_account_overview = None
        self._last_account_error = None
        self._invalidate_account_auth_cache()
        self._save_state_patch(
            account_snapshot=None,
            last_account_sync_at=None,
            last_account_sync_error="Account helper session reset.",
            last_live_sync_status="RESET",
            last_live_sync_error=None,
        )
        return {
            "ok": True,
            "session_reset": True,
            "generated_at": _now_iso(),
            "next_step": "Kiwoom helper session was reset. Run Kiwoom login/API connect, then open the account password window only if needed.",
        }

    def logout_account_session(self) -> dict[str, Any]:
        self._stop_account_bundle_service()
        with self._account_refresh_lock:
            self._account_refresh_worker = None
            self._account_refresh_started_at = None
            self._account_refresh_result_payload = None
        self._runtime_account_hint = ""
        self._runtime_account_password = ""
        self._runtime_credentials_updated_at = None
        if hasattr(self, "account_service"):
            self.account_service.account_no = ""
            self.account_service.password = ""
        self._last_account_overview = None
        self._last_account_error = None
        if self._uses_external_session_gateway() and hasattr(self.client, "request"):
            with contextlib.suppress(Exception):
                self.client.request(
                    {
                        "action": "disconnect",
                        "confirm_disconnect": True,
                    }
                )
        self._invalidate_account_auth_cache()
        self._save_state_patch(
            runtime_account_hint=None,
            runtime_account_password=None,
            runtime_credentials_updated_at=None,
            account_snapshot=None,
            last_account_sync_at=None,
            last_account_sync_error="Account login state cleared.",
            last_live_sync_status="RESET",
            last_live_sync_error=None,
        )
        return {
            "ok": True,
            "session_reset": True,
            "credentials_cleared": True,
            "generated_at": _now_iso(),
            "next_step": "Account login state was cleared. Run Kiwoom login/API connect again when needed.",
        }

    def _ensure_account_bundle_service(self) -> subprocess.Popen[str]:
        proc = self._account_bundle_service_proc
        if proc is not None and proc.poll() is None:
            return proc
        self._stop_account_bundle_service()
        proc = subprocess.Popen(
            self._account_bundle_service_command(),
            cwd=str(_WORKSPACE_ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        if proc.stdin is None or proc.stdout is None or proc.stderr is None:
            self._stop_account_bundle_service()
            raise RuntimeError("account_bundle_cli service failed to open stdio pipes")
        self._account_bundle_service_proc = proc
        self._account_bundle_service_stdout_thread = threading.Thread(
            target=self._account_bundle_service_pipe_reader,
            args=(proc.stdout,),
            kwargs={"is_stdout": True},
            daemon=True,
            name="account-bundle-service-stdout",
        )
        self._account_bundle_service_stderr_thread = threading.Thread(
            target=self._account_bundle_service_pipe_reader,
            args=(proc.stderr,),
            kwargs={"is_stdout": False},
            daemon=True,
            name="account-bundle-service-stderr",
        )
        self._account_bundle_service_stdout_thread.start()
        self._account_bundle_service_stderr_thread.start()
        self._drain_account_bundle_stdout_queue()
        self._account_bundle_service_stderr_lines = []
        return proc

    def _request_account_bundle_service(
        self,
        request_payload: dict[str, Any],
        *,
        timeout_sec: float,
    ) -> dict[str, Any]:
        with self._account_bundle_service_lock:
            proc = self._ensure_account_bundle_service()
            if proc.stdin is None:
                self._stop_account_bundle_service()
                raise RuntimeError("account_bundle_cli service stdin is unavailable")
            self._drain_account_bundle_stdout_queue()
            self._account_bundle_service_stderr_lines = []
            try:
                proc.stdin.write(json.dumps(request_payload, ensure_ascii=True) + "\n")
                proc.stdin.flush()
            except Exception as exc:
                self._stop_account_bundle_service()
                raise RuntimeError(f"account_bundle_cli service write failed: {exc}") from exc
            deadline = time.monotonic() + timeout_sec
            stdout_noise: list[str] = []
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    stderr_preview = "; ".join(self._account_bundle_service_stderr_lines[-5:])
                    noise_preview = "; ".join(stdout_noise[-5:])
                    self._stop_account_bundle_service()
                    detail = stderr_preview or noise_preview
                    raise TimeoutError(
                        f"account_bundle_cli timed out after {timeout_sec:.1f} seconds"
                        + (f"; details={detail}" if detail else "")
                    )
                try:
                    response_line = self._account_bundle_service_stdout_queue.get(timeout=remaining)
                except queue.Empty as exc:
                    stderr_preview = "; ".join(self._account_bundle_service_stderr_lines[-5:])
                    noise_preview = "; ".join(stdout_noise[-5:])
                    self._stop_account_bundle_service()
                    detail = stderr_preview or noise_preview
                    raise TimeoutError(
                        f"account_bundle_cli timed out after {timeout_sec:.1f} seconds"
                        + (f"; details={detail}" if detail else "")
                    ) from exc
                response_text = str(response_line or "").strip()
                if not response_text:
                    continue
                try:
                    response = json.loads(response_text)
                except json.JSONDecodeError:
                    stdout_noise.append(response_text[:400])
                    if len(stdout_noise) > 10:
                        stdout_noise = stdout_noise[-10:]
                    continue
                if not isinstance(response, dict):
                    raise RuntimeError("account_bundle_cli returned a non-object payload")
                return response

    def _terminate_process_tree(self, pid: int) -> None:
        if pid <= 0:
            return
        try:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except Exception:
            return

    def _account_refresh_active(self) -> bool:
        with self._account_refresh_lock:
            worker = self._account_refresh_worker
            return worker is not None and worker.is_alive()

    def _primary_live_probe_deferred(self) -> bool:
        client = getattr(self, "client", None)
        return client is not None and hasattr(client, "kiwoom") and getattr(client, "kiwoom") is None

    def _load_live_account_bundle(
        self,
        *,
        include_snapshot: bool = True,
        include_holdings: bool = True,
        include_open_orders: bool = True,
        include_order_history: bool = True,
        order_date: str | None = None,
    ) -> dict[str, Any]:
        account_hint, password, credential_source = self._load_account_credentials()
        try:
            primary_connected = bool(self.client.is_connected())
        except Exception:
            primary_connected = False
        if primary_connected:
            return self._load_live_account_bundle_from_primary_session(
                account_hint=account_hint,
                password=password,
                credential_source=credential_source,
                include_snapshot=include_snapshot,
                include_holdings=include_holdings,
                include_open_orders=include_open_orders,
                include_order_history=include_order_history,
                order_date=order_date,
            )

        request_payload = {
            "account_hint": account_hint,
            "password": password,
            "order_date": str(order_date or "").strip() or _now_kst().strftime("%Y%m%d"),
            "include_snapshot": bool(include_snapshot),
            "include_holdings": bool(include_holdings),
            "include_open_orders": bool(include_open_orders),
            "include_order_history": bool(include_order_history),
            # Fresh helper sessions are prone to hanging on the first account TR
            # if we hit OPW requests immediately after login.
            "post_login_delay_sec": 12.0,
        }
        try:
            bundle = self._request_account_bundle_service(
                request_payload,
                timeout_sec=_ACCOUNT_BUNDLE_TIMEOUT_SEC,
            )
        finally:
            self._stop_account_bundle_service()

        errors = bundle.get("errors")
        if not isinstance(errors, dict):
            errors = {}
        else:
            errors = dict(errors)
        if self._account_bundle_service_stderr_lines:
            errors.setdefault("stderr", "; ".join(self._account_bundle_service_stderr_lines[-5:]))
        bundle["errors"] = errors
        bundle["account_hint"] = str(bundle.get("account_hint") or account_hint)
        bundle["credential_source"] = str(bundle.get("credential_source") or credential_source)
        bundle["include_snapshot"] = bool(include_snapshot)
        bundle["include_holdings"] = bool(include_holdings)
        bundle["include_open_orders"] = bool(include_open_orders)
        bundle["include_order_history"] = bool(include_order_history)
        bundle["source"] = str(bundle.get("source") or "helper_service")
        bundle["primary_connected"] = False

        snapshot = bundle.get("snapshot")
        snapshot_present = isinstance(snapshot, dict) and bool(snapshot.get("account_no"))
        password_present = len(password) == 4 and password.isdigit()
        bundle["password_configured"] = bool(bundle.get("password_configured")) or password_present or snapshot_present
        return bundle

    def _load_live_account_bundle_from_primary_session(
        self,
        *,
        account_hint: str,
        password: str,
        credential_source: str,
        include_snapshot: bool,
        include_holdings: bool,
        include_open_orders: bool,
        include_order_history: bool,
        order_date: str | None,
    ) -> dict[str, Any]:
        errors: dict[str, str] = {}
        backend_status = self.client.backend_status() if hasattr(self.client, "backend_status") else {}
        connected = bool(backend_status.get("connected", True))
        accounts = list(self.client.get_account_numbers() or []) if connected else []
        try:
            server_gubun = self.client.get_server_gubun() if connected and hasattr(self.client, "get_server_gubun") else ""
        except Exception:
            server_gubun = ""
        account_service = AccountService(
            self.client, account_no=account_hint, password=password,
            account_numbers=accounts,
        )
        resolved_account_no = account_service.resolve_account_no() if connected else None

        snapshot_dict: dict[str, Any] | None = None
        holdings: list[dict[str, Any]] = []
        open_orders: list[dict[str, Any]] = []
        order_history: list[dict[str, Any]] = []
        if include_snapshot:
            try:
                snapshot = account_service.get_snapshot()
                snapshot_dict = self._snapshot_to_dict(snapshot) if snapshot is not None else None
                if snapshot_dict is None and getattr(account_service, "last_snapshot_error", None):
                    errors["snapshot"] = str(getattr(account_service, "last_snapshot_error"))
            except Exception as exc:
                errors["snapshot"] = str(exc)
        if include_holdings:
            try:
                holdings = list(account_service.get_holdings() or [])
            except Exception as exc:
                errors["holdings"] = str(exc)
        if include_open_orders:
            try:
                open_orders = list(account_service.get_open_orders() or [])
            except Exception as exc:
                errors["open_orders"] = str(exc)
        if include_order_history:
            try:
                order_history = list(
                    account_service.get_recent_order_history(
                        order_date=str(order_date or "").strip() or _now_kst().strftime("%Y%m%d")
                    )
                    or []
                )
            except Exception as exc:
                errors["order_history"] = str(exc)

        snapshot_present = isinstance(snapshot_dict, dict) and bool(snapshot_dict.get("account_no"))
        password_present = len(str(password or "").strip()) == 4 and str(password or "").strip().isdigit()
        server_mode = str(backend_status.get("server_mode") or "").strip()
        if not server_mode:
            server_mode = "simulation" if server_gubun == "1" else ("real" if connected else "unknown")
        return {
            "ok": True,
            "generated_at": _now_iso(),
            "source": "primary_session",
            "account_hint": account_hint,
            "connected": connected,
            "backend": str(backend_status.get("backend") or "real"),
            "server_gubun": server_gubun,
            "server_mode": server_mode,
            "accounts": accounts,
            "resolved_account_no": resolved_account_no,
            "snapshot": snapshot_dict,
            "holdings": holdings,
            "open_orders": open_orders,
            "order_history": order_history,
            "errors": errors,
            "error": None,
            "credential_source": credential_source,
            "password_configured": (not self._account_password_required()) or password_present or snapshot_present,
            "include_snapshot": bool(include_snapshot),
            "include_holdings": bool(include_holdings),
            "include_open_orders": bool(include_open_orders),
            "include_order_history": bool(include_order_history),
            "primary_connected": True,
        }

    def _warm_account_bundle_service_session(self) -> dict[str, Any]:
        return self._request_account_bundle_service(
            {
                "action": "connect",
                "account_hint": "",
                "password": "",
                "order_date": _now_kst().strftime("%Y%m%d"),
                "include_snapshot": False,
                "include_holdings": False,
                "include_open_orders": False,
                "include_order_history": False,
                "post_login_delay_sec": 8.0,
            },
            timeout_sec=40.0,
        )

    def _request_account_bundle_action(
        self,
        action: str,
        *,
        account_hint: str = "",
        password: str = "",
        timeout_sec: float,
        include_snapshot: bool = False,
        include_holdings: bool = False,
        include_open_orders: bool = False,
        include_order_history: bool = False,
        post_login_delay_sec: float = 0.0,
        enable_auto: bool = True,
    ) -> dict[str, Any]:
        return self._request_account_bundle_service(
            {
                "action": str(action or "").strip() or "status",
                "account_hint": str(account_hint or "").strip(),
                "password": str(password or "").strip(),
                "order_date": _now_kst().strftime("%Y%m%d"),
                "include_snapshot": bool(include_snapshot),
                "include_holdings": bool(include_holdings),
                "include_open_orders": bool(include_open_orders),
                "include_order_history": bool(include_order_history),
                "post_login_delay_sec": max(0.0, float(post_login_delay_sec or 0.0)),
                "enable_auto": bool(enable_auto),
            },
            timeout_sec=timeout_sec,
        )

    def _build_account_pipeline(
        self,
        payload: dict[str, Any],
        bundle: dict[str, Any] | None = None,
        errors: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        bundle_dict = bundle if isinstance(bundle, dict) else {}
        errors_dict = errors if isinstance(errors, dict) else {}
        connected = bool(payload.get("connected"))
        resolved_account_no = str(payload.get("resolved_account_no") or "").strip()
        password_configured = bool(payload.get("password_configured"))
        snapshot_requested = bool(bundle_dict.get("include_snapshot"))
        holdings_requested = bool(bundle_dict.get("include_holdings"))
        snapshot_error = str(errors_dict.get("snapshot") or "").strip()
        holdings_error = str(errors_dict.get("holdings") or "").strip()
        open_orders_error = str(errors_dict.get("open_orders") or "").strip()
        missing_fields = _missing_financial_fields(payload)
        known_values = [
            payload.get("deposit"),
            payload.get("orderable_cash"),
            payload.get("withdrawable_cash"),
            payload.get("d2_estimated_cash"),
            payload.get("total_eval_amount"),
            payload.get("total_buy_amount"),
            payload.get("total_pnl_amount"),
        ]
        any_financial_value = any(value is not None for value in known_values)

        holdings_raw = bundle_dict.get("holdings")
        holdings_count = len(holdings_raw) if isinstance(holdings_raw, list) else None
        open_orders_raw = bundle_dict.get("open_orders")
        open_orders_count = _count_working_open_orders(open_orders_raw)

        api_status = "ok" if connected else "blocked"
        account_status = "ok" if resolved_account_no else ("blocked" if connected else "unknown")
        password_status = "ok" if password_configured else ("required" if connected else "unknown")

        if payload.get("financial_snapshot_ready"):
            cash_status = "ok"
            cash_detail = "예수금, 주문가능금액, 평가요약이 모두 조회되었습니다."
        elif snapshot_error:
            cash_status = "empty" if "empty financial fields" in snapshot_error.lower() else "error"
            cash_detail = (
                "현금/평가 요약 TR은 완료됐지만 값이 비어 있습니다. 계좌 비밀번호 창의 조회 비밀번호와 AUTO 체크를 확인하세요."
                if cash_status == "empty"
                else snapshot_error
            )
        elif any_financial_value:
            cash_status = "partial"
            cash_detail = "계좌 요약 일부만 들어왔습니다. 누락 필드를 확인하세요."
        elif snapshot_requested and connected and password_configured and resolved_account_no:
            cash_status = "empty"
            cash_detail = "현금/평가 요약 조회 결과가 비어 있습니다."
        else:
            cash_status = "unknown"
            cash_detail = "계좌 새로고침을 실행하면 예수금과 평가요약을 확인합니다."

        if holdings_error:
            holdings_status = "error"
            holdings_detail = holdings_error
        elif holdings_count is not None:
            holdings_status = "ok" if holdings_count > 0 else "empty"
            holdings_detail = f"보유종목 {holdings_count}건을 조회했습니다." if holdings_count > 0 else "보유종목 조회는 완료됐고 현재 보유가 없습니다."
        elif holdings_requested:
            holdings_status = "unknown"
            holdings_detail = "보유종목 조회 결과를 아직 확인하지 못했습니다."
        else:
            holdings_status = "unknown"
            holdings_detail = "계좌 새로고침을 실행하면 보유종목을 함께 확인합니다."

        if open_orders_error:
            open_orders_status = "error"
            open_orders_detail = open_orders_error
        elif open_orders_count is not None:
            open_orders_status = "ok" if open_orders_count > 0 else "empty"
            open_orders_detail = f"미체결 주문 {open_orders_count}건을 확인했습니다." if open_orders_count > 0 else "미체결 주문 조회는 완료됐고 현재 주문이 없습니다."
        elif bool(bundle_dict.get("include_open_orders")):
            open_orders_status = "unknown"
            open_orders_detail = "미체결 주문 조회 결과를 아직 확인하지 못했습니다."
        else:
            open_orders_status = "unknown"
            open_orders_detail = "계좌 새로고침을 실행하면 미체결 주문을 함께 확인합니다."

        pipeline: dict[str, Any] = {
            "api_connection": {
                "status": api_status,
                "detail": "키움 API 세션이 연결되어 있습니다." if connected else "키움 로그인/API 연결이 필요합니다.",
            },
            "account_detection": {
                "status": account_status,
                "detail": f"사용 계좌 {resolved_account_no} 확인됨" if resolved_account_no else "사용할 계좌 번호를 아직 확정하지 못했습니다.",
            },
            "password_auto": {
                "status": password_status,
                "detail": "런타임 비밀번호 또는 키움 계좌창 AUTO가 적용되어 있습니다." if password_configured else "4자리 계좌 비밀번호 저장과 키움 계좌창 AUTO 확인이 필요합니다.",
            },
            "cash_query": {
                "status": cash_status,
                "detail": cash_detail,
                "missing_fields": missing_fields,
            },
            "holdings_query": {
                "status": holdings_status,
                "detail": holdings_detail,
                "count": holdings_count,
            },
            "open_orders_query": {
                "status": open_orders_status,
                "detail": open_orders_detail,
                "count": open_orders_count,
            },
        }
        return pipeline

    def _next_step_from_account_pipeline(self, pipeline: dict[str, Any]) -> str | None:
        api_status = str((pipeline.get("api_connection") or {}).get("status") or "")
        account_status = str((pipeline.get("account_detection") or {}).get("status") or "")
        password_status = str((pipeline.get("password_auto") or {}).get("status") or "")
        cash = pipeline.get("cash_query") if isinstance(pipeline.get("cash_query"), dict) else {}
        holdings = pipeline.get("holdings_query") if isinstance(pipeline.get("holdings_query"), dict) else {}
        cash_status = str(cash.get("status") or "")
        holdings_status = str(holdings.get("status") or "")

        if api_status != "ok":
            return "키움 로그인 / API 연결을 먼저 완료하세요."
        if account_status != "ok":
            return "사용할 계좌를 선택하거나 계좌 힌트를 확인하세요."
        if password_status != "ok":
            return "4자리 계좌 비밀번호를 저장하고 키움 계좌 비밀번호 창에서 조회 비밀번호/AUTO를 확인하세요."
        if cash_status in {"empty", "partial", "error"}:
            suffix = " 보유종목 조회는 성공했지만 주문가능금액은 아직 확인되지 않았습니다." if holdings_status in {"ok", "empty"} else ""
            return f"{cash.get('detail') or '현금/평가 요약 조회가 완료되지 않았습니다.'}{suffix}"
        if holdings_status == "error":
            return str(holdings.get("detail") or "보유종목 조회가 실패했습니다.")
        return None

    def _get_account_bundle_status(self) -> dict[str, Any]:
        account_hint, password, _ = self._load_account_credentials()
        return self._request_account_bundle_action(
            "status",
            account_hint=account_hint,
            password=password,
            timeout_sec=15.0,
        )

    def _snapshot_from_bundle(self, bundle: dict[str, Any] | None) -> AccountSnapshot | None:
        if not isinstance(bundle, dict):
            return None
        raw = bundle.get("snapshot")
        if not isinstance(raw, dict):
            return None
        account_no = str(raw.get("account_no") or bundle.get("resolved_account_no") or "").strip()
        if not account_no:
            return None
        return AccountSnapshot(
            account_no=account_no,
            deposit=_safe_number(raw.get("deposit"), 4),
            orderable_cash=_safe_number(raw.get("orderable_cash"), 4),
            withdrawable_cash=_safe_number(raw.get("withdrawable_cash"), 4),
            d2_estimated_cash=_safe_number(raw.get("d2_estimated_cash"), 4),
            total_eval_amount=_safe_number(raw.get("total_eval_amount"), 4),
            total_buy_amount=_safe_number(raw.get("total_buy_amount"), 4),
            total_pnl_amount=_safe_number(raw.get("total_pnl_amount"), 4),
            total_return_pct=_safe_number(raw.get("total_return_pct"), 4),
        )

    def _invalidate_account_auth_cache(self) -> None:
        self._account_auth_cache_payload = None
        self._account_auth_cache_expires_at = 0.0

    def _invalidate_autotrade_summary_cache(self) -> None:
        self._autotrade_summary_cache_payload = None
        self._autotrade_summary_cache_limit = None
        self._autotrade_summary_cache_expires_at = 0.0

    def _is_simulation_account_payload(self, payload: dict[str, Any] | None) -> bool:
        if not isinstance(payload, dict):
            return False
        return str(payload.get("server_mode") or "") == "simulation" or str(payload.get("server_gubun") or "") == "1"

    def _apply_simulation_account_blocker(self, payload: dict[str, Any]) -> dict[str, Any]:
        payload["server_mode"] = "simulation"
        if not str(payload.get("server_gubun") or "").strip():
            payload["server_gubun"] = "1"
        payload["auth_status"] = "simulation"
        payload["financial_snapshot_ready"] = False
        payload["resolved_account_no"] = None
        payload["accounts_total"] = 0
        payload["account_options"] = []
        for key in _ACCOUNT_FINANCIAL_KEYS:
            payload[key] = None
        payload["last_error"] = str(payload.get("last_error") or "").strip() or _SIMULATION_SERVER_MESSAGE
        payload["next_step"] = _SIMULATION_SERVER_MESSAGE
        return payload

    def _build_payload_from_bundle(
        self,
        bundle: dict[str, Any] | None,
        *,
        last_error: str | None = None,
    ) -> dict[str, Any]:
        previous_snapshot = None
        with contextlib.suppress(Exception):
            previous_snapshot = self._cached_account_payload()
        snapshot = self._snapshot_from_bundle(bundle)
        bundle_dict = bundle if isinstance(bundle, dict) else {}
        account_hint, password, credential_source = self._load_account_credentials()
        effective_error = last_error or str(bundle_dict.get("error") or "").strip() or None
        errors = bundle_dict.get("errors")
        errors_dict = dict(errors) if isinstance(errors, dict) else {}
        if effective_error is None and snapshot is None and errors_dict.get("snapshot"):
            effective_error = str(errors_dict.get("snapshot") or "").strip() or None

        connected = bool(bundle_dict.get("connected"))
        if "primary_connected" in bundle_dict:
            primary_connected = bool(bundle_dict.get("primary_connected"))
        elif str(bundle_dict.get("source") or "") == "primary_session":
            primary_connected = connected
        else:
            try:
                primary_connected = bool(self.client.is_connected())
            except Exception:
                primary_connected = False
        accounts = list(bundle_dict.get("accounts") or [])
        server_gubun = str(bundle_dict.get("server_gubun") or "")
        server_mode = str(bundle_dict.get("server_mode") or ("real" if connected else "unknown"))
        resolved_account_no = str(
            bundle_dict.get("resolved_account_no") or (snapshot.account_no if snapshot is not None else "")
        ).strip() or None
        account_options = self._build_account_options(accounts, resolved_account_no)
        password_configured = (not self._account_password_required()) or bool(bundle_dict.get("password_configured")) or (
            len(password) == 4 and password.isdigit()
        ) or snapshot is not None
        snapshot_data = self._snapshot_to_dict(snapshot)
        financial_snapshot_ready = _financial_snapshot_ready(snapshot_data)

        auth_status = "disconnected"
        if connected:
            auth_status = "connected"
            if financial_snapshot_ready:
                auth_status = "ready"
            elif not password_configured:
                auth_status = "needs_password"
            elif effective_error:
                auth_status = "error"

        payload = {
            "generated_at": _now_iso(),
            "backend": str(bundle_dict.get("backend") or "unknown"),
            "connected": connected,
            "primary_connected": primary_connected,
            "server_gubun": server_gubun,
            "server_mode": server_mode,
            "account_hint": str(bundle_dict.get("account_hint") or account_hint),
            "resolved_account_no": resolved_account_no,
            "accounts_total": len(accounts),
            "account_options": account_options,
            "password_configured": password_configured,
            "credential_source": str(bundle_dict.get("credential_source") or credential_source),
            "runtime_credentials_active": str(bundle_dict.get("credential_source") or credential_source) == "runtime",
            "runtime_credentials_updated_at": self._runtime_credentials_updated_at,
            "auth_status": auth_status,
            "financial_snapshot_ready": financial_snapshot_ready,
            "last_error": effective_error,
            **snapshot_data,
        }
        holdings_payload = bundle_dict.get("holdings")
        if isinstance(holdings_payload, list):
            payload["holdings"] = list(holdings_payload)
            payload["holdings_count"] = len(holdings_payload)
        open_orders_payload = bundle_dict.get("open_orders")
        if isinstance(open_orders_payload, list):
            payload["open_orders"] = list(open_orders_payload)
            payload["open_orders_count"] = _count_working_open_orders(open_orders_payload) or 0
        order_history_payload = bundle_dict.get("order_history")
        if isinstance(order_history_payload, list):
            payload["order_history"] = list(order_history_payload)
            payload["order_history_count"] = len(order_history_payload)
        account_pipeline = self._build_account_pipeline(payload, bundle_dict, errors_dict)
        payload["account_pipeline"] = account_pipeline
        payload["next_step"] = self._next_step_from_account_pipeline(account_pipeline)
        current_bundle_ready = bool(
            financial_snapshot_ready
            and effective_error is None
            and not errors_dict
        )
        if self._is_simulation_account_payload(payload):
            payload = self._apply_simulation_account_blocker(payload)
        elif isinstance(previous_snapshot, dict) and not current_bundle_ready:
            payload = self._merge_current_auth_with_snapshot(payload, previous_snapshot)
        if errors_dict:
            payload["sync_errors"] = errors_dict

        self._last_account_overview = payload
        self._last_account_error = str(payload.get("last_error") or "").strip() or effective_error
        self._invalidate_account_auth_cache()
        self._save_state_patch(
            account_snapshot=payload,
            last_account_sync_at=payload.get("generated_at"),
            last_account_sync_error=str(payload.get("last_error") or "").strip() or effective_error,
        )
        return payload

    def set_runtime_account_credentials(self, *, account_hint: str = "", password: str) -> dict[str, Any]:
        incoming_hint = str(account_hint or "").strip()
        normalized_password = str(password or "").strip()
        if len(normalized_password) != 4 or not normalized_password.isdigit():
            raise ValueError("Account password must be exactly 4 digits.")

        existing_state: dict[str, Any] = {}
        with contextlib.suppress(Exception):
            existing_state = self.state_store.load()
        persisted_hint = str(existing_state.get("runtime_account_hint") or "").strip()
        persisted_password = str(existing_state.get("runtime_account_password") or "").strip()
        persisted_snapshot = existing_state.get("account_snapshot") if isinstance(existing_state.get("account_snapshot"), dict) else {}
        persisted_resolved_account = str(
            (persisted_snapshot or {}).get("resolved_account_no")
            or (persisted_snapshot or {}).get("account_no")
            or ""
        ).strip()

        normalized_hint = incoming_hint or str(self._runtime_account_hint or "").strip() or persisted_hint
        if (
            normalized_hint
            and persisted_resolved_account
            and normalized_hint != persisted_resolved_account
            and normalized_hint in persisted_resolved_account
            and _looks_like_full_account_no(persisted_resolved_account)
        ):
            normalized_hint = persisted_resolved_account
        if self._uses_external_session_gateway():
            backend_status: dict[str, Any] = {}
            with contextlib.suppress(Exception):
                backend_status = self.client.backend_status() if hasattr(self.client, "backend_status") else {}
            accounts = [str(account).strip() for account in list(backend_status.get("accounts") or []) if str(account).strip()]
            resolved_hint = self._resolve_account_from_hint(normalized_hint, accounts)
            if resolved_hint:
                normalized_hint = resolved_hint
            elif not normalized_hint and len(accounts) == 1:
                normalized_hint = accounts[0]
            elif len(accounts) > 1 and not normalized_hint:
                raise ValueError("Choose one Kiwoom account before saving account credentials.")
            elif len(accounts) > 1 and normalized_hint and not resolved_hint:
                raise ValueError("Account hint does not uniquely match a connected Kiwoom account.")

        if not normalized_hint:
            normalized_hint = persisted_hint or persisted_resolved_account

        existing_runtime_hint = str(self._runtime_account_hint or "").strip() or persisted_hint
        existing_runtime_password = str(self._runtime_account_password or "").strip() or persisted_password
        unchanged_credentials = (
            bool(existing_runtime_password)
            and normalized_hint == existing_runtime_hint
            and normalized_password == existing_runtime_password
        )
        if unchanged_credentials:
            payload = self._cached_runtime_account_context()
            payload["credentials_saved"] = True
            payload["credentials_unchanged"] = True
            payload["gateway_credentials_configured"] = False
            return payload

        self._runtime_account_hint = normalized_hint
        self._runtime_account_password = normalized_password
        self._runtime_credentials_updated_at = _now_iso()
        self._save_state_patch(
            runtime_account_hint=normalized_hint,
            runtime_account_password=normalized_password,
            runtime_credentials_updated_at=self._runtime_credentials_updated_at,
        )
        gateway_configure_payload: dict[str, Any] | None = None
        if self._uses_external_session_gateway() and hasattr(self.client, "request"):
            with contextlib.suppress(Exception):
                gateway_configure_payload = dict(
                    self.client.request(
                        {
                            "action": "configure_account",
                            "account_no": normalized_hint,
                            "password": normalized_password,
                        }
                    )
                    or {}
                )
        self._invalidate_account_auth_cache()
        payload = self.get_account_auth_status()
        payload["credentials_saved"] = True
        if gateway_configure_payload is not None:
            payload["gateway_credentials_configured"] = bool(gateway_configure_payload.get("ok", True))
        return payload

    def _resolve_account_from_hint(self, account_hint: str, accounts: list[str]) -> str | None:
        hint = str(account_hint or "").strip()
        if not accounts:
            return None
        if hint:
            exact = next((acc for acc in accounts if acc == hint), None)
            if exact is not None:
                return exact
            prefix_matches = [acc for acc in accounts if acc.startswith(hint)]
            if len(prefix_matches) == 1:
                return prefix_matches[0]
            contains_matches = [acc for acc in accounts if hint in acc]
            if len(contains_matches) == 1:
                return contains_matches[0]
            return None
        if len(accounts) == 1:
            return accounts[0]
        return None

    def _build_account_options(self, accounts: list[str], resolved_account_no: str | None = None) -> list[dict[str, Any]]:
        options: list[dict[str, Any]] = []
        normalized_resolved = str(resolved_account_no or "").strip()
        for raw_account in accounts:
            account_no = str(raw_account or "").strip()
            if not account_no:
                continue
            masked = f"{account_no[:-2]}**" if len(account_no) > 2 else account_no
            selected = bool(normalized_resolved) and account_no == normalized_resolved
            label = f"{masked} (selected)" if selected else masked
            options.append(
                {
                    "value": account_no,
                    "label": label,
                    "masked": masked,
                    "selected": selected,
                }
            )
        return options

    def _server_context(self) -> tuple[str, str]:
        if not self.client.is_connected():
            return "", "unknown"
        with contextlib.suppress(Exception):
            backend_status = self.client.backend_status() if hasattr(self.client, "backend_status") else {}
            explicit_mode = str(backend_status.get("server_mode") or "").strip()
            if explicit_mode:
                return str(backend_status.get("server_gubun") or ""), explicit_mode
        try:
            server_gubun = self.client.get_server_gubun()
        except Exception:
            server_gubun = ""
        if server_gubun == "1":
            return server_gubun, "simulation"
        if server_gubun:
            return server_gubun, "real"
        return server_gubun, "real"

    def _cached_runtime_account_context(self) -> dict[str, Any]:
        cached = self._cached_account_payload() or {}
        account_hint, password, credential_source = self._load_account_credentials()
        password_configured = (not self._account_password_required()) or (len(password) == 4 and password.isdigit())
        resolved_account_no = str(cached.get("resolved_account_no") or "").strip() or None
        connected = bool(cached.get("connected"))
        accounts_total = int(cached.get("accounts_total", 0) or 0)
        account_options = list(cached.get("account_options") or [])
        server_gubun = str(cached.get("server_gubun") or "")
        server_mode = str(cached.get("server_mode") or ("real" if connected else "unknown"))
        auth_status = str(cached.get("auth_status") or ("connected" if connected else "disconnected"))
        if connected and not password_configured:
            auth_status = "needs_password"
        if not connected:
            auth_status = "disconnected"
        simulation_context = self._is_simulation_account_payload(cached)
        if simulation_context:
            auth_status = "simulation"
            resolved_account_no = None
            accounts_total = 0
            account_options = []
        cached_error = str(cached.get("last_error") or "") or self._last_account_error
        if _is_auto_prepare_pause_error(cached_error):
            cached_error = None
        return {
            "generated_at": _now_iso(),
            "backend": str(cached.get("backend") or "unknown"),
            "connected": connected,
            "server_gubun": server_gubun,
            "server_mode": server_mode,
            "account_hint": account_hint,
            "resolved_account_no": resolved_account_no,
            "accounts_total": accounts_total,
            "account_options": account_options,
            "password_configured": password_configured,
            "credential_source": credential_source,
            "runtime_credentials_active": credential_source == "runtime",
            "runtime_credentials_updated_at": self._runtime_credentials_updated_at,
            "auth_status": auth_status,
            "financial_snapshot_ready": False if simulation_context else _financial_snapshot_ready(cached),
            "last_error": (
                _SIMULATION_SERVER_MESSAGE
                if simulation_context
                else cached_error
            ),
            "account_no": None if simulation_context else cached.get("account_no"),
            "deposit": None if simulation_context else cached.get("deposit"),
            "orderable_cash": None if simulation_context else cached.get("orderable_cash"),
            "withdrawable_cash": None if simulation_context else cached.get("withdrawable_cash"),
            "d2_estimated_cash": None if simulation_context else cached.get("d2_estimated_cash"),
            "total_eval_amount": None if simulation_context else cached.get("total_eval_amount"),
            "total_buy_amount": None if simulation_context else cached.get("total_buy_amount"),
            "total_pnl_amount": None if simulation_context else cached.get("total_pnl_amount"),
            "total_return_pct": None if simulation_context else cached.get("total_return_pct"),
            "account_pipeline": None if simulation_context else cached.get("account_pipeline"),
            "next_step": _SIMULATION_SERVER_MESSAGE if simulation_context else cached.get("next_step"),
            "sync_errors": None if simulation_context else cached.get("sync_errors"),
        }

    def _snapshot_to_dict(self, snapshot: AccountSnapshot | None) -> dict[str, Any]:
        if snapshot is None:
            return {
                "account_no": None,
                "deposit": None,
                "orderable_cash": None,
                "withdrawable_cash": None,
                "d2_estimated_cash": None,
                "total_eval_amount": None,
                "total_buy_amount": None,
                "total_pnl_amount": None,
                "total_return_pct": None,
            }
        return {
            "account_no": snapshot.account_no,
            "deposit": _safe_number(snapshot.deposit, 4),
            "orderable_cash": _safe_number(snapshot.orderable_cash, 4),
            "withdrawable_cash": _safe_number(snapshot.withdrawable_cash, 4),
            "d2_estimated_cash": _safe_number(snapshot.d2_estimated_cash, 4),
            "total_eval_amount": _safe_number(snapshot.total_eval_amount, 4),
            "total_buy_amount": _safe_number(snapshot.total_buy_amount, 4),
            "total_pnl_amount": _safe_number(snapshot.total_pnl_amount, 4),
            "total_return_pct": _safe_number(snapshot.total_return_pct, 4),
        }

    def _build_account_overview_payload(
        self,
        *,
        snapshot: AccountSnapshot | None = None,
        last_error: str | None = None,
        allow_live_probe: bool = True,
        persist: bool = True,
    ) -> dict[str, Any]:
        account_hint, password, credential_source = self._load_account_credentials()
        primary_connected = False
        reconciliation_required = False
        if allow_live_probe:
            if self._primary_live_probe_deferred():
                try:
                    payload = self._build_payload_from_bundle(
                        self._get_account_bundle_status(),
                        last_error=last_error,
                    )
                except Exception as exc:
                    payload = self._build_account_overview_payload(
                        last_error=str(exc) or last_error,
                        allow_live_probe=False,
                        persist=persist,
                    )
                payload["primary_probe_deferred"] = True
                return payload
            backend = self.client.backend_status() if hasattr(self.client, "backend_status") else {"backend": "unknown", "connected": False}
            reconciliation_required = bool(backend.get("reconciliation_required"))
            connected = bool(backend.get("connected"))
            primary_connected = connected
            if not connected:
                with contextlib.suppress(Exception):
                    bundle_status = self._get_account_bundle_status()
                    if isinstance(bundle_status, dict) and bool(bundle_status.get("connected")):
                        return self._build_payload_from_bundle(bundle_status, last_error=last_error)
            accounts = self.client.get_account_numbers() if connected else []
            resolved_account_no = self._resolve_account_from_hint(account_hint, accounts)
            account_options = self._build_account_options(accounts, resolved_account_no)
            server_gubun, server_mode = self._server_context()
        else:
            cached_context = self._cached_runtime_account_context()
            backend = {
                "backend": cached_context.get("backend", "unknown"),
                "connected": bool(cached_context.get("connected")),
                "reconciliation_required": bool(cached_context.get("reconciliation_required")),
            }
            reconciliation_required = bool(backend.get("reconciliation_required"))
            connected = bool(cached_context.get("connected"))
            accounts = [""] * int(cached_context.get("accounts_total", 0) or 0)
            resolved_account_no = cached_context.get("resolved_account_no")
            account_options = list(cached_context.get("account_options") or [])
            server_gubun = str(cached_context.get("server_gubun") or "")
            server_mode = str(cached_context.get("server_mode") or ("real" if connected else "unknown"))
            primary_connected = bool(cached_context.get("primary_connected", connected))
        password_configured = (not self._account_password_required()) or (len(password) == 4 and password.isdigit())
        effective_password_configured = password_configured or snapshot is not None
        snapshot_data = self._snapshot_to_dict(snapshot)
        financial_snapshot_ready = _financial_snapshot_ready(snapshot_data)
        if reconciliation_required and not last_error:
            last_error = "Live order journal reconciliation is required."

        auth_status = "disconnected"
        if connected:
            auth_status = "connected"
            if reconciliation_required:
                auth_status = "error"
            elif financial_snapshot_ready:
                auth_status = "ready"
            elif not effective_password_configured:
                auth_status = "needs_password"
            elif last_error:
                auth_status = "error"

        payload = {
            "generated_at": _now_iso(),
            "backend": str(backend.get("backend", "unknown")),
            "connected": connected,
            "server_gubun": server_gubun,
            "server_mode": server_mode,
            "primary_connected": primary_connected,
            "account_hint": account_hint,
            "resolved_account_no": resolved_account_no,
            "accounts_total": len(accounts),
            "account_options": account_options,
            "password_configured": effective_password_configured,
            "credential_source": credential_source,
            "runtime_credentials_active": credential_source == "runtime",
            "runtime_credentials_updated_at": self._runtime_credentials_updated_at,
            "auth_status": auth_status,
            "financial_snapshot_ready": financial_snapshot_ready,
            "reconciliation_required": reconciliation_required,
            "last_error": last_error,
            **snapshot_data,
        }
        if str(payload.get("server_mode") or "") == "real" and not bool(payload.get("primary_connected")):
            payload["primary_connection_required"] = True
        account_pipeline = self._build_account_pipeline(
            payload,
            {"include_snapshot": snapshot is not None, "include_holdings": False},
            {"snapshot": last_error} if last_error else {},
        )
        payload["account_pipeline"] = account_pipeline
        payload["next_step"] = last_error or self._next_step_from_account_pipeline(account_pipeline)
        if self._is_simulation_account_payload(payload):
            payload = self._apply_simulation_account_blocker(payload)
        self._last_account_overview = payload
        self._last_account_error = str(payload.get("last_error") or "").strip() or last_error
        self._invalidate_account_auth_cache()
        if persist:
            self._save_state_patch(
                account_snapshot=payload,
                last_account_sync_at=payload.get("generated_at"),
                last_account_sync_error=str(payload.get("last_error") or "").strip() or last_error,
            )
        return payload

    def _build_account_refresh_error_payload(self, *, last_error: str | None = None) -> dict[str, Any]:
        cached_auth = self._cached_runtime_account_context()
        payload = dict(cached_auth)
        payload["generated_at"] = _now_iso()
        payload["last_error"] = last_error

        connected = bool(payload.get("connected"))
        password_configured = bool(payload.get("password_configured"))
        payload["financial_snapshot_ready"] = _financial_snapshot_ready(payload)
        if connected:
            payload["auth_status"] = "error" if last_error else ("ready" if payload.get("deposit") is not None else "connected")
            if not password_configured:
                payload["auth_status"] = "needs_password"
        else:
            payload["auth_status"] = "disconnected"
        account_pipeline = self._build_account_pipeline(
            payload,
            {"include_snapshot": True, "include_holdings": True},
            {"snapshot": last_error} if last_error else {},
        )
        payload["account_pipeline"] = account_pipeline
        payload["next_step"] = last_error or self._next_step_from_account_pipeline(account_pipeline)
        if self._is_simulation_account_payload(payload):
            payload = self._apply_simulation_account_blocker(payload)

        self._last_account_overview = payload
        self._last_account_error = str(payload.get("last_error") or "").strip() or last_error
        self._invalidate_account_auth_cache()
        self._save_state_patch(
            account_snapshot=payload,
            last_account_sync_at=payload.get("generated_at"),
            last_account_sync_error=str(payload.get("last_error") or "").strip() or last_error,
        )
        return payload

    def _build_account_auth_probe_failure_payload(self, error: Exception) -> dict[str, Any]:
        error_text = (str(error).strip() or error.__class__.__name__)[:500]
        payload = self._build_account_overview_payload(
            last_error=error_text,
            allow_live_probe=False,
            persist=False,
        )
        payload.update(
            {
                "connected": False,
                "primary_connected": False,
                "auth_status": "error",
                "financial_snapshot_ready": False,
                "last_error": error_text,
                "failure": {
                    "stage": "account_auth_probe",
                    "code": 8005 if "8005" in error_text else None,
                    "retryable": "8005" in error_text,
                    "reason": error_text,
                },
            }
        )
        payload["account_pipeline"] = self._build_account_pipeline(
            payload,
            {"include_snapshot": False, "include_holdings": False},
            {"snapshot": error_text},
        )
        payload["next_step"] = (
            "Reconnect the Kiwoom REST account session, then refresh account state."
            if "8005" in error_text
            else "Restore the Kiwoom account session, then refresh account state."
        )
        self._last_account_overview = payload
        self._last_account_error = error_text
        return payload

    def get_account_auth_status(self) -> dict[str, Any]:
        self._consume_account_refresh_result()
        now_ts = time.monotonic()
        cached_auth = self._account_auth_cache_payload
        if cached_auth is not None and now_ts < self._account_auth_cache_expires_at:
            return dict(cached_auth)
        if bool(getattr(getattr(self, "client", None), "external_session_gateway", False)):
            payload = self._external_gateway_account_auth_payload(refresh=False)
            self._account_auth_cache_payload = dict(payload)
            self._account_auth_cache_expires_at = now_ts + _ACCOUNT_AUTH_CACHE_TTL_SEC
            return payload
        cached_snapshot = self._cached_account_payload()
        cached_runtime_context: dict[str, Any] = {}
        with contextlib.suppress(Exception):
            cached_runtime_context = self._cached_runtime_account_context()
        allow_live_probe = (not self._account_refresh_active()) and (not self._live_sync_lock.locked())
        current_error = None if _is_auto_prepare_pause_error(self._last_account_error) else self._last_account_error
        try:
            if allow_live_probe:
                live_auth = self._build_account_overview_payload(
                    last_error=current_error,
                    allow_live_probe=True,
                    persist=False,
                )
            else:
                live_auth = self._build_account_overview_payload(
                    last_error=current_error,
                    allow_live_probe=False,
                    persist=False,
                )
        except Exception as exc:
            failed_auth = self._build_account_auth_probe_failure_payload(exc)
            self._account_auth_cache_payload = dict(failed_auth)
            self._account_auth_cache_expires_at = now_ts + _ACCOUNT_AUTH_CACHE_TTL_SEC
            return failed_auth
        if (
            str(live_auth.get("auth_status") or "") == "disconnected"
            and self._has_live_connected_account_context(cached_runtime_context)
        ):
            primary_login = self._ensure_primary_client_login(timeout_sec=90.0)
            if bool(primary_login.get("connected")):
                restored_auth = self._build_account_overview_payload(
                    last_error=current_error,
                    allow_live_probe=True,
                    persist=False,
                )
                live_auth = self._merge_current_auth_with_snapshot(restored_auth, cached_snapshot)
                live_auth["primary_login"] = primary_login
                live_auth["primary_connected"] = True
        merged = self._merge_current_auth_with_snapshot(live_auth, cached_snapshot)
        if merged != live_auth:
            merged["generated_at"] = _now_iso()
            self._last_account_overview = merged
            self._last_account_error = merged.get("last_error")
        self._account_auth_cache_payload = dict(merged)
        self._account_auth_cache_expires_at = now_ts + _ACCOUNT_AUTH_CACHE_TTL_SEC
        return merged

    def _uses_external_session_gateway(self) -> bool:
        return bool(getattr(getattr(self, "client", None), "external_session_gateway", False))

    def _client_backend_status(self) -> dict[str, Any]:
        try:
            status = self.client.backend_status() if hasattr(self.client, "backend_status") else {}
        except Exception:
            return {}
        return dict(status) if isinstance(status, dict) else {}

    def _client_capabilities(self, backend_status: dict[str, Any] | None = None) -> dict[str, Any]:
        status = dict(backend_status) if isinstance(backend_status, dict) else self._client_backend_status()
        raw = status.get("capabilities")
        capabilities = dict(raw) if isinstance(raw, dict) else {}
        client = getattr(self, "client", None)
        if hasattr(client, "interactive_login_required"):
            capabilities.setdefault("interactive_login_required", bool(client.interactive_login_required))
        if hasattr(client, "account_password_required"):
            capabilities.setdefault("account_password_required", bool(client.account_password_required))
        if hasattr(client, "strict_account_query_errors"):
            capabilities.setdefault("strict_account_query_errors", bool(client.strict_account_query_errors))
        return capabilities

    def _interactive_login_required(self, backend_status: dict[str, Any] | None = None) -> bool:
        capabilities = self._client_capabilities(backend_status)
        if "interactive_login_required" in capabilities:
            return bool(capabilities["interactive_login_required"])
        if "interactive_login" in capabilities:
            return bool(capabilities["interactive_login"])
        return True

    def _account_password_required(self, backend_status: dict[str, Any] | None = None) -> bool:
        capabilities = self._client_capabilities(backend_status)
        if "account_password_required" in capabilities:
            return bool(capabilities["account_password_required"])
        return True

    def _execution_provider_source(self, backend_status: dict[str, Any] | None = None) -> str:
        status = dict(backend_status) if isinstance(backend_status, dict) else self._client_backend_status()
        provider = str(status.get("provider") or "").strip().lower()
        backend = str(status.get("backend") or "").strip().lower()
        if provider == "kiwoom_rest" or backend == "kiwoom_rest_execution" or bool(
            getattr(getattr(self, "client", None), "kiwoom_rest_execution_adapter", False)
        ):
            return "kiwoom_rest"
        if self._uses_external_session_gateway():
            return "external_session_gateway"
        return "in_process_session_port"

    def _external_gateway_snapshot_response(
        self,
        *,
        refresh: bool = False,
        account_no: str = "",
        password: str = "",
        include_holdings: bool = True,
        include_open_orders: bool = True,
        include_order_history: bool = True,
        order_date: str | None = None,
    ) -> dict[str, Any]:
        if hasattr(self.client, "get_gateway_account_snapshot"):
            return dict(
                self.client.get_gateway_account_snapshot(
                    account_no=account_no,
                    password=password,
                    refresh=refresh,
                    include_holdings=include_holdings,
                    include_open_orders=include_open_orders,
                    include_order_history=include_order_history,
                    order_date=order_date,
                )
                or {}
            )
        if hasattr(self.client, "request"):
            action = "account_snapshot_refresh" if refresh else "account_snapshot"
            return dict(
                self.client.request(
                    {
                        "action": action,
                        "account_no": account_no,
                        "password": password,
                        "include_holdings": include_holdings,
                        "include_open_orders": include_open_orders,
                        "include_order_history": include_order_history,
                        "order_date": order_date,
                    }
                )
                or {}
            )
        return {"ok": False, "error": "external gateway client cannot return account snapshot"}

    def _external_gateway_account_auth_payload(self, *, refresh: bool = False) -> dict[str, Any]:
        account_hint = ""
        password = ""
        credential_source = "none"
        with contextlib.suppress(Exception):
            account_hint, password, credential_source = self._load_account_credentials()
        backend_status: dict[str, Any] = {}
        with contextlib.suppress(Exception):
            backend_status = self.client.backend_status() if hasattr(self.client, "backend_status") else {}
        reconciliation_required = bool(backend_status.get("reconciliation_required"))
        soft_disconnect_active = bool(backend_status.get("soft_disconnect_active"))
        if soft_disconnect_active:
            account_hint = ""
            password = ""
            credential_source = "none"
        connected = bool(backend_status.get("connected"))
        server_mode = _infer_server_mode_from_backend_status(backend_status, connected=connected)
        accounts = [str(account).strip() for account in list(backend_status.get("accounts") or []) if str(account).strip()]
        account_from_hint = self._resolve_account_from_hint(account_hint, accounts)
        account_from_status = str(backend_status.get("resolved_account_no") or "").strip()
        account_for_refresh = str(account_from_status or account_from_hint or account_hint or "").strip()
        cached_snapshot_payload = self._cached_account_payload()
        cached_snapshot = dict(cached_snapshot_payload) if isinstance(cached_snapshot_payload, dict) else {}
        cached_snapshot_account = str(
            cached_snapshot.get("resolved_account_no")
            or cached_snapshot.get("account_no")
            or ""
        ).strip()
        cache_matches_account = (
            not cached_snapshot_account
            or not account_for_refresh
            or cached_snapshot_account == account_for_refresh
        )
        use_cached_snapshot = bool(cached_snapshot) and cache_matches_account
        backend_password_configured = bool(backend_status.get("password_configured") or backend_status.get("financial_snapshot_ready"))
        request_password_configured = len(str(password or "").strip()) == 4 and str(password or "").strip().isdigit()
        refresh_blocker = ""
        if refresh and connected:
            if len(accounts) > 1 and not account_for_refresh:
                refresh_blocker = "Multiple Kiwoom accounts were found. Choose the live account before refreshing account balances."
            elif not request_password_configured and not backend_password_configured:
                refresh_blocker = "Account password must be exactly 4 digits before refreshing account balances."
        if refresh_blocker:
            raw = {
                "ok": False,
                "generated_at": _now_iso(),
                "snapshot": None,
                "holdings": None,
                "open_orders": None,
                "error": refresh_blocker,
            }
        elif connected and refresh:
            raw = self._external_gateway_snapshot_response(
                refresh=refresh,
                account_no=account_for_refresh,
                password=password,
                include_holdings=True,
                include_open_orders=True,
                include_order_history=refresh,
            )
        elif connected and use_cached_snapshot:
            raw = {
                "ok": True,
                "generated_at": cached_snapshot.get("generated_at") or _now_iso(),
                "snapshot": cached_snapshot,
                "holdings": list(cached_snapshot.get("holdings") or []) if isinstance(cached_snapshot.get("holdings"), list) else None,
                "open_orders": list(cached_snapshot.get("open_orders") or []) if isinstance(cached_snapshot.get("open_orders"), list) else None,
                "resolved_account_no": cached_snapshot_account or None,
                "password_configured": cached_snapshot.get("password_configured"),
                "errors": {},
            }
        elif connected:
            raw = self._external_gateway_snapshot_response(
                refresh=False,
                account_no=account_for_refresh,
                password=password,
                include_holdings=True,
                include_open_orders=True,
                include_order_history=False,
            )
        else:
            raw = {
                "ok": False,
                "generated_at": _now_iso(),
                "snapshot": None,
                "holdings": None,
                "open_orders": None,
                "error": "gateway_disconnected",
            }
        snapshot = raw.get("snapshot") if isinstance(raw.get("snapshot"), dict) else {}
        resolved_account = str(
            snapshot.get("resolved_account_no")
            or snapshot.get("account_no")
            or raw.get("resolved_account_no")
            or account_from_status
            or account_from_hint
            or (accounts[0] if len(accounts) == 1 else "")
            or ""
        ).strip()
        holdings = raw.get("holdings")
        if holdings is None and isinstance(snapshot.get("holdings"), list):
            holdings = snapshot.get("holdings")
        open_orders = raw.get("open_orders")
        if open_orders is None and isinstance(snapshot.get("open_orders"), list):
            open_orders = snapshot.get("open_orders")
        financial_ready = _financial_snapshot_ready(snapshot)
        password_configured = bool(
            snapshot.get("password_configured")
            or raw.get("password_configured")
            or backend_password_configured
            or request_password_configured
            or financial_ready
        )
        account_options = self._build_account_options(accounts, resolved_account or None)
        auth_status = "disconnected"
        if connected and server_mode == "simulation":
            auth_status = "simulation"
        elif connected and financial_ready and resolved_account and not reconciliation_required:
            auth_status = "ready"
        elif connected and reconciliation_required:
            auth_status = "error"
        elif connected and not password_configured:
            auth_status = "needs_password"
        elif connected and resolved_account:
            auth_status = "connected"
        elif connected:
            auth_status = "connected"
        last_error = (
            str(raw.get("error") or "").strip()
            or "; ".join(str(value) for value in (raw.get("errors") or {}).values() if value)
            if isinstance(raw.get("errors"), dict)
            else str(raw.get("error") or "").strip()
        )
        if reconciliation_required and not last_error:
            last_error = "Live order journal reconciliation is required."
        payload = {
            "generated_at": raw.get("generated_at") or _now_iso(),
            "auth_status": auth_status,
            "connected": connected,
            "primary_connected": connected,
            "primary_connection_required": not connected,
            "server_mode": server_mode,
            "backend": str(backend_status.get("backend") or "external_gateway"),
            "source": "external_session_gateway",
            "session_id": backend_status.get("session_id") or raw.get("session_id"),
            "accounts_total": len(accounts),
            "accounts": accounts,
            "account_options": account_options,
            "account_hint": account_hint,
            "resolved_account_no": resolved_account or None,
            "account_no": resolved_account or None,
            "password_configured": password_configured,
            "credential_source": credential_source,
            "runtime_credentials_active": credential_source == "runtime",
            "runtime_credentials_updated_at": getattr(self, "_runtime_credentials_updated_at", None),
            "financial_snapshot_ready": financial_ready,
            "reconciliation_required": reconciliation_required,
            "last_error": last_error or None,
            "next_step": last_error or None,
        }
        payload.update(snapshot)
        payload["auth_status"] = auth_status
        payload["connected"] = connected
        payload["primary_connected"] = connected
        payload["primary_connection_required"] = not connected
        payload["source"] = "external_session_gateway"
        payload["session_id"] = backend_status.get("session_id") or raw.get("session_id")
        payload["resolved_account_no"] = resolved_account or payload.get("resolved_account_no")
        payload["account_no"] = resolved_account or payload.get("account_no")
        payload["account_options"] = account_options
        payload["account_hint"] = account_hint
        payload["password_configured"] = password_configured
        payload["financial_snapshot_ready"] = financial_ready
        payload["reconciliation_required"] = reconciliation_required
        payload["last_error"] = last_error or None
        payload["next_step"] = last_error or None
        payload["reason"] = raw.get("reason")
        payload["requested_account_no"] = raw.get("requested_account_no")
        payload["cached_account_no"] = raw.get("cached_account_no")
        if isinstance(holdings, list):
            payload["holdings"] = list(holdings)
            payload["holdings_count"] = len(holdings)
        if isinstance(open_orders, list):
            payload["open_orders"] = list(open_orders)
            payload["open_orders_count"] = _count_working_open_orders(open_orders) or 0
        pipeline_bundle = {
            "include_snapshot": connected,
            "include_holdings": isinstance(holdings, list),
            "include_open_orders": isinstance(open_orders, list),
        }
        if isinstance(holdings, list):
            pipeline_bundle["holdings"] = holdings
        if isinstance(open_orders, list):
            pipeline_bundle["open_orders"] = open_orders
        pipeline_errors = dict(raw.get("errors") or {}) if isinstance(raw.get("errors"), dict) else {}
        if last_error and not pipeline_errors:
            pipeline_errors["snapshot"] = last_error
        account_pipeline = self._build_account_pipeline(payload, pipeline_bundle, pipeline_errors)
        payload["account_pipeline"] = account_pipeline
        payload["next_step"] = payload.get("next_step") or self._next_step_from_account_pipeline(account_pipeline)
        self._last_account_overview = dict(payload)
        self._last_account_error = payload.get("last_error")
        with contextlib.suppress(Exception):
            self._save_state_patch(
                account_snapshot=payload,
                last_account_sync_at=payload.get("generated_at"),
                last_account_sync_error=payload.get("last_error"),
            )
        return payload

    def _connect_external_gateway_account(
        self,
        *,
        request_login_if_manual: bool = True,
    ) -> dict[str, Any]:
        self._load_account_credentials()
        self._invalidate_account_auth_cache()
        login_requested = bool(request_login_if_manual)
        login_error: str | None = None

        if login_requested:
            try:
                if hasattr(self.client, "login"):
                    self.client.login(timeout_sec=90.0)
                elif hasattr(self.client, "request"):
                    result = dict(
                        self.client.request(
                            {
                                "action": "connect",
                                "confirm_connect": True,
                                "timeout_sec": 90.0,
                            }
                        )
                        or {}
                    )
                    if not bool(result.get("ok")):
                        login_error = str(result.get("error") or result.get("reason") or "Gateway connect failed.")
                else:
                    login_error = "External Gateway client does not support login."
            except Exception as exc:
                login_error = str(exc)

        payload = self._external_gateway_account_auth_payload(refresh=login_requested and not login_error)
        payload["login_requested"] = login_requested
        payload["login_completed"] = bool(payload.get("connected"))
        payload["login_automation_enabled"] = False
        payload["gateway_login_requested"] = login_requested
        payload["account_window_opened"] = False

        if login_error:
            payload["login_completed"] = False
            payload["last_error"] = login_error
            payload["next_step"] = login_error
        elif login_requested and not bool(payload.get("connected")):
            payload["next_step"] = (
                str(payload.get("next_step") or "").strip()
                or "Gateway login was requested. Complete the Kiwoom login window, then refresh account status."
            )
        elif bool(payload.get("connected")) and str(payload.get("auth_status") or "") != "ready":
            payload["next_step"] = (
                str(payload.get("next_step") or "").strip()
                or "Gateway is connected. Refresh the account snapshot to complete account readiness."
            )
        elif bool(payload.get("connected")):
            payload["next_step"] = "External Gateway account session is ready."

        self._account_auth_cache_payload = dict(payload)
        self._account_auth_cache_expires_at = time.monotonic() + _ACCOUNT_AUTH_CACHE_TTL_SEC
        return payload

    def _prepare_external_gateway_account_session(self) -> dict[str, Any]:
        self._load_account_credentials()
        self._invalidate_account_auth_cache()
        steps: list[str] = []
        payload = self._external_gateway_account_auth_payload(refresh=False)

        if not bool(payload.get("connected")):
            steps.append("connect")
            payload = self._connect_external_gateway_account(request_login_if_manual=True)
            if payload.get("login_requested"):
                steps.append("refresh")

        ready = (
            bool(payload.get("connected"))
            and str(payload.get("auth_status") or "") == "ready"
            and bool(payload.get("financial_snapshot_ready"))
        )
        if ready:
            if "refresh" not in steps:
                steps.append("refresh")
            refreshed_payload = self._external_gateway_account_auth_payload(refresh=True)
            if isinstance(refreshed_payload, dict):
                payload = refreshed_payload
            ready = (
                bool(payload.get("connected"))
                and str(payload.get("auth_status") or "") == "ready"
                and bool(payload.get("financial_snapshot_ready"))
            )
        if bool(payload.get("connected")) and not ready:
            if "refresh" not in steps:
                steps.append("refresh")
            payload = self._external_gateway_account_auth_payload(refresh=True)
            ready = (
                bool(payload.get("connected"))
                and str(payload.get("auth_status") or "") == "ready"
                and bool(payload.get("financial_snapshot_ready"))
            )

        payload = dict(payload)
        payload["prepare_requested"] = True
        payload["prepare_steps"] = steps
        payload["prepare_completed"] = ready
        payload["account_window_opened"] = False
        payload["account_window_required"] = False
        if ready:
            live_sync_result = self._maybe_sync_positions_from_live_account(force=True)
            payload["live_sync_result"] = live_sync_result
            if not bool(live_sync_result.get("ok")):
                payload["prepare_completed"] = False
                payload["last_error"] = str(
                    live_sync_result.get("error")
                    or live_sync_result.get("reason")
                    or "Live holdings/open-orders sync failed."
                )
        if ready:
            payload["next_step"] = (
                "External Gateway account session is ready."
                if payload["prepare_completed"]
                else "Gateway account is ready, but live holdings/open-orders sync failed."
            )
        elif not bool(payload.get("connected")):
            payload["next_step"] = (
                str(payload.get("next_step") or "").strip()
                or "Complete the Kiwoom login window owned by the external Gateway, then run prepare again."
            )
        else:
            payload["next_step"] = (
                str(payload.get("next_step") or "").strip()
                or "Gateway is connected, but account snapshot refresh is not ready yet."
            )
        return payload

    def get_gateway_status(self) -> dict[str, Any]:
        state = self.state_store.load()
        backend_status: dict[str, Any] = {}
        with contextlib.suppress(Exception):
            backend_status = self.client.backend_status() if hasattr(self.client, "backend_status") else {}
        gateway_capabilities = backend_status.get("capabilities") if isinstance(backend_status.get("capabilities"), dict) else {}
        source = self._execution_provider_source(backend_status)
        provider = str(backend_status.get("provider") or ("kiwoom_rest" if source == "kiwoom_rest" else source))
        connected = bool(backend_status.get("connected"))
        engine_state = str(state.get("engine_state") or "STOPPED").upper()
        engine_active = engine_state in _ACTIVE_ENGINE_STATES
        gateway_owner = "external" if source == "external_session_gateway" else "api_process"
        primary_connected = False
        with contextlib.suppress(Exception):
            primary_connected = bool(self.client.is_connected())
        server_mode = str(backend_status.get("server_mode") or "")
        if not server_mode and connected and hasattr(self.client, "get_server_gubun"):
            with contextlib.suppress(Exception):
                server_gubun = str(self.client.get_server_gubun() or "").strip()
                if server_gubun == "1":
                    server_mode = "simulation"
                elif server_gubun:
                    server_mode = "real"
        if not server_mode:
            server_mode = _infer_server_mode_from_backend_status(backend_status, connected=connected)
        cached_snapshot = self._cached_account_payload() or {}
        if source in {"external_session_gateway", "kiwoom_rest"}:
            accounts = [str(account).strip() for account in list(backend_status.get("accounts") or []) if str(account).strip()]
            resolved_account = str(
                backend_status.get("resolved_account_no")
                or (accounts[0] if len(accounts) == 1 else "")
            ).strip()
            account_resolved = bool(backend_status.get("account_resolved")) or bool(resolved_account)
            password_configured = (not self._account_password_required(backend_status)) or bool(
                backend_status.get("password_configured")
            )
            cached_account = str(
                cached_snapshot.get("resolved_account_no")
                or cached_snapshot.get("account_no")
                or ""
            ).strip()
            cached_snapshot_matches = bool(
                connected
                and resolved_account
                and cached_account == resolved_account
                and _financial_snapshot_ready(cached_snapshot)
            )
            financial_snapshot_ready = bool(
                backend_status.get("financial_snapshot_ready")
                or cached_snapshot_matches
            )
            account_snapshot_capability = bool(
                gateway_capabilities.get("account_snapshot", False)
                or cached_snapshot_matches
            )
        else:
            resolved_account = str(
                cached_snapshot.get("resolved_account_no")
                or cached_snapshot.get("account_no")
                or state.get("runtime_account_hint")
                or ""
            ).strip()
            account_resolved = bool(resolved_account)
            password_configured = bool(cached_snapshot.get("password_configured"))
            financial_snapshot_ready = bool(cached_snapshot.get("financial_snapshot_ready"))
            account_snapshot_capability = bool(gateway_capabilities.get("account_snapshot", connected or bool(cached_snapshot)))
        if source in {"external_session_gateway", "kiwoom_rest"}:
            last_error = backend_status.get("last_error") or backend_status.get("error")
            last_account_sync_at = (
                backend_status.get("last_account_snapshot_at")
                or backend_status.get("last_account_sync_at")
                or state.get("last_account_sync_at")
            )
        else:
            last_error = (
                state.get("last_live_sync_error")
                or state.get("last_account_sync_error")
                or cached_snapshot.get("last_error")
                or backend_status.get("last_error")
            )
            last_account_sync_at = state.get("last_account_sync_at") or cached_snapshot.get("generated_at")
        return {
            "generated_at": _now_iso(),
            "session_id": backend_status.get("session_id"),
            "connected": connected,
            "primary_connected": primary_connected,
            "gateway_owner": gateway_owner,
            "api_strategy_restart_safe": bool(gateway_owner == "external" and connected and not engine_active),
            "gateway_restart_safe": bool(not connected),
            "server_mode": server_mode or None,
            "backend": str(backend_status.get("backend") or "unknown"),
            "provider": provider,
            "account_resolved": account_resolved,
            "resolved_account_no": resolved_account or None,
            "password_configured": password_configured,
            "financial_snapshot_ready": financial_snapshot_ready,
            "last_gateway_error": str(last_error) if last_error else None,
            "last_account_sync_at": last_account_sync_at,
            "last_live_sync_at": state.get("last_live_sync_at"),
            "last_live_orders_sync_at": state.get("last_live_orders_sync_at"),
            "last_live_order_history_sync_at": state.get("last_live_order_history_sync_at"),
            "live_open_orders_count": int(state.get("live_open_orders_count", 0) or 0),
            "live_positions_count": int(state.get("live_positions_count", 0) or 0),
            "live_orders_enabled": bool(backend_status.get("live_orders_enabled", False)),
            "execution_mode": backend_status.get("execution_mode"),
            "symbol_allowlist_mode": backend_status.get("symbol_allowlist_mode"),
            "symbol_allowlist_count": backend_status.get("symbol_allowlist_count"),
            "symbol_allowlist_id": backend_status.get("symbol_allowlist_id"),
            "symbol_allowlist_fingerprint": backend_status.get("symbol_allowlist_fingerprint"),
            "symbol_allowlist_source_commit": backend_status.get("symbol_allowlist_source_commit"),
            "durable_buy_brake_path": backend_status.get("durable_buy_brake_path"),
            "durable_buy_brake_engaged": (
                backend_status.get("durable_buy_brake_engaged") if "durable_buy_brake_engaged" in backend_status else None
            ),
            "max_order_qty": _safe_int(backend_status.get("max_order_qty") or backend_status.get("max_buy_qty"), 0) or None,
            "max_order_value": _safe_number(backend_status.get("max_order_value") or backend_status.get("max_buy_notional"), 4),
            "max_buy_qty": _safe_int(backend_status.get("max_buy_qty") or backend_status.get("max_order_qty"), 0) or None,
            "max_buy_notional": _safe_number(backend_status.get("max_buy_notional") or backend_status.get("max_order_value"), 4),
            "max_new_buys_per_cycle": _safe_int(
                backend_status.get("max_new_buys_per_cycle"),
                0,
            )
            or None,
            "capabilities": {
                "quotes": bool(gateway_capabilities.get("quotes", connected)),
                "daily_bars": bool(gateway_capabilities.get("daily_bars", False)),
                "chejan_events": bool(gateway_capabilities.get("chejan_events", False)),
                "order_preview": bool(gateway_capabilities.get("order_preview", False)),
                "order_preview_basic": bool(gateway_capabilities.get("order_preview_basic", True)),
                "order_preview_hard_blockers": bool(gateway_capabilities.get("order_preview_hard_blockers", False)),
                "order_submit": bool(
                    gateway_capabilities.get("order_submit", False)
                    or gateway_capabilities.get("buy_submit", False)
                    or gateway_capabilities.get("sell_submit", False)
                ),
                "buy_submit": bool(gateway_capabilities.get("buy_submit", gateway_capabilities.get("order_submit", False))),
                "sell_submit": bool(gateway_capabilities.get("sell_submit", gateway_capabilities.get("order_submit", False))),
                "order_cancel": bool(gateway_capabilities.get("order_cancel", False)),
                "interactive_login_required": self._interactive_login_required(backend_status),
                "account_password_required": self._account_password_required(backend_status),
                "strict_account_query_errors": bool(gateway_capabilities.get("strict_account_query_errors", False)),
                "account_snapshot": account_snapshot_capability,
            },
            "source": source,
        }

    def get_gateway_account_snapshot(self) -> dict[str, Any]:
        if bool(getattr(getattr(self, "client", None), "external_session_gateway", False)):
            raw = self._external_gateway_snapshot_response(
                refresh=False,
                include_holdings=True,
                include_open_orders=True,
                include_order_history=False,
            )
            snapshot = raw.get("snapshot") if isinstance(raw.get("snapshot"), dict) else {}
            holdings = raw.get("holdings")
            if holdings is None and isinstance(snapshot.get("holdings"), list):
                holdings = snapshot.get("holdings")
            open_orders = raw.get("open_orders")
            if open_orders is None and isinstance(snapshot.get("open_orders"), list):
                open_orders = snapshot.get("open_orders")
            stale = (
                bool(raw.get("stale"))
                or not bool(raw.get("connected", True))
                or (not bool(snapshot.get("financial_snapshot_ready")) and not _financial_snapshot_ready(snapshot))
            )
            sync_errors = []
            if raw.get("error"):
                sync_errors.append(str(raw.get("error")))
            if isinstance(raw.get("errors"), dict):
                sync_errors.extend(str(error) for error in raw["errors"].values() if error)
            return {
                "generated_at": raw.get("generated_at") or _now_iso(),
                "session_id": raw.get("session_id"),
                "snapshot": snapshot,
                "snapshot_at": snapshot.get("generated_at") or raw.get("generated_at"),
                "stale": stale,
                "sync_errors": sync_errors,
                "reason": raw.get("reason"),
                "requested_account_no": raw.get("requested_account_no"),
                "cached_account_no": raw.get("cached_account_no"),
                "holdings_available": isinstance(holdings, list),
                "open_orders_available": isinstance(open_orders, list),
                "holdings": list(holdings or []) if isinstance(holdings, list) else None,
                "open_orders": list(open_orders or []) if isinstance(open_orders, list) else None,
                "source": "external_session_gateway",
            }
        state = self.state_store.load()
        cached = self._cached_account_payload() or {}
        holdings_available = isinstance(cached.get("holdings"), list)
        open_orders_available = isinstance(cached.get("open_orders"), list)
        return {
            "generated_at": _now_iso(),
            "snapshot": cached,
            "snapshot_at": cached.get("generated_at") or state.get("last_account_sync_at"),
            "stale": not bool(cached.get("financial_snapshot_ready")),
            "sync_errors": [
                error
                for error in (
                    state.get("last_account_sync_error"),
                    state.get("last_live_sync_error"),
                    cached.get("last_error"),
                )
                if error
            ],
            "holdings_available": holdings_available,
            "open_orders_available": open_orders_available,
                "holdings": list(cached.get("holdings") or []) if holdings_available else None,
                "open_orders": list(cached.get("open_orders") or []) if open_orders_available else None,
            }

    def get_gateway_order_history(self, *, order_date: str | None = None) -> dict[str, Any]:
        normalized_order_date = str(order_date or "").strip() or _now_kst().strftime("%Y%m%d")
        if bool(getattr(getattr(self, "client", None), "external_session_gateway", False)):
            raw = self._external_gateway_snapshot_response(
                refresh=False,
                include_holdings=False,
                include_open_orders=False,
                include_order_history=True,
                order_date=normalized_order_date,
            )
            order_history = raw.get("order_history")
            sync_errors = []
            if raw.get("error"):
                sync_errors.append(str(raw.get("error")))
            if isinstance(raw.get("errors"), dict):
                sync_errors.extend(str(error) for error in raw["errors"].values() if error)
            return _mask_order_account_numbers({
                "generated_at": raw.get("generated_at") or _now_iso(),
                "session_id": raw.get("session_id"),
                "resolved_account_no": raw.get("resolved_account_no"),
                "order_date": normalized_order_date,
                "stale": bool(raw.get("stale")) or not bool(raw.get("connected", True)) or bool(sync_errors),
                "sync_errors": sync_errors,
                "reason": raw.get("reason"),
                "requested_order_date": raw.get("requested_order_date"),
                "cached_order_history_date": raw.get("cached_order_history_date"),
                "order_history_available": isinstance(order_history, list),
                "order_history_count": len(order_history or []) if isinstance(order_history, list) else 0,
                "order_history": list(order_history or []) if isinstance(order_history, list) else None,
                "source": "external_session_gateway",
            })
        bundle = self._load_live_account_bundle(
            include_snapshot=False,
            include_holdings=False,
            include_open_orders=False,
            include_order_history=True,
            order_date=normalized_order_date,
        )
        order_history = bundle.get("order_history")
        sync_errors = []
        if bundle.get("error"):
            sync_errors.append(str(bundle.get("error")))
        if isinstance(bundle.get("errors"), dict):
            sync_errors.extend(str(error) for error in bundle["errors"].values() if error)
        return _mask_order_account_numbers({
            "generated_at": bundle.get("generated_at") or _now_iso(),
            "resolved_account_no": bundle.get("resolved_account_no"),
            "order_date": normalized_order_date,
            "stale": bool(sync_errors),
            "sync_errors": sync_errors,
            "order_history_available": isinstance(order_history, list),
            "order_history_count": len(order_history or []) if isinstance(order_history, list) else 0,
            "order_history": list(order_history or []) if isinstance(order_history, list) else None,
            "source": str(bundle.get("source") or "primary_session"),
        })

    def get_gateway_chejan_events(self, *, limit: int = 200) -> dict[str, Any]:
        safe_limit = max(1, int(limit or 200))
        source = (
            "external_session_gateway"
            if bool(getattr(getattr(self, "client", None), "external_session_gateway", False))
            else "primary_session"
        )
        if not hasattr(self.client, "drain_chejan_events"):
            return {
                "generated_at": _now_iso(),
                "stale": True,
                "sync_errors": ["chejan_events_unavailable"],
                "events_available": False,
                "events_count": 0,
                "events": None,
                "source": source,
            }
        try:
            events = list(self.client.drain_chejan_events(limit=safe_limit) or [])
        except Exception as exc:
            return {
                "generated_at": _now_iso(),
                "stale": True,
                "sync_errors": [str(exc)],
                "events_available": False,
                "events_count": 0,
                "events": None,
                "source": source,
            }
        return _mask_order_account_numbers({
            "generated_at": _now_iso(),
            "stale": False,
            "sync_errors": [],
            "events_available": True,
            "events_count": len(events),
            "events": events,
            "source": source,
        })

    def _external_gateway_refresh_snapshot_payload(self, auth_payload: dict[str, Any]) -> dict[str, Any]:
        snapshot = dict(auth_payload) if isinstance(auth_payload, dict) else {}
        holdings = snapshot.get("holdings")
        open_orders = snapshot.get("open_orders")
        sync_errors: list[str] = []
        last_error = str(snapshot.get("last_error") or "").strip()
        if last_error:
            sync_errors.append(last_error)
        if isinstance(snapshot.get("sync_errors"), list):
            for error in snapshot["sync_errors"]:
                text = str(error or "").strip()
                if text and text not in sync_errors:
                    sync_errors.append(text)
        snapshot_at = snapshot.get("generated_at") or _now_iso()
        return {
            "generated_at": snapshot.get("generated_at") or _now_iso(),
            "session_id": snapshot.get("session_id"),
            "snapshot": snapshot,
            "snapshot_at": snapshot_at,
            "stale": not bool(snapshot.get("financial_snapshot_ready")) and not _financial_snapshot_ready(snapshot),
            "sync_errors": sync_errors,
            "holdings_available": isinstance(holdings, list),
            "open_orders_available": isinstance(open_orders, list),
            "holdings": list(holdings or []) if isinstance(holdings, list) else None,
            "open_orders": list(open_orders or []) if isinstance(open_orders, list) else None,
            "source": "external_session_gateway",
        }

    def refresh_gateway_account_snapshot(self) -> dict[str, Any]:
        if bool(getattr(getattr(self, "client", None), "external_session_gateway", False)):
            auth_payload = self._external_gateway_account_auth_payload(refresh=True)
            snapshot = self._external_gateway_refresh_snapshot_payload(auth_payload)
            snapshot["refresh_result"] = auth_payload
            if (
                str(auth_payload.get("auth_status") or "") == "ready"
                and bool(auth_payload.get("financial_snapshot_ready"))
            ):
                snapshot["live_sync_result"] = self._maybe_sync_positions_from_live_account(force=True)
            return snapshot
        refreshed = self.refresh_account_overview()
        snapshot = self.get_gateway_account_snapshot()
        snapshot["refresh_result"] = refreshed
        return snapshot

    def get_gateway_quotes(
        self,
        *,
        codes: list[str],
        mode: str = "cache",
        require_live: bool = False,
    ) -> dict[str, Any]:
        normalized_codes = [str(code or "").strip().upper()[-6:] for code in codes if str(code or "").strip()]
        if bool(getattr(getattr(self, "client", None), "external_session_gateway", False)) and hasattr(self.client, "request"):
            payload = dict(
                self.client.request(
                    {
                        "action": "quotes",
                        "codes": normalized_codes,
                        "mode": mode,
                        "require_live": require_live,
                    }
                )
                or {}
            )
            payload.setdefault("generated_at", _now_iso())
            payload.setdefault("quotes", [])
            payload.setdefault("errors", [])
            payload.setdefault("source", "external_session_gateway")
            return payload
        live_requested = str(mode or "cache").strip().lower() == "live" or bool(require_live)
        connected = False
        if live_requested:
            with contextlib.suppress(Exception):
                connected = bool(self.client.is_connected())
        quotes: list[dict[str, Any]] = []
        errors: list[str] = []
        for code in normalized_codes:
            if live_requested and connected:
                try:
                    price = self.client.get_current_price(code)
                    quotes.append({"code": code, "price": price, "source": "live", "at": _now_iso(), "error": None})
                except Exception as exc:
                    errors.append(f"{code}: {exc}")
                    quotes.append({"code": code, "price": None, "source": "live_error", "at": _now_iso(), "error": str(exc)})
                continue
            reason = "live_quote_required" if live_requested else "cache_quote_unavailable"
            if live_requested and not connected:
                errors.append(f"{code}: live quote requested but Kiwoom session is disconnected")
            quotes.append({"code": code, "price": None, "source": "none", "at": _now_iso(), "error": reason})
        return {
            "generated_at": _now_iso(),
            "quotes": quotes,
            "feed_status": "LIVE" if live_requested and connected else "DISCONNECTED" if live_requested else "CACHE_UNAVAILABLE",
            "errors": errors,
        }

    def preview_gateway_order(
        self,
        *,
        side: str,
        code: str,
        qty: int,
        price_type: str = "limit",
        limit_price: float | None = None,
        idempotency_key: str = "",
        strategy_ref: str = "",
        account_no: str = "",
        gateway_session_id: str = "",
    ) -> dict[str, Any]:
        if bool(getattr(getattr(self, "client", None), "external_session_gateway", False)) and hasattr(self.client, "request"):
            payload = dict(
                self.client.request(
                    {
                        "action": "order_preview",
                        "account_no": account_no,
                        "gateway_session_id": gateway_session_id,
                        "side": side,
                        "code": code,
                        "qty": qty,
                        "price_type": price_type,
                        "limit_price": limit_price,
                        "idempotency_key": idempotency_key,
                        "strategy_ref": strategy_ref,
                    }
                )
                or {}
            )
            payload.setdefault("generated_at", _now_iso())
            payload.setdefault("submitted", False)
            payload.setdefault("source", "external_session_gateway")
            return _mask_order_account_numbers(payload)
        normalized_side = str(side or "").strip().upper()
        normalized_code = str(code or "").strip().upper()
        if normalized_code.startswith("A") and len(normalized_code) >= 7:
            normalized_code = normalized_code[1:]
        normalized_code = normalized_code[-6:] if len(normalized_code) >= 6 else normalized_code
        blockers: list[str] = []
        if normalized_side not in {"BUY", "SELL"}:
            blockers.append("side must be BUY or SELL")
        if not normalized_code:
            blockers.append("code is required")
        if int(qty or 0) <= 0:
            blockers.append("qty must be positive")
        if not str(idempotency_key or "").strip():
            blockers.append("idempotency_key is required before live gateway submit")
        if str(price_type or "limit").lower() == "limit" and (limit_price is None or float(limit_price or 0) <= 0):
            blockers.append("positive limit_price is required for limit preview")
        if normalized_side in {"BUY", "SELL"} and normalized_code and self.order_store.has_working_order(
            code=normalized_code,
            action=normalized_side,
        ):
            blockers.append("working order already exists for this symbol and side")
        return {
            "generated_at": _now_iso(),
            "accepted": not blockers,
            "status": "PREVIEW_OK" if not blockers else "PREVIEW_BLOCKED",
            "side": normalized_side,
            "code": normalized_code,
            "qty": int(qty or 0),
            "price_type": str(price_type or "limit"),
            "limit_price": limit_price,
            "strategy_ref": strategy_ref,
            "idempotency_key": idempotency_key,
            "account_no": _mask_account_number(account_no),
            "gateway_session_id": str(gateway_session_id or "").strip(),
            "blockers": blockers,
            "submitted": False,
        }

    def current_strategy_capital_policy(
        self,
        *,
        force_account_refresh: bool = False,
    ) -> dict[str, Any]:
        try:
            account_payload = (
                self._refresh_account_for_loop(force=True)
                if force_account_refresh
                else self._cached_account_payload()
            )
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            account_payload = None
        broker_cash = (
            self._available_cash_from_account(account_payload)
            if isinstance(account_payload, dict)
            else 0.0
        )
        try:
            positions: Any = self.position_service.list_positions()
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            positions = None
        try:
            pending_orders: Any = self.order_store.list_pending(1000)
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            pending_orders = None
        merged_positions, merged_pending_orders, merge_errors = (
            _merge_strategy_capital_snapshots(
                account_payload=account_payload,
                local_positions=positions,
                local_pending_orders=pending_orders,
            )
        )
        trace = _strategy_capital_policy_trace(
            mode="real",
            positions=merged_positions,
            pending_orders=merged_pending_orders,
            broker_orderable_cash_krw=broker_cash,
        )
        if merge_errors:
            trace["ready"] = False
            trace["new_buys_allowed"] = False
            trace["block_reason"] = "strategy_capital_policy_invalid"
            trace["executable_cash_krw"] = 0.0
            trace["errors"] = list(
                dict.fromkeys([*list(trace.get("errors") or []), *merge_errors])
            )
        reservation_error = str(
            getattr(self, "_gateway_buy_reservation_error", None) or ""
        ).strip()
        if reservation_error:
            trace["ready"] = False
            trace["new_buys_allowed"] = False
            trace["block_reason"] = "strategy_capital_policy_invalid"
            trace["executable_cash_krw"] = 0.0
            trace["errors"] = list(
                dict.fromkeys(
                    [*list(trace.get("errors") or []), reservation_error]
                )
            )
        trace["capital_snapshot_sources"] = {
            "broker_holdings": len(_account_snapshot_list(account_payload, "holdings") or []),
            "broker_open_orders": len(_account_snapshot_list(account_payload, "open_orders") or []),
            "local_positions": len(positions) if isinstance(positions, list) else None,
            "local_pending_orders": len(pending_orders) if isinstance(pending_orders, list) else None,
        }
        return trace

    def _persist_gateway_buy_reservation(
        self,
        *,
        payload: dict[str, Any],
        account_no: str,
        code: str,
        qty: int,
        limit_price: float,
        idempotency_key: str,
        strategy_ref: str,
    ) -> dict[str, Any]:
        result = dict(payload)
        status = str(result.get("status") or "").strip().upper()
        acknowledged = bool(result.get("accepted") or result.get("submitted")) or status in {
            "ACCEPTED",
            "SUBMITTED",
            "SUBMITTING",
            "RECONCILIATION_REQUIRED",
        }
        if not acknowledged:
            return result
        normalized_code = _normalize_symbol_code(code)
        exact_account = str(account_no or "").strip()
        identity_errors = broker_payload_identity_conflicts(
            result,
            expected_account_no=exact_account,
            expected_order_qty=qty,
        )
        try:
            order_no = broker_payload_order_no(result)
            if not order_no:
                identity_errors.append("broker response has no exact order number")
            exact_identity = exact_live_order_identity(
                account_no=exact_account,
                order_qty=qty,
                order_no=order_no,
            )
        except ValueError as exc:
            exact_identity = {}
            identity_errors.append(str(exc))
        sticky_error = str(
            getattr(self, "_gateway_buy_reservation_error", None) or ""
        ).strip()
        if sticky_error:
            identity_errors.append(sticky_error)

        existing_rows: list[dict[str, Any]] = []
        try:
            existing_rows = list(self.order_store.list_recent(1000) or [])
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            try:
                existing_rows = list(self.order_store.list_pending(1000) or [])
            except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
                existing_rows = []
        for existing in existing_rows:
            if not isinstance(existing, dict):
                continue
            metadata = existing.get("metadata") if isinstance(existing.get("metadata"), dict) else {}
            existing_key = str(
                existing.get("idempotency_key") or metadata.get("idempotency_key") or ""
            ).strip()
            if existing_key != idempotency_key:
                continue
            local_identity_errors: list[str] = []
            if str(existing.get("account_no") or "").strip() != exact_account:
                local_identity_errors.append("local replay account conflicts with submitted BUY")
            if _normalize_symbol_code(existing.get("code")) != normalized_code:
                local_identity_errors.append("local replay symbol conflicts with submitted BUY")
            if str(existing.get("action") or "").strip().upper() != "BUY":
                local_identity_errors.append("local replay side conflicts with submitted BUY")
            try:
                existing_qty = int(existing.get("order_qty") or existing.get("qty") or 0)
            except (TypeError, ValueError):
                existing_qty = 0
            if existing_qty != qty:
                local_identity_errors.append("local replay quantity conflicts with submitted BUY")
            try:
                existing_price = float(
                    existing.get("submitted_price") or existing.get("price") or 0.0
                )
            except (TypeError, ValueError):
                existing_price = 0.0
            if existing_price != float(limit_price):
                local_identity_errors.append("local replay price conflicts with submitted BUY")
            existing_order_no = str(existing.get("order_no") or "").strip()
            order_numbers_match = bool(
                existing_order_no.isdigit()
                and order_no.isdigit()
                and int(existing_order_no) > 0
                and int(existing_order_no) == int(order_no)
            )
            if not order_numbers_match:
                local_identity_errors.append(
                    "local replay order number conflicts with broker response"
                )
            replay_errors = list(
                dict.fromkeys([*identity_errors, *local_identity_errors])
            )
            if not replay_errors:
                if result.get("entry_context"):
                    self.order_store.attach_entry_context(idempotency_key, result["entry_context"])
                result["local_reservation_persisted"] = True
                return result
            conflict = "; ".join(replay_errors)
            self._gateway_buy_reservation_error = conflict
            result["accepted"] = False
            result["status"] = "RECONCILIATION_REQUIRED"
            result["reason"] = conflict
            result["broker_identity_conflicts"] = [conflict]
            return result

        if identity_errors:
            self._gateway_buy_reservation_error = "; ".join(
                dict.fromkeys(identity_errors)
            )
            result["accepted"] = False
            result["status"] = "RECONCILIATION_REQUIRED"
            result["reason"] = "; ".join(dict.fromkeys(identity_errors))
            result["broker_identity_conflicts"] = list(dict.fromkeys(identity_errors))
        if not exact_identity:
            self._gateway_buy_reservation_error = (
                "submitted gateway BUY could not be reserved with exact broker identity"
            )
            return result
        reservation = {
            **dict(result.get("entry_context") or {}),
            "action": "BUY",
            "code": normalized_code,
            "name": normalized_code,
            "qty": qty,
            "order_qty": qty,
            "filled_qty": 0,
            "remaining_qty": qty,
            "submitted_price": float(limit_price),
            "price": float(limit_price),
            "status": str(result.get("status") or "SUBMITTED").strip().upper(),
            "normalized_status": str(result.get("status") or "SUBMITTED").strip().upper(),
            "broker_mode": "real",
            "fill_pending": True,
            "order_id": str(
                result.get("order_no")
                or result.get("ord_no")
                or result.get("request_id")
                or ""
            ),
            **exact_identity,
            "reason": "gateway_buy_submit_reservation",
            "strategy_ref": str(strategy_ref or "").strip(),
            "strategy_scope": (
                "longterm"
                if str(strategy_ref or "").strip().lower().startswith("longterm:")
                else "shortterm"
            ),
            "idempotency_key": idempotency_key,
            "metadata": {
                "idempotency_key": idempotency_key,
                "gateway_payload": dict(result),
                "local_reservation_only": True,
            },
        }
        try:
            self.order_store.add(reservation)
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError) as exc:
            self._gateway_buy_reservation_error = (
                f"submitted gateway BUY local reservation failed: {exc}"
            )
            result["accepted"] = False
            result["status"] = "RECONCILIATION_REQUIRED"
            result["reason"] = self._gateway_buy_reservation_error
            return result
        if not identity_errors:
            self._gateway_buy_reservation_error = None
        result["local_reservation_persisted"] = True
        return result

    def submit_gateway_order(
        self,
        *,
        side: str = "",
        code: str = "",
        qty: int = 0,
        price_type: str = "limit",
        limit_price: float | None = None,
        idempotency_key: str = "",
        strategy_ref: str = "",
        confirm_live: bool = False,
        account_no: str | None = None,
        gateway_session_id: str | None = None,
        entry_context: dict[str, Any] | None = None,
        **_: Any,
    ) -> dict[str, Any]:
        normalized_boundary_side = str(side or "").strip().upper()
        if normalized_boundary_side == "BUY" and not bool(_.get("_capital_gate_locked")):
            submit_lock = getattr(self, "_gateway_buy_submit_lock", None)
            if submit_lock is None:
                submit_lock = threading.Lock()
                self._gateway_buy_submit_lock = submit_lock
            with submit_lock:
                return self.submit_gateway_order(
                    side=side,
                    code=code,
                    qty=qty,
                    price_type=price_type,
                    limit_price=limit_price,
                    idempotency_key=idempotency_key,
                    strategy_ref=strategy_ref,
                    confirm_live=confirm_live,
                    account_no=account_no,
                    gateway_session_id=gateway_session_id,
                    entry_context=entry_context,
                    _capital_gate_locked=True,
                )
        if normalized_boundary_side == "BUY":
            if entry_context:
                from domains.execution.entry_evidence import EntryEvidenceStore, evidence_path
                try:
                    order_path = Path(self.order_store.path)
                    if not EntryEvidenceStore(evidence_path(order_path.parent.parent,
                            cache_root=order_path.parent)).verify_intent(entry_context, idempotency_key, code=str(code).strip().upper()):
                        raise ValueError("entry intent binding missing")
                except Exception as exc:
                    return {"accepted": False, "submitted": False, "status": "BLOCKED",
                            "reason": "entry_evidence_persistence_failed", "error": type(exc).__name__}
            strategy_capital_policy = self.current_strategy_capital_policy(
                force_account_refresh=True,
            )
            requested_price = float(limit_price or 0.0)
            requested_qty = max(0, int(qty or 0))
            requested_notional = requested_price * requested_qty
            capital_blockers: list[str] = []
            if not bool(strategy_capital_policy.get("new_buys_allowed")):
                capital_blockers.append(
                    str(
                        strategy_capital_policy.get("block_reason")
                        or "strategy_capital_policy_invalid"
                    )
                )
            if requested_price <= 0.0 or requested_qty <= 0:
                capital_blockers.append("exact BUY notional is required at submit boundary")
            elif requested_notional > float(
                strategy_capital_policy.get("executable_cash_krw") or 0.0
            ) + 1.0:
                capital_blockers.append("strategy_or_broker_executable_cash_exceeded")
            if capital_blockers:
                return {
                    "generated_at": _now_iso(),
                    "accepted": False,
                    "submitted": False,
                    "status": "PREVIEW_BLOCKED",
                    "side": "BUY",
                    "code": str(code or "").strip().upper(),
                    "qty": requested_qty,
                    "price_type": str(price_type or "limit"),
                    "limit_price": limit_price,
                    "strategy_ref": str(strategy_ref or "").strip(),
                    "idempotency_key": str(idempotency_key or "").strip(),
                    "blockers": list(dict.fromkeys(capital_blockers)),
                    "strategy_capital_policy": strategy_capital_policy,
                    "source": "fixed_strategy_capital_submit_gate",
                }
        if bool(getattr(getattr(self, "client", None), "kiwoom_rest_execution_adapter", False)):
            normalized_side = str(side or "").strip().upper()
            normalized_code = str(code or "").strip().upper()
            if normalized_code.startswith("A") and len(normalized_code) >= 7:
                normalized_code = normalized_code[1:]
            normalized_code = normalized_code[-6:] if len(normalized_code) >= 6 else normalized_code
            normalized_qty = int(qty or 0)
            normalized_price_type = str(price_type or "").strip().lower()
            normalized_idempotency_key = str(idempotency_key or "").strip()
            blockers: list[str] = []
            if normalized_side != "SELL":
                blockers.append("REST operator order submission permits full-position SELL only")
            if not re.fullmatch(r"\d{6}", normalized_code):
                blockers.append("a six-digit code is required")
            if normalized_qty <= 0:
                blockers.append("qty must be positive")
            if normalized_price_type != "market" or limit_price not in {None, 0, 0.0}:
                blockers.append("REST operator liquidation requires a zero-price market SELL")
            if str(strategy_ref or "").strip() != "operator-liquidation":
                blockers.append("strategy_ref must be operator-liquidation")
            if not bool(confirm_live):
                blockers.append("confirm_live=true is required")
            if (
                not normalized_idempotency_key.startswith("operator-")
                or not normalized_idempotency_key.endswith(f"-sell-{normalized_code}")
            ):
                blockers.append("a code-bound operator SELL idempotency_key is required")
            if str(account_no or "").strip() or str(gateway_session_id or "").strip():
                blockers.append("REST operator liquidation forbids caller-provided account/session identifiers")
            if not blockers:
                try:
                    sync_result = self._maybe_sync_positions_from_live_account(force=True)
                except Exception as exc:
                    sync_result = {"ok": False, "error": str(exc)}
                if not bool((sync_result or {}).get("ok")):
                    blockers.append("fresh live holdings sync is required")
            if not blockers and self.order_store.has_working_order(
                code=normalized_code,
                action="SELL",
            ):
                blockers.append("working sell order already exists for this symbol")

            position: dict[str, Any] | None = None
            if not blockers:
                for raw_position in self.position_service.list_positions():
                    if not isinstance(raw_position, dict):
                        continue
                    position_code = str(raw_position.get("code") or "").strip().upper()
                    if position_code.startswith("A") and len(position_code) >= 7:
                        position_code = position_code[1:]
                    if position_code[-6:] == normalized_code:
                        position = dict(raw_position)
                        break
                if position is None:
                    blockers.append("live holding was not found")
                else:
                    holding_qty = int(position.get("qty") or 0)
                    sellable_qty = int(position.get("sellable_qty") or 0)
                    if normalized_qty != holding_qty or normalized_qty != sellable_qty:
                        blockers.append("operator liquidation must match the exact full sellable position quantity")
            if blockers:
                return {
                    "generated_at": _now_iso(),
                    "accepted": False,
                    "submitted": False,
                    "status": "PREVIEW_BLOCKED",
                    "side": normalized_side,
                    "code": normalized_code,
                    "qty": normalized_qty,
                    "price_type": normalized_price_type,
                    "strategy_ref": str(strategy_ref or "").strip(),
                    "idempotency_key": normalized_idempotency_key,
                    "blockers": blockers,
                    "source": "kiwoom_rest_operator_liquidation",
                }

            order = self.broker_client.place_sell(
                code=normalized_code,
                qty=normalized_qty,
                price=0.0,
                hoga="03",
                idempotency_key=normalized_idempotency_key,
            )
            status = str(order.status or "").strip().upper() or (
                "SUBMITTED" if order.ok else "REJECTED"
            )
            submitted = bool(order.fill_pending or (order.ok and status == "SUBMITTED"))
            if order.ok or order.fill_pending:
                order_metadata = dict(order.metadata or {})
                exact_identity: dict[str, Any] = {}
                try:
                    exact_identity = exact_live_order_identity(
                        account_no=order_metadata.get("account_no"),
                        order_qty=normalized_qty,
                        order_no=broker_payload_order_no(
                            order_metadata,
                            fallback=order.order_id,
                        ),
                    )
                except ValueError:
                    status = "RECONCILIATION_REQUIRED"
                self.order_store.add(
                    {
                        "action": "SELL",
                        "code": normalized_code,
                        "name": str((position or {}).get("name") or normalized_code),
                        "price": 0.0,
                        "qty": normalized_qty,
                        "order_qty": normalized_qty,
                        "filled_qty": int(order.filled_qty or 0),
                        "remaining_qty": normalized_qty,
                        "reason": "operator_liquidation",
                        "status": status,
                        "broker_mode": "real",
                        "order_id": str(order.order_id or ""),
                        **exact_identity,
                        "fill_pending": bool(order.fill_pending),
                        "submitted_price": 0.0,
                        "broker_response_code": order.broker_response_code,
                        "metadata": order_metadata,
                        "strategy_ref": "operator-liquidation",
                        "idempotency_key": normalized_idempotency_key,
                    }
                )
            reason = str(order.reason or "").strip()
            return {
                "generated_at": _now_iso(),
                "accepted": bool(order.ok),
                "submitted": submitted,
                "status": status,
                "side": "SELL",
                "code": normalized_code,
                "qty": normalized_qty,
                "price_type": "market",
                "strategy_ref": "operator-liquidation",
                "idempotency_key": normalized_idempotency_key,
                "order_no": str(order.order_id or ""),
                "reason": reason or None,
                "blockers": [] if order.ok or submitted else [reason or "broker sell submission was rejected"],
                "source": "kiwoom_rest_operator_liquidation",
            }
        if bool(getattr(getattr(self, "client", None), "external_session_gateway", False)) and hasattr(self.client, "request"):
            exact_boundary_account = str(account_no or "").strip()
            if normalized_boundary_side == "BUY" and not exact_boundary_account:
                try:
                    exact_boundary_account = str(
                        self._resolve_runtime_account_no() or ""
                    ).strip()
                except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
                    exact_boundary_account = ""
                if not exact_boundary_account:
                    return {
                        "generated_at": _now_iso(),
                        "accepted": False,
                        "submitted": False,
                        "status": "PREVIEW_BLOCKED",
                        "side": "BUY",
                        "code": _normalize_symbol_code(code),
                        "qty": int(qty or 0),
                        "blockers": ["exact BUY account identity is required at submit boundary"],
                        "source": "fixed_strategy_capital_submit_gate",
                    }
            payload = dict(
                self.client.request(
                    {
                        "action": "order_submit",
                        "account_no": exact_boundary_account or account_no or "",
                        "gateway_session_id": gateway_session_id or "",
                        "side": side,
                        "code": code,
                        "qty": qty,
                        "price_type": price_type,
                        "limit_price": limit_price,
                        "idempotency_key": idempotency_key,
                        "strategy_ref": strategy_ref,
                        "confirm_live": bool(confirm_live),
                        "entry_context": dict(entry_context or {}),
                    }
                )
                or {}
            )
            payload.setdefault("generated_at", _now_iso())
            payload.setdefault("accepted", False)
            payload.setdefault("submitted", False)
            payload.setdefault("source", "external_session_gateway")
            payload["entry_context"] = dict(entry_context or {})
            if normalized_boundary_side == "BUY":
                payload = self._persist_gateway_buy_reservation(
                    payload=payload,
                    account_no=exact_boundary_account,
                    code=code,
                    qty=int(qty or 0),
                    limit_price=float(limit_price or 0.0),
                    idempotency_key=str(idempotency_key or "").strip(),
                    strategy_ref=str(strategy_ref or "").strip(),
                )
            return payload
        return {
            "generated_at": _now_iso(),
            "accepted": False,
            "status": "NOT_IMPLEMENTED",
            "reason": "Gateway live order submit is blocked until Phase 5 idempotency and reconciliation tests pass.",
            "submitted": False,
        }

    def configure_gateway_live_orders(
        self,
        *,
        enable_live_orders: bool,
        max_order_qty: int,
        max_order_value: float,
        confirm_live_orders: bool = False,
    ) -> dict[str, Any]:
        if bool(getattr(getattr(self, "client", None), "external_session_gateway", False)) and hasattr(self.client, "request"):
            payload = dict(
                self.client.request(
                    {
                        "action": "configure_live_orders",
                        "enable_live_orders": bool(enable_live_orders),
                        "max_order_qty": int(max_order_qty or 0),
                        "max_order_value": float(max_order_value or 0.0),
                        "confirm_live_orders": bool(confirm_live_orders),
                    }
                )
                or {}
            )
            payload.setdefault("generated_at", _now_iso())
            payload.setdefault("source", "external_session_gateway")
            return payload
        return {
            "generated_at": _now_iso(),
            "ok": False,
            "status": "EXTERNAL_GATEWAY_REQUIRED",
            "reason": "Gateway live order arming requires the external Kiwoom Gateway runtime.",
            "source": "in_process",
        }

    def get_strategy_health(self) -> dict[str, Any]:
        state = self.state_store.load()
        engine_state = str(state.get("engine_state") or "STOPPED").upper()
        mode = self._normalize_autotrade_mode(state.get("mode", "paper"))
        cycle_stall_context = _autotrade_cycle_stall_context(state)
        buy_window_open, buy_gate_reason = self._buy_window_status()
        candidate_snapshot = state.get("candidate_snapshot") if isinstance(state.get("candidate_snapshot"), dict) else {}
        runtime = runtime_metadata(state)
        reload_blockers = []
        if mode == "real" and engine_state in _ACTIVE_ENGINE_STATES:
            reload_blockers.append("real autotrade engine is active")
        current_live_watch_set = state.get("live_watch_set") if isinstance(state.get("live_watch_set"), dict) else {}
        legacy_live_watch_set = (
            state.get("last_live_watch_set") if isinstance(state.get("last_live_watch_set"), dict) else {}
        )
        return {
            "generated_at": _now_iso(),
            "engine_state": engine_state,
            "mode": mode,
            **runtime,
            "reload_allowed": not reload_blockers,
            "reload_blockers": reload_blockers,
            "is_engine_active": engine_state in _ACTIVE_ENGINE_STATES,
            "new_buys_paused": state.get("new_buys_paused") is True,
            "new_buys_paused_reason": state.get("new_buys_paused_reason"),
            "last_cycle_status": state.get("last_cycle_status"),
            "last_cycle_error": state.get("last_cycle_error"),
            "last_cycle_at": state.get("last_cycle_at"),
            "cycle_started_at": state.get("cycle_started_at"),
            "cycle_stalled": bool(cycle_stall_context.get("stalled")),
            "cycle_stalled_reason": cycle_stall_context.get("reason"),
            "cycle_stalled_for_seconds": cycle_stall_context.get("stalled_for_seconds"),
            "cycle_stall_threshold_seconds": cycle_stall_context.get("threshold_seconds"),
            "candidate_snapshot": candidate_snapshot,
            "buy_window_open": buy_window_open,
            "buy_gate_reason": buy_gate_reason,
            "context_brake_enabled": bool(state.get("context_brake_enabled", True)),
            "context_feed_status": current_live_watch_set.get("feed_status") or legacy_live_watch_set.get("feed_status"),
            "readiness": {
                "source": "strategy_state_only",
                "live_ready_not_evaluated": True,
            },
            "controls": {
                "start": {"requires_autotrade_readiness": True},
                "stop": {"available": engine_state != "STOPPED"},
            },
        }

    def reload_strategy_runtime(self, *, confirm_reload: bool = False, source: str = "operator") -> dict[str, Any]:
        state = self.state_store.load()
        engine_state = str(state.get("engine_state") or "STOPPED").upper()
        mode = self._normalize_autotrade_mode(state.get("mode", "paper"))
        if mode == "real" and engine_state in _ACTIVE_ENGINE_STATES:
            raise RuntimeError("Strategy runtime reload is blocked while the real autotrade engine is active.")
        if not bool(confirm_reload):
            raise PermissionError("confirm_reload=true is required to reload strategy runtime metadata.")
        generation = next_runtime_generation(int(state.get("runtime_generation") or 1))
        updated = self._save_state_patch(
            runtime_generation=generation,
            last_strategy_reload_at=_now_iso(),
            last_strategy_reload_source=str(source or "operator"),
        )
        payload = runtime_metadata(updated)
        return {
            "generated_at": _now_iso(),
            "reloaded": True,
            "source": str(source or "operator"),
            **payload,
        }

    def get_strategy_config(self) -> dict[str, Any]:
        state = self.state_store.load()
        enabled = bool(state.get("context_brake_enabled", True))
        engine_active = str(state.get("engine_state") or "STOPPED").upper() in _ACTIVE_ENGINE_STATES
        real_mode = self._normalize_autotrade_mode(state.get("mode", "paper")) == "real"
        disable_blocked = bool(engine_active and real_mode)
        return {
            "generated_at": _now_iso(),
            "context_brake": {
                "enabled": enabled,
                "supported": True,
                "updated_at": state.get("context_brake_updated_at"),
                "updated_by": state.get("context_brake_updated_by"),
                "disable_blocked": disable_blocked,
                "reason": "CTX brake cannot be disabled while the real autotrade engine is active."
                if disable_blocked
                else None,
            },
        }

    def get_account_overview(self) -> dict[str, Any]:
        self._load_account_credentials()
        self._consume_account_refresh_result()
        auth_payload = self.get_account_auth_status()
        cached = self._cached_account_payload()
        return self._merge_current_auth_with_snapshot(auth_payload, cached)

    def refresh_account_overview(self) -> dict[str, Any]:
        self._load_account_credentials()
        self._invalidate_account_auth_cache()
        if self._uses_external_session_gateway():
            payload = self._external_gateway_account_auth_payload(refresh=True)
            payload["refresh_requested"] = True
            payload["refresh_in_progress"] = False
            return payload
        completed_payload = self._consume_account_refresh_result()
        if completed_payload is not None:
            return completed_payload
        auth_payload = self.get_account_auth_status()
        if str(auth_payload.get("auth_status") or "") == "disconnected":
            return self._merge_current_auth_with_snapshot(auth_payload, self._cached_account_payload())
        if self._is_simulation_account_payload(auth_payload):
            payload = dict(auth_payload)
            payload["next_step"] = _SIMULATION_SERVER_MESSAGE
            return payload
        if (
            bool(auth_payload.get("connected"))
            and int(auth_payload.get("accounts_total") or 0) > 1
            and not str(auth_payload.get("resolved_account_no") or "").strip()
            and not str(auth_payload.get("account_hint") or "").strip()
        ):
            return self._build_account_refresh_error_payload(
                last_error="Multiple Kiwoom accounts were found. Choose the live account before refreshing account balances."
            )
        with self._account_refresh_lock:
            worker = self._account_refresh_worker
            if worker is None or not worker.is_alive():
                self._account_refresh_result_payload = None
                self._account_refresh_started_at = _now_iso()
                worker = threading.Thread(
                    target=self._run_account_refresh_worker,
                    name="kiwoom-account-refresh",
                    daemon=True,
                )
                self._account_refresh_worker = worker
                worker.start()
        deadline = time.time() + _ACCOUNT_REFRESH_WAIT_TIMEOUT_SEC
        while time.time() < deadline:
            completed_payload = self._consume_account_refresh_result()
            if completed_payload is not None:
                return completed_payload
            time.sleep(0.05)
        completed_payload = self._consume_account_refresh_result()
        if completed_payload is not None:
            return completed_payload
        payload = self._merge_current_auth_with_snapshot(self.get_account_auth_status(), self._cached_account_payload())
        if self._account_refresh_started_at is not None:
            payload["refresh_in_progress"] = True
            payload["refresh_started_at"] = self._account_refresh_started_at
            payload["last_error"] = str(payload.get("last_error") or "") or "Account refresh is still running in the background."
        return payload

    def _run_account_refresh_worker(self) -> None:
        payload: dict[str, Any] | None = None
        try:
            bundle = self._load_live_account_bundle(
                include_snapshot=True,
                include_holdings=True,
                include_open_orders=True,
                include_order_history=True,
            )
            payload = self._build_payload_from_bundle(bundle, last_error=None)
        except Exception as exc:
            payload = self._build_account_refresh_error_payload(last_error=str(exc))
        with self._account_refresh_lock:
            self._account_refresh_result_payload = payload

    def _consume_account_refresh_result(self) -> dict[str, Any] | None:
        with self._account_refresh_lock:
            worker = self._account_refresh_worker
            if worker is None:
                return None
            if worker.is_alive():
                return None
            payload = self._account_refresh_result_payload
            self._account_refresh_worker = None
            self._account_refresh_started_at = None
            self._account_refresh_result_payload = None
        if isinstance(payload, dict):
            self._invalidate_account_auth_cache()
        return dict(payload) if isinstance(payload, dict) else None

    def _auto_configure_account_window(self, *, account_hint: str, password: str) -> dict[str, Any] | None:
        normalized_password = str(password or "").strip()
        if len(normalized_password) != 4 or not normalized_password.isdigit():
            return None
        if not hasattr(self.client, "automate_account_password_window"):
            return None
        try:
            result = self.client.automate_account_password_window(
                password=normalized_password,
                account_hint=str(account_hint or "").strip(),
                enable_auto=True,
                timeout_sec=12.0,
            )
        except Exception as exc:
            return {"attempted": True, "success": False, "error": str(exc)}
        return dict(result) if isinstance(result, dict) else None

    def _needs_account_window(self, payload: dict[str, Any]) -> bool:
        if not self._account_password_required():
            return False
        return bool(payload.get("connected")) and str(payload.get("server_mode") or "") == "real" and (
            not bool(payload.get("password_configured"))
            or str(payload.get("auth_status") or "") in {"connected", "needs_password"}
            or (
                str(payload.get("auth_status") or "") == "error"
                and bool(payload.get("password_configured"))
                and not bool(payload.get("financial_snapshot_ready"))
            )
            or (
                int(payload.get("accounts_total") or 0) > 1
                and not str(payload.get("resolved_account_no") or "").strip()
            )
        )

    def _has_live_connected_account_context(self, payload: dict[str, Any] | None) -> bool:
        if not isinstance(payload, dict):
            return False
        auth_status = str(payload.get("auth_status") or "")
        return (
            bool(payload.get("connected"))
            and str(payload.get("server_mode") or "") == "real"
            and auth_status not in {"disconnected", "simulation"}
            and (not self._account_password_required() or bool(payload.get("password_configured")))
            and bool(str(payload.get("resolved_account_no") or "").strip())
        )

    def _restore_cached_position_strategy_context(
        self,
        candidate_snapshot: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        strategies = _candidate_strategy_by_code(candidate_snapshot)
        latest_buy_orders = _latest_engine_buy_orders_by_code(_strategy_context_order_rows(self.order_store))
        if not strategies and not latest_buy_orders:
            return {"ok": True, "updated": 0, "reason": "no_strategy_context"}

        updates: dict[str, dict[str, Any]] = {}
        for pos in self.position_service.list_positions():
            code = _normalize_symbol_code(pos.get("code"))
            if not code:
                continue
            if self._scoped_strategy_owner(pos.get("engine_id")):
                # Chart context is restored during exact-account holdings sync.
                # Startup's latest-symbol/candidate fallback is legacy-only.
                continue
            buy_order = latest_buy_orders.get(code, {})
            candidate_seed = strategies.get(code, {})
            strategy = {
                "group_key": _first_present(pos.get("group_key"), buy_order.get("group_key"), candidate_seed.get("group_key")),
                "stop_loss": _first_present(pos.get("stop_loss"), buy_order.get("stop_loss"), candidate_seed.get("stop_loss")),
                "target_1": _first_present(pos.get("target_1"), buy_order.get("target_1"), candidate_seed.get("target_1")),
                "target_2": _first_present(pos.get("target_2"), buy_order.get("target_2"), candidate_seed.get("target_2")),
                "partial_taken": _first_present(pos.get("partial_taken"), buy_order.get("partial_taken"), candidate_seed.get("partial_taken")),
                "strategy_scope": _first_present(pos.get("strategy_scope"), buy_order.get("strategy_scope"), candidate_seed.get("strategy_scope")),
                "engine_id": _first_present(pos.get("engine_id"), buy_order.get("engine_id"), candidate_seed.get("engine_id")),
                "scenario_id": _first_present(pos.get("scenario_id"), buy_order.get("scenario_id"), candidate_seed.get("scenario_id")),
                "target_weight_pct": _first_present(pos.get("target_weight_pct"), buy_order.get("target_weight_pct"), candidate_seed.get("target_weight_pct")),
            }
            if not str(strategy.get("strategy_scope") or "").strip():
                strategy["strategy_scope"] = _legacy_shortterm_scope_from_sources(
                    prev=pos,
                    buy_order=buy_order,
                    candidate_seed=candidate_seed,
                )
            has_trade_strategy = (
                bool(str(strategy.get("group_key") or "").strip())
                or strategy.get("stop_loss") is not None
                or strategy.get("target_1") is not None
                or strategy.get("target_2") is not None
            )
            missing_strategy = (
                not str(pos.get("group_key") or "").strip()
                or pos.get("stop_loss") is None
                or pos.get("target_1") is None
                or pos.get("target_2") is None
                or not str(pos.get("strategy_scope") or "").strip()
            )
            if missing_strategy and has_trade_strategy:
                updates[code] = strategy

        if not updates:
            return {"ok": True, "updated": 0, "reason": "already_complete"}
        updated = self.position_service.merge_strategy_contexts(updates)
        return {"ok": True, "updated": len(updated), "codes": sorted(updated)}

    def _openapi_login_automation_enabled(self) -> bool:
        return (
            _env_flag_enabled("KIWOOM_ENABLE_OPENAPI_LOGIN_AUTOMATION")
            and bool(os.getenv("KIWOM_API_USER_ID", "").strip())
            and bool(os.getenv("KIWOM_API_USER_PASSWORD", "").strip())
        )

    def _ensure_primary_client_login(self, *, timeout_sec: float = 90.0) -> dict[str, Any]:
        try:
            if self.client.is_connected():
                return {"attempted": False, "connected": True}
        except Exception:
            pass
        if self._primary_live_probe_deferred():
            return {
                "attempted": False,
                "connected": False,
                "deferred": True,
                "error": "Primary Kiwoom session is not initialized yet.",
            }
        if not self._interactive_login_required():
            try:
                if hasattr(self.client, "ensure_login"):
                    self.client.ensure_login()
                elif hasattr(self.client, "login"):
                    self.client.login(timeout_sec=timeout_sec)
                return {"attempted": True, "connected": bool(self.client.is_connected()), "interactive": False}
            except Exception as exc:
                return {"attempted": True, "connected": False, "interactive": False, "error": str(exc)}
        try:
            if not self._openapi_login_automation_enabled():
                with contextlib.suppress(Exception):
                    bundle_status = self._get_account_bundle_status()
                    if not bool(bundle_status.get("connected")):
                        return {
                            "attempted": False,
                            "connected": False,
                            "deferred": True,
                            "error": "No connected Kiwoom helper session is available for primary restore yet.",
                        }
            if hasattr(self.client, "login"):
                self.client.login(timeout_sec=timeout_sec)
            elif hasattr(self.client, "ensure_login"):
                self.client.ensure_login()
            return {"attempted": True, "connected": bool(self.client.is_connected())}
        except Exception as exc:
            return {"attempted": True, "connected": False, "error": str(exc)}

    def _ensure_primary_ready_payload(
        self,
        payload: dict[str, Any],
        *,
        timeout_sec: float = 90.0,
    ) -> dict[str, Any]:
        primary_login = self._ensure_primary_client_login(timeout_sec=timeout_sec)
        if not bool(primary_login.get("connected")):
            blocked = dict(payload)
            blocked["generated_at"] = _now_iso()
            blocked["primary_login"] = primary_login
            blocked["primary_connected"] = False
            blocked["primary_connection_required"] = True
            blocked["last_error"] = (
                str(primary_login.get("error") or "").strip()
                or "Primary Kiwoom session is not connected."
            )
            if _financial_snapshot_ready(blocked):
                blocked["financial_snapshot_ready"] = True
                blocked["auth_status"] = "ready"
                blocked["next_step"] = (
                    "Account/deposit inquiry is ready, but the primary Kiwoom "
                    "session must reconnect before live autotrade."
                )
            else:
                blocked["connected"] = False
                blocked["auth_status"] = "disconnected"
                blocked["financial_snapshot_ready"] = False
            return blocked

        primary_payload = self._build_account_overview_payload(
            allow_live_probe=True,
            persist=False,
        )
        snapshot_payload = payload
        if not _financial_snapshot_ready(snapshot_payload):
            cached_payload = self._cached_account_payload()
            if isinstance(cached_payload, dict) and _financial_snapshot_ready(cached_payload):
                snapshot_payload = cached_payload
        merged = self._merge_current_auth_with_snapshot(primary_payload, snapshot_payload)
        merged["primary_login"] = primary_login
        merged["primary_connected"] = True
        merged["primary_connection_required"] = False
        self._normalize_ready_account_next_step(merged)
        return merged

    def show_account_window(self) -> dict[str, Any]:
        account_hint, password, _credential_source = self._load_account_credentials()
        self._invalidate_account_auth_cache()
        current_payload = self.get_account_auth_status()
        if not self._account_password_required():
            payload = dict(current_payload)
            payload["account_window_opened"] = False
            payload["account_window_required"] = False
            payload["next_step"] = "This execution provider does not use an account password window."
            return payload
        if self._uses_external_session_gateway():
            payload = dict(current_payload)
            payload["account_window_opened"] = False
            payload["account_window_required"] = False
            payload["next_step"] = (
                "External Gateway owns the Kiwoom session. Use Gateway login and account refresh; "
                "do not open a legacy helper account window from the API process."
            )
            return payload
        if self._is_simulation_account_payload(current_payload):
            payload = dict(current_payload)
            payload["account_window_opened"] = False
            payload["next_step"] = _SIMULATION_SERVER_MESSAGE
            return payload
        try:
            bundle = self._request_account_bundle_action(
                "show_account_window",
                account_hint=account_hint,
                password=password,
                timeout_sec=45.0,
                include_snapshot=False,
                include_holdings=False,
                include_open_orders=False,
                include_order_history=False,
                post_login_delay_sec=2.0,
                enable_auto=True,
            )
        except Exception as exc:
            return self._build_account_overview_payload(last_error=str(exc), persist=False)
        payload = self._build_payload_from_bundle(bundle, last_error=None)
        if self._is_simulation_account_payload(payload):
            payload["account_window_opened"] = False
            payload["next_step"] = _SIMULATION_SERVER_MESSAGE
            return payload
        automation_payload = bundle.get("account_window_automation") if isinstance(bundle, dict) else None
        payload["account_window_opened"] = True
        if automation_payload is not None:
            payload["account_window_automation"] = automation_payload
            payload["account_window_automation_attempted"] = bool(automation_payload.get("attempted"))
            payload["account_window_automation_success"] = bool(automation_payload.get("success"))
            if automation_payload.get("success"):
                payload["next_step"] = "Account password was registered and AUTO was enabled."
            else:
                payload["next_step"] = (
                    str(automation_payload.get("error") or "").strip()
                    or "Account window opened, but the automatic password/AUTO setup did not complete."
                )
        else:
            payload["next_step"] = "In the Kiwoom account window, register the inquiry password and enable AUTO."
        return payload

    def connect_account_api(
        self,
        *,
        open_account_window: bool = False,
        request_login_if_manual: bool = True,
    ) -> dict[str, Any]:
        account_hint, password, _credential_source = self._load_account_credentials()
        self._invalidate_account_auth_cache()
        if self._uses_external_session_gateway():
            return self._connect_external_gateway_account(
                request_login_if_manual=request_login_if_manual,
            )
        if not self._interactive_login_required():
            primary_login = self._ensure_primary_client_login(timeout_sec=90.0)
            if not bool(primary_login.get("connected")):
                payload = self._build_account_overview_payload(
                    last_error=str(primary_login.get("error") or "OAuth connection failed."),
                    allow_live_probe=False,
                    persist=False,
                )
            else:
                try:
                    bundle = self._load_live_account_bundle(
                        include_snapshot=True,
                        include_holdings=True,
                        include_open_orders=True,
                        include_order_history=True,
                    )
                    payload = self._build_payload_from_bundle(bundle, last_error=None)
                except Exception as exc:
                    payload = self._build_account_auth_probe_failure_payload(exc)
            payload = dict(payload)
            payload["login_requested"] = bool(primary_login.get("attempted"))
            payload["login_completed"] = bool(primary_login.get("connected"))
            payload["login_automation_enabled"] = True
            payload["interactive_login_required"] = False
            payload["account_window_opened"] = False
            payload["account_window_required"] = False
            payload["primary_login"] = primary_login
            return payload
        login_requested = False
        automation_payload: dict[str, Any] | None = None
        login_automation_enabled = self._openapi_login_automation_enabled()
        if not login_automation_enabled:
            payload: dict[str, Any]
            try:
                if request_login_if_manual:
                    login_requested = True
                    bundle = self._request_account_bundle_action(
                        "request_login",
                        account_hint=account_hint,
                        password=password,
                        timeout_sec=15.0,
                        include_snapshot=False,
                        include_holdings=False,
                        include_open_orders=False,
                        include_order_history=False,
                        post_login_delay_sec=0.0,
                        enable_auto=False,
                    )
                    payload = self._build_payload_from_bundle(bundle, last_error=None)
                else:
                    payload = self._build_account_overview_payload(
                        allow_live_probe=False,
                        persist=False,
                    )
            except Exception as exc:
                payload = self._build_account_overview_payload(
                    last_error=str(exc),
                    allow_live_probe=False,
                    persist=False,
                )
            payload["login_requested"] = login_requested
            payload["login_completed"] = bool(payload.get("connected"))
            payload["login_automation_enabled"] = False
            payload["account_window_opened"] = False
            if not payload["login_completed"]:
                payload["next_step"] = (
                    "Kiwoom login window was requested. Complete the login window, then run account refresh."
                    if login_requested
                    else "OpenAPI login automation is disabled. Manual Kiwoom login is required before account prepare can continue."
                )
            return payload
        try:
            login_requested = bool(request_login_if_manual)
            bundle = self._request_account_bundle_action(
                "connect" if login_requested else "status",
                account_hint=account_hint,
                password=password,
                timeout_sec=210.0 if login_requested else 15.0,
                include_snapshot=False,
                include_holdings=False,
                include_open_orders=False,
                include_order_history=False,
                post_login_delay_sec=3.0 if login_requested else 0.0,
                enable_auto=False,
            )
        except Exception as exc:
            self._stop_account_bundle_service()
            return self._build_account_overview_payload(last_error=str(exc), persist=False)
        payload = self._build_payload_from_bundle(bundle, last_error=None)
        payload["login_requested"] = login_requested
        payload["login_completed"] = bool(payload.get("connected"))
        payload["login_automation_enabled"] = login_automation_enabled
        if login_requested and not payload["login_completed"] and not payload.get("last_error"):
            payload["last_error"] = "Kiwoom login was not completed."
        if not login_requested and not payload["login_completed"]:
            payload["account_window_opened"] = False
            payload["next_step"] = (
                str(payload.get("next_step") or "").strip()
                or "Kiwoom login is required before account prepare can continue."
            )
            return payload
        if self._is_simulation_account_payload(payload):
            payload["login_completed"] = False
            payload["account_window_opened"] = False
            payload["next_step"] = _SIMULATION_SERVER_MESSAGE
            self._stop_account_bundle_service()
            return payload
        needs_account_window = self._needs_account_window(payload)
        if needs_account_window and open_account_window:
            try:
                window_bundle = self._request_account_bundle_action(
                    "show_account_window",
                    account_hint=account_hint,
                    password=password,
                    timeout_sec=45.0,
                    include_snapshot=False,
                    include_holdings=False,
                    include_open_orders=False,
                    include_order_history=False,
                    post_login_delay_sec=2.0,
                    enable_auto=True,
                )
                payload = self._build_payload_from_bundle(window_bundle, last_error=None)
                payload["login_requested"] = login_requested
                payload["login_completed"] = bool(payload.get("connected"))
                payload["account_window_opened"] = True
                automation_payload = window_bundle.get("account_window_automation") if isinstance(window_bundle, dict) else None
                if isinstance(automation_payload, dict):
                    payload["account_window_automation"] = automation_payload
                    payload["account_window_automation_attempted"] = bool(automation_payload.get("attempted"))
                    payload["account_window_automation_success"] = bool(automation_payload.get("success"))
            except Exception as exc:
                payload["account_window_opened"] = False
                payload["account_window_error"] = str(exc)
            if bool(payload.get("account_window_automation_success")):
                payload["next_step"] = "Account password was registered and AUTO was enabled. Refresh will continue automatically."
            elif isinstance(payload.get("account_window_automation"), dict):
                payload["next_step"] = (
                    str((payload.get("account_window_automation") or {}).get("error") or "").strip()
                    or "Account window opened, but the automatic password/AUTO setup did not complete."
                )
            else:
                payload["next_step"] = "In the Kiwoom account window, register the inquiry password and enable AUTO before refresh."
        elif needs_account_window:
            payload["account_window_opened"] = False
            payload["account_window_required"] = True
            payload["next_step"] = "Kiwoom API login is connected. Open the account password window only if account authentication is still not ready."
        should_try_refresh = bool(payload.get("connected")) and (
            bool(payload.get("password_configured"))
            or int(payload.get("accounts_total") or 0) == 1
            or bool(payload.get("resolved_account_no"))
        )
        if should_try_refresh:
            with contextlib.suppress(Exception):
                bundle = self._load_live_account_bundle(
                    include_snapshot=True,
                    include_holdings=True,
                    include_open_orders=True,
                    include_order_history=True,
                )
                refreshed = self._build_payload_from_bundle(bundle, last_error=None)
                if isinstance(refreshed, dict):
                    payload = refreshed
                    payload["login_requested"] = login_requested
                    payload["login_completed"] = bool(payload.get("connected"))
                    if automation_payload is not None:
                        payload["account_window_opened"] = True
                        payload["account_window_automation"] = automation_payload
                        payload["account_window_automation_attempted"] = bool(automation_payload.get("attempted"))
                        payload["account_window_automation_success"] = bool(automation_payload.get("success"))
                        if automation_payload.get("success"):
                            payload["next_step"] = "Account password was registered and AUTO was enabled."
                        elif not str(payload.get("next_step") or "").strip():
                            payload["next_step"] = (
                                str(automation_payload.get("error") or "").strip()
                                or "Account window opened, but the automatic password/AUTO setup did not complete."
                            )
        if self._needs_account_window(payload) and not bool(payload.get("account_window_opened")):
            payload["account_window_required"] = True
            if not str(payload.get("next_step") or "").strip():
                payload["next_step"] = "Kiwoom API login is connected. Open the account password window only if account authentication is still not ready."
        if not bool(payload.get("account_window_opened")):
            self._stop_account_bundle_service()
            if (
                bool(payload.get("connected"))
                and str(payload.get("server_mode") or "") == "real"
                and not self._needs_account_window(payload)
            ):
                primary_login = self._ensure_primary_client_login(timeout_sec=90.0)
                payload["primary_login"] = primary_login
                payload["primary_connected"] = bool(primary_login.get("connected"))
                if payload["primary_connected"]:
                    with contextlib.suppress(Exception):
                        primary_payload = self._build_account_overview_payload(
                            allow_live_probe=True,
                            persist=False,
                        )
                        payload = self._merge_current_auth_with_snapshot(primary_payload, payload)
                        payload["login_requested"] = login_requested
                        payload["login_completed"] = True
                        payload["login_automation_enabled"] = login_automation_enabled
                        payload["primary_login"] = primary_login
                        payload["primary_connected"] = True
                else:
                    payload["login_completed"] = False
                    payload["last_error"] = (
                        str(primary_login.get("error") or "").strip()
                        or "Primary Kiwoom session did not connect after account prepare."
                    )
        return payload

    def prepare_account_session(self) -> dict[str, Any]:
        self._load_account_credentials()
        self._invalidate_account_auth_cache()
        if self._uses_external_session_gateway():
            return self._prepare_external_gateway_account_session()
        if not self._interactive_login_required():
            payload = dict(
                self.connect_account_api(
                    open_account_window=False,
                    request_login_if_manual=True,
                )
            )
            sync_errors = payload.get("sync_errors")
            queries_complete = (
                isinstance(payload.get("holdings"), list)
                and isinstance(payload.get("open_orders"), list)
                and isinstance(payload.get("order_history"), list)
                and not bool(sync_errors)
            )
            ready = (
                bool(payload.get("connected"))
                and bool(payload.get("primary_connected", payload.get("connected")))
                and str(payload.get("server_mode") or "") == "real"
                and str(payload.get("auth_status") or "") == "ready"
                and bool(payload.get("financial_snapshot_ready"))
                and bool(str(payload.get("resolved_account_no") or "").strip())
                and queries_complete
            )
            payload["prepare_requested"] = True
            payload["prepare_steps"] = ["oauth", "account_snapshot", "holdings", "open_orders", "order_history"]
            payload["prepare_completed"] = ready
            payload["account_queries_complete"] = queries_complete
            payload["interactive_login_required"] = False
            payload["account_window_opened"] = False
            payload["account_window_required"] = False
            if ready:
                live_sync_result = self._maybe_sync_positions_from_live_account(
                    force=True
                )
                payload["live_sync_result"] = live_sync_result
                if not bool(live_sync_result.get("ok")):
                    payload["prepare_completed"] = False
                    payload["last_error"] = str(
                        live_sync_result.get("error")
                        or live_sync_result.get("reason")
                        or "Live holdings/open-orders sync failed."
                    )
                payload["next_step"] = (
                    "REST account session and read-only reconciliation data are ready."
                    if payload["prepare_completed"]
                    else "REST account is ready, but live holdings/open-orders sync failed."
                )
            elif not str(payload.get("next_step") or "").strip():
                payload["next_step"] = "REST account readiness is incomplete; live orders remain blocked."
            return payload

        payload = self.get_account_auth_status()
        steps: list[str] = []

        if not bool(payload.get("connected")):
            cached_payload: dict[str, Any] = {}
            with contextlib.suppress(Exception):
                cached_payload = self._cached_runtime_account_context()
            if self._has_live_connected_account_context(cached_payload):
                primary_login = self._ensure_primary_client_login(timeout_sec=90.0)
                if bool(primary_login.get("connected")):
                    self._invalidate_account_auth_cache()
                    primary_payload = self._build_account_overview_payload(
                        allow_live_probe=True,
                        persist=False,
                    )
                    payload = self._merge_current_auth_with_snapshot(primary_payload, cached_payload)
                    payload["primary_login"] = primary_login
                    payload["primary_connected"] = True
                    payload["prepare_requested"] = True
                    payload["prepare_steps"] = steps
                    payload["prepare_completed"] = (
                        str(payload.get("auth_status") or "") == "ready"
                        and bool(payload.get("financial_snapshot_ready"))
                    )
                    payload["prepare_skipped_gui"] = True
                    payload["account_window_opened"] = False
                    payload["login_requested"] = bool(primary_login.get("attempted"))
                    payload["next_step"] = (
                        "Primary Kiwoom session was restored from the connected live account context."
                        if payload["prepare_completed"]
                        else "Primary Kiwoom session was restored; refresh account overview once more."
                    )
                    if payload["prepare_completed"]:
                        return payload
                else:
                    steps.append("primary_reconnect_failed")
            steps.append("connect")
            payload = self.connect_account_api(open_account_window=False, request_login_if_manual=True)

        if self._is_simulation_account_payload(payload):
            payload = dict(payload)
            if "blocked_simulation_server" not in steps:
                steps.append("blocked_simulation_server")
            payload["prepare_requested"] = True
            payload["prepare_steps"] = steps
            payload["prepare_completed"] = False
            payload["next_step"] = _SIMULATION_SERVER_MESSAGE
            return payload

        ready_with_snapshot = (
            str(payload.get("auth_status") or "") == "ready"
            and bool(payload.get("financial_snapshot_ready"))
        )
        should_refresh = bool(payload.get("connected")) and not ready_with_snapshot and (
            bool(payload.get("password_configured"))
            or bool(str(payload.get("resolved_account_no") or "").strip())
            or int(payload.get("accounts_total") or 0) == 1
        )
        if should_refresh:
            steps.append("refresh")
            deadline = time.time() + 18.0
            while time.time() < deadline:
                refreshed = self.refresh_account_overview()
                if not isinstance(refreshed, dict):
                    break
                payload = refreshed
                if not bool(payload.get("refresh_in_progress")):
                    break
                time.sleep(0.35)

        ready_with_snapshot = (
            str(payload.get("auth_status") or "") == "ready"
            and bool(payload.get("financial_snapshot_ready"))
        )
        if ready_with_snapshot and str(payload.get("server_mode") or "") == "real":
            payload = self._ensure_primary_ready_payload(payload)
            ready_with_snapshot = (
                str(payload.get("auth_status") or "") == "ready"
                and bool(payload.get("financial_snapshot_ready"))
                and bool(payload.get("primary_connected"))
            )
        if (
            bool(payload.get("connected"))
            and str(payload.get("server_mode") or "") == "real"
            and not ready_with_snapshot
            and self._needs_account_window(payload)
        ):
            payload = dict(payload)
            payload["account_window_required"] = True
            payload["account_window_opened"] = False
            payload["account_window_auto_open_suppressed"] = True

        payload = dict(payload)
        if (
            bool(payload.get("connected"))
            and str(payload.get("server_mode") or "") == "real"
            and not ready_with_snapshot
            and self._needs_account_window(payload)
        ):
            payload["account_window_required"] = True
        payload["prepare_requested"] = True
        payload["prepare_steps"] = steps
        payload["prepare_completed"] = ready_with_snapshot

        if not str(payload.get("next_step") or "").strip():
            if payload["prepare_completed"]:
                payload["next_step"] = "Account session is ready."
            elif not bool(payload.get("connected")):
                payload["next_step"] = "Complete the Kiwoom login window and run prepare again."
            elif (
                int(payload.get("accounts_total") or 0) > 1
                and not str(payload.get("resolved_account_no") or "").strip()
            ):
                payload["next_step"] = "Choose the live account, then run prepare again."
            elif bool(payload.get("account_window_required")):
                payload["next_step"] = "Account/deposit refresh failed. Open the account password window only if refresh keeps failing."
            elif str(payload.get("auth_status") or "") in {"connected", "needs_password"}:
                payload["next_step"] = "Refresh the account overview first; open the account password window only after account/deposit refresh fails."
            else:
                payload["next_step"] = "Refresh the account overview again after the Kiwoom session finishes warming up."
        return payload

    def _maybe_sync_positions_from_live_account(self, *, force: bool = False) -> dict[str, Any]:
        auth_payload = self.get_account_auth_status()
        if str(auth_payload.get("auth_status") or "") != "ready":
            return {"ok": False, "skipped": True, "reason": "account_not_ready"}
        state = self.state_store.load()
        if not force:
            last_sync_at = _parse_iso_datetime(state.get("last_live_sync_at"))
            if last_sync_at is not None:
                age_sec = max(0.0, (_now_kst() - last_sync_at).total_seconds())
                if age_sec < _LIVE_SYNC_MIN_INTERVAL_SEC:
                    return {"ok": True, "skipped": True, "reason": "sync_recent", "age_sec": round(age_sec, 2)}
        if not self._live_sync_lock.acquire(blocking=False):
            return {"ok": True, "skipped": True, "reason": "sync_in_progress"}
        try:
            self._save_state_patch(last_live_sync_status="SYNCING", last_live_sync_error=None)
            result = self._sync_positions_from_live_account()
            self._save_state_patch(
                last_live_sync_status="OK" if result.get("ok") else "ERROR",
                last_live_sync_error=result.get("error"),
            )
            return result
        finally:
            self._live_sync_lock.release()

    def _account_session_for_engine_start(self) -> dict[str, Any]:
        """Reuse a fresh, reconciled account snapshot before doing broker I/O again."""
        cached_payload = self.get_account_auth_status()
        sync_context = _normalized_live_sync_context(self.state_store.load())
        cached_ready = (
            isinstance(cached_payload, dict)
            and bool(cached_payload.get("connected"))
            and str(cached_payload.get("auth_status") or "") == "ready"
            and bool(cached_payload.get("financial_snapshot_ready"))
            and str(cached_payload.get("server_mode") or "") == "real"
            and bool(str(cached_payload.get("resolved_account_no") or "").strip())
            and _live_sync_context_is_fresh(sync_context)
        )
        if cached_ready:
            payload = dict(cached_payload)
            payload["prepare_requested"] = False
            payload["prepare_completed"] = True
            payload["prepare_reused_recent_live_sync"] = True
            payload["live_sync_result"] = {
                "ok": True,
                "skipped": True,
                "reason": "sync_recent",
                "at": sync_context.get("at"),
            }
            append_jsonl_debug(
                "autotrade_loop",
                "start_account_session_reused",
                {"last_live_sync_at": sync_context.get("at")},
            )
            return payload

        payload = dict(self.prepare_account_session())
        if (
            str(payload.get("auth_status") or "") == "ready"
            and "live_sync_result" not in payload
        ):
            live_sync_result = self._maybe_sync_positions_from_live_account(force=False)
            payload["live_sync_result"] = live_sync_result
            if not bool(live_sync_result.get("ok")):
                payload["prepare_completed"] = False
                payload["last_error"] = str(
                    live_sync_result.get("error")
                    or live_sync_result.get("reason")
                    or "Live holdings/open-orders sync failed."
                )
        return payload

    def _effective_execution_limits(self, state: dict[str, Any] | None = None) -> dict[str, Any]:
        current_state = dict(state) if isinstance(state, dict) else self.state_store.load()
        profile = _capital_deployment_profile_from_state(current_state)
        minimum_notional = _minimum_order_notional_from_state(current_state)
        result: dict[str, Any] = {
            "source": "default",
            "capital_deployment_profile": profile,
            "minimum_order_notional_krw": float(minimum_notional),
            "max_buy_qty": None,
            "max_buy_notional": None,
            "max_new_buys_per_cycle": None,
            "execution_mode": None,
        }
        if self._normalize_autotrade_mode(current_state.get("mode", "real")) != "real":
            return result
        # Some lightweight callers construct the service without a broker
        # client to inspect persisted state only. Preserve the legacy limits in
        # that case; a real runtime always owns an execution client.
        if not hasattr(self, "client"):
            return result
        status = self.get_gateway_status()
        source = str(status.get("source") or "")
        result["source"] = source or "default"
        if source == "kiwoom_rest":
            max_buy_qty = _safe_int(status.get("max_buy_qty"), 0)
            max_buy_notional = _safe_number(status.get("max_buy_notional"), 4) or 0.0
            execution_mode = str(status.get("execution_mode") or "pilot").strip().lower()
            max_new_buys = _safe_int(status.get("max_new_buys_per_cycle"), 0)
            result.update(
                {
                    "capital_deployment_profile": (
                        profile if execution_mode == "general" else "current_safe"
                    ),
                    "minimum_order_notional_krw": 0.0,
                    "max_buy_qty": max_buy_qty,
                    "max_buy_notional": max_buy_notional,
                    "max_new_buys_per_cycle": max_new_buys if execution_mode == "general" and max_new_buys > 0 else 1,
                    "execution_mode": execution_mode,
                }
            )
        elif source == "external_session_gateway":
            result["max_buy_qty"] = _safe_int(status.get("max_order_qty"), 0) or None
            result["max_buy_notional"] = _safe_number(status.get("max_order_value"), 4)
        return result

    def run_autotrade_cycle(self) -> dict[str, Any]:
        state = self.state_store.load()
        engine_state = str(state.get("engine_state", "STOPPED")).upper()
        if not self._is_engine_active_state(engine_state):
            summary = {
                "ran": False,
                "reason": "engine_stopped",
                "cycle_at": _now_iso(),
            }
            self._save_state_patch(last_cycle_at=summary["cycle_at"], last_cycle_status="IDLE", last_cycle_summary=summary)
            return summary

        worker = getattr(self, "_chart_decision_worker", None)
        if worker is not None:
            self._save_state_patch(chart_decision_worker=worker.ensure_running())

        state, pending_weights_apply = self._apply_pending_candidate_weights_at_cycle_boundary(state)
        state, weight_state_remediation = self._sanitize_candidate_weight_state(state)
        mode = self._normalize_autotrade_mode(state.get("mode", "paper"))
        context_brake_enabled = self._context_brake_enabled_from_state(state)
        execution_limits = self._effective_execution_limits(state)
        capital_deployment_profile = str(execution_limits["capital_deployment_profile"])
        minimum_order_notional_krw = float(execution_limits["minimum_order_notional_krw"])
        gateway_max_order_qty = execution_limits.get("max_buy_qty")
        gateway_max_order_value = execution_limits.get("max_buy_notional")
        state_new_buys_paused, state_new_buy_block_reason = self._new_buys_paused_context(state)
        guarded_deploy_monitoring_only = bool(
            mode == "real"
            and state_new_buys_paused
            and str(state.get("new_buys_paused_updated_by") or "")
            == "aws_deploy_harness"
            and str(state_new_buy_block_reason or "").startswith("aws_")
        )
        runtime_consumers_ready = (
            self._runtime_parameter_consumers_current(state)
        )
        cycle_started_at = _now_iso()
        self._set_engine_state("INIT_DATA_LOADING", cycle_started_at=cycle_started_at)
        buy_window_open, buy_gate_reason = self._buy_window_status()

        self._set_engine_state("ACCOUNT_SYNCING")
        account_snapshot = self._cached_account_payload()
        sync_status = "paper"
        sync_error: str | None = None
        live_sync_ok_for_trading = mode != "real"
        if mode == "real":
            account_snapshot = self._refresh_account_for_loop(force=bool(self.order_store.list_pending(100)) or account_snapshot is None)
            account_cash_ready = isinstance(account_snapshot, dict) and account_snapshot.get("orderable_cash") is not None
            sync_status = (
                "account_only"
                if account_cash_ready
                else ("account_cash_snapshot_missing" if account_snapshot is not None else "account_sync_failed")
            )
            if not account_cash_ready:
                sync_error = "Live account cash snapshot is incomplete: orderable_cash."
                live_sync_ok_for_trading = False
            if isinstance(account_snapshot, dict):
                sync_error = sync_error or str(account_snapshot.get("last_error") or "") or None
                if str(account_snapshot.get("auth_status") or "") == "ready" and account_cash_ready:
                    holdings_sync = self._maybe_sync_positions_from_live_account(force=True)
                    sync_resolution = _resolve_cycle_live_sync_result(
                        self.state_store.load(),
                        holdings_sync,
                        fallback_status=sync_status,
                        fallback_error=sync_error,
                        failure_error="Live account synchronization failed.",
                    )
                    live_sync_ok_for_trading = bool(sync_resolution["ok_for_trading"])
                    sync_status = str(sync_resolution["status"] or sync_status)
                    sync_error = sync_resolution["error"]

        if self._stop_requested_since(cycle_started_at):
            return self._finish_stopped_cycle(cycle_started_at=cycle_started_at, mode=mode)

        self._set_engine_state("BUILDING_SNAPSHOT")
        candidate_snapshot = self._load_candidate_snapshot(limit=100, force=False)
        raw_candidates = list(candidate_snapshot.get("candidates") or [])
        runtime_candidates = [] if guarded_deploy_monitoring_only else raw_candidates
        snapshot_built_at = candidate_snapshot.get("built_at")
        snapshot_scanned_at = candidate_snapshot.get("scanned_at")
        snapshot_age_minutes = _age_minutes(snapshot_scanned_at)
        positions_before_cycle = self.position_service.list_positions()
        pending_orders_for_cycle = self.order_store.list_pending(100)
        strategy_restore = self._restore_cached_position_strategy_context(candidate_snapshot)
        if strategy_restore.get("updated"):
            positions_before_cycle = self.position_service.list_positions()
        context_candidates = runtime_candidates
        chart_watch, chart_entry_error = (
            ([], "deployment_monitoring_only") if guarded_deploy_monitoring_only
            else self._chart_entry_watch(raw_candidates)
        )
        context_watch_set = self._build_context_live_watch_set(
            candidates=context_candidates,
            positions=positions_before_cycle,
            pending_orders=pending_orders_for_cycle,
            strategy_candidates=chart_watch,
        )
        live_price_codes = list(context_watch_set.get("codes") or [])
        if (
            not guarded_deploy_monitoring_only
            and str(candidate_snapshot.get("source_kind") or "") == "preclose_intraday"
        ):
            for code in _select_preclose_rerank_universe_codes(raw_candidates):
                if code not in live_price_codes:
                    live_price_codes.append(code)

        if self._stop_requested_since(cycle_started_at):
            return self._finish_stopped_cycle(cycle_started_at=cycle_started_at, mode=mode)

        self._set_engine_state("PRICE_WARMUP")
        price_map, price_sources, price_errors = self._collect_current_prices(
            mode=mode,
            candidates=runtime_candidates,
            allow_live_prices=bool(live_price_codes),
            live_price_codes=live_price_codes,
        )
        live_price_history = self._record_context_live_prices(
            price_map=price_map,
            price_sources=price_sources,
        )
        context_feed = self._context_feed_status(
            watch_set=context_watch_set,
            price_sources=price_sources,
            snapshot_age_minutes=snapshot_age_minutes,
            allow_live_prices=bool(live_price_codes) and mode == "real" and self.client.is_connected(),
        )
        live_group_context = self._build_live_group_context(
            candidates=context_candidates + chart_watch,
            positions=positions_before_cycle,
            pending_orders=pending_orders_for_cycle,
            watch_set=context_watch_set,
            price_sources=price_sources,
        )
        stop_requested_before_orders = self._stop_requested_since(cycle_started_at)
        if stop_requested_before_orders:
            sell_actions = []
        elif mode == "real" and not live_sync_ok_for_trading:
            sell_actions = []
        else:
            sell_actions = self._monitor_cycle_sells(
                current_price_by_code=price_map,
                price_source_by_code=price_sources,
                require_live_prices=mode == "real",
                enforce_live_sell_window=mode == "real",
                now=_now_kst(),
            )
        blocking_sell_actions = [
            action for action in sell_actions if _sell_action_blocks_new_buys(action)
        ]
        cycle_new_buys_paused = bool(
            state_new_buys_paused
            or (mode == "real" and bool(blocking_sell_actions))
        )
        new_buy_block_reason = state_new_buy_block_reason
        if cycle_new_buys_paused and not new_buy_block_reason:
            new_buy_block_reason = "sell_actions_in_cycle" if blocking_sell_actions else "new_buys_paused"

        cycle_scan_refresh = {
            "ok": True,
            "attempted": False,
            "reason": "not_needed",
            "snapshot_age_minutes": _safe_number(snapshot_age_minutes, 3),
        }
        preopen_scan_refresh_due = False
        if mode == "real":
            buy_start_hour = int(getattr(getattr(getattr(self, "risk_service", None), "config", None), "buy_start_hour", 9) or 9)
            buy_start_minute = int(getattr(getattr(getattr(self, "risk_service", None), "config", None), "buy_start_minute", 15) or 15)
            preopen_scan_refresh_due = _preopen_intraday_scan_refresh_due(
                snapshot_scanned_at,
                now=_now_kst(),
                buy_start_hour=buy_start_hour,
                buy_start_minute=buy_start_minute,
            )
        paper_cash = self._paper_cash_balance()
        cash_balance = paper_cash + sum(float(item.get("cash_delta") or 0.0) for item in sell_actions)

        if mode == "real":
            if isinstance(account_snapshot, dict) and account_snapshot.get("orderable_cash") is not None:
                cash_balance = self._available_cash_from_account(account_snapshot)
            else:
                cash_balance = 0.0
                live_sync_ok_for_trading = False
            if live_sync_ok_for_trading and isinstance(account_snapshot, dict) and str(account_snapshot.get("auth_status") or "") == "ready":
                holdings_sync = self._maybe_sync_positions_from_live_account(
                    force=bool(pending_orders_for_cycle),
                )
                sync_resolution = _resolve_cycle_live_sync_result(
                    self.state_store.load(),
                    holdings_sync,
                    fallback_status=str(state.get("last_live_sync_status") or "account_only"),
                    fallback_error=str(state.get("last_live_sync_error") or sync_error or "") or None,
                    failure_error="Holdings sync failed.",
                )
                sync_status = str(sync_resolution["status"] or sync_status)
                sync_error = sync_resolution["error"]
                if not bool(sync_resolution["ok_for_trading"]):
                    live_sync_ok_for_trading = False

        if (
            mode == "real"
            and not guarded_deploy_monitoring_only
            and (buy_window_open or preopen_scan_refresh_due)
            and live_sync_ok_for_trading
            and not stop_requested_before_orders
        ):
            cycle_scan_refresh = self._refresh_scan_during_real_cycle_if_needed(
                candidate_snapshot=candidate_snapshot,
                mode=mode,
                buy_window_open=buy_window_open,
            )
            if cycle_scan_refresh.get("ok") and cycle_scan_refresh.get("refreshed"):
                self._set_engine_state("BUILDING_SNAPSHOT")
                candidate_snapshot = self._load_candidate_snapshot(limit=100, force=True)
                raw_candidates = list(candidate_snapshot.get("candidates") or [])
                runtime_candidates = (
                    [] if guarded_deploy_monitoring_only else raw_candidates
                )
                snapshot_built_at = candidate_snapshot.get("built_at")
                snapshot_scanned_at = candidate_snapshot.get("scanned_at")
                snapshot_age_minutes = _age_minutes(snapshot_scanned_at)
                positions_before_cycle = self.position_service.list_positions()
                pending_orders_for_cycle = self.order_store.list_pending(100)
                strategy_restore = self._restore_cached_position_strategy_context(candidate_snapshot)
                if strategy_restore.get("updated"):
                    positions_before_cycle = self.position_service.list_positions()
                context_candidates = runtime_candidates
                chart_watch, chart_entry_error = self._chart_entry_watch(raw_candidates)
                context_watch_set = self._build_context_live_watch_set(
                    candidates=context_candidates,
                    positions=positions_before_cycle,
                    pending_orders=pending_orders_for_cycle,
                    strategy_candidates=chart_watch,
                )
                live_price_codes = list(context_watch_set.get("codes") or [])
                if (
                    not guarded_deploy_monitoring_only
                    and str(candidate_snapshot.get("source_kind") or "") == "preclose_intraday"
                ):
                    for code in _select_preclose_rerank_universe_codes(raw_candidates):
                        if code not in live_price_codes:
                            live_price_codes.append(code)

                if self._stop_requested_since(cycle_started_at):
                    return self._finish_stopped_cycle(cycle_started_at=cycle_started_at, mode=mode)

                self._set_engine_state("PRICE_WARMUP")
                price_map, price_sources, price_errors = self._collect_current_prices(
                    mode=mode,
                    candidates=runtime_candidates,
                    allow_live_prices=bool(live_price_codes),
                    live_price_codes=live_price_codes,
                )
                live_price_history = self._record_context_live_prices(
                    price_map=price_map,
                    price_sources=price_sources,
                )
                context_feed = self._context_feed_status(
                    watch_set=context_watch_set,
                    price_sources=price_sources,
                    snapshot_age_minutes=snapshot_age_minutes,
                    allow_live_prices=bool(live_price_codes) and mode == "real" and self.client.is_connected(),
                )
                live_group_context = self._build_live_group_context(
                    candidates=context_candidates + chart_watch,
                    positions=positions_before_cycle,
                    pending_orders=pending_orders_for_cycle,
                    watch_set=context_watch_set,
                    price_sources=price_sources,
                )

        preclose_snapshot_active = (
            str(candidate_snapshot.get("source_kind") or "") == "preclose_intraday"
        )
        preclose_snapshot_buy_block_reason = self._preclose_snapshot_buy_block_reason(
            candidate_snapshot,
        )
        if preclose_snapshot_active and mode == "real" and price_errors:
            preclose_snapshot_buy_block_reason = "preclose_live_quote_error"
        if preclose_snapshot_buy_block_reason:
            cycle_new_buys_paused = True
            if not new_buy_block_reason:
                new_buy_block_reason = preclose_snapshot_buy_block_reason

        broker_orderable_cash = float(cash_balance)
        strategy_capital_policy = _strategy_capital_policy_trace(
            mode=mode,
            positions=positions_before_cycle,
            pending_orders=pending_orders_for_cycle,
            broker_orderable_cash_krw=broker_orderable_cash,
        )
        if mode == "real":
            account_equity = float(
                strategy_capital_policy.get("strategy_planning_capital_krw")
                or 0.0
            )
            cash_balance = float(
                strategy_capital_policy.get("executable_cash_krw") or 0.0
            )
            if not bool(strategy_capital_policy.get("new_buys_allowed")):
                cycle_new_buys_paused = True
                new_buy_block_reason = str(
                    strategy_capital_policy.get("block_reason")
                    or "strategy_capital_policy_invalid"
                )
        else:
            account_equity = self._account_equity(
                account_snapshot,
                cash_balance=float(cash_balance),
            )
        if self._stop_requested_since(cycle_started_at):
            return self._finish_stopped_cycle(cycle_started_at=cycle_started_at, mode=mode)
        self._set_engine_state("READY")
        candidates = [
            self._decorate_candidate_for_runtime(
                item,
                mode=mode,
                available_cash=float(cash_balance),
                account_equity=float(account_equity),
                price_map=price_map,
                source_by_code=price_sources,
                buy_window_open=buy_window_open,
                buy_gate_reason=buy_gate_reason,
                snapshot_built_at=snapshot_built_at,
                snapshot_scanned_at=snapshot_scanned_at,
                context_watch_set=context_watch_set,
                context_feed=context_feed,
                live_group_context=live_group_context,
                context_brake_enabled=context_brake_enabled,
                capital_deployment_profile=capital_deployment_profile,
                minimum_order_notional_krw=minimum_order_notional_krw,
                strategy_capital_policy=strategy_capital_policy,
            )
            for item in runtime_candidates
        ]
        preclose_decision: dict[str, Any] | None = None
        if preclose_snapshot_active:
            quote_at_by_code = dict(
                (
                    getattr(self, "_last_live_quote_batch_metadata", {}) or {}
                ).get("quoted_at_by_code")
                or {}
            )
            for item in candidates:
                code = str(item.get("code") or "").strip().upper()
                item["preclose_price"] = price_map.get(code)
                item["preclose_price_at"] = quote_at_by_code.get(code)
                item["preclose_price_source"] = price_sources.get(code)
            latest_state = self.state_store.load()
            current_preclose = (
                dict(latest_state.get("preclose_rerank"))
                if isinstance(latest_state.get("preclose_rerank"), dict)
                else {}
            )
            current_session = _now_kst().date().isoformat()
            current_snapshot = str(candidate_snapshot.get("scanned_at") or "")
            decision_reusable = bool(
                current_preclose.get("status") in {"ready", "blocked", "no_eligible"}
                and str(current_preclose.get("session_date") or "") == current_session
                and str(current_preclose.get("snapshot_scanned_at") or "") == current_snapshot
                and isinstance(current_preclose.get("candidates"), list)
            )
            if decision_reusable:
                preclose_decision = current_preclose
            elif str(current_preclose.get("status") or "") == "snapshot_ready":
                preclose_decision = build_preclose_rerank_decision(
                    candidates=candidates,
                    snapshot_scanned_at=current_snapshot,
                    now=_now_kst(),
                    weights=_candidate_score_weights_from_state(latest_state),
                    scoring_version=SCORING_VERSION,
                    runtime_commit=strategy_code_version(),
                    quote_batch_size=_preclose_quote_batch_size(),
                )
                preclose_decision["quote_evidence"] = {
                    key: current_preclose.get(key)
                    for key in (
                        "candidate_universe_count",
                        "quote_universe_count",
                        "quote_batch_size",
                        "quote_batch_count",
                        "quote_completed_batch_count",
                        "quote_deadline_reached",
                        "expected_universe_fingerprint",
                        "resolved_universe_count",
                        "resolved_universe_fingerprint",
                    )
                }
                carried_attempt_codes = list(
                    dict.fromkeys(
                        str(code or "").strip().upper()
                        for code in list(current_preclose.get("order_attempt_codes") or [])
                        if str(code or "").strip()
                    )
                )
                carried_attempt_groups = list(
                    dict.fromkeys(
                        str(group or "").strip()
                        for group in list(
                            current_preclose.get("order_attempt_groups") or []
                        )
                        if str(group or "").strip()
                    )
                )
                preclose_decision.update(
                    {
                        "order_attempt_codes": carried_attempt_codes,
                        "order_attempt_groups": carried_attempt_groups,
                        "order_attempt_count": len(carried_attempt_codes),
                        "order_accepted_count": int(
                            current_preclose.get("order_accepted_count") or 0
                        ),
                        "order_ids": list(current_preclose.get("order_ids") or []),
                    }
                )
                if len(carried_attempt_codes) >= DEFAULT_MAX_SELECTED:
                    preclose_decision["orders_allowed"] = False
                save_preclose_rerank_decision(preclose_decision)
                self._save_state_patch(preclose_rerank=preclose_decision)
            if preclose_decision is not None:
                decision_rows = {
                    str(row.get("code") or "").strip().upper(): row
                    for row in list(preclose_decision.get("candidates") or [])
                    if isinstance(row, dict) and str(row.get("code") or "").strip()
                }
                for item in candidates:
                    decision_row = decision_rows.get(str(item.get("code") or "").strip().upper())
                    if not decision_row:
                        continue
                    for key in (
                        "preclose_decision_id",
                        "preclose_rank",
                        "preclose_setup_eligible",
                        "preclose_gate_status",
                        "preclose_gate_reasons",
                        "preclose_selected",
                    ):
                        item[key] = decision_row.get(key)
        candidates.sort(
            key=lambda item: (
                item.get("watch_rank", _WATCH_LEVEL_RANK["NONE"]),
                -(1.0 if item.get("runtime_execution_status") == "now" else 0.0),
                _trade_setup_priority((item.get("trade_plan") or {}).get("trade_setup")),
                -(item.get("runtime_total_score") or item.get("total_score") or 0.0),
                -(item.get("rs_score") or 0.0),
                -(item.get("quality_score") or 0.0),
            )
        )
        actionable = [
            item
            for item in candidates
            if item.get("preflight_ready") and str(item.get("runtime_execution_status") or "") == "now"
        ]
        if preclose_snapshot_buy_block_reason:
            actionable = []
        attempted_preclose_codes: set[str] = set()
        attempted_preclose_groups: set[str] = set()
        if preclose_snapshot_active:
            preclose_now = _now_kst()
            preclose_submit_minute = preclose_now.hour * 60 + preclose_now.minute
            preclose_submit_window_open = 14 * 60 + 40 <= preclose_submit_minute < 15 * 60 + 15
            attempted_preclose_codes = {
                str(code or "").strip().upper()
                for code in list((preclose_decision or {}).get("order_attempt_codes") or [])
                if str(code or "").strip()
            }
            attempted_preclose_groups = {
                str(group or "").strip()
                for group in list(
                    (preclose_decision or {}).get("order_attempt_groups") or []
                )
                if str(group or "").strip()
            }
            actionable = [
                item
                for item in actionable
                if preclose_submit_window_open
                and bool((preclose_decision or {}).get("orders_allowed"))
                and bool(item.get("preclose_selected"))
                and _preclose_candidate_not_attempted(
                    item,
                    attempted_codes=attempted_preclose_codes,
                    attempted_groups=attempted_preclose_groups,
                )
            ]
        chart_entries, chart_skipped = [], []
        if not guarded_deploy_monitoring_only and not preclose_snapshot_active:
            chart_entries, chart_skipped, chart_entry_error = self._chart_cycle_entries(
                reference_candidates=raw_candidates, price_map=price_map,
                price_sources=price_sources, mode=mode,
                cash_balance=float(cash_balance), account_equity=float(account_equity),
                live_group_context=live_group_context, context_brake_enabled=context_brake_enabled)
        # Chart entries have only the opening four-minute window. Consider them
        # first there; preserve legacy order/keys and the one shared cycle cap.
        legacy_actionable_count = len(actionable)
        legacy_top_score = max((float(item.get("runtime_total_score") or item.get("total_score") or 0)
                                for item in actionable), default=0.0)
        buy_routes = []
        chart_services = {service.strategy_instance_id: service for service in self._strategy_buy_services(chart=True)}
        buy_routes.extend((item, chart_services[item["engine_id"]]) for item in chart_entries
                          if item["engine_id"] in chart_services)
        registry = getattr(self.client, "_strategy_registry", None)
        legacy_enabled = (not registry or registry.get("enabled") is not True or
                          any(item.id == LEGACY and item.new_buys for item in resolve_instances(registry)))
        if legacy_enabled:
            buy_routes.extend((item, self.execution_service) for item in actionable)
        # Existing preclose plans bind a single legacy decision identity. A future
        # adapter must explicitly implement per-instance preclose before using it.
        if not preclose_snapshot_active:
            for service in self._strategy_buy_services(chart=False):
                if service.strategy_instance_id == LEGACY:
                    continue
                buy_routes.extend(({**item, "engine_id": service.strategy_instance_id}, service)
                                  for item in actionable if not service.strategy_instance.entry_block(item))
        if stop_requested_before_orders:
            buy_routes = []
            actionable = []
        else:
            actionable = [item for item, _service in buy_routes]
        candidates.extend(chart_entries)
        preclose_counts = _preclose_readiness_counts(candidates)
        pattern_distribution = _count_by_key(candidates, "pattern_name", default="NONE")
        trade_setup_distribution = _count_by_key(
            [
                {
                    "trade_setup": str((item.get("trade_plan") or {}).get("trade_setup") or "none"),
                }
                for item in candidates
            ],
            "trade_setup",
            default="none",
        )

        buy_actions: list[dict[str, Any]] = []
        skipped_buys: list[dict[str, Any]] = list(chart_skipped)
        actionable_top_score = legacy_top_score
        actionable_market_risk_off_score = max(
            (float(item.get("market_risk_off_score") or 0.0) for item in actionable),
            default=0.0,
        )
        actionable_group_breadth_weakness_score = max(
            (float(item.get("group_breadth_weakness_score") or 0.0) for item in actionable),
            default=0.0,
        )
        actionable_context_weakening_score = max(
            (float(item.get("effective_context_weakening_score") or item.get("context_weakening_score") or 0.0) for item in actionable),
            default=0.0,
        )
        capital_profile = self.risk_service.build_capital_profile(
            account_equity=float(account_equity),
            available_cash=float(cash_balance),
        )
        market_regime = self.risk_service.assess_market_regime(
            actionable_candidates_count=legacy_actionable_count,
            top_candidate_score=actionable_top_score,
            consecutive_stop_losses=self.execution_service._consecutive_stop_loss_count(),
            daily_realized_pnl=self.order_store.realized_pnl_today(),
            daily_loss_limit=capital_profile.daily_loss_limit,
            capital_deployment_profile=capital_deployment_profile,
            capital_profile_name=capital_profile.name,
            market_risk_off_score=actionable_market_risk_off_score,
            group_breadth_weakness_score=actionable_group_breadth_weakness_score,
            context_weakening_score=actionable_context_weakening_score,
        )
        cycle_buy_cap = _effective_cycle_buy_cap(
            configured_cycle_cap=int(
                self.execution_service.config.max_new_buys_per_cycle
            ),
            market_regime_cycle_cap=int(market_regime.max_new_buys_per_cycle),
            gateway_cycle_cap=execution_limits.get("max_new_buys_per_cycle"),
            capital_deployment_profile=capital_deployment_profile,
            capital_profile_name=capital_profile.name,
            preclose_snapshot_active=preclose_snapshot_active,
        )
        chart_cycle_cap = self.risk_service.assess_market_regime(
            actionable_candidates_count=len(chart_entries), top_candidate_score=0,
            consecutive_stop_losses=self.execution_service._consecutive_stop_loss_count(),
            daily_realized_pnl=self.order_store.realized_pnl_today(),
            daily_loss_limit=capital_profile.daily_loss_limit,
            capital_deployment_profile=capital_deployment_profile,
            capital_profile_name=capital_profile.name,
            market_risk_off_score=actionable_market_risk_off_score,
            group_breadth_weakness_score=actionable_group_breadth_weakness_score,
            context_weakening_score=actionable_context_weakening_score,
        ).max_new_buys_per_cycle if chart_entries else 0
        preclose_remaining_attempts = DEFAULT_MAX_SELECTED
        if preclose_snapshot_active:
            preclose_remaining_attempts = max(
                0,
                DEFAULT_MAX_SELECTED - len(attempted_preclose_codes),
            )
            cycle_buy_cap = min(
                cycle_buy_cap,
                preclose_remaining_attempts,
            )
        deployed_capital_for_trace = (
            float(
                strategy_capital_policy.get("strategy_deployed_capital_krw")
                or 0.0
            )
            if mode == "real"
            else sum(
                float(max(0, _safe_int(pos.get("qty"), 0)))
                * float(_safe_number(pos.get("avg_price"), 4) or 0.0)
                for pos in list(positions_before_cycle or [])
            )
        )
        investment_ratio_for_trace = (
            deployed_capital_for_trace / float(account_equity)
            if float(account_equity or 0.0) > 0
            else None
        )
        capital_deployment_trace = _capital_deployment_trace(
            capital_profile=capital_profile,
            capital_deployment_profile=capital_deployment_profile,
            actionable_count=len(actionable),
            actionable_top_score=actionable_top_score,
            market_regime=market_regime,
            cycle_buy_cap=cycle_buy_cap,
            current_investment_ratio=investment_ratio_for_trace,
        )
        preclose_order_attempt_codes: list[str] = []
        preclose_order_attempt_groups: list[str] = []
        reserved_buy_count = 0
        chart_reserved_buy_count = 0
        for item, entry_service in buy_routes:
            if cycle_new_buys_paused:
                skipped_buys.append(
                    {
                        "code": str(item.get("code") or "").upper(),
                        "reason": new_buy_block_reason or "New buys are paused.",
                    }
                )
                continue
            if self._stop_requested_since(cycle_started_at):
                skipped_buys.append(
                    {
                        "code": str(item.get("code") or "").upper(),
                        "reason": "Stop requested before live buy submit.",
                    }
                )
                break
            if not runtime_consumers_ready:
                skipped_buys.append(
                    {
                        "code": str(item.get("code") or "").upper(),
                        "reason": "runtime_parameter_consumers_not_ready",
                    }
                )
                continue
            if cycle_buy_cap <= 0:
                skipped_buys.append({"code": str(item.get("code") or "").upper(), "reason": market_regime.reason})
                continue
            if entry_service.is_chart_strategy and chart_reserved_buy_count >= chart_cycle_cap:
                skipped_buys.append({"code": item["code"], "engine_id": entry_service.strategy_instance_id,
                                     "reason": "chart_risk_cycle_limit"})
                continue
            code = str(item.get("code") or "").upper()
            if mode == "real" and not live_sync_ok_for_trading:
                skipped_buys.append({"code": code, "reason": sync_error or "Live account synchronization is incomplete."})
                continue
            if mode == "real" and price_sources.get(code) != "live":
                skipped_buys.append({"code": code, "reason": "Live quote is required for real trading."})
                continue
            current_price = price_map.get(code)
            if current_price is None or current_price <= 0:
                skipped_buys.append({"code": code, "reason": "Current price is unavailable."})
                continue
            positions = self.position_service.list_positions()
            item_group = str(item.get("group_key") or "")
            current_group_count = sum(1 for pos in positions if str(pos.get("group_key") or "") == item_group)
            current_group_count += self._pending_buy_group_count(group_key=item_group)
            if preclose_snapshot_active:
                if len(preclose_order_attempt_codes) >= preclose_remaining_attempts:
                    break
                preclose_order_attempt_codes.append(code)
                _, attempt_group = _preclose_attempt_identity(item)
                preclose_order_attempt_groups.append(attempt_group)
                if preclose_decision is not None:
                    durable_attempt_codes = list(
                        dict.fromkeys(
                            list(attempted_preclose_codes)
                            + list(preclose_order_attempt_codes)
                        )
                    )
                    durable_attempt_groups = list(
                        dict.fromkeys(
                            list(attempted_preclose_groups)
                            + list(preclose_order_attempt_groups)
                        )
                    )
                    preclose_decision = {
                        **preclose_decision,
                        "order_attempt_codes": durable_attempt_codes,
                        "order_attempt_groups": durable_attempt_groups,
                        "order_attempt_count": len(durable_attempt_codes),
                        "orders_allowed": bool(
                            preclose_decision.get("orders_allowed")
                            and len(durable_attempt_codes) < DEFAULT_MAX_SELECTED
                        ),
                        "last_order_attempt_at": _now_iso(),
                    }
                    save_preclose_rerank_decision(preclose_decision)
                    self._save_state_patch(preclose_rerank=preclose_decision)
            result = entry_service.evaluate_and_buy(
                candidate=self._candidate_namespace(item),
                available_cash=float(cash_balance),
                account_equity=float(account_equity),
                current_price=float(current_price),
                current_group_count=current_group_count,
                snapshot_age_minutes=(
                    _age_minutes(item.get("snapshot_scanned_at"))
                    if entry_service.is_chart_strategy else snapshot_age_minutes
                ),
                actionable_candidates_count=(len(chart_entries) if entry_service.is_chart_strategy
                                             else legacy_actionable_count),
                top_candidate_score=0 if entry_service.is_chart_strategy else legacy_top_score,
                now=_now_kst(),
                capital_deployment_profile=capital_deployment_profile,
                minimum_order_notional=minimum_order_notional_krw,
                use_regime_minimum_order_notional=(
                    str(execution_limits.get("execution_mode") or "").lower() == "general"
                ),
                max_order_qty=gateway_max_order_qty,
                max_order_value=gateway_max_order_value,
                pilot_arm_nonce=str(os.getenv("KIWOOM_REST_PILOT_ARM_NONCE") or "").strip() or None,
                ctx_enabled=bool(context_brake_enabled),
                ctx_entry_allowed=bool(
                    context_brake_enabled
                    and item.get("actionable")
                    and str(item.get("runtime_execution_status") or "") == "now"
                ),
                strategy_planning_capital=(
                    strategy_capital_policy.get(
                        "strategy_planning_capital_krw"
                    )
                    if mode == "real"
                    else None
                ),
                strategy_deployed_capital=(
                    strategy_capital_policy.get(
                        "strategy_deployed_capital_krw"
                    )
                    if mode == "real"
                    else None
                ),
                strategy_shortterm_deployed_capital=(
                    strategy_capital_policy.get("shortterm_deployed_capital_krw")
                    if mode == "real" else None
                ),
                strategy_remaining_capital=(
                    strategy_capital_policy.get(
                        "strategy_remaining_capital_krw"
                    )
                    if mode == "real"
                    else None
                ),
                strategy_remaining_stop_floor=(
                    strategy_capital_policy.get(
                        "stop_new_buys_at_or_below_krw"
                    )
                    if mode == "real"
                    else None
                ),
            )
            if entry_service.strategy_instance_id:
                result["engine_id"] = entry_service.strategy_instance_id
            reservation_notional = 0.0
            if bool(result.get("ok")) or bool(result.get("fill_pending")):
                reserved_buy_count += 1
                if entry_service.is_chart_strategy:
                    chart_reserved_buy_count += 1
                reservation_notional = max(
                    0.0,
                    float(result.get("qty") or 0.0)
                    * float(result.get("price") or current_price),
                )
            if mode == "real" and reservation_notional > 0.0:
                before_capital = dict(strategy_capital_policy)
                strategy_capital_policy = _reserve_strategy_capital_for_cycle(
                    strategy_capital_policy,
                    reserved_notional_krw=reservation_notional,
                )
                cash_balance = float(
                    strategy_capital_policy.get("executable_cash_krw") or 0.0
                )
                result["strategy_capital_before"] = before_capital
                result["strategy_capital_after"] = dict(
                    strategy_capital_policy
                )
                if not bool(strategy_capital_policy.get("new_buys_allowed")):
                    cycle_new_buys_paused = True
                    new_buy_block_reason = str(
                        strategy_capital_policy.get("block_reason")
                        or "strategy_capital_policy_invalid"
                    )
            if result.get("ok"):
                buy_actions.append(result)
                if mode != "real":
                    cash_balance += float(result.get("cash_delta") or 0.0)
            else:
                skipped_buys.append(
                    {
                        "code": code,
                        "reason": str(result.get("reason") or "Buy blocked."),
                        "blockers": list(result.get("blockers") or []),
                    }
                )

            if reserved_buy_count >= cycle_buy_cap:
                break

        if not runtime_consumers_ready and not cycle_new_buys_paused:
            cycle_new_buys_paused = True
            new_buy_block_reason = (
                "runtime_parameter_consumers_not_ready"
            )

        if preclose_snapshot_active and preclose_decision is not None and preclose_order_attempt_codes:
            previous_attempt_codes = [
                str(code or "").strip().upper()
                for code in list(preclose_decision.get("order_attempt_codes") or [])
                if str(code or "").strip()
            ]
            attempt_codes = list(dict.fromkeys(previous_attempt_codes + preclose_order_attempt_codes))
            selected_codes = {
                str(row.get("code") or "").strip().upper()
                for row in list(preclose_decision.get("candidates") or [])
                if isinstance(row, dict) and bool(row.get("preclose_selected"))
            }
            order_ids = [
                str(value)
                for value in list(preclose_decision.get("order_ids") or [])
                if str(value or "").strip()
            ]
            for result in buy_actions:
                order_id = result.get("order_id") or result.get("order_no") or result.get("broker_order_id")
                if order_id is not None and str(order_id).strip():
                    order_ids.append(str(order_id).strip())
            preclose_decision = {
                **preclose_decision,
                "order_attempt_codes": attempt_codes,
                "order_attempt_count": len(attempt_codes),
                "order_accepted_count": int(preclose_decision.get("order_accepted_count") or 0) + len(buy_actions),
                "order_ids": list(dict.fromkeys(order_ids)),
                "orders_allowed": bool(
                    str(preclose_decision.get("status") or "") == "ready"
                    and any(code not in set(attempt_codes) for code in selected_codes)
                ),
                "last_order_attempt_at": _now_iso(),
            }
            save_preclose_rerank_decision(preclose_decision)
            self._save_state_patch(preclose_rerank=preclose_decision)

        pending_orders = self.order_store.list_pending(200)
        if mode == "real" and (buy_actions or sell_actions or pending_orders):
            account_snapshot = self._refresh_account_for_loop(force=True)
            account_cash_ready = isinstance(account_snapshot, dict) and account_snapshot.get("orderable_cash") is not None
            sync_status = (
                "account_only"
                if account_cash_ready
                else ("account_cash_snapshot_missing" if account_snapshot is not None else "account_sync_failed")
            )
            if isinstance(account_snapshot, dict):
                sync_error = str(account_snapshot.get("last_error") or "") or None
                if not account_cash_ready:
                    sync_error = sync_error or "Live account cash snapshot is incomplete: orderable_cash."
                    live_sync_ok_for_trading = False
                if str(account_snapshot.get("auth_status") or "") == "ready" and account_cash_ready:
                    holdings_sync = self._maybe_sync_positions_from_live_account(force=True)
                    sync_resolution = _resolve_cycle_live_sync_result(
                        self.state_store.load(),
                        holdings_sync,
                        fallback_status=sync_status,
                        fallback_error=sync_error,
                        failure_error="Holdings sync failed.",
                    )
                    sync_status = str(sync_resolution["status"] or sync_status)
                    sync_error = sync_resolution["error"]

        if mode == "paper":
            self._save_state_patch(paper_cash_balance=round(float(cash_balance), 4))

        current_positions = self.position_service.list_positions()
        if mode == "real":
            final_broker_orderable_cash = (
                self._available_cash_from_account(account_snapshot)
                if isinstance(account_snapshot, dict)
                and account_snapshot.get("orderable_cash") is not None
                else float(
                    strategy_capital_policy.get("broker_orderable_cash_krw")
                    or 0.0
                )
            )
            strategy_capital_policy = _strategy_capital_policy_trace(
                mode=mode,
                positions=current_positions,
                pending_orders=pending_orders,
                broker_orderable_cash_krw=final_broker_orderable_cash,
            )
        today_prefix = _now_kst().date().isoformat()
        orders_today = _safe_list_orders_for_date(self.order_store, today_prefix)
        regime_name = str(market_regime.name or "defensive")
        daily_buy_target_krw = float(market_regime.daily_new_buy_target_krw)
        daily_buy_cap_krw = float(market_regime.daily_new_buy_cap_krw)
        daily_buy_usage = daily_buy_budget_usage_today(orders_today, now=_now_kst())
        daily_buy_budget = {
            "policy_version": "shared-daily-new-buy-budget-v1",
            "regime_name": regime_name,
            "target_krw": round(max(0.0, daily_buy_target_krw), 4),
            "cap_krw": round(max(0.0, daily_buy_cap_krw), 4),
            "filled_krw": daily_buy_usage["filled_krw"],
            "reserved_krw": daily_buy_usage["reserved_krw"],
            "committed_krw": daily_buy_usage["committed_krw"],
            "remaining_krw": round(
                max(0.0, daily_buy_cap_krw - daily_buy_usage["committed_krw"]),
                4,
            ),
            "shared_scopes": ["shortterm", "longterm"],
            "target_is_mandatory": False,
            "reason": str(market_regime.reason or "No fresh cycle regime; defensive budget is used."),
        }
        position_management_metrics = _position_management_metrics(
            positions=current_positions,
            orders_today=orders_today,
            account_equity=float(account_equity),
            now=_now_kst(),
        )

        price_source_counts: dict[str, int] = {}
        for source in price_sources.values():
            price_source_counts[source] = price_source_counts.get(source, 0) + 1

        cycle_count = int(state.get("cycle_count", 0) or 0) + 1
        final_state = "RUNNING"
        pause_reason = None
        stop_requested = self._stop_requested_since(cycle_started_at)
        if stop_requested:
            final_state = "STOPPED"
            pause_reason = None
        elif not buy_window_open:
            final_state = "PAUSED"
            pause_reason = buy_gate_reason
        elif mode == "real" and sync_status in {"account_sync_failed", "holdings_sync_failed"}:
            final_state = "PAUSED"
            pause_reason = sync_error or "Live account synchronization is incomplete."

        summary = {
            "ran": True,
            "cycle_at": _now_iso(),
            "mode": mode,
            "engine_state": final_state,
            "candidate_count": len(candidates),
            "actionable_count": len(actionable),
            "chart_entry_input_error": chart_entry_error,
            **preclose_counts,
            "tracked_codes": len(price_map),
            "live_watch_codes": live_price_codes,
            "live_watch_count": len(live_price_codes),
            "context_feed_status": context_feed["status"],
            "context_feed_reason": context_feed["reason"],
            "context_brake_enabled": context_brake_enabled,
            "context_watch_count": context_feed["code_count"],
            "context_live_count": context_feed["live_count"],
            "context_required_count": int(context_feed.get("required_count", 0) or 0),
            "context_required_live_count": int(context_feed.get("required_live_count", 0) or 0),
            "context_required_missing_count": int(context_feed.get("required_missing_count", 0) or 0),
            "context_optional_missing_count": int(context_feed.get("optional_missing_count", 0) or 0),
            "context_optional_live_coverage_pct": _safe_number(
                context_feed.get("optional_live_coverage_pct"),
                2,
            ),
            "live_group_signal_counts": _count_by_key(
                [{"group_live_signal": item.get("group_live_signal") or "NONE"} for item in candidates],
                "group_live_signal",
                default="NONE",
            ),
            "live_group_history_codes": live_price_history["tracked_codes"],
            "price_source_counts": price_source_counts,
            "price_errors": price_errors[:10],
            "buy_actions": buy_actions,
            "sell_actions": sell_actions,
            "skipped_buys": skipped_buys[:20],
            "pattern_distribution": pattern_distribution,
            "trade_setup_distribution": trade_setup_distribution,
            "pending_orders": len(pending_orders),
            "positions_open": len(current_positions),
            "position_management_metrics": position_management_metrics,
            "paper_cash_balance": round(float(cash_balance), 4) if mode == "paper" else None,
            "live_sync_status": sync_status,
            "live_sync_error": sync_error,
            "snapshot_built_at": snapshot_built_at,
            "snapshot_age_minutes": _safe_number(snapshot_age_minutes, 3),
            "snapshot_refresh_due": bool(snapshot_age_minutes is not None and snapshot_age_minutes >= float(_SNAPSHOT_REFRESH_MINUTES)),
            "pending_weights_apply": pending_weights_apply,
            "weight_state_remediation": weight_state_remediation,
            "cycle_scan_refresh": cycle_scan_refresh,
            "cycle_scan_refresh_attempted": bool(cycle_scan_refresh.get("attempted")),
            "buy_window_open": buy_window_open,
            "buy_gate_reason": buy_gate_reason,
            "pause_reason": pause_reason,
            "stop_requested_during_cycle": bool(stop_requested),
            "new_buys_paused": cycle_new_buys_paused,
            "new_buy_block_reason": new_buy_block_reason or None,
            "preclose_snapshot_buy_blocked": bool(preclose_snapshot_buy_block_reason),
            "preclose_snapshot_buy_block_reason": preclose_snapshot_buy_block_reason,
            "max_new_buys_per_cycle": int(self.execution_service.config.max_new_buys_per_cycle),
            "market_regime": {
                "name": market_regime.name,
                "target_investment_ratio": round(float(market_regime.target_investment_ratio), 4),
                "target_position_count": int(market_regime.target_position_count),
                "max_new_buys_per_cycle": int(market_regime.max_new_buys_per_cycle),
                "allow_new_buys": bool(market_regime.allow_new_buys),
                "reason": market_regime.reason,
                "daily_new_buy_target_krw": round(float(market_regime.daily_new_buy_target_krw), 4),
                "daily_new_buy_cap_krw": round(float(market_regime.daily_new_buy_cap_krw), 4),
                "effective_minimum_order_notional_krw": round(
                    float(market_regime.effective_minimum_order_notional_krw),
                    4,
                ),
                "market_risk_off_score": round(
                    actionable_market_risk_off_score,
                    4,
                ),
                "group_breadth_weakness_score": round(
                    actionable_group_breadth_weakness_score,
                    4,
                ),
                "context_weakening_score": round(
                    actionable_context_weakening_score,
                    4,
                ),
            },
            "daily_buy_budget": daily_buy_budget,
            "capital_deployment_trace": capital_deployment_trace,
            "strategy_capital_policy": strategy_capital_policy,
            "cycle_buy_cap": cycle_buy_cap,
            "preclose_rerank": (
                {
                    "decision_id": preclose_decision.get("decision_id"),
                    "status": preclose_decision.get("status"),
                    "universe_count": preclose_decision.get("universe_count"),
                    "price_coverage_pct": preclose_decision.get("price_coverage_pct"),
                    "selected_count": preclose_decision.get("selected_count"),
                    "order_attempt_count": preclose_decision.get("order_attempt_count"),
                    "order_accepted_count": preclose_decision.get("order_accepted_count"),
                    "orders_allowed": preclose_decision.get("orders_allowed"),
                    "blockers": list(preclose_decision.get("blockers") or []),
                }
                if preclose_decision is not None
                else None
            ),
        }
        if stop_requested:
            self.execution_service.stop()
        self._set_engine_state(final_state)
        self._save_state_patch(
            cycle_count=cycle_count,
            last_cycle_at=summary["cycle_at"],
            last_cycle_status="OK",
            last_cycle_error=None,
            last_cycle_summary=summary,
            last_price_sources=price_source_counts,
            last_price_errors=price_errors[:10],
            last_actions=(sell_actions + buy_actions)[-20:],
            pending_orders_count=len(pending_orders),
            positions_open=len(current_positions),
            account_snapshot=account_snapshot if isinstance(account_snapshot, dict) else state.get("account_snapshot"),
            strategy_capital_policy=strategy_capital_policy,
            last_live_sync_status=sync_status,
            last_live_sync_error=sync_error,
            last_snapshot_refresh_due=summary["snapshot_refresh_due"],
            pause_reason=pause_reason,
            candidate_snapshot=candidate_snapshot,
            live_watch_set={
                **context_watch_set,
                "generated_at": summary["cycle_at"],
                "feed_status": context_feed["status"],
                "feed_reason": context_feed["reason"],
                "live_count": context_feed["live_count"],
                "covered_count": context_feed["covered_count"],
                "required_count": int(context_feed.get("required_count", 0) or 0),
                "required_live_count": int(context_feed.get("required_live_count", 0) or 0),
                "required_missing_count": int(context_feed.get("required_missing_count", 0) or 0),
                "optional_missing_count": int(context_feed.get("optional_missing_count", 0) or 0),
                "optional_live_coverage_pct": _safe_number(
                    context_feed.get("optional_live_coverage_pct"),
                    2,
                ),
                "optional_live_coverage_min_pct": _safe_number(
                    context_feed.get("optional_live_coverage_min_pct"),
                    2,
                ),
            },
        )
        append_jsonl_debug(
            "autotrade_loop",
            "cycle_ok",
            {
                "mode": mode,
                "candidate_count": len(candidates),
                "actionable_count": len(actionable),
                "preclose_ready_count": preclose_counts["preclose_ready_count"],
                "preclose_ready_actionable_count": preclose_counts["preclose_ready_actionable_count"],
                "buy_actions": len(buy_actions),
                "sell_actions": len(sell_actions),
                "pending_orders": len(pending_orders),
                "positions_open": len(current_positions),
                "engine_state": final_state,
                "context_brake_enabled": context_brake_enabled,
                "market_regime": {
                    "name": market_regime.name,
                    "target_investment_ratio": round(float(market_regime.target_investment_ratio), 4),
                    "target_position_count": int(market_regime.target_position_count),
                    "max_new_buys_per_cycle": int(market_regime.max_new_buys_per_cycle),
                    "allow_new_buys": bool(market_regime.allow_new_buys),
                    "reason": market_regime.reason,
                    "market_risk_off_score": round(
                        actionable_market_risk_off_score,
                        4,
                    ),
                    "group_breadth_weakness_score": round(
                        actionable_group_breadth_weakness_score,
                        4,
                    ),
                    "context_weakening_score": round(
                        actionable_context_weakening_score,
                        4,
                    ),
                },
                "capital_deployment_trace": capital_deployment_trace,
                "cycle_buy_cap": cycle_buy_cap,
                "stop_requested_during_cycle": bool(stop_requested),
                "new_buys_paused": cycle_new_buys_paused,
                "new_buy_block_reason": new_buy_block_reason or None,
                "live_sync_status": sync_status,
                "live_sync_error": sync_error,
                "top_patterns": dict(list(pattern_distribution.items())[:5]),
                "top_trade_setups": dict(list(trade_setup_distribution.items())[:5]),
            },
        )
        skipped_buy_reason_counts: dict[str, int] = {}
        for skipped in skipped_buys:
            reason = str(skipped.get("reason") or "unknown")
            skipped_buy_reason_counts[reason] = skipped_buy_reason_counts.get(reason, 0) + 1
        append_jsonl_debug(
            "autotrade_decision",
            "cycle_summary",
            {
                "mode": mode,
                "engine_state": final_state,
                "buy_window_open": buy_window_open,
                "buy_gate_reason": buy_gate_reason,
                "actionable_count": len(actionable),
                "pending_orders": len(pending_orders),
                "positions_open": len(current_positions),
                "market_regime": {
                    "name": market_regime.name,
                    "target_investment_ratio": round(float(market_regime.target_investment_ratio), 4),
                    "target_position_count": int(market_regime.target_position_count),
                    "max_new_buys_per_cycle": int(market_regime.max_new_buys_per_cycle),
                    "allow_new_buys": bool(market_regime.allow_new_buys),
                    "reason": market_regime.reason,
                },
                "capital_deployment_trace": capital_deployment_trace,
                "cycle_buy_cap": cycle_buy_cap,
                "stop_requested_during_cycle": bool(stop_requested),
                "new_buys_paused": cycle_new_buys_paused,
                "new_buy_block_reason": new_buy_block_reason or None,
                "live_sync_status": sync_status,
                "live_sync_error": sync_error,
                "pattern_distribution": pattern_distribution,
                "trade_setup_distribution": trade_setup_distribution,
                "preclose_counts": preclose_counts,
                "buy_action_count": len(buy_actions),
                "sell_action_count": len(sell_actions),
                "skipped_buy_reason_counts": skipped_buy_reason_counts,
                "actionable_codes": [str(item.get("code") or "") for item in actionable[:5]],
            },
        )
        if buy_actions or sell_actions:
            append_jsonl_debug(
                "autotrade_decision",
                "cycle_order_actions",
                {
                    "buy_actions": buy_actions[:20],
                    "sell_actions": sell_actions[:20],
                },
            )
        return summary

    def _normalize_autotrade_mode(self, mode: str | None) -> str:
        normalized = str(mode or "real").strip().lower()
        if normalized == "paper":
            return "real"
        if normalized != "real":
            raise ValueError(f"Unsupported autotrade mode: {mode}")
        return normalized

    def _resolve_runtime_account_no(self) -> str | None:
        account_hint, _, _ = self._load_account_credentials()
        if not self.client.is_connected():
            return None
        accounts = self.client.get_account_numbers()
        return self._resolve_account_from_hint(account_hint, accounts)

    def _longterm_buy_readiness_matches(
        self,
        intent: KiwoomRestOrderIntent | None,
        *,
        account_payload: dict[str, Any],
        state: dict[str, Any],
    ) -> bool:
        if not isinstance(intent, KiwoomRestOrderIntent) or intent.side != "buy":
            return False
        checker = getattr(getattr(self, "client", None), "longterm_buy_readiness_matches", None)
        if not callable(checker):
            return False
        try:
            if not self._runtime_parameter_consumers_current(state):
                return False
            profile = lane_profile(_load_current_runtime_parameter_profile(), "longterm")
            resolved_intent = replace(intent, account_no=str(account_payload.get("resolved_account_no") or "").strip())
            return checker(resolved_intent, profile_id=str(profile.get("profile_id") or "")) is True
        except (OSError, TypeError, ValueError):
            return False

    def _build_autotrade_readiness(
        self,
        *,
        target_mode: str | None = None,
        account_payload: dict[str, Any] | None = None,
        order_side: str = "buy",
        candidate_snapshot: dict[str, Any] | None = None,
        buy_window_open: bool | None = None,
        order_intent: KiwoomRestOrderIntent | None = None,
    ) -> dict[str, Any]:
        mode = self._normalize_autotrade_mode(target_mode or self.state_store.load().get("mode", "real"))
        side = str(order_side or "buy").strip().lower()
        state = self.state_store.load()
        if isinstance(account_payload, dict):
            overview = dict(account_payload)
        else:
            live_auth = self.get_account_auth_status()
            overview = self._merge_current_auth_with_snapshot(live_auth, account_payload)
        blockers: list[str] = []
        current_candidate_snapshot = dict(candidate_snapshot) if isinstance(candidate_snapshot, dict) else None
        effective_buy_window_open = buy_window_open
        if effective_buy_window_open is None:
            try:
                effective_buy_window_open, _buy_gate_reason = self._buy_window_status()
            except Exception:
                effective_buy_window_open, _buy_gate_reason = True, None
        else:
            _buy_gate_reason = None
        scan_fresh = True
        scan_reason = None
        reference_snapshot_ready = False
        reference_snapshot_reason = None

        execution_source = self._execution_provider_source()
        allowed_backend_names = {"real"}
        if execution_source == "kiwoom_rest":
            allowed_backend_names.add("kiwoom_rest_execution")
        backend_name = str(overview.get("backend") or "").strip().lower()
        if backend_name not in allowed_backend_names:
            blockers.append("Kiwoom real backend is unavailable in this runtime.")
        if not bool(overview.get("connected")):
            blockers.append("Kiwoom login is required.")
        if mode == "real" and not bool(overview.get("primary_connected", overview.get("connected"))):
            blockers.append("Kiwoom primary order/API session is not connected.")
        server_mode = str(overview.get("server_mode") or "")
        if server_mode == "simulation":
            blockers.append(_SIMULATION_SERVER_MESSAGE)
        elif server_mode != "real":
            blockers.append("A live server session is required for real trading.")
        if not str(overview.get("resolved_account_no") or "").strip():
            blockers.append("A resolved Kiwoom account number is required.")
        if self._account_password_required() and not bool(overview.get("password_configured")):
            blockers.append("A 4-digit account password must be provided first.")
        if str(overview.get("auth_status") or "") != "ready":
            blockers.append("Account overview/authentication is not ready yet.")
        if not bool(overview.get("financial_snapshot_ready")):
            blockers.append("Account financial snapshot is incomplete.")
        if mode == "real":
            if execution_source in {"external_session_gateway", "kiwoom_rest"}:
                gateway_status = self.get_gateway_status()
                gateway_capabilities = gateway_status.get("capabilities") if isinstance(gateway_status.get("capabilities"), dict) else {}
                if not bool(gateway_status.get("connected")):
                    blockers.append("Kiwoom execution provider is not connected.")
                required_capability = {
                    "buy": "buy_submit",
                    "sell": "sell_submit",
                    "cancel": "order_cancel",
                    "cancel_buy": "order_cancel",
                    "cancel_sell": "order_cancel",
                }.get(side, "buy_submit")
                capability_ready = bool(gateway_capabilities.get(required_capability))
                if not capability_ready and required_capability in {"buy_submit", "sell_submit"}:
                    capability_ready = bool(gateway_capabilities.get("order_submit"))
                if not capability_ready:
                    if execution_source == "external_session_gateway" and required_capability in {"buy_submit", "sell_submit"}:
                        blockers.append("External Kiwoom Gateway live order submission is not enabled.")
                    else:
                        blockers.append(f"Kiwoom execution provider capability {required_capability} is not enabled.")
            if _auto_prepare_paused():
                blockers.append(f"Real autotrade is paused by {_auto_prepare_pause_path()}.")
            if side == "buy":
                if current_candidate_snapshot is None:
                    current_candidate_snapshot = self._load_candidate_snapshot(limit=100, force=False)
                scan_fresh, scan_reason, _scan_age = _scan_freshness_reason((current_candidate_snapshot or {}).get("scanned_at"))
                reference_snapshot_ready, reference_snapshot_reason = _reference_snapshot_start_ready(
                    (current_candidate_snapshot or {}).get("scanned_at")
                )
                if not scan_fresh and scan_reason:
                    longterm_plan_ready = self._longterm_buy_readiness_matches(
                        order_intent, account_payload=overview, state=state
                    )
                    if not longterm_plan_ready and not (effective_buy_window_open is False and reference_snapshot_ready):
                        blockers.append(scan_reason)
            sync_context = _normalized_live_sync_context(state)
            last_live_sync_status = str(sync_context.get("status") or "").upper()
            last_live_sync_at = str(sync_context.get("at") or "").strip()
            last_live_sync_error = str(sync_context.get("error") or "").strip()
            if last_live_sync_status == "ERROR":
                if last_live_sync_error:
                    blockers.append(f"Latest live account sync failed. {last_live_sync_error}")
                else:
                    blockers.append("Latest live account sync failed.")
            elif not last_live_sync_at:
                blockers.append("A successful live account sync is required before real trading.")
            else:
                live_sync_age = _age_minutes(last_live_sync_at)
                max_live_sync_age = (_LIVE_SYNC_MIN_INTERVAL_SEC * 2.0) / 60.0
                if live_sync_age is None or live_sync_age > max_live_sync_age:
                    blockers.append("A fresh live account sync is required before real trading.")

        live_ready = len(blockers) == 0
        return {
            "requested_mode": mode,
            "live_ready": live_ready,
            "live_blockers": blockers,
            "can_start": live_ready,
            "account": overview,
            "scan_fresh": scan_fresh,
            "scan_blocker": scan_reason,
            "reference_snapshot_ready": reference_snapshot_ready,
            "reference_snapshot_reason": reference_snapshot_reason,
        }

    def _get_broker_account_context(
        self, *, side: str = "buy", order_intent: KiwoomRestOrderIntent | None = None
    ) -> dict[str, Any]:
        overview = self._ensure_primary_ready_payload(
            self.get_account_auth_status(),
            timeout_sec=20.0,
        )
        readiness = self._build_autotrade_readiness(
            target_mode="real", account_payload=overview, order_side=side, order_intent=order_intent
        )
        blockers = list(readiness["live_blockers"])
        live_ready = bool(readiness["live_ready"])
        if str(side or "").strip().lower() == "buy":
            buys_paused, pause_reason = self._new_buys_paused_context(
                self.state_store.load()
            )
            if buys_paused:
                blockers.append(pause_reason or "new_buys_paused")
                live_ready = False
        return {
            "account_no": str(overview.get("resolved_account_no") or "").strip(),
            "live_ready": live_ready and not blockers,
            "reason": "; ".join(blockers),
        }

    def set_autotrade_mode(self, *, mode: str) -> dict[str, Any]:
        if str(mode or "").strip().lower() == "paper":
            raise ValueError("Paper autotrade mode is disabled; real mode is the only supported operator mode.")
        normalized_mode = self._normalize_autotrade_mode(mode)
        current_state = self.state_store.load()
        current_engine_state = str(current_state.get("engine_state", "STOPPED")).upper()
        if self._is_engine_active_state(current_engine_state) and normalized_mode != self._normalize_autotrade_mode(current_state.get("mode", "real")):
            raise RuntimeError("Stop the autotrade engine before changing mode.")
        self.execution_service.set_mode(normalized_mode)
        return self.get_autotrade_state()

    def set_context_brake_enabled(
        self,
        *,
        enabled: bool,
        confirm_disable: bool = False,
        source: str = "api",
    ) -> dict[str, Any]:
        current_state = self.state_store.load()
        current_engine_state = str(current_state.get("engine_state", "STOPPED")).upper()
        mode = self._normalize_autotrade_mode(current_state.get("mode", "real"))
        if not enabled and not confirm_disable:
            raise PermissionError("Disabling CTX brake requires confirm_disable=true.")
        if not enabled and mode == "real" and self._is_engine_active_state(current_engine_state):
            raise RuntimeError("Stop the real autotrade engine before disabling the CTX brake.")
        self._save_state_patch(
            context_brake_enabled=bool(enabled),
            context_brake_updated_at=_now_iso(),
            context_brake_updated_by=str(source or "api").strip()[:80] or "api",
        )
        append_jsonl_debug(
            "autotrade_loop",
            "context_brake_toggled",
            {
                "enabled": bool(enabled),
                "source": str(source or "api")[:80],
                "engine_state": current_engine_state,
                "mode": mode,
            },
        )
        return self.get_autotrade_state()

    def set_new_buys_paused(
        self,
        *,
        enabled: bool,
        reason: str = "operator_risk_exit",
        source: str = "api",
    ) -> dict[str, Any]:
        reason_text = str(reason or ("operator_risk_exit" if enabled else "operator_resume")).strip()[:160]
        source_text = str(source or "api").strip()[:80] or "api"
        updated_at = _now_iso()
        self._save_state_patch(
            new_buys_paused=bool(enabled),
            sell_only=bool(enabled),
            new_buys_paused_reason=reason_text,
            sell_only_reason=reason_text,
            new_buys_paused_updated_at=updated_at,
            new_buys_paused_updated_by=source_text,
        )
        append_jsonl_debug(
            "autotrade_loop",
            "new_buys_pause_toggled",
            {
                "enabled": bool(enabled),
                "reason": reason_text,
                "source": source_text,
            },
        )
        # This is a safety control acknowledgement, not a dashboard read.  A
        # full autotrade state build can parse the complete candidate universe
        # and delay an emergency/deploy brake long enough to time out.
        return {
            "new_buys_paused": bool(enabled),
            "sell_only": bool(enabled),
            "new_buys_paused_reason": reason_text,
            "new_buys_paused_updated_at": updated_at,
            "new_buys_paused_updated_by": source_text,
        }

    def start_autotrade(self, *, mode: str | None = None, confirm_live: bool = False) -> dict[str, Any]:
        start_lock = getattr(self, "_engine_start_lock", None)
        acquired_start_lock = False
        if start_lock is not None:
            acquired_start_lock = start_lock.acquire(blocking=False)
            if not acquired_start_lock:
                raise RuntimeError("Autotrade engine start is already in progress.")
        try:
            return self._start_autotrade_locked(mode=mode, confirm_live=confirm_live)
        finally:
            if start_lock is not None and acquired_start_lock:
                start_lock.release()

    def _start_autotrade_locked(self, *, mode: str | None = None, confirm_live: bool = False) -> dict[str, Any]:
        current_state = self.state_store.load()
        current_engine_state = str(current_state.get("engine_state", "STOPPED")).upper()
        if self._is_engine_active_state(current_engine_state):
            raise RuntimeError("Autotrade engine is already active.")

        if str(mode or "").strip().lower() == "paper":
            raise ValueError("Paper autotrade mode is disabled; real mode is the only supported operator mode.")
        requested_mode = self._normalize_autotrade_mode(mode or self.state_store.load().get("mode", "real"))
        if requested_mode == "real" and not confirm_live:
            raise PermissionError("Real autotrade start requires confirm_live=true.")
        if requested_mode == "real" and _auto_prepare_paused():
            raise RuntimeError(f"Real autotrade start is paused by {_auto_prepare_pause_path()}.")
        execution_source = self._execution_provider_source()
        if requested_mode == "real" and execution_source in {"external_session_gateway", "kiwoom_rest"}:
            provider_status = self.get_gateway_status()
            provider_capabilities = (
                provider_status.get("capabilities")
                if isinstance(provider_status.get("capabilities"), dict)
                else {}
            )
            if not bool(provider_status.get("connected")):
                if execution_source == "external_session_gateway":
                    raise RuntimeError("External Kiwoom Gateway is not connected. Run explicit Gateway connect before real autotrade start.")
                raise RuntimeError("Kiwoom REST execution provider is not connected.")
            if not bool(provider_capabilities.get("buy_submit") or provider_capabilities.get("order_submit")):
                if execution_source == "external_session_gateway":
                    raise RuntimeError("External Kiwoom Gateway live order submission is not enabled.")
                raise RuntimeError("Kiwoom REST live BUY submission is not enabled.")
        buy_window_open, buy_gate_reason = self._buy_window_status()
        current_candidate_snapshot = self._load_candidate_snapshot(limit=100, force=False)
        reference_snapshot_ready, _reference_snapshot_reason = _reference_snapshot_start_ready(
            (current_candidate_snapshot or {}).get("scanned_at")
        )
        premarket_start_window_ready = bool(
            _premarket_start_window_open(now=_now_kst()) and (
                reference_snapshot_ready
                or bool(_scan_freshness_reason((current_candidate_snapshot or {}).get("scanned_at"))[0])
            )
        )
        positions = self.position_service.list_positions()
        pending_orders = self.order_store.list_pending(200)
        has_active_work = bool(positions or pending_orders)
        if requested_mode == "real" and bool(getattr(getattr(self, "client", None), "external_session_gateway", False)):
            gateway_status = self.get_gateway_status()
            gateway_capabilities = gateway_status.get("capabilities") if isinstance(gateway_status.get("capabilities"), dict) else {}
            if not bool(gateway_status.get("connected")):
                raise RuntimeError("External Kiwoom Gateway is not connected. Run explicit Gateway connect before real autotrade start.")
            if not bool(gateway_capabilities.get("order_submit")):
                raise RuntimeError("External Kiwoom Gateway live order submission is not enabled.")

        account_payload = (
            self._account_session_for_engine_start()
            if requested_mode == "real"
            else self.get_account_auth_status()
        )
        defer_scan_refresh_for_position_management = False
        if requested_mode == "real":
            positions = self.position_service.list_positions()
            pending_orders = self.order_store.list_pending(200)
            has_active_work = bool(positions or pending_orders)
            defer_scan_refresh_for_position_management = bool(
                has_active_work
                and (
                    (not buy_window_open)
                    or bool(current_state.get("new_buys_paused"))
                )
            )
            # Outside the buy window, or while the explicit new-BUY pause is
            # engaged, a restart with existing exposure is for position/order
            # management only. Candidate optimization can launch a full scan
            # and must not delay protective monitoring behind the BUY fences.
            if not defer_scan_refresh_for_position_management:
                optimization_state = self.state_store.load()
                optimization_ready_today = _candidate_weight_state_is_ready_for_current_session(
                    optimization_state
                )
                runtime_consumers_ready = (
                    self._runtime_parameter_consumers_current(
                        optimization_state
                    )
                )
                if not optimization_ready_today or not runtime_consumers_ready:
                    optimization_result = (
                        self._auto_optimize_candidate_weights_before_start()
                    )
                    if not bool(optimization_result.get("ok")):
                        raise RuntimeError(
                            str(
                                optimization_result.get(
                                    "premarket_parameter_policy_error"
                                )
                                or optimization_result.get("error")
                                or "Runtime parameter profile is not ready."
                            )
                        )
                current_candidate_snapshot = self._load_candidate_snapshot(limit=100, force=False)
            if not defer_scan_refresh_for_position_management and not ((not buy_window_open) and premarket_start_window_ready):
                scan_refresh = self._refresh_scan_before_real_start_if_needed()
                if not scan_refresh.get("ok"):
                    reason = str(scan_refresh.get("error") or scan_refresh.get("scan_blocker") or scan_refresh.get("reason") or "Start scan refresh failed.")
                    raise RuntimeError(f"Unable to refresh candidate scan before real start: {reason}")
                current_candidate_snapshot = self._load_candidate_snapshot(limit=100, force=False)
        readiness = self._build_autotrade_readiness(
            target_mode=requested_mode,
            account_payload=account_payload,
            candidate_snapshot=current_candidate_snapshot,
            buy_window_open=buy_window_open,
        )
        if requested_mode == "real" and not readiness["live_ready"]:
            live_blockers = [str(item) for item in list(readiness.get("live_blockers") or []) if str(item).strip()]
            scan_only_blockers = bool(live_blockers) and all(_is_scan_freshness_blocker(item) for item in live_blockers)
            start_autofixable = _only_start_autofixable_blockers(live_blockers)
            if not (
                (defer_scan_refresh_for_position_management and scan_only_blockers)
                or ((not buy_window_open) and premarket_start_window_ready and start_autofixable)
            ):
                raise RuntimeError("; ".join(live_blockers))

        if (not buy_window_open) and (not has_active_work) and (not premarket_start_window_ready):
            raise RuntimeError(str(buy_gate_reason or "Autotrade start is blocked outside the buy window."))

        rest_start_latch = requested_mode == "real" and execution_source == "kiwoom_rest"
        if rest_start_latch:
            self._rest_live_start_confirmed_this_boot = True
        try:
            self.execution_service.start(requested_mode)
        except Exception:
            if rest_start_latch:
                self._rest_live_start_confirmed_this_boot = False
            raise
        self._save_state_patch(
            start_requested_at=_now_iso(),
            stop_requested_at=None,
            pause_reason=None,
            last_cycle_status="STARTING",
            last_cycle_error=None,
            pending_orders_count=len(self.order_store.list_pending(200)),
            paper_cash_balance=current_state.get("paper_cash_balance", _DEFAULT_PAPER_CASH),
            account_snapshot=account_payload if isinstance(account_payload, dict) else current_state.get("account_snapshot"),
        )
        return self.get_autotrade_state()

    def stop_autotrade(self, *, source: str = "api", reason: str = "manual_stop") -> dict[str, Any]:
        source = str(source or "api").strip()[:80] or "api"
        reason = str(reason or "manual_stop").strip()[:160] or "manual_stop"

        def stop_receipt(payload: dict[str, Any]) -> dict[str, Any]:
            engine_state = str(payload.get("engine_state") or "STOPPED").upper()
            return {
                "ok": True,
                "message": "Autotrade stop requested.",
                "engine_state": engine_state,
                "is_engine_active": self._is_engine_active_state(engine_state),
                "mode": self._normalize_autotrade_mode(payload.get("mode", "paper")),
                "stop_requested_at": payload.get("stop_requested_at"),
                "stop_requested_source": payload.get("stop_requested_source"),
                "stop_requested_reason": payload.get("stop_requested_reason"),
                "stop_warning": payload.get("stop_warning"),
                "pending_orders_count": int(payload.get("pending_orders_count", 0) or 0),
            }

        state = self.state_store.load()
        current_engine_state = str(state.get("engine_state", "STOPPED")).upper()
        # ERROR is inactive, but an explicit stop must still run the canonical
        # stop transition so deployment can confirm quiescence. Keep the error
        # evidence; stopping does not cancel or submit broker orders.
        if not self._is_engine_active_state(current_engine_state) and current_engine_state != "ERROR":
            append_jsonl_debug(
                "autotrade_loop",
                "stop_request_ignored",
                {
                    "source": source,
                    "reason": reason,
                    "engine_state": current_engine_state,
                },
            )
            return stop_receipt(state)

        pending_orders = self.order_store.list_pending(200)
        live_pending_orders = [
            row for row in pending_orders if str(row.get("broker_mode") or state.get("mode") or "").lower() == "real"
        ]
        stop_warning = None
        if live_pending_orders:
            stop_warning = "Engine stop does not cancel submitted live orders. Check working orders before leaving the console."
        stop_requested_at = _now_iso()
        self._set_engine_state(
            "STOPPING",
            stop_requested_at=stop_requested_at,
            stop_requested_source=source,
            stop_requested_reason=reason,
        )
        self.execution_service.stop()
        if self._execution_provider_source() == "kiwoom_rest":
            self._rest_live_start_confirmed_this_boot = False
        self._save_state_patch(
            stop_requested_at=stop_requested_at,
            stop_requested_source=source,
            stop_requested_reason=reason,
            last_cycle_status="STOPPED",
            pause_reason=None,
            stop_warning=stop_warning,
            pending_orders_count=len(pending_orders),
        )
        append_jsonl_debug(
            "autotrade_loop",
            "stop_requested",
            {
                "source": source,
                "reason": reason,
                "engine_state": current_engine_state,
                "stop_requested_at": stop_requested_at,
                "pending_orders_count": len(pending_orders),
                "live_pending_orders_count": len(live_pending_orders),
            },
        )
        return stop_receipt(self.state_store.load())

    def cancel_live_working_orders(
        self,
        *,
        confirm_live: bool = False,
        reason: str = "operator_cancel",
        code: str | None = None,
        side: str | None = None,
    ) -> dict[str, Any]:
        if not confirm_live:
            raise PermissionError("Live working order cancellation requires confirm_live=true.")
        state = self.state_store.load()
        mode = self._normalize_autotrade_mode(state.get("mode", "paper"))
        if mode != "real":
            raise RuntimeError("Live working order cancellation requires autotrade mode=real.")
        actions = self.execution_service.cancel_working_live_orders(reason=reason, code=code, side=side)
        pending_orders = self.order_store.list_pending(200)
        pending_orders_count = len(pending_orders)
        live_pending_orders = [
            row for row in pending_orders if str(row.get("broker_mode") or mode or "").lower() == "real"
        ]
        payload = {
            "ok": True,
            "requested_at": _now_iso(),
            "reason": reason,
            "actions": actions,
            "cancel_submitted_count": sum(1 for item in actions if str(item.get("action") or "") == "CANCEL_SUBMITTED"),
            "cancel_already_requested_count": sum(
                1 for item in actions if str(item.get("action") or "") == "CANCEL_ALREADY_REQUESTED"
            ),
            "cancel_skipped_count": sum(1 for item in actions if "SKIPPED" in str(item.get("action") or "")),
            "cancel_terminal_count": sum(1 for item in actions if str(item.get("action") or "") == "CANCEL_TERMINAL"),
            "cancel_rejected_count": sum(1 for item in actions if str(item.get("action") or "") == "CANCEL_REJECTED"),
            "working_live_orders_count": len(live_pending_orders),
        }
        self._save_state_patch(
            last_cancel_workflow_at=payload["requested_at"],
            last_cancel_workflow_reason=reason,
            last_cancel_workflow_actions=actions,
            pending_orders_count=len(pending_orders),
            working_live_orders_count=len(live_pending_orders),
        )
        return _mask_order_account_numbers(payload)

    def get_dashboard(self, *, user_id: str = "default", preview: int = 5) -> dict[str, Any]:
        snapshot_meta = get_snapshot_meta()
        snapshot = load_snapshot_json(DEFAULT_SNAPSHOT_PATH)
        bullish_preview = [_recommendation_to_dict(row) for row in get_top_recommendations(n=preview, signal_filter="bullish")]
        bearish_preview = [_recommendation_to_dict(row) for row in get_top_recommendations(n=preview, signal_filter="bearish")]
        breakdown_preview = [_recommendation_to_dict(row) for row in get_top_recommendations(n=preview, signal_filter="breakdown")]
        watchlist_items = self.watchlist_store.get_watchlist(user_id)

        return {
            "generated_at": _now_iso(),
            "user_id": user_id,
            "snapshot": {
                "scanned_at": snapshot_meta.get("scanned_at"),
                "total_scanned": snapshot_meta.get("total_items", 0),
                "signal_counts": snapshot_meta.get("signal_counts", {}),
                "weights": {
                    "rs": snapshot.weights.rs,
                    "pattern": snapshot.weights.pattern,
                    "quality": snapshot.weights.quality,
                } if snapshot else None,
                "schema_version": snapshot.schema_version if snapshot else None,
            },
            "watchlist": {
                "total": len(watchlist_items),
                "items": [
                    {"code": item.code, "name": item.name, "added_at": item.added_at}
                    for item in watchlist_items[:preview]
                ],
            },
            "recommendations": {
                "bullish": bullish_preview,
                "bearish": bearish_preview,
                "breakdown": breakdown_preview,
            },
            "meta": {
                "weight_presets": {
                    name: {"rs": weight.rs, "pattern": weight.pattern, "quality": weight.quality}
                    for name, weight in WEIGHT_PRESETS.items()
                },
                "filter_presets": list(FILTER_PRESETS.keys()),
            },
        }

    def list_autotrade_candidates(self, *, limit: int = 20, allow_live_prices: bool = False) -> list[dict[str, Any]]:
        state = self.state_store.load()
        mode = self._normalize_autotrade_mode(state.get("mode", "paper"))
        context_brake_enabled = self._context_brake_enabled_from_state(state)
        execution_limits = self._effective_execution_limits(state)
        capital_deployment_profile = str(execution_limits["capital_deployment_profile"])
        minimum_order_notional_krw = float(execution_limits["minimum_order_notional_krw"])
        candidate_snapshot = self._load_candidate_snapshot(limit=max(limit, 100), force=False)
        raw_candidates = list(candidate_snapshot.get("candidates") or [])
        snapshot_built_at = candidate_snapshot.get("built_at")
        snapshot_scanned_at = candidate_snapshot.get("scanned_at")

        account_snapshot = self._cached_account_payload()
        available_cash = self._paper_cash_balance()
        if mode == "real":
            account_snapshot = self.get_account_auth_status()
            available_cash = self._available_cash_from_account(account_snapshot)

        buy_window_open, buy_gate_reason = self._buy_window_status()
        positions = self.position_service.list_positions()
        pending_orders = self.order_store.list_pending(100)
        strategy_capital_policy = _strategy_capital_policy_trace(
            mode=mode,
            positions=positions,
            pending_orders=pending_orders,
            broker_orderable_cash_krw=available_cash,
        )
        if mode == "real":
            account_equity = float(
                strategy_capital_policy.get("strategy_planning_capital_krw")
                or 0.0
            )
            available_cash = float(
                strategy_capital_policy.get("executable_cash_krw") or 0.0
            )
        else:
            account_equity = self._account_equity(
                account_snapshot,
                cash_balance=float(available_cash),
            )
        state_watch_set = self._build_context_live_watch_set(
            candidates=raw_candidates,
            positions=positions,
            pending_orders=pending_orders,
        )
        live_price_codes = list(state_watch_set.get("codes") or [])
        price_map, price_sources, _ = self._collect_current_prices(
            mode=mode,
            candidates=raw_candidates,
            allow_live_prices=allow_live_prices and bool(live_price_codes),
            live_price_codes=live_price_codes,
        )
        self._record_context_live_prices(
            price_map=price_map,
            price_sources=price_sources,
        )
        context_feed = self._context_feed_status(
            watch_set=state_watch_set,
            price_sources=price_sources,
            snapshot_age_minutes=_age_minutes(snapshot_scanned_at),
            allow_live_prices=allow_live_prices and bool(live_price_codes) and mode == "real" and self.client.is_connected(),
        )
        live_group_context = self._build_live_group_context(
            candidates=raw_candidates,
            positions=positions,
            pending_orders=pending_orders,
            watch_set=state_watch_set,
            price_sources=price_sources,
        )
        position_by_code = {
            _normalize_symbol_code(pos.get("code")): dict(pos)
            for pos in positions
            if _normalize_symbol_code(pos.get("code"))
        }
        group_position_counts: dict[str, int] = {}
        for pos in positions:
            group_key = str(pos.get("group_key") or "")
            group_position_counts[group_key] = group_position_counts.get(group_key, 0) + 1
        pending_buy_group_counts: dict[str, int] = {}
        for row in pending_orders:
            if str(row.get("action") or "").strip().upper() != "BUY":
                continue
            group_key = str(row.get("group_key") or "").strip()
            if not group_key:
                continue
            pending_buy_group_counts[group_key] = pending_buy_group_counts.get(group_key, 0) + 1
        pending_buy_codes = {
            _normalize_symbol_code(row.get("code"))
            for row in pending_orders
            if str(row.get("action") or "").strip().upper() == "BUY" and _normalize_symbol_code(row.get("code"))
        }
        reserved_new_position_buy_slots = len(
            pending_buy_codes.difference(position_by_code)
        )
        today_key = _now_kst().date().isoformat()
        buy_count_by_code: dict[str, int] = {}
        buy_count_today_total = 0
        count_toward_limits = getattr(self.execution_service, "_counts_toward_daily_trade_limits", None)
        for row in _safe_list_recent_orders(self.order_store, 1000):
            if not is_shortterm_owned(row, include_unscoped=True):
                continue
            if not str(row.get("ts", "")).startswith(today_key):
                continue
            if str(row.get("action", "")).upper() != "BUY":
                continue
            if callable(count_toward_limits):
                if not bool(count_toward_limits(row)):
                    continue
            else:
                status = str(row.get("normalized_status") or row.get("status") or "").upper()
                metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
                if status in _NON_COUNTING_RUNTIME_ORDER_STATUSES:
                    continue
                if bool(row.get("fill_pending")):
                    pass
                elif bool(metadata.get("submitted")) or bool(metadata.get("accepted")):
                    pass
                elif metadata.get("submitted") is False:
                    continue
            buy_count_today_total += 1
            row_code = _normalize_symbol_code(row.get("code"))
            if row_code:
                buy_count_by_code[row_code] = buy_count_by_code.get(row_code, 0) + 1
        stop_loss_summary_fn = getattr(self.execution_service, "_stop_loss_summary_today", None)
        if callable(stop_loss_summary_fn):
            stop_loss_summary = stop_loss_summary_fn(now=_now_kst())
        else:
            stop_loss_summary = {
                "daily_stop_loss_count": 0,
                "recent_stop_loss_count": 0,
                "stop_loss_symbol_count": 0,
                "stop_loss_group_count": 0,
            }
        unrealized_pnl_fn = getattr(self.execution_service, "_portfolio_unrealized_pnl", None)
        runtime_context = {
            "positions": positions,
            "position_by_code": position_by_code,
            "group_position_counts": group_position_counts,
            "pending_buy_group_counts": pending_buy_group_counts,
            "pending_buy_codes": pending_buy_codes,
            "reserved_new_position_buy_slots": reserved_new_position_buy_slots,
            "daily_realized_pnl": self.order_store.realized_pnl_today(),
            "buy_count_today_total": buy_count_today_total,
            "buy_count_by_code": buy_count_by_code,
            "consecutive_stop_losses": self.execution_service._consecutive_stop_loss_count(),
            "stop_loss_summary": stop_loss_summary,
            "daily_unrealized_pnl": (
                unrealized_pnl_fn(positions)
                if callable(unrealized_pnl_fn)
                else 0.0
            ),
        }
        candidates = [
            self._decorate_candidate_for_runtime(
                item,
                mode=mode,
                available_cash=float(available_cash),
                account_equity=float(account_equity),
                price_map=price_map,
                source_by_code=price_sources,
                buy_window_open=buy_window_open,
                buy_gate_reason=buy_gate_reason,
                snapshot_built_at=snapshot_built_at,
                snapshot_scanned_at=snapshot_scanned_at,
                context_watch_set=state_watch_set,
                context_feed=context_feed,
                live_group_context=live_group_context,
                context_brake_enabled=context_brake_enabled,
                capital_deployment_profile=capital_deployment_profile,
                minimum_order_notional_krw=minimum_order_notional_krw,
                runtime_context=runtime_context,
                strategy_capital_policy=strategy_capital_policy,
            )
            for item in raw_candidates
        ]
        for candidate in candidates:
            candidate["execution_limits"] = dict(execution_limits)
            if execution_limits.get("source") == "kiwoom_rest":
                current_price = _safe_number(candidate.get("effective_current_price"), 4) or 0.0
                max_notional = float(execution_limits.get("max_buy_notional") or 0.0)
                max_qty = int(execution_limits.get("max_buy_qty") or 0)
                execution_mode = str(execution_limits.get("execution_mode") or "pilot").strip().lower()
                if max_qty <= 0 or max_notional <= 0:
                    candidate["actionable"] = False
                    candidate.setdefault("preflight_blockers", []).append(
                        f"REST {execution_mode} execution caps are unavailable."
                    )
                elif current_price > max_notional:
                    candidate["actionable"] = False
                    candidate.setdefault("preflight_blockers", []).append(
                        f"Current price exceeds the REST {execution_mode} notional cap."
                    )
        candidates.sort(
            key=lambda item: (
                item.get("watch_rank", _WATCH_LEVEL_RANK["NONE"]),
                -(1.0 if item.get("runtime_execution_status") == "now" else 0.0),
                _trade_setup_priority((item.get("trade_plan") or {}).get("trade_setup")),
                -(item.get("runtime_total_score") or item.get("total_score") or 0.0),
                -(item.get("rs_score") or 0.0),
                -(item.get("quality_score") or 0.0),
            )
        )
        return candidates[:limit]

    def get_shortterm_candidate_research_snapshot(self) -> dict[str, Any]:
        """Return the complete cached candidate snapshot without side effects."""
        state = self.state_store.load()
        snapshot = state.get("candidate_snapshot") if isinstance(state, dict) else None
        if not isinstance(snapshot, dict):
            raise ValueError("Current short-term candidate snapshot is missing.")

        raw_candidates = snapshot.get("candidates")
        if not isinstance(raw_candidates, list):
            raise ValueError("Current short-term candidate snapshot candidates are missing.")
        if any(not isinstance(row, dict) for row in raw_candidates):
            raise ValueError("Current short-term candidate snapshot contains an invalid candidate row.")

        try:
            declared_count = int(snapshot.get("candidate_count"))
        except (TypeError, ValueError) as exc:
            raise ValueError("Current short-term candidate count is missing or invalid.") from exc
        if declared_count != len(raw_candidates):
            raise ValueError("Current short-term candidate snapshot is incomplete.")

        source_universe_codes = snapshot.get("source_universe_codes")
        if not isinstance(source_universe_codes, list):
            raise ValueError("Current short-term snapshot source universe is missing.")
        normalized_source_codes = [
            _normalize_symbol_code(code) for code in source_universe_codes
        ]
        if (
            not normalized_source_codes
            or any(not re.fullmatch(r"\d{6}", code) for code in normalized_source_codes)
            or len(normalized_source_codes) != len(set(normalized_source_codes))
        ):
            raise ValueError("Current short-term snapshot source universe is invalid.")
        sorted_source_codes = sorted(normalized_source_codes)
        try:
            source_universe_count = int(snapshot.get("source_universe_count"))
            source_candidate_signal_count = int(
                snapshot.get("source_candidate_signal_count")
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("Current short-term snapshot source counts are invalid.") from exc
        expected_source_membership_fingerprint = hashlib.sha256(
            "\n".join(sorted_source_codes).encode("ascii")
        ).hexdigest()
        source_signal_counts = snapshot.get("source_signal_counts")
        if not isinstance(source_signal_counts, dict):
            raise ValueError("Current short-term snapshot signal counts are missing.")
        normalized_signal_counts: dict[str, int] = {}
        try:
            normalized_signal_counts = {
                str(key): int(value) for key, value in source_signal_counts.items()
            }
        except (TypeError, ValueError) as exc:
            raise ValueError("Current short-term snapshot signal counts are invalid.") from exc
        source_path = Path(str(snapshot.get("source_path") or "")).resolve()
        allowed_sources = {
            DEFAULT_SNAPSHOT_PATH.resolve(): "default",
            _PRECLOSE_SNAPSHOT_PATH.resolve(): "preclose_intraday",
        }
        if allowed_sources.get(source_path) != snapshot.get("source_kind"):
            raise ValueError("Current short-term snapshot source path is invalid.")
        # The canonical proof also binds every row's score inputs. A second,
        # metadata-only hash cannot validate the scanner's complete identity.
        source_meta = get_snapshot_meta(path=source_path)
        expected_source_scan_fingerprint = str(source_meta.get("scan_fingerprint") or "")
        if (
            snapshot.get("source_scan_status") != "complete"
            or snapshot.get("source_scan_complete") is not True
            or source_meta.get("rows_match_scanned_at") is not True
            or source_meta.get("scanned_at") != snapshot.get("scanned_at")
            or source_meta.get("total_items") != source_universe_count
            or source_meta.get("signal_counts") != normalized_signal_counts
            or source_meta.get("universe_codes") != sorted_source_codes
            or source_meta.get("universe_fingerprint") != expected_source_membership_fingerprint
            or not re.fullmatch(r"[0-9a-f]{64}", expected_source_scan_fingerprint)
            or source_universe_count != len(sorted_source_codes)
            or source_candidate_signal_count != declared_count
            or normalized_signal_counts.get("BULLISH_CANDIDATE", 0)
            != source_candidate_signal_count
            or snapshot.get("source_universe_membership_fingerprint")
            != expected_source_membership_fingerprint
            or snapshot.get("source_scan_fingerprint")
            != expected_source_scan_fingerprint
        ):
            raise ValueError("Current short-term snapshot lacks complete scan proof.")

        membership_codes: list[str] = []
        for row in raw_candidates:
            code = _normalize_symbol_code(row.get("code"))
            if not re.fullmatch(r"\d{6}", code):
                raise ValueError("Current short-term candidate snapshot contains an invalid code.")
            membership_codes.append(code)
        if len(set(membership_codes)) != len(membership_codes):
            raise ValueError("Current short-term candidate snapshot contains duplicate codes.")
        if not set(membership_codes).issubset(set(sorted_source_codes)):
            raise ValueError("Current short-term candidates do not match the source universe.")

        scanned_at = str(snapshot.get("scanned_at") or "").strip()
        built_at = str(snapshot.get("built_at") or "").strip()
        scan_age_minutes = _age_minutes(scanned_at)
        built_age_minutes = _age_minutes(built_at)
        if scan_age_minutes is None or built_age_minutes is None:
            raise ValueError("Current short-term candidate snapshot freshness is unknown.")
        if bool(snapshot.get("source_stale")) or scan_age_minutes > float(_REAL_SCAN_MAX_AGE_MINUTES):
            raise ValueError("Current short-term candidate snapshot is stale.")

        candidates = deepcopy(raw_candidates)

        def _fingerprint(value: Any) -> str:
            try:
                canonical = json.dumps(
                    value,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                )
            except (TypeError, ValueError) as exc:
                raise ValueError("Current short-term candidate snapshot is not canonicalizable.") from exc
            return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

        sorted_membership = sorted(membership_codes)
        membership_fingerprint = hashlib.sha256(
            "\n".join(sorted_membership).encode("ascii")
        ).hexdigest()
        candidate_payload_fingerprint = _fingerprint(candidates)
        source_identity = {
            "scanned_at": scanned_at,
            "built_at": built_at,
            "source_path": snapshot.get("source_path"),
            "source_kind": snapshot.get("source_kind"),
            "runtime_parameter_profile_fingerprint": snapshot.get(
                "runtime_parameter_profile_fingerprint"
            ),
            "daily_overlay_fingerprint": snapshot.get("daily_overlay_fingerprint"),
            "candidate_score_weights": snapshot.get("candidate_score_weights"),
            "anomaly_risk_weights": snapshot.get("anomaly_risk_weights"),
            "anomaly_risk_scoring_version": snapshot.get(
                "anomaly_risk_scoring_version"
            ),
            "candidate_payload_fingerprint": candidate_payload_fingerprint,
            "source_scan_status": snapshot.get("source_scan_status"),
            "source_scan_complete": snapshot.get("source_scan_complete") is True,
            "source_candidate_signal_count": source_candidate_signal_count,
            "source_signal_counts": normalized_signal_counts,
            "source_universe_count": source_universe_count,
            "source_universe_codes": sorted_source_codes,
            "source_universe_membership_fingerprint": (
                expected_source_membership_fingerprint
            ),
            "source_scan_fingerprint": expected_source_scan_fingerprint,
        }
        return {
            "schema": "kiwom.strategy-parameter-shortterm-candidates.v1",
            "schema_version": 1,
            "status": "complete",
            "research_only": True,
            "eligibility_scope": "current_bullish_candidate_snapshot",
            "candidate_count": len(candidates),
            "membership_codes": sorted_membership,
            "membership_fingerprint": membership_fingerprint,
            "candidate_payload_fingerprint": candidate_payload_fingerprint,
            "source_fingerprint": _fingerprint(source_identity),
            "source": source_identity,
            "freshness": {
                "status": "fresh",
                "scanned_at": scanned_at,
                "built_at": built_at,
                "scan_age_minutes": round(scan_age_minutes, 3),
                "built_age_minutes": round(built_age_minutes, 3),
                "maximum_scan_age_minutes": float(_REAL_SCAN_MAX_AGE_MINUTES),
            },
            "candidates": candidates,
            "safety": {
                "state_mutated": False,
                "broker_read_performed": False,
                "broker_write_authority": False,
                "orders_authorized": False,
                "orders_submitted": 0,
            },
        }

    def get_autotrade_control_state(self) -> dict[str, Any]:
        """Return persisted engine-control state without broker or candidate reads."""
        state = self.state_store.load()
        engine_state = str(state.get("engine_state") or "STOPPED").upper()
        paused, pause_reason = self._new_buys_paused_context(state)
        stall = _autotrade_cycle_stall_context(state)
        live_watch_set = (
            state.get("live_watch_set")
            if isinstance(state.get("live_watch_set"), dict)
            else {}
        )
        last_cycle_summary = (
            state.get("last_cycle_summary")
            if isinstance(state.get("last_cycle_summary"), dict)
            else {}
        )
        return {
            "generated_at": _now_iso(),
            "engine_state": engine_state,
            "is_engine_active": self._is_engine_active_state(engine_state),
            "mode": self._normalize_autotrade_mode(state.get("mode", "paper")),
            "last_updated_at": state.get("last_updated_at"),
            "cycle_count": _safe_int(state.get("cycle_count"), 0),
            "context_brake_enabled": self._context_brake_enabled_from_state(state),
            "live_watch_set": live_watch_set,
            "context_feed_status": (
                live_watch_set.get("feed_status")
                or last_cycle_summary.get("context_feed_status")
                or "OFF"
            ),
            "context_feed_reason": (
                live_watch_set.get("feed_reason")
                or last_cycle_summary.get("context_feed_reason")
            ),
            "context_watch_count": _safe_int(
                live_watch_set.get("count")
                if "count" in live_watch_set
                else last_cycle_summary.get("context_watch_count", 0),
                0,
            ),
            "context_live_count": _safe_int(
                live_watch_set.get("live_count")
                if "live_count" in live_watch_set
                else last_cycle_summary.get("context_live_count", 0),
                0,
            ),
            "last_cycle_status": state.get("last_cycle_status"),
            "last_cycle_at": state.get("last_cycle_at"),
            "last_cycle_error": state.get("last_cycle_error"),
            "cycle_stalled": bool(stall.get("stalled")),
            "cycle_stalled_reason": stall.get("reason"),
            "cycle_stalled_for_seconds": stall.get("stalled_for_seconds"),
            "cycle_stall_threshold_seconds": stall.get("threshold_seconds"),
            "new_buys_paused": paused,
            "sell_only": paused,
            "new_buys_paused_reason": pause_reason or None,
            "new_buys_paused_updated_at": state.get("new_buys_paused_updated_at"),
            "new_buys_paused_updated_by": state.get("new_buys_paused_updated_by"),
            "live_positions_count": int(state.get("live_positions_count", 0) or 0),
            "positions_open": int(state.get("live_positions_count", 0) or 0),
            "pending_orders_count": int(state.get("pending_orders_count", 0) or 0),
            "working_live_orders_count": int(state.get("live_open_orders_count", 0) or 0),
        }

    def get_autotrade_state(self) -> dict[str, Any]:
        state = self.state_store.load()
        positions = self.position_service.list_positions()
        mode = self._normalize_autotrade_mode(state.get("mode", "paper"))
        context_brake_enabled = self._context_brake_enabled_from_state(state)
        execution_limits = self._effective_execution_limits(state)
        capital_deployment_profile = str(execution_limits["capital_deployment_profile"])
        minimum_order_notional_krw = float(execution_limits["minimum_order_notional_krw"])
        new_buys_paused, new_buy_block_reason = self._new_buys_paused_context(state)
        overview = self.get_account_auth_status()
        candidate_snapshot = self._load_candidate_snapshot(limit=100, force=False)
        buy_window_open, buy_gate_reason = self._buy_window_status()
        readiness = self._build_autotrade_readiness(
            target_mode=mode,
            account_payload=overview,
            candidate_snapshot=candidate_snapshot,
            buy_window_open=buy_window_open,
        )
        real_readiness = self._build_autotrade_readiness(
            target_mode="real",
            account_payload=overview,
            candidate_snapshot=candidate_snapshot,
            buy_window_open=True,
        )
        engine_state = str(state.get("engine_state", "STOPPED")).upper()
        is_active = self._is_engine_active_state(engine_state)
        real_live_ready = bool(real_readiness["live_ready"])
        live_reason = "; ".join(real_readiness["live_blockers"]) if real_readiness["live_blockers"] else ""
        readiness_live_ready = bool(readiness["live_ready"])
        readiness_start_autofixable = mode == "real" and _only_start_autofixable_blockers(list(readiness.get("live_blockers") or []))
        mode_switch_reason = "Stop the autotrade engine before switching mode." if is_active else ""
        last_cycle_summary = state.get("last_cycle_summary") if isinstance(state.get("last_cycle_summary"), dict) else None
        live_watch_set = state.get("live_watch_set") if isinstance(state.get("live_watch_set"), dict) else {}
        common_universe_size = _current_common_universe_size()
        latest_public_refresh = _latest_public_web_refresh_status(_WORKSPACE_ROOT)
        last_cycle_summary = _normalize_scan_refresh_payload(
            last_cycle_summary,
            common_universe_size=common_universe_size,
            latest_public_refresh=latest_public_refresh,
        )
        last_start_scan_refresh_result = _normalize_scan_refresh_payload(
            state.get("last_start_scan_refresh_result"),
            common_universe_size=common_universe_size,
            latest_public_refresh=latest_public_refresh,
        )
        last_start_scan_refresh_progress = _normalize_scan_refresh_payload(
            state.get("last_start_scan_refresh_progress"),
            common_universe_size=common_universe_size,
            latest_public_refresh=latest_public_refresh,
        )
        preclose_ready_count = int((last_cycle_summary or {}).get("preclose_ready_count", 0) or 0)
        preclose_ready_pullback_count = int((last_cycle_summary or {}).get("preclose_ready_pullback_count", 0) or 0)
        preclose_ready_actionable_count = int((last_cycle_summary or {}).get("preclose_ready_actionable_count", 0) or 0)
        preclose_scored_count = int((last_cycle_summary or {}).get("preclose_scored_count", 0) or 0)
        snapshot_built_at = candidate_snapshot.get("built_at")
        snapshot_scanned_at = candidate_snapshot.get("scanned_at")
        snapshot_age_minutes = _age_minutes(snapshot_scanned_at)
        start_reference_snapshot_ready = bool(readiness.get("reference_snapshot_ready"))
        start_reference_snapshot_reason = str(readiness.get("reference_snapshot_reason") or "").strip() or None
        premarket_start_window_ready = bool(
            _premarket_start_window_open(now=_now_kst())
            and (
                start_reference_snapshot_ready
                or bool(readiness.get("scan_fresh"))
            )
        )
        pending_orders = self.order_store.list_pending(200)
        pending_orders_count = len(pending_orders)
        live_pending_orders = [
            row for row in pending_orders if str(row.get("broker_mode") or mode or "").lower() == "real"
        ]
        open_positions_missing_risk = [
            row
            for row in positions
            if int(float(row.get("qty") or 0)) > 0
            and any(row.get(field) in (None, "") for field in ("stop_loss", "target_1", "target_2"))
        ]
        auto_managed_positions_missing_risk = [
            row for row in open_positions_missing_risk if _is_auto_managed_position(row)
        ]
        manual_watch_positions_missing_risk = [
            row for row in open_positions_missing_risk if not _is_auto_managed_position(row)
        ]
        under_minimum_partial_fill_positions = [
            row
            for row in positions
            if bool(row.get("partial_fill_below_minimum_notional"))
            or bool(row.get("partial_fill_cleanup_required"))
        ]
        sync_context = _normalized_live_sync_context(state)
        cycle_stall_context = _autotrade_cycle_stall_context(state)
        has_active_work = bool(positions or pending_orders)
        today_prefix = _now_kst().date().isoformat()
        orders_today = _safe_list_orders_for_date(self.order_store, today_prefix)
        operational_order_summary = summarize_operational_orders(orders_today, broker_mode=mode)
        operational_order_summary["pending"] = max(
            int(operational_order_summary.get("pending") or 0),
            len(live_pending_orders),
        )
        last_cycle_at = _parse_iso_datetime(state.get("last_cycle_at"))
        last_cycle_is_today = bool(
            last_cycle_at is not None
            and last_cycle_at.astimezone(_KST).date() == _now_kst().date()
        )
        last_cycle_age_days = (
            (_now_kst().date() - last_cycle_at.astimezone(_KST).date()).days
            if last_cycle_at is not None
            else None
        )
        last_market_regime = (
            (last_cycle_summary or {}).get("market_regime")
            if last_cycle_age_days is not None
            and 0 <= last_cycle_age_days <= 4
            and isinstance((last_cycle_summary or {}).get("market_regime"), dict)
            else {}
        )
        regime_name = str(last_market_regime.get("name") or "defensive")
        preview_market_inputs_ready = all(
            last_market_regime.get(key) is not None
            for key in (
                "market_risk_off_score",
                "group_breadth_weakness_score",
                "context_weakening_score",
            )
        )
        preview_market_strength = (
            derive_market_strength(
                market_risk_off_score=last_market_regime.get(
                    "market_risk_off_score"
                ),
                breadth_weakness_score=last_market_regime.get(
                    "group_breadth_weakness_score"
                ),
                context_weakness_score=last_market_regime.get(
                    "context_weakening_score"
                ),
            )
            if preview_market_inputs_ready
            else None
        )
        strategy_capital_policy = _strategy_capital_policy_trace(
            mode=mode,
            positions=positions,
            pending_orders=pending_orders,
            broker_orderable_cash_krw=(
                float(_safe_number(overview.get("orderable_cash"), 4) or 0.0)
                if mode == "real"
                else float(_safe_number(state.get("paper_cash_balance"), 4) or 0.0)
            ),
        )
        if mode == "real":
            preview_account_equity = float(
                strategy_capital_policy.get("strategy_planning_capital_krw")
                or 0.0
            )
            preview_invested_notional = float(
                strategy_capital_policy.get("strategy_holdings_cost_krw")
                or 0.0
            )
            preview_pending_buy_notional = float(
                strategy_capital_policy.get("working_buy_reservations_krw")
                or 0.0
            )
        else:
            preview_account_equity = max(
                float(_safe_number(overview.get("total_eval_amount"), 4) or 0.0),
                float(_safe_number(state.get("paper_cash_balance"), 4) or 0.0)
                + sum(
                    max(0, _safe_int(pos.get("qty"), 0))
                    * float(_safe_number(pos.get("avg_price"), 4) or 0.0)
                    for pos in positions
                ),
            )
            preview_invested_notional = _conservative_invested_notional_krw(
                positions,
                unknown_position_fallback_krw=preview_account_equity,
            )
            preview_pending_buy_notional = (
                _conservative_pending_buy_notional_krw(
                    pending_orders,
                    unknown_order_fallback_krw=preview_account_equity,
                )
            )
        stored_premarket_policy = (
            state.get("premarket_parameter_policy")
            if isinstance(state.get("premarket_parameter_policy"), dict)
            else None
        )
        premarket_parameter_policy_status = str(
            state.get("premarket_parameter_policy_status") or ""
        )
        premarket_parameter_policy_error = (
            str(state.get("premarket_parameter_policy_error") or "").strip() or None
        )
        if (
            stored_premarket_policy is not None
            and str(stored_premarket_policy.get("session_date") or "")
            == _now_kst().date().isoformat()
        ):
            premarket_parameter_policy = deepcopy(stored_premarket_policy)
            refreshed_allocation = _overlay_conservative_allocation_gap(
                premarket_parameter_policy.get(
                    "active_allocation_parameters"
                ),
                account_equity_krw=preview_account_equity,
                current_invested_notional_krw=(
                    preview_invested_notional
                ),
                pending_buy_notional_krw=(
                    preview_pending_buy_notional
                ),
            )
            premarket_parameter_policy[
                "active_allocation_parameters"
            ] = refreshed_allocation
            premarket_parameter_policy[
                "active_regime_parameters"
            ] = deepcopy(refreshed_allocation)
            if isinstance(
                premarket_parameter_policy.get("effective"),
                dict,
            ):
                premarket_parameter_policy["effective"][
                    "allocation"
                ] = deepcopy(refreshed_allocation)
        else:
            try:
                preview_runtime_context = (
                    self._runtime_context_for_consumers(state)
                )
                premarket_parameter_policy = build_premarket_parameter_policy(
                    runtime_profile=preview_runtime_context[
                        "runtime_profile"
                    ],
                    candidate_score_weights=preview_runtime_context[
                        "candidate_score_weights"
                    ],
                    anomaly_risk_weights=(
                        _anomaly_risk_weights_from_state(state)
                        if _candidate_weight_state_is_live_eligible(
                            state
                        )
                        else preview_runtime_context[
                            "anomaly_risk_weights"
                        ]
                    ),
                    account_equity_krw=(
                        preview_account_equity
                        if preview_account_equity > 0.0
                        else None
                    ),
                    current_invested_notional_krw=(
                        preview_invested_notional
                    ),
                    pending_buy_notional_krw=(
                        preview_pending_buy_notional
                    ),
                    market_strength=preview_market_strength,
                    market_risk_off_score=last_market_regime.get(
                        "market_risk_off_score"
                    ),
                    breadth_weakness_score=last_market_regime.get(
                        "group_breadth_weakness_score"
                    ),
                    context_weakness_score=last_market_regime.get(
                        "context_weakening_score"
                    ),
                    selected_regime=regime_name,
                    readiness={
                        "profile_fresh": bool(
                            preview_runtime_context[
                                "profile_fingerprint"
                            ]
                        ),
                        "market_data_fresh": bool(
                            preview_market_inputs_ready
                        ),
                        "account_equity_ready": (
                            preview_account_equity > 0.0
                            and (
                                mode != "real"
                                or strategy_capital_policy.get("ready") is True
                            )
                        ),
                        "position_snapshot_ready": isinstance(
                            positions,
                            list,
                        ),
                    },
                    previous_policy=stored_premarket_policy,
                    sessions_in_regime=max(
                        0,
                        int(
                            state.get(
                                "premarket_profile_sessions_in_regime"
                            )
                            or 0
                        ),
                    ),
                    candidate_score_source=str(
                        state.get("candidate_score_source")
                        or "fixed_safety_default"
                    ),
                    session_date=_now_kst().date(),
                    generated_at=_now_iso(),
                )
                premarket_parameter_policy_status = (
                    "fallback_preview"
                    if premarket_parameter_policy.get("fallback_used")
                    else "automatic_preview"
                )
                premarket_parameter_policy_error = None
            except (TypeError, ValueError, OSError) as exc:
                premarket_parameter_policy = None
                premarket_parameter_policy_status = "config_error"
                premarket_parameter_policy_error = str(exc)
        active_regime_parameters = (
            premarket_parameter_policy.get("active_allocation_parameters")
            if isinstance(premarket_parameter_policy, dict)
            and isinstance(
                premarket_parameter_policy.get(
                    "active_allocation_parameters"
                ),
                dict,
            )
            else {}
        )
        consumer_application = (
            state.get("runtime_parameter_consumer_application")
            if isinstance(
                state.get("runtime_parameter_consumer_application"),
                dict,
            )
            else {}
        )
        runtime_policy_applied = bool(
            self._runtime_parameter_consumers_current(state)
            and consumer_application.get("applied") is True
            and consumer_application.get("orders_authorized") is not True
            and int(consumer_application.get("orders_submitted") or 0) == 0
        )
        regime_deployment_policy_preview = {
            "policy_id": (
                premarket_parameter_policy.get("policy_key")
                if isinstance(premarket_parameter_policy, dict)
                else None
            ),
            "shadow_only": False,
            "live_applied": runtime_policy_applied,
            "active_regime": str(
                active_regime_parameters.get("regime") or regime_name
            ),
            "parameters": active_regime_parameters,
            "reason": (
                "Market strength and account equity set gradual BUY caps "
                "automatically. Targets never force a BUY or SELL."
            ),
        }
        if runtime_policy_applied:
            target_value = _safe_number(
                active_regime_parameters.get("daily_new_buy_soft_krw")
            )
            cap_value = _safe_number(
                active_regime_parameters.get("daily_new_buy_hard_krw")
            )
            daily_budget_reason = (
                "Current-session automatic premarket allocation is applied."
            )
        elif premarket_parameter_policy_status == "blocked_readiness":
            target_value = 0.0
            cap_value = 0.0
            daily_budget_reason = (
                premarket_parameter_policy_error
                or "Automatic premarket allocation is blocked by readiness."
            )
        else:
            target_value = _safe_number(
                last_market_regime.get("daily_new_buy_target_krw")
            )
            cap_value = _safe_number(
                last_market_regime.get("daily_new_buy_cap_krw")
            )
            daily_budget_reason = str(
                last_market_regime.get("reason")
                or "No applied current-session policy; defensive budget is shown."
            )
        daily_buy_target_krw = max(
            0.0,
            200_000.0 if target_value is None else target_value,
        )
        daily_buy_cap_krw = max(
            0.0,
            300_000.0 if cap_value is None else cap_value,
        )
        daily_buy_usage = daily_buy_budget_usage_today(orders_today, now=_now_kst())
        daily_buy_budget = {
            "policy_version": "shared-daily-new-buy-budget-v1",
            "regime_name": str(
                active_regime_parameters.get("regime") or regime_name
            ),
            "target_krw": round(daily_buy_target_krw, 4),
            "cap_krw": round(daily_buy_cap_krw, 4),
            "filled_krw": daily_buy_usage["filled_krw"],
            "reserved_krw": daily_buy_usage["reserved_krw"],
            "committed_krw": daily_buy_usage["committed_krw"],
            "remaining_krw": round(
                max(0.0, daily_buy_cap_krw - daily_buy_usage["committed_krw"]),
                4,
            ),
            "shared_scopes": ["shortterm", "longterm"],
            "target_is_mandatory": False,
            "reason": daily_budget_reason,
        }
        equity_base_for_metrics = (
            preview_account_equity
            if mode == "real"
            else max(
                float(_safe_number(overview.get("total_eval_amount"), 4) or 0.0),
                float(_safe_number(state.get("paper_cash_balance"), 4) or 0.0)
                + sum(
                    max(0, _safe_int(pos.get("qty"), 0))
                    * float(_safe_number(pos.get("avg_price"), 4) or 0.0)
                    for pos in positions
                ),
            )
        )
        position_management_metrics = _position_management_metrics(
            positions=positions,
            orders_today=orders_today,
            account_equity=equity_base_for_metrics,
            now=_now_kst(),
        )
        start_readiness_ok = mode == "paper" or readiness_live_ready or readiness_start_autofixable
        start_available = (not is_active) and start_readiness_ok and (
            buy_window_open or has_active_work or premarket_start_window_ready
        )
        stop_available = is_active
        cancel_live_orders_available = mode == "real" and bool(live_pending_orders)
        if mode != "real":
            cancel_live_orders_reason = "Switch to real mode before cancelling live working orders."
        elif live_pending_orders:
            cancel_live_orders_reason = None
        else:
            cancel_live_orders_reason = "No live working orders to cancel."
        last_scan_refresh_attempt_at = state.get("last_start_scan_refresh_attempt_at")
        last_scan_refresh_status = str(state.get("last_start_scan_refresh_status") or "").lower() or None
        scan_refresh_in_progress = last_scan_refresh_status == "running" and self._start_scan_refresh_lock.locked()
        if last_scan_refresh_status == "running" and not scan_refresh_in_progress:
            interrupted_result = {
                "ok": False,
                "refreshed": False,
                "reason": "start_scan_refresh_interrupted",
                "error": "Scan refresh was interrupted before completion.",
                "previous_result": state.get("last_start_scan_refresh_result"),
            }
            self._save_state_patch(
                last_start_scan_refresh_status="interrupted",
                last_start_scan_refresh_error=interrupted_result["error"],
                last_start_scan_refresh_result=interrupted_result,
            )
            state["last_start_scan_refresh_status"] = "interrupted"
            state["last_start_scan_refresh_error"] = interrupted_result["error"]
            state["last_start_scan_refresh_result"] = interrupted_result
            last_scan_refresh_status = "interrupted"
        last_scan_refresh_attempt_dt = _parse_iso_datetime(last_scan_refresh_attempt_at)
        scan_refresh_cooldown_until = None
        if last_scan_refresh_attempt_dt is not None:
            scan_refresh_cooldown_until = (
                last_scan_refresh_attempt_dt
                + timedelta(
                    seconds=float(
                        _env_float("KIWOM_START_SCAN_REFRESH_COOLDOWN_SEC", _START_SCAN_REFRESH_COOLDOWN_SEC)
                    )
                )
            ).isoformat()
        real_scan_fresh, real_scan_reason, _real_scan_age = _scan_freshness_reason(snapshot_scanned_at)
        candidate_snapshot_cache_refresh_due = bool(
            snapshot_age_minutes is not None and snapshot_age_minutes >= float(_SNAPSHOT_REFRESH_MINUTES)
        )
        scan_freshness_note = _scan_freshness_note(
            snapshot_age_minutes=snapshot_age_minutes,
            real_scan_fresh=real_scan_fresh,
        )
        live_sync_stale = bool(
            mode == "real"
            and any("live account sync" in str(reason or "").lower() for reason in list(real_readiness.get("live_blockers") or []))
        )
        operator_runtime_warning = _operator_runtime_warning(
            engine_state=engine_state,
            mode=mode,
            real_scan_fresh=real_scan_fresh,
            live_sync_stale=live_sync_stale,
            cycle_stalled=bool(cycle_stall_context.get("stalled")),
            under_minimum_partial_fill_count=len(under_minimum_partial_fill_positions),
        )
        if is_active and bool(cycle_stall_context.get("stalled")):
            start_reason = str(cycle_stall_context.get("reason") or "Autotrade cycle appears stalled.")
        elif is_active:
            start_reason = "Engine is already active."
        elif (not buy_window_open) and premarket_start_window_ready and start_reference_snapshot_reason:
            start_reason = start_reference_snapshot_reason
        elif readiness_start_autofixable:
            start_reason = "Start will refresh stale scan/live sync before trading."
        elif mode == "real" and not readiness_live_ready:
            start_reason = live_reason or "Autotrade start requirements are not satisfied."
        elif (not buy_window_open) and (not has_active_work):
            start_reason = buy_gate_reason or "Autotrade start is blocked outside the buy window."
        else:
            start_reason = ""
        return {
            "generated_at": _now_iso(),
            "engine_state": engine_state,
            "is_engine_active": is_active,
            "mode": mode,
            "capital_deployment_profile": capital_deployment_profile,
            "minimum_order_notional_krw": round(float(minimum_order_notional_krw), 4),
            "capital_deployment": {
                "profile": capital_deployment_profile,
                "minimum_order_notional_krw": round(float(minimum_order_notional_krw), 4),
                "rollback_profile": "current_safe",
            },
            "strategy_capital_policy": strategy_capital_policy,
            "daily_buy_budget": daily_buy_budget,
            "regime_deployment_policy_preview": regime_deployment_policy_preview,
            "premarket_parameter_policy": premarket_parameter_policy,
            "premarket_parameter_policy_status": premarket_parameter_policy_status,
            "premarket_parameter_policy_error": premarket_parameter_policy_error,
            "runtime_parameter_consumer_application": consumer_application,
            "runtime_rs_scoring_version": (
                state["active_shortterm_parameter_profile"].get("rs_scoring_version")
                if isinstance(state.get("active_shortterm_parameter_profile"), dict)
                else None
            ),
            "runtime_parameter_profile_fingerprint": state.get("runtime_parameter_profile_fingerprint"),
            "runtime_parameter_profile_status": state.get("runtime_parameter_profile_status"),
            "runtime_parameter_profile_source": state.get("runtime_parameter_profile_source"),
            "runtime_parameter_profile_fallback_used": state.get("runtime_parameter_profile_fallback_used"),
            "runtime_parameter_profile_fallback_reasons": state.get("runtime_parameter_profile_fallback_reasons"),
            "runtime_parameter_profile_applied_at": state.get("runtime_parameter_profile_applied_at"),
            "runtime_parameter_consumers_current": bool(
                self._runtime_parameter_consumers_current(state)
            ),
            "execution_limits": execution_limits,
            "operator_runtime_warning": operator_runtime_warning,
            "last_updated_at": state.get("last_updated_at"),
            "cycle_started_at": state.get("cycle_started_at"),
            "cycle_stalled": bool(cycle_stall_context.get("stalled")),
            "cycle_stalled_reason": cycle_stall_context.get("reason"),
            "cycle_stalled_for_seconds": cycle_stall_context.get("stalled_for_seconds"),
            "cycle_stall_threshold_seconds": cycle_stall_context.get("threshold_seconds"),
            "cycle_count": int(state.get("cycle_count", 0) or 0),
            "last_cycle_at": state.get("last_cycle_at"),
            "last_cycle_status": state.get("last_cycle_status"),
            "last_cycle_error": state.get("last_cycle_error"),
            "last_cycle_summary": last_cycle_summary,
            "last_actions": state.get("last_actions", []),
            "last_price_sources": state.get("last_price_sources", {}),
            "last_price_errors": state.get("last_price_errors", []),
            "live_watch_set": live_watch_set,
            "context_feed_status": live_watch_set.get("feed_status") or (last_cycle_summary or {}).get("context_feed_status") or "OFF",
            "context_feed_reason": live_watch_set.get("feed_reason") or (last_cycle_summary or {}).get("context_feed_reason"),
            "context_watch_count": int(live_watch_set.get("count", 0) or (last_cycle_summary or {}).get("context_watch_count", 0) or 0),
            "context_live_count": int(live_watch_set.get("live_count", 0) or (last_cycle_summary or {}).get("context_live_count", 0) or 0),
            "pending_orders_count": pending_orders_count,
            "working_live_orders_count": len(live_pending_orders),
            "under_minimum_partial_fill_count": len(under_minimum_partial_fill_positions),
            "under_minimum_partial_fill_positions": [
                _position_label(row) for row in under_minimum_partial_fill_positions
            ],
            "stop_warning": state.get("stop_warning"),
            "stop_requested_at": state.get("stop_requested_at"),
            "stop_requested_source": state.get("stop_requested_source"),
            "stop_requested_reason": state.get("stop_requested_reason"),
            "cancel_live_orders_available": cancel_live_orders_available,
            "cancel_live_orders_reason": cancel_live_orders_reason,
            "protective_order_status": {
                "broker_native_stop_target_supported": False,
                "management": "loop_managed",
                "reason": "Kiwoom SendOrder path supports live order submit/cancel here, but broker-native stop/target bracket orders are not verified.",
                "open_positions": len(positions),
                "positions_missing_risk_levels": len(open_positions_missing_risk),
                "auto_managed_positions_missing_risk_levels": len(auto_managed_positions_missing_risk),
                "manual_watch_positions_missing_risk_levels": len(manual_watch_positions_missing_risk),
                "auto_managed_missing_risk_positions": [
                    _position_label(row) for row in auto_managed_positions_missing_risk
                ],
                "manual_watch_missing_risk_positions": [
                    _position_label(row) for row in manual_watch_positions_missing_risk
                ],
                "working_live_orders_count": len(live_pending_orders),
                "cancel_required_before_shutdown": bool(live_pending_orders),
            },
            "paper_cash_balance": _safe_number(state.get("paper_cash_balance"), 2) if mode == "paper" else None,
            "last_account_sync_at": state.get("last_account_sync_at"),
            "last_account_sync_error": state.get("last_account_sync_error"),
            "last_live_sync_at": sync_context.get("at"),
            "last_live_sync_status": sync_context.get("status"),
            "last_live_sync_error": sync_context.get("error"),
            "last_live_chejan_sync_at": state.get("last_live_chejan_sync_at"),
            "last_live_orders_sync_at": state.get("last_live_orders_sync_at"),
            "last_live_order_history_sync_at": state.get("last_live_order_history_sync_at"),
            "last_live_positions_sync_at": state.get("last_live_positions_sync_at"),
            "live_positions_count": int(state.get("live_positions_count", 0) or 0),
            "live_open_orders_count": int(state.get("live_open_orders_count", 0) or 0),
            "live_order_history_count": int(state.get("live_order_history_count", 0) or 0),
            "live_chejan_events_count": int(state.get("live_chejan_events_count", 0) or 0),
            "operational_order_summary": operational_order_summary,
            "positions_open": len(positions),
            "orders_today_realized_pnl": round(self.order_store.realized_pnl_today(), 4),
            "buy_window_open": buy_window_open,
            "buy_gate_reason": buy_gate_reason,
            "market_phase": "buy_window" if buy_window_open else "restricted",
            "pause_reason": state.get("pause_reason"),
            "context_brake_enabled": context_brake_enabled,
            "context_brake_updated_at": state.get("context_brake_updated_at"),
            "context_brake_updated_by": state.get("context_brake_updated_by"),
            "new_buys_paused": new_buys_paused,
            "sell_only": new_buys_paused,
            "new_buys_paused_reason": new_buy_block_reason or None,
            "new_buys_paused_updated_at": state.get("new_buys_paused_updated_at"),
            "new_buys_paused_updated_by": state.get("new_buys_paused_updated_by"),
            "snapshot_built_at": snapshot_built_at,
            "snapshot_scanned_at": snapshot_scanned_at,
            "snapshot_source_path": candidate_snapshot.get("source_path"),
            "snapshot_source_kind": candidate_snapshot.get("source_kind") or self._snapshot_source_kind(candidate_snapshot.get("source_path")),
            "candidate_score_weights": candidate_snapshot.get("candidate_score_weights") or _candidate_score_weights_from_state(state),
            "anomaly_risk_weights": candidate_snapshot.get("anomaly_risk_weights") or _anomaly_risk_weights_from_state(state),
            "anomaly_risk_weights_applied_at": state.get("anomaly_risk_weights_applied_at"),
            "candidate_score_weights_applied_at": (
                candidate_snapshot.get("candidate_score_weights_applied_at")
                or state.get("candidate_score_weights_applied_at")
            ),
            "candidate_score_source": candidate_snapshot.get("candidate_score_source") or state.get("candidate_score_source") or "default",
            "last_candidate_weight_optimization_at": state.get("last_candidate_weight_optimization_at"),
            "last_candidate_weight_optimization_status": state.get("last_candidate_weight_optimization_status"),
            "last_candidate_weight_optimization_error": state.get("last_candidate_weight_optimization_error"),
            "last_candidate_weight_optimization_result": state.get("last_candidate_weight_optimization_result"),
            "candidate_snapshot_scanned_at": snapshot_scanned_at or state.get("candidate_snapshot_scanned_at"),
            "candidate_snapshot_count": int(candidate_snapshot.get("candidate_count", 0) or state.get("candidate_snapshot_count") or 0),
            "snapshot_age_minutes": _safe_number(snapshot_age_minutes, 3),
            "snapshot_refresh_due": candidate_snapshot_cache_refresh_due,
            "candidate_snapshot_cache_refresh_due": candidate_snapshot_cache_refresh_due,
            "candidate_snapshot_cache_refresh_minutes": float(_SNAPSHOT_REFRESH_MINUTES),
            "real_scan_fresh": real_scan_fresh,
            "real_scan_reason": real_scan_reason,
            "real_scan_age_minutes": _safe_number(_real_scan_age, 3),
            "real_scan_max_age_minutes": float(_REAL_SCAN_MAX_AGE_MINUTES),
            "start_reference_snapshot_ready": start_reference_snapshot_ready,
            "start_reference_snapshot_reason": start_reference_snapshot_reason,
            "scan_freshness_note": scan_freshness_note,
            "preclose_scored_count": preclose_scored_count,
            "preclose_ready_count": preclose_ready_count,
            "preclose_ready_pullback_count": preclose_ready_pullback_count,
            "preclose_ready_actionable_count": preclose_ready_actionable_count,
            "preclose_rerank": (
                dict(state.get("preclose_rerank"))
                if isinstance(state.get("preclose_rerank"), dict)
                else None
            ),
            "preclose_scan_refresh_max_age_minutes": float(
                _env_float("KIWOM_PRECLOSE_SCAN_REFRESH_MAX_AGE_MINUTES", _PRECLOSE_SCAN_REFRESH_MAX_AGE_MINUTES)
            ),
            "scan_refresh_in_progress": scan_refresh_in_progress,
            "last_start_scan_refresh_attempt_at": last_scan_refresh_attempt_at,
            "last_start_scan_refresh_status": last_scan_refresh_status,
            "last_start_scan_refresh_error": state.get("last_start_scan_refresh_error"),
            "last_start_scan_refresh_command": state.get("last_start_scan_refresh_command"),
            "last_start_scan_refresh_result": last_start_scan_refresh_result,
            "last_start_scan_refresh_progress": last_start_scan_refresh_progress,
            "start_scan_refresh_cooldown_until": scan_refresh_cooldown_until,
            "candidate_count": int(candidate_snapshot.get("candidate_count", 0) or 0),
            "max_new_buys_per_cycle": int(self.execution_service.config.max_new_buys_per_cycle),
            "position_management_metrics": position_management_metrics,
            "readiness": readiness,
            "real_readiness": real_readiness,
            "control_available": True,
            "control_reason": None,
            "available_modes": ["real"],
            "mode_options": ["real"],
            "start_available": start_available,
            "start_reason": start_reason,
            "stop_available": stop_available,
            "stop_reason": "" if stop_available else "Engine is already stopped.",
            "mode_switch_available": not is_active,
            "mode_switch_reason": mode_switch_reason or None,
            "paper_mode_available": False,
            "paper_mode_reason": None,
            "real_mode_available": (not is_active) and mode != "real" and real_live_ready,
            "real_mode_reason": None if ((not is_active) and mode != "real" and real_live_ready) else (
                "Already in real mode." if mode == "real" else live_reason or mode_switch_reason or "Real mode switch is unavailable."
            ),
            "live_trading_available": real_live_ready,
            "live_trading_reason": None if real_live_ready else live_reason,
            "controls": {
                "start": {
                    "available": start_available,
                    "enabled": start_available,
                    "reason": start_reason,
                },
                "stop": {
                    "available": stop_available,
                    "enabled": stop_available,
                    "reason": "" if stop_available else "Engine is already stopped.",
                },
                "cancel_live_orders": {
                    "available": cancel_live_orders_available,
                    "enabled": cancel_live_orders_available,
                    "reason": cancel_live_orders_reason,
                },
                "new_buys_pause": {
                    "available": mode == "real",
                    "enabled": mode == "real",
                    "reason": new_buy_block_reason if new_buys_paused else None,
                },
                "modes": {
                    "real": {
                        "available": (not is_active) and mode != "real" and real_live_ready,
                        "enabled": (not is_active) and mode != "real" and real_live_ready,
                        "reason": None if ((not is_active) and mode != "real" and real_live_ready) else (
                            "Already in real mode." if mode == "real" else live_reason or mode_switch_reason or "Real mode switch is unavailable."
                        ),
                    },
                },
            },
        }

    def list_positions(self, *, refresh_live: bool = False) -> list[dict[str, Any]]:
        state = self.state_store.load()
        mode = self._normalize_autotrade_mode(state.get("mode", "paper"))
        if mode == "real" and refresh_live:
            self._maybe_sync_positions_from_live_account(force=False)
        return self._annotate_runtime_rows_with_universe_flags(self.position_service.list_positions(), row_flag="non_universe_position")

    def list_orders(self, *, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._annotate_runtime_rows_with_universe_flags(
            self.order_store.list_recent(limit),
            row_flag="non_universe_order",
        )
        return [_mask_order_account_numbers(row) for row in rows]

    def _default_universe_meta_by_code(self) -> dict[str, Any]:
        collector = MarketDataCollector(self.client)
        return {
            str(getattr(meta, "code", "") or "").strip().upper(): meta
            for meta in collector.build_default_universe()
            if str(getattr(meta, "code", "") or "").strip()
        }

    def _annotate_runtime_rows_with_universe_flags(
        self,
        rows: list[dict[str, Any]],
        *,
        row_flag: str,
    ) -> list[dict[str, Any]]:
        try:
            meta_by_code = self._default_universe_meta_by_code()
        except Exception:
            return list(rows)

        annotated: list[dict[str, Any]] = []
        for row in rows:
            payload = dict(row)
            code = str(payload.get("code") or "").strip().upper()
            meta = meta_by_code.get(code)
            payload[row_flag] = meta is None
            if meta is not None and not str(payload.get("group_key") or "").strip():
                payload["group_key"] = str(getattr(meta, "group_key", "") or "").strip()
            annotated.append(payload)
        return annotated

    def get_autotrade_summary(self, *, limit: int = 10) -> dict[str, Any]:
        safe_limit = max(1, int(limit or 10))
        now_ts = time.monotonic()
        cached_limit = getattr(self, "_autotrade_summary_cache_limit", None)
        cached_payload = getattr(self, "_autotrade_summary_cache_payload", None)
        cached_expires_at = float(getattr(self, "_autotrade_summary_cache_expires_at", 0.0) or 0.0)
        if cached_payload is not None and cached_limit == safe_limit and now_ts < cached_expires_at:
            return dict(cached_payload)

        state = self.get_autotrade_state()
        candidates = self.list_autotrade_candidates(
            limit=max(safe_limit, 30),
            allow_live_prices=True,
        )
        watch_targets = [item for item in candidates if str(item.get("watch_level") or "") != "NONE"]
        # The summary endpoint is a high-frequency UI poller. Keep it read-only and
        # let the engine/prepare path own live holdings sync.
        positions = self.list_positions(refresh_live=False)
        orders = self.list_orders(limit=safe_limit)
        recent_orders = self.list_orders(limit=200)
        live_pending_orders = [
            row
            for row in recent_orders
            if str(row.get("status") or "").upper() in {"SUBMITTED", "PARTIAL", "ACCEPTED"}
        ]
        actionable_count = sum(
            1
            for item in candidates
            if (
                bool(item.get("actionable"))
                if isinstance(item.get("actionable"), bool)
                else (
                    bool(item.get("preflight_ready"))
                    and str(item.get("runtime_execution_status") or item.get("execution_status") or "") == "now"
                )
            )
        )
        preclose_counts = _preclose_readiness_counts(candidates)
        payload = {
            "state": state,
            "total_candidates": int(state.get("candidate_count") or len(candidates)),
            "actionable_count": actionable_count,
            **preclose_counts,
            "position_count": len(positions),
            "pending_orders_count": int(state.get("pending_orders_count") or len(live_pending_orders)),
            "candidate_blocker_summary": _summarize_autotrade_candidate_blockers(candidates),
            "candidates": candidates[:safe_limit],
            "candidate_pool": candidates,
            "watch_targets": watch_targets[:30],
            "watch_counts": {
                "FAST": sum(1 for item in candidates if str(item.get("watch_level") or "") == "FAST"),
                "MEDIUM": sum(1 for item in candidates if str(item.get("watch_level") or "") == "MEDIUM"),
                "WATCH_EXIT": sum(1 for item in candidates if str(item.get("watch_level") or "") == "WATCH_EXIT"),
                "WATCH_TIGHT": sum(1 for item in candidates if str(item.get("watch_level") or "") == "WATCH_TIGHT"),
                "SLOW": sum(1 for item in candidates if str(item.get("watch_level") or "") == "SLOW"),
                "NONE": sum(1 for item in candidates if str(item.get("watch_level") or "") == "NONE"),
            },
            "positions": positions,
            "orders": orders,
            "live_pending_orders": live_pending_orders,
        }
        cache_ttl = _AUTOTRADE_SUMMARY_CACHE_ACTIVE_TTL_SEC if bool(state.get("is_engine_active")) else _AUTOTRADE_SUMMARY_CACHE_TTL_SEC
        self._autotrade_summary_cache_payload = dict(payload)
        self._autotrade_summary_cache_limit = safe_limit
        self._autotrade_summary_cache_expires_at = now_ts + cache_ttl
        return payload
