from __future__ import annotations

import importlib.util
import json
import math
from contextlib import asynccontextmanager
import os
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from domains.longterm.taxonomy_audit import classify_listing_type
from domains.recommendation.simulation_service import build_shortterm_simulation_summary

_API_SERVER_PATH = Path(__file__).with_name("api_server.py")
_PUBLIC_SCAN_SNAPSHOT_PATH = Path(__file__).resolve().parents[2] / "cache" / "public_scan_snapshot.json"
_PUBLIC_SHORTTERM_SIMULATION_SUMMARY_PATH = (
    Path(__file__).resolve().parents[2] / "public-web" / "public" / "data" / "shortterm-simulation-summary.json"
)
_API_SERVER_MODULE: Any | None = None
_PUBLIC_SIMULATION_PRODUCT_PREFIXES = (
    "POWER ",
    "MIGHTY ",
    "HK ",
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
    "quality_score",
    "total_score",
    "similarity",
    "gap20",
    "gap60",
    "ma120",
    "atr",
    "pullback20",
    "rebound20",
    "vol_ratio",
    "ma_status",
    "group_key",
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
    return normalized.replace(" ", "_")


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


def _public_signal_row(item: dict[str, Any]) -> dict[str, Any]:
    repaired = _strip_private_public_keys(_repair_public_payload(item))
    row = {field: repaired.get(field) for field in _PUBLIC_SIGNAL_ROW_FIELDS if field in repaired}
    if "signal_reasons" in row and not isinstance(row["signal_reasons"], list):
        row["signal_reasons"] = []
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
    snapshot = operator_api.load_snapshot_json(operator_api.DEFAULT_SNAPSHOT_PATH)
    public_snapshot = operator_api.load_snapshot_json(_PUBLIC_SCAN_SNAPSHOT_PATH)
    snapshot_count = len(getattr(snapshot, "items", []) or []) if snapshot is not None else 0
    public_snapshot_count = len(getattr(public_snapshot, "items", []) or []) if public_snapshot is not None else 0
    snapshot_has_ma120 = bool(snapshot is not None and any(getattr(item, "ma120", None) is not None for item in snapshot.items))
    public_snapshot_has_ma120 = bool(
        public_snapshot is not None and any(getattr(item, "ma120", None) is not None for item in public_snapshot.items)
    )

    if public_snapshot is not None and public_snapshot_has_ma120 and public_snapshot_count > snapshot_count:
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
        row["code"] = code
        row["name"] = name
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
    return {
        "theme_id": theme_id,
        "theme_name": item.get("theme_name"),
        "candidate_count": item.get("candidate_count"),
        "status": item.get("status"),
        "reason": item.get("reason"),
        "watch_only": item.get("watch_only"),
        "last_updated_at": item.get("last_updated_at"),
    }


def _public_longterm_candidates(board: dict[str, Any] | None) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for item in (board or {}).get("candidates") or []:
        candidate = _public_longterm_candidate(item)
        if candidate is not None:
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


_PUBLIC_DAILY_RETURN_CACHE: dict[str, tuple[int, dict[str, float | None]]] = {}
_PUBLIC_SHORTTERM_SIMULATION_CACHE: dict[tuple[str, int], dict[str, Any]] = {}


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
    listing_type = str(row.get("listing_type") or "").strip()
    if listing_type:
        return listing_type == "common_equity"
    return classify_listing_type(code, name) == "common_equity"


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


def _load_static_public_shortterm_simulation_summary(scanned_at: str) -> dict[str, Any] | None:
    if not scanned_at or not _PUBLIC_SHORTTERM_SIMULATION_SUMMARY_PATH.is_file():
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
    if str(meta.get("snapshot_scanned_at") or "") != scanned_at:
        return None
    if "excluded_bullish_count" not in meta:
        return None
    return payload


def _public_shortterm_simulation_payload() -> dict[str, Any]:
    board = None
    try:
        board = _operator_longterm_board()
    except Exception:
        board = None
    snapshot_meta = _unwrap_ok(_delegate("meta_snapshot")) or {}
    raw_rows = _slice_public_scan_rows(_public_scan_rows_from_snapshot(board=board), snapshot_meta)
    rows, source_meta = _filter_public_simulation_rows(raw_rows)
    scanned_at = str(snapshot_meta.get("scanned_at") or "")
    cache_key = (
        scanned_at,
        source_meta["raw_row_count"],
        source_meta["included_row_count"],
        source_meta["excluded_bullish_count"],
    )
    cached = _PUBLIC_SHORTTERM_SIMULATION_CACHE.get(cache_key)
    if cached is not None:
        return cached

    static_payload = _load_static_public_shortterm_simulation_summary(scanned_at)
    if static_payload is not None:
        _PUBLIC_SHORTTERM_SIMULATION_CACHE.clear()
        _PUBLIC_SHORTTERM_SIMULATION_CACHE[cache_key] = static_payload
        return static_payload

    operator_api = _load_operator_api()
    payload = build_shortterm_simulation_summary(
        snapshot_rows=rows,
        load_daily_df=lambda code: operator_api._load_daily_cache_df(code),
    )
    payload["meta"] = {
        **dict(payload.get("meta") or {}),
        "snapshot_scanned_at": snapshot_meta.get("scanned_at"),
        **source_meta,
    }
    _PUBLIC_SHORTTERM_SIMULATION_CACHE.clear()
    _PUBLIC_SHORTTERM_SIMULATION_CACHE[cache_key] = payload
    return payload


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
    rows = _slice_public_scan_rows(_public_scan_rows_from_snapshot(board=board), snapshot_meta)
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
                **dict(snapshot_meta),
                "total_scanned": len(rows),
            },
            "filters": filters,
            "rows": rows,
        },
    }


@app.get("/api/signals/bullish", summary="List bullish signals")
def get_bullish_signals(
    n: int = Query(50, ge=1, le=500, description="Number of items to return"),
    preset: Optional[str] = Query(None, description="Optional preset filter"),
) -> Any:
    return _strip_private_public_keys(_repair_public_payload(_delegate("get_bullish_signals", n=n, preset=preset)))


@app.get("/api/signals/bearish", summary="List bearish signals")
def get_bearish_signals(
    n: int = Query(50, ge=1, le=500),
) -> Any:
    return _strip_private_public_keys(_repair_public_payload(_delegate("get_bearish_signals", n=n)))


@app.get("/api/signals/breakdown", summary="List breakdown signals")
def get_breakdown_signals(
    n: int = Query(50, ge=1, le=500),
) -> Any:
    return _strip_private_public_keys(_repair_public_payload(_delegate("get_breakdown_signals", n=n)))


@app.get("/api/signals/search", summary="Search signals")
def search_signals(
    keyword: Optional[str] = Query(None, description="Keyword for code or name search"),
    group: Optional[str] = Query(None, description="Group key filter"),
    pattern: Optional[str] = Query(None, description="Pattern filter"),
    min_score: float = Query(0.0, ge=0.0, description="Minimum total score"),
    signal_filter: str = Query("all", description="all / bullish / bearish / breakdown"),
) -> Any:
    return _strip_private_public_keys(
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
    return _strip_private_public_keys(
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
def shortterm_simulation_summary() -> Any:
    return {"ok": True, "data": _public_shortterm_simulation_payload()}


@app.get("/api/stocks/{code}", summary="Get stock detail")
def get_stock(code: str) -> Any:
    return _strip_private_public_keys(_repair_public_payload(_delegate("get_stock", code=code)))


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
