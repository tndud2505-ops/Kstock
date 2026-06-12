from __future__ import annotations

import importlib.util
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse


_API_SERVER_PATH = Path(__file__).with_name("api_server.py")
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_CACHE_ROOT = _PROJECT_ROOT / "cache"
_API_SERVER_MODULE: Any | None = None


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


def _public_scan_rows_from_snapshot() -> list[dict[str, Any]]:
    operator_api = _load_operator_api()
    snapshot = operator_api.load_snapshot_json(operator_api.DEFAULT_SNAPSHOT_PATH)
    if snapshot is None:
        return []
    rows = [operator_api._row_to_dict(item) for item in snapshot.items]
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


def _load_cache_json(name: str) -> dict[str, Any] | None:
    path = _CACHE_ROOT / name
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _cached_longterm_board() -> dict[str, Any] | None:
    payload = _load_cache_json("longterm_research.json")
    return payload if isinstance(payload, dict) else None


def _empty_longterm_board() -> dict[str, Any]:
    return {
        "strategy_scope": "longterm_research_only",
        "freshness_status": "unavailable",
        "snapshot_scanned_at": None,
        "updated_at": None,
        "research_updated_at": None,
        "candidates": [],
        "themes": [],
    }


def _operator_longterm_board() -> dict[str, Any]:
    try:
        payload = _unwrap_ok(_delegate("longterm_summary"))
    except AttributeError:
        payload = _cached_longterm_board()
        return payload if isinstance(payload, dict) else _empty_longterm_board()
    return payload if isinstance(payload, dict) else (_cached_longterm_board() or _empty_longterm_board())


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
    return {
        "code": code,
        "name": name,
        "rank": item.get("rank"),
        "longterm_score": item.get("longterm_score"),
        "review_bucket": item.get("review_bucket"),
        "score_state": item.get("score_state"),
        "watch_reason": item.get("watch_reason"),
        "research_note": item.get("research_note"),
        "industry": item.get("industry"),
        "sub_industry": item.get("sub_industry"),
        "linked_themes": [str(theme).strip() for theme in (item.get("linked_themes") or []) if str(theme).strip()],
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


def _public_longterm_themes(board: dict[str, Any] | None) -> list[dict[str, Any]]:
    themes: list[dict[str, Any]] = []
    for item in (board or {}).get("themes") or []:
        theme = _public_longterm_theme(item)
        if theme is not None:
            themes.append(theme)
    return themes


def _public_longterm_summary_payload(board: dict[str, Any] | None) -> dict[str, Any]:
    payload = _public_longterm_meta(board)
    payload["candidates"] = _public_longterm_candidates(board)
    payload["themes"] = _public_longterm_themes(board)
    return payload


def _public_longterm_taxonomy_payload(board: dict[str, Any] | None) -> dict[str, Any]:
    grouped: dict[str, dict[str, Any]] = {}
    for candidate in _public_longterm_candidates(board):
        industry = str(candidate.get("industry") or "").strip() or "unclassified"
        entry = grouped.setdefault(industry, {"industry": industry, "candidate_count": 0, "sub_industries": set()})
        entry["candidate_count"] += 1
        sub_industry = str(candidate.get("sub_industry") or "").strip()
        if sub_industry:
            entry["sub_industries"].add(sub_industry)

    industries = [
        {
            "industry": industry,
            "candidate_count": entry["candidate_count"],
            "sub_industries": sorted(entry["sub_industries"]),
        }
        for industry, entry in grouped.items()
    ]
    industries.sort(key=lambda item: (-int(item["candidate_count"]), str(item["industry"])))

    payload = _public_longterm_meta(board)
    payload["industries"] = industries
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
    for theme in themes:
        theme_id = str(theme.get("theme_id") or "").strip()
        samples = candidate_samples.get(theme_id, [])
        mapped_themes.append(
            {
                **theme,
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
        if score_state in counts:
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
    return _delegate("meta_filters")


@app.get("/api/scan/snapshot", summary="Get scanner snapshot payload")
def scan_snapshot() -> Any:
    return {
        "ok": True,
        "data": {
            "snapshot": _unwrap_ok(_delegate("meta_snapshot")),
            "filters": _unwrap_ok(_delegate("meta_filters")),
            "rows": _public_scan_rows_from_snapshot(),
        },
    }


@app.get("/api/signals/bullish", summary="List bullish signals")
def get_bullish_signals(
    n: int = Query(50, ge=1, le=500, description="Number of items to return"),
    preset: Optional[str] = Query(None, description="Optional preset filter"),
) -> Any:
    return _delegate("get_bullish_signals", n=n, preset=preset)


@app.get("/api/signals/bearish", summary="List bearish signals")
def get_bearish_signals(
    n: int = Query(50, ge=1, le=500),
) -> Any:
    return _delegate("get_bearish_signals", n=n)


@app.get("/api/signals/breakdown", summary="List breakdown signals")
def get_breakdown_signals(
    n: int = Query(50, ge=1, le=500),
) -> Any:
    return _delegate("get_breakdown_signals", n=n)


@app.get("/api/signals/search", summary="Search signals")
def search_signals(
    keyword: Optional[str] = Query(None, description="Keyword for code or name search"),
    group: Optional[str] = Query(None, description="Group key filter"),
    pattern: Optional[str] = Query(None, description="Pattern filter"),
    min_score: float = Query(0.0, ge=0.0, description="Minimum total score"),
    signal_filter: str = Query("all", description="all / bullish / bearish / breakdown"),
) -> Any:
    return _delegate(
        "search_signals",
        keyword=keyword,
        group=group,
        pattern=pattern,
        min_score=min_score,
        signal_filter=signal_filter,
    )


@app.get("/api/scan/results", summary="Get scan results")
def get_scan_results(
    keyword: Optional[str] = Query(None, description="Keyword for code or name search"),
    signal_filter: str = Query("all", description="all / bullish / bearish / breakdown"),
    preset: Optional[str] = Query(None, description="Optional preset filter"),
) -> Any:
    return _delegate(
        "get_scan_results",
        keyword=keyword,
        signal_filter=signal_filter,
        preset=preset,
    )


@app.get("/api/stocks/{code}", summary="Get stock detail")
def get_stock(code: str) -> Any:
    return _delegate("get_stock", code=code)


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
