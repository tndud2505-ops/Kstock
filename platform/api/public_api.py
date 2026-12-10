from __future__ import annotations

import importlib.util
import hashlib
import json
import math
import re
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import time
from typing import Any, Optional
import uuid

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from domains.universe.active_universe import (
    configured_active_universe_path,
    load_active_universe,
)
from domains.universe.symbol_exclusion_policy import public_data_exclusion_codes
from domains.universe.tradable_core import tradable_core_membership_identity
from scripts.public_scan_snapshot_release import verify_public_scan_snapshot_release

_API_SERVER_PATH = Path(__file__).with_name("api_server.py")
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_PUBLIC_SCAN_RELEASE_ROOT = _PROJECT_ROOT / "cache" / "public-scan-snapshots" / "releases"
_PUBLIC_SCAN_RELEASE_POINTER_PATH = _PROJECT_ROOT / "cache" / "public_scan_snapshot.release.json"
_LEGACY_PUBLIC_SCAN_SNAPSHOT_PATH = _PROJECT_ROOT / "cache" / "public_scan_snapshot.json"
_PUBLIC_SCAN_SNAPSHOT_PATH = _LEGACY_PUBLIC_SCAN_SNAPSHOT_PATH
_PUBLIC_DATA_ROOT = Path(
    os.environ.get(
        "KIWOM_PUBLIC_DATA_ROOT",
        str(Path(__file__).resolve().parents[2] / "public-web" / "public" / "data"),
    )
).expanduser().resolve()
_PUBLIC_STOCK_DATA_DIR = _PUBLIC_DATA_ROOT / "stocks"
_PUBLIC_DISCLOSURE_DATA_DIR = _PUBLIC_DATA_ROOT / "disclosures"
_PUBLIC_SHORTTERM_SIMULATION_SUMMARY_PATH = _PUBLIC_DATA_ROOT / "shortterm-simulation-summary.json"
_PUBLIC_ANOMALY_SUMMARY_PATH = Path(__file__).resolve().parents[2] / "cache" / "public_anomaly_summary.json"
_ANOMALY_SCORING_SNAPSHOT_PATH = Path(__file__).resolve().parents[2] / "cache" / "anomaly_scoring_latest.json"
_PUBLIC_SHORTTERM_SIMULATION_BASE_PATH = Path(__file__).resolve().parents[2] / "cache" / "public_shortterm_simulation_base.json"
_PUBLIC_SIMULATION_DAILY_ROOT = _PROJECT_ROOT / "cache" / "daily"
_PUBLIC_REPLAY_INPUT_CACHE: dict[tuple[Any, ...], tuple[Any, str]] = {}
_PUBLIC_SHORTTERM_SIMULATION_FILTER_VERSION = 5
_PUBLIC_SIMULATION_BASE_SCHEMA_VERSION = 6
_SUPPORTED_PUBLIC_SIMULATION_BASE_SCHEMA_VERSIONS = {5, 6}
_PUBLIC_WEIGHT_GRID_VERSION = "candidate-main-v1"
_SUPPORTED_ANOMALY_HISTORY_MODES = {
    "unavailable_not_scored",
    "derived_unverified_scored",
}
_KST = timezone(timedelta(hours=9))
_ANOMALY_HISTORY_SOURCE_CACHE: dict[tuple[Any, ...], dict[str, Any]] = {}
_PUBLIC_SIMULATION_WINDOW_BARS = {
    "1m": 21,
    "3m": 63,
    "6m": 126,
    "1y": 252,
}
_API_SERVER_MODULE: Any | None = None
_PUBLIC_SIMULATION_PRODUCT_PREFIXES = (
    "POWER ",
    "MIGHTY ",
    "HK ",
    "KIWOOM ",
)
_PUBLIC_SIMULATION_PRODUCT_NAME_PATTERNS = (
    re.compile(r"^키움\s*\d"),
)


class ApiError(Exception):
    def __init__(self, status_code: int, error: str, message: str):
        self.status_code = status_code
        self.error = error
        self.message = message
        super().__init__(message)


