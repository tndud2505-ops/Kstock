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
_PUBLIC_ANOMALY_SUMMARY_PATH = Path(__file__).resolve().parents[2] / "cache" / "public_anomaly_summary.json"
_ANOMALY_SCORING_SNAPSHOT_PATH = Path(__file__).resolve().parents[2] / "cache" / "anomaly_scoring_latest.json"
_KST = timezone(timedelta(hours=9))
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
    "lead_lag_score",
    "chart_type_score",
    "trend_structure_score",
    "score_model_version",
    "chart_factor_evidence",
    "slope20",
    "slope60",
    "ma20_slope",
    "ma60_slope",
    "rs_scoring_version",
    "lead_lag_status",
    "lead_lag_days",
    "lead_lag_correlation",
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
    "current_price",
    "ma5",
    "ma20",
    "ma60",
    "gap20",
    "gap60",
    "gap5",
    "ma120",
    "atr",
    "atr_definition",
    "slope5",
    "slope20",
    "slope60",
    "pullback20",
    "rebound20",
    "vol_ratio",
    "box_upper",
    "box_lower",
    "box_status",
    "box_width_pct",
    "breakout_proximity_pct",
    "days_since_bullish_alignment",
    "days_since_ma5_cross_ma20",
    "days_since_ma20_cross_ma60",
    "days_since_ma5_cross_down_ma20",
    "days_since_ma20_cross_down_ma60",
    "days_since_price_cross_above_ma5",
    "days_since_price_cross_above_ma20",
    "days_since_price_cross_below_ma5",
    "days_since_price_cross_below_ma20",
    "recent_large_drop_pct_20d",
    "recent_large_drop_pct_60d",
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
            key: (
                _longterm_metric_round(_longterm_metric_float(item), 4)
                if key == "lead_lag_correlation" else _strip_private_public_keys(item)
            )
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
    if isinstance(row.get("chart_factor_evidence"), dict):
        row["chart_factor_evidence"] = {key: value for key, value in row["chart_factor_evidence"].items()
            if key in {"policy", "window", "asOf", "status", "reason", "chartScore", "trendScore",
                       "input_id", "calculation_id", "score_model_version"}
            and (value is None or isinstance(value, (str, int, float, bool)))}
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
    if row.get("current_price") is None:
        ma20 = row.get("ma20")
        gap20 = row.get("gap20")
        if isinstance(ma20, (int, float)) and isinstance(gap20, (int, float)):
            row["current_price"] = round(float(ma20) * (1.0 + float(gap20) / 100.0), 4)
    return row


class _PublicScanRows(list[dict[str, Any]]):
    """Keep the selected rows' verified release until the endpoint projects them."""

    def __init__(
        self,
        rows: list[dict[str, Any]] | None = None,
        *,
        public_release: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(rows or [])
        self.public_release = public_release


def _public_scan_rows_from_snapshot(board: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    operator_api = _load_operator_api()
    default_snapshot = operator_api.load_snapshot_json(operator_api.DEFAULT_SNAPSHOT_PATH)
    snapshot = default_snapshot
    active_codes = _active_universe_codes()
    public_release_verified = False
    selected_public_release: dict[str, Any] | None = None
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
        selected_public_release = public_release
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
        return _PublicScanRows()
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
    return _PublicScanRows(rows, public_release=selected_public_release)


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
    # Score projection replaces the list; retain provenance from the actual selection first.
    public_release = getattr(snapshot_rows, "public_release", None)
    checked_scores = _daily_signal_payload({"ok": True, "data": snapshot_rows})
    snapshot_rows = checked_scores["data"]
    effective_snapshot_meta = _effective_public_scan_snapshot_meta(snapshot_rows, snapshot_meta)
    effective_snapshot_meta.pop("public_release_id", None)
    effective_snapshot_meta.pop("public_release_sha256", None)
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