def _compatible_daily_scan_timestamp(sealed_value: Any, current_value: Any) -> bool:
    """Allow a sealed daily simulation base across later same-session scans."""

    try:
        sealed_at = datetime.fromisoformat(str(sealed_value).replace("Z", "+00:00"))
        current_at = datetime.fromisoformat(str(current_value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False
    if sealed_at.tzinfo is None or current_at.tzinfo is None:
        return False
    return (
        sealed_at <= current_at
        and sealed_at.astimezone(_KST).date() == current_at.astimezone(_KST).date()
    )


def _same_scan_timestamp(left_value: Any, right_value: Any) -> bool:
    try:
        left_at = datetime.fromisoformat(str(left_value).replace("Z", "+00:00"))
        right_at = datetime.fromisoformat(str(right_value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False
    if left_at.tzinfo is None or right_at.tzinfo is None:
        return False
    return left_at == right_at


def _load_operator_api() -> Any:
    global _API_SERVER_MODULE
    if _API_SERVER_MODULE is not None:
        return _API_SERVER_MODULE

    spec = importlib.util.spec_from_file_location("kiwom_operator_api_server", _API_SERVER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"failed to load operator API module from {_API_SERVER_PATH}")

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _API_SERVER_MODULE = module
    return module


def _classify_listing_type(code: str, name: str) -> str:
    from domains.longterm.taxonomy_audit import classify_listing_type

    return classify_listing_type(code, name)


def _load_public_simulation_helpers() -> tuple[Any, Any]:
    from domains.recommendation.simulation_service import (
        build_shortterm_simulation_base,
        summarize_shortterm_simulation_base,
    )

    return build_shortterm_simulation_base, summarize_shortterm_simulation_base


def _delegate(handler_name: str, /, *args: Any, **kwargs: Any) -> Any:
    operator_api = _load_operator_api()
    handler = getattr(operator_api, handler_name)
    try:
        return handler(*args, **kwargs)
    except Exception as exc:
        status_code = getattr(exc, "status_code", None)
        error = getattr(exc, "error", None)
        message = getattr(exc, "message", None)
        if status_code is not None and error is not None and message is not None:
            raise ApiError(int(status_code), str(error), str(message)) from exc
        raise


def _unwrap_ok(payload: Any) -> Any:
    if isinstance(payload, dict) and payload.get("ok") is True and "data" in payload:
        return payload.get("data")
    return payload


_MOJIBAKE_MARKERS = ("ì", "ë", "í", "ê", "Â", "Ã")


def _repair_public_text(value: str) -> str:
    if not value or not any(marker in value for marker in _MOJIBAKE_MARKERS):
        return value
    try:
        repaired = value.encode("latin-1").decode("utf-8")
    except UnicodeError:
        return value
    return repaired if repaired else value


def _repair_public_payload(value: Any) -> Any:
    if isinstance(value, str):
        return _repair_public_text(value)
    if isinstance(value, list):
        return [_repair_public_payload(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_repair_public_payload(item) for item in value)
    if isinstance(value, dict):
        return {key: _repair_public_payload(item) for key, item in value.items()}
    return value


def _load_public_json_file(path: Path) -> Any:
    if not path.is_file():
        raise ApiError(404, "not_found", f"public payload not found: {path.name}")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _public_stock_disclosure_payload(code: str) -> dict[str, Any]:
    normalized_code = str(code or "").strip().upper().removeprefix("A")
    if not re.fullmatch(r"\d{6}", normalized_code):
        raise ApiError(404, "not_found", "stock disclosures were not found")
    payload = _load_public_json_file(_PUBLIC_DISCLOSURE_DATA_DIR / f"{normalized_code}.json")
    if not isinstance(payload, dict) or str(payload.get("code") or "").strip() != normalized_code:
        raise ApiError(503, "invalid_disclosure_payload", "public disclosure payload identity is invalid")

    raw_rows = payload.get("disclosures")
    if not isinstance(raw_rows, list):
        raise ApiError(503, "invalid_disclosure_payload", "public disclosure rows are invalid")

    rows: list[dict[str, str]] = []
    seen_receipts: set[str] = set()
    for raw in raw_rows[:100]:
        if not isinstance(raw, dict):
            raise ApiError(503, "invalid_disclosure_payload", "public disclosure row is invalid")
        receipt_no = str(raw.get("receipt_no") or "").strip()
        received_at = str(raw.get("received_at") or "").strip()
        category = str(raw.get("category") or "").strip()
        title = str(raw.get("title") or "").strip()
        source = str(raw.get("source") or "").strip()
        source_url = str(raw.get("source_url") or "").strip()
        dart_url = f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={receipt_no}"
        if (
            not re.fullmatch(r"\d{14}", receipt_no)
            or not re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:T.*)?", received_at)
            or not category
            or not title
            or source != "OpenDART"
            or source_url != dart_url
            or receipt_no in seen_receipts
        ):
            raise ApiError(503, "invalid_disclosure_payload", "public disclosure row failed validation")
        seen_receipts.add(receipt_no)
        rows.append(
            {
                "receipt_no": receipt_no,
                "received_at": received_at,
                "category": category,
                "title": title,
                "source": source,
                "source_url": source_url,
            }
        )
    return {
        "code": normalized_code,
        "name": str(payload.get("name") or "").strip(),
        "updated_at": str(payload.get("updated_at") or "").strip(),
        "disclosures": rows,
    }


def _public_anomaly_summary_payload() -> dict[str, Any]:
    payload = _load_public_json_file(_PUBLIC_ANOMALY_SUMMARY_PATH)
    if not isinstance(payload, dict):
        raise ApiError(500, "invalid_payload", "public anomaly payload must be an object")
    try:
        from domains.anomaly.rest_snapshot_application import (
            validate_anomaly_summary,
        )
        from domains.universe.tradable_core import load_tradable_core_codes

        # The activated universe is the public availability authority.  The
        # checked-in common-core reference remains only the fail-closed
        # fallback when no sealed active artifact is mounted.
        expected_codes = _active_universe_codes() or set(load_tradable_core_codes())

        validate_anomaly_summary(
            payload,
            expected_universe_count=len(expected_codes),
        )
        snapshot = payload.get("snapshot") if isinstance(payload.get("snapshot"), dict) else {}
        if snapshot.get("calculation_version") in {
            "kiwoom-rest-anomaly-v2",
            "kiwoom-rest-anomaly-v3",
        }:
            risk_codes = {
                str(row.get("code") or "").strip()
                for row in payload.get("risk_pressure") or []
                if isinstance(row, dict)
            }
            if risk_codes != expected_codes:
                raise ValueError("anomaly risk universe does not match the public common universe")
    except (ImportError, RuntimeError, ValueError) as exc:
        raise ApiError(503, "invalid_anomaly_snapshot", str(exc)) from exc
    snapshot = payload.get("snapshot") if isinstance(payload.get("snapshot"), dict) else {}
    collected_at_text = str(snapshot.get("collected_at") or "").strip()
    as_of_date_text = str(snapshot.get("as_of_date") or "").strip()
    try:
        collected_at = datetime.fromisoformat(collected_at_text)
        if collected_at.tzinfo is None:
            collected_at = collected_at.replace(tzinfo=timezone(timedelta(hours=9)))
        as_of_date = datetime.strptime(as_of_date_text, "%Y-%m-%d").date()
        max_age_hours = max(1.0, float(os.environ.get("KIWOOM_PUBLIC_ANOMALY_MAX_AGE_HOURS", "96")))
        max_market_age_days = max(1, int(os.environ.get("KIWOOM_PUBLIC_ANOMALY_MAX_MARKET_AGE_DAYS", "10")))
        age_hours = (datetime.now(timezone.utc) - collected_at.astimezone(timezone.utc)).total_seconds() / 3600.0
        market_age_days = (datetime.now(timezone(timedelta(hours=9))).date() - as_of_date).days
    except (TypeError, ValueError) as exc:
        raise ApiError(503, "invalid_anomaly_snapshot", "public anomaly snapshot dates are invalid") from exc
    if age_hours < -1.0 or age_hours > max_age_hours:
        raise ApiError(503, "stale_anomaly_snapshot", "public anomaly snapshot is stale")
    if market_age_days < -1 or market_age_days > max_market_age_days:
        raise ApiError(503, "stale_anomaly_snapshot", "public anomaly market date is stale")
    excluded_codes = public_data_exclusion_codes()
    for section in ("loan_pressure", "short_pressure", "risk_pressure"):
        rows = payload.get(section)
        if isinstance(rows, list):
            payload[section] = [
                row for row in rows
                if isinstance(row, dict) and str(row.get("code") or "").strip() not in excluded_codes
            ]
    return _repair_public_payload(payload)


def _anomaly_history_source(expected_codes: set[str]) -> dict[str, Any]:
    expected_fingerprint = hashlib.sha256(
        "\n".join(sorted(expected_codes)).encode("ascii")
    ).hexdigest()
    try:
        before_stat = _ANOMALY_SCORING_SNAPSHOT_PATH.stat()
        cache_key = (
            str(_ANOMALY_SCORING_SNAPSHOT_PATH),
            before_stat.st_size,
            before_stat.st_mtime_ns,
            before_stat.st_ctime_ns,
            expected_fingerprint,
        )
        cached = _ANOMALY_HISTORY_SOURCE_CACHE.get(cache_key)
        if cached is not None:
            return cached
        raw_bytes = _ANOMALY_SCORING_SNAPSHOT_PATH.read_bytes()
    except FileNotFoundError:
        _ANOMALY_HISTORY_SOURCE_CACHE.clear()
        return {
            "history_by_code": {},
            "mode": "unavailable_not_scored",
            "row_count": 0,
            "scoring_version": "short-value-loan-composite-risk-v3",
            "snapshot_id": "",
            "universe_fingerprint": "",
            "artifact_fingerprint": "",
        }
    except OSError as exc:
        raise ApiError(
            503,
            "invalid_anomaly_history",
            "anomaly scoring snapshot could not be read",
        ) from exc
    try:
        after_stat = _ANOMALY_SCORING_SNAPSHOT_PATH.stat()
    except OSError as exc:
        raise ApiError(
            503,
            "invalid_anomaly_history",
            "anomaly scoring snapshot changed while it was being read",
        ) from exc
    if (
        before_stat.st_size,
        before_stat.st_mtime_ns,
        before_stat.st_ctime_ns,
    ) != (
        after_stat.st_size,
        after_stat.st_mtime_ns,
        after_stat.st_ctime_ns,
    ):
        raise ApiError(
            503,
            "invalid_anomaly_history",
            "anomaly scoring snapshot changed while it was being read",
        )
    try:
        payload = json.loads(raw_bytes.decode("utf-8-sig"))
        from domains.anomaly.rest_snapshot_application import (
            validate_anomaly_scoring_snapshot,
        )

        validate_anomaly_scoring_snapshot(payload, expected_codes=expected_codes)
    except (UnicodeError, json.JSONDecodeError, ValueError, TypeError, ImportError) as exc:
        raise ApiError(
            503,
            "invalid_anomaly_history",
            "anomaly scoring snapshot is invalid for the current simulation universe",
        ) from exc
    result: dict[str, list[dict[str, Any]]] = {}
    scoring_versions = {
        str(row.get("risk_policy_version") or "")
        for row in payload.get("rows") or []
        if isinstance(row, dict) and str(row.get("risk_policy_version") or "")
    }
    if len(scoring_versions) != 1:
        raise ApiError(
            503,
            "invalid_anomaly_history",
            "anomaly scoring snapshot has inconsistent risk policy versions",
        )
    for raw_row in payload.get("rows") or []:
        if not isinstance(raw_row, dict):
            continue
        code = str(raw_row.get("code") or "").strip()
        history = raw_row.get("history")
        if code in expected_codes and isinstance(history, list) and history:
            result[code] = [item for item in history if isinstance(item, dict)]
    row_count = sum(len(rows) for rows in result.values())
    snapshot = payload.get("snapshot") if isinstance(payload.get("snapshot"), dict) else {}
    snapshot_id = str(snapshot.get("snapshot_id") or "")
    universe_fingerprint = str(snapshot.get("universe_fingerprint") or "")
    if not re.fullmatch(r"[0-9a-f]{64}", snapshot_id):
        raise ApiError(503, "invalid_anomaly_history", "anomaly snapshot_id is invalid")
    if universe_fingerprint != expected_fingerprint:
        raise ApiError(
            503,
            "invalid_anomaly_history",
            "anomaly universe fingerprint does not match the simulation universe",
        )
    if row_count <= 0:
        raise ApiError(
            503,
            "invalid_anomaly_history",
            "present anomaly scoring snapshot must contain historical rows",
        )
    source = {
        "history_by_code": result,
        "mode": "derived_unverified_scored",
        "row_count": row_count,
        "scoring_version": next(iter(scoring_versions)),
        "snapshot_id": snapshot_id,
        "universe_fingerprint": universe_fingerprint,
        "artifact_fingerprint": hashlib.sha256(raw_bytes).hexdigest(),
    }
    _ANOMALY_HISTORY_SOURCE_CACHE.clear()
    _ANOMALY_HISTORY_SOURCE_CACHE[cache_key] = source
    return source


def _anomaly_history_by_code(expected_codes: set[str]) -> dict[str, list[dict[str, Any]]]:
    return dict(_anomaly_history_source(expected_codes)["history_by_code"])


def _snapshot_codes(snapshot: Any) -> set[str]:
    items = getattr(snapshot, "items", []) or []
    codes: set[str] = set()
    for item in items:
        code = str(getattr(item, "code", "") or "").strip()
        if code:
            codes.add(code)
    return codes


def _operator_chart_cache_codes(operator_api: Any) -> set[str]:
    daily_cache_dir = getattr(operator_api, "_DAILY_CACHE_DIR", None)
    if daily_cache_dir is None:
        return set()
    cache_dir = Path(daily_cache_dir)
    if not cache_dir.is_dir():
        return set()
    return {path.stem.upper() for path in cache_dir.glob("*.pkl") if path.stem}


def _public_stock_static_codes() -> set[str]:
    if not _PUBLIC_STOCK_DATA_DIR.is_dir():
        return set()
    detail_codes: set[str] = set()
    chart_codes: set[str] = set()
    for path in _PUBLIC_STOCK_DATA_DIR.glob("*.json"):
        stem = path.stem.upper()
        if not stem:
            continue
        if stem.endswith("-CHART"):
            chart_codes.add(stem[:-6])
            continue
        detail_codes.add(stem)
    return detail_codes & chart_codes


def _active_universe_codes() -> set[str]:
    try:
        active = load_active_universe(configured_active_universe_path())
    except (OSError, ValueError):
        return set()
    codes = [str(code).strip().upper() for code in active.get("codes") or []]
    if len(codes) != int(active.get("universe_count") or 0):
        return set()
    return set(codes)


_PUBLIC_SIGNAL_ROW_FIELDS = (
    "code",
    "name",
    "signal_state",
    "pattern_name",
    "primary_chart_state",
    "chart_conditions",
    "pattern_score",
    "bullish_score",
    "bearish_score",
    "breakdown_score",
    "rs_score",
    "rs_scoring_version",
    "lead_lag_status",
    "lead_lag_days",
    "quality_score",
    "short_sale_risk_score",
    "loan_risk_score",
    "anomaly_risk_score",
    "anomaly_risk_coverage_ratio",
    "anomaly_risk_confidence",
    "anomaly_risk_penalty",
    "anomaly_risk_flags",
    "short_trade_ratio",
    "short_trade_ratio_5d",
    "short_trade_ratio_20d",
    "short_trade_qty",
    "short_trade_qty_5d",
    "short_trade_qty_20d",
    "short_trade_value_krw",
    "short_trade_value_ratio",
    "short_trade_value_40d_avg_krw",
    "short_trade_value_40d_multiple",
    "short_avg_price_krw",
    "net_short_balance_ratio",
    "net_short_balance_change_5d_pct",
    "net_short_as_of_date",
    "loan_balance",
    "loan_change_5d_pct",
    "short_component_status",
    "net_short_component_status",
    "loan_component_status",
    "anomaly_as_of_date",
    "anomaly_risk_scoring_version",
    "total_score",
    "similarity",
    "rs_gap",
    "rs_value",
    "leader_code",
    "leader_name",
    "leader_rs_value",
    "is_laggard_candidate",
    "gap20",
    "gap60",
    "ma120",
    "atr",
    "pullback20",
    "rebound20",
    "vol_ratio",
    "ma_status",
    "group_key",
    "rs_group_key",
    "reason",
    "signal_reasons",
    "scanned_at",
)

_PUBLIC_PRIVATE_ROW_KEYS = {
    "trade_plan",
    "risk_reasons",
    "preclose_entry_score",
    "context_weakening_score",
    "group_breadth_weakness_score",
    "group_leader_weakness_score",
    "market_risk_off_score",
    "rank",
    "group",
    "pattern",
}

_PUBLIC_PLACEHOLDER_COPY = {
    "관련 이벤트 확인. 추가 확인 필요.",
}

_PUBLIC_CHART_CONDITION_VALUES = {
    "EXTENDED",
    "VOLUME_EXPANSION",
    "VOLATILITY_EXPANSION",
    "BOX_TOP_NEAR",
}

_PUBLIC_GROUP_KEY_ALIASES = {
    "ai infrastructure": "ai_infrastructure",
    "ai_infrastructure": "ai_infrastructure",
    "ai 인프라": "ai_infrastructure",
    "방산": "defense",
}


def _normalize_public_group_key(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    alias = _PUBLIC_GROUP_KEY_ALIASES.get(text)
    if alias:
        return alias
    normalized = text.replace("-", " ").replace("/", " ").strip().lower()
    alias = _PUBLIC_GROUP_KEY_ALIASES.get(normalized)
    if alias:
        return alias
    normalized = normalized.replace(" ", "_")
    if re.fullmatch(r"unclassified_\d{6}", normalized):
        return "other"
    return normalized


def _public_rs_group_key(item: dict[str, Any]) -> str:
    """Preserve the scoring-group identity before display-group bridging."""
    return str(
        item.get("rs_group_key")
        or item.get("group_key")
        or item.get("group")
        or "other"
    ).strip()


def _bridge_public_group_key(item: dict[str, Any], board: dict[str, Any] | None = None) -> str:
    current = str(item.get("group_key") or item.get("group") or "").strip()
    normalized_current = _normalize_public_group_key(current)
    if normalized_current and normalized_current not in {"other", "ungrouped", "none"}:
        return normalized_current

    code = str(item.get("code") or "").strip()
    if not code or not isinstance(board, dict):
        return normalized_current or "other"

    candidates = board.get("candidates") or []
    if not isinstance(candidates, list):
        return normalized_current or "other"

    candidate = next(
        (
            row
            for row in candidates
            if isinstance(row, dict) and str(row.get("code") or "").strip() == code
        ),
        None,
    )
    if not isinstance(candidate, dict):
        return normalized_current or "other"

    for key in ("group_key", "sector"):
        bridged = _normalize_public_group_key(candidate.get(key))
        if bridged and bridged not in {"other", "ungrouped", "none"}:
            return bridged
    return normalized_current or "other"


def _public_longterm_group_key(item: dict[str, Any]) -> str:
    for key in ("group_key", "sector"):
        normalized = _normalize_public_group_key(item.get(key))
        if normalized and normalized not in {"other", "ungrouped", "none"}:
            return normalized
    return "other"


def _strip_private_public_keys(value: Any) -> Any:
    if isinstance(value, list):
        return [_strip_private_public_keys(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_strip_private_public_keys(item) for item in value)
    if isinstance(value, dict):
        return {
            key: _strip_private_public_keys(item)
            for key, item in value.items()
            if str(key) not in _PUBLIC_PRIVATE_ROW_KEYS
        }
    return value


def _daily_signal_payload(value: Any) -> Any:
    """Publish the coherent daily-model subset without relabelling old scores."""
    payload = _strip_private_public_keys(_repair_public_payload(value))
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        return payload
    rows = payload.get("data")
    if not isinstance(rows, list):
        raise ApiError(503, "invalid_signal_payload", "signal rows must be a list")
    accepted = []
    rejected = []
    for row in rows:
        if (
            isinstance(row, dict)
            and row.get("rs_scoring_version") == "industry-lead-lag-daily-role-max-v1"
            and all(row.get(key) is None for key in ("rs_gap", "similarity", "rs_value", "leader_rs_value"))
        ):
            accepted.append(_public_signal_row(row))
        else:
            rejected.append(str(row.get("code") or "") if isinstance(row, dict) else "")
    if rejected and not accepted:
        raise ApiError(503, "daily_lead_lag_data_not_ready", "rebuild daily lead-lag scan data")
    payload["data"] = accepted
    payload["total"] = len(accepted)
    if rejected:
        payload["score_quarantine"] = {"reason": "incompatible_daily_score", "codes": rejected}
    return payload


def _strip_public_placeholder_copy(value: Any) -> Any:
    if isinstance(value, str):
        return None if value.strip() in _PUBLIC_PLACEHOLDER_COPY else value
    if isinstance(value, list):
        cleaned = [_strip_public_placeholder_copy(item) for item in value]
        return [item for item in cleaned if item is not None]
    if isinstance(value, tuple):
        cleaned = tuple(_strip_public_placeholder_copy(item) for item in value)
        return tuple(item for item in cleaned if item is not None)
    if isinstance(value, dict):
        cleaned: dict[Any, Any] = {}
        for key, item in value.items():
            sanitized = _strip_public_placeholder_copy(item)
            if sanitized is not None:
                cleaned[key] = sanitized
        return cleaned
    return value


def _public_signal_row(item: dict[str, Any]) -> dict[str, Any]:
    repaired = _strip_private_public_keys(_repair_public_payload(item))
    row = {field: repaired.get(field) for field in _PUBLIC_SIGNAL_ROW_FIELDS if field in repaired}
    if "signal_reasons" in row and not isinstance(row["signal_reasons"], list):
        row["signal_reasons"] = []
    if "anomaly_risk_flags" in row and not isinstance(row["anomaly_risk_flags"], list):
        row["anomaly_risk_flags"] = []
    if "primary_chart_state" not in row:
        row["primary_chart_state"] = row.get("pattern_name") or "NONE"
    if "chart_conditions" not in row or not isinstance(row["chart_conditions"], list):
        row["chart_conditions"] = []
    else:
        row["chart_conditions"] = [
            str(condition)
            for condition in row["chart_conditions"]
            if str(condition) in _PUBLIC_CHART_CONDITION_VALUES
        ]
    return row


def _public_scan_rows_from_snapshot(board: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    operator_api = _load_operator_api()
    default_snapshot = operator_api.load_snapshot_json(operator_api.DEFAULT_SNAPSHOT_PATH)
    snapshot = default_snapshot
    active_codes = _active_universe_codes()
    public_release_verified = False
    try:
        public_release = verify_public_scan_snapshot_release(
            release_root=_PUBLIC_SCAN_RELEASE_ROOT,
            pointer_path=_PUBLIC_SCAN_RELEASE_POINTER_PATH,
            expected_codes=sorted(active_codes) if active_codes else None,
        )
        public_snapshot = operator_api.load_snapshot_json(Path(public_release["snapshot_path"]))
        public_release_verified = public_snapshot is not None
    except (OSError, RuntimeError, ValueError):
        public_snapshot = operator_api.load_snapshot_json(_PUBLIC_SCAN_SNAPSHOT_PATH)
    snapshot_count = len(getattr(snapshot, "items", []) or []) if snapshot is not None else 0
    public_snapshot_count = len(getattr(public_snapshot, "items", []) or []) if public_snapshot is not None else 0
    snapshot_has_ma120 = bool(snapshot is not None and any(getattr(item, "ma120", None) is not None for item in snapshot.items))
    public_snapshot_has_ma120 = bool(
        public_snapshot is not None and any(getattr(item, "ma120", None) is not None for item in public_snapshot.items)
    )
    available_codes = active_codes or (
        _operator_chart_cache_codes(operator_api) | _public_stock_static_codes()
    )
    excluded_codes = public_data_exclusion_codes()
    default_scanned_at = _snapshot_scanned_at(default_snapshot)
    public_scanned_at = _snapshot_scanned_at(public_snapshot)
    public_not_older_than_default = bool(
        public_scanned_at is None or default_scanned_at is None or public_scanned_at >= default_scanned_at
    )

    if public_release_verified and public_snapshot_has_ma120:
        snapshot = public_snapshot
    elif (
        public_snapshot is not None
        and public_snapshot_has_ma120
        and public_snapshot_count > snapshot_count
        and public_not_older_than_default
    ):
        snapshot = public_snapshot
    elif snapshot is None or not snapshot_has_ma120:
        if public_snapshot is not None:
            snapshot = public_snapshot
    if snapshot is None:
        return []
    rows: list[dict[str, Any]] = []
    for item in snapshot.items:
        row = _public_signal_row(operator_api._row_to_dict(item))
        code = str(row.get("code") or "").strip()
        name = str(row.get("name") or "").strip()
        if not code or not name:
            continue
        if available_codes and code.upper() not in available_codes:
            continue
        if code.upper() in excluded_codes:
            continue
        row["code"] = code
        row["name"] = name
        if not _is_public_simulation_common_equity(row):
            continue
        row["rs_group_key"] = _public_rs_group_key(row)
        row["group_key"] = _bridge_public_group_key(row, board)
        rows.append(row)
    rows.sort(
        key=lambda row: (
            float(row.get("total_score") or 0.0),
            float(row.get("bullish_score") or 0.0),
            float(row.get("pattern_score") or 0.0),
            str(row.get("code") or ""),
        ),
        reverse=True,
    )
    return rows


def _operator_longterm_board() -> dict[str, Any]:
    payload = _unwrap_ok(_delegate("longterm_summary"))
    return payload if isinstance(payload, dict) else {}


def _public_longterm_meta(payload: dict[str, Any] | None) -> dict[str, Any]:
    source = payload or {}
    return {
        "snapshot_scanned_at": source.get("snapshot_scanned_at"),
        "updated_at": source.get("research_updated_at") or source.get("updated_at") or source.get("generated_at"),
        "freshness_status": source.get("freshness_status"),
        "strategy_scope": str(source.get("strategy_scope") or "longterm_research_only"),
        "research_only": True,
        "autotrade_eligible": False,
    }


def _public_longterm_candidate(item: Any) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    code = str(item.get("code") or "").strip()
    name = str(item.get("name") or "").strip()
    if not code or not name:
        return None
    needs_short_horizon_backfill = item.get("return_5d_pct") is None or item.get("return_1m_pct") is None
    daily_return_metrics = _public_daily_return_metrics(code) if needs_short_horizon_backfill else {}
    group_key = _public_longterm_group_key(item)
    primary_industry = group_key or str(item.get("industry") or item.get("sector") or "").strip() or "other"
    return {
        "code": code,
        "name": name,
        "group_key": group_key,
        "rank": item.get("rank"),
        "longterm_score": item.get("longterm_score"),
        "review_bucket": item.get("review_bucket"),
        "score_state": item.get("score_state"),
        "watch_reason": item.get("watch_reason"),
        "research_note": item.get("research_note"),
        "recommendation_group": group_key,
        "industry": primary_industry,
        "sub_industry": item.get("sub_industry"),
        "linked_themes": [str(theme).strip() for theme in (item.get("linked_themes") or []) if str(theme).strip()],
        "return_5d_pct": item.get("return_5d_pct", daily_return_metrics.get("return_5d_pct")),
        "return_1m_pct": item.get("return_1m_pct", daily_return_metrics.get("return_1m_pct")),
        "return_3m_pct": item.get("return_3m_pct"),
        "return_6m_pct": item.get("return_6m_pct"),
        "return_12m_pct": item.get("return_12m_pct"),
        "industry_turnaround_score": item.get("industry_turnaround_score"),
        "stock_recovery_score": item.get("stock_recovery_score"),
        "liquidity_risk_score": item.get("liquidity_risk_score"),
        "short_sale_risk_score": item.get("short_sale_risk_score"),
        "loan_risk_score": item.get("loan_risk_score"),
        "anomaly_risk_score": item.get("anomaly_risk_score"),
        "anomaly_risk_coverage_ratio": item.get("anomaly_risk_coverage_ratio"),
        "anomaly_risk_confidence": item.get("anomaly_risk_confidence"),
        "anomaly_risk_penalty": item.get("anomaly_risk_penalty"),
        "anomaly_risk_flags": [
            str(flag).strip()
            for flag in (item.get("anomaly_risk_flags") or [])
            if str(flag).strip()
        ],
        "short_trade_ratio": item.get("short_trade_ratio"),
        "short_trade_ratio_5d": item.get("short_trade_ratio_5d"),
        "short_trade_ratio_20d": item.get("short_trade_ratio_20d"),
        "short_trade_qty": item.get("short_trade_qty"),
        "short_trade_qty_5d": item.get("short_trade_qty_5d"),
        "short_trade_qty_20d": item.get("short_trade_qty_20d"),
        "short_trade_value_krw": item.get("short_trade_value_krw"),
        "short_trade_value_ratio": item.get("short_trade_value_ratio"),
        "short_trade_value_40d_avg_krw": item.get("short_trade_value_40d_avg_krw"),
        "short_trade_value_40d_multiple": item.get("short_trade_value_40d_multiple"),
        "short_avg_price_krw": item.get("short_avg_price_krw"),
        "net_short_balance_ratio": item.get("net_short_balance_ratio"),
        "net_short_balance_change_5d_pct": item.get("net_short_balance_change_5d_pct"),
        "net_short_as_of_date": item.get("net_short_as_of_date"),
        "loan_balance": item.get("loan_balance"),
        "loan_change_5d_pct": item.get("loan_change_5d_pct"),
        "short_component_status": item.get("short_component_status"),
        "net_short_component_status": item.get("net_short_component_status"),
        "loan_component_status": item.get("loan_component_status"),
        "anomaly_as_of_date": item.get("anomaly_as_of_date"),
        "anomaly_risk_scoring_version": item.get("anomaly_risk_scoring_version"),
        "atr": item.get("atr"),
        "vol_ratio": item.get("vol_ratio"),
        "avg_volume_20": item.get("avg_volume_20"),
        "avg_trading_value_20": item.get("avg_trading_value_20"),
        "above_ma120": item.get("above_ma120"),
        "volatility_60d_pct": item.get("volatility_60d_pct"),
        "max_drawdown_6m_pct": item.get("max_drawdown_6m_pct"),
        "data_quality": item.get("data_quality"),
        "risk_flags": [str(flag).strip() for flag in (item.get("risk_flags") or []) if str(flag).strip()],
        "score_entry_blockers": [str(reason).strip() for reason in (item.get("score_entry_blockers") or []) if str(reason).strip()],
    }


def _public_longterm_theme(item: Any) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    theme_id = str(item.get("theme_id") or "").strip()
    if not theme_id:
        return None
    reason = str(item.get("reason") or "").strip()
    if "\ufffd" in reason or "???" in reason or "\x80" in reason:
        reason = "watch-only: evidence text unavailable"
    return {
        "theme_id": theme_id,
        "theme_name": item.get("theme_name"),
        "candidate_count": item.get("candidate_count"),
        "status": item.get("status"),
        "reason": reason,
        "watch_only": item.get("watch_only"),
        "last_updated_at": item.get("last_updated_at"),
    }


def _public_longterm_candidates(board: dict[str, Any] | None) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    excluded_codes = public_data_exclusion_codes()
    for item in (board or {}).get("candidates") or []:
        candidate = _public_longterm_candidate(item)
        if candidate is not None and candidate["code"] not in excluded_codes:
            candidates.append(candidate)
    return candidates


def _longterm_metric_float(value: Any) -> float | None:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(numeric):
        return None
    return numeric


def _longterm_metric_average(values: list[Any]) -> float | None:
    cleaned = [_longterm_metric_float(value) for value in values]
    numbers = [value for value in cleaned if value is not None]
    if not numbers:
        return None
    return sum(numbers) / len(numbers)


def _longterm_metric_round(value: float | None, digits: int = 2) -> float | None:
    if value is None:
        return None
    return round(value, digits)


def _snapshot_scanned_at(snapshot: Any) -> datetime | None:
    value = str(getattr(snapshot, "scanned_at", "") or "").strip()
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


_PUBLIC_DAILY_RETURN_CACHE: dict[str, tuple[int, dict[str, float | None]]] = {}
_PUBLIC_SHORTTERM_SIMULATION_CACHE: dict[tuple[Any, ...], dict[str, Any]] = {}
_PUBLIC_SHORTTERM_SIMULATION_BASE_CACHE: dict[tuple[Any, ...], dict[str, Any]] = {}


def _public_daily_return_metrics(code: str) -> dict[str, float | None]:
    safe_code = str(code or "").strip()
    if not safe_code:
        return {}

    try:
        operator_api = _load_operator_api()
    except Exception:
        return {}
    daily_cache_dir = getattr(operator_api, "_DAILY_CACHE_DIR", None)
    if daily_cache_dir is None:
        return {}

    cache_path = Path(daily_cache_dir) / f"{safe_code}.pkl"
    if not cache_path.is_file():
        return {}

    try:
        mtime_ns = cache_path.stat().st_mtime_ns
    except OSError:
        return {}

    cached = _PUBLIC_DAILY_RETURN_CACHE.get(safe_code)
    if cached and cached[0] == mtime_ns:
        return dict(cached[1])

    df = operator_api._load_daily_cache_df(safe_code)
    if len(df) == 0 or "close" not in df.columns:
        _PUBLIC_DAILY_RETURN_CACHE[safe_code] = (mtime_ns, {})
        return {}

    closes = [value for value in (_longterm_metric_float(item) for item in df["close"].tolist()) if value is not None]
    if not closes:
        _PUBLIC_DAILY_RETURN_CACHE[safe_code] = (mtime_ns, {})
        return {}

    current = closes[-1]

    def pct_change(window: int) -> float | None:
        if len(closes) <= window:
            return None
        base = closes[-window - 1]
        if base == 0:
            return None
        return (current / base - 1.0) * 100.0

    metrics = {
        "return_5d_pct": _longterm_metric_round(pct_change(5)),
        "return_1m_pct": _longterm_metric_round(pct_change(21)),
    }
    _PUBLIC_DAILY_RETURN_CACHE[safe_code] = (mtime_ns, metrics)
    return dict(metrics)


def _public_scan_row_limit(snapshot_meta: dict[str, Any] | None = None) -> int:
    operator_api = _load_operator_api()
    universe_limit = 0
    size_loader = getattr(operator_api, "_current_manual_universe_size", None)
    if callable(size_loader):
        try:
            universe_limit = int(size_loader() or 0)
        except Exception:
            universe_limit = 0
    total_scanned = 0
    if isinstance(snapshot_meta, dict):
        try:
            total_scanned = int(snapshot_meta.get("total_scanned") or 0)
        except (TypeError, ValueError):
            total_scanned = 0
    positive_limits = [value for value in (universe_limit, total_scanned) if value > 0]
    return min(positive_limits) if positive_limits else max(universe_limit, total_scanned, 0)


def _slice_public_scan_rows(rows: list[dict[str, Any]], snapshot_meta: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    limit = _public_scan_row_limit(snapshot_meta)
    if limit <= 0 or len(rows) <= limit:
        return rows
    return rows[:limit]


def _effective_public_scan_snapshot_meta(
    rows: list[dict[str, Any]],
    snapshot_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    effective_meta = dict(snapshot_meta) if isinstance(snapshot_meta, dict) else {}
    row_count = len(rows)
    if row_count > 0:
        effective_meta["universe_total"] = row_count
    try:
        meta_total_scanned = int(effective_meta.get("total_scanned") or 0)
    except (TypeError, ValueError):
        meta_total_scanned = 0
    if row_count > meta_total_scanned:
        effective_meta["total_scanned"] = row_count
    row_scanned_at = {
        str(row.get("scanned_at") or "").strip()
        for row in rows
        if isinstance(row, dict) and str(row.get("scanned_at") or "").strip()
    }
    if len(row_scanned_at) == 1:
        effective_meta["scanned_at"] = next(iter(row_scanned_at))
    return effective_meta


def _is_public_simulation_common_equity(row: dict[str, Any]) -> bool:
    code = str(row.get("code") or "").strip()
    name = str(row.get("name") or "").strip()
    if not code or not name:
        return False
    if bool(row.get("is_etf")):
        return False
    upper_name = name.upper()
    if any(upper_name.startswith(prefix) for prefix in _PUBLIC_SIMULATION_PRODUCT_PREFIXES):
        return False
    normalized_name = name.strip()
    if normalized_name.startswith(("파워 ", "마이티 ")):
        return False
    if any(pattern.search(normalized_name) for pattern in _PUBLIC_SIMULATION_PRODUCT_NAME_PATTERNS):
        return False
    listing_type = str(row.get("listing_type") or "").strip()
    if listing_type:
        return listing_type == "common_equity"
    return _classify_listing_type(code, name) == "common_equity"


def _filter_public_simulation_rows(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    raw_bullish_count = sum(1 for row in rows if str(row.get("signal_state") or "").strip() == "BULLISH_CANDIDATE")
    filtered_rows = [row for row in rows if _is_public_simulation_common_equity(row)]
    filtered_bullish_count = sum(
        1 for row in filtered_rows if str(row.get("signal_state") or "").strip() == "BULLISH_CANDIDATE"
    )
    return filtered_rows, {
        "raw_row_count": len(rows),
        "raw_bullish_count": raw_bullish_count,
        "included_row_count": len(filtered_rows),
        "included_bullish_count": filtered_bullish_count,
        "excluded_row_count": max(0, len(rows) - len(filtered_rows)),
        "excluded_bullish_count": max(0, raw_bullish_count - filtered_bullish_count),
    }


def _public_simulation_membership_identity(
    rows: list[dict[str, Any]],
) -> dict[str, Any]:
    try:
        return tradable_core_membership_identity(
            str(row.get("code") or "")
            for row in rows
            if isinstance(row, dict)
        )
    except RuntimeError as exc:
        raise ApiError(
            503,
            "invalid_simulation_membership",
            str(exc),
        ) from exc


def _public_simulation_base_matches_membership(
    payload: Any,
    membership_identity: dict[str, Any],
    anomaly_source: dict[str, Any] | None = None,
) -> bool:
    if not isinstance(payload, dict):
        return False
    symbol_meta = payload.get("symbol_meta")
    replays = payload.get("replays")
    meta = payload.get("meta")
    if (
        not isinstance(symbol_meta, list)
        or not isinstance(replays, list)
        or not isinstance(meta, dict)
    ):
        return False
    try:
        symbol_identity = tradable_core_membership_identity(
            str(row.get("code") or "")
            for row in symbol_meta
            if isinstance(row, dict)
        )
        replay_identity = tradable_core_membership_identity(
            str(row.get("code") or "")
            for row in replays
            if isinstance(row, dict)
        )
        meta_count = int(meta.get("universe_count") or 0)
    except (RuntimeError, TypeError, ValueError):
        return False
    membership_matches = bool(
        symbol_identity["codes"] == membership_identity["codes"]
        and replay_identity["codes"] == membership_identity["codes"]
        and meta_count == membership_identity["count"]
        and str(meta.get("membership_fingerprint") or "")
        == membership_identity["fingerprint"]
    )
    if not membership_matches or anomaly_source is None:
        return membership_matches
    return _anomaly_metadata_matches_source(meta, anomaly_source)


def _anomaly_metadata_matches_source(
    meta: dict[str, Any],
    anomaly_source: dict[str, Any],
) -> bool:
    try:
        row_count = int(meta.get("anomaly_history_row_count") or 0)
    except (TypeError, ValueError):
        return False
    if (
        str(meta.get("anomaly_history_mode") or "")
        != str(anomaly_source.get("mode") or "")
        or row_count != int(anomaly_source.get("row_count") or 0)
    ):
        return False
    mode = str(anomaly_source.get("mode") or "")
    if mode not in _SUPPORTED_ANOMALY_HISTORY_MODES:
        return False
    if (mode == "derived_unverified_scored") != (row_count > 0):
        return False
    expected_scoring_version = str(anomaly_source.get("scoring_version") or "")
    if str(meta.get("anomaly_scoring_version") or "") != expected_scoring_version:
        return False
    expected_snapshot_id = str(anomaly_source.get("snapshot_id") or "")
    expected_fingerprint = str(anomaly_source.get("universe_fingerprint") or "")
    expected_artifact_fingerprint = str(anomaly_source.get("artifact_fingerprint") or "")
    if not expected_snapshot_id and not expected_fingerprint:
        return not str(meta.get("anomaly_snapshot_id") or "") and not str(
            meta.get("anomaly_snapshot_universe_fingerprint") or ""
        ) and not str(meta.get("anomaly_snapshot_artifact_fingerprint") or "")
    return bool(
        str(meta.get("anomaly_snapshot_id") or "") == expected_snapshot_id
        and str(meta.get("anomaly_snapshot_universe_fingerprint") or "")
        == expected_fingerprint
        and str(meta.get("anomaly_snapshot_artifact_fingerprint") or "")
        == expected_artifact_fingerprint
    )


def _anomaly_source_cache_identity(source: dict[str, Any]) -> tuple[str, str, str, str, str, int]:
    return (
        str(source.get("mode") or ""),
        str(source.get("snapshot_id") or ""),
        str(source.get("universe_fingerprint") or ""),
        str(source.get("artifact_fingerprint") or ""),
        str(source.get("scoring_version") or ""),
        int(source.get("row_count") or 0),
    )


def _attach_anomaly_source_identity(
    payload: dict[str, Any],
    source: dict[str, Any],
) -> dict[str, Any]:
    meta = dict(payload.get("meta") or {})
    if (
        str(meta.get("anomaly_history_mode") or "")
        != str(source.get("mode") or "")
        or int(meta.get("anomaly_history_row_count") or 0)
        != int(source.get("row_count") or 0)
    ):
        raise ApiError(
            503,
            "invalid_anomaly_history",
            "simulation anomaly history metadata does not match its source snapshot",
        )
    meta["anomaly_snapshot_id"] = str(source.get("snapshot_id") or "")
    meta["anomaly_snapshot_universe_fingerprint"] = str(
        source.get("universe_fingerprint") or ""
    )
    meta["anomaly_snapshot_artifact_fingerprint"] = str(
        source.get("artifact_fingerprint") or ""
    )
    payload["meta"] = meta
    return payload


def _file_revision(path: Path) -> tuple[Any, ...]:
    try:
        value = path.stat()
        return (value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns)
    except OSError:
        return ("missing",)


def _simulation_daily_root() -> Path:
    return Path(getattr(_load_operator_api(), "_DAILY_CACHE_DIR", _PUBLIC_SIMULATION_DAILY_ROOT)).resolve()


def _load_simulation_daily(code, scanned_at=None):
    frame = _load_operator_api()._load_daily_cache_df(code)
    if frame is None or len(frame) == 0 or not scanned_at:
        return frame
    import pandas as pd
    cutoff = pd.Timestamp(scanned_at)
    if cutoff.tzinfo is not None:
        cutoff = cutoff.tz_convert(_KST).tz_localize(None)
    dates = pd.to_datetime(frame["date"].astype(str), errors="coerce")
    return frame.loc[dates <= cutoff.normalize()].copy()


def _simulation_source_token(rows) -> tuple[Any, ...]:
    from domains.recommendation.simulation_service import simulation_calculation_identity
    daily_root = _simulation_daily_root()
    return (
        simulation_calculation_identity(),
        tuple((str(row.get("code") or ""), str(row.get("name") or ""),
               str(row.get("group_key") or ""), str(row.get("rs_group_key") or ""),
               float(row.get("rs_score") or 60.0),
               _file_revision(daily_root / f"{row['code']}.pkl"))
              for row in sorted(rows, key=lambda item: str(item.get("code") or ""))),
    )


def _public_simulation_inputs_match(payload, source_rows=None, *, scanned_at=None) -> bool:
    from domains.rs.daily_lead_lag_score import DAILY_LEAD_LAG_SCORE_VERSION
    from domains.recommendation.simulation_service import (
        _build_symbol_meta, replay_input_fingerprint, simulation_calculation_identity,
    )
    if not isinstance(payload, dict):
        return False
    meta = payload.get("meta") or {}
    if not isinstance(meta, dict):
        return False
    window = meta.get("replay_input_window")
    recorded = meta.get("replay_input_fingerprints")
    if (meta.get("rs_scoring_version") != DAILY_LEAD_LAG_SCORE_VERSION
        or meta.get("simulation_calculation_identity") != simulation_calculation_identity()
        or window not in _PUBLIC_SIMULATION_WINDOW_BARS or not isinstance(recorded, dict)):
        return False
    symbols = _build_symbol_meta(source_rows if source_rows is not None else payload.get("symbol_meta") or [])
    if not symbols or set(symbols) != set(recorded):
        return False
    daily_root = _simulation_daily_root()
    for code, symbol in symbols.items():
        path = daily_root / f"{code}.pkl"
        revision = _file_revision(path)
        key = (str(path), window, symbol.name, symbol.group_key, symbol.rs_group_key, symbol.rs_score, scanned_at)
        cached = _PUBLIC_REPLAY_INPUT_CACHE.get(key)
        if cached is None or cached[0] != revision:
            try:
                fingerprint = replay_input_fingerprint(
                    _load_simulation_daily(code, scanned_at), symbol,
                    bars=_PUBLIC_SIMULATION_WINDOW_BARS[window],
                )
            except (OSError, ValueError, TypeError, KeyError):
                return False
            if _file_revision(path) != revision:
                return False
            if len(_PUBLIC_REPLAY_INPUT_CACHE) >= 10000:
                _PUBLIC_REPLAY_INPUT_CACHE.clear()
            _PUBLIC_REPLAY_INPUT_CACHE[key] = (revision, fingerprint)
        else:
            fingerprint = cached[1]
        if recorded.get(code) != fingerprint:
            return False
    return True


def _public_replay_input_meta(meta) -> dict[str, Any]:
    # Only public symbol hashes, never arbitrary nested producer fields.
    values = meta.get("replay_input_fingerprints")
    identity = str(meta.get("simulation_calculation_identity") or "")
    window = str(meta.get("replay_input_window") or "")
    return {
        "simulation_calculation_identity": identity if re.fullmatch(r"[0-9a-f]{64}", identity) else "",
        "replay_input_window": window if window in _PUBLIC_SIMULATION_WINDOW_BARS else "",
        "replay_input_fingerprints": {
            code: value for code, value in (values.items() if isinstance(values, dict) else [])
            if re.fullmatch(r"[0-9]{6}", str(code)) and re.fullmatch(r"[0-9a-f]{64}", str(value))
        },
    }


def _load_static_public_shortterm_simulation_base(
    scanned_at: str,
    *,
    source_meta: dict[str, int],
    membership_identity: dict[str, Any],
    anomaly_source: dict[str, Any],
    required_window: str = "1m",
    source_rows=None,
) -> dict[str, Any] | None:
    if not scanned_at or not _PUBLIC_SHORTTERM_SIMULATION_BASE_PATH.is_file():
        return None
    try:
        payload = json.loads(_PUBLIC_SHORTTERM_SIMULATION_BASE_PATH.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    meta = payload.get("meta")
    if not isinstance(meta, dict):
        return None
    if int(meta.get("simulation_filter_version") or 0) != _PUBLIC_SHORTTERM_SIMULATION_FILTER_VERSION:
        return None
    if not _compatible_daily_scan_timestamp(
        meta.get("snapshot_scanned_at"), scanned_at
    ):
        return None
    if int(meta.get("included_row_count") or 0) != int(source_meta.get("included_row_count") or 0):
        return None
    if (
        _same_scan_timestamp(meta.get("snapshot_scanned_at"), scanned_at)
        and int(meta.get("included_bullish_count") or 0)
        != int(source_meta.get("included_bullish_count") or 0)
    ):
        return None
    if int(meta.get("raw_row_count") or 0) != int(source_meta.get("raw_row_count") or 0):
        return None
    if int(payload.get("schema_version") or 0) not in _SUPPORTED_PUBLIC_SIMULATION_BASE_SCHEMA_VERSIONS:
        return None
    if not isinstance(payload.get("symbol_meta"), list):
        return None
    if not isinstance(payload.get("replays"), list):
        return None
    if not _public_simulation_base_covers_window(payload, required_window=required_window):
        return None
    if not _public_simulation_base_matches_membership(
        payload,
        membership_identity,
        anomaly_source,
    ):
        return None
    if not _public_simulation_inputs_match(payload, source_rows, scanned_at=scanned_at):
        return None
    return payload


def _normalize_public_simulation_window(value: Any) -> str:
    normalized = str(value or "1m").strip().lower()
    return normalized if normalized in _PUBLIC_SIMULATION_WINDOW_BARS else "1m"


def _public_anomaly_score_parameters(
    *,
    short_today_weight: float | None = None,
    short_5d_weight: float | None = None,
    short_flow_weight: float | None = None,
    short_value_ratio_weight: float | None = None,
    short_value_spike_weight: float | None = None,
    risk_range_scale: float | None = None,
) -> dict[str, Any]:
    """Expose only the reviewed simulation grid; this never changes runtime orders."""
    from domains.anomaly.scoring_policy import normalize_anomaly_score_parameters

    profile = normalize_anomaly_score_parameters(None)
    windows = dict(profile["short_window_weights"])
    composite = dict(profile["composite_weights"])
    evidence = dict(profile["short_evidence_weights"])

    if short_today_weight is not None:
        if not math.isfinite(short_today_weight) or not 0.0 <= short_today_weight <= 100.0:
            raise ApiError(422, "invalid_anomaly_parameter", "anomaly_short_today_weight must be between 0 and 100")
        windows["short_today"] = short_today_weight
    if short_5d_weight is not None:
        if not math.isfinite(short_5d_weight) or not 0.0 <= short_5d_weight <= 100.0:
            raise ApiError(422, "invalid_anomaly_parameter", "anomaly_short_5d_weight must be between 0 and 100")
        windows["short_5d"] = short_5d_weight
    windows["short_20d"] = 100.0 - windows["short_today"] - windows["short_5d"]
    if windows["short_20d"] < 0.0:
        raise ApiError(
            422,
            "invalid_anomaly_parameter",
            "anomaly short window weights must not exceed 100 in total",
        )

    if short_flow_weight is not None:
        if not math.isfinite(short_flow_weight) or not 0.0 <= short_flow_weight <= 100.0:
            raise ApiError(422, "invalid_anomaly_parameter", "anomaly_short_flow_weight must be between 0 and 100")
        composite["short_flow"] = short_flow_weight
        composite["loan_balance"] = 100.0 - short_flow_weight

    for parameter_name, weight, evidence_key in (
        ("anomaly_short_value_ratio_weight", short_value_ratio_weight, "trade_value_ratio"),
        ("anomaly_short_value_spike_weight", short_value_spike_weight, "trade_value_spike"),
    ):
        if weight is None:
            continue
        if not math.isfinite(weight) or not 0.0 <= weight <= 100.0:
            raise ApiError(422, "invalid_anomaly_parameter", f"{parameter_name} must be between 0 and 100")
        evidence[evidence_key] = weight
    evidence["volume_ratio_flow"] = 100.0 - evidence["trade_value_ratio"] - evidence["trade_value_spike"]
    if evidence["volume_ratio_flow"] < 0.0:
        raise ApiError(
            422,
            "invalid_anomaly_parameter",
            "anomaly short evidence weights must sum to at most 100",
        )

    scale = 1.0 if risk_range_scale is None else risk_range_scale
    if scale not in {0.8, 1.0, 1.2}:
        raise ApiError(422, "invalid_anomaly_parameter", "anomaly_risk_range_scale is unsupported")
    profile.update(
        {
            "short_window_weights": windows,
            "composite_weights": composite,
            "short_evidence_weights": evidence,
            "short_ratio_risk_start_pct": 10.0,
            "short_ratio_risk_full_pct": 10.0 + (40.0 - 10.0) * scale,
            "short_value_ratio_risk_start_pct": 10.0,
            "short_value_ratio_risk_full_pct": 10.0 + (40.0 - 10.0) * scale,
            "short_value_multiple_risk_start": 2.0,
            "short_value_multiple_risk_full": 2.0 + (6.0 - 2.0) * scale,
            "loan_change_risk_start_pct": 10.0,
            "loan_change_risk_full_pct": 10.0 + (50.0 - 10.0) * scale,
        }
    )
    try:
        return normalize_anomaly_score_parameters(profile)
    except ValueError as exc:
        raise ApiError(422, "invalid_anomaly_parameter", str(exc)) from exc


def _public_simulation_base_covers_window(
    payload: dict[str, Any] | None,
    *,
    required_window: str,
) -> bool:
    if not isinstance(payload, dict):
        return False
    base_window = _normalize_public_simulation_window(payload.get("max_window"))
    safe_required_window = _normalize_public_simulation_window(required_window)
    symbol_meta = payload.get("symbol_meta")
    replays = payload.get("replays")
    has_complete_replay_membership = (
        isinstance(symbol_meta, list)
        and bool(symbol_meta)
        and isinstance(replays, list)
        and len(replays) == len(symbol_meta)
        and all(
            isinstance(replay, dict)
            and isinstance(replay.get("rows"), list)
            and bool(replay["rows"])
            for replay in replays
        )
    )
    return (
        has_complete_replay_membership
        and _PUBLIC_SIMULATION_WINDOW_BARS[base_window]
        >= _PUBLIC_SIMULATION_WINDOW_BARS[safe_required_window]
    )


def _write_public_shortterm_simulation_base(payload: dict[str, Any]) -> None:
    parent = _PUBLIC_SHORTTERM_SIMULATION_BASE_PATH.parent
    temporary_path = parent / f".{_PUBLIC_SHORTTERM_SIMULATION_BASE_PATH.name}.{uuid.uuid4().hex}.tmp"
    try:
        parent.mkdir(parents=True, exist_ok=True)
        temporary_path.write_text(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        temporary_path.replace(_PUBLIC_SHORTTERM_SIMULATION_BASE_PATH)
    except OSError:
        return
    finally:
        temporary_path.unlink(missing_ok=True)


def _public_simulation_base_number(value: Any, *, field: str, allow_none: bool = False) -> float | None:
    if value is None and allow_none:
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise ApiError(503, "invalid_simulation_base", f"simulation base has invalid {field}") from exc
    if not math.isfinite(numeric):
        raise ApiError(503, "invalid_simulation_base", f"simulation base has invalid {field}")
    return numeric


def _serialize_public_shortterm_simulation_base(
    payload: dict[str, Any],
    *,
    scanned_at: str,
    source_meta: dict[str, int],
    membership_identity: dict[str, Any],
) -> dict[str, Any]:
    """Project the replay cache through an explicit public field allowlist."""
    if int(payload.get("schema_version") or 0) not in _SUPPORTED_PUBLIC_SIMULATION_BASE_SCHEMA_VERSIONS:
        raise ApiError(503, "invalid_simulation_base", "simulation base schema is unsupported")
    if str(payload.get("max_window") or "") != "1y":
        raise ApiError(503, "invalid_simulation_base", "simulation base window is unsupported")
    raw_symbols = payload.get("symbol_meta")
    raw_replays = payload.get("replays")
    if not isinstance(raw_symbols, list) or not isinstance(raw_replays, list):
        raise ApiError(503, "invalid_simulation_base", "simulation base sections are missing")

    symbols: list[dict[str, Any]] = []
    symbol_codes: set[str] = set()
    for raw in raw_symbols:
        if not isinstance(raw, dict):
            raise ApiError(503, "invalid_simulation_base", "simulation base symbol row is invalid")
        code = str(raw.get("code") or "").strip()
        name = str(raw.get("name") or "").strip()
        group_key = str(raw.get("group_key") or "").strip()
        if not re.fullmatch(r"\d{6}", code) or not name or not group_key or code in symbol_codes:
            raise ApiError(503, "invalid_simulation_base", "simulation base symbol metadata is invalid")
        symbol_codes.add(code)
        symbols.append(
            {
                "code": code,
                "name": name,
                "group_key": group_key,
                "rs_score": round(_public_simulation_base_number(raw.get("rs_score"), field="symbol.rs_score") or 0.0, 4),
            }
        )

    replays: list[dict[str, Any]] = []
    replay_codes: set[str] = set()
    for raw in raw_replays:
        if not isinstance(raw, dict):
            raise ApiError(503, "invalid_simulation_base", "simulation base replay is invalid")
        code = str(raw.get("code") or "").strip()
        name = str(raw.get("name") or "").strip()
        raw_rows = raw.get("rows")
        if code not in symbol_codes or code in replay_codes or not name or not isinstance(raw_rows, list) or not raw_rows or len(raw_rows) > 252:
            raise ApiError(503, "invalid_simulation_base", "simulation base replay metadata is invalid")
        replay_codes.add(code)
        rows: list[dict[str, Any]] = []
        previous_date = ""
        for raw_row in raw_rows:
            if not isinstance(raw_row, dict):
                raise ApiError(503, "invalid_simulation_base", "simulation base replay row is invalid")
            date = str(raw_row.get("date") or "").strip()
            if not re.fullmatch(r"\d{8}", date) or date <= previous_date:
                raise ApiError(503, "invalid_simulation_base", "simulation base replay dates are invalid")
            previous_date = date
            close = _public_simulation_base_number(raw_row.get("close"), field="replay.close")
            open_price = _public_simulation_base_number(raw_row.get("open"), field="replay.open")
            high = _public_simulation_base_number(raw_row.get("high"), field="replay.high")
            low = _public_simulation_base_number(raw_row.get("low"), field="replay.low")
            if close is None or open_price is None or high is None or low is None or min(close, open_price, high, low) <= 0.0 or low > high:
                raise ApiError(503, "invalid_simulation_base", "simulation base replay prices are invalid")
            row = {
                "date": date,
                "close": round(close, 4),
                "open": round(open_price, 4),
                "high": round(high, 4),
                "low": round(low, 4),
                "trade_setup": str(raw_row.get("trade_setup") or "none"),
                "trade_side": str(raw_row.get("trade_side") or ""),
                "total_score": round(_public_simulation_base_number(raw_row.get("total_score"), field="replay.total_score") or 0.0, 4),
                "pattern_score": round(_public_simulation_base_number(raw_row.get("pattern_score"), field="replay.pattern_score") or 0.0, 4),
            }
            for required_raw_field in ("rs_gap", "similarity"):
                if required_raw_field not in raw_row:
                    raise ApiError(
                        503,
                        "invalid_simulation_base",
                        f"simulation base replay is missing {required_raw_field}",
                    )
            for field in (
                "rs_score",
                "rs_gap",
                "similarity",
                "quality_score",
                "gap20",
                "gap60",
                "atr",
                "vol_ratio",
                "stop_loss",
                "target_1",
            ):
                numeric = _public_simulation_base_number(raw_row.get(field), field=f"replay.{field}", allow_none=True)
                row[field] = round(numeric, 4) if numeric is not None else None
            rows.append(row)
        replays.append({"code": code, "name": name, "rows": rows})

    anomaly_history: list[dict[str, Any]] = []
    for raw in payload.get("anomaly_history") or []:
        if not isinstance(raw, dict):
            raise ApiError(503, "invalid_simulation_base", "simulation anomaly history is invalid")
        code = str(raw.get("code") or "").strip()
        raw_rows = raw.get("rows")
        if code not in symbol_codes or not isinstance(raw_rows, list):
            raise ApiError(503, "invalid_simulation_base", "simulation anomaly history metadata is invalid")
        rows: list[dict[str, Any]] = []
        previous_date = ""
        for raw_row in raw_rows:
            if not isinstance(raw_row, dict):
                raise ApiError(503, "invalid_simulation_base", "simulation anomaly history row is invalid")
            date = str(raw_row.get("date") or "").replace("-", "").strip()
            if not re.fullmatch(r"\d{8}", date) or date <= previous_date:
                raise ApiError(503, "invalid_simulation_base", "simulation anomaly history dates are invalid")
            previous_date = date
            row: dict[str, Any] = {
                "date": date,
                "net_short_as_of_date": raw_row.get("net_short_as_of_date"),
                "availability_status": str(raw_row.get("availability_status") or "derived_unverified"),
            }
            for field in (
                "short_trade_ratio",
                "short_trade_ratio_5d",
                "short_trade_ratio_20d",
                "short_trade_value_ratio",
                "short_trade_value_40d_multiple",
                "net_short_balance_ratio",
                "net_short_balance_change_5d_pct",
                "loan_change_5d_pct",
            ):
                numeric = _public_simulation_base_number(
                    raw_row.get(field),
                    field=f"anomaly.{field}",
                    allow_none=True,
                )
                row[field] = round(numeric, 4) if numeric is not None else None
            rows.append(row)
        if rows:
            anomaly_history.append({"code": code, "rows": rows})

    if len(symbols) != int(source_meta.get("included_row_count") or 0) or len(replays) != len(symbols):
        raise ApiError(503, "invalid_simulation_base", "simulation base coverage does not match the public snapshot")
    if not _public_simulation_base_matches_membership(
        {**payload, "symbol_meta": symbols, "replays": replays},
        membership_identity,
    ):
        raise ApiError(
            503,
            "invalid_simulation_base",
            "simulation base membership does not match the current public scanner",
        )
    return {
        "schema_version": _PUBLIC_SIMULATION_BASE_SCHEMA_VERSION,
        "base_id": str(payload.get("base_id") or ""),
        "max_window": "1y",
        "symbol_meta": symbols,
        "replays": replays,
        "anomaly_history": anomaly_history,
        "meta": {
            **_public_replay_input_meta(dict(payload.get("meta") or {})),
            **{
                key: value
                for key, value in dict(payload.get("meta") or {}).items()
                if key
                in {
                    "base_id",
                    "simulation_logic_version",
                    "rs_scoring_version",
                    "universe_id",
                    "universe_count",
                    "membership_fingerprint",
                    "membership_mode",
                    "selection_mode",
                    "signal_price_cutoff",
                    "execution_price_basis",
                    "anomaly_history_mode",
                    "anomaly_scoring_version",
                    "anomaly_history_row_count",
                    "replay_row_count",
                    "rs_component_row_count",
                    "rs_component_coverage_ratio",
                    "anomaly_snapshot_id",
                    "anomaly_snapshot_universe_fingerprint",
                    "anomaly_snapshot_artifact_fingerprint",
                }
            },
            "snapshot_scanned_at": scanned_at,
            "simulation_filter_version": _PUBLIC_SHORTTERM_SIMULATION_FILTER_VERSION,
            **source_meta,
        },
    }


def _public_shortterm_simulation_replay_base_payload() -> dict[str, Any]:
    board = None
    try:
        board = _operator_longterm_board()
    except Exception:
        board = None
    snapshot_meta = _unwrap_ok(_delegate("meta_snapshot")) or {}
    snapshot_rows = _public_scan_rows_from_snapshot(board=board)
    effective_snapshot_meta = _effective_public_scan_snapshot_meta(snapshot_rows, snapshot_meta)
    raw_rows = _slice_public_scan_rows(snapshot_rows, effective_snapshot_meta)
    rows, source_meta = _filter_public_simulation_rows(raw_rows)
    membership_identity = _public_simulation_membership_identity(rows)
    anomaly_source = _anomaly_history_source(set(membership_identity["codes"]))
    scanned_at = str(snapshot_meta.get("scanned_at") or "")
    if not scanned_at:
        raise ApiError(503, "invalid_simulation_base", "public simulation snapshot timestamp is missing")
    source_token = _simulation_source_token(rows)
    base_cache_key = (
        source_token,
        _file_revision(_PUBLIC_SHORTTERM_SIMULATION_BASE_PATH),
        scanned_at,
        source_meta["raw_row_count"],
        source_meta["included_row_count"],
        source_meta["included_bullish_count"],
        membership_identity["fingerprint"],
        *_anomaly_source_cache_identity(anomaly_source),
    )
    base_payload = _PUBLIC_SHORTTERM_SIMULATION_BASE_CACHE.get(base_cache_key)
    if (
        not _public_simulation_base_covers_window(
            base_payload,
            required_window="1y",
        )
        or not _public_simulation_base_matches_membership(
            base_payload,
            membership_identity,
            anomaly_source,
        )
        or not _public_simulation_inputs_match(base_payload, rows, scanned_at=scanned_at)
    ):
        base_payload = None
    if base_payload is None:
        base_payload = _load_static_public_shortterm_simulation_base(
            scanned_at,
            source_meta=source_meta,
            membership_identity=membership_identity,
            anomaly_source=anomaly_source,
            required_window="1y",
            source_rows=rows,
        )
    if base_payload is None:
        build_shortterm_simulation_base, _ = _load_public_simulation_helpers()
        operator_api = _load_operator_api()
        base_payload = build_shortterm_simulation_base(
            snapshot_rows=rows,
            load_daily_df=lambda code: _load_simulation_daily(code, scanned_at),
            max_window="1y",
            anomaly_history_by_code=anomaly_source["history_by_code"],
            anomaly_scoring_version=str(anomaly_source.get("scoring_version") or ""),
        )
        if _simulation_source_token(rows) != source_token:
            raise ApiError(503, "simulation_inputs_changed", "daily inputs changed during replay build; retry after collection")
        _attach_anomaly_source_identity(base_payload, anomaly_source)
        base_payload["meta"] = {
            **dict(base_payload.get("meta") or {}),
            "snapshot_scanned_at": scanned_at,
            "simulation_filter_version": _PUBLIC_SHORTTERM_SIMULATION_FILTER_VERSION,
            **source_meta,
        }
        if not _public_simulation_base_matches_membership(
            base_payload,
            membership_identity,
            anomaly_source,
        ):
            raise ApiError(
                503,
                "invalid_simulation_base",
                "rebuilt simulation base does not cover the current public scanner membership",
            )
        _write_public_shortterm_simulation_base(base_payload)
    _PUBLIC_SHORTTERM_SIMULATION_BASE_CACHE.clear()
    _PUBLIC_SHORTTERM_SIMULATION_BASE_CACHE[base_cache_key] = base_payload
    if _simulation_source_token(rows) != source_token:
        raise ApiError(503, "simulation_inputs_changed", "daily inputs changed during replay read; retry after collection")
    return _serialize_public_shortterm_simulation_base(
        base_payload,
        scanned_at=scanned_at,
        source_meta=source_meta,
        membership_identity=membership_identity,
    )


def _load_static_public_shortterm_simulation_summary(
    scanned_at: str,
    *,
    membership_identity: dict[str, Any],
    anomaly_source: dict[str, Any],
    window: str,
    industry: str,
    top_n: int,
    min_total_score: float = 55.0,
    start_date: str | None = None,
    end_date: str | None = None,
    score_preset: str = "default",
    score_weights: dict[str, Any] | None = None,
    quality_weights: dict[str, Any] | None = None,
    rs_score_parameters: dict[str, Any] | None = None,
    anomaly_risk_weights: dict[str, Any] | None = None,
    anomaly_score_parameters: dict[str, Any] | None = None,
    source_rows=None,
    expected_base_id=None,
) -> dict[str, Any] | None:
    if not scanned_at or not _PUBLIC_SHORTTERM_SIMULATION_SUMMARY_PATH.is_file():
        return None
    has_custom_weights = (
        bool(score_weights)
        or bool(quality_weights)
        or bool(rs_score_parameters)
        or bool(anomaly_risk_weights)
        or bool(anomaly_score_parameters)
        or str(score_preset or "default") != "default"
    )
    has_custom_range = bool(start_date) or bool(end_date)
    if (
        window != "1m"
        or industry != "all"
        or int(top_n) != 5
        or float(min_total_score) != 55.0
        or has_custom_range
        or has_custom_weights
    ):
        return None
    try:
        payload = json.loads(_PUBLIC_SHORTTERM_SIMULATION_SUMMARY_PATH.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    meta = payload.get("meta")
    if not isinstance(meta, dict):
        return None
    if int(meta.get("simulation_filter_version") or 0) != _PUBLIC_SHORTTERM_SIMULATION_FILTER_VERSION:
        return None
    if str(meta.get("snapshot_scanned_at") or "") != scanned_at:
        return None
    if (
        int(meta.get("universe_count") or 0)
        != int(membership_identity["count"])
        or str(meta.get("membership_fingerprint") or "")
        != str(membership_identity["fingerprint"])
    ):
        return None
    if not _anomaly_metadata_matches_source(meta, anomaly_source):
        return None
    if "excluded_bullish_count" not in meta:
        return None
    if not isinstance(payload.get("models"), dict):
        return None
    filters = payload.get("filters")
    if not isinstance(filters, dict) or str(filters.get("window") or "") != window:
        return None
    if not _public_simulation_inputs_match(payload, source_rows, scanned_at=scanned_at):
        return None
    if expected_base_id and meta.get("base_id") != expected_base_id:
        return None
    return payload


def _public_shortterm_simulation_payload(
    *,
    window: str,
    industry: str,
    top_n: int,
    min_total_score: float = 55.0,
    start_date: str | None = None,
    end_date: str | None = None,
    score_preset: str = "default",
    score_weights: dict[str, Any] | None = None,
    quality_weights: dict[str, Any] | None = None,
    rs_score_parameters: dict[str, Any] | None = None,
    anomaly_risk_weights: dict[str, Any] | None = None,
    anomaly_score_parameters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    window = _normalize_public_simulation_window(window)
    board = None
    try:
        board = _operator_longterm_board()
    except Exception:
        board = None
    snapshot_meta = _unwrap_ok(_delegate("meta_snapshot")) or {}
    snapshot_rows = _public_scan_rows_from_snapshot(board=board)
    effective_snapshot_meta = _effective_public_scan_snapshot_meta(snapshot_rows, snapshot_meta)
    raw_rows = _slice_public_scan_rows(snapshot_rows, effective_snapshot_meta)
    rows, source_meta = _filter_public_simulation_rows(raw_rows)
    membership_identity = _public_simulation_membership_identity(rows)
    anomaly_source = _anomaly_history_source(set(membership_identity["codes"]))
    scanned_at = str(snapshot_meta.get("scanned_at") or "")
    source_token = _simulation_source_token(rows)
    cache_key = (
        source_token,
        _file_revision(_PUBLIC_SHORTTERM_SIMULATION_BASE_PATH),
        _file_revision(_PUBLIC_SHORTTERM_SIMULATION_SUMMARY_PATH),
        scanned_at,
        source_meta["raw_row_count"],
        source_meta["included_row_count"],
        source_meta["excluded_bullish_count"],
        window,
        industry,
        int(top_n),
        round(float(min_total_score), 2),
        str(start_date or ""),
        str(end_date or ""),
        json.dumps(score_weights or {}, sort_keys=True, ensure_ascii=False),
        json.dumps(quality_weights or {}, sort_keys=True, ensure_ascii=False),
        json.dumps(rs_score_parameters or {}, sort_keys=True, ensure_ascii=False),
        json.dumps(anomaly_risk_weights or {}, sort_keys=True, ensure_ascii=False),
        json.dumps(anomaly_score_parameters or {}, sort_keys=True, ensure_ascii=False),
        str(score_preset or "default"),
        membership_identity["fingerprint"],
        *_anomaly_source_cache_identity(anomaly_source),
    )
    cached = _PUBLIC_SHORTTERM_SIMULATION_CACHE.get(cache_key)
    if cached is not None:
        if _simulation_source_token(rows) != source_token:
            raise ApiError(503, "simulation_inputs_changed", "daily inputs changed during replay read; retry after collection")
        return cached

    base_cache_key = (
        source_token,
        _file_revision(_PUBLIC_SHORTTERM_SIMULATION_BASE_PATH),
        scanned_at,
        source_meta["raw_row_count"],
        source_meta["included_row_count"],
        source_meta["included_bullish_count"],
        membership_identity["fingerprint"],
        *_anomaly_source_cache_identity(anomaly_source),
    )
    base_payload = _PUBLIC_SHORTTERM_SIMULATION_BASE_CACHE.get(base_cache_key)
    if (
        not _public_simulation_base_covers_window(
            base_payload,
            required_window=window,
        )
        or not _public_simulation_base_matches_membership(
            base_payload,
            membership_identity,
            anomaly_source,
        )
        or not _public_simulation_inputs_match(base_payload, rows, scanned_at=scanned_at)
    ):
        base_payload = None
    if base_payload is None:
        base_payload = _load_static_public_shortterm_simulation_base(
            scanned_at,
            source_meta=source_meta,
            membership_identity=membership_identity,
            anomaly_source=anomaly_source,
            required_window=window,
            source_rows=rows,
        )
        if base_payload is not None:
            _PUBLIC_SHORTTERM_SIMULATION_BASE_CACHE.clear()
            _PUBLIC_SHORTTERM_SIMULATION_BASE_CACHE[base_cache_key] = base_payload

    static_payload = _load_static_public_shortterm_simulation_summary(
        scanned_at,
        source_rows=rows,
        expected_base_id=base_payload.get("base_id") if base_payload else None,
        membership_identity=membership_identity,
        anomaly_source=anomaly_source,
        window=window,
        industry=industry,
        top_n=top_n,
        min_total_score=min_total_score,
        start_date=start_date,
        end_date=end_date,
        score_preset=score_preset,
        score_weights=score_weights,
        quality_weights=quality_weights,
        rs_score_parameters=rs_score_parameters,
        anomaly_risk_weights=anomaly_risk_weights,
        anomaly_score_parameters=anomaly_score_parameters,
    )
    if static_payload is not None:
        if _simulation_source_token(rows) != source_token:
            raise ApiError(503, "simulation_inputs_changed", "daily inputs changed during replay read; retry after collection")
        _PUBLIC_SHORTTERM_SIMULATION_CACHE.clear()
        _PUBLIC_SHORTTERM_SIMULATION_CACHE[cache_key] = static_payload
        return static_payload

    build_shortterm_simulation_base, summarize_shortterm_simulation_base = _load_public_simulation_helpers()

    if base_payload is not None:
        payload = summarize_shortterm_simulation_base(
            base_payload,
            window=window,
            industry=industry,
            top_n=top_n,
            min_total_score=min_total_score,
            start_date=start_date,
            end_date=end_date,
            score_preset=score_preset,
            score_weights=score_weights,
            quality_weights=quality_weights,
            rs_score_parameters=rs_score_parameters,
            anomaly_risk_weights=anomaly_risk_weights,
            anomaly_score_parameters=anomaly_score_parameters,
        )
    else:
        operator_api = _load_operator_api()
        base_payload = build_shortterm_simulation_base(
            snapshot_rows=rows,
            load_daily_df=lambda code: _load_simulation_daily(code, scanned_at),
            max_window=window,
            anomaly_history_by_code=anomaly_source["history_by_code"],
            anomaly_scoring_version=str(anomaly_source.get("scoring_version") or ""),
        )
        if _simulation_source_token(rows) != source_token:
            raise ApiError(503, "simulation_inputs_changed", "daily inputs changed during replay build; retry after collection")
        _attach_anomaly_source_identity(base_payload, anomaly_source)
        base_payload["meta"] = {
            **dict(base_payload.get("meta") or {}),
            "snapshot_scanned_at": snapshot_meta.get("scanned_at"),
            "simulation_filter_version": _PUBLIC_SHORTTERM_SIMULATION_FILTER_VERSION,
            **source_meta,
        }
        if not _public_simulation_base_matches_membership(
            base_payload,
            membership_identity,
            anomaly_source,
        ):
            raise ApiError(
                503,
                "invalid_simulation_base",
                "rebuilt simulation base does not cover the current public scanner membership",
            )
        _write_public_shortterm_simulation_base(base_payload)
        _PUBLIC_SHORTTERM_SIMULATION_BASE_CACHE.clear()
        _PUBLIC_SHORTTERM_SIMULATION_BASE_CACHE[base_cache_key] = base_payload
        payload = summarize_shortterm_simulation_base(
            base_payload,
            window=window,
            industry=industry,
            top_n=top_n,
            min_total_score=min_total_score,
            start_date=start_date,
            end_date=end_date,
            score_preset=score_preset,
            score_weights=score_weights,
            quality_weights=quality_weights,
            rs_score_parameters=rs_score_parameters,
            anomaly_risk_weights=anomaly_risk_weights,
            anomaly_score_parameters=anomaly_score_parameters,
        )
    payload["coverage"] = {
        **dict(payload.get("coverage") or {}),
        "source_symbols": source_meta["included_row_count"],
        "excluded_symbols": source_meta["excluded_row_count"],
    }
    payload["meta"] = {
        **_public_replay_input_meta(dict(base_payload.get("meta") or {})),
        **{
            key: value
            for key, value in dict(base_payload.get("meta") or {}).items()
            if key
            in {
                "base_id",
                "simulation_logic_version",
                "rs_scoring_version",
                "universe_id",
                "universe_count",
                "membership_fingerprint",
                "membership_mode",
                "selection_mode",
                "signal_price_cutoff",
                "execution_price_basis",
                "anomaly_history_mode",
                "anomaly_scoring_version",
                "anomaly_history_row_count",
                    "replay_row_count",
                    "rs_component_row_count",
                    "rs_component_coverage_ratio",
                "anomaly_snapshot_id",
                "anomaly_snapshot_universe_fingerprint",
                "anomaly_snapshot_artifact_fingerprint",
            }
        },
        "snapshot_scanned_at": snapshot_meta.get("scanned_at"),
        "simulation_filter_version": _PUBLIC_SHORTTERM_SIMULATION_FILTER_VERSION,
        **source_meta,
    }
    _PUBLIC_SHORTTERM_SIMULATION_CACHE.clear()
    _PUBLIC_SHORTTERM_SIMULATION_CACHE[cache_key] = payload
    if _simulation_source_token(rows) != source_token:
        raise ApiError(503, "simulation_inputs_changed", "daily inputs changed during replay read; retry after collection")
    return payload


def _candidate_weight_grid() -> list[dict[str, float]]:
    weights: list[dict[str, float]] = []
    seen: set[tuple[float, float, float]] = set()

    def add(rs: float, chart: float, quality: float) -> None:
        key = (rs, chart, quality)
        if key in seen:
            return
        seen.add(key)
        weights.append({"rs": rs, "chart": chart, "quality": quality})

    add(50.0, 35.0, 15.0)
    for quality in (10.0, 15.0, 20.0):
        for rs in range(30, 75, 5):
            chart = 100.0 - float(rs) - quality
            if 15.0 <= chart <= 60.0:
                add(float(rs), chart, quality)
    return weights


def _public_shortterm_weight_grid_payload(
    *,
    window: str = "1m",
    anomaly_risk_weights: dict[str, Any] | None = None,
) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    shared_meta: dict[str, Any] = {}
    grid_started = time.perf_counter()
    for combination_index, weights in enumerate(_candidate_weight_grid(), start=1):
        combination_started = time.perf_counter()
        summary = _public_shortterm_simulation_payload(
            window=window,
            industry="all",
            top_n=5,
            score_preset="custom",
            score_weights=weights,
            quality_weights=None,
            anomaly_risk_weights=anomaly_risk_weights,
        )
        plan_guard = dict((summary.get("models") or {}).get("recommendation_plan_guard") or {})
        filters = dict(summary.get("filters") or {})
        shared_meta = dict(summary.get("meta") or shared_meta)
        shared_meta["fees_slippage_included"] = bool(
            (summary.get("methodology") or {}).get("fees_slippage_included")
        )
        shared_meta["price_basis"] = str((summary.get("methodology") or {}).get("price_basis") or "")
        results.append(
            {
                "weights": {
                    "rs": weights["rs"],
                    "pattern": weights["chart"],
                    "quality": weights["quality"],
                },
                "metrics": {
                    key: plan_guard.get(key)
                    for key in (
                        "cumulative_return_pct",
                        "max_drawdown_pct",
                        "win_rate_pct",
                        "average_trade_return_pct",
                        "trade_count",
                    )
                },
                "filters": {
                    key: filters.get(key)
                    for key in (
                        "window",
                        "start_date",
                        "end_date",
                        "top_n",
                        "anomaly_risk_weights",
                    )
                },
                "combination_index": combination_index,
                "duration_seconds": round(
                    time.perf_counter() - combination_started,
                    6,
                ),
            }
        )
    durations = [float(item["duration_seconds"]) for item in results]
    total_duration_seconds = round(time.perf_counter() - grid_started, 6)
    return {
        "grid_version": _PUBLIC_WEIGHT_GRID_VERSION,
        "window": window,
        "results": results,
        "meta": shared_meta,
        "anomaly_risk_weights": (
            (results[0].get("filters") or {}).get("anomaly_risk_weights")
            if results
            else None
        ),
        "timing": {
            "clock": "monotonic",
            "combination_count": len(results),
            "completed_count": len(results),
            "total_duration_seconds": total_duration_seconds,
            "sum_combination_duration_seconds": round(sum(durations), 6),
            "average_combination_duration_seconds": (
                round(sum(durations) / len(durations), 6) if durations else 0.0
            ),
            "min_combination_duration_seconds": (
                round(min(durations), 6) if durations else 0.0
            ),
            "max_combination_duration_seconds": (
                round(max(durations), 6) if durations else 0.0
            ),
        },
        "promotion_eligible": bool(
            shared_meta.get("membership_mode") == "point_in_time_membership"
            and shared_meta.get("fees_slippage_included") is True
            and shared_meta.get("price_basis") == "next_session_open"
            and shared_meta.get("universe_id") == "public_scan_common_equity_v1"
            and int(shared_meta.get("universe_count") or 0) > 0
            and bool(re.fullmatch(r"[0-9a-f]{64}", str(shared_meta.get("membership_fingerprint") or "")))
            and shared_meta.get("simulation_logic_version") == "shortterm-pit-next-open-v2"
            and shared_meta.get("rs_scoring_version") == "industry-lead-lag-daily-role-max-v1"
            and shared_meta.get("anomaly_history_mode") == "point_in_time_scored"
        ),
    }


def _longterm_persistence_profile(return_3m: Any, return_6m: Any, return_12m: Any) -> tuple[int | None, str]:
    r3 = _longterm_metric_float(return_3m)
    r6 = _longterm_metric_float(return_6m)
    r12 = _longterm_metric_float(return_12m)
    if r3 is None and r6 is None and r12 is None:
        return None, "데이터 부족"
    score = 0
    if r3 is not None and r3 > 0:
        score += 1
    if r6 is not None and r6 > 0:
        score += 1
    if r3 is not None and r12 is not None and r3 > r12:
        score += 1
    if score >= 3:
        return 3, "3/3 유지"
    if score == 2:
        return 2, "2/3 유지"
    if score == 1:
        return 1, "1/3 확인"
    return 0, "끊김"


def _build_public_longterm_projection(board: dict[str, Any] | None) -> dict[str, Any]:
    candidates = _public_longterm_candidates(board)
    grouped: dict[str, dict[str, Any]] = {}

    universe_avg_5d = _longterm_metric_average([candidate.get("return_5d_pct") for candidate in candidates])
    universe_avg_1m = _longterm_metric_average([candidate.get("return_1m_pct") for candidate in candidates])
    universe_avg_3m = _longterm_metric_average([candidate.get("return_3m_pct") for candidate in candidates])
    universe_avg_6m = _longterm_metric_average([candidate.get("return_6m_pct") for candidate in candidates])
    universe_avg_12m = _longterm_metric_average([candidate.get("return_12m_pct") for candidate in candidates])

    for candidate in candidates:
        group_key = str(candidate.get("group_key") or "").strip() or "other"
        entry = grouped.setdefault(
            group_key,
            {
                "group_key": group_key,
                "industry": group_key,
                "candidates": [],
                "sub_industries": set(),
                "raw_industries": set(),
                "raw_sub_industries": set(),
            },
        )
        entry["candidates"].append(candidate)
        raw_industry = str(candidate.get("industry") or "").strip()
        if raw_industry:
            entry["raw_industries"].add(raw_industry)
        sub_industry = str(candidate.get("sub_industry") or "").strip()
        if sub_industry:
            entry["sub_industries"].add(sub_industry)
            entry["raw_sub_industries"].add(sub_industry)

    annotated_candidates: list[dict[str, Any]] = []
    industries: list[dict[str, Any]] = []

    for group_key, entry in grouped.items():
        industry_candidates = list(entry["candidates"])
        avg_return_5d = _longterm_metric_average([candidate.get("return_5d_pct") for candidate in industry_candidates])
        avg_return_1m = _longterm_metric_average([candidate.get("return_1m_pct") for candidate in industry_candidates])
        avg_return_3m = _longterm_metric_average([candidate.get("return_3m_pct") for candidate in industry_candidates])
        avg_return_6m = _longterm_metric_average([candidate.get("return_6m_pct") for candidate in industry_candidates])
        avg_return_12m = _longterm_metric_average([candidate.get("return_12m_pct") for candidate in industry_candidates])
        persistence_score, persistence_label = _longterm_persistence_profile(avg_return_3m, avg_return_6m, avg_return_12m)

        ordered_candidates = sorted(
            industry_candidates,
            key=lambda candidate: (
                float(candidate.get("longterm_score") or float("-inf")),
                float(candidate.get("return_3m_pct") or float("-inf")),
                str(candidate.get("code") or ""),
            ),
            reverse=True,
        )
        leader_count = 0
        total_count = len(ordered_candidates)

        for index, candidate in enumerate(ordered_candidates, start=1):
            candidate_return_5d = _longterm_metric_float(candidate.get("return_5d_pct"))
            candidate_return_1m = _longterm_metric_float(candidate.get("return_1m_pct"))
            candidate_return_3m = _longterm_metric_float(candidate.get("return_3m_pct"))
            candidate_return_6m = _longterm_metric_float(candidate.get("return_6m_pct"))
            candidate_return_12m = _longterm_metric_float(candidate.get("return_12m_pct"))
            candidate_persistence_score, candidate_persistence_label = _longterm_persistence_profile(
                candidate_return_3m,
                candidate_return_6m,
                candidate_return_12m,
            )
            excess_return_5d = None if candidate_return_5d is None or avg_return_5d is None else candidate_return_5d - avg_return_5d
            excess_return_1m = None if candidate_return_1m is None or avg_return_1m is None else candidate_return_1m - avg_return_1m
            excess_return_3m = None if candidate_return_3m is None or avg_return_3m is None else candidate_return_3m - avg_return_3m
            excess_return_6m = None if candidate_return_6m is None or avg_return_6m is None else candidate_return_6m - avg_return_6m
            excess_return_12m = None if candidate_return_12m is None or avg_return_12m is None else candidate_return_12m - avg_return_12m
            if (
                candidate_persistence_score is not None
                and candidate_persistence_score >= 2
                and excess_return_3m is not None
                and excess_return_3m > 0
            ):
                leader_count += 1
            annotated_candidates.append(
                {
                    **candidate,
                    "industry_excess_return_5d_pct": _longterm_metric_round(excess_return_5d),
                    "industry_excess_return_1m_pct": _longterm_metric_round(excess_return_1m),
                    "industry_excess_return_3m_pct": _longterm_metric_round(excess_return_3m),
                    "industry_excess_return_6m_pct": _longterm_metric_round(excess_return_6m),
                    "industry_excess_return_12m_pct": _longterm_metric_round(excess_return_12m),
                    "industry_relative_rank": index,
                    "industry_relative_percentile": _longterm_metric_round(index / total_count * 100.0, 1) if total_count else None,
                    "industry_persistence_3m_score": candidate_persistence_score,
                    "industry_persistence_3m_label": candidate_persistence_label,
                }
            )

        industries.append(
            {
                "industry": group_key,
                "group_key": group_key,
                "candidate_count": total_count,
                "sub_industries": sorted(entry["sub_industries"]),
                "raw_industries": sorted(entry["raw_industries"]),
                "raw_sub_industries": sorted(entry["raw_sub_industries"]),
                "avg_return_5d_pct": _longterm_metric_round(avg_return_5d),
                "avg_return_1m_pct": _longterm_metric_round(avg_return_1m),
                "avg_return_3m_pct": _longterm_metric_round(avg_return_3m),
                "avg_return_6m_pct": _longterm_metric_round(avg_return_6m),
                "avg_return_12m_pct": _longterm_metric_round(avg_return_12m),
                "baseline_return_5d_pct": _longterm_metric_round(universe_avg_5d),
                "baseline_return_1m_pct": _longterm_metric_round(universe_avg_1m),
                "baseline_return_3m_pct": _longterm_metric_round(universe_avg_3m),
                "baseline_return_6m_pct": _longterm_metric_round(universe_avg_6m),
                "baseline_return_12m_pct": _longterm_metric_round(universe_avg_12m),
                "excess_return_5d_pct": _longterm_metric_round(None if avg_return_5d is None or universe_avg_5d is None else avg_return_5d - universe_avg_5d),
                "excess_return_1m_pct": _longterm_metric_round(None if avg_return_1m is None or universe_avg_1m is None else avg_return_1m - universe_avg_1m),
                "excess_return_3m_pct": _longterm_metric_round(None if avg_return_3m is None or universe_avg_3m is None else avg_return_3m - universe_avg_3m),
                "excess_return_6m_pct": _longterm_metric_round(None if avg_return_6m is None or universe_avg_6m is None else avg_return_6m - universe_avg_6m),
                "excess_return_12m_pct": _longterm_metric_round(None if avg_return_12m is None or universe_avg_12m is None else avg_return_12m - universe_avg_12m),
                "persistence_3m_score": persistence_score,
                "persistence_3m_label": persistence_label,
                "leader_count": leader_count,
                "leader_ratio": _longterm_metric_round(leader_count / total_count * 100.0, 1) if total_count else None,
            }
        )

    industries.sort(
        key=lambda item: (
            -int(item.get("candidate_count") or 0),
            str(item.get("group_key") or item.get("industry") or ""),
        )
    )
    return {
        "candidates": annotated_candidates,
        "industries": industries,
    }


def _public_longterm_themes(board: dict[str, Any] | None) -> list[dict[str, Any]]:
    themes: list[dict[str, Any]] = []
    for item in (board or {}).get("themes") or []:
        theme = _public_longterm_theme(item)
        if theme is not None:
            themes.append(theme)
    return themes


def _public_longterm_summary_payload(board: dict[str, Any] | None) -> dict[str, Any]:
    projection = _build_public_longterm_projection(board)
    payload = _public_longterm_meta(board)
    payload["candidates"] = projection["candidates"]
    payload["themes"] = _public_longterm_themes(board)
    return payload


def _public_longterm_taxonomy_payload(board: dict[str, Any] | None) -> dict[str, Any]:
    projection = _build_public_longterm_projection(board)
    payload = _public_longterm_meta(board)
    payload["industries"] = projection["industries"]
    payload["news_topics"] = []
    payload["sector_aliases"] = []
    payload["industry_keyword_overrides"] = []
    payload["code_overrides"] = []
    return payload


def _public_longterm_theme_map_payload(board: dict[str, Any] | None) -> dict[str, Any]:
    candidates = _public_longterm_candidates(board)
    themes = _public_longterm_themes(board)

    candidate_samples: dict[str, list[dict[str, str]]] = {}
    for candidate in candidates:
        sample = {"code": candidate["code"], "name": candidate["name"]}
        for theme_id in candidate.get("linked_themes") or []:
            candidate_samples.setdefault(theme_id, []).append(sample)

    mapped_themes: list[dict[str, Any]] = []
    mapped_theme_ids: set[str] = set()
    for theme in themes:
        theme_id = str(theme.get("theme_id") or "").strip()
        samples = candidate_samples.get(theme_id, [])
        mapped_theme_ids.add(theme_id)
        mapped_themes.append(
            {
                **theme,
                "sample_candidates": samples[:12],
                "linked_candidate_count": len(samples),
            }
        )
    for theme_id, samples in candidate_samples.items():
        if theme_id in mapped_theme_ids:
            continue
        mapped_themes.append(
            {
                "theme_id": theme_id,
                "theme_name": theme_id.replace("_", " "),
                "candidate_count": len(samples),
                "status": "watch_only",
                "reason": "linked_from_public_candidates",
                "watch_only": True,
                "last_updated_at": None,
                "sample_candidates": samples[:12],
                "linked_candidate_count": len(samples),
            }
        )

    mapped_themes.sort(
        key=lambda item: (
            int(item.get("candidate_count") or item.get("linked_candidate_count") or 0),
            str(item.get("theme_id") or ""),
        ),
        reverse=True,
    )

    payload = _public_longterm_meta(board)
    payload["themes"] = mapped_themes
    return payload


def _public_longterm_evidence_payload(board: dict[str, Any] | None) -> dict[str, Any]:
    candidates = _public_longterm_candidates(board)
    counts = {
        "candidates": len(candidates),
        "core_review": 0,
        "watch_review": 0,
        "risk_review": 0,
        "data_check": 0,
        "score_input_ready": 0,
        "official_but_not_ready": 0,
        "watch_only": 0,
    }
    for candidate in candidates:
        review_bucket = str(candidate.get("review_bucket") or "").strip()
        if review_bucket in counts:
            counts[review_bucket] += 1
        score_state = str(candidate.get("score_state") or "").strip()
        if score_state in {"score_input_ready", "official_but_not_ready", "watch_only"}:
            counts[score_state] += 1

    payload = _public_longterm_meta(board)
    payload["counts"] = counts
    payload["groups"] = [
        {"key": "core_review", "label": "Core review", "count": counts["core_review"]},
        {"key": "watch_review", "label": "Watch review", "count": counts["watch_review"]},
        {"key": "risk_review", "label": "Risk review", "count": counts["risk_review"]},
        {"key": "data_check", "label": "Data check", "count": counts["data_check"]},
        {"key": "score_input_ready", "label": "Score input ready", "count": counts["score_input_ready"]},
        {
            "key": "official_but_not_ready",
            "label": "Official but not ready",
            "count": counts["official_but_not_ready"],
        },
        {"key": "watch_only", "label": "Watch only", "count": counts["watch_only"]},
    ]
    return payload


def _cors_origins_from_env() -> list[str]:
    raw = str(os.environ.get("KIWOM_PUBLIC_API_ALLOWED_ORIGINS", "*") or "*").strip()
    if not raw or raw == "*":
        return ["*"]
    origins = [item.strip() for item in raw.split(",") if item.strip()]
    return origins or ["*"]


@asynccontextmanager
async def _public_api_lifespan(_: FastAPI):
    if os.environ.get("KIWOM_RESEARCH_ONLY_API") != "1":
        raise RuntimeError("Public API startup requires KIWOM_RESEARCH_ONLY_API=1.")
    _load_operator_api()
    yield


app = FastAPI(
    title="Kiwoom Public API",
    description="Read-only public API for scanner, scores, stock detail, and long-term research views.",
    version="1.0.0",
    lifespan=_public_api_lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins_from_env(),
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(ApiError)
async def api_error_handler(_, exc: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"ok": False, "error": exc.error, "message": exc.message},
    )


@app.get("/health", summary="Public API health")
def health() -> Any:
    return _delegate("health")


@app.get("/api/meta/snapshot", summary="Get snapshot metadata")
def meta_snapshot() -> Any:
    return _delegate("meta_snapshot")


@app.get("/api/meta/filters", summary="Get filter metadata")
def meta_filters() -> Any:
    return _repair_public_payload(_delegate("meta_filters"))


@app.get("/api/scan/snapshot", summary="Get scanner snapshot payload")
def scan_snapshot() -> Any:
    board = None
    try:
        board = _operator_longterm_board()
    except Exception:
        board = None
    filters = _unwrap_ok(_delegate("meta_filters")) or {}
    snapshot_meta = _unwrap_ok(_delegate("meta_snapshot")) or {}
    snapshot_rows = _public_scan_rows_from_snapshot(board=board)
    checked_scores = _daily_signal_payload({"ok": True, "data": snapshot_rows})
    snapshot_rows = checked_scores["data"]
    effective_snapshot_meta = _effective_public_scan_snapshot_meta(snapshot_rows, snapshot_meta)
    try:
        public_release = verify_public_scan_snapshot_release(
            release_root=_PUBLIC_SCAN_RELEASE_ROOT,
            pointer_path=_PUBLIC_SCAN_RELEASE_POINTER_PATH,
            expected_codes=sorted(_active_universe_codes()) or None,
        )
    except (OSError, RuntimeError, ValueError):
        public_release = None
    effective_snapshot_meta["public_release_verified"] = public_release is not None
    if public_release is not None:
        effective_snapshot_meta["public_release_id"] = public_release["release_id"]
        effective_snapshot_meta["public_release_sha256"] = public_release["snapshot_sha256"]
    rows = _slice_public_scan_rows(snapshot_rows, effective_snapshot_meta)
    taxonomy_industries: list[str] = []
    if isinstance(board, dict):
        taxonomy_industries = [
            str(item.get("group_key") or item.get("industry") or "").strip()
            for item in (_public_longterm_taxonomy_payload(board).get("industries") or [])
        ]
    unique_group_keys: list[str] = []
    for row in rows:
        value = str(row.get("group_key") or "").strip()
        if value and value not in unique_group_keys:
            unique_group_keys.append(value)
    industry_options = []
    for item in [*(filters.get("group_keys") or []), *unique_group_keys, *taxonomy_industries]:
        value = str(item or "").strip()
        if value and value not in industry_options:
            industry_options.append(value)
    filters = {
        **filters,
        "group_keys": unique_group_keys,
        "industry_options": industry_options,
    }
    return {
        "ok": True,
        "data": {
            "snapshot": {
                **effective_snapshot_meta,
                "total_scanned": len(rows),
            },
            "filters": filters,
            "rows": rows,
            "score_quarantine": checked_scores.get("score_quarantine"),
        },
    }


@app.get("/api/signals/bullish", summary="List bullish signals")
def get_bullish_signals(
    n: int = Query(50, ge=1, le=500, description="Number of items to return"),
    preset: Optional[str] = Query(None, description="Optional preset filter"),
) -> Any:
    return _daily_signal_payload(_delegate("get_bullish_signals", n=n, preset=preset))


@app.get("/api/signals/bearish", summary="List bearish signals")
def get_bearish_signals(
    n: int = Query(50, ge=1, le=500),
) -> Any:
    return _daily_signal_payload(_delegate("get_bearish_signals", n=n))


@app.get("/api/signals/breakdown", summary="List breakdown signals")
def get_breakdown_signals(
    n: int = Query(50, ge=1, le=500),
) -> Any:
    return _daily_signal_payload(_delegate("get_breakdown_signals", n=n))


@app.get("/api/signals/search", summary="Search signals")
def search_signals(
    keyword: Optional[str] = Query(None, description="Keyword for code or name search"),
    group: Optional[str] = Query(None, description="Group key filter"),
    pattern: Optional[str] = Query(None, description="Pattern filter"),
    min_score: float = Query(0.0, ge=0.0, description="Minimum total score"),
    signal_filter: str = Query("all", description="all / bullish / bearish / breakdown"),
) -> Any:
    return _daily_signal_payload(
        _repair_public_payload(
            _delegate(
                "search_signals",
                keyword=keyword,
                group=group,
                pattern=pattern,
                min_score=min_score,
                signal_filter=signal_filter,
            )
        )
    )


@app.get("/api/scan/results", summary="Get scan results")
def get_scan_results(
    keyword: Optional[str] = Query(None, description="Keyword for code or name search"),
    signal_filter: str = Query("all", description="all / bullish / bearish / breakdown"),
    preset: Optional[str] = Query(None, description="Optional preset filter"),
) -> Any:
    return _daily_signal_payload(
        _repair_public_payload(
            _delegate(
                "get_scan_results",
                keyword=keyword,
                signal_filter=signal_filter,
                preset=preset,
            )
        )
    )


@app.get("/api/simulation/shortterm/summary", summary="Get short-term simulation summary")
def shortterm_simulation_summary(
    window: str = Query("1m"),
    industry: str = Query("all"),
    top_n: int = Query(5, ge=1, le=30),
    min_total_score: float = Query(55.0, ge=50.0, le=70.0),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    score_preset: str = Query("default"),
    rs_weight: Optional[float] = Query(None, ge=0, le=100),
    rs_gap_weight: Optional[float] = Query(None, ge=0, le=100),
    rs_similarity_weight: Optional[float] = Query(None, ge=0, le=100),
    rs_score_max: Optional[float] = Query(None, ge=0, le=100),
    chart_weight: Optional[float] = Query(None, ge=0, le=100),
    quality_weight: Optional[float] = Query(None, ge=0, le=100),
    quality_atr_weight: Optional[float] = Query(None, ge=0, le=100),
    quality_gap20_weight: Optional[float] = Query(None, ge=0, le=100),
    quality_gap60_weight: Optional[float] = Query(None, ge=0, le=100),
    quality_vol_ratio_weight: Optional[float] = Query(None, ge=0, le=100),
    anomaly_max_penalty: Optional[float] = Query(None, ge=0, le=10),
    anomaly_short_today_weight: Optional[float] = Query(None),
    anomaly_short_5d_weight: Optional[float] = Query(None),
    anomaly_short_flow_weight: Optional[float] = Query(None),
    anomaly_short_value_ratio_weight: Optional[float] = Query(None),
    anomaly_short_value_spike_weight: Optional[float] = Query(None),
    anomaly_risk_range_scale: Optional[float] = Query(None),
) -> Any:
    custom_anomaly_score_requested = any(
        value is not None
        for value in (
            anomaly_short_today_weight,
            anomaly_short_5d_weight,
            anomaly_short_flow_weight,
            anomaly_short_value_ratio_weight,
            anomaly_short_value_spike_weight,
            anomaly_risk_range_scale,
        )
    )
    return {
        "ok": True,
        "data": _public_shortterm_simulation_payload(
            window=window,
            industry=industry,
            top_n=top_n,
            min_total_score=min_total_score,
            start_date=start_date,
            end_date=end_date,
            score_preset=score_preset,
            score_weights={
                key: value
                for key, value in {
                    "rs": rs_weight,
                    "chart": chart_weight,
                    "quality": quality_weight,
                }.items()
                if value is not None
            },
            quality_weights={
                key: value
                for key, value in {
                    "atr": quality_atr_weight,
                    "gap20": quality_gap20_weight,
                    "gap60": quality_gap60_weight,
                    "vol_ratio": quality_vol_ratio_weight,
                }.items()
                if value is not None
            },
            rs_score_parameters={
                key: value
                for key, value in {
                    "gap_weight": rs_gap_weight,
                    "similarity_weight": rs_similarity_weight,
                    "score_max": rs_score_max,
                }.items()
                if value is not None
            },
            anomaly_risk_weights=(
                {"max_penalty": anomaly_max_penalty}
                if anomaly_max_penalty is not None
                else {}
            ),
            anomaly_score_parameters=(
                _public_anomaly_score_parameters(
                    short_today_weight=anomaly_short_today_weight,
                    short_5d_weight=anomaly_short_5d_weight,
                    short_flow_weight=anomaly_short_flow_weight,
                    short_value_ratio_weight=anomaly_short_value_ratio_weight,
                    short_value_spike_weight=anomaly_short_value_spike_weight,
                    risk_range_scale=anomaly_risk_range_scale,
                )
                if custom_anomaly_score_requested
                else None
            ),
        ),
    }


@app.get("/api/simulation/shortterm/weight-grid", summary="Get one-month short-term weight grid")
def shortterm_simulation_weight_grid(
    window: str = Query("1m"),
    anomaly_max_penalty: Optional[float] = Query(None, ge=0, le=10),
) -> Any:
    return {
        "ok": True,
        "data": _public_shortterm_weight_grid_payload(
            window=window,
            anomaly_risk_weights=(
                {"max_penalty": anomaly_max_penalty}
                if anomaly_max_penalty is not None
                else {}
            ),
        ),
    }


@app.get("/api/anomaly/summary", summary="Get anomaly summary")
def anomaly_summary() -> Any:
    return {"ok": True, "data": _public_anomaly_summary_payload()}


@app.get("/api/stocks/{code}", summary="Get stock detail")
def get_stock(code: str) -> Any:
    repaired = _strip_private_public_keys(_repair_public_payload(_delegate("get_stock", code=code)))
    return _strip_public_placeholder_copy(repaired)


@app.get("/api/stocks/{code}/disclosures", summary="Get official stock disclosures")
def get_stock_disclosures(code: str) -> Any:
    return {"ok": True, "data": _public_stock_disclosure_payload(code)}


@app.get("/api/stocks/{code}/chart", summary="Get stock chart")
def get_stock_chart(
    code: str,
    period: int = Query(120, ge=20, le=3000, description="Number of candles to return"),
) -> Any:
    return _delegate("get_stock_chart", code=code, period=period)


@app.get("/api/longterm/summary", summary="Long-term research board")
def longterm_summary() -> Any:
    board = _operator_longterm_board()
    return {"ok": True, "data": _public_longterm_summary_payload(board)}


@app.get("/api/longterm/taxonomy", summary="Long-term taxonomy")
def longterm_taxonomy() -> Any:
    board = _operator_longterm_board()
    return {"ok": True, "data": _public_longterm_taxonomy_payload(board)}


@app.get("/api/longterm/themes", summary="Long-term themes")
def longterm_themes() -> Any:
    board = _operator_longterm_board()
    payload = _public_longterm_meta(board)
    payload["themes"] = _public_longterm_themes(board)
    return {"ok": True, "data": payload}


@app.get("/api/longterm/theme-map", summary="Long-term theme map")
def longterm_theme_map() -> Any:
    board = _operator_longterm_board()
    return {"ok": True, "data": _public_longterm_theme_map_payload(board)}


@app.get("/api/longterm/evidence", summary="Long-term evidence board")
def longterm_evidence() -> Any:
    board = _operator_longterm_board()
    return {"ok": True, "data": _public_longterm_evidence_payload(board)}
