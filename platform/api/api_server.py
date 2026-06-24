"""KIWOM operator FastAPI server.

Serves the local operator web UI and related API endpoints.

Run:
    uvicorn api_server:app --host 127.0.0.1 --port 8000 --reload
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import os
import json
import math
import pickle
import hashlib
import importlib.util
import subprocess
import sys
import threading
from collections import Counter
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Optional

import pandas as pd

# ???? FastAPI import ????????????????????????????????????????????????????????????????????????????????????????????????????????????????
try:
    from fastapi import FastAPI, Query
    from fastapi.responses import FileResponse, JSONResponse
    from fastapi.middleware.cors import CORSMiddleware
    from pydantic import BaseModel
except ImportError as exc:
    raise SystemExit(
        "fastapi / uvicorn ????뺟춯?뼿?띠럾? ???노뭵??琉우꽑 ??? ???용????덈펲.\n"
        "pip install fastapi uvicorn ?????덈뺄???????곕뻣 ??戮곗굚??怨삵룖?筌뤾쑴??"
    ) from exc

# ???? ?熬곣뫁夷??釉띾콦 ?猷먮쳜?猿녿ご?sys.path ???怨뺣뼺? ??????????????????????????????????????????????????????????????????????????
_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

# ???? ?リ옇?????類λ룴????ｌ뫒筌???????????????????????????????????????????????????????????????????????????????????????????????????????????????
from domains.recommendation.query_service_application import (
    get_snapshot_meta,
    get_stock_detail,
    get_top_recommendations,
    search_recommendations,
)
from domains.events.watchlist_event_service_application import (
    GoogleNewsRssProvider,
    SampleSamsungProvider,
    StockEventRequest,
    build_stock_event_payload_from_provider,
    build_watchlist_signal_entries_with_events,
)
from domains.longterm.issue_collection_application import LongTermIssueCollector
from domains.longterm.issue_classification_application import LongTermIssueClassifier
from domains.longterm.research_models import ResearchEvidence
from domains.longterm.research_service_application import LongTermResearchService
from domains.longterm.research_store_infra import LongTermIssueQueueStore, LongTermResearchStore, LongTermReviewJournal, LongTermSharedGroupStore, LongTermUniverseSnapshotStore
from domains.longterm.shared_grouping_domain import (
    build_shared_group_workspace,
    delete_shared_group,
    normalize_shared_group_store,
    replace_group_memberships,
    upsert_issue_mapping,
    upsert_shared_group,
)
from domains.research_shared.research_shared_service import ResearchSharedService
from domains.longterm.taxonomy_audit import audit_longterm_universe, build_longterm_universe_snapshot
from domains.events.event_store_infra import EventStore
from domains.scan.filter_logic_domain import apply_main_filter
from domains.scan.analysis_logic_domain import classify_chart_conditions, classify_pattern, score_pattern
from shared.config.presets import FILTER_PRESETS, WEIGHT_PRESETS
from shared.analysis.price_features import compute_feature_bundle, compute_ma_status
from shared.models import FilterCriteria, MainRowData
from shared.models.recommendation import RecommendationRowData
from storage.snapshot_store import DEFAULT_SNAPSHOT_PATH, load_snapshot_json
from domains.watchlist.watchlist_store_infra import WatchlistStore
from domains.execution.kiwoom_session_port import InProcessKiwoomSessionAdapter
from domains.execution.kiwoom_gateway_client import KiwoomGatewayClient
from kiwoom_client import KiwoomClient

# ???? ??⑤챶??????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????????
_KST = timezone(timedelta(hours=9))
_WATCHLIST_PATH = Path("cache/watchlist.json")
_EVENT_CACHE_PATH = Path("cache/event_cache.json")
_LONGTERM_RESEARCH_PATH = Path("cache/longterm_research.json")
_LONGTERM_REVIEW_LOG_PATH = Path("cache/longterm_review_log.json")
_LONGTERM_UNIVERSE_SNAPSHOT_PATH = Path("cache/longterm_universe_snapshot.json")
_UNIVERSE_CACHE_PATH = Path("cache/universe_today.json")
_ALL_STOCKS_PATH = Path("cache/all_stocks.json")
_LONGTERM_TAXONOMY_PATH = Path("config/longterm_industry_taxonomy.json")
_LONGTERM_THEME_TAXONOMY_PATH = Path("config/longterm_theme_taxonomy.json")
_LONGTERM_NEWS_TOPIC_TAXONOMY_PATH = Path("config/longterm_news_topic_taxonomy.json")
_LONGTERM_ENTITY_ALIAS_PATH = Path("config/longterm_entity_aliases.json")
_LONGTERM_ISSUE_POLICY_PATH = Path("config/longterm_issue_classification_policy.json")
_LONGTERM_EVIDENCE_PATH = Path("config/longterm_research_evidence.json")
_LONGTERM_ISSUE_QUEUE_PATH = Path("cache/longterm_issue_queue.json")
_LONGTERM_SHARED_GROUPS_PATH = Path("cache/longterm_shared_groups.json")
_LONGTERM_THEME_MAP_PATH = Path("cache/longterm_theme_map.json")
_LONGTERM_THEME_AUDIT_PATH = Path("output/longterm_theme_audit.json")
_DAILY_CACHE_DIR = Path("cache/daily")
_REFRESH_DAILY_SCRIPT = _ROOT / "scripts" / "refresh_daily_cache.py"
_VENV_PYTHON = _ROOT / ".venv" / "Scripts" / "python.exe"
_UNIVERSE_STALE_GRACE_MINUTES = 15
_UNIVERSE_STALE_GUARD_START_MINUTES = 8 * 60 + 30
_UNIVERSE_STALE_GUARD_END_MINUTES = 15 * 60 + 30
_PWA_DIST_ROOT = _ROOT / "KIWOMWEB" / "dist"
_MA_STATE_OPTIONS = [
    {"value": "", "label": "\uC804\uCCB4"},
    {"value": "BULLISH", "label": "\uC815\uBC30\uC5F4"},
    {"value": "MIXED", "label": "\uD63C\uD569"},
]
_RECENT_MA_EVENT_OPTIONS = [
    {"value": "", "label": "\uC804\uCCB4"},
    {"value": "Bullish recent 5d", "label": "\uCD5C\uADFC 5\uC77C \uC815\uBC30\uC5F4 \uC804\uD658"},
    {"value": "Bullish recent 10d", "label": "\uCD5C\uADFC 10\uC77C \uC815\uBC30\uC5F4 \uC804\uD658"},
    {"value": "MA5 breakout recent 5d", "label": "\uCD5C\uADFC 5\uC77C MA5 \uC0C1\uD5A5 \uB3CC\uD30C"},
    {"value": "MA5 breakout recent 10d", "label": "\uCD5C\uADFC 10\uC77C MA5 \uC0C1\uD5A5 \uB3CC\uD30C"},
]
_RECENT_DROP_EVENT_OPTIONS = [
    {"value": "", "label": "\uC804\uCCB4"},
    {"value": "Recent drop then rebound", "label": "\uCD5C\uADFC \uD070\uD558\uB77D \uD6C4 \uBC18\uB4F1"},
    {"value": "Recent drop then bullish", "label": "\uCD5C\uADFC \uD070\uD558\uB77D \uD6C4 \uC815\uBC30\uC5F4"},
    {"value": "Near box top", "label": "\uBC15\uC2A4 \uC0C1\uB2E8 \uADFC\uC811"},
]
_RULE_FIELD_OPTIONS = [
    {"value": "", "label": "(\uC0AC\uC6A9 \uC548 \uD568)"},
    {"value": "current_price", "label": "\uD604\uC7AC\uAC00"},
    {"value": "MA5", "label": "MA5"},
    {"value": "MA20", "label": "MA20"},
    {"value": "MA60", "label": "MA60"},
    {"value": "MA120", "label": "MA120"},
    {"value": "gap5", "label": "MA5 \uC774\uACA9"},
    {"value": "gap20", "label": "MA20 \uC774\uACA9"},
    {"value": "gap60", "label": "MA60 \uC774\uACA9"},
    {"value": "slope5", "label": "MA5 \uAE30\uC6B8\uAE30"},
    {"value": "slope20", "label": "MA20 \uAE30\uC6B8\uAE30"},
    {"value": "slope60", "label": "MA60 \uAE30\uC6B8\uAE30"},
    {"value": "vol_ratio", "label": "\uAC70\uB798\uB7C9 \uBE44\uC728"},
    {"value": "similarity", "label": "RS \uC720\uC0AC\uB3C4"},
    {"value": "box_width_pct", "label": "\uBC15\uC2A4 \uD3ED"},
    {"value": "breakout_proximity_pct", "label": "\uBC15\uC2A4 \uC0C1\uB2E8 \uAC70\uB9AC"},
    {"value": "recent_large_drop_pct_20d", "label": "\uCD5C\uADFC 20\uC77C \uCD5C\uB300 \uD558\uB77D"},
    {"value": "recent_large_drop_pct_60d", "label": "\uCD5C\uADFC 60\uC77C \uCD5C\uB300 \uD558\uB77D"},
]
_RULE_OPERATOR_OPTIONS = [
    {"value": ">", "label": ">"},
    {"value": ">=", "label": ">="},
    {"value": "<", "label": "<"},
    {"value": "<=", "label": "<="},
    {"value": "cross_up", "label": "\uC0C1\uD5A5 \uB3CC\uD30C"},
    {"value": "cross_down", "label": "\uD558\uD5A5 \uC774\uD0C8"},
]
_WITHIN_DAY_OPTIONS = [
    {"value": None, "label": "\uC804\uCCB4"},
    {"value": 3, "label": "\uCD5C\uADFC 3\uC77C"},
    {"value": 5, "label": "\uCD5C\uADFC 5\uC77C"},
    {"value": 10, "label": "\uCD5C\uADFC 10\uC77C"},
    {"value": 20, "label": "\uCD5C\uADFC 20\uC77C"},
]


_WEB_ROOT = _PWA_DIST_ROOT
_INDEX_HTML = _WEB_ROOT / "index.html"
_LEGACY_STATIC_PREFIXES = ("css/", "js/", "src/")
_SHELL_CACHE_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
    "Pragma": "no-cache",
    "Expires": "0",
}
_ASSET_CACHE_HEADERS = {
    "Cache-Control": "public, max-age=31536000, immutable",
}

# watchlist ?筌뤾쑬裕??怨룸츩 (?熬곣뫁夷?筌뤾쑬裕???ㅻ쾴??)
_watchlist_store = WatchlistStore(_WATCHLIST_PATH)
_event_store = EventStore(_EVENT_CACHE_PATH)


def _load_web_shell_service():
    target = Path(__file__).resolve().with_name("web_shell_service.py")
    spec = importlib.util.spec_from_file_location("kiwoom_web_shell_service", target)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load web shell service module: {target}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.WebShellService


_web_shell_service = None
_web_shell_service_error: Exception | None = None
_main_thread_kiwoom_proxy = None


def _external_gateway_url() -> str:
    return str(os.getenv("KIWOM_SESSION_GATEWAY_URL") or "").strip()


def _research_only_api_mode() -> bool:
    return str(os.getenv("KIWOM_RESEARCH_ONLY_API") or "").strip().lower() in {"1", "true", "yes", "y", "on"}


def _build_session_client_for_web_shell(loop: asyncio.AbstractEventLoop | None = None) -> Any:
    gateway_url = _external_gateway_url()
    if gateway_url:
        return KiwoomGatewayClient(base_url=gateway_url)
    session_port = InProcessKiwoomSessionAdapter(KiwoomClient())
    if loop is None:
        return session_port
    return _MainThreadKiwoomProxy(session_port, loop)


def build_web_shell_service_for_test(*, client: Any | None = None, watchlist_store: WatchlistStore | None = None) -> Any:
    service_client = client if client is not None else _build_session_client_for_web_shell(loop=None)
    return _load_web_shell_service()(watchlist_store=watchlist_store or _watchlist_store, client=service_client)


class _MainThreadKiwoomProxy:
    def __init__(self, client: Any, loop: asyncio.AbstractEventLoop, timeout_sec: float = 90.0) -> None:
        self._client = client
        self._loop = loop
        self._timeout_sec = timeout_sec

    def _invoke(self, method_name: str, *args: Any, **kwargs: Any) -> Any:
        method = getattr(self._client, method_name)
        if threading.current_thread() is threading.main_thread():
            return method(*args, **kwargs)

        fut: concurrent.futures.Future[Any] = concurrent.futures.Future()

        def runner() -> None:
            try:
                fut.set_result(getattr(self._client, method_name)(*args, **kwargs))
            except Exception as exc:
                fut.set_exception(exc)

        self._loop.call_soon_threadsafe(runner)
        return fut.result(timeout=self._timeout_sec)

    def __getattr__(self, name: str) -> Any:
        attribute = getattr(self._client, name)
        if not callable(attribute):
            return attribute

        def wrapped(*args: Any, **kwargs: Any) -> Any:
            return self._invoke(name, *args, **kwargs)

        return wrapped


def _get_web_shell_service():
    global _web_shell_service, _web_shell_service_error, _main_thread_kiwoom_proxy
    if _research_only_api_mode():
        raise _err(
            503,
            "WEB_SHELL_DISABLED_RESEARCH_ONLY_MODE",
            "Research-only API mode is enabled. Web shell, gateway, account, and autotrade endpoints are disabled.",
        )
    if _web_shell_service is not None:
        return _web_shell_service
    if _web_shell_service_error is not None:
        raise _err(
            503,
            "WEB_SHELL_UNAVAILABLE",
            f"????嶺뚯쉶理????類λ룴??? ?釉띾쐞???? 嶺뚮쪇沅?쭛???鍮?? {_web_shell_service_error}",
        )
    try:
        kwargs: dict[str, Any] = {"watchlist_store": _watchlist_store}
        if _external_gateway_url():
            kwargs["client"] = _build_session_client_for_web_shell(loop=None)
        elif _main_thread_kiwoom_proxy is not None:
            kwargs["client"] = _main_thread_kiwoom_proxy
        _web_shell_service = _load_web_shell_service()(**kwargs)
    except Exception as exc:
        _web_shell_service_error = exc
        raise _err(
            503,
            "WEB_SHELL_UNAVAILABLE",
            f"????嶺뚯쉶理????類λ룴??? ?釉띾쐞???? 嶺뚮쪇沅?쭛???鍮?? {exc}",
        ) from exc
    return _web_shell_service


def _ensure_frontend_ready() -> None:
    if not _INDEX_HTML.is_file():
        raise _err(
            503,
            "FRONTEND_BUILD_REQUIRED",
            "KIWOMWEB ????キ???⑥???좊닔????怨룸????덈펲. `cd KIWOMWEB && npm run build` ????類ㅼ뮅?????곕뻣 ??戮곗굚???낅슣?섋땻??",
        )


def _resolve_static_file(root: Path, *parts: str) -> Path | None:
    base = root.resolve()
    try:
        candidate = base.joinpath(*parts).resolve()
    except OSError:
        return None
    try:
        candidate.relative_to(base)
    except ValueError:
        return None
    if candidate.is_file():
        return candidate
    return None


def _file_response(
    path: Path,
    *,
    media_type: str | None = None,
    headers: dict[str, str] | None = None,
) -> FileResponse:
    return FileResponse(
        str(path),
        media_type=media_type,
        headers=dict(headers) if headers else None,
    )


def _is_legacy_static_path(frontend_path: str) -> bool:
    normalized = frontend_path.lstrip("/")
    return normalized.startswith(_LEGACY_STATIC_PREFIXES)


def _resolve_event_provider(*, use_sample_data: bool = False):
    if use_sample_data:
        return SampleSamsungProvider()
    # ?リ옇???泥? ?????RSS provider. ???덉넮 ?????????????嶺뚮ㅄ維뽨빳??怨쀬Ŧ ???깆쓧 嶺뚳퐣瑗??
    return GoogleNewsRssProvider()


# ??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫
# FastAPI ?????깆젧
# ??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫

app = FastAPI(
    title="KIWOM Operator API",
    description="KIWOM trading and research API for the local operator workspace.",
    version="2.0.0",
)


@app.on_event("startup")
async def _prime_web_shell_service_on_startup() -> None:
    global _web_shell_service, _web_shell_service_error, _main_thread_kiwoom_proxy
    if _research_only_api_mode():
        _web_shell_service = None
        _web_shell_service_error = None
        _main_thread_kiwoom_proxy = None
        print("[INFO] Research-only API mode enabled: skipping WebShellService warmup.")
        return
    try:
        loop = asyncio.get_running_loop()
        _main_thread_kiwoom_proxy = _build_session_client_for_web_shell(loop=loop)
        _web_shell_service = _load_web_shell_service()(watchlist_store=_watchlist_store, client=_main_thread_kiwoom_proxy)
        _web_shell_service.attach_runtime_loop()
        _web_shell_service_error = None
    except Exception as exc:
        _web_shell_service_error = exc
        print(f"[WARN] Web shell service warmup failed: {exc}")


@app.on_event("shutdown")
async def _shutdown_web_shell_service_runtime() -> None:
    if _web_shell_service is not None and hasattr(_web_shell_service, "shutdown_runtime_loop"):
        await _web_shell_service.shutdown_runtime_loop()


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # ?띠룇裕녻???熬곣뫕?????깅뮔; ??怨멸껀 ???獄????熬곣뫁而?筌뤾쑴紐드슖????ル┰
    allow_methods=["*"],
    allow_headers=["*"],
)

# ???? ?筌먦끉?????逾???源녿뮡???筌뤾퍓援??餓???類λ뭶 (GET /css/, /js/) ????????????????????????????????????????????????????


# ??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫
# JSON 嶺뚯쉳????????
# ??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫

def _safe(v: Any) -> Any:
    """float NaN/Inf ??None, ???筌뤾퍓裕??잙갭梨???"""
    if v is None:
        return None
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            return None
        return round(v, 4)
    if isinstance(v, list):
        return [_safe(x) for x in v]
    return v


def _safe_number(v: Any, digits: int = 4) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, digits)


def _normalize_daily_df(raw: Any) -> pd.DataFrame:
    if raw is None:
        return pd.DataFrame()
    if isinstance(raw, pd.DataFrame):
        df = raw.copy()
    else:
        try:
            df = pd.DataFrame(raw)
        except Exception:
            return pd.DataFrame()

    if len(df) == 0:
        return df

    alias_groups = {
        "date": ["\uC77C\uC790", "\uB0A0\uC9DC", "date", "Date"],
        "open": ["\uC2DC\uAC00", "open", "Open"],
        "high": ["\uACE0\uAC00", "high", "High"],
        "low": ["\uC800\uAC00", "low", "Low"],
        "close": ["\uD604\uC7AC\uAC00", "\uC885\uAC00", "close", "Close"],
        "volume": ["\uAC70\uB798\uB7C9", "volume", "Volume"],
    }
    rename_map: dict[str, str] = {}
    for canonical, aliases in alias_groups.items():
        found = next((c for c in aliases if c in df.columns), None)
        if found and found != canonical:
            rename_map[found] = canonical
    if rename_map:
        df = df.rename(columns=rename_map)

    if "date" not in df.columns or "close" not in df.columns:
        return pd.DataFrame()

    df["date"] = df["date"].astype(str).str.strip()
    for col in ["open", "high", "low", "close", "volume"]:
        if col in df.columns:
            df[col] = pd.to_numeric(
                df[col]
                .astype(str)
                .str.replace(",", "", regex=False)
                .str.replace("+", "", regex=False)
                .str.replace(" ", "", regex=False),
                errors="coerce",
            ).abs()

    df = (
        df.dropna(subset=["date"])
        .drop_duplicates(subset=["date"], keep="last")
        .sort_values("date")
        .reset_index(drop=True)
    )
    return df


def _row_to_reason_list(row: Any) -> list[str]:
    reason = (getattr(row, "reason", "") or "").strip()
    if not reason:
        return []
    chunks = [s.strip() for s in reason.split("/") if s.strip()]
    return chunks


def _raw_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f


def _limit_unique(items: list[str], limit: int = 4) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        text = (item or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(text)
        if len(out) >= limit:
            break
    return out


def _build_risk_reasons(data: dict[str, Any]) -> list[str]:
    state = str(data.get("signal_state") or "")
    bearish_score = _raw_float(data.get("bearish_score")) or 0.0
    breakdown_score = _raw_float(data.get("breakdown_score")) or 0.0
    gap20 = _raw_float(data.get("gap20"))
    rebound20 = _raw_float(data.get("rebound20"))
    pullback20 = _raw_float(data.get("pullback20"))
    vol_ratio = _raw_float(data.get("vol_ratio"))
    rs_score = _raw_float(data.get("rs_score"))

    reasons: list[str] = []

    if state == "BREAKDOWN":
        reasons.extend(["Breakdown pressure is dominant", "Price is breaking below support"])
        if gap20 is not None and gap20 < 0:
            reasons.append("Below MA20")
        if rebound20 is None or rebound20 <= 0:
            reasons.append("No meaningful rebound after recent decline")
        elif rebound20 < 2.0:
            reasons.append("Recent rebound is still weak")
    elif state == "BEARISH_WATCH":
        reasons.append("Bearish watch condition is active")
        if gap20 is not None and gap20 < 0:
            reasons.append("Below MA20")
        if rs_score is not None and rs_score < 40.0:
            reasons.append("RS is weak")
        if pullback20 is not None and pullback20 >= 10.0:
            reasons.append("Recent pullback is deep")
        if rebound20 is not None and rebound20 < 2.0:
            reasons.append("Recent rebound is still weak")
        if vol_ratio is not None and vol_ratio >= 1.5 and bearish_score >= 40.0:
            reasons.append("Volume expanded while downside pressure stayed elevated")

    if breakdown_score >= bearish_score and state in {"BREAKDOWN", "BEARISH_WATCH"}:
        reasons = [r for r in reasons if r != "Bearish watch condition is active"] + (["Price is breaking below support"] if state == "BREAKDOWN" else [])
    elif bearish_score > breakdown_score and state == "BREAKDOWN":
        reasons.insert(0, "Bearish watch condition is active")

    fallback_reasons = data.get("signal_reasons") or []
    if not fallback_reasons:
        raw_reason = str(data.get("reason") or "").strip()
        if raw_reason:
            fallback_reasons = [chunk.strip() for chunk in raw_reason.split("/") if chunk.strip()]
    reasons.extend(fallback_reasons)

    trimmed = _limit_unique(reasons, limit=4)
    return trimmed[:4] if len(trimmed) >= 2 else _limit_unique(trimmed + ["Signal needs manual review", "Confirm with chart context"], limit=2)


def _build_action_hint(data: dict[str, Any]) -> str:
    state = str(data.get("signal_state") or "")
    bearish_score = _raw_float(data.get("bearish_score")) or 0.0
    breakdown_score = _raw_float(data.get("breakdown_score")) or 0.0

    if state == "BREAKDOWN":
        if breakdown_score >= 60.0:
            return "Urgent downside review needed"
        return "Breakdown pressure is active"
    if state == "BEARISH_WATCH":
        if bearish_score >= 60.0:
            return "Rebound is weak; wait for stronger confirmation"
        return "Track for additional downside risk"
    return "No action"


def _watchlist_signal_sort_key(item: dict[str, Any]) -> tuple[int, float, float, str]:
    state = item.get("signal_state")
    if item.get("in_snapshot") is False:
        return (3, 0.0, 0.0, item.get("code", ""))
    if state == "BREAKDOWN":
        return (0, -(_raw_float(item.get("breakdown_score")) or 0.0), -(_raw_float(item.get("bearish_score")) or 0.0), item.get("code", ""))
    if state == "BEARISH_WATCH":
        return (1, -(_raw_float(item.get("bearish_score")) or 0.0), -(_raw_float(item.get("breakdown_score")) or 0.0), item.get("code", ""))
    return (2, -(_raw_float(item.get("bearish_score")) or 0.0), -(_raw_float(item.get("breakdown_score")) or 0.0), item.get("code", ""))


def _to_iso_from_timestamp(timestamp: float | None) -> str | None:
    if timestamp is None:
        return None
    return datetime.fromtimestamp(timestamp, _KST).isoformat(timespec="seconds")


def _age_minutes_from_iso(value: Any) -> float | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_KST)
    return max(0.0, (datetime.now(_KST) - parsed.astimezone(_KST)).total_seconds() / 60.0)


def _snapshot_staleness_from_scanned_at(value: Any) -> tuple[bool, float | None]:
    age_minutes = _age_minutes_from_iso(value)
    return bool(age_minutes is None or age_minutes > 180.0), age_minutes


def _market_stale_guard_active(now: datetime | None = None) -> bool:
    current = now or datetime.now(_KST)
    if current.weekday() >= 5:
        return False
    minutes = current.hour * 60 + current.minute
    return _UNIVERSE_STALE_GUARD_START_MINUTES <= minutes <= _UNIVERSE_STALE_GUARD_END_MINUTES


def _read_universe_cache_summary(*, snapshot_scanned_at: Any = None) -> dict[str, Any]:
    universe_total = 0
    universe_updated_at = None
    universe_updated_ts = None

    if _UNIVERSE_CACHE_PATH.is_file():
        universe_updated_ts = _UNIVERSE_CACHE_PATH.stat().st_mtime
        universe_updated_at = _to_iso_from_timestamp(universe_updated_ts)
        try:
            with _UNIVERSE_CACHE_PATH.open("r", encoding="utf-8-sig") as handle:
                payload = json.load(handle)
            if isinstance(payload, dict):
                items = payload.get("items")
                if isinstance(items, list):
                    universe_total = len(items)
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            universe_total = 0

    snapshot_updated_ts = DEFAULT_SNAPSHOT_PATH.stat().st_mtime if DEFAULT_SNAPSHOT_PATH.is_file() else None
    snapshot_updated_at = _to_iso_from_timestamp(snapshot_updated_ts)
    now = datetime.now(_KST)
    stale_delta_minutes = None
    same_trade_day = False
    if universe_updated_ts is not None and snapshot_updated_ts is not None:
        universe_dt = datetime.fromtimestamp(universe_updated_ts, _KST)
        snapshot_dt = datetime.fromtimestamp(snapshot_updated_ts, _KST)
        stale_delta_minutes = round((universe_updated_ts - snapshot_updated_ts) / 60.0, 3)
        same_trade_day = universe_dt.date() == snapshot_dt.date() == now.date()
    if snapshot_scanned_at is None:
        snap = load_snapshot_json(DEFAULT_SNAPSHOT_PATH)
        snapshot_scanned_at = snap.scanned_at if snap else None
    snapshot_is_stale, snapshot_age_minutes = _snapshot_staleness_from_scanned_at(snapshot_scanned_at)
    return {
        "universe_total": universe_total,
        "universe_updated_at": universe_updated_at,
        "snapshot_updated_at": snapshot_updated_at,
        "snapshot_is_stale": snapshot_is_stale,
        "snapshot_age_minutes": round(snapshot_age_minutes, 3) if snapshot_age_minutes is not None else None,
        "snapshot_stale_delta_minutes": stale_delta_minutes,
        "snapshot_stale_guard_active": _market_stale_guard_active(now),
    }


def _row_to_dict(row) -> dict:
    """RecommendationRowData dataclass ??plain dict (JSON ???깆쓧)."""
    trade_plan = getattr(row, "trade_plan", None)
    data = {
        "rank": row.rank,
        "code": row.code,
        "name": row.name,
        "group_key": row.group_key,
        "group": row.group_key,  # ??瑜곷쭊?筌뤿굞???alias
        "signal_state": row.signal_state,
        "pattern_name": row.pattern_name,
        "primary_chart_state": getattr(row, "primary_chart_state", None) or row.pattern_name,
        "chart_conditions": list(getattr(row, "chart_conditions", []) or []),
        "pattern": row.pattern_name,  # ??瑜곷쭊?筌뤿굞???alias
        "pattern_score": _safe(row.pattern_score),
        "bullish_score": _safe(row.bullish_score),
        "bearish_score": _safe(row.bearish_score),
        "breakdown_score": _safe(row.breakdown_score),
        "group_leader_weakness_score": _safe(getattr(row, "group_leader_weakness_score", None)),
        "group_breadth_weakness_score": _safe(getattr(row, "group_breadth_weakness_score", None)),
        "market_risk_off_score": _safe(getattr(row, "market_risk_off_score", None)),
        "context_weakening_score": _safe(getattr(row, "context_weakening_score", None)),
        "preclose_entry_score": _safe(getattr(row, "preclose_entry_score", None)),
        "rs_score": _safe(row.rs_score),
        "quality_score": _safe(row.quality_score),
        "total_score": _safe(row.total_score),
        "similarity": _safe(row.similarity),
        "gap20": _safe(row.gap20),
        "gap60": _safe(row.gap60),
        "ma120": _safe(getattr(row, "ma120", None)),
        "atr": _safe(row.atr),
        "pullback20": _safe(row.pullback20),
        "rebound20": _safe(row.rebound20),
        "vol_ratio": _safe(row.vol_ratio),
        "foreign_avg_5": _safe(getattr(row, "foreign_avg_5", None)),
        "foreign_avg_20": _safe(getattr(row, "foreign_avg_20", None)),
        "foreign_avg_40": _safe(getattr(row, "foreign_avg_40", None)),
        "reason": row.reason,
        "signal_reasons": _row_to_reason_list(row),
        "scanned_at": getattr(row, "scanned_at", None),
        "trade_plan": {
            "trade_side": getattr(trade_plan, "trade_side", None),
            "trade_setup": getattr(trade_plan, "trade_setup", None),
            "entry_min": _safe(getattr(trade_plan, "entry_min", None)),
            "entry_max": _safe(getattr(trade_plan, "entry_max", None)),
            "stop_loss": _safe(getattr(trade_plan, "stop_loss", None)),
            "target_1": _safe(getattr(trade_plan, "target_1", None)),
            "target_2": _safe(getattr(trade_plan, "target_2", None)),
            "risk_reward_1": _safe(getattr(trade_plan, "risk_reward_1", None)),
            "risk_reward_2": _safe(getattr(trade_plan, "risk_reward_2", None)),
            "suggested_position_pct": _safe(getattr(trade_plan, "suggested_position_pct", None)),
            "execution_status": getattr(trade_plan, "execution_status", None),
            "execution_reason": getattr(trade_plan, "execution_reason", None),
            "warning_text": getattr(trade_plan, "warning_text", None),
        } if trade_plan is not None else None,
    }
    data["risk_reasons"] = _build_risk_reasons(data)
    data["action_hint"] = _build_action_hint(data)
    return data


def _ok(data: Any, total: int | None = None) -> dict:
    """??? ?繹먭퍓沅???얜Ŧ堉???臾먯뱺."""
    resp: dict = {"ok": True, "data": data}
    if total is not None:
        resp["total"] = total
    return resp


class ApiError(Exception):
    def __init__(self, status_code: int, error: str, message: str):
        self.status_code = status_code
        self.error = error
        self.message = message
        super().__init__(message)


def _err(status: int, error: str, message: str) -> ApiError:
    return ApiError(status, error, message)


@app.exception_handler(ApiError)
async def api_error_handler(_, exc: ApiError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"ok": False, "error": exc.error, "message": exc.message},
    )


# ??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫
# ??ㅻ쾹?????고돩???β돦裕녻キ?????
# ??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫

def _require_snapshot():
    snap = load_snapshot_json(DEFAULT_SNAPSHOT_PATH)
    if snap is None:
        raise _err(503, "SNAPSHOT_NOT_READY", "???고돩????怨몃쾳. PyQt5 ?繹먮끏??????노뼌???誘る닔? ???덈뺄??琉얠돪??")
    return snap


def _load_daily_cache_df(code: str) -> pd.DataFrame:
    cache_path = _DAILY_CACHE_DIR / f"{code}.pkl"
    if not cache_path.is_file():
        return pd.DataFrame()
    try:
        with cache_path.open("rb") as f:
            raw = pickle.load(f)
    except Exception:
        return pd.DataFrame()
    return _normalize_daily_df(raw)


def _looks_like_stub_daily_cache(cache_path: Path, df: pd.DataFrame) -> bool:
    if len(df) == 0:
        return False
    required = {"date", "open", "high", "low", "close", "volume"}
    if not required.issubset(set(map(str, df.columns))):
        return False
    try:
        return cache_path.stat().st_size == 10022 and len(df) == 180
    except Exception:
        return False


def _refresh_live_daily_cache(code: str) -> bool:
    if not _REFRESH_DAILY_SCRIPT.is_file() or not _VENV_PYTHON.is_file():
        return False
    end_date = datetime.now(_KST).strftime("%Y%m%d")
    try:
        result = subprocess.run(
            [str(_VENV_PYTHON), str(_REFRESH_DAILY_SCRIPT), "--code", code, "--end-date", end_date],
            cwd=str(_ROOT),
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
    except Exception:
        return False
    return result.returncode == 0


def _load_chart_daily_df(code: str) -> pd.DataFrame:
    df = _load_daily_cache_df(code)
    cache_path = _DAILY_CACHE_DIR / f"{code}.pkl"
    if len(df) and not _looks_like_stub_daily_cache(cache_path, df):
        return df
    if _refresh_live_daily_cache(code):
        refreshed = _load_daily_cache_df(code)
        if len(refreshed) and not _looks_like_stub_daily_cache(cache_path, refreshed):
            return refreshed
    return pd.DataFrame()


def _to_chart_candles(df: pd.DataFrame, period: int) -> list[dict[str, Any]]:
    if len(df) == 0:
        return []

    work = df.copy()
    for ma in (5, 20, 60, 120):
        work[f"ma{ma}"] = work["close"].rolling(ma).mean()

    tail = work.tail(period)
    candles: list[dict[str, Any]] = []
    for _, row in tail.iterrows():
        candles.append(
            {
                "date": str(row.get("date", "")),
                "open": _safe_number(row.get("open"), 2),
                "high": _safe_number(row.get("high"), 2),
                "low": _safe_number(row.get("low"), 2),
                "close": _safe_number(row.get("close"), 2),
                "volume": _safe_number(row.get("volume"), 0),
                "ma5": _safe_number(row.get("ma5"), 2),
                "ma20": _safe_number(row.get("ma20"), 2),
                "ma60": _safe_number(row.get("ma60"), 2),
                "ma120": _safe_number(row.get("ma120"), 2),
            }
        )
    return candles


def _to_foreign_avg_placeholder(df: pd.DataFrame) -> dict[str, float | None]:
    if len(df) == 0 or "close" not in df.columns:
        return {"20d": None, "60d": None, "120d": None}
    s = pd.to_numeric(df["close"], errors="coerce")
    out: dict[str, float | None] = {}
    for w in (20, 60, 120):
        out[f"{w}d"] = _safe_number(s.tail(w).mean(), 2)
    return out


def _resolve_chart_foreign_avg(row: Any, df: pd.DataFrame) -> tuple[dict[str, float | None], str]:
    snapshot_levels = {
        "5d": _safe_number(getattr(row, "foreign_avg_5", None), 2),
        "20d": _safe_number(getattr(row, "foreign_avg_20", None), 2),
        "40d": _safe_number(getattr(row, "foreign_avg_40", None), 2),
    }
    if any(value is not None for value in snapshot_levels.values()):
        return snapshot_levels, "scan_snapshot"
    return _to_foreign_avg_placeholder(df), "close_placeholder"


def _coalesce_metric(*values: Any) -> float | int | None:
    for value in values:
        number = _raw_float(value)
        if number is None:
            continue
        if float(number).is_integer():
            return int(number)
        return number
    return None


def _derive_pattern_from_features(ma_status: str, features: dict[str, Any]) -> tuple[str, float, list[str]] | None:
    required = (
        "cur",
        "slope_ma20_pct",
        "slope_ma60_pct",
        "gap_ma20_pct",
        "gap_ma60_pct",
        "atr_pct",
        "pullback_from_20d_high_pct",
        "rebound_from_20d_low_pct",
    )
    if any(features.get(key) is None for key in required):
        return None
    vol_ratio = features.get("vol_ratio_5_20")
    pattern_name = classify_pattern(
        ma_status=ma_status,
        cur=float(features["cur"]),
        ma5=features.get("ma5"),
        ma20=features.get("ma20"),
        ma60=features.get("ma60"),
        slope20=float(features["slope_ma20_pct"]),
        slope60=float(features["slope_ma60_pct"]),
        gap_ma20_pct=float(features["gap_ma20_pct"]),
        gap_ma60_pct=float(features["gap_ma60_pct"]),
        atr=float(features["atr_pct"]),
        pullback_from_20d_high_pct=float(features["pullback_from_20d_high_pct"]),
        rebound_from_20d_low_pct=float(features["rebound_from_20d_low_pct"]),
        vol_ratio_5_20=float(vol_ratio) if vol_ratio is not None else float("nan"),
    )
    pattern_score = score_pattern(
        pattern_name=pattern_name,
        ma_status=ma_status,
        slope20=float(features["slope_ma20_pct"]),
        slope60=float(features["slope_ma60_pct"]),
        gap_ma20_pct=float(features["gap_ma20_pct"]),
        gap_ma60_pct=float(features["gap_ma60_pct"]),
        atr=float(features["atr_pct"]),
        pullback_from_20d_high_pct=float(features["pullback_from_20d_high_pct"]),
        rebound_from_20d_low_pct=float(features["rebound_from_20d_low_pct"]),
        vol_ratio_5_20=float(vol_ratio) if vol_ratio is not None else float("nan"),
    )
    chart_conditions = classify_chart_conditions(
        ma_status=ma_status,
        slope20=float(features["slope_ma20_pct"]),
        slope60=float(features["slope_ma60_pct"]),
        gap_ma20_pct=float(features["gap_ma20_pct"]),
        gap_ma60_pct=float(features["gap_ma60_pct"]),
        atr=float(features["atr_pct"]),
        pullback_from_20d_high_pct=float(features["pullback_from_20d_high_pct"]),
        rebound_from_20d_low_pct=float(features["rebound_from_20d_low_pct"]),
        vol_ratio_5_20=float(vol_ratio) if vol_ratio is not None else float("nan"),
        breakout_proximity_pct=_raw_float(features.get("breakout_proximity_pct")),
        box_width_pct=_raw_float(features.get("box_width_pct")),
    )
    return pattern_name, pattern_score, chart_conditions


def _snapshot_row_to_main_row(snapshot_row, *, use_daily_cache: bool = False) -> MainRowData:
    df = _load_daily_cache_df(snapshot_row.code) if use_daily_cache else pd.DataFrame()
    features = compute_feature_bundle(df) if len(df) else {}
    ma_status = compute_ma_status(df) if len(df) else (getattr(snapshot_row, "ma_status", None) or "INSUFFICIENT")
    base_data = _row_to_dict(snapshot_row)
    derived_pattern = _derive_pattern_from_features(ma_status, features) if features else None
    pattern_name = derived_pattern[0] if derived_pattern else (
        getattr(snapshot_row, "pattern_name", None)
        or getattr(snapshot_row, "pattern", None)
        or "NONE"
    )
    pattern_score = derived_pattern[1] if derived_pattern else (_raw_float(getattr(snapshot_row, "pattern_score", None)) or 0.0)
    chart_conditions = derived_pattern[2] if derived_pattern else list(getattr(snapshot_row, "chart_conditions", []) or [])
    return MainRowData(
        code=snapshot_row.code,
        name=snapshot_row.name,
        group_key=getattr(snapshot_row, "group_key", "") or "",
        signal_state=getattr(snapshot_row, "signal_state", "NEUTRAL") or "NEUTRAL",
        ma_status=ma_status,
        pattern_name=pattern_name,
        pattern_score=pattern_score,
        primary_chart_state=getattr(snapshot_row, "primary_chart_state", None) or pattern_name,
        chart_conditions=chart_conditions,
        bullish_score=_raw_float(getattr(snapshot_row, "bullish_score", None)) or 0.0,
        bearish_score=_raw_float(getattr(snapshot_row, "bearish_score", None)) or 0.0,
        breakdown_score=_raw_float(getattr(snapshot_row, "breakdown_score", None)) or 0.0,
        signal_reasons=base_data.get("signal_reasons") or [],
        risk_reasons=base_data.get("risk_reasons") or [],
        action_hint=base_data.get("action_hint") or "??㉱嶺????",
        warnings=str(getattr(snapshot_row, "reason", "") or ""),
        rs_score=_raw_float(getattr(snapshot_row, "rs_score", None)),
        similarity=_raw_float(getattr(snapshot_row, "similarity", None)),
        ma5=_coalesce_metric(features.get("ma5")),
        ma20=_coalesce_metric(features.get("ma20")),
        ma60=_coalesce_metric(features.get("ma60")),
        ma120=_coalesce_metric(features.get("ma120")),
        gap5=_coalesce_metric(features.get("gap_ma5_pct")),
        gap20=_coalesce_metric(getattr(snapshot_row, "gap20", None), features.get("gap_ma20_pct")),
        gap60=_coalesce_metric(getattr(snapshot_row, "gap60", None), features.get("gap_ma60_pct")),
        atr=_coalesce_metric(getattr(snapshot_row, "atr", None), features.get("atr_pct")),
        slope5=_coalesce_metric(features.get("slope_ma5_pct")),
        slope20=_coalesce_metric(features.get("slope_ma20_pct")),
        slope60=_coalesce_metric(features.get("slope_ma60_pct")),
        pullback20=_coalesce_metric(getattr(snapshot_row, "pullback20", None), features.get("pullback_from_20d_high_pct")),
        rebound20=_coalesce_metric(getattr(snapshot_row, "rebound20", None), features.get("rebound_from_20d_low_pct")),
        vol_ratio=_coalesce_metric(getattr(snapshot_row, "vol_ratio", None), features.get("vol_ratio_5_20")),
        foreign_avg_5=_coalesce_metric(getattr(snapshot_row, "foreign_avg_5", None)),
        foreign_avg_20=_coalesce_metric(getattr(snapshot_row, "foreign_avg_20", None)),
        foreign_avg_40=_coalesce_metric(getattr(snapshot_row, "foreign_avg_40", None)),
        box_upper=_coalesce_metric(features.get("box_upper")),
        box_lower=_coalesce_metric(features.get("box_lower")),
        box_width_pct=_coalesce_metric(features.get("box_width_pct")),
        breakout_proximity_pct=_coalesce_metric(features.get("breakout_proximity_pct")),
        days_since_bullish_alignment=_coalesce_metric(features.get("days_since_bullish_alignment")),
        days_since_ma5_cross_ma20=_coalesce_metric(features.get("days_since_ma5_cross_ma20")),
        days_since_ma20_cross_ma60=_coalesce_metric(features.get("days_since_ma20_cross_ma60")),
        days_since_ma5_cross_down_ma20=_coalesce_metric(features.get("days_since_ma5_cross_down_ma20")),
        days_since_ma20_cross_down_ma60=_coalesce_metric(features.get("days_since_ma20_cross_down_ma60")),
        days_since_price_cross_above_ma5=_coalesce_metric(features.get("days_since_price_cross_above_ma5")),
        days_since_price_cross_above_ma20=_coalesce_metric(features.get("days_since_price_cross_above_ma20")),
        days_since_price_cross_below_ma5=_coalesce_metric(features.get("days_since_price_cross_below_ma5")),
        days_since_price_cross_below_ma20=_coalesce_metric(features.get("days_since_price_cross_below_ma20")),
        recent_large_drop_pct_20d=_coalesce_metric(features.get("recent_large_drop_pct_20d")),
        recent_large_drop_pct_60d=_coalesce_metric(features.get("recent_large_drop_pct_60d")),
    )


def _main_row_to_dict(row: MainRowData, snapshot_row) -> dict[str, Any]:
    data = _row_to_dict(snapshot_row)
    data.update(
        {
            "ma_status": row.ma_status,
            "pattern_name": row.pattern_name,
            "primary_chart_state": row.primary_chart_state or row.pattern_name,
            "chart_conditions": list(row.chart_conditions or []),
            "pattern": row.pattern_name,
            "pattern_score": _safe(row.pattern_score),
            "ma5": _safe(row.ma5),
            "ma20": _safe(row.ma20),
            "ma60": _safe(row.ma60),
            "ma120": _safe(row.ma120),
            "gap5": _safe(row.gap5),
            "gap20": _safe(row.gap20),
            "gap60": _safe(row.gap60),
            "atr": _safe(row.atr),
            "slope5": _safe(row.slope5),
            "slope20": _safe(row.slope20),
            "slope60": _safe(row.slope60),
            "pullback20": _safe(row.pullback20),
            "rebound20": _safe(row.rebound20),
            "vol_ratio": _safe(row.vol_ratio),
            "box_upper": _safe(row.box_upper),
            "box_lower": _safe(row.box_lower),
            "box_width_pct": _safe(row.box_width_pct),
            "breakout_proximity_pct": _safe(row.breakout_proximity_pct),
            "days_since_bullish_alignment": row.days_since_bullish_alignment,
            "days_since_ma5_cross_ma20": row.days_since_ma5_cross_ma20,
            "days_since_ma20_cross_ma60": row.days_since_ma20_cross_ma60,
            "days_since_ma5_cross_down_ma20": row.days_since_ma5_cross_down_ma20,
            "days_since_ma20_cross_down_ma60": row.days_since_ma20_cross_down_ma60,
            "days_since_price_cross_above_ma5": row.days_since_price_cross_above_ma5,
            "days_since_price_cross_above_ma20": row.days_since_price_cross_above_ma20,
            "days_since_price_cross_below_ma5": row.days_since_price_cross_below_ma5,
            "days_since_price_cross_below_ma20": row.days_since_price_cross_below_ma20,
            "recent_large_drop_pct_20d": _safe(row.recent_large_drop_pct_20d),
            "recent_large_drop_pct_60d": _safe(row.recent_large_drop_pct_60d),
            "warnings": row.warnings,
        }
    )
    return data


def _build_scan_rows() -> list[tuple[MainRowData, Any]]:
    snap = _require_snapshot()
    rows: list[tuple[MainRowData, Any]] = []
    for snapshot_row in snap.items:
        rows.append((_snapshot_row_to_main_row(snapshot_row, use_daily_cache=False), snapshot_row))
    return rows


def _build_longterm_service() -> LongTermResearchService:
    return LongTermResearchService(
        daily_cache_dir=_DAILY_CACHE_DIR,
        store=LongTermResearchStore(_LONGTERM_RESEARCH_PATH),
        taxonomy_path=_LONGTERM_TAXONOMY_PATH,
        theme_taxonomy_path=_LONGTERM_THEME_TAXONOMY_PATH,
        news_topic_taxonomy_path=_LONGTERM_NEWS_TOPIC_TAXONOMY_PATH,
        issue_policy_path=_LONGTERM_ISSUE_POLICY_PATH,
    )


def _build_longterm_review_journal() -> LongTermReviewJournal:
    return LongTermReviewJournal(_LONGTERM_REVIEW_LOG_PATH)


def _build_longterm_universe_snapshot_store() -> LongTermUniverseSnapshotStore:
    return LongTermUniverseSnapshotStore(_LONGTERM_UNIVERSE_SNAPSHOT_PATH)


def _build_longterm_issue_queue_store() -> LongTermIssueQueueStore:
    return LongTermIssueQueueStore(_LONGTERM_ISSUE_QUEUE_PATH)


def _build_longterm_shared_group_store() -> LongTermSharedGroupStore:
    return LongTermSharedGroupStore(_LONGTERM_SHARED_GROUPS_PATH)


def _build_longterm_issue_classifier(service: LongTermResearchService | None = None) -> LongTermIssueClassifier:
    service = service or _build_longterm_service()
    return LongTermIssueClassifier(
        theme_taxonomy=service.theme_taxonomy,
        news_topic_taxonomy=service.news_topic_taxonomy,
        universe_by_code=_longterm_universe_meta_by_code(),
        issue_policy=service.issue_policy,
    )


def _build_longterm_issue_collector(service: LongTermResearchService | None = None) -> LongTermIssueCollector:
    service = service or _build_longterm_service()
    return LongTermIssueCollector(
        theme_taxonomy=service.theme_taxonomy,
        universe_by_code=_longterm_universe_meta_by_code(),
        provider=GoogleNewsRssProvider(),
    )


def _build_research_shared_service() -> ResearchSharedService:
    return ResearchSharedService(
        longterm_store=LongTermResearchStore(_LONGTERM_RESEARCH_PATH),
        issue_queue_store=LongTermIssueQueueStore(_LONGTERM_ISSUE_QUEUE_PATH),
        event_store=_event_store,
    )


def _load_json_file_or_default(path: Path, default: Any) -> Any:
    try:
        with path.open("r", encoding="utf-8-sig") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return default


def _write_json_file_best_effort(path: Path, payload: Any) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        return


def _with_longterm_safety(payload: dict[str, Any] | None) -> dict[str, Any]:
    copied = dict(payload or {})
    copied["strategy_scope"] = str(copied.get("strategy_scope") or "longterm_research_only")
    copied["research_only"] = True
    copied["paper_only"] = True
    copied["order_enabled"] = False
    copied["autotrade_eligible"] = False
    copied["live_trading_approved"] = False
    copied.pop("trade_plan", None)
    return copied


def _with_longterm_freshness(payload: dict[str, Any] | None, board: dict[str, Any] | None = None) -> dict[str, Any]:
    copied = dict(payload or {})
    source = copied if any(key in copied for key in ("freshness_status", "research_stale", "snapshot_stale")) else dict(board or {})
    research_stale = True if source.get("research_stale") is None else bool(source.get("research_stale"))
    snapshot_stale = True if source.get("snapshot_stale") is None else bool(source.get("snapshot_stale"))
    freshness_status = str(source.get("freshness_status") or "").strip()
    if freshness_status not in {"fresh", "research_stale", "snapshot_stale", "both_stale"}:
        if research_stale and snapshot_stale:
            freshness_status = "both_stale"
        elif research_stale:
            freshness_status = "research_stale"
        elif snapshot_stale:
            freshness_status = "snapshot_stale"
        else:
            freshness_status = "fresh"
    copied["research_stale"] = research_stale
    copied["snapshot_stale"] = snapshot_stale
    copied["freshness_status"] = freshness_status
    copied["requires_refresh_before_interpretation"] = freshness_status != "fresh"
    return copied


def _longterm_board_candidate_codes(board: dict[str, Any] | None) -> set[str]:
    if not isinstance(board, dict):
        return set()
    candidates = board.get("candidates")
    if not isinstance(candidates, list):
        return set()
    codes: set[str] = set()
    for item in candidates:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code") or "").strip()
        if code:
            codes.add(code)
    return codes


def _longterm_row_codes(rows: list[Any] | None) -> set[str]:
    codes: set[str] = set()
    for row in rows or []:
        code = str(getattr(row, "code", "") or "").strip()
        if code:
            codes.add(code)
    return codes


def _longterm_board_matches_current_universe(board: dict[str, Any] | None, rows: list[Any] | None) -> bool:
    row_codes = _longterm_row_codes(rows)
    if _longterm_board_candidate_codes(board) != row_codes:
        return False
    diagnostics = board.get("diagnostics") if isinstance(board, dict) and isinstance(board.get("diagnostics"), dict) else {}
    try:
        input_rows = int(float(diagnostics.get("input_rows")))
    except (TypeError, ValueError):
        input_rows = 0
    return input_rows == len(row_codes)


def _load_or_build_longterm_board(service: LongTermResearchService, *, force_refresh: bool = False) -> dict[str, Any]:
    cached = service.load_cached_board()
    rows, scanned_at = _longterm_rows_from_latest_snapshot(force_refresh=force_refresh)
    evidence_items = _longterm_evidence_from_config_file() or _default_longterm_evidence_items()
    if isinstance(cached, dict) and _longterm_board_matches_current_universe(cached, rows):
        return _attach_longterm_review_delta(cached, service)
    if isinstance(cached, dict):
        board = service.refresh_board(rows=rows, evidence_items=evidence_items, snapshot_scanned_at=scanned_at)
        return _attach_longterm_review_delta(board, service)
    board = service.build_board(rows=rows, evidence_items=evidence_items, snapshot_scanned_at=scanned_at)
    return _attach_longterm_review_delta(board, service)


def _build_longterm_taxonomy_payload(board: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = board.get("taxonomy") if isinstance(board, dict) else None
    if not isinstance(payload, dict):
        raw = _load_json_file_or_default(_LONGTERM_TAXONOMY_PATH, {})
        news_topic_raw = _load_json_file_or_default(_LONGTERM_NEWS_TOPIC_TAXONOMY_PATH, {})
        payload = {
            "schema_version": int(raw.get("schema_version", 1)) if isinstance(raw, dict) else 1,
            "industries": list(raw.get("industries") or []) if isinstance(raw, dict) else [],
            "news_topics": list(news_topic_raw.get("news_topics") or []) if isinstance(news_topic_raw, dict) else [],
            "sector_aliases": dict(raw.get("sector_aliases") or {}) if isinstance(raw, dict) else {},
            "code_overrides": dict(raw.get("code_overrides") or {}) if isinstance(raw, dict) else {},
            "industry_keyword_overrides": dict(raw.get("industry_keyword_overrides") or {}) if isinstance(raw, dict) else {},
        }
    return _with_longterm_safety(_with_longterm_freshness(payload, board))


def _build_longterm_theme_map_payload(
    board: dict[str, Any] | None = None,
    shared_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = (shared_state or {}).get("theme_map") if isinstance(shared_state, dict) else None
    if not isinstance(payload, dict):
        payload = board.get("theme_map") if isinstance(board, dict) else None
    if not isinstance(payload, dict):
        payload = _load_json_file_or_default(_LONGTERM_THEME_MAP_PATH, {"themes": []})
    normalized = payload if isinstance(payload, dict) else {"themes": []}
    return _with_longterm_safety(_with_longterm_freshness(normalized, board))


def _build_longterm_evidence_payload(
    board: dict[str, Any] | None = None,
    shared_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    normalized_overlay_items = [
        item
        for item in ((shared_state or {}).get("normalized_research_items") or [])
        if isinstance(item, dict)
        and (
            str(item.get("item_kind") or "").strip() == "evidence"
            or bool(item.get("promoted_at"))
        )
    ] if isinstance(shared_state, dict) else []

    def _evidence_groups(items: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        return {
            "score_input_ready": [item for item in items if item.get("score_input_ready")],
            "official_but_not_ready": [item for item in items if item.get("score_eligible") and not item.get("score_input_ready")],
            "watch_only": [item for item in items if not item.get("score_eligible")],
        }

    def _overlay_normalized_group_items(
        groups: dict[str, Any],
        normalized_items: list[dict[str, Any]],
    ) -> dict[str, Any]:
        by_evidence_id = {
            str(item.get("item_id") or "").strip(): item
            for item in normalized_items
            if str(item.get("item_id") or "").strip()
        }
        by_source_url = {
            str(item.get("source_url") or "").strip(): item
            for item in normalized_items
            if str(item.get("source_url") or "").strip()
        }
        by_title = {
            str(item.get("title") or "").strip(): item
            for item in normalized_items
            if str(item.get("title") or "").strip()
        }

        def _overlay_item(item: dict[str, Any]) -> dict[str, Any]:
            evidence_id = str(item.get("evidence_id") or item.get("item_id") or "").strip()
            source_url = str(item.get("source_url") or "").strip()
            title = str(item.get("title") or "").strip()
            normalized = (
                by_evidence_id.get(evidence_id)
                or by_source_url.get(source_url)
                or by_title.get(title)
            )
            if not isinstance(normalized, dict):
                return item
            preserved = {
                "score_eligible": item.get("score_eligible"),
                "score_input_ready": item.get("score_input_ready"),
                "source_eligible": item.get("source_eligible"),
                "source_class": item.get("source_class"),
                "score_block_reason": item.get("score_block_reason"),
                "score_input_age_days": item.get("score_input_age_days"),
                "blocked_reasons": item.get("blocked_reasons"),
                "stale": item.get("stale"),
                "days_old": item.get("days_old"),
                "theme_risk": item.get("theme_risk"),
                "watch_reason": item.get("watch_reason"),
                "research_note": item.get("research_note") or normalized.get("claim") or normalized.get("title"),
            }
            return {**item, **normalized, **preserved}

        return {
            key: [_overlay_item(item) for item in value] if isinstance(value, list) else value
            for key, value in groups.items()
        }

    payload = board.get("evidence_board") if isinstance(board, dict) else None
    if not isinstance(payload, dict):
        raw_evidence = (shared_state or {}).get("evidence_items")
        if not isinstance(raw_evidence, list):
            raw_evidence = board.get("evidence") if isinstance(board, dict) and isinstance(board.get("evidence"), list) else []
        evidence = [item for item in raw_evidence if isinstance(item, dict)]
        payload = {
            "groups": _evidence_groups(evidence),
        }
    if isinstance(payload, dict) and normalized_overlay_items and isinstance(payload.get("groups"), dict):
        payload = {
            **payload,
            "groups": _overlay_normalized_group_items(payload.get("groups") or {}, normalized_overlay_items),
        }
    if isinstance(payload, dict) and isinstance((shared_state or {}).get("saved_evidence_repair_status"), dict):
        payload = {
            **payload,
            "saved_evidence_repair_status": (shared_state or {}).get("saved_evidence_repair_status"),
        }
    if isinstance(payload, dict):
        queue_payload = _load_longterm_issue_queue_payload(_build_longterm_issue_queue_store(), persist_repairs=True)
        if isinstance(queue_payload, dict) and isinstance(queue_payload.get("last_collect_summary"), dict):
            payload = {**payload, "last_collect_summary": queue_payload.get("last_collect_summary")}
        if isinstance(queue_payload, dict):
            classifier = _build_longterm_issue_classifier()
            queue_response = _longterm_issue_queue_response(queue_payload, classifier)
            if isinstance(queue_response, dict):
                queue_counts = queue_response.get("counts") if isinstance(queue_response.get("counts"), dict) else {}
                payload = {
                    **payload,
                    "issue_queue_count": int(queue_counts.get("total") or len(queue_payload.get("items") or [])),
                }
                if isinstance(queue_response.get("saved_raw_queue_repair_status"), dict):
                    payload = {
                        **payload,
                        "saved_raw_queue_repair_status": queue_response.get("saved_raw_queue_repair_status"),
                    }
            if isinstance(queue_response, dict) and isinstance(queue_response.get("mapping_audit"), dict):
                payload = {
                    **payload,
                    "mapping_audit": queue_response.get("mapping_audit"),
                }
            if isinstance(queue_response, dict) and isinstance(queue_response.get("mapping_audit_trend_summary"), dict):
                payload = {
                    **payload,
                    "mapping_audit_trend_summary": queue_response.get("mapping_audit_trend_summary"),
                }
            if isinstance(queue_response, dict) and isinstance(queue_response.get("mapping_audit_action_summary"), dict):
                payload = {
                    **payload,
                    "mapping_audit_action_summary": queue_response.get("mapping_audit_action_summary"),
                }
    return _with_longterm_safety(_with_longterm_freshness(payload, board))


def _build_mapping_expansion_linkage(report: dict[str, Any]) -> dict[str, Any]:
    phase1500 = report.get("phase_target_1500") if isinstance(report.get("phase_target_1500"), dict) else {}
    blocked_codes = {
        str(code).strip()
        for code in (phase1500.get("taxonomy_review_codes") or [])
        if str(code).strip()
    }
    classifier = _build_longterm_issue_classifier()
    queue_payload = _load_longterm_issue_queue_payload(_build_longterm_issue_queue_store(), persist_repairs=True)
    queue_response = _longterm_issue_queue_response(queue_payload, classifier)
    mapping_audit = queue_response.get("mapping_audit") if isinstance(queue_response.get("mapping_audit"), dict) else {}
    operator_workloop_summary = (
        queue_response.get("operator_workloop_summary")
        if isinstance(queue_response.get("operator_workloop_summary"), dict)
        else None
    )
    mapping_apply_impact_summary = (
        queue_response.get("mapping_apply_impact_summary")
        if isinstance(queue_response.get("mapping_apply_impact_summary"), dict)
        else None
    )
    mapping_projection_summary = (
        queue_response.get("mapping_audit_projection_summary")
        if isinstance(queue_response.get("mapping_audit_projection_summary"), dict)
        else None
    )
    operator_weekly_mix_summary = (
        queue_response.get("operator_weekly_mix_summary")
        if isinstance(queue_response.get("operator_weekly_mix_summary"), dict)
        else None
    )
    operator_pipeline_summary = (
        queue_response.get("operator_pipeline_summary")
        if isinstance(queue_response.get("operator_pipeline_summary"), dict)
        else None
    )
    operator_weekly_pipeline_leaderboard = (
        queue_response.get("operator_weekly_pipeline_leaderboard")
        if isinstance(queue_response.get("operator_weekly_pipeline_leaderboard"), dict)
        else None
    )
    operator_weekly_playbook_summary = (
        queue_response.get("operator_weekly_playbook_summary")
        if isinstance(queue_response.get("operator_weekly_playbook_summary"), dict)
        else None
    )
    operator_weekly_pipeline_combo_leaderboard = (
        queue_response.get("operator_weekly_pipeline_combo_leaderboard")
        if isinstance(queue_response.get("operator_weekly_pipeline_combo_leaderboard"), dict)
        else None
    )
    operator_weekly_pipeline_combo_playbook_summary = (
        queue_response.get("operator_weekly_pipeline_combo_playbook_summary")
        if isinstance(queue_response.get("operator_weekly_pipeline_combo_playbook_summary"), dict)
        else None
    )
    operator_weekly_pipeline_combo_calibration_rollup = (
        queue_response.get("operator_weekly_pipeline_combo_calibration_rollup")
        if isinstance(queue_response.get("operator_weekly_pipeline_combo_calibration_rollup"), dict)
        else None
    )
    operator_weekly_pipeline_combo_playbook_calibration_summary = (
        queue_response.get("operator_weekly_pipeline_combo_playbook_calibration_summary")
        if isinstance(queue_response.get("operator_weekly_pipeline_combo_playbook_calibration_summary"), dict)
        else None
    )
    operator_weekly_playbook_calibration_summary = (
        queue_response.get("operator_weekly_playbook_calibration_summary")
        if isinstance(queue_response.get("operator_weekly_playbook_calibration_summary"), dict)
        else None
    )
    operator_weekly_combo_leaderboard = (
        queue_response.get("operator_weekly_combo_leaderboard")
        if isinstance(queue_response.get("operator_weekly_combo_leaderboard"), dict)
        else None
    )
    operator_weekly_scorecard = (
        queue_response.get("operator_weekly_scorecard")
        if isinstance(queue_response.get("operator_weekly_scorecard"), dict)
        else None
    )
    mapping_apply_impact_history = (
        queue_response.get("mapping_apply_impact_history")
        if isinstance(queue_response.get("mapping_apply_impact_history"), list)
        else []
    )
    phase1500_batch_export_history = _normalize_phase1500_batch_export_history(queue_payload.get("phase1500_batch_export_history"))
    phase1500_batch_export_summary = _build_phase1500_batch_export_summary(
        phase1500_batch_export_history,
        current_report=report,
    )
    items = queue_response.get("items") if isinstance(queue_response.get("items"), list) else []
    overlap_codes: set[str] = set()
    overlap_sample: list[dict[str, Any]] = []
    queue_items_touching_blocked_codes = 0

    for item in items:
        if not isinstance(item, dict):
            continue
        item_codes = _merge_unique_strings(item.get("code"), item.get("affected_codes"))
        matched_codes = sorted({code for code in item_codes if code in blocked_codes})
        if not matched_codes:
            continue
        queue_items_touching_blocked_codes += 1
        overlap_codes.update(matched_codes)
        if len(overlap_sample) < 8:
            overlap_sample.append(
                {
                    "issue_id": str(item.get("issue_id") or item.get("item_id") or "").strip(),
                    "title": str(item.get("title") or "").strip(),
                    "matched_codes": matched_codes,
                    "mapping_method": str(item.get("mapping_method") or "").strip() or "unknown",
                    "mapping_confidence": _raw_float(item.get("mapping_confidence")),
                    "mapping_audit_status": str(item.get("mapping_audit_status") or "").strip() or None,
                    "review_status": str(item.get("review_status") or "").strip() or None,
                }
            )

    blocked_taxonomy_count = int(phase1500.get("blocked_taxonomy_count") or 0)
    overlap_count = len(overlap_codes)
    return {
        "blocked_taxonomy_count": blocked_taxonomy_count,
        "queue_total_count": int((queue_response.get("counts") or {}).get("total") or 0),
        "queue_pending_review_count": int((queue_response.get("counts") or {}).get("pending_review") or 0),
        "mapping_reviewed_count": int(mapping_audit.get("reviewed_count") or 0),
        "mapping_unreviewed_count": int(mapping_audit.get("unreviewed_count") or 0),
        "mapping_confirmed_count": int(mapping_audit.get("confirmed_count") or 0),
        "mapping_rejected_count": int(mapping_audit.get("rejected_count") or 0),
        "mapping_needs_taxonomy_update_count": int(mapping_audit.get("needs_taxonomy_update_count") or 0),
        "audited_match_rate": mapping_audit.get("audited_match_rate"),
        "audited_match_rate_delta": mapping_audit.get("audited_match_rate_delta"),
        "reviewed_coverage_rate": mapping_audit.get("reviewed_coverage_rate"),
        "reviewed_coverage_rate_delta": mapping_audit.get("reviewed_coverage_rate_delta"),
        "pipeline_breakdown": mapping_audit.get("pipeline_breakdown") if isinstance(mapping_audit.get("pipeline_breakdown"), list) else [],
        "latest_snapshot_at": mapping_audit.get("latest_snapshot_at"),
        "previous_snapshot_at": mapping_audit.get("previous_snapshot_at"),
        "blocked_code_overlap_count": overlap_count,
        "blocked_code_overlap_pct": round((overlap_count / blocked_taxonomy_count * 100.0), 2) if blocked_taxonomy_count else 0.0,
        "blocked_codes_without_queue_coverage": max(0, blocked_taxonomy_count - overlap_count),
        "queue_items_touching_blocked_codes": queue_items_touching_blocked_codes,
        "mapping_apply_impact_summary": mapping_apply_impact_summary,
        "mapping_audit_projection_summary": mapping_projection_summary,
        "operator_pipeline_summary": operator_pipeline_summary,
        "operator_weekly_pipeline_leaderboard": operator_weekly_pipeline_leaderboard,
        "operator_weekly_pipeline_combo_leaderboard": operator_weekly_pipeline_combo_leaderboard,
        "operator_weekly_pipeline_combo_playbook_summary": operator_weekly_pipeline_combo_playbook_summary,
        "operator_weekly_pipeline_combo_calibration_rollup": operator_weekly_pipeline_combo_calibration_rollup,
        "operator_weekly_pipeline_combo_playbook_calibration_summary": operator_weekly_pipeline_combo_playbook_calibration_summary,
        "operator_workloop_summary": operator_workloop_summary,
        "operator_weekly_mix_summary": operator_weekly_mix_summary,
        "operator_weekly_combo_leaderboard": operator_weekly_combo_leaderboard,
        "operator_weekly_playbook_summary": operator_weekly_playbook_summary,
        "operator_weekly_playbook_calibration_summary": operator_weekly_playbook_calibration_summary,
        "operator_weekly_scorecard": operator_weekly_scorecard,
        "phase1500_batch_export_summary": phase1500_batch_export_summary,
        "phase1500_batch_export_history": phase1500_batch_export_history[-5:],
        "recent_mapping_apply_history": mapping_apply_impact_history[-5:],
        "overlap_sample": overlap_sample,
        "coverage_note": "Overlap only counts taxonomy-blocked expansion names that already have direct code-linked issue queue items. Topic-only queue items can still matter even when overlap stays low.",
    }


def _mapping_apply_metric_block(report: dict[str, Any]) -> dict[str, Any]:
    phase1500 = report.get("phase_target_1500") if isinstance(report.get("phase_target_1500"), dict) else {}
    linkage = report.get("mapping_expansion_linkage") if isinstance(report.get("mapping_expansion_linkage"), dict) else {}
    return {
        "ready_now_count": int(phase1500.get("ready_now_count") or 0),
        "blocked_taxonomy_count": int(phase1500.get("blocked_taxonomy_count") or 0),
        "blocked_daily_cache_count": int(phase1500.get("blocked_daily_cache_count") or 0),
        "remaining_gap_after_ready_now": int(phase1500.get("remaining_gap_after_ready_now") or 0),
        "blocked_code_overlap_count": int(linkage.get("blocked_code_overlap_count") or 0),
        "blocked_codes_without_queue_coverage": int(linkage.get("blocked_codes_without_queue_coverage") or 0),
        "queue_items_touching_blocked_codes": int(linkage.get("queue_items_touching_blocked_codes") or 0),
        "audited_match_rate": linkage.get("audited_match_rate"),
        "reviewed_coverage_rate": linkage.get("reviewed_coverage_rate"),
    }


def _metric_delta(after: dict[str, Any], before: dict[str, Any], key: str) -> Any:
    after_value = after.get(key)
    before_value = before.get(key)
    if after_value is None or before_value is None:
        return None
    if isinstance(after_value, int) and isinstance(before_value, int):
        return after_value - before_value
    try:
        return round(float(after_value) - float(before_value), 3)
    except (TypeError, ValueError):
        return None


def _build_mapping_apply_impact_summary(
    *,
    suggestion_type: str,
    target_key: str,
    applied_at: str,
    before_report: dict[str, Any],
    after_report: dict[str, Any],
) -> dict[str, Any]:
    before_metrics = _mapping_apply_metric_block(before_report)
    after_metrics = _mapping_apply_metric_block(after_report)
    delta = {
        key: _metric_delta(after_metrics, before_metrics, key)
        for key in (
            "ready_now_count",
            "blocked_taxonomy_count",
            "blocked_daily_cache_count",
            "blocked_code_overlap_count",
            "blocked_codes_without_queue_coverage",
            "queue_items_touching_blocked_codes",
            "audited_match_rate",
            "reviewed_coverage_rate",
        )
    }
    if int(delta.get("blocked_taxonomy_count") or 0) < 0:
        impact_label = "taxonomy_block_reduced"
    elif int(delta.get("ready_now_count") or 0) > 0:
        impact_label = "ready_now_increased"
    elif int(delta.get("blocked_code_overlap_count") or 0) > 0 or int(delta.get("queue_items_touching_blocked_codes") or 0) > 0:
        impact_label = "blocked_code_coverage_increased"
    else:
        impact_label = "no_immediate_readiness_change"
    return {
        "suggestion_type": str(suggestion_type or ""),
        "target_key": str(target_key or ""),
        "applied_at": applied_at,
        "impact_label": impact_label,
        "before": before_metrics,
        "after": after_metrics,
        "delta": delta,
        "note": "Taxonomy and alias updates can improve queue coverage immediately, but ready-now gains still depend on daily-cache readiness and whether blocked expansion names are directly touched by reviewed issues.",
    }


def _normalize_mapping_apply_metric_block(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    return {
        "ready_now_count": int(raw.get("ready_now_count") or 0),
        "blocked_taxonomy_count": int(raw.get("blocked_taxonomy_count") or 0),
        "blocked_daily_cache_count": int(raw.get("blocked_daily_cache_count") or 0),
        "remaining_gap_after_ready_now": int(raw.get("remaining_gap_after_ready_now") or 0),
        "blocked_code_overlap_count": int(raw.get("blocked_code_overlap_count") or 0),
        "blocked_codes_without_queue_coverage": int(raw.get("blocked_codes_without_queue_coverage") or 0),
        "queue_items_touching_blocked_codes": int(raw.get("queue_items_touching_blocked_codes") or 0),
        "audited_match_rate": _raw_float(raw.get("audited_match_rate")),
        "reviewed_coverage_rate": _raw_float(raw.get("reviewed_coverage_rate")),
    }


def _normalize_phase1500_lane_snapshot(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    lane_label = str(raw.get("lane_label") or "").strip() or None
    lane_type = str(raw.get("lane_type") or "").strip() or None
    count = int(raw.get("count") or 0)
    batch_row_count = int(raw.get("batch_row_count") or 0)
    remaining_after_batch_count = int(raw.get("remaining_after_batch_count") or 0)
    review_required_count = int(raw.get("review_required_count") or 0)
    dominant_reason = str(raw.get("dominant_reason") or "").strip() or None
    dominant_reason_count = int(raw.get("dominant_reason_count") or 0)
    dominant_bridge_method = str(raw.get("dominant_bridge_method") or "").strip() or None
    if lane_label is None and count <= 0 and batch_row_count <= 0 and remaining_after_batch_count <= 0:
        return None
    return {
        "lane_type": lane_type,
        "lane_label": lane_label,
        "count": count,
        "batch_row_count": batch_row_count,
        "remaining_after_batch_count": remaining_after_batch_count,
        "review_required_count": review_required_count,
        "dominant_reason": dominant_reason,
        "dominant_reason_count": dominant_reason_count,
        "dominant_bridge_method": dominant_bridge_method,
    }


def _normalize_mapping_apply_impact_history(history: Any) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    if not isinstance(history, list):
        return normalized
    for raw in history:
        if not isinstance(raw, dict):
            continue
        delta = raw.get("delta") if isinstance(raw.get("delta"), dict) else {}
        normalized.append(
            {
                "suggestion_type": str(raw.get("suggestion_type") or "").strip(),
                "target_key": str(raw.get("target_key") or "").strip(),
                "applied_at": str(raw.get("applied_at") or "").strip() or None,
                "impact_label": str(raw.get("impact_label") or "").strip() or "no_immediate_readiness_change",
                "before": _normalize_mapping_apply_metric_block(raw.get("before")),
                "after": _normalize_mapping_apply_metric_block(raw.get("after")),
                "delta": {
                    "ready_now_count": _raw_float(delta.get("ready_now_count")),
                    "blocked_taxonomy_count": _raw_float(delta.get("blocked_taxonomy_count")),
                    "blocked_daily_cache_count": _raw_float(delta.get("blocked_daily_cache_count")),
                    "blocked_code_overlap_count": _raw_float(delta.get("blocked_code_overlap_count")),
                    "blocked_codes_without_queue_coverage": _raw_float(delta.get("blocked_codes_without_queue_coverage")),
                    "queue_items_touching_blocked_codes": _raw_float(delta.get("queue_items_touching_blocked_codes")),
                    "audited_match_rate": _raw_float(delta.get("audited_match_rate")),
                    "reviewed_coverage_rate": _raw_float(delta.get("reviewed_coverage_rate")),
                },
                "note": str(raw.get("note") or "").strip() or None,
            }
        )
    return normalized[-10:]


def _normalize_phase1500_batch_export_history(history: Any) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    if not isinstance(history, list):
        return normalized
    for raw in history:
        if not isinstance(raw, dict):
            continue
        source = str(raw.get("source") or "").strip() or "ui_export"
        export_scope = "ui_export"
        lane_type = None
        lane_label = None
        if source.startswith("ui_export:lane:"):
            export_scope = "lane_export"
            lane_payload = source[len("ui_export:lane:") :]
            lane_parts = lane_payload.split(":", 1)
            if lane_parts:
                lane_type = str(lane_parts[0] or "").strip() or None
            if len(lane_parts) > 1:
                lane_label = str(lane_parts[1] or "").strip() or None
        normalized.append(
            {
                "batch_key": str(raw.get("batch_key") or "").strip() or "unknown",
                "row_count": int(raw.get("row_count") or 0),
                "exported_at": str(raw.get("exported_at") or "").strip() or None,
                "source": source,
                "export_scope": str(raw.get("export_scope") or "").strip() or export_scope,
                "lane_type": str(raw.get("lane_type") or "").strip() or lane_type,
                "lane_label": str(raw.get("lane_label") or "").strip() or lane_label,
                "sample_codes": _merge_unique_strings(raw.get("sample_codes"))[:20],
                "recommended_batch_key": str(raw.get("recommended_batch_key") or "").strip() or None,
                "recommended_batch_count": int(raw.get("recommended_batch_count") or 0),
                "snapshot_before_export": _normalize_mapping_apply_metric_block(raw.get("snapshot_before_export")),
                "lane_snapshot_before_export": _normalize_phase1500_lane_snapshot(raw.get("lane_snapshot_before_export")),
            }
        )
    return normalized[-20:]


def _build_mapping_apply_impact_rollup(history: list[dict[str, Any]], *, recent_limit: int = 5) -> dict[str, Any] | None:
    if not history:
        return None
    recent = history[-max(1, recent_limit) :]
    by_type: dict[str, dict[str, Any]] = {}
    total_ready_now_delta = 0
    total_blocked_taxonomy_delta = 0
    total_blocked_overlap_delta = 0
    total_queue_touch_delta = 0
    for item in recent:
        suggestion_type = str(item.get("suggestion_type") or "unknown").strip() or "unknown"
        bucket = by_type.setdefault(
            suggestion_type,
            {
                "suggestion_type": suggestion_type,
                "apply_count": 0,
                "ready_now_delta_sum": 0,
                "blocked_taxonomy_delta_sum": 0,
                "blocked_overlap_delta_sum": 0,
                "queue_touch_delta_sum": 0,
                "audited_match_rate_deltas": [],
                "reviewed_coverage_rate_deltas": [],
            },
        )
        bucket["apply_count"] += 1
        ready_delta = int(_raw_float(((item.get("delta") or {}) if isinstance(item.get("delta"), dict) else {}).get("ready_now_count")) or 0)
        blocked_taxonomy_delta = int(_raw_float(((item.get("delta") or {}) if isinstance(item.get("delta"), dict) else {}).get("blocked_taxonomy_count")) or 0)
        blocked_overlap_delta = int(_raw_float(((item.get("delta") or {}) if isinstance(item.get("delta"), dict) else {}).get("blocked_code_overlap_count")) or 0)
        queue_touch_delta = int(_raw_float(((item.get("delta") or {}) if isinstance(item.get("delta"), dict) else {}).get("queue_items_touching_blocked_codes")) or 0)
        bucket["ready_now_delta_sum"] += ready_delta
        bucket["blocked_taxonomy_delta_sum"] += blocked_taxonomy_delta
        bucket["blocked_overlap_delta_sum"] += blocked_overlap_delta
        bucket["queue_touch_delta_sum"] += queue_touch_delta
        total_ready_now_delta += ready_delta
        total_blocked_taxonomy_delta += blocked_taxonomy_delta
        total_blocked_overlap_delta += blocked_overlap_delta
        total_queue_touch_delta += queue_touch_delta
        audited_delta = _raw_float(((item.get("delta") or {}) if isinstance(item.get("delta"), dict) else {}).get("audited_match_rate"))
        reviewed_delta = _raw_float(((item.get("delta") or {}) if isinstance(item.get("delta"), dict) else {}).get("reviewed_coverage_rate"))
        if audited_delta is not None:
            bucket["audited_match_rate_deltas"].append(audited_delta)
        if reviewed_delta is not None:
            bucket["reviewed_coverage_rate_deltas"].append(reviewed_delta)

    by_suggestion_type = []
    for bucket in by_type.values():
        audited_values = bucket.pop("audited_match_rate_deltas", [])
        reviewed_values = bucket.pop("reviewed_coverage_rate_deltas", [])
        bucket["audited_match_rate_delta_avg"] = round(sum(audited_values) / len(audited_values), 3) if audited_values else None
        bucket["reviewed_coverage_rate_delta_avg"] = round(sum(reviewed_values) / len(reviewed_values), 3) if reviewed_values else None
        by_suggestion_type.append(bucket)
    by_suggestion_type.sort(key=lambda item: (item["blocked_taxonomy_delta_sum"], -item["ready_now_delta_sum"], item["suggestion_type"]))
    return {
        "recent_window_count": len(recent),
        "latest_applied_at": recent[-1].get("applied_at"),
        "total_ready_now_delta": total_ready_now_delta,
        "total_blocked_taxonomy_delta": total_blocked_taxonomy_delta,
        "total_blocked_overlap_delta": total_blocked_overlap_delta,
        "total_queue_touch_delta": total_queue_touch_delta,
        "by_suggestion_type": by_suggestion_type,
    }


def _build_phase1500_batch_export_summary(
    history: list[dict[str, Any]],
    *,
    current_report: dict[str, Any],
    recent_limit: int = 5,
) -> dict[str, Any] | None:
    if not history:
        return None
    recent = history[-max(1, recent_limit) :]
    current_metrics = _mapping_apply_metric_block(current_report)
    last_export = recent[-1] if recent else None
    by_key: dict[str, dict[str, Any]] = {}
    lane_buckets: dict[str, dict[str, Any]] = {}
    for item in recent:
        batch_key = str(item.get("batch_key") or "unknown").strip() or "unknown"
        bucket = by_key.setdefault(
            batch_key,
            {
                "batch_key": batch_key,
                "export_count": 0,
                "total_rows": 0,
                "latest_exported_at": None,
                "latest_recommended_batch_key": None,
            },
        )
        bucket["export_count"] += 1
        bucket["total_rows"] += int(item.get("row_count") or 0)
        exported_at = str(item.get("exported_at") or "").strip() or None
        if exported_at and (bucket["latest_exported_at"] is None or str(bucket["latest_exported_at"]) < exported_at):
            bucket["latest_exported_at"] = exported_at
            bucket["latest_recommended_batch_key"] = str(item.get("recommended_batch_key") or "").strip() or None
        lane_label = str(item.get("lane_label") or "").strip() or None
        lane_type = str(item.get("lane_type") or "").strip() or None
        if lane_label:
            lane_key = f"{lane_type or 'lane'}::{lane_label}"
            lane_bucket = lane_buckets.setdefault(
                lane_key,
                {
                    "lane_key": lane_key,
                    "lane_type": lane_type,
                    "lane_label": lane_label,
                    "export_count": 0,
                    "total_rows": 0,
                    "latest_exported_at": None,
                    "latest_batch_key": None,
                    "latest_lane_snapshot_before_export": None,
                },
            )
            lane_bucket["export_count"] += 1
            lane_bucket["total_rows"] += int(item.get("row_count") or 0)
            if exported_at and (lane_bucket["latest_exported_at"] is None or str(lane_bucket["latest_exported_at"]) < exported_at):
                lane_bucket["latest_exported_at"] = exported_at
                lane_bucket["latest_batch_key"] = batch_key
                lane_bucket["latest_lane_snapshot_before_export"] = _normalize_phase1500_lane_snapshot(item.get("lane_snapshot_before_export"))

    since_last_export = None
    if isinstance(last_export, dict):
        before_metrics = last_export.get("snapshot_before_export") if isinstance(last_export.get("snapshot_before_export"), dict) else {}
        since_last_export = {
            "ready_now_count": _metric_delta(current_metrics, before_metrics, "ready_now_count"),
            "blocked_taxonomy_count": _metric_delta(current_metrics, before_metrics, "blocked_taxonomy_count"),
            "blocked_daily_cache_count": _metric_delta(current_metrics, before_metrics, "blocked_daily_cache_count"),
            "blocked_code_overlap_count": _metric_delta(current_metrics, before_metrics, "blocked_code_overlap_count"),
            "blocked_codes_without_queue_coverage": _metric_delta(current_metrics, before_metrics, "blocked_codes_without_queue_coverage"),
            "queue_items_touching_blocked_codes": _metric_delta(current_metrics, before_metrics, "queue_items_touching_blocked_codes"),
            "audited_match_rate": _metric_delta(current_metrics, before_metrics, "audited_match_rate"),
            "reviewed_coverage_rate": _metric_delta(current_metrics, before_metrics, "reviewed_coverage_rate"),
            "remaining_gap_after_ready_now": int((current_report.get("phase_target_1500") or {}).get("remaining_gap_after_ready_now") or 0)
            - int((before_metrics or {}).get("remaining_gap_after_ready_now") or 0),
        }

    by_batch_key = sorted(
        by_key.values(),
        key=lambda row: (-int(row.get("export_count") or 0), -int(row.get("total_rows") or 0), str(row.get("batch_key") or "")),
    )
    by_lane = sorted(
        lane_buckets.values(),
        key=lambda row: (-int(row.get("export_count") or 0), -int(row.get("total_rows") or 0), str(row.get("lane_label") or "")),
    )
    current_phase1500 = current_report.get("phase_target_1500") if isinstance(current_report.get("phase_target_1500"), dict) else {}
    current_priority_lanes = current_phase1500.get("daily_cache_priority_lanes") if isinstance(current_phase1500, dict) else []
    current_priority_lanes = current_priority_lanes if isinstance(current_priority_lanes, list) else []

    def lane_export_pace_status(*, current_count: int, recent_exported_rows: int, recent_export_coverage_pct: float) -> str:
        if current_count <= 0:
            return "covered"
        if recent_exported_rows <= 0:
            return "stalled"
        if recent_exported_rows >= current_count or recent_export_coverage_pct >= 100.0:
            return "covered"
        if recent_export_coverage_pct >= 50.0 or recent_exported_rows >= max(1, int(current_count * 0.25)):
            return "active"
        return "warming"

    def estimated_windows_to_clear_gap(*, gap_count: int, recent_exported_rows: int) -> int | None:
        if gap_count <= 0:
            return 0
        if recent_exported_rows <= 0:
            return None
        return int(math.ceil(gap_count / recent_exported_rows))

    def lane_delta_status(delta_count: int | None) -> str:
        if delta_count is None:
            return "unknown"
        if delta_count < 0:
            return "reduced"
        if delta_count > 0:
            return "grew"
        return "flat"

    current_lane_progress: list[dict[str, Any]] = []
    for raw_lane in current_priority_lanes:
        if not isinstance(raw_lane, dict):
            continue
        lane_type = str(raw_lane.get("lane_type") or "").strip() or None
        lane_label = str(raw_lane.get("lane_label") or "").strip() or None
        if not lane_label:
            continue
        lane_key = f"{lane_type or 'lane'}::{lane_label}"
        lane_summary = lane_buckets.get(lane_key) or {}
        current_count = int(raw_lane.get("count") or 0)
        current_remaining_after_batch_count = int(raw_lane.get("remaining_after_batch_count") or 0)
        recent_exported_rows = int(lane_summary.get("total_rows") or 0)
        recent_export_coverage_pct = round((recent_exported_rows / current_count * 100.0), 2) if current_count > 0 else 0.0
        recent_export_gap_count = max(0, current_count - recent_exported_rows)
        current_batch_row_count = int(raw_lane.get("batch_row_count") or 0)
        recent_export_vs_batch_pct = round((recent_exported_rows / current_batch_row_count * 100.0), 2) if current_batch_row_count > 0 else 0.0
        latest_lane_snapshot = _normalize_phase1500_lane_snapshot(lane_summary.get("latest_lane_snapshot_before_export"))
        last_export_snapshot_count = int(latest_lane_snapshot.get("count") or 0) if isinstance(latest_lane_snapshot, dict) else None
        last_export_snapshot_remaining_after_batch_count = (
            int(latest_lane_snapshot.get("remaining_after_batch_count") or 0) if isinstance(latest_lane_snapshot, dict) else None
        )
        lane_count_delta_since_last_export = current_count - last_export_snapshot_count if isinstance(last_export_snapshot_count, int) else None
        remaining_after_batch_delta_since_last_export = (
            current_remaining_after_batch_count - last_export_snapshot_remaining_after_batch_count
            if isinstance(last_export_snapshot_remaining_after_batch_count, int)
            else None
        )
        actual_lane_reduction_count = max(0, last_export_snapshot_count - current_count) if isinstance(last_export_snapshot_count, int) else None
        actual_lane_reduction_pct = (
            round((actual_lane_reduction_count / last_export_snapshot_count * 100.0), 2)
            if isinstance(last_export_snapshot_count, int) and last_export_snapshot_count > 0 and isinstance(actual_lane_reduction_count, int)
            else None
        )
        current_lane_progress.append(
            {
                "lane_key": lane_key,
                "lane_type": lane_type,
                "lane_label": lane_label,
                "current_count": current_count,
                "current_batch_row_count": current_batch_row_count,
                "current_remaining_after_batch_count": current_remaining_after_batch_count,
                "recent_export_count": int(lane_summary.get("export_count") or 0),
                "recent_exported_rows": recent_exported_rows,
                "recent_export_gap_count": recent_export_gap_count,
                "recent_export_coverage_pct": recent_export_coverage_pct,
                "recent_export_vs_batch_pct": recent_export_vs_batch_pct,
                "estimated_windows_to_clear_gap": estimated_windows_to_clear_gap(
                    gap_count=recent_export_gap_count,
                    recent_exported_rows=recent_exported_rows,
                ),
                "recent_export_pace_status": lane_export_pace_status(
                    current_count=current_count,
                    recent_exported_rows=recent_exported_rows,
                    recent_export_coverage_pct=recent_export_coverage_pct,
                ),
                "latest_exported_at": lane_summary.get("latest_exported_at"),
                "latest_batch_key": lane_summary.get("latest_batch_key"),
                "last_export_snapshot_count": last_export_snapshot_count,
                "last_export_snapshot_remaining_after_batch_count": last_export_snapshot_remaining_after_batch_count,
                "lane_count_delta_since_last_export": lane_count_delta_since_last_export,
                "remaining_after_batch_delta_since_last_export": remaining_after_batch_delta_since_last_export,
                "actual_lane_reduction_count": actual_lane_reduction_count,
                "actual_lane_reduction_pct": actual_lane_reduction_pct,
                "lane_delta_status": lane_delta_status(lane_count_delta_since_last_export),
                "dominant_bridge_method": raw_lane.get("dominant_bridge_method"),
                "dominant_reason": raw_lane.get("dominant_reason"),
            }
        )
    pace_counts = {"covered": 0, "active": 0, "warming": 0, "stalled": 0}
    for row in current_lane_progress:
        status = str(row.get("recent_export_pace_status") or "").strip() or "stalled"
        if status not in pace_counts:
            pace_counts[status] = 0
        pace_counts[status] += 1
    largest_stalled_lane = None
    stalled_lanes = [row for row in current_lane_progress if str(row.get("recent_export_pace_status") or "") == "stalled"]
    if stalled_lanes:
        largest_stalled_lane = max(
            stalled_lanes,
            key=lambda row: (int(row.get("recent_export_gap_count") or 0), int(row.get("current_count") or 0), str(row.get("lane_label") or "")),
        )
    fastest_lane = None
    moving_lanes = [row for row in current_lane_progress if str(row.get("recent_export_pace_status") or "") in {"covered", "active", "warming"}]
    if moving_lanes:
        fastest_lane = max(
            moving_lanes,
            key=lambda row: (
                float(row.get("recent_export_coverage_pct") or 0.0),
                int(row.get("recent_exported_rows") or 0),
                -int(row.get("recent_export_gap_count") or 0),
                str(row.get("lane_label") or ""),
            ),
        )
    delta_counts = {"reduced": 0, "flat": 0, "grew": 0, "unknown": 0}
    for row in current_lane_progress:
        status = str(row.get("lane_delta_status") or "").strip() or "unknown"
        if status not in delta_counts:
            delta_counts[status] = 0
        delta_counts[status] += 1
    reduced_lanes = [row for row in current_lane_progress if str(row.get("lane_delta_status") or "") == "reduced"]
    top_reduced_lane = None
    if reduced_lanes:
        top_reduced_lane = max(
            reduced_lanes,
            key=lambda row: (
                int(row.get("actual_lane_reduction_count") or 0),
                float(row.get("actual_lane_reduction_pct") or 0.0),
                str(row.get("lane_label") or ""),
            ),
        )
    regressed_lanes = [row for row in current_lane_progress if str(row.get("lane_delta_status") or "") == "grew"]
    top_regressed_lane = None
    if regressed_lanes:
        top_regressed_lane = max(
            regressed_lanes,
            key=lambda row: (
                int(row.get("lane_count_delta_since_last_export") or 0),
                int(row.get("current_count") or 0),
                str(row.get("lane_label") or ""),
            ),
        )
    lane_pace_rollup = {
        "total_lane_count": len(current_lane_progress),
        "covered_lane_count": int(pace_counts.get("covered") or 0),
        "active_lane_count": int(pace_counts.get("active") or 0),
        "warming_lane_count": int(pace_counts.get("warming") or 0),
        "stalled_lane_count": int(pace_counts.get("stalled") or 0),
        "largest_stalled_lane_label": largest_stalled_lane.get("lane_label") if isinstance(largest_stalled_lane, dict) else None,
        "largest_stalled_lane_gap_count": int(largest_stalled_lane.get("recent_export_gap_count") or 0) if isinstance(largest_stalled_lane, dict) else None,
        "fastest_lane_label": fastest_lane.get("lane_label") if isinstance(fastest_lane, dict) else None,
        "fastest_lane_coverage_pct": float(fastest_lane.get("recent_export_coverage_pct") or 0.0) if isinstance(fastest_lane, dict) else None,
    }
    lane_delta_rollup = {
        "total_lane_count": len(current_lane_progress),
        "reduced_lane_count": int(delta_counts.get("reduced") or 0),
        "flat_lane_count": int(delta_counts.get("flat") or 0),
        "grew_lane_count": int(delta_counts.get("grew") or 0),
        "unknown_lane_count": int(delta_counts.get("unknown") or 0),
        "top_reduced_lane_label": top_reduced_lane.get("lane_label") if isinstance(top_reduced_lane, dict) else None,
        "top_reduced_lane_count": int(top_reduced_lane.get("actual_lane_reduction_count") or 0) if isinstance(top_reduced_lane, dict) else None,
        "top_regressed_lane_label": top_regressed_lane.get("lane_label") if isinstance(top_regressed_lane, dict) else None,
        "top_regressed_lane_count": int(top_regressed_lane.get("lane_count_delta_since_last_export") or 0) if isinstance(top_regressed_lane, dict) else None,
    }
    return {
        "recent_window_count": len(recent),
        "last_exported_at": last_export.get("exported_at") if isinstance(last_export, dict) else None,
        "last_batch_key": last_export.get("batch_key") if isinstance(last_export, dict) else None,
        "last_lane_label": last_export.get("lane_label") if isinstance(last_export, dict) else None,
        "since_last_export": since_last_export,
        "by_batch_key": by_batch_key,
        "by_lane": by_lane,
        "lane_pace_rollup": lane_pace_rollup,
        "lane_delta_rollup": lane_delta_rollup,
        "current_lane_progress": current_lane_progress[:5],
    }


def _history_week_key(value: str | None) -> str | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    iso_year, iso_week, _ = parsed.isocalendar()
    return f"{iso_year}-W{iso_week:02d}"


def _build_operator_weekly_scorecard(
    mapping_apply_history: list[dict[str, Any]],
    batch_export_history: list[dict[str, Any]],
    *,
    recent_limit: int = 8,
) -> dict[str, Any] | None:
    buckets: dict[str, dict[str, Any]] = {}

    def ensure_bucket(week_key: str) -> dict[str, Any]:
        bucket = buckets.get(week_key)
        if bucket is None:
            bucket = {
                "week_key": week_key,
                "latest_activity_at": None,
                "mapping_apply_count": 0,
                "batch_export_count": 0,
                "exported_row_count": 0,
                "ready_now_delta_sum": 0,
                "blocked_taxonomy_delta_sum": 0,
                "audited_match_rate_delta_values": [],
                "reviewed_coverage_delta_values": [],
                "suggestion_counts": {},
                "batch_counts": {},
            }
            buckets[week_key] = bucket
        return bucket

    for item in mapping_apply_history:
        if not isinstance(item, dict):
            continue
        week_key = _history_week_key(item.get("applied_at"))
        if not week_key:
            continue
        bucket = ensure_bucket(week_key)
        applied_at = str(item.get("applied_at") or "").strip() or None
        if applied_at and (bucket["latest_activity_at"] is None or str(bucket["latest_activity_at"]) < applied_at):
            bucket["latest_activity_at"] = applied_at
        bucket["mapping_apply_count"] += 1
        delta = item.get("delta") if isinstance(item.get("delta"), dict) else {}
        bucket["ready_now_delta_sum"] += int(_raw_float(delta.get("ready_now_count")) or 0)
        bucket["blocked_taxonomy_delta_sum"] += int(_raw_float(delta.get("blocked_taxonomy_count")) or 0)
        audited_delta = _raw_float(delta.get("audited_match_rate"))
        reviewed_delta = _raw_float(delta.get("reviewed_coverage_rate"))
        if audited_delta is not None:
            bucket["audited_match_rate_delta_values"].append(audited_delta)
        if reviewed_delta is not None:
            bucket["reviewed_coverage_delta_values"].append(reviewed_delta)
        suggestion_type = str(item.get("suggestion_type") or "unknown").strip() or "unknown"
        suggestion_counts = bucket["suggestion_counts"]
        suggestion_counts[suggestion_type] = int(suggestion_counts.get(suggestion_type) or 0) + 1

    for item in batch_export_history:
        if not isinstance(item, dict):
            continue
        week_key = _history_week_key(item.get("exported_at"))
        if not week_key:
            continue
        bucket = ensure_bucket(week_key)
        exported_at = str(item.get("exported_at") or "").strip() or None
        if exported_at and (bucket["latest_activity_at"] is None or str(bucket["latest_activity_at"]) < exported_at):
            bucket["latest_activity_at"] = exported_at
        bucket["batch_export_count"] += 1
        bucket["exported_row_count"] += int(item.get("row_count") or 0)
        batch_key = str(item.get("batch_key") or "unknown").strip() or "unknown"
        batch_counts = bucket["batch_counts"]
        batch_counts[batch_key] = int(batch_counts.get(batch_key) or 0) + 1

    if not buckets:
        return None

    rows = []
    for bucket in buckets.values():
        audited_values = bucket.pop("audited_match_rate_delta_values", [])
        reviewed_values = bucket.pop("reviewed_coverage_delta_values", [])
        suggestion_counts = bucket.pop("suggestion_counts", {})
        batch_counts = bucket.pop("batch_counts", {})
        top_suggestion_type = None
        if suggestion_counts:
            top_suggestion_type = sorted(suggestion_counts.items(), key=lambda item: (-int(item[1]), str(item[0])))[0][0]
        top_batch_key = None
        if batch_counts:
            top_batch_key = sorted(batch_counts.items(), key=lambda item: (-int(item[1]), str(item[0])))[0][0]
        ready_delta = int(bucket.get("ready_now_delta_sum") or 0)
        taxonomy_delta = int(bucket.get("blocked_taxonomy_delta_sum") or 0)
        audited_avg = round(sum(audited_values) / len(audited_values), 3) if audited_values else None
        reviewed_avg = round(sum(reviewed_values) / len(reviewed_values), 3) if reviewed_values else None
        improving = 0
        worsening = 0
        if ready_delta > 0:
            improving += 1
        elif ready_delta < 0:
            worsening += 1
        if taxonomy_delta < 0:
            improving += 1
        elif taxonomy_delta > 0:
            worsening += 1
        if audited_avg is not None:
            if audited_avg > 0:
                improving += 1
            elif audited_avg < 0:
                worsening += 1
        if improving and not worsening:
            status = "improving"
        elif worsening and not improving:
            status = "worsening"
        elif improving or worsening:
            status = "mixed"
        else:
            status = "flat"
        rows.append(
            {
                **bucket,
                "audited_match_rate_delta_avg": audited_avg,
                "reviewed_coverage_rate_delta_avg": reviewed_avg,
                "top_suggestion_type": top_suggestion_type,
                "top_batch_key": top_batch_key,
                "status": status,
                "activity_count": int(bucket.get("mapping_apply_count") or 0) + int(bucket.get("batch_export_count") or 0),
            }
        )

    rows.sort(key=lambda row: str(row.get("week_key") or ""), reverse=True)
    recent = rows[: max(1, recent_limit)]

    def best_week_key(rows_in: list[dict[str, Any]], key_fn) -> str | None:
        if not rows_in:
            return None
        ordered = sorted(rows_in, key=key_fn)
        best = ordered[0]
        return str(best.get("week_key") or "") or None

    busiest_week_key = best_week_key(
        recent,
        lambda row: (-int(row.get("activity_count") or 0), str(row.get("week_key") or "")),
    )
    strongest_ready_week_key = best_week_key(
        recent,
        lambda row: (-int(row.get("ready_now_delta_sum") or 0), str(row.get("week_key") or "")),
    )
    strongest_taxonomy_week_key = best_week_key(
        recent,
        lambda row: (int(row.get("blocked_taxonomy_delta_sum") or 0), str(row.get("week_key") or "")),
    )
    strongest_match_week_key = best_week_key(
        recent,
        lambda row: (-float(_raw_float(row.get("audited_match_rate_delta_avg")) or 0.0), str(row.get("week_key") or "")),
    )

    return {
        "recent_week_count": len(recent),
        "busiest_week_key": busiest_week_key,
        "strongest_ready_week_key": strongest_ready_week_key,
        "strongest_taxonomy_week_key": strongest_taxonomy_week_key,
        "strongest_match_week_key": strongest_match_week_key,
        "weeks": recent,
    }


def _build_operator_weekly_combo_leaderboard(
    weekly_scorecard: dict[str, Any] | None,
    workloop_summary: dict[str, Any] | None,
    calibration_rollup: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    if not isinstance(weekly_scorecard, dict) or not isinstance(workloop_summary, dict):
        return None
    weeks = weekly_scorecard.get("weeks") if isinstance(weekly_scorecard.get("weeks"), list) else []
    week_rows = [row for row in weeks if isinstance(row, dict)]
    if not week_rows:
        return None

    focus = str(workloop_summary.get("current_focus") or "maintain_and_monitor").strip() or "maintain_and_monitor"
    buckets: dict[str, dict[str, Any]] = {}

    for row in week_rows:
        suggestion_type = str(row.get("top_suggestion_type") or "").strip() or None
        batch_key = str(row.get("top_batch_key") or "").strip() or None
        if suggestion_type is None and batch_key is None:
            continue
        combo_key = f"{suggestion_type or 'no_suggestion'}::{batch_key or 'no_batch'}"
        bucket = buckets.get(combo_key)
        if bucket is None:
            bucket = {
                "combo_key": combo_key,
                "suggestion_type": suggestion_type,
                "batch_key": batch_key,
                "week_count": 0,
                "latest_activity_at": None,
                "mapping_apply_count": 0,
                "batch_export_count": 0,
                "exported_row_count": 0,
                "ready_now_delta_sum": 0,
                "blocked_taxonomy_delta_sum": 0,
                "audited_match_rate_delta_values": [],
                "reviewed_coverage_rate_delta_values": [],
            }
            buckets[combo_key] = bucket
        latest_activity_at = str(row.get("latest_activity_at") or "").strip() or None
        if latest_activity_at and (bucket["latest_activity_at"] is None or str(bucket["latest_activity_at"]) < latest_activity_at):
            bucket["latest_activity_at"] = latest_activity_at
        bucket["week_count"] += 1
        bucket["mapping_apply_count"] += int(row.get("mapping_apply_count") or 0)
        bucket["batch_export_count"] += int(row.get("batch_export_count") or 0)
        bucket["exported_row_count"] += int(row.get("exported_row_count") or 0)
        bucket["ready_now_delta_sum"] += int(row.get("ready_now_delta_sum") or 0)
        bucket["blocked_taxonomy_delta_sum"] += int(row.get("blocked_taxonomy_delta_sum") or 0)
        audited_avg = _raw_float(row.get("audited_match_rate_delta_avg"))
        reviewed_avg = _raw_float(row.get("reviewed_coverage_rate_delta_avg"))
        if audited_avg is not None:
            bucket["audited_match_rate_delta_values"].append(audited_avg)
        if reviewed_avg is not None:
            bucket["reviewed_coverage_rate_delta_values"].append(reviewed_avg)

    if not buckets:
        return None

    calibration_rows = (
        calibration_rollup.get("combos")
        if isinstance(calibration_rollup, dict) and isinstance(calibration_rollup.get("combos"), list)
        else []
    )
    calibration_by_key = {
        str(row.get("combo_key") or "").strip(): row
        for row in calibration_rows
        if isinstance(row, dict) and str(row.get("combo_key") or "").strip()
    }

    combo_rows: list[dict[str, Any]] = []
    for bucket in buckets.values():
        audited_values = bucket.pop("audited_match_rate_delta_values", [])
        reviewed_values = bucket.pop("reviewed_coverage_rate_delta_values", [])
        calibration = calibration_by_key.get(str(bucket.get("combo_key") or "").strip(), {})
        audited_avg = round(sum(audited_values) / len(audited_values), 3) if audited_values else None
        reviewed_avg = round(sum(reviewed_values) / len(reviewed_values), 3) if reviewed_values else None
        ready_delta = int(bucket.get("ready_now_delta_sum") or 0)
        taxonomy_delta = int(bucket.get("blocked_taxonomy_delta_sum") or 0)
        improving = 0
        worsening = 0
        if ready_delta > 0:
            improving += 1
        elif ready_delta < 0:
            worsening += 1
        if taxonomy_delta < 0:
            improving += 1
        elif taxonomy_delta > 0:
            worsening += 1
        if audited_avg is not None:
            if audited_avg > 0:
                improving += 1
            elif audited_avg < 0:
                worsening += 1
        if improving and not worsening:
            status = "improving"
        elif worsening and not improving:
            status = "worsening"
        elif improving or worsening:
            status = "mixed"
        else:
            status = "flat"
        combo_rows.append(
            {
                **bucket,
                "audited_match_rate_delta_avg": audited_avg,
                "reviewed_coverage_rate_delta_avg": reviewed_avg,
                "activity_count": int(bucket.get("mapping_apply_count") or 0) + int(bucket.get("batch_export_count") or 0),
                "status": status,
                "latest_calibration_status": str(calibration.get("latest_calibration_status") or "").strip() or None,
                "calibration_run_count": int(calibration.get("calibration_run_count") or 0),
                "aligned_count": int(calibration.get("aligned_count") or 0),
                "ahead_count": int(calibration.get("ahead_count") or 0),
                "slow_count": int(calibration.get("slow_count") or 0),
                "missed_count": int(calibration.get("missed_count") or 0),
                "calibration_score": int(calibration.get("calibration_score") or 0),
            }
        )

    def _best_combo_key(rows: list[dict[str, Any]], key_fn) -> str | None:
        if not rows:
            return None
        ordered = sorted(rows, key=key_fn)
        best = ordered[0]
        return str(best.get("combo_key") or "") or None

    busiest_combo_key = _best_combo_key(
        combo_rows,
        lambda row: (-int(row.get("activity_count") or 0), str(row.get("combo_key") or "")),
    )
    strongest_ready_combo_key = _best_combo_key(
        combo_rows,
        lambda row: (-int(row.get("ready_now_delta_sum") or 0), str(row.get("combo_key") or "")),
    )
    strongest_taxonomy_combo_key = _best_combo_key(
        combo_rows,
        lambda row: (int(row.get("blocked_taxonomy_delta_sum") or 0), str(row.get("combo_key") or "")),
    )
    strongest_match_combo_key = _best_combo_key(
        combo_rows,
        lambda row: (-float(_raw_float(row.get("audited_match_rate_delta_avg")) or 0.0), str(row.get("combo_key") or "")),
    )

    if focus == "raise_match_rate":
        sorted_combos = sorted(
            combo_rows,
            key=lambda row: (
                -int(row.get("calibration_score") or 0),
                -float(_raw_float(row.get("audited_match_rate_delta_avg")) or 0.0),
                -int(row.get("calibration_run_count") or 0),
                -int(row.get("activity_count") or 0),
                str(row.get("combo_key") or ""),
            ),
        )
        recommended_combo_reason = "Reuse the combo with the strongest average audited-match lift first, while preferring combos whose calibration history did not miss."
    elif focus == "reduce_taxonomy_backlog":
        sorted_combos = sorted(
            combo_rows,
            key=lambda row: (
                -int(row.get("calibration_score") or 0),
                int(row.get("blocked_taxonomy_delta_sum") or 0),
                -int(row.get("calibration_run_count") or 0),
                -int(row.get("activity_count") or 0),
                str(row.get("combo_key") or ""),
            ),
        )
        recommended_combo_reason = "Reuse the combo that reduced taxonomy blockers most aggressively, while preferring combos whose calibration history stayed aligned."
    elif focus == "grow_ready_now":
        sorted_combos = sorted(
            combo_rows,
            key=lambda row: (
                -int(row.get("calibration_score") or 0),
                -int(row.get("ready_now_delta_sum") or 0),
                -int(row.get("calibration_run_count") or 0),
                -int(row.get("exported_row_count") or 0),
                str(row.get("combo_key") or ""),
            ),
        )
        recommended_combo_reason = "Reuse the combo that added the most ready-now names, while preferring combos whose calibration history stayed aligned."
    elif focus == "review_queue_first":
        sorted_combos = sorted(
            combo_rows,
            key=lambda row: (
                -int(row.get("calibration_score") or 0),
                -int(row.get("activity_count") or 0),
                -int(row.get("calibration_run_count") or 0),
                -int(row.get("mapping_apply_count") or 0),
                str(row.get("combo_key") or ""),
            ),
        )
        recommended_combo_reason = "Reuse the combo that supported the highest review throughput, while preferring combos whose calibration history did not miss."
    else:
        sorted_combos = sorted(
            combo_rows,
            key=lambda row: (
                -int(row.get("calibration_score") or 0),
                -int(row.get("activity_count") or 0),
                -int(row.get("ready_now_delta_sum") or 0),
                str(row.get("combo_key") or ""),
            ),
        )
        recommended_combo_reason = "Reuse the busiest stable combo while monitoring backlog pace and calibration health."

    sorted_combos = sorted_combos[:8]
    recommended_combo_key = str(sorted_combos[0].get("combo_key") or "").strip() or None
    calibration_aware = bool(calibration_by_key)
    recommended_row = sorted_combos[0] if sorted_combos else None
    recommended_status = str(recommended_row.get("latest_calibration_status") or "").strip() if isinstance(recommended_row, dict) else ""
    if calibration_aware:
        if recommended_status in {"ahead", "aligned"}:
            recommended_combo_reason = f"{recommended_combo_reason} Calibration history supports this combo."
        elif recommended_status in {"slow", "missed"}:
            recommended_combo_reason = f"{recommended_combo_reason} Calibration history is weak, so treat it as a cautious reuse."
        else:
            recommended_combo_reason = f"{recommended_combo_reason} This combo still needs more calibration history."

    return {
        "current_focus": focus,
        "leader_count": len(combo_rows),
        "calibration_aware": calibration_aware,
        "busiest_combo_key": busiest_combo_key,
        "strongest_ready_combo_key": strongest_ready_combo_key,
        "strongest_taxonomy_combo_key": strongest_taxonomy_combo_key,
        "strongest_match_combo_key": strongest_match_combo_key,
        "best_calibrated_combo_key": (
            str(calibration_rollup.get("best_calibrated_combo_key") or "").strip()
            if isinstance(calibration_rollup, dict)
            else None
        ) or None,
        "worst_calibrated_combo_key": (
            str(calibration_rollup.get("worst_calibrated_combo_key") or "").strip()
            if isinstance(calibration_rollup, dict)
            else None
        ) or None,
        "recommended_combo_key": recommended_combo_key,
        "recommended_combo_reason": recommended_combo_reason,
        "combos": sorted_combos,
    }


def _build_operator_weekly_playbook_summary(
    combo_leaderboard: dict[str, Any] | None,
    workloop_summary: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not isinstance(combo_leaderboard, dict) or not isinstance(workloop_summary, dict):
        return None
    combos = combo_leaderboard.get("combos") if isinstance(combo_leaderboard.get("combos"), list) else []
    combo_rows = [row for row in combos if isinstance(row, dict)]
    if not combo_rows:
        return None

    recommended_combo_key = str(combo_leaderboard.get("recommended_combo_key") or "").strip() or None
    combo = next((row for row in combo_rows if str(row.get("combo_key") or "").strip() == recommended_combo_key), combo_rows[0])
    suggestion_type = str(combo.get("suggestion_type") or "").strip() or None
    combo_batch_key = str(combo.get("batch_key") or "").strip() or None
    workloop_batch_key = str(workloop_summary.get("recommended_batch_key") or "").strip() or None
    target_batch_key = combo_batch_key or workloop_batch_key
    week_count = max(1, int(combo.get("week_count") or 0))
    target_mapping_apply_count = max(1, int(round(int(combo.get("mapping_apply_count") or 0) / week_count))) if suggestion_type else 0
    target_batch_export_count = int(round(int(combo.get("batch_export_count") or 0) / week_count)) if combo_batch_key else 0
    target_exported_row_count = int(round(int(combo.get("exported_row_count") or 0) / week_count)) if combo_batch_key else 0
    expected_ready_now_delta_per_week = round(int(combo.get("ready_now_delta_sum") or 0) / week_count, 2)
    expected_blocked_taxonomy_delta_per_week = round(int(combo.get("blocked_taxonomy_delta_sum") or 0) / week_count, 2)
    expected_audited_match_rate_delta_avg = _raw_float(combo.get("audited_match_rate_delta_avg"))
    calibration_status = str(combo.get("latest_calibration_status") or "").strip() or None
    calibration_score = int(combo.get("calibration_score") or 0)

    if suggestion_type and combo_batch_key:
        playbook_status = "combo_ready"
    elif suggestion_type and target_batch_key:
        playbook_status = "suggestion_first"
    elif target_batch_key:
        playbook_status = "batch_first"
    else:
        playbook_status = "monitor_only"

    playbook_steps: list[str] = []
    if suggestion_type:
        playbook_steps.append(
            f"Apply {suggestion_type} about {target_mapping_apply_count} time(s) this week."
        )
    if target_batch_key and target_batch_key != "monitor":
        playbook_steps.append(
            f"Export the {target_batch_key} batch about {max(1, target_batch_export_count or 1)} time(s) and work roughly {max(0, target_exported_row_count)} rows."
        )
    if expected_audited_match_rate_delta_avg is not None:
        playbook_steps.append(
            f"Expect about {round(expected_audited_match_rate_delta_avg * 100)}% audited-match lift if the weekly pattern repeats."
        )
    else:
        playbook_steps.append("Track audited-match delta after each review cycle before widening the batch.")

    if calibration_status in {"ahead", "aligned"}:
        calibration_note = f"Recent calibration is {calibration_status}, so this weekly combo is still in-bounds."
    elif calibration_status == "slow":
        calibration_note = "Recent calibration is slow, so trim the weekly mix until the next checkpoint catches up."
    elif calibration_status == "missed":
        calibration_note = "Recent calibration is missed, so treat this playbook as caution-only until the next checkpoint improves."
    else:
        calibration_note = "No combo-specific calibration history yet, so use this playbook as a research guide only."

    return {
        "current_focus": str(combo_leaderboard.get("current_focus") or workloop_summary.get("current_focus") or "maintain_and_monitor"),
        "playbook_status": playbook_status,
        "recommended_combo_key": recommended_combo_key,
        "recommended_combo_reason": str(combo_leaderboard.get("recommended_combo_reason") or "").strip(),
        "calibration_status": calibration_status,
        "calibration_score": calibration_score,
        "calibration_note": calibration_note,
        "target_suggestion_type": suggestion_type,
        "target_batch_key": target_batch_key,
        "target_mapping_apply_count": target_mapping_apply_count,
        "target_batch_export_count": target_batch_export_count,
        "target_exported_row_count": target_exported_row_count,
        "expected_ready_now_delta_per_week": expected_ready_now_delta_per_week,
        "expected_blocked_taxonomy_delta_per_week": expected_blocked_taxonomy_delta_per_week,
        "expected_audited_match_rate_delta_avg": expected_audited_match_rate_delta_avg,
        "playbook_steps": playbook_steps,
    }


def _playbook_delta_state(expected: float | None, actual: float | None) -> str:
    if expected is None or actual is None:
        return "unknown"
    if abs(expected) < 1e-9:
        if abs(actual) < 1e-9:
            return "aligned"
        return "ahead" if actual > 0 else "missed"
    if expected > 0:
        if actual >= expected:
            return "ahead" if actual > expected else "aligned"
        return "missed" if actual <= 0 else "slow"
    if actual <= expected:
        return "ahead" if actual < expected else "aligned"
    return "missed" if actual >= 0 else "slow"


def _playbook_level_state(
    expected: float | None,
    actual: float | None,
    *,
    lower_is_better: bool = False,
) -> str:
    if expected is None or actual is None:
        return "unknown"
    if abs(actual - expected) < 1e-9:
        return "aligned"
    if lower_is_better:
        if actual < expected:
            return "ahead"
        if abs(expected) < 1e-9:
            return "missed"
        return "missed" if actual >= (expected * 1.5) else "slow"
    if actual > expected:
        return "ahead"
    return "missed" if actual <= 0 else "slow"


def _pipeline_breakdown_row_by_key(snapshot: dict[str, Any] | None, pipeline_key: str | None) -> dict[str, Any] | None:
    if not isinstance(snapshot, dict):
        return None
    lookup_key = str(pipeline_key or "").strip()
    if not lookup_key:
        return None
    for row in _normalize_pipeline_breakdown_rows(snapshot.get("pipeline_breakdown")):
        if str(row.get("pipeline_key") or "").strip() == lookup_key:
            return row
    return None


def _build_playbook_calibration_from_pair(
    baseline_snapshot: dict[str, Any] | None,
    comparison_snapshot: dict[str, Any] | None,
) -> dict[str, Any]:
    if not isinstance(baseline_snapshot, dict) or not isinstance(comparison_snapshot, dict):
        return {
            "status": "insufficient_history",
            "baseline_snapshot_at": baseline_snapshot.get("captured_at") if isinstance(baseline_snapshot, dict) else None,
            "comparison_snapshot_at": comparison_snapshot.get("captured_at") if isinstance(comparison_snapshot, dict) else None,
            "baseline_combo_key": str(baseline_snapshot.get("playbook_combo_key") or "").strip() or None if isinstance(baseline_snapshot, dict) else None,
            "baseline_playbook_status": str(baseline_snapshot.get("playbook_status") or "").strip() or None if isinstance(baseline_snapshot, dict) else None,
            "expected_ready_now_delta": None,
            "actual_ready_now_delta": None,
            "expected_blocked_taxonomy_delta": None,
            "actual_blocked_taxonomy_delta": None,
            "expected_audited_match_rate_delta": None,
            "actual_audited_match_rate_delta": None,
        }

    expected_ready_now_delta = _raw_float(baseline_snapshot.get("playbook_expected_ready_now_delta_per_week"))
    expected_blocked_taxonomy_delta = _raw_float(baseline_snapshot.get("playbook_expected_blocked_taxonomy_delta_per_week"))
    expected_audited_match_rate_delta = _raw_float(baseline_snapshot.get("playbook_expected_audited_match_rate_delta_avg"))
    actual_ready_now_delta = round(
        float(int(comparison_snapshot.get("phase1500_ready_now_count") or 0) - int(baseline_snapshot.get("phase1500_ready_now_count") or 0)),
        3,
    )
    actual_blocked_taxonomy_delta = round(
        float(
            int(comparison_snapshot.get("phase1500_blocked_taxonomy_count") or 0)
            - int(baseline_snapshot.get("phase1500_blocked_taxonomy_count") or 0)
        ),
        3,
    )
    actual_audited_match_rate_delta = (
        round(
            float(comparison_snapshot.get("audited_match_rate")) - float(baseline_snapshot.get("audited_match_rate")),
            3,
        )
        if comparison_snapshot.get("audited_match_rate") is not None and baseline_snapshot.get("audited_match_rate") is not None
        else None
    )

    states = [
        _playbook_delta_state(expected_ready_now_delta, actual_ready_now_delta),
        _playbook_delta_state(expected_blocked_taxonomy_delta, actual_blocked_taxonomy_delta),
        _playbook_delta_state(expected_audited_match_rate_delta, actual_audited_match_rate_delta),
    ]
    comparable_states = [state for state in states if state != "unknown"]
    if not comparable_states:
        status = "insufficient_history"
    elif "missed" in comparable_states:
        status = "missed"
    elif "slow" in comparable_states:
        status = "slow"
    elif "ahead" in comparable_states:
        status = "ahead"
    else:
        status = "aligned"

    return {
        "status": status,
        "baseline_snapshot_at": baseline_snapshot.get("captured_at"),
        "comparison_snapshot_at": comparison_snapshot.get("captured_at"),
        "baseline_combo_key": str(baseline_snapshot.get("playbook_combo_key") or "").strip() or None,
        "baseline_playbook_status": str(baseline_snapshot.get("playbook_status") or "").strip() or None,
        "expected_ready_now_delta": expected_ready_now_delta,
        "actual_ready_now_delta": actual_ready_now_delta,
        "expected_blocked_taxonomy_delta": expected_blocked_taxonomy_delta,
        "actual_blocked_taxonomy_delta": actual_blocked_taxonomy_delta,
        "expected_audited_match_rate_delta": expected_audited_match_rate_delta,
        "actual_audited_match_rate_delta": actual_audited_match_rate_delta,
    }


def _build_pipeline_combo_playbook_calibration_from_pair(
    baseline_snapshot: dict[str, Any] | None,
    comparison_snapshot: dict[str, Any] | None,
) -> dict[str, Any]:
    combo_calibration = _build_playbook_calibration_from_pair(baseline_snapshot, comparison_snapshot)
    if not isinstance(baseline_snapshot, dict) or not isinstance(comparison_snapshot, dict):
        return {
            **combo_calibration,
            "baseline_combo_pipeline_key": (
                str(baseline_snapshot.get("playbook_combo_pipeline_key") or "").strip() or None
                if isinstance(baseline_snapshot, dict)
                else None
            ),
            "baseline_pipeline_key": (
                str(baseline_snapshot.get("playbook_pipeline_key") or "").strip() or None
                if isinstance(baseline_snapshot, dict)
                else None
            ),
            "pair_present_in_comparison": False,
            "expected_pipeline_audited_match_rate": None,
            "actual_pipeline_audited_match_rate": None,
            "expected_pipeline_reviewed_coverage_rate": None,
            "actual_pipeline_reviewed_coverage_rate": None,
            "expected_pipeline_rejection_rate": None,
            "actual_pipeline_rejection_rate": None,
            "expected_pipeline_taxonomy_update_rate": None,
            "actual_pipeline_taxonomy_update_rate": None,
        }

    pipeline_key = str(baseline_snapshot.get("playbook_pipeline_key") or "").strip() or None
    comparison_pipeline = _pipeline_breakdown_row_by_key(comparison_snapshot, pipeline_key)
    expected_pipeline_audited_match_rate = _raw_float(baseline_snapshot.get("playbook_expected_pipeline_audited_match_rate"))
    expected_pipeline_reviewed_coverage_rate = _raw_float(baseline_snapshot.get("playbook_expected_pipeline_reviewed_coverage_rate"))
    expected_pipeline_rejection_rate = _raw_float(baseline_snapshot.get("playbook_expected_pipeline_rejection_rate"))
    expected_pipeline_taxonomy_update_rate = _raw_float(baseline_snapshot.get("playbook_expected_pipeline_taxonomy_update_rate"))
    actual_pipeline_audited_match_rate = _raw_float(comparison_pipeline.get("audited_match_rate")) if comparison_pipeline else None
    actual_pipeline_reviewed_coverage_rate = _raw_float(comparison_pipeline.get("reviewed_coverage_rate")) if comparison_pipeline else None
    actual_pipeline_rejection_rate = _raw_float(comparison_pipeline.get("rejection_rate")) if comparison_pipeline else None
    actual_pipeline_taxonomy_update_rate = _raw_float(comparison_pipeline.get("taxonomy_update_rate")) if comparison_pipeline else None

    combo_states = [
        _playbook_delta_state(combo_calibration.get("expected_ready_now_delta"), combo_calibration.get("actual_ready_now_delta")),
        _playbook_delta_state(combo_calibration.get("expected_blocked_taxonomy_delta"), combo_calibration.get("actual_blocked_taxonomy_delta")),
        _playbook_delta_state(combo_calibration.get("expected_audited_match_rate_delta"), combo_calibration.get("actual_audited_match_rate_delta")),
    ]
    pipeline_states = [
        _playbook_level_state(expected_pipeline_audited_match_rate, actual_pipeline_audited_match_rate),
        _playbook_level_state(expected_pipeline_reviewed_coverage_rate, actual_pipeline_reviewed_coverage_rate),
        _playbook_level_state(expected_pipeline_rejection_rate, actual_pipeline_rejection_rate, lower_is_better=True),
        _playbook_level_state(expected_pipeline_taxonomy_update_rate, actual_pipeline_taxonomy_update_rate, lower_is_better=True),
    ]
    comparable_states = [state for state in [*combo_states, *pipeline_states] if state != "unknown"]
    if not comparison_pipeline and pipeline_key:
        status = "missed"
    elif not comparable_states:
        status = "insufficient_history"
    elif "missed" in comparable_states:
        status = "missed"
    elif "slow" in comparable_states:
        status = "slow"
    elif "ahead" in comparable_states:
        status = "ahead"
    else:
        status = "aligned"

    return {
        **combo_calibration,
        "status": status,
        "baseline_combo_pipeline_key": str(baseline_snapshot.get("playbook_combo_pipeline_key") or "").strip() or None,
        "baseline_pipeline_key": pipeline_key,
        "pair_present_in_comparison": comparison_pipeline is not None,
        "expected_pipeline_audited_match_rate": expected_pipeline_audited_match_rate,
        "actual_pipeline_audited_match_rate": actual_pipeline_audited_match_rate,
        "expected_pipeline_reviewed_coverage_rate": expected_pipeline_reviewed_coverage_rate,
        "actual_pipeline_reviewed_coverage_rate": actual_pipeline_reviewed_coverage_rate,
        "expected_pipeline_rejection_rate": expected_pipeline_rejection_rate,
        "actual_pipeline_rejection_rate": actual_pipeline_rejection_rate,
        "expected_pipeline_taxonomy_update_rate": expected_pipeline_taxonomy_update_rate,
        "actual_pipeline_taxonomy_update_rate": actual_pipeline_taxonomy_update_rate,
    }


def _build_operator_weekly_combo_calibration_rollup(
    history: list[dict[str, Any]],
    current_snapshot: dict[str, Any] | None,
) -> dict[str, Any] | None:
    timeline = [row for row in history if isinstance(row, dict)]
    if isinstance(current_snapshot, dict):
        if not timeline or _mapping_audit_history_signature(timeline[-1]) != _mapping_audit_history_signature(current_snapshot):
            timeline = [*timeline, current_snapshot]
    if len(timeline) < 2:
        return None

    score_map = {
        "ahead": 2,
        "aligned": 1,
        "slow": -1,
        "missed": -2,
    }
    buckets: dict[str, dict[str, Any]] = {}

    for index in range(len(timeline) - 1):
        baseline_snapshot = timeline[index]
        comparison_snapshot = timeline[index + 1]
        combo_key = str(baseline_snapshot.get("playbook_combo_key") or "").strip()
        if not combo_key:
            continue
        calibration = _build_playbook_calibration_from_pair(baseline_snapshot, comparison_snapshot)
        status = str(calibration.get("status") or "").strip() or "insufficient_history"
        bucket = buckets.get(combo_key)
        if bucket is None:
            bucket = {
                "combo_key": combo_key,
                "calibration_run_count": 0,
                "latest_calibration_status": None,
                "latest_comparison_snapshot_at": None,
                "aligned_count": 0,
                "ahead_count": 0,
                "slow_count": 0,
                "missed_count": 0,
                "calibration_score": 0,
            }
            buckets[combo_key] = bucket

        bucket["calibration_run_count"] += 1
        if status in score_map:
            bucket[f"{status}_count"] += 1
            bucket["calibration_score"] += score_map[status]
        comparison_at = str(calibration.get("comparison_snapshot_at") or "").strip() or None
        latest_at = str(bucket.get("latest_comparison_snapshot_at") or "").strip() or None
        if comparison_at and (latest_at is None or latest_at <= comparison_at):
            bucket["latest_comparison_snapshot_at"] = comparison_at
            bucket["latest_calibration_status"] = status

    combo_rows = list(buckets.values())
    if not combo_rows:
        return None

    ordered_best = sorted(
        combo_rows,
        key=lambda row: (
            -int(row.get("calibration_score") or 0),
            -int(row.get("aligned_count") or 0) - int(row.get("ahead_count") or 0),
            -int(row.get("calibration_run_count") or 0),
            str(row.get("combo_key") or ""),
        ),
    )
    ordered_worst = sorted(
        combo_rows,
        key=lambda row: (
            int(row.get("calibration_score") or 0),
            int(row.get("aligned_count") or 0) + int(row.get("ahead_count") or 0),
            -int(row.get("calibration_run_count") or 0),
            str(row.get("combo_key") or ""),
        ),
    )

    return {
        "combo_count": len(combo_rows),
        "best_calibrated_combo_key": str(ordered_best[0].get("combo_key") or "").strip() or None,
        "worst_calibrated_combo_key": str(ordered_worst[0].get("combo_key") or "").strip() or None,
        "combos": ordered_best,
    }


def _build_operator_weekly_playbook_calibration_summary(
    history: list[dict[str, Any]],
    current_snapshot: dict[str, Any] | None,
) -> dict[str, Any] | None:
    history_rows = [row for row in history if isinstance(row, dict)]
    if not history_rows or not isinstance(current_snapshot, dict):
        return None

    comparison_snapshot: dict[str, Any] = current_snapshot
    baseline_pool = history_rows
    if _mapping_audit_history_signature(history_rows[-1]) == _mapping_audit_history_signature(current_snapshot):
        comparison_snapshot = history_rows[-1]
        baseline_pool = history_rows[:-1]

    baseline_snapshot = next(
        (
            row
            for row in reversed(baseline_pool)
            if str(row.get("playbook_combo_key") or "").strip()
            or str(row.get("playbook_status") or "").strip()
            or row.get("playbook_expected_ready_now_delta_per_week") is not None
            or row.get("playbook_expected_blocked_taxonomy_delta_per_week") is not None
            or row.get("playbook_expected_audited_match_rate_delta_avg") is not None
        ),
        None,
    )
    if not isinstance(baseline_snapshot, dict):
        return {
            "status": "insufficient_history",
            "baseline_snapshot_at": None,
            "comparison_snapshot_at": comparison_snapshot.get("captured_at"),
            "baseline_combo_key": None,
            "baseline_playbook_status": None,
            "expected_ready_now_delta": None,
            "actual_ready_now_delta": None,
            "expected_blocked_taxonomy_delta": None,
            "actual_blocked_taxonomy_delta": None,
            "expected_audited_match_rate_delta": None,
            "actual_audited_match_rate_delta": None,
        }

    return _build_playbook_calibration_from_pair(baseline_snapshot, comparison_snapshot)


def _build_operator_weekly_pipeline_combo_calibration_rollup(
    history: list[dict[str, Any]],
    current_snapshot: dict[str, Any] | None,
) -> dict[str, Any] | None:
    timeline = [row for row in history if isinstance(row, dict)]
    if isinstance(current_snapshot, dict):
        if not timeline or _mapping_audit_history_signature(timeline[-1]) != _mapping_audit_history_signature(current_snapshot):
            timeline = [*timeline, current_snapshot]
    if len(timeline) < 2:
        return None

    score_map = {
        "ahead": 2,
        "aligned": 1,
        "slow": -1,
        "missed": -2,
    }
    buckets: dict[str, dict[str, Any]] = {}

    for index in range(len(timeline) - 1):
        baseline_snapshot = timeline[index]
        comparison_snapshot = timeline[index + 1]
        combo_pipeline_key = str(baseline_snapshot.get("playbook_combo_pipeline_key") or "").strip()
        if not combo_pipeline_key:
            continue
        calibration = _build_pipeline_combo_playbook_calibration_from_pair(baseline_snapshot, comparison_snapshot)
        status = str(calibration.get("status") or "").strip() or "insufficient_history"
        bucket = buckets.get(combo_pipeline_key)
        if bucket is None:
            bucket = {
                "combo_pipeline_key": combo_pipeline_key,
                "pipeline_key": str(calibration.get("baseline_pipeline_key") or "").strip() or None,
                "calibration_run_count": 0,
                "latest_calibration_status": None,
                "latest_comparison_snapshot_at": None,
                "pair_missing_count": 0,
                "aligned_count": 0,
                "ahead_count": 0,
                "slow_count": 0,
                "missed_count": 0,
                "calibration_score": 0,
            }
            buckets[combo_pipeline_key] = bucket

        bucket["calibration_run_count"] += 1
        if not bool(calibration.get("pair_present_in_comparison")):
            bucket["pair_missing_count"] += 1
        if status in score_map:
            bucket[f"{status}_count"] += 1
            bucket["calibration_score"] += score_map[status]
        comparison_at = str(calibration.get("comparison_snapshot_at") or "").strip() or None
        latest_at = str(bucket.get("latest_comparison_snapshot_at") or "").strip() or None
        if comparison_at and (latest_at is None or latest_at <= comparison_at):
            bucket["latest_comparison_snapshot_at"] = comparison_at
            bucket["latest_calibration_status"] = status

    pair_rows = list(buckets.values())
    if not pair_rows:
        return None

    ordered_best = sorted(
        pair_rows,
        key=lambda row: (
            -int(row.get("calibration_score") or 0),
            -int(row.get("aligned_count") or 0) - int(row.get("ahead_count") or 0),
            int(row.get("pair_missing_count") or 0),
            -int(row.get("calibration_run_count") or 0),
            str(row.get("combo_pipeline_key") or ""),
        ),
    )
    ordered_worst = sorted(
        pair_rows,
        key=lambda row: (
            int(row.get("calibration_score") or 0),
            -int(row.get("pair_missing_count") or 0),
            int(row.get("aligned_count") or 0) + int(row.get("ahead_count") or 0),
            -int(row.get("calibration_run_count") or 0),
            str(row.get("combo_pipeline_key") or ""),
        ),
    )

    return {
        "pair_count": len(pair_rows),
        "best_calibrated_combo_pipeline_key": str(ordered_best[0].get("combo_pipeline_key") or "").strip() or None,
        "worst_calibrated_combo_pipeline_key": str(ordered_worst[0].get("combo_pipeline_key") or "").strip() or None,
        "pairs": ordered_best,
    }


def _build_operator_weekly_pipeline_combo_playbook_calibration_summary(
    history: list[dict[str, Any]],
    current_snapshot: dict[str, Any] | None,
) -> dict[str, Any] | None:
    history_rows = [row for row in history if isinstance(row, dict)]
    if not history_rows or not isinstance(current_snapshot, dict):
        return None

    comparison_snapshot: dict[str, Any] = current_snapshot
    baseline_pool = history_rows
    if _mapping_audit_history_signature(history_rows[-1]) == _mapping_audit_history_signature(current_snapshot):
        comparison_snapshot = history_rows[-1]
        baseline_pool = history_rows[:-1]

    baseline_snapshot = next(
        (
            row
            for row in reversed(baseline_pool)
            if str(row.get("playbook_combo_pipeline_key") or "").strip()
            or str(row.get("playbook_pipeline_key") or "").strip()
            or row.get("playbook_expected_pipeline_audited_match_rate") is not None
            or row.get("playbook_expected_pipeline_reviewed_coverage_rate") is not None
            or row.get("playbook_expected_pipeline_rejection_rate") is not None
            or row.get("playbook_expected_pipeline_taxonomy_update_rate") is not None
        ),
        None,
    )
    if not isinstance(baseline_snapshot, dict):
        return {
            "status": "insufficient_history",
            "baseline_snapshot_at": None,
            "comparison_snapshot_at": comparison_snapshot.get("captured_at"),
            "baseline_combo_pipeline_key": None,
            "baseline_pipeline_key": None,
            "pair_present_in_comparison": False,
            "expected_pipeline_audited_match_rate": None,
            "actual_pipeline_audited_match_rate": None,
            "expected_pipeline_reviewed_coverage_rate": None,
            "actual_pipeline_reviewed_coverage_rate": None,
            "expected_pipeline_rejection_rate": None,
            "actual_pipeline_rejection_rate": None,
            "expected_pipeline_taxonomy_update_rate": None,
            "actual_pipeline_taxonomy_update_rate": None,
        }

    return _build_pipeline_combo_playbook_calibration_from_pair(baseline_snapshot, comparison_snapshot)


def _build_operator_weekly_mix_summary(
    weekly_scorecard: dict[str, Any] | None,
    workloop_summary: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not isinstance(weekly_scorecard, dict) or not isinstance(workloop_summary, dict):
        return None
    weeks = weekly_scorecard.get("weeks") if isinstance(weekly_scorecard.get("weeks"), list) else []
    rows = [row for row in weeks if isinstance(row, dict)]
    if not rows:
        return None

    focus = str(workloop_summary.get("current_focus") or "maintain_and_monitor").strip() or "maintain_and_monitor"

    def _best_row_for_focus() -> dict[str, Any]:
        if focus == "raise_match_rate":
            ranked = sorted(
                rows,
                key=lambda row: (
                    -float(_raw_float(row.get("audited_match_rate_delta_avg")) or 0.0),
                    -int(row.get("activity_count") or 0),
                    str(row.get("week_key") or ""),
                ),
            )
            return ranked[0]
        if focus == "reduce_taxonomy_backlog":
            ranked = sorted(
                rows,
                key=lambda row: (
                    int(row.get("blocked_taxonomy_delta_sum") or 0),
                    -int(row.get("activity_count") or 0),
                    str(row.get("week_key") or ""),
                ),
            )
            return ranked[0]
        if focus == "grow_ready_now":
            ranked = sorted(
                rows,
                key=lambda row: (
                    -int(row.get("ready_now_delta_sum") or 0),
                    -int(row.get("exported_row_count") or 0),
                    str(row.get("week_key") or ""),
                ),
            )
            return ranked[0]
        if focus == "review_queue_first":
            ranked = sorted(
                rows,
                key=lambda row: (
                    -int(row.get("activity_count") or 0),
                    -int(row.get("mapping_apply_count") or 0),
                    str(row.get("week_key") or ""),
                ),
            )
            return ranked[0]
        ranked = sorted(
            rows,
            key=lambda row: (
                -int(row.get("activity_count") or 0),
                -int(row.get("ready_now_delta_sum") or 0),
                str(row.get("week_key") or ""),
            ),
        )
        return ranked[0]

    best_row = _best_row_for_focus()
    recommended_suggestion_type = (
        str(best_row.get("top_suggestion_type") or "").strip()
        or str(workloop_summary.get("primary_suggestion_type") or "").strip()
        or None
    )
    row_batch_key = str(best_row.get("top_batch_key") or "").strip() or None
    recommended_batch_key = row_batch_key

    if recommended_suggestion_type and recommended_batch_key and recommended_batch_key != "monitor":
        combo_status = "suggestion_and_batch"
    elif recommended_suggestion_type:
        combo_status = "suggestion_only"
    elif recommended_batch_key and recommended_batch_key != "monitor":
        combo_status = "batch_only"
    else:
        combo_status = "insufficient_history"

    if focus == "raise_match_rate":
        rationale = (
            f"{best_row.get('week_key') or '--'} showed the best audited-match lift, so reuse that suggestion pattern before forcing more expansion."
        )
    elif focus == "reduce_taxonomy_backlog":
        rationale = (
            f"{best_row.get('week_key') or '--'} cleared taxonomy blockers most effectively, so keep the same suggestion/batch pattern until blocked names shrink."
        )
    elif focus == "grow_ready_now":
        rationale = (
            f"{best_row.get('week_key') or '--'} produced the strongest ready-now growth, so repeat that weekly mix first."
        )
    elif focus == "review_queue_first":
        rationale = (
            f"{best_row.get('week_key') or '--'} was the busiest review week, so build the next batch around review throughput before chasing readiness."
        )
    else:
        rationale = (
            f"{best_row.get('week_key') or '--'} is the best recent operator reference week for the current maintenance phase."
        )

    return {
        "current_focus": focus,
        "source_week_key": str(best_row.get("week_key") or "").strip() or None,
        "source_week_status": str(best_row.get("status") or "").strip() or None,
        "recommended_suggestion_type": recommended_suggestion_type,
        "recommended_batch_key": recommended_batch_key,
        "combo_status": combo_status,
        "rationale": rationale,
        "ready_now_delta_sum": int(best_row.get("ready_now_delta_sum") or 0),
        "blocked_taxonomy_delta_sum": int(best_row.get("blocked_taxonomy_delta_sum") or 0),
        "audited_match_rate_delta_avg": _raw_float(best_row.get("audited_match_rate_delta_avg")),
        "activity_count": int(best_row.get("activity_count") or 0),
        "mapping_apply_count": int(best_row.get("mapping_apply_count") or 0),
        "batch_export_count": int(best_row.get("batch_export_count") or 0),
    }


def _build_longterm_universe_audit() -> dict[str, Any]:
    report = audit_longterm_universe(
        current_universe=_load_json_file_or_default(_UNIVERSE_CACHE_PATH, {"items": []}),
        all_stocks=_load_json_file_or_default(_ALL_STOCKS_PATH, []),
        taxonomy=_load_json_file_or_default(_LONGTERM_TAXONOMY_PATH, {}),
        daily_cache_dir=_DAILY_CACHE_DIR,
    )
    report["mapping_expansion_linkage"] = _build_mapping_expansion_linkage(report)
    report["generated_at"] = datetime.now(_KST).isoformat(timespec="seconds")
    report["source_files"] = {
        "current_universe": str(_UNIVERSE_CACHE_PATH),
        "all_stocks": str(_ALL_STOCKS_PATH),
        "taxonomy": str(_LONGTERM_TAXONOMY_PATH),
        "daily_cache": str(_DAILY_CACHE_DIR),
        "issue_queue": str(_LONGTERM_ISSUE_QUEUE_PATH),
    }
    report["source_file_status"] = {
        "current_universe": _UNIVERSE_CACHE_PATH.is_file(),
        "all_stocks": _ALL_STOCKS_PATH.is_file(),
        "taxonomy": _LONGTERM_TAXONOMY_PATH.is_file(),
        "daily_cache": _DAILY_CACHE_DIR.is_dir(),
        "issue_queue": _LONGTERM_ISSUE_QUEUE_PATH.is_file(),
    }
    return report


def _longterm_evidence_from_payload(raw_items: list[dict[str, Any]] | None) -> list[ResearchEvidence]:
    def _safe_confidence(value: Any) -> float:
        try:
            return float(value or 0.0)
        except (TypeError, ValueError):
            return 0.0

    def _safe_string_list(value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            text = value.strip()
            return [text] if text else []
        if isinstance(value, (list, tuple, set)):
            return [str(item).strip() for item in value if str(item).strip()]
        return []

    def _safe_affected_codes(value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            text = value.strip()
            return [text] if text else []
        if isinstance(value, (list, tuple, set)):
            return [str(item).strip() for item in value if str(item).strip()]
        return []

    results: list[ResearchEvidence] = []
    for raw in list(raw_items or []):
        if not isinstance(raw, dict):
            continue
        results.append(
            ResearchEvidence(
                claim=str(raw.get("claim") or ""),
                source_url=str(raw.get("source_url") or ""),
                source_tier=str(raw.get("source_tier") or "other"),
                published_at=raw.get("published_at"),
                evidence_id=str(raw.get("evidence_id") or ""),
                source_name=str(raw.get("source_name") or ""),
                source_domain=str(raw.get("source_domain") or ""),
                title=str(raw.get("title") or ""),
                summary=str(raw.get("summary") or ""),
                corp_name=str(raw.get("corp_name") or ""),
                affected_sector=raw.get("affected_sector"),
                affected_industries=_safe_string_list(raw.get("affected_industries")),
                affected_sub_industries=_safe_string_list(raw.get("affected_sub_industries")),
                affected_themes=_safe_string_list(raw.get("affected_themes")),
                affected_codes=_safe_affected_codes(raw.get("affected_codes")),
                reference_codes=_safe_affected_codes(raw.get("reference_codes")),
                confidence=_safe_confidence(raw.get("confidence")),
                score_eligible=raw.get("score_eligible"),
                source_eligible=raw.get("source_eligible"),
                source_class=str(raw.get("source_class") or ""),
                theme_id=str(raw.get("theme_id") or ""),
                theme_name=str(raw.get("theme_name") or ""),
                theme_type=str(raw.get("theme_type") or "none"),
                news_topic_id=str(raw.get("news_topic_id") or ""),
                news_topic_name=str(raw.get("news_topic_name") or ""),
                matched_aliases=_safe_string_list(raw.get("matched_aliases")),
                bridge_path=_safe_string_list(raw.get("bridge_path")),
                entity_match_method=str(raw.get("entity_match_method") or ""),
                matched_company_aliases=_safe_string_list(raw.get("matched_company_aliases")),
                bridge_upgrade_template=str(raw.get("bridge_upgrade_template") or ""),
                bridge_upgrade_next_action=str(raw.get("bridge_upgrade_next_action") or ""),
                bridge_seed_target=str(raw.get("bridge_seed_target") or ""),
                bridge_seed_followup=str(raw.get("bridge_seed_followup") or ""),
                bridge_audit_scope=str(raw.get("bridge_audit_scope") or ""),
                bridge_scope_priority=str(raw.get("bridge_scope_priority") or ""),
                bridge_taxonomy_target=str(raw.get("bridge_taxonomy_target") or ""),
                bridge_code_rule=str(raw.get("bridge_code_rule") or ""),
                mapping_audit_status=str(raw.get("mapping_audit_status") or ""),
                mapping_audited_at=raw.get("mapping_audited_at"),
                mapping_tier=str(raw.get("mapping_tier") or ""),
                watch_reason=str(raw.get("watch_reason") or ""),
                research_note=str(raw.get("research_note") or ""),
            )
        )
    return results


def _longterm_evidence_from_config_file(path: Path | None = None) -> list[ResearchEvidence]:
    raw = _load_json_file_or_default(path or _LONGTERM_EVIDENCE_PATH, [])
    if isinstance(raw, dict):
        items = raw.get("evidence_items") or raw.get("items") or []
    else:
        items = raw
    return _longterm_evidence_from_payload(items if isinstance(items, list) else [])


def _resolve_longterm_evidence_items(
    service: LongTermResearchService,
    body: _LongTermRefreshBody | None = None,
) -> list[ResearchEvidence]:
    evidence_items = _longterm_evidence_from_payload(body.evidence_items if body else None)
    if not evidence_items:
        evidence_items = _longterm_evidence_from_config_file()
    if not evidence_items:
        cached = service.load_cached_board()
        if isinstance(cached, dict):
            evidence_items = _longterm_evidence_from_payload(cached.get("evidence"))
    if not evidence_items:
        evidence_items = _default_longterm_evidence_items()
    return evidence_items


def _longterm_issue_now_iso() -> str:
    return datetime.now(_KST).isoformat(timespec="seconds")


def _coerce_issue_string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        text = value.strip()
        return [text] if text else []
    if isinstance(value, (list, tuple, set)):
        return [str(item).strip() for item in value if str(item).strip()]
    return []


def _normalize_issue_queue_item(raw: dict[str, Any], *, now_iso: str | None = None) -> dict[str, Any]:
    now_iso = now_iso or _longterm_issue_now_iso()
    issue_id = str(raw.get("issue_id") or raw.get("id") or "").strip()
    if not issue_id:
        seed_parts = [
            str(raw.get("title") or raw.get("claim") or "").strip().lower(),
            str(raw.get("source_url") or "").strip().lower(),
            str(raw.get("published_at") or "").strip().lower(),
            ",".join(_coerce_issue_string_list(raw.get("affected_codes") or raw.get("candidate_codes"))).lower(),
            ",".join(_coerce_issue_string_list(raw.get("affected_themes"))).lower(),
        ]
        seed = "||".join(seed_parts)
        digest = hashlib.sha1(seed.encode("utf-8")).hexdigest()[:12]
        issue_id = f"issue-{digest}"
    classification = raw.get("classification") if isinstance(raw.get("classification"), dict) else {}
    normalized = {
        "issue_id": issue_id,
        "title": str(raw.get("title") or raw.get("claim") or "").strip(),
        "claim": str(raw.get("claim") or raw.get("title") or "").strip(),
        "summary": str(raw.get("summary") or raw.get("research_note") or "").strip(),
        "corp_name": str(raw.get("corp_name") or "").strip(),
        "source_name": str(raw.get("source_name") or "").strip(),
        "source_url": str(raw.get("source_url") or "").strip(),
        "source_tier": str(raw.get("source_tier") or "other").strip(),
        "collector_mode": str(raw.get("collector_mode") or "").strip(),
        "collected_at": raw.get("collected_at"),
        "published_at": raw.get("published_at"),
        "affected_sector": str(raw.get("affected_sector") or "").strip(),
        "affected_industries": _coerce_issue_string_list(raw.get("affected_industries")),
        "affected_sub_industries": _coerce_issue_string_list(raw.get("affected_sub_industries")),
        "affected_themes": _coerce_issue_string_list(raw.get("affected_themes")),
        "affected_codes": _coerce_issue_string_list(raw.get("affected_codes") or raw.get("candidate_codes")),
        "reference_codes": _coerce_issue_string_list(raw.get("reference_codes")),
        "news_topic_id": str(raw.get("news_topic_id") or "").strip(),
        "news_topic_name": str(raw.get("news_topic_name") or "").strip(),
        "matched_aliases": _coerce_issue_string_list(raw.get("matched_aliases")),
        "bridge_path": _coerce_issue_string_list(raw.get("bridge_path")),
        "entity_match_method": str(raw.get("entity_match_method") or "").strip(),
        "matched_company_aliases": _coerce_issue_string_list(raw.get("matched_company_aliases")),
        "bridge_upgrade_template": str(raw.get("bridge_upgrade_template") or "").strip(),
        "bridge_upgrade_next_action": str(raw.get("bridge_upgrade_next_action") or "").strip(),
        "bridge_seed_target": str(raw.get("bridge_seed_target") or "").strip(),
        "bridge_seed_followup": str(raw.get("bridge_seed_followup") or "").strip(),
        "bridge_audit_scope": str(raw.get("bridge_audit_scope") or "").strip(),
        "bridge_scope_priority": str(raw.get("bridge_scope_priority") or "").strip(),
        "bridge_taxonomy_target": str(raw.get("bridge_taxonomy_target") or "").strip(),
        "bridge_code_rule": str(raw.get("bridge_code_rule") or "").strip(),
        "mapping_audit_status": str(raw.get("mapping_audit_status") or "").strip(),
        "mapping_audited_at": raw.get("mapping_audited_at"),
        "status": str(raw.get("status") or "queued").strip() or "queued",
        "review_status": str(raw.get("review_status") or classification.get("review_status") or "pending").strip() or "pending",
        "classification": classification,
        "seen": bool(raw.get("seen")),
        "hidden": bool(raw.get("hidden")),
        "created_at": str(raw.get("created_at") or now_iso),
        "updated_at": now_iso,
        "classified_at": raw.get("classified_at"),
        "promoted_at": raw.get("promoted_at"),
    }
    return _apply_issue_mapping_defaults(_apply_issue_official_seed_defaults(normalized))


def _repair_issue_queue_item(raw: dict[str, Any]) -> dict[str, Any]:
    base_updated_at = str(raw.get("updated_at") or raw.get("created_at") or _longterm_issue_now_iso())
    repaired = _normalize_issue_queue_item(raw, now_iso=base_updated_at)
    classification = raw.get("classification") if isinstance(raw.get("classification"), dict) else {}
    if classification:
        repaired = _project_issue_classification_to_raw(repaired, classification)
        merged_classification = dict(classification)
        for field in (
            "source_class",
            "news_topic_id",
            "news_topic_name",
            "entity_match_method",
            "bridge_upgrade_template",
            "bridge_upgrade_next_action",
            "bridge_seed_target",
            "bridge_seed_followup",
            "bridge_audit_scope",
            "bridge_scope_priority",
            "bridge_taxonomy_target",
            "bridge_code_rule",
            "affected_sector",
        ):
            value = str(merged_classification.get(field) or "").strip()
            if value:
                continue
            repaired_value = str(repaired.get(field) or "").strip()
            if repaired_value:
                merged_classification[field] = repaired_value
        for field in (
            "bridge_path",
            "matched_aliases",
            "matched_company_aliases",
            "affected_industries",
            "affected_sub_industries",
            "affected_themes",
            "affected_codes",
            "reference_codes",
        ):
            values = _coerce_issue_string_list(merged_classification.get(field))
            if values:
                continue
            repaired_values = _coerce_issue_string_list(repaired.get(field))
            if repaired_values:
                merged_classification[field] = repaired_values
        repaired["classification"] = merged_classification
    repaired["created_at"] = str(raw.get("created_at") or repaired.get("created_at") or base_updated_at)
    repaired["updated_at"] = str(raw.get("updated_at") or repaired.get("updated_at") or base_updated_at)
    repaired["classified_at"] = raw.get("classified_at") if "classified_at" in raw else repaired.get("classified_at")
    repaired["promoted_at"] = raw.get("promoted_at") if "promoted_at" in raw else repaired.get("promoted_at")
    return repaired


def _repair_issue_queue_payload(queue_payload: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    items = [item for item in queue_payload.get("items", []) if isinstance(item, dict)]
    repaired_items = [_repair_issue_queue_item(item) for item in items]
    repaired_payload = _issue_queue_payload_with_items(queue_payload, repaired_items)
    return repaired_payload, repaired_items != items


def _build_saved_raw_queue_repair_status(
    raw_queue_payload: dict[str, Any],
    repaired_queue_payload: dict[str, Any],
    *,
    persist_repairs: bool,
    persist_error: OSError | None = None,
) -> dict[str, Any]:
    raw_items = [item for item in raw_queue_payload.get("items", []) if isinstance(item, dict)]
    repaired_items = [item for item in repaired_queue_payload.get("items", []) if isinstance(item, dict)]
    metrics = {
        "official_row_count": 0,
        "repair_needed_count": 0,
        "runtime_repaired_count": 0,
        "missing_topic_count": 0,
        "missing_source_class_count": 0,
        "missing_scope_count": 0,
        "missing_taxonomy_target_count": 0,
        "codes_missing_mapping_count": 0,
        "fast_path_review_required_count": 0,
    }
    for raw_item, repaired_item in zip(raw_items, repaired_items):
        source_name = str(raw_item.get("source_name") or "").strip().lower()
        source_url = str(raw_item.get("source_url") or "").strip().lower()
        if not (
            _is_kind_source(source_name=source_name, source_url=source_url)
            or _is_opendart_source(source_name=source_name, source_url=source_url)
        ):
            continue
        metrics["official_row_count"] += 1
        needs_repair = False
        if not str(raw_item.get("news_topic_id") or "").strip():
            metrics["missing_topic_count"] += 1
            needs_repair = True
        if not str(raw_item.get("source_class") or "").strip():
            metrics["missing_source_class_count"] += 1
            needs_repair = True
        if not str(raw_item.get("bridge_audit_scope") or "").strip() or not str(raw_item.get("bridge_scope_priority") or "").strip():
            metrics["missing_scope_count"] += 1
            needs_repair = True
        if not str(raw_item.get("bridge_taxonomy_target") or "").strip():
            metrics["missing_taxonomy_target_count"] += 1
            needs_repair = True
        if (raw_item.get("affected_codes") or []) and not str(raw_item.get("mapping_method") or "").strip():
            metrics["codes_missing_mapping_count"] += 1
            needs_repair = True
        if str(raw_item.get("mapping_method") or "").strip() in {"exact_code", "alias_match"} and raw_item.get("review_required") not in {False, None}:
            metrics["fast_path_review_required_count"] += 1
            needs_repair = True
        if raw_item != repaired_item:
            metrics["runtime_repaired_count"] += 1
            needs_repair = True
        if needs_repair:
            metrics["repair_needed_count"] += 1

    if metrics["repair_needed_count"] <= 0:
        status = "clean"
        label = "Saved raw queue already aligned"
        reason = "Saved raw issuer-clear official rows already carry official topic and mapping defaults."
        next_step = "No saved-queue repair is pending."
    elif persist_error is not None:
        status = "pending_file_lock" if isinstance(persist_error, PermissionError) else "persist_failed"
        label = "Saved raw queue repair pending"
        reason = (
            "Runtime issuer-clear official rows are repaired in memory, but the saved raw queue file could not be updated."
        )
        next_step = "Retry raw queue persistence during a safe maintenance window after the current file lock clears."
    elif persist_repairs:
        status = "persisted"
        label = "Saved raw queue repaired"
        reason = "Saved raw issuer-clear official rows were backfilled with official topic and mapping defaults."
        next_step = "Use the repaired raw queue as the new official baseline."
    else:
        status = "runtime_only"
        label = "Saved raw queue repair visible only at runtime"
        reason = "Runtime issuer-clear official rows are repaired in memory, but persistence was not attempted."
        next_step = "Persist the repaired raw queue when the current runtime can safely write the queue file."

    return {
        "status": status,
        "label": label,
        "reason": reason,
        "next_step": next_step,
        "persist_blocker": "file_lock" if isinstance(persist_error, PermissionError) else (type(persist_error).__name__ if persist_error else None),
        **metrics,
    }


def _load_longterm_issue_queue_payload(
    store: LongTermIssueQueueStore,
    *,
    persist_repairs: bool = False,
) -> dict[str, Any]:
    queue_payload = store.load()
    repaired_payload, changed = _repair_issue_queue_payload(queue_payload)
    persist_error: OSError | None = None
    if changed and persist_repairs and isinstance(store, LongTermIssueQueueStore):
        try:
            store.save(repaired_payload)
        except OSError as exc:
            persist_error = exc
    payload = dict(repaired_payload)
    payload["saved_raw_queue_repair_status"] = _build_saved_raw_queue_repair_status(
        queue_payload,
        repaired_payload,
        persist_repairs=persist_repairs,
        persist_error=persist_error,
    )
    return payload


def _upsert_issue_queue_items(
    queue_payload: dict[str, Any],
    incoming_items: list[dict[str, Any]],
) -> dict[str, Any]:
    now_iso = _longterm_issue_now_iso()
    existing = {
        str(item.get("issue_id") or "").strip(): item
        for item in queue_payload.get("items", [])
        if isinstance(item, dict) and str(item.get("issue_id") or "").strip()
    }
    for raw in incoming_items:
        if not isinstance(raw, dict):
            continue
        normalized = _normalize_issue_queue_item(raw, now_iso=now_iso)
        issue_id = normalized["issue_id"]
        previous = existing.get(issue_id, {})
        normalized["created_at"] = str(previous.get("created_at") or normalized.get("created_at") or now_iso)
        if "seen" not in raw:
            normalized["seen"] = bool(previous.get("seen"))
        if "hidden" not in raw:
            normalized["hidden"] = bool(previous.get("hidden"))
        if "mapping_audit_status" not in raw:
            normalized["mapping_audit_status"] = str(previous.get("mapping_audit_status") or normalized.get("mapping_audit_status") or "").strip()
        if "mapping_audited_at" not in raw:
            normalized["mapping_audited_at"] = previous.get("mapping_audited_at")
        if "collector_mode" not in raw:
            normalized["collector_mode"] = str(previous.get("collector_mode") or normalized.get("collector_mode") or "").strip()
        if "collected_at" not in raw:
            normalized["collected_at"] = previous.get("collected_at") or normalized.get("collected_at")
        if previous.get("classification") and not normalized.get("classification"):
            normalized["classification"] = previous.get("classification")
            normalized["review_status"] = str(previous.get("review_status") or normalized.get("review_status") or "pending")
            normalized["classified_at"] = previous.get("classified_at")
            normalized["promoted_at"] = previous.get("promoted_at")
        existing[issue_id] = normalized
    return _issue_queue_payload_with_items(
        queue_payload,
        sorted(existing.values(), key=lambda item: str(item.get("updated_at") or ""), reverse=True),
    )


def _issue_queue_payload_with_items(queue_payload: dict[str, Any], items: list[dict[str, Any]]) -> dict[str, Any]:
    payload = {
        key: value
        for key, value in queue_payload.items()
        if key not in {"items", "schema_version"}
    }
    payload["schema_version"] = int(queue_payload.get("schema_version") or 1)
    payload["items"] = items
    return payload


def _project_issue_classification_to_raw(item: dict[str, Any], classification: dict[str, Any]) -> dict[str, Any]:
    copied = dict(item)
    if not isinstance(classification, dict):
        return _apply_issue_mapping_defaults(_apply_issue_official_seed_defaults(copied))

    string_fields = (
        "source_class",
        "news_topic_id",
        "news_topic_name",
        "entity_match_method",
        "bridge_upgrade_template",
        "bridge_upgrade_next_action",
        "bridge_seed_target",
        "bridge_seed_followup",
        "bridge_audit_scope",
        "bridge_scope_priority",
        "bridge_taxonomy_target",
        "bridge_code_rule",
        "affected_sector",
    )
    list_fields = (
        "bridge_path",
        "matched_aliases",
        "matched_company_aliases",
        "affected_industries",
        "affected_sub_industries",
        "affected_themes",
        "affected_codes",
        "reference_codes",
    )

    for field in string_fields:
        value = str(classification.get(field) or "").strip()
        if value:
            copied[field] = value

    for field in list_fields:
        values = _coerce_issue_string_list(classification.get(field))
        if values:
            copied[field] = values

    copied.pop("mapping_method", None)
    copied.pop("mapping_confidence", None)
    copied.pop("review_required", None)

    return _apply_issue_mapping_defaults(_apply_issue_official_seed_defaults(copied))


def _issue_mapping_method(raw: dict[str, Any]) -> str:
    classification = raw.get("classification") if isinstance(raw.get("classification"), dict) else {}
    affected_codes = _coerce_issue_string_list(classification.get("affected_codes") or raw.get("affected_codes"))
    entity_match_method = str(classification.get("entity_match_method") or raw.get("entity_match_method") or "").strip()
    affected_sub_industries = _coerce_issue_string_list(
        classification.get("affected_sub_industries") or raw.get("affected_sub_industries")
    )
    affected_industries = _coerce_issue_string_list(classification.get("affected_industries") or raw.get("affected_industries"))
    theme_id = str(classification.get("theme_id") or "").strip()
    affected_sector = str(classification.get("affected_sector") or raw.get("affected_sector") or "").strip()
    if affected_codes:
        if entity_match_method == "name_alias":
            return "alias_match"
        return "exact_code"
    if affected_sub_industries:
        return "sub_industry_bridge"
    if affected_industries:
        return "industry_bridge"
    if theme_id:
        return "theme_bridge"
    if affected_sector:
        return "sector_bridge"
    return "weak_signal"


def _issue_mapping_confidence(raw: dict[str, Any], mapping_method: str) -> float | None:
    classification = raw.get("classification") if isinstance(raw.get("classification"), dict) else {}
    raw_confidence = classification.get("confidence")
    try:
        if raw_confidence is not None:
            value = float(raw_confidence)
            if value > 1.0:
                value = value / 100.0
            return round(max(0.0, min(1.0, value)), 3)
    except (TypeError, ValueError):
        pass
    defaults = {
        "exact_code": 0.92,
        "alias_match": 0.84,
        "sub_industry_bridge": 0.72,
        "industry_bridge": 0.58,
        "theme_bridge": 0.44,
        "sector_bridge": 0.32,
        "weak_signal": 0.18,
    }
    return defaults.get(mapping_method)


def _issue_review_required(raw: dict[str, Any], mapping_method: str, mapping_confidence: float | None) -> bool:
    review_status = str(raw.get("review_status") or "pending").strip() or "pending"
    mapping_audit_status = str(raw.get("mapping_audit_status") or "").strip()
    classification = raw.get("classification") if isinstance(raw.get("classification"), dict) else {}
    entity_match_method = str(classification.get("entity_match_method") or raw.get("entity_match_method") or "").strip()
    matched_company_aliases = _coerce_issue_string_list(
        classification.get("matched_company_aliases") or raw.get("matched_company_aliases")
    )
    official_scope = _issue_official_scope_contract(raw)
    if mapping_audit_status == "confirmed_match":
        return False
    if mapping_audit_status in {"rejected_match", "needs_taxonomy_update"}:
        return True
    if (
        str(official_scope.get("bridge_audit_scope") or "") == "issuer-clear official update"
        and mapping_method == "exact_code"
        and entity_match_method == "explicit_code"
    ):
        return False
    if (
        str(official_scope.get("bridge_audit_scope") or "") == "issuer-clear official update"
        and mapping_method == "alias_match"
        and entity_match_method == "name_alias"
        and bool(matched_company_aliases)
    ):
        return False
    if review_status in {"pending", "queued", "ai_draft"}:
        return True
    if mapping_method == "weak_signal":
        return True
    return bool(mapping_confidence is not None and mapping_confidence < 0.70)


def _issue_response_item(raw: dict[str, Any]) -> dict[str, Any]:
    classification = raw.get("classification") if isinstance(raw.get("classification"), dict) else {}
    official_seed = _issue_official_bridge_seed_contract(raw)
    official_scope_contract = _issue_official_scope_contract(raw)
    affected_codes = _coerce_issue_string_list(classification.get("affected_codes") or raw.get("affected_codes"))
    affected_industries = _coerce_issue_string_list(
        classification.get("affected_industries") or raw.get("affected_industries") or official_seed.get("affected_industries")
    )
    affected_sub_industries = _coerce_issue_string_list(
        classification.get("affected_sub_industries") or raw.get("affected_sub_industries") or official_seed.get("affected_sub_industries")
    )
    affected_themes = _coerce_issue_string_list(classification.get("affected_themes") or raw.get("affected_themes"))
    mapping_method = _issue_mapping_method(raw)
    mapping_confidence = _issue_mapping_confidence(raw, mapping_method)
    review_required = _issue_review_required(raw, mapping_method, mapping_confidence)
    theme_id = str(classification.get("theme_id") or "").strip() or None
    theme_name = str(classification.get("theme_name") or "").strip() or None
    news_topic_id = str(
        classification.get("news_topic_id") or raw.get("news_topic_id") or official_seed.get("news_topic_id") or ""
    ).strip() or None
    news_topic_name = str(
        classification.get("news_topic_name") or raw.get("news_topic_name") or official_seed.get("news_topic_name") or ""
    ).strip() or None
    entity_match_method = str(classification.get("entity_match_method") or raw.get("entity_match_method") or "").strip()
    if not entity_match_method:
        matched_company_aliases = _coerce_issue_string_list(
            classification.get("matched_company_aliases") or raw.get("matched_company_aliases")
        )
        if mapping_method == "exact_code" and affected_codes:
            entity_match_method = "explicit_code"
        elif mapping_method == "alias_match" and matched_company_aliases:
            entity_match_method = "name_alias"
        elif str(official_scope_contract.get("bridge_audit_scope") or "").strip() == "generic official directory context":
            entity_match_method = "source_directory"
    entity_match_method = entity_match_method or None
    classifier_mode = str(classification.get("classifier_mode") or raw.get("classifier_mode") or "").strip() or None
    classification_rationale = str(classification.get("rationale") or raw.get("classification_rationale") or "").strip() or None
    affected_sector = str(classification.get("affected_sector") or raw.get("affected_sector") or official_seed.get("affected_sector") or "").strip() or None
    return {
        **raw,
        "item_id": str(raw.get("issue_id") or "").strip(),
        "item_kind": "issue",
        "code": affected_codes[0] if affected_codes else None,
        "corp_name": str(raw.get("corp_name") or "").strip() or None,
        "theme_id": theme_id,
        "theme_name": theme_name,
        "collector_mode": str(raw.get("collector_mode") or "").strip() or None,
        "collected_at": raw.get("collected_at"),
        "classified_at": raw.get("classified_at"),
        "classifier_mode": classifier_mode,
        "classification_rationale": classification_rationale,
        "news_topic_id": news_topic_id,
        "news_topic_name": news_topic_name,
        "source_class": str(classification.get("source_class") or official_seed.get("source_class") or "").strip() or None,
        "mapping_tier": str(classification.get("mapping_tier") or "").strip() or None,
        "mapping_method": mapping_method,
        "mapping_confidence": mapping_confidence,
        "review_required": review_required,
        "matched_aliases": _coerce_issue_string_list(classification.get("matched_aliases") or raw.get("matched_aliases")),
        "bridge_path": _coerce_issue_string_list(classification.get("bridge_path") or raw.get("bridge_path") or official_seed.get("bridge_path")),
        "entity_match_method": entity_match_method,
        "matched_company_aliases": _coerce_issue_string_list(classification.get("matched_company_aliases") or raw.get("matched_company_aliases")),
        "bridge_audit_scope": official_scope_contract.get("bridge_audit_scope"),
        "bridge_scope_priority": official_scope_contract.get("bridge_scope_priority"),
        "mapping_audit_status": str(raw.get("mapping_audit_status") or "").strip() or None,
        "mapping_audited_at": raw.get("mapping_audited_at"),
        "seen": bool(raw.get("seen")),
        "hidden": bool(raw.get("hidden")),
        "affected_sector": affected_sector,
        "affected_industries": affected_industries,
        "affected_sub_industries": affected_sub_industries,
        "affected_themes": affected_themes,
        "affected_codes": affected_codes,
        "reference_codes": _coerce_issue_string_list(classification.get("reference_codes") or raw.get("reference_codes")),
    }


_GENERIC_OFFICIAL_DIRECTORY_HINTS = (
    "Check single-company official filings first",
    "Check single-company exchange notices next",
    "Check official directory or issuer pages before mapping",
)


def _is_kind_source(*, source_name: str, source_url: str) -> bool:
    return source_name in {"kind", "kind.krx.co.kr"} or "kind.krx" in source_name or "kind.krx" in source_url


def _is_opendart_source(*, source_name: str, source_url: str) -> bool:
    return (
        source_name in {"opendart", "opendart.fss.or.kr", "dart.fss.or.kr"}
        or "opendart" in source_name
        or "dart.fss.or.kr" in source_name
        or "dart.fss.or.kr" in source_url
        or "opendart.fss.or.kr" in source_url
    )


def _is_krx_market_source(*, source_name: str, source_url: str) -> bool:
    return source_name in {"krx", "data.krx.co.kr"} or "data.krx.co.kr" in source_name or "data.krx.co.kr" in source_url


def _official_topic_seed_contract(
    *,
    news_topic_id: str,
    audit_scope: str,
    scope_priority: str,
) -> dict[str, Any]:
    if news_topic_id == "market_breadth_official":
        return {
            "source_class": "sector_news",
            "news_topic_id": "market_breadth_official",
            "news_topic_name": "Market breadth / trading value",
            "bridge_path": ["source:exchange", "topic:market_breadth_official", "industry:Exchange", "sub:Market breadth", "chain:Trading value"],
            "bridge_upgrade_template": "exchange bridge",
            "bridge_upgrade_next_action": "news-topic alias first",
            "bridge_seed_target": "seed market-breadth topic + exchange taxonomy",
            "bridge_seed_followup": "attach code only after company-level follow-on evidence",
            "bridge_audit_scope": audit_scope or "market-wide official context",
            "bridge_scope_priority": scope_priority or "outside initial 90% target",
            "bridge_taxonomy_target": "exchange > market breadth",
            "bridge_code_rule": "wait for issuer-linked follow-on evidence before attaching a stock code",
            "affected_sector": "exchange",
            "affected_industries": ["Exchange"],
            "affected_sub_industries": ["Market breadth"],
        }
    if news_topic_id == "issuer_notice_official":
        return {
            "source_class": "issuer_event",
            "news_topic_id": "issuer_notice_official",
            "news_topic_name": "Issuer notice / exchange disclosure",
            "bridge_path": ["source:exchange", "topic:issuer_notice_official", "industry:Disclosure", "sub:Issuer notice", "chain:Single-company exchange notice"],
            "bridge_upgrade_template": "exchange bridge",
            "bridge_upgrade_next_action": "news-topic alias first" if audit_scope == "issuer-clear official update" else "collect issuer-clear row first",
            "bridge_seed_target": "seed issuer-notice topic + disclosure taxonomy",
            "bridge_seed_followup": "attach issuer code from the single-company exchange notice",
            "bridge_audit_scope": audit_scope or "generic official directory context",
            "bridge_scope_priority": scope_priority or "outside initial 90% target",
            "bridge_taxonomy_target": "disclosure > issuer notice",
            "bridge_code_rule": (
                "single-company exchange notice should attach the issuer code"
                if audit_scope == "issuer-clear official update"
                else "wait for an issuer-clear exchange notice before attaching a stock code"
            ),
            "affected_sector": "disclosure",
            "affected_industries": ["Disclosure"],
            "affected_sub_industries": ["Issuer notice"],
        }
    if news_topic_id == "issuer_filing_official":
        return {
            "source_class": "issuer_event",
            "news_topic_id": "issuer_filing_official",
            "news_topic_name": "Issuer filing / disclosure",
            "bridge_path": ["source:disclosure", "topic:issuer_filing_official", "industry:Disclosure", "sub:Filing", "chain:Issuer filing document"],
            "bridge_upgrade_template": "disclosure bridge",
            "bridge_upgrade_next_action": "news-topic alias first" if audit_scope == "issuer-clear official update" else "collect issuer-clear row first",
            "bridge_seed_target": "seed filing topic + disclosure taxonomy",
            "bridge_seed_followup": "attach issuer code from the filing company",
            "bridge_audit_scope": audit_scope or "generic official directory context",
            "bridge_scope_priority": scope_priority or "outside initial 90% target",
            "bridge_taxonomy_target": "disclosure > filing",
            "bridge_code_rule": (
                "filing company should attach the issuer code"
                if audit_scope == "issuer-clear official update"
                else "wait for an issuer-clear filing before attaching a stock code"
            ),
            "affected_sector": "disclosure",
            "affected_industries": ["Disclosure"],
            "affected_sub_industries": ["Filing"],
        }
    return {}


def _issue_official_scope_contract(raw: dict[str, Any]) -> dict[str, str | None]:
    classification = raw.get("classification") if isinstance(raw.get("classification"), dict) else {}
    source_name = str(raw.get("source_name") or "").strip().lower()
    source_url = str(raw.get("source_url") or "").strip().lower()
    title = str(raw.get("title") or raw.get("claim") or "").strip()
    news_topic_id = str(classification.get("news_topic_id") or raw.get("news_topic_id") or "").strip()

    is_kind = _is_kind_source(source_name=source_name, source_url=source_url)
    is_dart = _is_opendart_source(source_name=source_name, source_url=source_url)
    is_krx_market = _is_krx_market_source(source_name=source_name, source_url=source_url)
    is_generic_directory = (is_kind or is_dart) and (
        source_url.rstrip("/") in {"https://kind.krx.co.kr", "https://opendart.fss.or.kr/intro/main.do"}
        or any(hint in title for hint in _GENERIC_OFFICIAL_DIRECTORY_HINTS)
    )

    if is_generic_directory:
        return {
            "bridge_audit_scope": "generic official directory context",
            "bridge_scope_priority": "outside initial 90% target",
        }
    if news_topic_id in {"issuer_notice_official", "issuer_filing_official"}:
        return {
            "bridge_audit_scope": "issuer-clear official update",
            "bridge_scope_priority": "inside initial 90% target",
        }
    if news_topic_id == "market_breadth_official":
        return {
            "bridge_audit_scope": "market-wide official context",
            "bridge_scope_priority": "outside initial 90% target",
        }
    if is_krx_market:
        return {
            "bridge_audit_scope": "market-wide official context",
            "bridge_scope_priority": "outside initial 90% target",
        }
    if is_kind or is_dart:
        return {
            "bridge_audit_scope": "issuer-clear official update",
            "bridge_scope_priority": "inside initial 90% target",
        }
    return {
        "bridge_audit_scope": None,
        "bridge_scope_priority": None,
    }


def _issue_official_bridge_seed_contract(raw: dict[str, Any]) -> dict[str, Any]:
    source_name = str(raw.get("source_name") or "").strip().lower()
    source_url = str(raw.get("source_url") or "").strip().lower()
    classification = raw.get("classification") if isinstance(raw.get("classification"), dict) else {}
    news_topic_id = str(classification.get("news_topic_id") or raw.get("news_topic_id") or "").strip()
    scope_contract = _issue_official_scope_contract(raw)
    audit_scope = str(scope_contract.get("bridge_audit_scope") or "").strip()
    scope_priority = str(scope_contract.get("bridge_scope_priority") or "").strip()
    explicit_topic_seed = _official_topic_seed_contract(
        news_topic_id=news_topic_id,
        audit_scope=audit_scope,
        scope_priority=scope_priority,
    )
    if explicit_topic_seed:
        return explicit_topic_seed
    if _is_krx_market_source(source_name=source_name, source_url=source_url):
        return _official_topic_seed_contract(
            news_topic_id="market_breadth_official",
            audit_scope=audit_scope,
            scope_priority=scope_priority,
        )
    if _is_kind_source(source_name=source_name, source_url=source_url):
        return _official_topic_seed_contract(
            news_topic_id="issuer_notice_official",
            audit_scope=audit_scope,
            scope_priority=scope_priority,
        )
    if _is_opendart_source(source_name=source_name, source_url=source_url):
        return _official_topic_seed_contract(
            news_topic_id="issuer_filing_official",
            audit_scope=audit_scope,
            scope_priority=scope_priority,
        )
    return {}


def _apply_issue_official_seed_defaults(raw: dict[str, Any]) -> dict[str, Any]:
    copied = dict(raw)
    official_seed = _issue_official_bridge_seed_contract(copied)
    if not official_seed:
        return copied

    for field in (
        "source_class",
        "news_topic_id",
        "news_topic_name",
        "bridge_upgrade_template",
        "bridge_upgrade_next_action",
        "bridge_seed_target",
        "bridge_seed_followup",
        "bridge_audit_scope",
        "bridge_scope_priority",
        "bridge_taxonomy_target",
        "bridge_code_rule",
        "affected_sector",
    ):
        value = str(copied.get(field) or "").strip()
        if value:
            continue
        seeded = str(official_seed.get(field) or "").strip()
        if seeded:
            copied[field] = seeded

    for field in ("bridge_path", "affected_industries", "affected_sub_industries"):
        values = _coerce_issue_string_list(copied.get(field))
        if values:
            continue
        seeded_values = _coerce_issue_string_list(official_seed.get(field))
        if seeded_values:
            copied[field] = seeded_values

    return copied


def _apply_issue_mapping_defaults(raw: dict[str, Any]) -> dict[str, Any]:
    copied = dict(raw)
    classification = copied.get("classification") if isinstance(copied.get("classification"), dict) else {}
    mapping_method = str(copied.get("mapping_method") or "").strip() or _issue_mapping_method(copied)
    copied["mapping_method"] = mapping_method
    if not str(copied.get("entity_match_method") or "").strip():
        affected_codes = _coerce_issue_string_list(classification.get("affected_codes") or copied.get("affected_codes"))
        matched_company_aliases = _coerce_issue_string_list(
            classification.get("matched_company_aliases") or copied.get("matched_company_aliases")
        )
        if mapping_method == "exact_code" and affected_codes:
            copied["entity_match_method"] = "explicit_code"
        elif mapping_method == "alias_match" and matched_company_aliases:
            copied["entity_match_method"] = "name_alias"
    if not str(copied.get("entity_match_method") or "").strip():
        official_scope = _issue_official_scope_contract(copied)
        if str(official_scope.get("bridge_audit_scope") or "").strip() == "generic official directory context":
            copied["entity_match_method"] = "source_directory"
    if copied.get("mapping_confidence") is None:
        copied["mapping_confidence"] = _issue_mapping_confidence(copied, mapping_method)
    if "review_required" not in copied or copied.get("review_required") is None:
        copied["review_required"] = _issue_review_required(copied, mapping_method, copied.get("mapping_confidence"))
    return copied


def _issue_queue_item_to_evidence_payload(item: dict[str, Any]) -> dict[str, Any] | None:
    classification = item.get("classification") if isinstance(item.get("classification"), dict) else {}
    if not classification:
        return None
    official_seed = _issue_official_bridge_seed_contract(item)
    claim = str(item.get("claim") or item.get("title") or "").strip()
    raw_title = str(item.get("title") or item.get("claim") or "").strip()
    evidence_title = claim if official_seed and claim and claim != raw_title else raw_title
    return {
        "evidence_id": str(item.get("issue_id") or ""),
        "claim": claim,
        "title": evidence_title,
        "summary": str(classification.get("research_note") or item.get("summary") or item.get("claim") or "").strip(),
        "corp_name": str(item.get("corp_name") or "").strip() or None,
        "source_name": str(item.get("source_name") or "").strip(),
        "source_url": str(item.get("source_url") or "").strip(),
        "source_tier": str(item.get("source_tier") or "other").strip(),
        "published_at": item.get("published_at"),
        "affected_sector": classification.get("affected_sector") or item.get("affected_sector") or official_seed.get("affected_sector"),
        "affected_industries": classification.get("affected_industries") or item.get("affected_industries") or official_seed.get("affected_industries") or [],
        "affected_sub_industries": classification.get("affected_sub_industries") or item.get("affected_sub_industries") or official_seed.get("affected_sub_industries") or [],
        "affected_themes": classification.get("affected_themes") or item.get("affected_themes") or [],
        "affected_codes": classification.get("affected_codes") or item.get("affected_codes") or [],
        "reference_codes": classification.get("reference_codes") or item.get("reference_codes") or [],
        "confidence": classification.get("confidence") or 0.0,
        "source_class": classification.get("source_class") or official_seed.get("source_class") or "",
        "theme_id": classification.get("theme_id") or "",
        "theme_name": classification.get("theme_name") or "",
        "theme_type": classification.get("theme_type") or "none",
        "news_topic_id": classification.get("news_topic_id") or item.get("news_topic_id") or official_seed.get("news_topic_id") or "",
        "news_topic_name": classification.get("news_topic_name") or item.get("news_topic_name") or official_seed.get("news_topic_name") or "",
        "matched_aliases": classification.get("matched_aliases") or item.get("matched_aliases") or [],
        "bridge_path": classification.get("bridge_path") or item.get("bridge_path") or official_seed.get("bridge_path") or [],
        "entity_match_method": classification.get("entity_match_method") or item.get("entity_match_method") or "",
        "matched_company_aliases": classification.get("matched_company_aliases") or item.get("matched_company_aliases") or [],
        "bridge_upgrade_template": classification.get("bridge_upgrade_template") or item.get("bridge_upgrade_template") or official_seed.get("bridge_upgrade_template") or "",
        "bridge_upgrade_next_action": classification.get("bridge_upgrade_next_action") or item.get("bridge_upgrade_next_action") or official_seed.get("bridge_upgrade_next_action") or "",
        "bridge_seed_target": classification.get("bridge_seed_target") or item.get("bridge_seed_target") or official_seed.get("bridge_seed_target") or "",
        "bridge_seed_followup": classification.get("bridge_seed_followup") or item.get("bridge_seed_followup") or official_seed.get("bridge_seed_followup") or "",
        "bridge_audit_scope": item.get("bridge_audit_scope") or official_seed.get("bridge_audit_scope") or "",
        "bridge_scope_priority": item.get("bridge_scope_priority") or official_seed.get("bridge_scope_priority") or "",
        "bridge_taxonomy_target": classification.get("bridge_taxonomy_target") or item.get("bridge_taxonomy_target") or official_seed.get("bridge_taxonomy_target") or "",
        "bridge_code_rule": classification.get("bridge_code_rule") or item.get("bridge_code_rule") or official_seed.get("bridge_code_rule") or "",
        "mapping_audit_status": item.get("mapping_audit_status") or "",
        "mapping_audited_at": item.get("mapping_audited_at"),
        "mapping_tier": classification.get("mapping_tier") or "",
        "watch_reason": classification.get("watch_reason") or "",
        "research_note": classification.get("research_note") or item.get("summary") or "",
    }


def _build_issue_mapping_audit(items: list[dict[str, Any]]) -> dict[str, Any]:
    reviewed_statuses = {"confirmed_match", "rejected_match", "needs_taxonomy_update"}
    reviewed = [item for item in items if str(item.get("mapping_audit_status") or "") in reviewed_statuses]
    confirmed = [item for item in reviewed if str(item.get("mapping_audit_status") or "") == "confirmed_match"]
    rejected = [item for item in reviewed if str(item.get("mapping_audit_status") or "") == "rejected_match"]
    taxonomy_updates = [item for item in reviewed if str(item.get("mapping_audit_status") or "") == "needs_taxonomy_update"]
    issuer_clear_items = [item for item in items if str(item.get("bridge_audit_scope") or "") == "issuer-clear official update"]
    issuer_clear_exact_code = [item for item in issuer_clear_items if str(item.get("mapping_method") or "") == "exact_code"]
    issuer_clear_alias_match = [item for item in issuer_clear_items if str(item.get("mapping_method") or "") == "alias_match"]
    issuer_clear_fast_path_pending_exact = [
        item
        for item in issuer_clear_exact_code
        if not bool(item.get("review_required")) and str(item.get("mapping_audit_status") or "").strip() not in reviewed_statuses
    ]
    issuer_clear_fast_path_pending_alias = [
        item
        for item in issuer_clear_alias_match
        if not bool(item.get("review_required")) and str(item.get("mapping_audit_status") or "").strip() not in reviewed_statuses
    ]
    issuer_clear_fast_path_confirmed_exact = [
        item
        for item in issuer_clear_exact_code
        if not bool(item.get("review_required")) and str(item.get("mapping_audit_status") or "").strip() == "confirmed_match"
    ]
    issuer_clear_fast_path_confirmed_alias = [
        item
        for item in issuer_clear_alias_match
        if not bool(item.get("review_required")) and str(item.get("mapping_audit_status") or "").strip() == "confirmed_match"
    ]
    issuer_clear_still_review = [
        item
        for item in issuer_clear_items
        if bool(item.get("review_required")) and str(item.get("mapping_method") or "") not in {"exact_code", "alias_match"}
    ]
    generic_official = [item for item in items if str(item.get("bridge_audit_scope") or "") == "generic official directory context"]
    issuer_clear_topic_breakdown = _issuer_clear_topic_breakdown_from_items(issuer_clear_items)
    issuer_clear_fast_path_pending_topic_breakdown = _issuer_clear_fast_path_pending_topic_breakdown_from_items(items)
    issuer_clear_fast_path_confirmed_topic_breakdown = _issuer_clear_fast_path_confirmed_topic_breakdown_from_items(items)
    method_breakdown: list[dict[str, Any]] = []
    pipeline_breakdown: list[dict[str, Any]] = []
    method_counts = Counter(str(item.get("mapping_method") or "unknown") for item in items)
    for method, total_count in sorted(method_counts.items(), key=lambda entry: entry[0]):
        scoped = [item for item in items if str(item.get("mapping_method") or "unknown") == method]
        scoped_reviewed = [item for item in scoped if str(item.get("mapping_audit_status") or "") in reviewed_statuses]
        scoped_confirmed = [item for item in scoped_reviewed if str(item.get("mapping_audit_status") or "") == "confirmed_match"]
        scoped_rejected = [item for item in scoped_reviewed if str(item.get("mapping_audit_status") or "") == "rejected_match"]
        scoped_taxonomy = [item for item in scoped_reviewed if str(item.get("mapping_audit_status") or "") == "needs_taxonomy_update"]
        method_breakdown.append(
            {
                "mapping_method": method,
                "total_count": total_count,
                "reviewed_count": len(scoped_reviewed),
                "confirmed_count": len(scoped_confirmed),
                "rejected_count": len(scoped_rejected),
                "needs_taxonomy_update_count": len(scoped_taxonomy),
                "audited_match_rate": round(len(scoped_confirmed) / len(scoped_reviewed), 3) if scoped_reviewed else None,
            }
        )
    pipeline_counts = Counter(
        (
            f"{str(item.get('collector_mode') or 'unknown_collect').strip() or 'unknown_collect'}::"
            f"{str(((item.get('classification') if isinstance(item.get('classification'), dict) else {}) or {}).get('classifier_mode') or item.get('classifier_mode') or 'unclassified').strip() or 'unclassified'}"
        )
        for item in items
    )
    for pipeline_key, total_count in sorted(pipeline_counts.items(), key=lambda entry: entry[0]):
        collector_mode, _, classifier_mode = pipeline_key.partition("::")
        scoped = [
            item
            for item in items
            if (
                f"{str(item.get('collector_mode') or 'unknown_collect').strip() or 'unknown_collect'}::"
                f"{str(((item.get('classification') if isinstance(item.get('classification'), dict) else {}) or {}).get('classifier_mode') or item.get('classifier_mode') or 'unclassified').strip() or 'unclassified'}"
            )
            == pipeline_key
        ]
        scoped_reviewed = [item for item in scoped if str(item.get("mapping_audit_status") or "") in reviewed_statuses]
        scoped_confirmed = [item for item in scoped_reviewed if str(item.get("mapping_audit_status") or "") == "confirmed_match"]
        scoped_rejected = [item for item in scoped_reviewed if str(item.get("mapping_audit_status") or "") == "rejected_match"]
        scoped_taxonomy = [item for item in scoped_reviewed if str(item.get("mapping_audit_status") or "") == "needs_taxonomy_update"]
        pipeline_breakdown.append(
            {
                "pipeline_key": pipeline_key,
                "collector_mode": collector_mode,
                "classifier_mode": classifier_mode,
                "total_count": total_count,
                "reviewed_count": len(scoped_reviewed),
                "confirmed_count": len(scoped_confirmed),
                "rejected_count": len(scoped_rejected),
                "needs_taxonomy_update_count": len(scoped_taxonomy),
                "audited_match_rate": round(len(scoped_confirmed) / len(scoped_reviewed), 3) if scoped_reviewed else None,
            }
        )
    pipeline_breakdown.sort(
        key=lambda row: (
            -float(_raw_float(row.get("audited_match_rate")) or -1.0),
            -int(row.get("reviewed_count") or 0),
            -int(row.get("total_count") or 0),
            str(row.get("pipeline_key") or ""),
        )
    )
    reviewed_count = len(reviewed)
    return {
        "target_match_rate": 0.9,
        "reviewed_count": reviewed_count,
        "unreviewed_count": max(0, len(items) - reviewed_count),
        "confirmed_count": len(confirmed),
        "rejected_count": len(rejected),
        "needs_taxonomy_update_count": len(taxonomy_updates),
        "audited_match_rate": round(len(confirmed) / reviewed_count, 3) if reviewed_count else None,
        "reviewed_coverage_rate": round(reviewed_count / len(items), 3) if items else None,
        "issuer_clear_visible_count": len(issuer_clear_items),
        "issuer_clear_exact_code_count": len(issuer_clear_exact_code),
        "issuer_clear_alias_match_count": len(issuer_clear_alias_match),
        "issuer_clear_fast_path_pending_count": len(issuer_clear_fast_path_pending_exact) + len(issuer_clear_fast_path_pending_alias),
        "issuer_clear_fast_path_pending_exact_count": len(issuer_clear_fast_path_pending_exact),
        "issuer_clear_fast_path_pending_alias_count": len(issuer_clear_fast_path_pending_alias),
        "issuer_clear_fast_path_pending_topic_breakdown": issuer_clear_fast_path_pending_topic_breakdown,
        "issuer_clear_fast_path_confirmed_count": len(issuer_clear_fast_path_confirmed_exact) + len(issuer_clear_fast_path_confirmed_alias),
        "issuer_clear_fast_path_confirmed_exact_count": len(issuer_clear_fast_path_confirmed_exact),
        "issuer_clear_fast_path_confirmed_alias_count": len(issuer_clear_fast_path_confirmed_alias),
        "issuer_clear_fast_path_confirmed_topic_breakdown": issuer_clear_fast_path_confirmed_topic_breakdown,
        "issuer_clear_still_review_count": len(issuer_clear_still_review),
        "generic_official_count": len(generic_official),
        "issuer_clear_bridge_rate": (
            round((len(issuer_clear_exact_code) + len(issuer_clear_alias_match)) / len(issuer_clear_items), 3)
            if issuer_clear_items
            else None
        ),
        "issuer_clear_topic_breakdown": issuer_clear_topic_breakdown,
        "target_met": bool(reviewed_count and (len(confirmed) / reviewed_count) >= 0.9),
        "method_breakdown": method_breakdown,
        "pipeline_breakdown": pipeline_breakdown,
    }


def _build_issue_collect_summary(
    items: list[dict[str, Any]],
    *,
    captured_at: str,
    collected_count: int,
    classified_count: int,
    collector_mode: str,
    source_readiness: dict[str, Any] | None = None,
) -> dict[str, Any]:
    issuer_clear_items = [item for item in items if str(item.get("bridge_audit_scope") or "") == "issuer-clear official update"]
    issuer_clear_exact_code = [item for item in issuer_clear_items if str(item.get("mapping_method") or "") == "exact_code"]
    issuer_clear_alias_match = [item for item in issuer_clear_items if str(item.get("mapping_method") or "") == "alias_match"]
    issuer_clear_fast_path_pending_exact = [
        item
        for item in issuer_clear_exact_code
        if not bool(item.get("review_required")) and not str(item.get("mapping_audit_status") or "").strip()
    ]
    issuer_clear_fast_path_pending_alias = [
        item
        for item in issuer_clear_alias_match
        if not bool(item.get("review_required")) and not str(item.get("mapping_audit_status") or "").strip()
    ]
    issuer_clear_still_review = [
        item
        for item in issuer_clear_items
        if bool(item.get("review_required")) and str(item.get("mapping_method") or "") not in {"exact_code", "alias_match"}
    ]
    generic_official = [item for item in items if str(item.get("bridge_audit_scope") or "") == "generic official directory context"]
    issuer_clear_visible_count = len(issuer_clear_items)
    issuer_clear_bridge_rate = (
        round((len(issuer_clear_exact_code) + len(issuer_clear_alias_match)) / issuer_clear_visible_count, 3)
        if issuer_clear_visible_count > 0
        else None
    )
    issuer_clear_topic_breakdown = _issuer_clear_topic_breakdown_from_items(issuer_clear_items)
    issuer_clear_fast_path_pending_topic_breakdown = _issuer_clear_fast_path_pending_topic_breakdown_from_items(items)
    normalized_source_readiness: dict[str, dict[str, Any]] = {}
    if isinstance(source_readiness, dict):
        for raw_key, raw_value in source_readiness.items():
            if not isinstance(raw_value, dict):
                continue
            key = str(raw_key or "").strip()
            if not key:
                continue
            normalized_source_readiness[key] = {
                "source_name": str(raw_value.get("source_name") or key).strip() or key,
                "topic_key": str(raw_value.get("topic_key") or "").strip() or None,
                "enabled": bool(raw_value.get("enabled")),
                "status": str(raw_value.get("status") or "").strip() or ("ready" if bool(raw_value.get("enabled")) else "unknown"),
                "message": str(raw_value.get("message") or "").strip(),
            }

    payload = {
        "captured_at": captured_at,
        "collector_mode": str(collector_mode or "rule_based").strip() or "rule_based",
        "collected_count": max(0, int(collected_count)),
        "classified_count": max(0, int(classified_count)),
        "issuer_clear_visible_count": issuer_clear_visible_count,
        "issuer_clear_exact_code_count": len(issuer_clear_exact_code),
        "issuer_clear_alias_match_count": len(issuer_clear_alias_match),
        "issuer_clear_fast_path_pending_count": len(issuer_clear_fast_path_pending_exact) + len(issuer_clear_fast_path_pending_alias),
        "issuer_clear_fast_path_pending_exact_count": len(issuer_clear_fast_path_pending_exact),
        "issuer_clear_fast_path_pending_alias_count": len(issuer_clear_fast_path_pending_alias),
        "issuer_clear_fast_path_pending_topic_breakdown": issuer_clear_fast_path_pending_topic_breakdown,
        "issuer_clear_still_review_count": len(issuer_clear_still_review),
        "generic_official_count": len(generic_official),
        "issuer_clear_bridge_rate": issuer_clear_bridge_rate,
        "mapping_method_counts": dict(Counter(str(item.get("mapping_method") or "unknown") for item in items)),
        "source_counts": dict(Counter(str(item.get("source_name") or "unknown") for item in items)),
        "issuer_clear_topic_breakdown": issuer_clear_topic_breakdown,
    }
    if normalized_source_readiness:
        payload["source_readiness"] = normalized_source_readiness
    return payload


def _issuer_clear_topic_breakdown_from_items(items: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    breakdown: dict[str, dict[str, int]] = {}
    for item in items:
        topic_key = str(item.get("news_topic_id") or "unknown_topic").strip() or "unknown_topic"
        bucket = breakdown.setdefault(
            topic_key,
            {
                "visible": 0,
                "exact_code": 0,
                "alias_match": 0,
                "still_review": 0,
            },
        )
        bucket["visible"] += 1
        mapping_method = str(item.get("mapping_method") or "").strip()
        if mapping_method == "exact_code":
            bucket["exact_code"] += 1
        elif mapping_method == "alias_match":
            bucket["alias_match"] += 1
        elif bool(item.get("review_required")):
            bucket["still_review"] += 1
    return breakdown


def _issuer_clear_fast_path_pending_topic_breakdown_from_items(items: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    breakdown: dict[str, dict[str, int]] = {}
    for item in items:
        if str(item.get("bridge_audit_scope") or "") != "issuer-clear official update":
            continue
        if bool(item.get("review_required")):
            continue
        if str(item.get("mapping_audit_status") or "").strip():
            continue
        mapping_method = str(item.get("mapping_method") or "").strip()
        if mapping_method not in {"exact_code", "alias_match"}:
            continue
        topic_key = str(item.get("news_topic_id") or "unknown_topic").strip() or "unknown_topic"
        bucket = breakdown.setdefault(
            topic_key,
            {
                "exact_code": 0,
                "alias_match": 0,
                "total": 0,
            },
        )
        bucket[mapping_method] += 1
        bucket["total"] += 1
    return breakdown


def _issuer_clear_fast_path_confirmed_topic_breakdown_from_items(items: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    breakdown: dict[str, dict[str, int]] = {}
    for item in items:
        if str(item.get("bridge_audit_scope") or "") != "issuer-clear official update":
            continue
        if bool(item.get("review_required")):
            continue
        if str(item.get("mapping_audit_status") or "").strip() != "confirmed_match":
            continue
        mapping_method = str(item.get("mapping_method") or "").strip()
        if mapping_method not in {"exact_code", "alias_match"}:
            continue
        topic_key = str(item.get("news_topic_id") or "unknown_topic").strip() or "unknown_topic"
        bucket = breakdown.setdefault(
            topic_key,
            {
                "exact_code": 0,
                "alias_match": 0,
                "total": 0,
            },
        )
        bucket[mapping_method] += 1
        bucket["total"] += 1
    return breakdown


def _mapping_audit_history_entry(
    audit: dict[str, Any],
    *,
    captured_at: str,
    trigger: str,
    total_count: int,
    phase1500: dict[str, Any] | None = None,
    playbook_summary: dict[str, Any] | None = None,
    pipeline_combo_playbook_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    reviewed_count = int(audit.get("reviewed_count") or 0)
    phase1500 = phase1500 if isinstance(phase1500, dict) else {}
    playbook_summary = playbook_summary if isinstance(playbook_summary, dict) else {}
    pipeline_combo_playbook_summary = pipeline_combo_playbook_summary if isinstance(pipeline_combo_playbook_summary, dict) else {}
    issuer_clear_topic_breakdown = {
        str(key): {
            "visible": int((value or {}).get("visible") or 0),
            "exact_code": int((value or {}).get("exact_code") or 0),
            "alias_match": int((value or {}).get("alias_match") or 0),
            "still_review": int((value or {}).get("still_review") or 0),
        }
        for key, value in (audit.get("issuer_clear_topic_breakdown") or {}).items()
        if str(key).strip() and isinstance(value, dict)
    } if isinstance(audit.get("issuer_clear_topic_breakdown"), dict) else {}
    issuer_clear_fast_path_confirmed_topic_breakdown = {
        str(key): {
            "exact_code": int((value or {}).get("exact_code") or 0),
            "alias_match": int((value or {}).get("alias_match") or 0),
            "total": int((value or {}).get("total") or 0),
        }
        for key, value in (audit.get("issuer_clear_fast_path_confirmed_topic_breakdown") or {}).items()
        if str(key).strip() and isinstance(value, dict)
    } if isinstance(audit.get("issuer_clear_fast_path_confirmed_topic_breakdown"), dict) else {}
    return {
        "captured_at": captured_at,
        "trigger": str(trigger or "snapshot").strip() or "snapshot",
        "total_count": max(0, int(total_count)),
        "reviewed_count": reviewed_count,
        "unreviewed_count": max(0, int(total_count) - reviewed_count),
        "confirmed_count": int(audit.get("confirmed_count") or 0),
        "rejected_count": int(audit.get("rejected_count") or 0),
        "needs_taxonomy_update_count": int(audit.get("needs_taxonomy_update_count") or 0),
        "audited_match_rate": audit.get("audited_match_rate"),
        "reviewed_coverage_rate": audit.get("reviewed_coverage_rate"),
        "issuer_clear_visible_count": int(audit.get("issuer_clear_visible_count") or 0),
        "issuer_clear_exact_code_count": int(audit.get("issuer_clear_exact_code_count") or 0),
        "issuer_clear_alias_match_count": int(audit.get("issuer_clear_alias_match_count") or 0),
        "issuer_clear_fast_path_confirmed_count": int(audit.get("issuer_clear_fast_path_confirmed_count") or 0),
        "issuer_clear_fast_path_confirmed_exact_count": int(audit.get("issuer_clear_fast_path_confirmed_exact_count") or 0),
        "issuer_clear_fast_path_confirmed_alias_count": int(audit.get("issuer_clear_fast_path_confirmed_alias_count") or 0),
        "issuer_clear_fast_path_confirmed_topic_breakdown": issuer_clear_fast_path_confirmed_topic_breakdown,
        "issuer_clear_still_review_count": int(audit.get("issuer_clear_still_review_count") or 0),
        "generic_official_count": int(audit.get("generic_official_count") or 0),
        "issuer_clear_bridge_rate": _raw_float(audit.get("issuer_clear_bridge_rate")),
        "issuer_clear_topic_breakdown": issuer_clear_topic_breakdown,
        "target_met": bool(audit.get("target_met")),
        "phase1500_ready_now_count": int(phase1500.get("ready_now_count") or 0),
        "phase1500_blocked_taxonomy_count": int(phase1500.get("blocked_taxonomy_count") or 0),
        "phase1500_blocked_daily_cache_count": int(phase1500.get("blocked_daily_cache_count") or 0),
        "phase1500_remaining_gap_after_ready_now": int(phase1500.get("remaining_gap_after_ready_now") or 0),
        "playbook_combo_key": str(playbook_summary.get("recommended_combo_key") or "").strip() or None,
        "playbook_status": str(playbook_summary.get("playbook_status") or "").strip() or None,
        "playbook_expected_ready_now_delta_per_week": _raw_float(playbook_summary.get("expected_ready_now_delta_per_week")),
        "playbook_expected_blocked_taxonomy_delta_per_week": _raw_float(playbook_summary.get("expected_blocked_taxonomy_delta_per_week")),
        "playbook_expected_audited_match_rate_delta_avg": _raw_float(playbook_summary.get("expected_audited_match_rate_delta_avg")),
        "playbook_combo_pipeline_key": str(pipeline_combo_playbook_summary.get("recommended_combo_pipeline_key") or "").strip() or None,
        "playbook_pipeline_key": str(pipeline_combo_playbook_summary.get("target_pipeline_key") or "").strip() or None,
        "playbook_expected_pipeline_audited_match_rate": _raw_float(pipeline_combo_playbook_summary.get("expected_pipeline_audited_match_rate")),
        "playbook_expected_pipeline_reviewed_coverage_rate": _raw_float(pipeline_combo_playbook_summary.get("expected_pipeline_reviewed_coverage_rate")),
        "playbook_expected_pipeline_rejection_rate": _raw_float(pipeline_combo_playbook_summary.get("expected_pipeline_rejection_rate")),
        "playbook_expected_pipeline_taxonomy_update_rate": _raw_float(pipeline_combo_playbook_summary.get("expected_pipeline_taxonomy_update_rate")),
        "pipeline_breakdown": _normalize_pipeline_breakdown_rows(audit.get("pipeline_breakdown")),
    }


def _normalize_mapping_audit_history(history: Any) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    if not isinstance(history, list):
        return normalized
    for raw in history:
        if not isinstance(raw, dict):
            continue
        try:
            total_count = max(0, int(raw.get("total_count") or 0))
            reviewed_count = max(0, int(raw.get("reviewed_count") or 0))
            unreviewed_count = max(0, int(raw.get("unreviewed_count") or max(0, total_count - reviewed_count)))
            confirmed_count = max(0, int(raw.get("confirmed_count") or 0))
            rejected_count = max(0, int(raw.get("rejected_count") or 0))
            needs_taxonomy_update_count = max(0, int(raw.get("needs_taxonomy_update_count") or 0))
        except (TypeError, ValueError):
            continue
        entry = {
            "captured_at": str(raw.get("captured_at") or "").strip() or None,
            "trigger": str(raw.get("trigger") or "snapshot").strip() or "snapshot",
            "total_count": total_count,
            "reviewed_count": reviewed_count,
            "unreviewed_count": unreviewed_count,
            "confirmed_count": confirmed_count,
            "rejected_count": rejected_count,
            "needs_taxonomy_update_count": needs_taxonomy_update_count,
            "audited_match_rate": round(_raw_float(raw.get("audited_match_rate")), 3) if _raw_float(raw.get("audited_match_rate")) is not None else None,
            "reviewed_coverage_rate": round(_raw_float(raw.get("reviewed_coverage_rate")), 3) if _raw_float(raw.get("reviewed_coverage_rate")) is not None else None,
            "issuer_clear_visible_count": max(0, int(raw.get("issuer_clear_visible_count") or 0)),
            "issuer_clear_exact_code_count": max(0, int(raw.get("issuer_clear_exact_code_count") or 0)),
            "issuer_clear_alias_match_count": max(0, int(raw.get("issuer_clear_alias_match_count") or 0)),
            "issuer_clear_fast_path_confirmed_count": max(0, int(raw.get("issuer_clear_fast_path_confirmed_count") or 0)),
            "issuer_clear_fast_path_confirmed_exact_count": max(0, int(raw.get("issuer_clear_fast_path_confirmed_exact_count") or 0)),
            "issuer_clear_fast_path_confirmed_alias_count": max(0, int(raw.get("issuer_clear_fast_path_confirmed_alias_count") or 0)),
            "issuer_clear_fast_path_confirmed_topic_breakdown": {
                str(key): {
                    "exact_code": max(0, int((value or {}).get("exact_code") or 0)),
                    "alias_match": max(0, int((value or {}).get("alias_match") or 0)),
                    "total": max(0, int((value or {}).get("total") or 0)),
                }
                for key, value in (raw.get("issuer_clear_fast_path_confirmed_topic_breakdown") or {}).items()
                if str(key).strip() and isinstance(value, dict)
            }
            if isinstance(raw.get("issuer_clear_fast_path_confirmed_topic_breakdown"), dict)
            else {},
            "issuer_clear_still_review_count": max(0, int(raw.get("issuer_clear_still_review_count") or 0)),
            "generic_official_count": max(0, int(raw.get("generic_official_count") or 0)),
            "issuer_clear_bridge_rate": round(_raw_float(raw.get("issuer_clear_bridge_rate")), 3) if _raw_float(raw.get("issuer_clear_bridge_rate")) is not None else None,
            "issuer_clear_topic_breakdown": {
                str(key): {
                    "visible": max(0, int((value or {}).get("visible") or 0)),
                    "exact_code": max(0, int((value or {}).get("exact_code") or 0)),
                    "alias_match": max(0, int((value or {}).get("alias_match") or 0)),
                    "still_review": max(0, int((value or {}).get("still_review") or 0)),
                }
                for key, value in (raw.get("issuer_clear_topic_breakdown") or {}).items()
                if str(key).strip() and isinstance(value, dict)
            }
            if isinstance(raw.get("issuer_clear_topic_breakdown"), dict)
            else {},
            "target_met": bool(raw.get("target_met")),
            "phase1500_ready_now_count": max(0, int(raw.get("phase1500_ready_now_count") or 0)),
            "phase1500_blocked_taxonomy_count": max(0, int(raw.get("phase1500_blocked_taxonomy_count") or 0)),
            "phase1500_blocked_daily_cache_count": max(0, int(raw.get("phase1500_blocked_daily_cache_count") or 0)),
            "phase1500_remaining_gap_after_ready_now": max(0, int(raw.get("phase1500_remaining_gap_after_ready_now") or 0)),
            "playbook_combo_key": str(raw.get("playbook_combo_key") or "").strip() or None,
            "playbook_status": str(raw.get("playbook_status") or "").strip() or None,
            "playbook_expected_ready_now_delta_per_week": (
                round(_raw_float(raw.get("playbook_expected_ready_now_delta_per_week")), 3)
                if _raw_float(raw.get("playbook_expected_ready_now_delta_per_week")) is not None
                else None
            ),
            "playbook_expected_blocked_taxonomy_delta_per_week": (
                round(_raw_float(raw.get("playbook_expected_blocked_taxonomy_delta_per_week")), 3)
                if _raw_float(raw.get("playbook_expected_blocked_taxonomy_delta_per_week")) is not None
                else None
            ),
            "playbook_expected_audited_match_rate_delta_avg": (
                round(_raw_float(raw.get("playbook_expected_audited_match_rate_delta_avg")), 3)
                if _raw_float(raw.get("playbook_expected_audited_match_rate_delta_avg")) is not None
                else None
            ),
            "playbook_combo_pipeline_key": str(raw.get("playbook_combo_pipeline_key") or "").strip() or None,
            "playbook_pipeline_key": str(raw.get("playbook_pipeline_key") or "").strip() or None,
            "playbook_expected_pipeline_audited_match_rate": (
                round(_raw_float(raw.get("playbook_expected_pipeline_audited_match_rate")), 3)
                if _raw_float(raw.get("playbook_expected_pipeline_audited_match_rate")) is not None
                else None
            ),
            "playbook_expected_pipeline_reviewed_coverage_rate": (
                round(_raw_float(raw.get("playbook_expected_pipeline_reviewed_coverage_rate")), 3)
                if _raw_float(raw.get("playbook_expected_pipeline_reviewed_coverage_rate")) is not None
                else None
            ),
            "playbook_expected_pipeline_rejection_rate": (
                round(_raw_float(raw.get("playbook_expected_pipeline_rejection_rate")), 3)
                if _raw_float(raw.get("playbook_expected_pipeline_rejection_rate")) is not None
                else None
            ),
            "playbook_expected_pipeline_taxonomy_update_rate": (
                round(_raw_float(raw.get("playbook_expected_pipeline_taxonomy_update_rate")), 3)
                if _raw_float(raw.get("playbook_expected_pipeline_taxonomy_update_rate")) is not None
                else None
            ),
            "pipeline_breakdown": _normalize_pipeline_breakdown_rows(raw.get("pipeline_breakdown")),
        }
        normalized.append(entry)
    return normalized


def _mapping_audit_history_signature(entry: dict[str, Any]) -> tuple[Any, ...]:
    return (
        int(entry.get("total_count") or 0),
        int(entry.get("reviewed_count") or 0),
        int(entry.get("unreviewed_count") or 0),
        int(entry.get("confirmed_count") or 0),
        int(entry.get("rejected_count") or 0),
        int(entry.get("needs_taxonomy_update_count") or 0),
        entry.get("audited_match_rate"),
        entry.get("reviewed_coverage_rate"),
        int(entry.get("issuer_clear_visible_count") or 0),
        int(entry.get("issuer_clear_exact_code_count") or 0),
        int(entry.get("issuer_clear_alias_match_count") or 0),
        int(entry.get("issuer_clear_fast_path_confirmed_count") or 0),
        int(entry.get("issuer_clear_fast_path_confirmed_exact_count") or 0),
        int(entry.get("issuer_clear_fast_path_confirmed_alias_count") or 0),
        tuple(
            (
                str(key),
                int((value or {}).get("exact_code") or 0),
                int((value or {}).get("alias_match") or 0),
                int((value or {}).get("total") or 0),
            )
            for key, value in sorted((entry.get("issuer_clear_fast_path_confirmed_topic_breakdown") or {}).items())
            if isinstance(value, dict)
        ),
        int(entry.get("issuer_clear_still_review_count") or 0),
        int(entry.get("generic_official_count") or 0),
        entry.get("issuer_clear_bridge_rate"),
        tuple(
            (
                str(key),
                int((value or {}).get("visible") or 0),
                int((value or {}).get("exact_code") or 0),
                int((value or {}).get("alias_match") or 0),
                int((value or {}).get("still_review") or 0),
            )
            for key, value in sorted((entry.get("issuer_clear_topic_breakdown") or {}).items())
            if isinstance(value, dict)
        ),
        bool(entry.get("target_met")),
        int(entry.get("phase1500_ready_now_count") or 0),
        int(entry.get("phase1500_blocked_taxonomy_count") or 0),
        int(entry.get("phase1500_blocked_daily_cache_count") or 0),
        int(entry.get("phase1500_remaining_gap_after_ready_now") or 0),
        tuple(
            (
                str(row.get("pipeline_key") or ""),
                int(row.get("total_count") or 0),
                int(row.get("reviewed_count") or 0),
                int(row.get("confirmed_count") or 0),
                int(row.get("rejected_count") or 0),
                int(row.get("needs_taxonomy_update_count") or 0),
                row.get("audited_match_rate"),
            )
            for row in _normalize_pipeline_breakdown_rows(entry.get("pipeline_breakdown"))
        ),
    )


def _mapping_audit_trend_summary(
    history: list[dict[str, Any]],
    current_snapshot: dict[str, Any],
    *,
    target_match_rate: float,
) -> dict[str, Any] | None:
    timeline = [item for item in history if isinstance(item, dict)]
    current_signature = _mapping_audit_history_signature(current_snapshot)
    if not timeline or _mapping_audit_history_signature(timeline[-1]) != current_signature:
        timeline = [*timeline, current_snapshot]
    if not timeline:
        return None
    first = timeline[0]
    latest = timeline[-1]
    audited_first = _raw_float(first.get("audited_match_rate"))
    audited_latest = _raw_float(latest.get("audited_match_rate"))
    coverage_first = _raw_float(first.get("reviewed_coverage_rate"))
    coverage_latest = _raw_float(latest.get("reviewed_coverage_rate"))
    issuer_clear_bridge_first = _raw_float(first.get("issuer_clear_bridge_rate"))
    issuer_clear_bridge_latest = _raw_float(latest.get("issuer_clear_bridge_rate"))
    ready_delta = int(latest.get("phase1500_ready_now_count") or 0) - int(first.get("phase1500_ready_now_count") or 0)
    blocked_taxonomy_delta = int(latest.get("phase1500_blocked_taxonomy_count") or 0) - int(first.get("phase1500_blocked_taxonomy_count") or 0)
    blocked_daily_delta = int(latest.get("phase1500_blocked_daily_cache_count") or 0) - int(first.get("phase1500_blocked_daily_cache_count") or 0)
    gap_delta = int(latest.get("phase1500_remaining_gap_after_ready_now") or 0) - int(first.get("phase1500_remaining_gap_after_ready_now") or 0)
    audited_delta = round(audited_latest - audited_first, 3) if audited_first is not None and audited_latest is not None else None
    coverage_delta = round(coverage_latest - coverage_first, 3) if coverage_first is not None and coverage_latest is not None else None
    first_topic_breakdown = {
        str(key): {
            "visible": int((value or {}).get("visible") or 0),
            "exact_code": int((value or {}).get("exact_code") or 0),
            "alias_match": int((value or {}).get("alias_match") or 0),
            "still_review": int((value or {}).get("still_review") or 0),
        }
        for key, value in (first.get("issuer_clear_topic_breakdown") or {}).items()
        if str(key).strip() and isinstance(value, dict)
    }
    latest_topic_breakdown = {
        str(key): {
            "visible": int((value or {}).get("visible") or 0),
            "exact_code": int((value or {}).get("exact_code") or 0),
            "alias_match": int((value or {}).get("alias_match") or 0),
            "still_review": int((value or {}).get("still_review") or 0),
        }
        for key, value in (latest.get("issuer_clear_topic_breakdown") or {}).items()
        if str(key).strip() and isinstance(value, dict)
    }
    first_fast_path_confirmed_topic_breakdown = {
        str(key): {
            "exact_code": int((value or {}).get("exact_code") or 0),
            "alias_match": int((value or {}).get("alias_match") or 0),
            "total": int((value or {}).get("total") or 0),
        }
        for key, value in (first.get("issuer_clear_fast_path_confirmed_topic_breakdown") or {}).items()
        if str(key).strip() and isinstance(value, dict)
    }
    latest_fast_path_confirmed_topic_breakdown = {
        str(key): {
            "exact_code": int((value or {}).get("exact_code") or 0),
            "alias_match": int((value or {}).get("alias_match") or 0),
            "total": int((value or {}).get("total") or 0),
        }
        for key, value in (latest.get("issuer_clear_fast_path_confirmed_topic_breakdown") or {}).items()
        if str(key).strip() and isinstance(value, dict)
    }
    topic_keys = sorted(set(first_topic_breakdown.keys()) | set(latest_topic_breakdown.keys()))
    delta_topic_breakdown = {
        key: {
            "visible": int((latest_topic_breakdown.get(key) or {}).get("visible") or 0) - int((first_topic_breakdown.get(key) or {}).get("visible") or 0),
            "exact_code": int((latest_topic_breakdown.get(key) or {}).get("exact_code") or 0) - int((first_topic_breakdown.get(key) or {}).get("exact_code") or 0),
            "alias_match": int((latest_topic_breakdown.get(key) or {}).get("alias_match") or 0) - int((first_topic_breakdown.get(key) or {}).get("alias_match") or 0),
            "still_review": int((latest_topic_breakdown.get(key) or {}).get("still_review") or 0) - int((first_topic_breakdown.get(key) or {}).get("still_review") or 0),
        }
        for key in topic_keys
    }
    fast_path_confirmed_topic_keys = sorted(set(first_fast_path_confirmed_topic_breakdown.keys()) | set(latest_fast_path_confirmed_topic_breakdown.keys()))
    delta_fast_path_confirmed_topic_breakdown = {
        key: {
            "exact_code": int((latest_fast_path_confirmed_topic_breakdown.get(key) or {}).get("exact_code") or 0)
            - int((first_fast_path_confirmed_topic_breakdown.get(key) or {}).get("exact_code") or 0),
            "alias_match": int((latest_fast_path_confirmed_topic_breakdown.get(key) or {}).get("alias_match") or 0)
            - int((first_fast_path_confirmed_topic_breakdown.get(key) or {}).get("alias_match") or 0),
            "total": int((latest_fast_path_confirmed_topic_breakdown.get(key) or {}).get("total") or 0)
            - int((first_fast_path_confirmed_topic_breakdown.get(key) or {}).get("total") or 0),
        }
        for key in fast_path_confirmed_topic_keys
    }
    improving_signals = 0
    worsening_signals = 0
    if audited_delta is not None:
        if audited_delta > 0:
            improving_signals += 1
        elif audited_delta < 0:
            worsening_signals += 1
    if ready_delta > 0:
        improving_signals += 1
    elif ready_delta < 0:
        worsening_signals += 1
    if blocked_taxonomy_delta < 0:
        improving_signals += 1
    elif blocked_taxonomy_delta > 0:
        worsening_signals += 1
    if gap_delta < 0:
        improving_signals += 1
    elif gap_delta > 0:
        worsening_signals += 1
    if improving_signals and not worsening_signals:
        status = "improving"
    elif worsening_signals and not improving_signals:
        status = "worsening"
    elif improving_signals or worsening_signals:
        status = "mixed"
    else:
        status = "flat"
    return {
        "checkpoint_count": len(timeline),
        "first_snapshot_at": first.get("captured_at"),
        "latest_snapshot_at": latest.get("captured_at"),
        "target_match_rate": round(float(target_match_rate or 0.9), 3),
        "status": status,
        "first": {
            "audited_match_rate": audited_first,
            "reviewed_coverage_rate": coverage_first,
            "issuer_clear_visible_count": int(first.get("issuer_clear_visible_count") or 0),
            "issuer_clear_exact_code_count": int(first.get("issuer_clear_exact_code_count") or 0),
            "issuer_clear_alias_match_count": int(first.get("issuer_clear_alias_match_count") or 0),
            "issuer_clear_fast_path_confirmed_count": int(first.get("issuer_clear_fast_path_confirmed_count") or 0),
            "issuer_clear_fast_path_confirmed_exact_count": int(first.get("issuer_clear_fast_path_confirmed_exact_count") or 0),
            "issuer_clear_fast_path_confirmed_alias_count": int(first.get("issuer_clear_fast_path_confirmed_alias_count") or 0),
            "issuer_clear_fast_path_confirmed_topic_breakdown": first_fast_path_confirmed_topic_breakdown,
            "issuer_clear_still_review_count": int(first.get("issuer_clear_still_review_count") or 0),
            "generic_official_count": int(first.get("generic_official_count") or 0),
            "issuer_clear_bridge_rate": issuer_clear_bridge_first,
            "issuer_clear_topic_breakdown": first_topic_breakdown,
            "phase1500_ready_now_count": int(first.get("phase1500_ready_now_count") or 0),
            "phase1500_blocked_taxonomy_count": int(first.get("phase1500_blocked_taxonomy_count") or 0),
            "phase1500_blocked_daily_cache_count": int(first.get("phase1500_blocked_daily_cache_count") or 0),
            "phase1500_remaining_gap_after_ready_now": int(first.get("phase1500_remaining_gap_after_ready_now") or 0),
        },
        "latest": {
            "audited_match_rate": audited_latest,
            "reviewed_coverage_rate": coverage_latest,
            "issuer_clear_visible_count": int(latest.get("issuer_clear_visible_count") or 0),
            "issuer_clear_exact_code_count": int(latest.get("issuer_clear_exact_code_count") or 0),
            "issuer_clear_alias_match_count": int(latest.get("issuer_clear_alias_match_count") or 0),
            "issuer_clear_fast_path_confirmed_count": int(latest.get("issuer_clear_fast_path_confirmed_count") or 0),
            "issuer_clear_fast_path_confirmed_exact_count": int(latest.get("issuer_clear_fast_path_confirmed_exact_count") or 0),
            "issuer_clear_fast_path_confirmed_alias_count": int(latest.get("issuer_clear_fast_path_confirmed_alias_count") or 0),
            "issuer_clear_fast_path_confirmed_topic_breakdown": latest_fast_path_confirmed_topic_breakdown,
            "issuer_clear_still_review_count": int(latest.get("issuer_clear_still_review_count") or 0),
            "generic_official_count": int(latest.get("generic_official_count") or 0),
            "issuer_clear_bridge_rate": issuer_clear_bridge_latest,
            "issuer_clear_topic_breakdown": latest_topic_breakdown,
            "phase1500_ready_now_count": int(latest.get("phase1500_ready_now_count") or 0),
            "phase1500_blocked_taxonomy_count": int(latest.get("phase1500_blocked_taxonomy_count") or 0),
            "phase1500_blocked_daily_cache_count": int(latest.get("phase1500_blocked_daily_cache_count") or 0),
            "phase1500_remaining_gap_after_ready_now": int(latest.get("phase1500_remaining_gap_after_ready_now") or 0),
        },
        "delta": {
            "audited_match_rate": audited_delta,
            "reviewed_coverage_rate": coverage_delta,
            "issuer_clear_visible_count": int(latest.get("issuer_clear_visible_count") or 0) - int(first.get("issuer_clear_visible_count") or 0),
            "issuer_clear_exact_code_count": int(latest.get("issuer_clear_exact_code_count") or 0) - int(first.get("issuer_clear_exact_code_count") or 0),
            "issuer_clear_alias_match_count": int(latest.get("issuer_clear_alias_match_count") or 0) - int(first.get("issuer_clear_alias_match_count") or 0),
            "issuer_clear_fast_path_confirmed_count": int(latest.get("issuer_clear_fast_path_confirmed_count") or 0) - int(first.get("issuer_clear_fast_path_confirmed_count") or 0),
            "issuer_clear_fast_path_confirmed_exact_count": int(latest.get("issuer_clear_fast_path_confirmed_exact_count") or 0) - int(first.get("issuer_clear_fast_path_confirmed_exact_count") or 0),
            "issuer_clear_fast_path_confirmed_alias_count": int(latest.get("issuer_clear_fast_path_confirmed_alias_count") or 0) - int(first.get("issuer_clear_fast_path_confirmed_alias_count") or 0),
            "issuer_clear_fast_path_confirmed_topic_breakdown": delta_fast_path_confirmed_topic_breakdown,
            "issuer_clear_still_review_count": int(latest.get("issuer_clear_still_review_count") or 0) - int(first.get("issuer_clear_still_review_count") or 0),
            "generic_official_count": int(latest.get("generic_official_count") or 0) - int(first.get("generic_official_count") or 0),
            "issuer_clear_bridge_rate": (
                round(issuer_clear_bridge_latest - issuer_clear_bridge_first, 3)
                if issuer_clear_bridge_latest is not None and issuer_clear_bridge_first is not None
                else None
            ),
            "issuer_clear_topic_breakdown": delta_topic_breakdown,
            "phase1500_ready_now_count": ready_delta,
            "phase1500_blocked_taxonomy_count": blocked_taxonomy_delta,
            "phase1500_blocked_daily_cache_count": blocked_daily_delta,
            "phase1500_remaining_gap_after_ready_now": gap_delta,
        },
    }


def _build_mapping_audit_projection_summary(
    trend_summary: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not isinstance(trend_summary, dict):
        return None
    checkpoint_count = int(trend_summary.get("checkpoint_count") or 0)
    latest = trend_summary.get("latest") if isinstance(trend_summary.get("latest"), dict) else {}
    delta = trend_summary.get("delta") if isinstance(trend_summary.get("delta"), dict) else {}
    steps = max(1, checkpoint_count - 1)

    audited_latest = _raw_float(latest.get("audited_match_rate"))
    audited_delta = _raw_float(delta.get("audited_match_rate"))
    reviewed_delta = _raw_float(delta.get("reviewed_coverage_rate"))
    ready_delta = int(delta.get("phase1500_ready_now_count") or 0)
    blocked_taxonomy_delta = int(delta.get("phase1500_blocked_taxonomy_count") or 0)
    gap_delta = int(delta.get("phase1500_remaining_gap_after_ready_now") or 0)
    target_match_rate = _raw_float(trend_summary.get("target_match_rate")) or 0.9

    audited_delta_per_checkpoint = round(audited_delta / steps, 3) if audited_delta is not None else None
    reviewed_delta_per_checkpoint = round(reviewed_delta / steps, 3) if reviewed_delta is not None else None
    ready_delta_per_checkpoint = round(ready_delta / steps, 3)
    blocked_taxonomy_delta_per_checkpoint = round(blocked_taxonomy_delta / steps, 3)
    gap_delta_per_checkpoint = round(gap_delta / steps, 3)

    audited_gap_to_target = (
        round(max(0.0, target_match_rate - audited_latest), 3)
        if audited_latest is not None
        else None
    )
    latest_blocked_taxonomy = int(latest.get("phase1500_blocked_taxonomy_count") or 0)
    latest_gap = int(latest.get("phase1500_remaining_gap_after_ready_now") or 0)

    def _estimate_countdown(current_gap: float | int | None, improvement_per_checkpoint: float | int | None) -> int | None:
        if current_gap is None:
            return None
        try:
            gap_value = float(current_gap)
        except (TypeError, ValueError):
            return None
        if gap_value <= 0:
            return 0
        try:
            improvement_value = float(improvement_per_checkpoint)
        except (TypeError, ValueError):
            return None
        if improvement_value <= 0:
            return None
        return int(math.ceil(gap_value / improvement_value))

    estimated_checkpoints_to_match_target = _estimate_countdown(audited_gap_to_target, audited_delta_per_checkpoint)
    estimated_checkpoints_to_clear_taxonomy = _estimate_countdown(latest_blocked_taxonomy, -blocked_taxonomy_delta_per_checkpoint)
    estimated_checkpoints_to_close_ready_gap = _estimate_countdown(latest_gap, -gap_delta_per_checkpoint)

    def _progress_status(*, gap: float | int | None, improvement: float | int | None, met_label: str) -> str:
        if gap is None:
            return "insufficient_history"
        try:
            gap_value = float(gap)
        except (TypeError, ValueError):
            return "insufficient_history"
        if gap_value <= 0:
            return met_label
        if improvement is None:
            return "insufficient_history"
        try:
            improvement_value = float(improvement)
        except (TypeError, ValueError):
            return "insufficient_history"
        if improvement_value > 0:
            estimate = _estimate_countdown(gap_value, improvement_value)
            return "on_track" if estimate is not None and estimate <= 6 else "slow"
        if improvement_value < 0:
            return "regressing"
        return "stalled"

    match_status = _progress_status(gap=audited_gap_to_target, improvement=audited_delta_per_checkpoint, met_label="met")
    taxonomy_status = _progress_status(gap=latest_blocked_taxonomy, improvement=-blocked_taxonomy_delta_per_checkpoint, met_label="cleared")
    phase1500_status = _progress_status(gap=latest_gap, improvement=-gap_delta_per_checkpoint, met_label="covered")

    return {
        "checkpoint_count": checkpoint_count,
        "audited_gap_to_target": audited_gap_to_target,
        "audited_delta_per_checkpoint": audited_delta_per_checkpoint,
        "reviewed_coverage_delta_per_checkpoint": reviewed_delta_per_checkpoint,
        "ready_now_delta_per_checkpoint": ready_delta_per_checkpoint,
        "blocked_taxonomy_delta_per_checkpoint": blocked_taxonomy_delta_per_checkpoint,
        "remaining_gap_delta_per_checkpoint": gap_delta_per_checkpoint,
        "estimated_checkpoints_to_match_target": estimated_checkpoints_to_match_target,
        "estimated_checkpoints_to_clear_taxonomy": estimated_checkpoints_to_clear_taxonomy,
        "estimated_checkpoints_to_close_ready_gap": estimated_checkpoints_to_close_ready_gap,
        "match_target_status": match_status,
        "taxonomy_clearance_status": taxonomy_status,
        "phase1500_gap_status": phase1500_status,
    }


def _build_mapping_audit_action_summary(
    mapping_audit: dict[str, Any],
    trend_summary: dict[str, Any] | None,
    mapping_apply_impact_summary: dict[str, Any] | None,
    *,
    item_count: int = 0,
    last_collect_summary: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    def _topic_label(topic_key: str) -> str:
        if topic_key == "issuer_filing_official":
            return "filing"
        if topic_key == "issuer_notice_official":
            return "notice"
        if topic_key == "market_breadth_official":
            return "market"
        return topic_key

    def _intake_focus_label(value: str | None) -> str:
        normalized = str(value or "").strip()
        if normalized == "issuer_filing_source_unavailable":
            return "Seed filing intake first"
        if normalized == "issuer_clear_visible":
            return "Issuer-clear intake visible"
        if normalized == "collect_no_issuer_clear":
            return "Collect found no issuer-clear rows"
        if normalized == "collect_has_issuer_clear_window_empty":
            return "Collect seeded issuer-clear rows; live window is empty"
        if normalized == "queue_present_collect_missing":
            return "Queue present; collect snapshot missing"
        if normalized == "queue_empty_collect_missing":
            return "Queue empty; collect snapshot missing"
        return normalized.replace("_", " ") or "--"

    by_type = (
        mapping_apply_impact_summary.get("by_suggestion_type")
        if isinstance(mapping_apply_impact_summary, dict) and isinstance(mapping_apply_impact_summary.get("by_suggestion_type"), list)
        else []
    )
    rows = [row for row in by_type if isinstance(row, dict)]
    best_ready = next(
        (
            row
            for row in sorted(rows, key=lambda item: (-int(item.get("ready_now_delta_sum") or 0), str(item.get("suggestion_type") or "")))
            if int(row.get("ready_now_delta_sum") or 0) > 0
        ),
        None,
    )
    best_taxonomy = next(
        (
            row
            for row in sorted(rows, key=lambda item: (int(item.get("blocked_taxonomy_delta_sum") or 0), str(item.get("suggestion_type") or "")))
            if int(row.get("blocked_taxonomy_delta_sum") or 0) < 0
        ),
        None,
    )
    best_audited = next(
        (
            row
            for row in sorted(
                rows,
                key=lambda item: (
                    -float(_raw_float(item.get("audited_match_rate_delta_avg")) or 0.0),
                    str(item.get("suggestion_type") or ""),
                ),
            )
            if (_raw_float(row.get("audited_match_rate_delta_avg")) or 0.0) > 0
        ),
        None,
    )

    reviewed_coverage_rate = _raw_float(mapping_audit.get("reviewed_coverage_rate"))
    audited_match_rate = _raw_float(mapping_audit.get("audited_match_rate"))
    target_match_rate = _raw_float(mapping_audit.get("target_match_rate")) or 0.9
    latest_blocked_taxonomy = int((((trend_summary or {}).get("latest") or {}).get("phase1500_blocked_taxonomy_count")) or 0)
    fast_path_pending_topic_breakdown = (
        mapping_audit.get("issuer_clear_fast_path_pending_topic_breakdown")
        if isinstance(mapping_audit.get("issuer_clear_fast_path_pending_topic_breakdown"), dict)
        else {}
    )
    fast_path_rows = [
        (str(topic_key).strip(), value)
        for topic_key, value in fast_path_pending_topic_breakdown.items()
        if str(topic_key).strip() and isinstance(value, dict) and int(value.get("total") or 0) > 0
    ]
    fast_path_rows.sort(key=lambda entry: (-int((entry[1] or {}).get("total") or 0), entry[0]))
    fast_path_top = fast_path_rows[0] if fast_path_rows else None
    fast_path_confirmed_topic_breakdown = (
        mapping_audit.get("issuer_clear_fast_path_confirmed_topic_breakdown")
        if isinstance(mapping_audit.get("issuer_clear_fast_path_confirmed_topic_breakdown"), dict)
        else {}
    )
    issuer_clear_fast_path_confirmed_count = int(mapping_audit.get("issuer_clear_fast_path_confirmed_count") or 0)
    if issuer_clear_fast_path_confirmed_count <= 0 and fast_path_confirmed_topic_breakdown:
        issuer_clear_fast_path_confirmed_count = sum(
            max(0, int((value or {}).get("total") or 0))
            for value in fast_path_confirmed_topic_breakdown.values()
            if isinstance(value, dict)
        )
    issuer_clear_visible_count = int(mapping_audit.get("issuer_clear_visible_count") or 0)
    collected_count = int((last_collect_summary or {}).get("collected_count") or 0)
    collected_issuer_clear_visible = int((last_collect_summary or {}).get("issuer_clear_visible_count") or 0)
    source_readiness = (
        last_collect_summary.get("source_readiness")
        if isinstance((last_collect_summary or {}).get("source_readiness"), dict)
        else {}
    )
    issuer_clear_topic_breakdown = (
        mapping_audit.get("issuer_clear_topic_breakdown")
        if isinstance(mapping_audit.get("issuer_clear_topic_breakdown"), dict)
        else {}
    )
    filing_visible_count = int(((issuer_clear_topic_breakdown.get("issuer_filing_official") or {}).get("visible")) or 0)
    notice_visible_count = int(((issuer_clear_topic_breakdown.get("issuer_notice_official") or {}).get("visible")) or 0)
    opendart_readiness = (
        source_readiness.get("opendart_official_disclosures")
        if isinstance(source_readiness.get("opendart_official_disclosures"), dict)
        else {}
    )
    opendart_status = str(opendart_readiness.get("status") or "").strip()
    opendart_message = str(opendart_readiness.get("message") or "").strip()
    opendart_source_name = str(opendart_readiness.get("source_name") or "OpenDART").strip() or "OpenDART"

    if filing_visible_count <= 0 and opendart_status == "missing_api_key":
        intake_focus = "issuer_filing_source_unavailable"
        if issuer_clear_visible_count > 0:
            intake_reason = (
                f"Live issuer-clear official rows are visible on the notice lane ({notice_visible_count}), "
                "but filing-side intake is blocked because OpenDART is not configured."
            )
        elif collected_count > 0:
            intake_reason = (
                f"Latest scoped collect captured {collected_count} rows, "
                "but filing-side intake is blocked because OpenDART is not configured."
            )
        else:
            intake_reason = "Filing-side issuer-clear intake is blocked because OpenDART is not configured."
        if opendart_message:
            intake_reason = f"{intake_reason} {opendart_message}".strip()
        intake_next_step = (
            "Set OPENDART_API_KEY, then rerun a scoped collect on explicit codes or weekly sync to seed issuer_filing_official rows."
        )
    elif issuer_clear_visible_count > 0:
        intake_focus = "issuer_clear_visible"
        intake_reason = (
            f"Live audit window already carries {issuer_clear_visible_count} issuer-clear official rows, "
            "so operator audit can proceed before another collect."
        )
        intake_next_step = "Audit the visible issuer-clear rows first, then expand bridge promotion."
    elif collected_count > 0 and collected_issuer_clear_visible <= 0:
        intake_focus = "collect_no_issuer_clear"
        intake_reason = (
            f"Latest scoped collect captured {collected_count} rows, but none were issuer-clear official rows yet, "
            "so intake needs tighter official issuer scope before bridge audit can grow."
        )
        intake_next_step = "Tighten code scope or official-source targeting, then rerun scoped collect."
    elif collected_issuer_clear_visible > 0:
        intake_focus = "collect_has_issuer_clear_window_empty"
        intake_reason = (
            f"Latest scoped collect found {collected_issuer_clear_visible} issuer-clear official rows, "
            "but none are visible in the current audit window."
        )
        intake_next_step = "Check queue filters, promoted evidence state, or current audit window coverage."
    elif item_count > 0:
        intake_focus = "queue_present_collect_missing"
        intake_reason = (
            f"Live raw queue has {item_count} rows, but no scoped issuer-clear collect snapshot is visible yet, "
            "so queue review alone cannot explain KIND/OpenDART bridge coverage."
        )
        intake_next_step = "Capture a fresh scoped collect on codes before judging issuer-clear bridge progress."
    else:
        intake_focus = "queue_empty_collect_missing"
        intake_reason = (
            "No live raw queue rows or scoped issuer-clear collect snapshot are visible yet, "
            "so there is no current issuer-clear intake to audit."
        )
        intake_next_step = "Run a scoped collect on explicit codes or let weekly sync seed KIND/OpenDART intake first."
    intake_focus_label = _intake_focus_label(intake_focus)
    if intake_focus == "issuer_filing_source_unavailable":
        intake_blocker_label = (
            f"{opendart_source_name} filing blocked: {opendart_status.replace('_', ' ')}"
            if opendart_status
            else f"{opendart_source_name} filing intake is blocked"
        )
    elif opendart_status == "ready":
        intake_blocker_label = f"{opendart_source_name} filing source ready"
    else:
        intake_blocker_label = "No filing-source blocker is visible yet"

    def _compact(row: dict[str, Any] | None, metric_key: str) -> dict[str, Any] | None:
        if not isinstance(row, dict):
            return None
        return {
            "suggestion_type": str(row.get("suggestion_type") or ""),
            "apply_count": int(row.get("apply_count") or 0),
            metric_key: row.get(metric_key),
        }

    def _fast_path_focus(row: tuple[str, dict[str, Any]] | None) -> dict[str, Any] | None:
        if not row:
            return None
        topic_key, value = row
        total = int((value or {}).get("total") or 0)
        exact = int((value or {}).get("exact_code") or 0)
        alias = int((value or {}).get("alias_match") or 0)
        if total <= 0:
            return None
        return {
            "topic_key": topic_key,
            "pending_count": total,
            "exact_count": exact,
            "alias_count": alias,
        }

    def _fast_path_reason(row: tuple[str, dict[str, Any]] | None) -> str | None:
        if not row:
            return None
        topic_key, value = row
        total = int((value or {}).get("total") or 0)
        exact = int((value or {}).get("exact_code") or 0)
        alias = int((value or {}).get("alias_match") or 0)
        if total <= 0:
            return None
        reviewed_count = int(mapping_audit.get("reviewed_count") or 0)
        reviewed_coverage_rate = _raw_float(mapping_audit.get("reviewed_coverage_rate"))
        reviewed_coverage_label = (
            f"{math.floor(reviewed_coverage_rate * 100)}% reviewed coverage"
            if reviewed_coverage_rate is not None
            else "reviewed coverage still building"
        )
        topic_label = (
            "filing"
            if topic_key == "issuer_filing_official"
            else "notice"
            if topic_key == "issuer_notice_official"
            else "market"
            if topic_key == "market_breadth_official"
            else topic_key
        )
        return (
            f"{topic_label} has {total} fast-path confirmations pending "
            f"(exact {exact} / alias {alias}) with {reviewed_count} rows already reviewed, "
            f"so it is the cheapest reviewed-coverage lift before weaker bridge work."
            if reviewed_count > 0
            else f"{topic_label} has {total} fast-path confirmations pending "
            f"(exact {exact} / alias {alias}), so it is the cheapest reviewed-coverage lift before weaker bridge work."
        ) + f" Current audit window is at {reviewed_coverage_label}."

    if (
        issuer_clear_visible_count > 0
        and not fast_path_top
        and issuer_clear_fast_path_confirmed_count >= issuer_clear_visible_count
    ):
        current_focus = "issuer_clear_scope_complete"
        reason = (
            f"Scoped issuer-clear official audit is complete: confirmed {issuer_clear_fast_path_confirmed_count}/{issuer_clear_visible_count}. "
            "Remaining review backlog is outside the narrowed official 90% target."
        )
    elif fast_path_top and issuer_clear_visible_count > 0:
        current_focus = "fast_path_audit_first"
        reason = _fast_path_reason(fast_path_top) or (
            "Issuer-clear official rows already have direct exact/alias mapping and offer the cheapest reviewed-coverage lift."
        )
    elif reviewed_coverage_rate is None or reviewed_coverage_rate < 0.5:
        current_focus = "review_queue_first"
        reason = "Reviewed coverage is still too low, so more operator audit is needed before the 90% match target means much."
    elif audited_match_rate is None or audited_match_rate < target_match_rate:
        current_focus = "raise_match_rate"
        reason = (
            f"{str(best_audited.get('suggestion_type') or '').strip() or 'review work'} has been the strongest audited-match lever so far."
            if best_audited
            else "Audited match is still below target, so focus on resolving rejected or weak mappings first."
        )
    elif latest_blocked_taxonomy > 0:
        current_focus = "reduce_taxonomy_backlog"
        reason = (
            f"{str(best_taxonomy.get('suggestion_type') or '').strip() or 'taxonomy work'} has reduced taxonomy blockers best in the recent window."
            if best_taxonomy
            else "Match quality is stabilizing, but taxonomy blockers still limit the staged 1500 expansion."
        )
    elif best_ready:
        current_focus = "grow_ready_now"
        reason = f"{str(best_ready.get('suggestion_type') or '').strip() or 'mapping maintenance'} has been the best ready-now growth lever recently."
    else:
        current_focus = "maintain_and_monitor"
        reason = "Current mapping quality and staged readiness are stable enough to monitor while collecting the next review batch."
    if intake_focus == "issuer_filing_source_unavailable":
        next_workbench_label = "Seed issuer_filing_official intake, not more notice review"
    elif current_focus == "fast_path_audit_first":
        next_workbench_label = "Fast-path issuer-clear audit"
    elif current_focus == "issuer_clear_scope_complete":
        next_workbench_label = "Move past notice lane or seed filing intake"
    else:
        next_workbench_label = "Follow the current issuer-clear focus"
    if intake_focus == "issuer_filing_source_unavailable":
        next_workbench_scope = "external_config"
        next_workbench_surface_label = "Outside current research surfaces"
        next_workbench_route = None
    elif current_focus == "fast_path_audit_first":
        next_workbench_scope = "longterm_mapping"
        next_workbench_surface_label = "Long-Term mapping audit"
        next_workbench_route = "/longterm?tab=evidence#longterm-mapping-fast-path-audit"
    elif intake_focus in {"collect_no_issuer_clear", "collect_has_issuer_clear_window_empty", "queue_present_collect_missing", "queue_empty_collect_missing"}:
        next_workbench_scope = "longterm_issues"
        next_workbench_surface_label = "Long-Term issues collect"
        next_workbench_route = "/longterm?tab=issues"
    else:
        next_workbench_scope = "longterm_mapping"
        next_workbench_surface_label = "Long-Term mapping audit"
        next_workbench_route = "/longterm?tab=evidence"
    if intake_focus == "issuer_filing_source_unavailable":
        external_gate_key = "OPENDART_API_KEY"
        external_gate_status = "missing"
        external_gate_label = "Configure OpenDART key"
        external_gate_reason = intake_blocker_label
        external_gate_next_step = intake_next_step
    else:
        external_gate_key = None
        external_gate_status = None
        external_gate_label = None
        external_gate_reason = None
        external_gate_next_step = None

    def _lane_status(
        *,
        topic_key: str,
        readiness: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        topic_bucket = issuer_clear_topic_breakdown.get(topic_key) if isinstance(issuer_clear_topic_breakdown.get(topic_key), dict) else {}
        pending_bucket = fast_path_pending_topic_breakdown.get(topic_key) if isinstance(fast_path_pending_topic_breakdown.get(topic_key), dict) else {}
        confirmed_bucket = fast_path_confirmed_topic_breakdown.get(topic_key) if isinstance(fast_path_confirmed_topic_breakdown.get(topic_key), dict) else {}
        visible_count = int((topic_bucket or {}).get("visible") or 0)
        exact_count = int((topic_bucket or {}).get("exact_code") or 0)
        alias_count = int((topic_bucket or {}).get("alias_match") or 0)
        review_count = int((topic_bucket or {}).get("still_review") or 0)
        pending_count = int((pending_bucket or {}).get("total") or 0)
        confirmed_count = int((confirmed_bucket or {}).get("total") or 0)
        source_name = str((readiness or {}).get("source_name") or "").strip() or None
        source_status = str((readiness or {}).get("status") or "").strip() or None
        source_message = str((readiness or {}).get("message") or "").strip() or None

        if visible_count > 0 and pending_count <= 0 and confirmed_count >= visible_count:
            status = "scope_complete"
            reason = f"{_topic_label(topic_key)} lane is already confirmed in the narrowed issuer-clear official window ({confirmed_count}/{visible_count})."
            next_step = "Move to the next official lane or seed new issuer-clear intake."
        elif source_status == "missing_api_key":
            status = "source_blocked"
            reason = f"{_topic_label(topic_key)} lane cannot seed issuer-clear official intake until {source_name or 'the official source'} is configured."
            if source_message:
                reason = f"{reason} {source_message}".strip()
            next_step = "Configure the missing official source, then rerun scoped collect or weekly sync."
        elif visible_count > 0 and pending_count > 0:
            status = "audit_pending"
            reason = f"{_topic_label(topic_key)} lane still has {pending_count} fast-path issuer-clear rows waiting for audit."
            next_step = "Audit the visible issuer-clear rows before widening intake."
        elif visible_count > 0:
            status = "visible"
            reason = f"{_topic_label(topic_key)} lane has issuer-clear official rows visible in the current audit window."
            next_step = "Audit or promote the visible issuer-clear rows."
        elif source_status == "ready":
            status = "ready_to_seed"
            reason = f"{_topic_label(topic_key)} lane source is ready, but no issuer-clear official rows are visible yet."
            next_step = "Run scoped collect on explicit codes or weekly sync to seed this lane."
        else:
            status = "unseeded"
            reason = f"{_topic_label(topic_key)} lane has no visible issuer-clear official rows yet."
            next_step = "Collect issuer-clear official rows for this lane first."

        return {
            "topic_key": topic_key,
            "topic_label": _topic_label(topic_key),
            "status": status,
            "visible_count": visible_count,
            "exact_count": exact_count,
            "alias_count": alias_count,
            "review_count": review_count,
            "pending_count": pending_count,
            "confirmed_count": confirmed_count,
            "source_name": source_name,
            "source_status": source_status,
            "reason": reason,
            "next_step": next_step,
        }

    lane_statuses = [
        _lane_status(topic_key="issuer_notice_official", readiness=source_readiness.get("kind_exchange_disclosures") if isinstance(source_readiness.get("kind_exchange_disclosures"), dict) else None),
        _lane_status(topic_key="issuer_filing_official", readiness=opendart_readiness if isinstance(opendart_readiness, dict) else None),
    ]

    return {
        "current_focus": current_focus,
        "current_focus_reason": reason,
        "intake_focus": intake_focus,
        "intake_focus_label": intake_focus_label,
        "intake_reason": intake_reason,
        "intake_blocker_label": intake_blocker_label,
        "intake_next_step": intake_next_step,
        "next_workbench_label": next_workbench_label,
        "next_workbench_scope": next_workbench_scope,
        "next_workbench_surface_label": next_workbench_surface_label,
        "next_workbench_route": next_workbench_route,
        "external_gate_key": external_gate_key,
        "external_gate_status": external_gate_status,
        "external_gate_label": external_gate_label,
        "external_gate_reason": external_gate_reason,
        "external_gate_next_step": external_gate_next_step,
        "lane_statuses": lane_statuses,
        "fast_path_audit_focus": _fast_path_focus(fast_path_top),
        "fast_path_audit_reason": _fast_path_reason(fast_path_top),
        "best_ready_now_lever": _compact(best_ready, "ready_now_delta_sum"),
        "best_taxonomy_reducer": _compact(best_taxonomy, "blocked_taxonomy_delta_sum"),
        "best_audited_gain_lever": _compact(best_audited, "audited_match_rate_delta_avg"),
    }


def _normalize_pipeline_breakdown_rows(rows: Any) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    if not isinstance(rows, list):
        return normalized
    for row in rows:
        if not isinstance(row, dict):
            continue
        pipeline_key = str(row.get("pipeline_key") or "").strip()
        if not pipeline_key:
            continue
        total_count = max(0, int(row.get("total_count") or 0))
        reviewed_count = max(0, int(row.get("reviewed_count") or 0))
        confirmed_count = max(0, int(row.get("confirmed_count") or 0))
        rejected_count = max(0, int(row.get("rejected_count") or 0))
        needs_taxonomy_update_count = max(0, int(row.get("needs_taxonomy_update_count") or 0))
        normalized.append(
            {
                "pipeline_key": pipeline_key,
                "collector_mode": str(row.get("collector_mode") or "unknown_collect").strip() or "unknown_collect",
                "classifier_mode": str(row.get("classifier_mode") or "unclassified").strip() or "unclassified",
                "total_count": total_count,
                "reviewed_count": reviewed_count,
                "confirmed_count": confirmed_count,
                "rejected_count": rejected_count,
                "needs_taxonomy_update_count": needs_taxonomy_update_count,
                "audited_match_rate": round(_raw_float(row.get("audited_match_rate")), 3) if _raw_float(row.get("audited_match_rate")) is not None else None,
                "reviewed_coverage_rate": round(_raw_float(row.get("reviewed_coverage_rate")) if row.get("reviewed_coverage_rate") is not None else (reviewed_count / total_count if total_count else 0.0), 3) if total_count else None,
                "rejection_rate": round(_raw_float(row.get("rejection_rate")) if row.get("rejection_rate") is not None else (rejected_count / reviewed_count if reviewed_count else 0.0), 3) if reviewed_count else None,
                "taxonomy_update_rate": round(_raw_float(row.get("taxonomy_update_rate")) if row.get("taxonomy_update_rate") is not None else (needs_taxonomy_update_count / reviewed_count if reviewed_count else 0.0), 3) if reviewed_count else None,
            }
        )
    return normalized


def _pipeline_fit_status(
    reviewed_count: int,
    unreviewed_count: int,
    audited_match_rate: float | None,
    rejection_rate: float | None,
    taxonomy_update_rate: float | None,
) -> str:
    if reviewed_count == 0 and unreviewed_count > 0:
        return "under_review"
    if reviewed_count > 0 and taxonomy_update_rate is not None and taxonomy_update_rate >= 0.35:
        return "taxonomy_heavy"
    if reviewed_count > 0 and rejection_rate is not None and rejection_rate >= 0.35:
        return "needs_review"
    if reviewed_count > 0 and (audited_match_rate or 0.0) >= 0.7 and (rejection_rate or 0.0) <= 0.2:
        return "trusted"
    return "watch"


def _pipeline_priority_score(
    *,
    current_focus: str,
    total_count: int,
    reviewed_count: int,
    confirmed_count: int,
    rejected_count: int,
    needs_taxonomy_update_count: int,
    unreviewed_count: int,
    audited_match_rate: float | None,
) -> int:
    if current_focus == "review_queue_first":
        return (unreviewed_count * 100) + (total_count * 10) + reviewed_count - (rejected_count * 20) - (needs_taxonomy_update_count * 10)
    if current_focus == "issuer_clear_scope_complete":
        return (confirmed_count * 100) + (reviewed_count * 20) - (rejected_count * 20) - (needs_taxonomy_update_count * 10)
    if current_focus == "raise_match_rate":
        return int(round((audited_match_rate or 0.0) * 1000)) + (reviewed_count * 25) + (confirmed_count * 10) - (rejected_count * 30) - (needs_taxonomy_update_count * 15)
    if current_focus == "reduce_taxonomy_backlog":
        return (needs_taxonomy_update_count * 100) + (unreviewed_count * 10) + total_count - (rejected_count * 10)
    if current_focus == "grow_ready_now":
        return (confirmed_count * 80) + int(round((audited_match_rate or 0.0) * 300)) + (reviewed_count * 5) - (needs_taxonomy_update_count * 10) - (rejected_count * 15)
    return int(round((audited_match_rate or 0.0) * 500)) + (reviewed_count * 10) - (rejected_count * 10) - (needs_taxonomy_update_count * 5)


def _enrich_pipeline_rows(
    rows: list[dict[str, Any]],
    *,
    current_focus: str,
    include_snapshot_meta: bool = False,
) -> list[dict[str, Any]]:
    pipeline_rows: list[dict[str, Any]] = []
    for row in rows:
        pipeline_key = str(row.get("pipeline_key") or "").strip()
        if not pipeline_key:
            continue
        collector_mode = str(row.get("collector_mode") or "unknown_collect").strip() or "unknown_collect"
        classifier_mode = str(row.get("classifier_mode") or "unclassified").strip() or "unclassified"
        total_count = max(0, int(row.get("total_count") or 0))
        reviewed_count = max(0, int(row.get("reviewed_count") or 0))
        confirmed_count = max(0, int(row.get("confirmed_count") or 0))
        rejected_count = max(0, int(row.get("rejected_count") or 0))
        needs_taxonomy_update_count = max(0, int(row.get("needs_taxonomy_update_count") or 0))
        unreviewed_count = max(0, int(row.get("unreviewed_count") if row.get("unreviewed_count") is not None else total_count - reviewed_count))
        audited_match_rate = _raw_float(row.get("audited_match_rate"))
        reviewed_coverage_rate = round(_raw_float(row.get("reviewed_coverage_rate")) if row.get("reviewed_coverage_rate") is not None else (reviewed_count / total_count if total_count else 0.0), 3) if total_count else None
        rejection_rate = round(_raw_float(row.get("rejection_rate")) if row.get("rejection_rate") is not None else (rejected_count / reviewed_count if reviewed_count else 0.0), 3) if reviewed_count else None
        taxonomy_update_rate = round(_raw_float(row.get("taxonomy_update_rate")) if row.get("taxonomy_update_rate") is not None else (needs_taxonomy_update_count / reviewed_count if reviewed_count else 0.0), 3) if reviewed_count else None
        fit_status = str(row.get("fit_status") or _pipeline_fit_status(reviewed_count, unreviewed_count, audited_match_rate, rejection_rate, taxonomy_update_rate)).strip() or "watch"
        priority_score = int(
            row.get("priority_score")
            if row.get("priority_score") is not None
            else _pipeline_priority_score(
                current_focus=current_focus,
                total_count=total_count,
                reviewed_count=reviewed_count,
                confirmed_count=confirmed_count,
                rejected_count=rejected_count,
                needs_taxonomy_update_count=needs_taxonomy_update_count,
                unreviewed_count=unreviewed_count,
                audited_match_rate=audited_match_rate,
            )
        )
        enriched = {
            "pipeline_key": pipeline_key,
            "collector_mode": collector_mode,
            "classifier_mode": classifier_mode,
            "total_count": total_count,
            "reviewed_count": reviewed_count,
            "unreviewed_count": unreviewed_count,
            "confirmed_count": confirmed_count,
            "rejected_count": rejected_count,
            "needs_taxonomy_update_count": needs_taxonomy_update_count,
            "audited_match_rate": round(audited_match_rate, 3) if audited_match_rate is not None else None,
            "reviewed_coverage_rate": reviewed_coverage_rate,
            "rejection_rate": rejection_rate,
            "taxonomy_update_rate": taxonomy_update_rate,
            "fit_status": fit_status,
            "priority_score": priority_score,
        }
        if include_snapshot_meta:
            enriched["week_count"] = max(0, int(row.get("week_count") or 0))
            enriched["latest_snapshot_at"] = str(row.get("latest_snapshot_at") or "").strip() or None
        pipeline_rows.append(enriched)
    return pipeline_rows


def _best_pipeline_key(
    candidates: list[dict[str, Any]],
    key_fn,
    *,
    require_positive: callable | None = None,
) -> str | None:
    scoped = candidates
    if require_positive is not None:
        scoped = [row for row in candidates if require_positive(row)]
    if not scoped:
        return None
    ordered = sorted(scoped, key=key_fn)
    return str(ordered[0].get("pipeline_key") or "").strip() or None


def _operator_pipeline_recommended_reason(current_focus: str) -> str:
    if current_focus == "review_queue_first":
        return "Review the pipeline with the largest unresolved queue first so 90% match is not distorted by thin operator coverage."
    if current_focus == "issuer_clear_scope_complete":
        return "The narrowed issuer-clear official scope is already closed, so keep that lane stable and treat the remaining queue as broader backlog outside the official 90% target."
    if current_focus == "raise_match_rate":
        return "Reuse the most reliable reviewed pipeline first while audited match is still below the 90% target."
    if current_focus == "reduce_taxonomy_backlog":
        return "Work the pipeline that is generating the heaviest taxonomy-update pressure before widening the next 1500 batch."
    if current_focus == "grow_ready_now":
        return "Lean on the pipeline that is already converting reviewed items into confirmed names with the least review drag."
    return "Keep the most stable reviewed pipeline as the default path while the rest are monitored for drift."


def _build_operator_pipeline_summary(
    mapping_audit: dict[str, Any] | None,
    action_summary: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    if not isinstance(mapping_audit, dict):
        return None
    rows = _normalize_pipeline_breakdown_rows(mapping_audit.get("pipeline_breakdown"))
    if not rows:
        return None

    current_focus = str((action_summary or {}).get("current_focus") or "maintain_and_monitor").strip() or "maintain_and_monitor"
    pipeline_rows = _enrich_pipeline_rows(rows, current_focus=current_focus)
    if not pipeline_rows:
        return None

    best_match_pipeline_key = _best_pipeline_key(
        pipeline_rows,
        lambda row: (
            -float(_raw_float(row.get("audited_match_rate")) or 0.0),
            -int(row.get("reviewed_count") or 0),
            str(row.get("pipeline_key") or ""),
        ),
        require_positive=lambda row: int(row.get("reviewed_count") or 0) > 0,
    )
    most_reviewed_pipeline_key = _best_pipeline_key(
        pipeline_rows,
        lambda row: (
            -int(row.get("reviewed_count") or 0),
            -int(row.get("total_count") or 0),
            str(row.get("pipeline_key") or ""),
        ),
        require_positive=lambda row: int(row.get("reviewed_count") or 0) > 0,
    )
    highest_review_debt_pipeline_key = _best_pipeline_key(
        pipeline_rows,
        lambda row: (
            -int(row.get("unreviewed_count") or 0),
            -int(row.get("total_count") or 0),
            str(row.get("pipeline_key") or ""),
        ),
        require_positive=lambda row: int(row.get("unreviewed_count") or 0) > 0,
    )
    highest_taxonomy_pressure_pipeline_key = _best_pipeline_key(
        pipeline_rows,
        lambda row: (
            -int(row.get("needs_taxonomy_update_count") or 0),
            -float(_raw_float(row.get("taxonomy_update_rate")) or 0.0),
            str(row.get("pipeline_key") or ""),
        ),
        require_positive=lambda row: int(row.get("needs_taxonomy_update_count") or 0) > 0,
    )

    recommended_row = sorted(
        pipeline_rows,
        key=lambda row: (
            -int(row.get("priority_score") or 0),
            -int(row.get("reviewed_count") or 0),
            -float(_raw_float(row.get("audited_match_rate")) or 0.0),
            str(row.get("pipeline_key") or ""),
        ),
    )[0]
    recommended_pipeline_key = str(recommended_row.get("pipeline_key") or "").strip() or None
    recommended_pipeline_status = str(recommended_row.get("fit_status") or "watch")

    return {
        "current_focus": current_focus,
        "pipeline_count": len(pipeline_rows),
        "recommended_pipeline_key": recommended_pipeline_key,
        "recommended_pipeline_status": recommended_pipeline_status,
        "recommended_reason": _operator_pipeline_recommended_reason(current_focus),
        "best_match_pipeline_key": best_match_pipeline_key,
        "most_reviewed_pipeline_key": most_reviewed_pipeline_key,
        "highest_review_debt_pipeline_key": highest_review_debt_pipeline_key,
        "highest_taxonomy_pressure_pipeline_key": highest_taxonomy_pressure_pipeline_key,
        "pipelines": pipeline_rows,
    }


def _build_operator_weekly_pipeline_leaderboard(
    mapping_audit_history: list[dict[str, Any]] | None,
    mapping_audit: dict[str, Any] | None,
    pipeline_summary: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    current_focus = str((pipeline_summary or {}).get("current_focus") or "maintain_and_monitor").strip() or "maintain_and_monitor"
    history_rows = [row for row in (mapping_audit_history or []) if isinstance(row, dict)]
    latest_snapshot_by_week: dict[str, dict[str, Any]] = {}

    for entry in history_rows:
        week_key = _history_week_key(entry.get("captured_at"))
        pipeline_rows = _normalize_pipeline_breakdown_rows(entry.get("pipeline_breakdown"))
        if not week_key or not pipeline_rows:
            continue
        existing = latest_snapshot_by_week.get(week_key)
        captured_at = str(entry.get("captured_at") or "").strip() or None
        if existing is None or str(existing.get("captured_at") or "") < str(captured_at or ""):
            latest_snapshot_by_week[week_key] = {
                "week_key": week_key,
                "captured_at": captured_at,
                "pipeline_breakdown": pipeline_rows,
            }

    snapshot_rows = list(latest_snapshot_by_week.values())
    if not snapshot_rows:
        current_rows = _normalize_pipeline_breakdown_rows((mapping_audit or {}).get("pipeline_breakdown"))
        if current_rows:
            snapshot_rows = [
                {
                    "week_key": "current",
                    "captured_at": str((mapping_audit or {}).get("latest_snapshot_at") or "").strip() or None,
                    "pipeline_breakdown": current_rows,
                }
            ]
    if not snapshot_rows:
        return None

    buckets: dict[str, dict[str, Any]] = {}
    for snapshot in snapshot_rows:
        captured_at = str(snapshot.get("captured_at") or "").strip() or None
        for row in _normalize_pipeline_breakdown_rows(snapshot.get("pipeline_breakdown")):
            pipeline_key = str(row.get("pipeline_key") or "").strip()
            if not pipeline_key:
                continue
            bucket = buckets.get(pipeline_key)
            if bucket is None:
                bucket = {
                    "pipeline_key": pipeline_key,
                    "collector_mode": str(row.get("collector_mode") or "unknown_collect").strip() or "unknown_collect",
                    "classifier_mode": str(row.get("classifier_mode") or "unclassified").strip() or "unclassified",
                    "week_count": 0,
                    "latest_snapshot_at": None,
                    "total_count_sum": 0,
                    "reviewed_count_sum": 0,
                    "confirmed_count_sum": 0,
                    "rejected_count_sum": 0,
                    "needs_taxonomy_update_count_sum": 0,
                    "audited_match_rate_values": [],
                }
                buckets[pipeline_key] = bucket
            if captured_at and (bucket["latest_snapshot_at"] is None or str(bucket["latest_snapshot_at"]) < captured_at):
                bucket["latest_snapshot_at"] = captured_at
            bucket["week_count"] += 1
            bucket["total_count_sum"] += int(row.get("total_count") or 0)
            bucket["reviewed_count_sum"] += int(row.get("reviewed_count") or 0)
            bucket["confirmed_count_sum"] += int(row.get("confirmed_count") or 0)
            bucket["rejected_count_sum"] += int(row.get("rejected_count") or 0)
            bucket["needs_taxonomy_update_count_sum"] += int(row.get("needs_taxonomy_update_count") or 0)
            audited = _raw_float(row.get("audited_match_rate"))
            if audited is not None:
                bucket["audited_match_rate_values"].append(audited)

    aggregated_rows: list[dict[str, Any]] = []
    for bucket in buckets.values():
        total_count_sum = int(bucket.get("total_count_sum") or 0)
        reviewed_count_sum = int(bucket.get("reviewed_count_sum") or 0)
        confirmed_count_sum = int(bucket.get("confirmed_count_sum") or 0)
        rejected_count_sum = int(bucket.get("rejected_count_sum") or 0)
        needs_taxonomy_update_count_sum = int(bucket.get("needs_taxonomy_update_count_sum") or 0)
        week_count = max(1, int(bucket.get("week_count") or 0))
        audited_values = bucket.pop("audited_match_rate_values", [])
        avg_audited_match_rate = round(sum(audited_values) / len(audited_values), 3) if audited_values else None
        avg_total_count = round(total_count_sum / week_count, 2)
        avg_reviewed_count = round(reviewed_count_sum / week_count, 2)
        avg_unreviewed_count = round(max(0, total_count_sum - reviewed_count_sum) / week_count, 2)
        reviewed_coverage_rate = round(reviewed_count_sum / total_count_sum, 3) if total_count_sum else None
        rejection_rate = round(rejected_count_sum / reviewed_count_sum, 3) if reviewed_count_sum else None
        taxonomy_update_rate = round(needs_taxonomy_update_count_sum / reviewed_count_sum, 3) if reviewed_count_sum else None
        fit_status = _pipeline_fit_status(
            reviewed_count_sum,
            int(round(avg_unreviewed_count)),
            avg_audited_match_rate,
            rejection_rate,
            taxonomy_update_rate,
        )
        priority_score = _pipeline_priority_score(
            current_focus=current_focus,
            total_count=int(round(avg_total_count)),
            reviewed_count=int(round(avg_reviewed_count)),
            confirmed_count=confirmed_count_sum,
            rejected_count=rejected_count_sum,
            needs_taxonomy_update_count=needs_taxonomy_update_count_sum,
            unreviewed_count=int(round(avg_unreviewed_count)),
            audited_match_rate=avg_audited_match_rate,
        )
        aggregated_rows.append(
            {
                **bucket,
                "avg_total_count": avg_total_count,
                "avg_reviewed_count": avg_reviewed_count,
                "avg_unreviewed_count": avg_unreviewed_count,
                "confirmed_count_sum": confirmed_count_sum,
                "rejected_count_sum": rejected_count_sum,
                "needs_taxonomy_update_count_sum": needs_taxonomy_update_count_sum,
                "avg_audited_match_rate": avg_audited_match_rate,
                "reviewed_coverage_rate": reviewed_coverage_rate,
                "rejection_rate": rejection_rate,
                "taxonomy_update_rate": taxonomy_update_rate,
                "fit_status": fit_status,
                "priority_score": priority_score,
            }
        )

    if not aggregated_rows:
        return None

    best_match_pipeline_key = _best_pipeline_key(
        aggregated_rows,
        lambda row: (
            -float(_raw_float(row.get("avg_audited_match_rate")) or 0.0),
            -float(_raw_float(row.get("avg_reviewed_count")) or 0.0),
            str(row.get("pipeline_key") or ""),
        ),
        require_positive=lambda row: float(_raw_float(row.get("avg_reviewed_count")) or 0.0) > 0,
    )
    highest_coverage_pipeline_key = _best_pipeline_key(
        aggregated_rows,
        lambda row: (
            -float(_raw_float(row.get("reviewed_coverage_rate")) or 0.0),
            -float(_raw_float(row.get("avg_total_count")) or 0.0),
            str(row.get("pipeline_key") or ""),
        ),
        require_positive=lambda row: float(_raw_float(row.get("avg_total_count")) or 0.0) > 0,
    )
    highest_review_debt_pipeline_key = _best_pipeline_key(
        aggregated_rows,
        lambda row: (
            -float(_raw_float(row.get("avg_unreviewed_count")) or 0.0),
            -float(_raw_float(row.get("avg_total_count")) or 0.0),
            str(row.get("pipeline_key") or ""),
        ),
        require_positive=lambda row: float(_raw_float(row.get("avg_unreviewed_count")) or 0.0) > 0,
    )
    highest_taxonomy_pressure_pipeline_key = _best_pipeline_key(
        aggregated_rows,
        lambda row: (
            -int(row.get("needs_taxonomy_update_count_sum") or 0),
            -float(_raw_float(row.get("taxonomy_update_rate")) or 0.0),
            str(row.get("pipeline_key") or ""),
        ),
        require_positive=lambda row: int(row.get("needs_taxonomy_update_count_sum") or 0) > 0,
    )
    recommended_row = sorted(
        aggregated_rows,
        key=lambda row: (
            -int(row.get("priority_score") or 0),
            -float(_raw_float(row.get("avg_reviewed_count")) or 0.0),
            -float(_raw_float(row.get("avg_audited_match_rate")) or 0.0),
            str(row.get("pipeline_key") or ""),
        ),
    )[0]

    return {
        "current_focus": current_focus,
        "tracked_week_count": len(snapshot_rows),
        "pipeline_count": len(aggregated_rows),
        "recommended_pipeline_key": str(recommended_row.get("pipeline_key") or "").strip() or None,
        "recommended_pipeline_status": str(recommended_row.get("fit_status") or "watch"),
        "recommended_reason": _operator_pipeline_recommended_reason(current_focus),
        "best_match_pipeline_key": best_match_pipeline_key,
        "highest_coverage_pipeline_key": highest_coverage_pipeline_key,
        "highest_review_debt_pipeline_key": highest_review_debt_pipeline_key,
        "highest_taxonomy_pressure_pipeline_key": highest_taxonomy_pressure_pipeline_key,
        "pipelines": aggregated_rows,
    }


def _build_operator_weekly_pipeline_combo_leaderboard(
    mapping_audit_history: list[dict[str, Any]] | None,
    current_snapshot: dict[str, Any] | None,
    combo_leaderboard: dict[str, Any] | None,
    pipeline_leaderboard: dict[str, Any] | None,
    calibration_rollup: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    current_focus = str((pipeline_leaderboard or {}).get("current_focus") or "maintain_and_monitor").strip() or "maintain_and_monitor"
    timeline = [row for row in (mapping_audit_history or []) if isinstance(row, dict)]
    if isinstance(current_snapshot, dict):
        timeline = [*timeline, current_snapshot]

    latest_snapshot_by_week: dict[str, dict[str, Any]] = {}
    for entry in timeline:
        week_key = _history_week_key(entry.get("captured_at"))
        combo_key = str(entry.get("playbook_combo_key") or "").strip() or None
        playbook_status = str(entry.get("playbook_status") or "").strip() or None
        pipeline_rows = _normalize_pipeline_breakdown_rows(entry.get("pipeline_breakdown"))
        if not week_key or not combo_key or not pipeline_rows:
            continue
        existing = latest_snapshot_by_week.get(week_key)
        captured_at = str(entry.get("captured_at") or "").strip() or None
        if existing is None or str(existing.get("captured_at") or "") < str(captured_at or ""):
            latest_snapshot_by_week[week_key] = {
                "week_key": week_key,
                "captured_at": captured_at,
                "combo_key": combo_key,
                "playbook_status": playbook_status,
                "pipeline_breakdown": pipeline_rows,
            }

    snapshots = list(latest_snapshot_by_week.values())
    if not snapshots:
        return None

    combo_rows = (
        combo_leaderboard.get("combos")
        if isinstance(combo_leaderboard, dict) and isinstance(combo_leaderboard.get("combos"), list)
        else []
    )
    combo_by_key = {
        str(row.get("combo_key") or "").strip(): row
        for row in combo_rows
        if isinstance(row, dict) and str(row.get("combo_key") or "").strip()
    }
    calibration_rows = (
        calibration_rollup.get("pairs")
        if isinstance(calibration_rollup, dict) and isinstance(calibration_rollup.get("pairs"), list)
        else []
    )
    pair_calibration_by_key = {
        str(row.get("combo_pipeline_key") or "").strip(): row
        for row in calibration_rows
        if isinstance(row, dict) and str(row.get("combo_pipeline_key") or "").strip()
    }

    buckets: dict[str, dict[str, Any]] = {}
    for snapshot in snapshots:
        combo_key = str(snapshot.get("combo_key") or "").strip()
        playbook_status = str(snapshot.get("playbook_status") or "").strip() or None
        captured_at = str(snapshot.get("captured_at") or "").strip() or None
        combo_meta = combo_by_key.get(combo_key, {})
        for row in _normalize_pipeline_breakdown_rows(snapshot.get("pipeline_breakdown")):
            pipeline_key = str(row.get("pipeline_key") or "").strip()
            if not pipeline_key:
                continue
            combo_pipeline_key = f"{combo_key} -> {pipeline_key}"
            bucket = buckets.get(combo_pipeline_key)
            if bucket is None:
                bucket = {
                    "combo_pipeline_key": combo_pipeline_key,
                    "combo_key": combo_key,
                    "playbook_status": playbook_status,
                    "pipeline_key": pipeline_key,
                    "collector_mode": str(row.get("collector_mode") or "unknown_collect").strip() or "unknown_collect",
                    "classifier_mode": str(row.get("classifier_mode") or "unclassified").strip() or "unclassified",
                    "week_count": 0,
                    "latest_snapshot_at": None,
                    "total_count_sum": 0,
                    "reviewed_count_sum": 0,
                    "confirmed_count_sum": 0,
                    "rejected_count_sum": 0,
                    "needs_taxonomy_update_count_sum": 0,
                    "audited_match_rate_values": [],
                    "combo_calibration_status": str(combo_meta.get("latest_calibration_status") or "").strip() or None,
                    "combo_calibration_score": int(combo_meta.get("calibration_score") or 0),
                    "suggestion_type": str(combo_meta.get("suggestion_type") or "").strip() or None,
                    "batch_key": str(combo_meta.get("batch_key") or "").strip() or None,
                    "combo_ready_now_delta_sum": int(combo_meta.get("ready_now_delta_sum") or 0),
                    "combo_blocked_taxonomy_delta_sum": int(combo_meta.get("blocked_taxonomy_delta_sum") or 0),
                    "combo_audited_match_rate_delta_avg": _raw_float(combo_meta.get("audited_match_rate_delta_avg")),
                    "combo_activity_count": int(combo_meta.get("activity_count") or 0),
                }
                buckets[combo_pipeline_key] = bucket
            if captured_at and (bucket["latest_snapshot_at"] is None or str(bucket["latest_snapshot_at"]) < captured_at):
                bucket["latest_snapshot_at"] = captured_at
                bucket["playbook_status"] = playbook_status
            bucket["week_count"] += 1
            bucket["total_count_sum"] += int(row.get("total_count") or 0)
            bucket["reviewed_count_sum"] += int(row.get("reviewed_count") or 0)
            bucket["confirmed_count_sum"] += int(row.get("confirmed_count") or 0)
            bucket["rejected_count_sum"] += int(row.get("rejected_count") or 0)
            bucket["needs_taxonomy_update_count_sum"] += int(row.get("needs_taxonomy_update_count") or 0)
            audited = _raw_float(row.get("audited_match_rate"))
            if audited is not None:
                bucket["audited_match_rate_values"].append(audited)

    rows: list[dict[str, Any]] = []
    for bucket in buckets.values():
        pair_calibration = pair_calibration_by_key.get(str(bucket.get("combo_pipeline_key") or "").strip(), {})
        week_count = max(1, int(bucket.get("week_count") or 0))
        total_count_sum = int(bucket.get("total_count_sum") or 0)
        reviewed_count_sum = int(bucket.get("reviewed_count_sum") or 0)
        confirmed_count_sum = int(bucket.get("confirmed_count_sum") or 0)
        rejected_count_sum = int(bucket.get("rejected_count_sum") or 0)
        needs_taxonomy_update_count_sum = int(bucket.get("needs_taxonomy_update_count_sum") or 0)
        audited_values = bucket.pop("audited_match_rate_values", [])
        avg_audited_match_rate = round(sum(audited_values) / len(audited_values), 3) if audited_values else None
        avg_total_count = round(total_count_sum / week_count, 2)
        avg_reviewed_count = round(reviewed_count_sum / week_count, 2)
        avg_unreviewed_count = round(max(0, total_count_sum - reviewed_count_sum) / week_count, 2)
        reviewed_coverage_rate = round(reviewed_count_sum / total_count_sum, 3) if total_count_sum else None
        rejection_rate = round(rejected_count_sum / reviewed_count_sum, 3) if reviewed_count_sum else None
        taxonomy_update_rate = round(needs_taxonomy_update_count_sum / reviewed_count_sum, 3) if reviewed_count_sum else None
        fit_status = _pipeline_fit_status(
            reviewed_count_sum,
            int(round(avg_unreviewed_count)),
            avg_audited_match_rate,
            rejection_rate,
            taxonomy_update_rate,
        )
        combo_calibration_score = int(bucket.get("combo_calibration_score") or 0)
        pair_calibration_run_count = int(pair_calibration.get("calibration_run_count") or 0)
        pair_calibration_score = int(pair_calibration.get("calibration_score") or 0)
        pair_calibration_status = str(pair_calibration.get("latest_calibration_status") or "").strip() or None
        combo_calibration_status = str(bucket.get("combo_calibration_status") or "").strip() or None
        effective_pair_calibration_score = pair_calibration_score if pair_calibration_run_count > 0 else combo_calibration_score
        effective_pair_calibration_status = pair_calibration_status if pair_calibration_run_count > 0 else combo_calibration_status
        effective_pair_calibration_source = "pair" if pair_calibration_run_count > 0 else "combo_fallback"
        focus_priority_score = _pipeline_priority_score(
            current_focus=current_focus,
            total_count=int(round(avg_total_count)),
            reviewed_count=int(round(avg_reviewed_count)),
            confirmed_count=confirmed_count_sum,
            rejected_count=rejected_count_sum,
            needs_taxonomy_update_count=needs_taxonomy_update_count_sum,
            unreviewed_count=int(round(avg_unreviewed_count)),
            audited_match_rate=avg_audited_match_rate,
        )
        priority_score = focus_priority_score + (combo_calibration_score * 100) + (effective_pair_calibration_score * 1000)
        rows.append(
            {
                **bucket,
                "avg_total_count": avg_total_count,
                "avg_reviewed_count": avg_reviewed_count,
                "avg_unreviewed_count": avg_unreviewed_count,
                "confirmed_count_sum": confirmed_count_sum,
                "rejected_count_sum": rejected_count_sum,
                "needs_taxonomy_update_count_sum": needs_taxonomy_update_count_sum,
                "avg_audited_match_rate": avg_audited_match_rate,
                "reviewed_coverage_rate": reviewed_coverage_rate,
                "rejection_rate": rejection_rate,
                "taxonomy_update_rate": taxonomy_update_rate,
                "fit_status": fit_status,
                "focus_priority_score": focus_priority_score,
                "priority_score": priority_score,
                "pair_calibration_status": pair_calibration_status,
                "pair_calibration_run_count": pair_calibration_run_count,
                "pair_calibration_score": pair_calibration_score,
                "pair_missing_count": int(pair_calibration.get("pair_missing_count") or 0),
                "effective_calibration_status": effective_pair_calibration_status,
                "effective_calibration_score": effective_pair_calibration_score,
                "effective_calibration_source": effective_pair_calibration_source,
            }
        )

    if not rows:
        return None

    def _best_combo_pipeline_key(candidates: list[dict[str, Any]], key_fn, *, require_positive: callable | None = None) -> str | None:
        scoped = candidates
        if require_positive is not None:
            scoped = [row for row in candidates if require_positive(row)]
        if not scoped:
            return None
        ordered = sorted(scoped, key=key_fn)
        return str(ordered[0].get("combo_pipeline_key") or "").strip() or None

    best_match_combo_pipeline_key = _best_combo_pipeline_key(
        rows,
        lambda row: (
            -(int(row.get("pair_calibration_score") or 0) if int(row.get("pair_calibration_run_count") or 0) > 0 else int(row.get("combo_calibration_score") or 0)),
            -int(row.get("combo_calibration_score") or 0),
            -float(_raw_float(row.get("avg_audited_match_rate")) or 0.0),
            -float(_raw_float(row.get("avg_reviewed_count")) or 0.0),
            str(row.get("combo_pipeline_key") or ""),
        ),
        require_positive=lambda row: float(_raw_float(row.get("avg_reviewed_count")) or 0.0) > 0,
    )
    highest_review_debt_combo_pipeline_key = _best_combo_pipeline_key(
        rows,
        lambda row: (
            -float(_raw_float(row.get("avg_unreviewed_count")) or 0.0),
            -float(_raw_float(row.get("avg_total_count")) or 0.0),
            str(row.get("combo_pipeline_key") or ""),
        ),
        require_positive=lambda row: float(_raw_float(row.get("avg_unreviewed_count")) or 0.0) > 0,
    )
    highest_taxonomy_pressure_combo_pipeline_key = _best_combo_pipeline_key(
        rows,
        lambda row: (
            -int(row.get("needs_taxonomy_update_count_sum") or 0),
            -float(_raw_float(row.get("taxonomy_update_rate")) or 0.0),
            str(row.get("combo_pipeline_key") or ""),
        ),
        require_positive=lambda row: int(row.get("needs_taxonomy_update_count_sum") or 0) > 0,
    )
    best_calibrated_combo_pipeline_key = _best_combo_pipeline_key(
        rows,
        lambda row: (
            -int(row.get("effective_calibration_score") or 0),
            -int(row.get("combo_calibration_score") or 0),
            -float(_raw_float(row.get("avg_audited_match_rate")) or 0.0),
            str(row.get("combo_pipeline_key") or ""),
        ),
    )

    focus_candidate_row = sorted(
        rows,
        key=lambda row: (
            -int(row.get("focus_priority_score") or row.get("priority_score") or 0),
            -int(row.get("effective_calibration_score") or 0),
            -int(row.get("combo_calibration_score") or 0),
            -float(_raw_float(row.get("avg_audited_match_rate")) or 0.0),
            str(row.get("combo_pipeline_key") or ""),
        ),
    )[0]
    calibration_candidate_row = sorted(
        rows,
        key=lambda row: (
            -int(row.get("effective_calibration_score") or 0),
            -int(row.get("pair_calibration_run_count") or 0),
            -float(_raw_float(row.get("avg_audited_match_rate")) or 0.0),
            -float(_raw_float(row.get("reviewed_coverage_rate")) or 0.0),
            -int(row.get("priority_score") or 0),
            str(row.get("combo_pipeline_key") or ""),
        ),
    )[0]

    recommended_row = focus_candidate_row
    selection_mode = "focus_priority"
    selection_reason = "Current focus and pair quality still point to the same operating lane."

    focus_candidate_key = str(focus_candidate_row.get("combo_pipeline_key") or "").strip() or None
    calibration_candidate_key = str(calibration_candidate_row.get("combo_pipeline_key") or "").strip() or None
    focus_effective_score = int(focus_candidate_row.get("effective_calibration_score") or 0)
    calibration_effective_score = int(calibration_candidate_row.get("effective_calibration_score") or 0)
    focus_effective_status = str(focus_candidate_row.get("effective_calibration_status") or "").strip() or None
    calibration_effective_status = str(calibration_candidate_row.get("effective_calibration_status") or "").strip() or None
    focus_pair_run_count = int(focus_candidate_row.get("pair_calibration_run_count") or 0)
    calibration_pair_run_count = int(calibration_candidate_row.get("pair_calibration_run_count") or 0)
    focus_avg_audited = float(_raw_float(focus_candidate_row.get("avg_audited_match_rate")) or 0.0)
    calibration_avg_audited = float(_raw_float(calibration_candidate_row.get("avg_audited_match_rate")) or 0.0)
    focus_weak = focus_effective_status in {"slow", "missed"} or focus_effective_score < 0 or focus_pair_run_count == 0
    calibration_confirmed = calibration_effective_status in {"ahead", "aligned"} and calibration_pair_run_count > 0
    calibration_not_much_worse = calibration_avg_audited >= (focus_avg_audited - 0.1)

    if calibration_candidate_key and focus_candidate_key and calibration_candidate_key != focus_candidate_key:
        if calibration_confirmed and calibration_effective_score > focus_effective_score and calibration_not_much_worse:
            recommended_row = calibration_candidate_row
            selection_mode = "calibration_override"
            selection_reason = (
                f"Focus-first pair {focus_candidate_key} was overridden because {calibration_candidate_key} has stronger confirmed pair calibration."
            )
        elif focus_weak and calibration_effective_score >= 0 and calibration_effective_score > focus_effective_score and calibration_not_much_worse:
            recommended_row = calibration_candidate_row
            selection_mode = "calibration_override"
            selection_reason = (
                f"Focus-first pair {focus_candidate_key} is drifting, so the recommendation moved to the more stable calibrated pair {calibration_candidate_key}."
            )
    elif focus_pair_run_count == 0:
        selection_mode = "calibration_fallback"
        selection_reason = "Pair-level calibration history is still thin, so this recommendation is using combo-level fallback evidence."
    elif focus_effective_status in {"ahead", "aligned"}:
        selection_reason = "Focus-first pair is also supported by recent pair calibration."
    elif focus_effective_status in {"slow", "missed"}:
        selection_reason = "No stronger calibrated alternative exists yet, so the focus-first pair stays active but should be watched closely."
    else:
        selection_reason = "Pair-level calibration history is still building, so this recommendation is still mostly focus-driven."

    if current_focus == "raise_match_rate":
        base_reason = "Start with the combo-pipeline pair that keeps audited-match quality highest without falling out of pair calibration."
    elif current_focus == "reduce_taxonomy_backlog":
        base_reason = "Start with the combo-pipeline pair that repeatedly surfaces taxonomy pressure and stays pair-calibration-safe."
    elif current_focus == "grow_ready_now":
        base_reason = "Start with the combo-pipeline pair that converts reviewed items into ready-now names with the least pair drift."
    elif current_focus == "review_queue_first":
        base_reason = "Start with the combo-pipeline pair carrying the biggest unresolved review load before widening new work."
    else:
        base_reason = "Keep the most stable combo-pipeline pair as the default operating lane while monitoring drift."

    pair_status = str(recommended_row.get("effective_calibration_status") or "").strip()
    if selection_mode == "calibration_override":
        recommended_reason = f"{base_reason} {selection_reason}"
    elif selection_mode == "calibration_fallback":
        recommended_reason = f"{base_reason} {selection_reason}"
    elif pair_status in {"ahead", "aligned"}:
        recommended_reason = f"{base_reason} {selection_reason}"
    elif pair_status in {"slow", "missed"}:
        recommended_reason = f"{base_reason} {selection_reason}"
    else:
        recommended_reason = f"{base_reason} {selection_reason}"

    return {
        "current_focus": current_focus,
        "tracked_week_count": len(snapshots),
        "pair_count": len(rows),
        "recommended_combo_pipeline_key": str(recommended_row.get("combo_pipeline_key") or "").strip() or None,
        "recommended_reason": recommended_reason,
        "selection_mode": selection_mode,
        "selection_reason": selection_reason,
        "calibration_override_applied": selection_mode == "calibration_override",
        "focus_candidate_combo_pipeline_key": focus_candidate_key,
        "calibration_candidate_combo_pipeline_key": calibration_candidate_key,
        "best_match_combo_pipeline_key": best_match_combo_pipeline_key,
        "highest_review_debt_combo_pipeline_key": highest_review_debt_combo_pipeline_key,
        "highest_taxonomy_pressure_combo_pipeline_key": highest_taxonomy_pressure_combo_pipeline_key,
        "best_calibrated_combo_pipeline_key": (
            str(calibration_rollup.get("best_calibrated_combo_pipeline_key") or "").strip()
            if isinstance(calibration_rollup, dict)
            else None
        ) or best_calibrated_combo_pipeline_key,
        "worst_calibrated_combo_pipeline_key": (
            str(calibration_rollup.get("worst_calibrated_combo_pipeline_key") or "").strip()
            if isinstance(calibration_rollup, dict)
            else None
        ) or None,
        "pairs": rows[:8],
    }


def _build_operator_weekly_pipeline_combo_playbook_summary(
    pipeline_combo_leaderboard: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not isinstance(pipeline_combo_leaderboard, dict):
        return None
    pairs = pipeline_combo_leaderboard.get("pairs") if isinstance(pipeline_combo_leaderboard.get("pairs"), list) else []
    pair_rows = [row for row in pairs if isinstance(row, dict)]
    if not pair_rows:
        return None

    recommended_key = str(pipeline_combo_leaderboard.get("recommended_combo_pipeline_key") or "").strip() or None
    row = next((item for item in pair_rows if str(item.get("combo_pipeline_key") or "").strip() == recommended_key), pair_rows[0])
    playbook_status = str(row.get("playbook_status") or "combo_ready").strip() or "combo_ready"
    calibration_status = str(row.get("effective_calibration_status") or row.get("pair_calibration_status") or row.get("combo_calibration_status") or "").strip() or None
    calibration_score = int(row.get("effective_calibration_score") or row.get("pair_calibration_score") or row.get("combo_calibration_score") or 0)
    selection_mode = str(pipeline_combo_leaderboard.get("selection_mode") or "focus_priority").strip() or "focus_priority"
    selection_reason = str(pipeline_combo_leaderboard.get("selection_reason") or "").strip()
    focus_candidate_combo_pipeline_key = str(pipeline_combo_leaderboard.get("focus_candidate_combo_pipeline_key") or "").strip() or None
    calibration_candidate_combo_pipeline_key = (
        str(pipeline_combo_leaderboard.get("calibration_candidate_combo_pipeline_key") or "").strip() or None
    )
    calibration_override_applied = bool(pipeline_combo_leaderboard.get("calibration_override_applied"))

    if calibration_status in {"ahead", "aligned"}:
        calibration_note = f"Recent combo calibration is {calibration_status}, so this pair is still in-bounds."
    elif calibration_status == "slow":
        calibration_note = "Recent combo calibration is slow, so keep this pair but trim scope until the next checkpoint catches up."
    elif calibration_status == "missed":
        calibration_note = "Recent combo calibration is missed, so use this pair cautiously until the next checkpoint improves."
    else:
        calibration_note = "This pair still needs more calibration history, so use it as a research-first default only."

    if selection_mode == "calibration_override" and focus_candidate_combo_pipeline_key:
        calibration_note = f"{selection_reason} {calibration_note}"
    elif selection_mode == "calibration_fallback":
        calibration_note = f"{selection_reason} {calibration_note}"

    combo_audited_delta = _raw_float(row.get("combo_audited_match_rate_delta_avg"))
    combo_audited_delta_label = f"{round((combo_audited_delta or 0.0) * 100)}%" if combo_audited_delta is not None else "--"
    first_step = f"Start from {str(row.get('combo_key') or '--')} with {str(row.get('pipeline_key') or '--')} as the default collect/classify lane."
    if selection_mode == "calibration_override" and focus_candidate_combo_pipeline_key:
        first_step = (
            f"Start from calibrated pair {str(row.get('combo_pipeline_key') or '--')} even though the focus-first candidate was {focus_candidate_combo_pipeline_key}."
        )
    elif selection_mode == "calibration_fallback":
        first_step = f"Start from {str(row.get('combo_pipeline_key') or '--')} as a combo-fallback default until pair-level history is deeper."

    playbook_steps = [
        first_step,
        f"Expect pipeline quality around audited {round((_raw_float(row.get('avg_audited_match_rate')) or 0.0) * 100)}% / coverage {round((_raw_float(row.get('reviewed_coverage_rate')) or 0.0) * 100)}% while review debt stays near {row.get('avg_unreviewed_count')}.",
        f"Use combo effect as the outer expectation: ready {int(row.get('combo_ready_now_delta_sum') or 0)} / taxonomy {int(row.get('combo_blocked_taxonomy_delta_sum') or 0)} / audited delta {combo_audited_delta_label}.",
    ]

    return {
        "current_focus": str(pipeline_combo_leaderboard.get("current_focus") or "maintain_and_monitor"),
        "playbook_status": playbook_status,
        "recommended_combo_pipeline_key": str(row.get("combo_pipeline_key") or "").strip() or None,
        "recommended_reason": str(pipeline_combo_leaderboard.get("recommended_reason") or "").strip(),
        "selection_mode": selection_mode,
        "selection_reason": selection_reason,
        "calibration_override_applied": calibration_override_applied,
        "focus_candidate_combo_pipeline_key": focus_candidate_combo_pipeline_key,
        "calibration_candidate_combo_pipeline_key": calibration_candidate_combo_pipeline_key,
        "calibration_status": calibration_status,
        "calibration_score": calibration_score,
        "calibration_note": calibration_note,
        "target_combo_key": str(row.get("combo_key") or "").strip() or None,
        "target_suggestion_type": str(row.get("suggestion_type") or "").strip() or None,
        "target_batch_key": str(row.get("batch_key") or "").strip() or None,
        "target_pipeline_key": str(row.get("pipeline_key") or "").strip() or None,
        "target_collector_mode": str(row.get("collector_mode") or "").strip() or None,
        "target_classifier_mode": str(row.get("classifier_mode") or "").strip() or None,
        "expected_ready_now_delta_per_week": int(row.get("combo_ready_now_delta_sum") or 0),
        "expected_blocked_taxonomy_delta_per_week": int(row.get("combo_blocked_taxonomy_delta_sum") or 0),
        "expected_audited_match_rate_delta_avg": _raw_float(row.get("combo_audited_match_rate_delta_avg")),
        "expected_pipeline_audited_match_rate": _raw_float(row.get("avg_audited_match_rate")),
        "expected_pipeline_reviewed_coverage_rate": _raw_float(row.get("reviewed_coverage_rate")),
        "expected_pipeline_rejection_rate": _raw_float(row.get("rejection_rate")),
        "expected_pipeline_taxonomy_update_rate": _raw_float(row.get("taxonomy_update_rate")),
        "expected_pipeline_unreviewed_load": _raw_float(row.get("avg_unreviewed_count")),
        "playbook_steps": playbook_steps,
    }


def _build_operator_workloop_summary(
    action_summary: dict[str, Any] | None,
    phase1500: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not isinstance(action_summary, dict):
        return None

    phase1500 = phase1500 if isinstance(phase1500, dict) else {}
    current_focus = str(action_summary.get("current_focus") or "maintain_and_monitor").strip() or "maintain_and_monitor"
    current_focus_reason = str(action_summary.get("current_focus_reason") or "").strip()
    recommended_batch_key = str(phase1500.get("recommended_batch_key") or "monitor").strip() or "monitor"
    recommended_batch_reason = (
        str(phase1500.get("recommended_batch_reason") or "").strip() or "No staged phase-1 batch is currently available."
    )
    recommended_batch_count = int(phase1500.get("recommended_batch_count") or 0)

    if current_focus == "review_queue_first":
        primary_metric = "reviewed_coverage_rate"
        primary_lever = None
    elif current_focus == "issuer_clear_scope_complete":
        primary_metric = "audited_match_rate"
        primary_lever = None
    elif current_focus == "raise_match_rate":
        primary_metric = "audited_match_rate"
        primary_lever = action_summary.get("best_audited_gain_lever") if isinstance(action_summary.get("best_audited_gain_lever"), dict) else None
    elif current_focus == "reduce_taxonomy_backlog":
        primary_metric = "blocked_taxonomy_count"
        primary_lever = action_summary.get("best_taxonomy_reducer") if isinstance(action_summary.get("best_taxonomy_reducer"), dict) else None
    elif current_focus == "grow_ready_now":
        primary_metric = "ready_now_count"
        primary_lever = action_summary.get("best_ready_now_lever") if isinstance(action_summary.get("best_ready_now_lever"), dict) else None
    else:
        primary_metric = "ready_now_count"
        primary_lever = action_summary.get("best_ready_now_lever") if isinstance(action_summary.get("best_ready_now_lever"), dict) else None

    primary_suggestion_type = str(primary_lever.get("suggestion_type") or "").strip() if isinstance(primary_lever, dict) else None
    primary_suggestion_apply_count = int(primary_lever.get("apply_count") or 0) if isinstance(primary_lever, dict) else 0
    if current_focus == "raise_match_rate":
        primary_suggestion_effect = primary_lever.get("audited_match_rate_delta_avg") if isinstance(primary_lever, dict) else None
    elif current_focus == "reduce_taxonomy_backlog":
        primary_suggestion_effect = primary_lever.get("blocked_taxonomy_delta_sum") if isinstance(primary_lever, dict) else None
    else:
        primary_suggestion_effect = primary_lever.get("ready_now_delta_sum") if isinstance(primary_lever, dict) else None

    def _batch_step() -> str:
        if recommended_batch_key == "taxonomy_review":
            return f"Export the taxonomy-review batch ({recommended_batch_count}) and clear classification blockers."
        if recommended_batch_key == "daily_cache_prep":
            return f"Export the daily-cache batch ({recommended_batch_count}) and backfill bars before score review."
        if recommended_batch_key == "ready_now":
            return f"Export the ready-now batch ({recommended_batch_count}) and move those names into score-input review."
        return "Keep the phase-1 batch in monitor mode until a clearer ready-now or taxonomy queue appears."

    if current_focus == "review_queue_first":
        coordination_status = "review_first"
        coordination_reason = "Queue review coverage is still the gating step, so batch movement should stay secondary until more items are audited."
        next_steps = [
            "Review pending or weak queue items first.",
            "Refresh the mapping focus after new audit decisions land.",
            _batch_step(),
        ]
    elif current_focus == "issuer_clear_scope_complete":
        coordination_status = "scope_complete"
        coordination_reason = "The narrowed issuer-clear official lane is already confirmed, so remaining queue work should be treated as broader backlog outside the official 90% target."
        next_steps = [
            "Keep the closed issuer-clear official lane stable and avoid counting broader backlog as part of the official 90% scope.",
            "Use Long-Term review surfaces to separate remaining out-of-scope review debt from the closed official lane.",
            _batch_step(),
        ]
    elif current_focus == "raise_match_rate":
        coordination_status = "same_track" if recommended_batch_key == "taxonomy_review" else "parallel_tracks" if recommended_batch_key != "monitor" else "focus_only"
        coordination_reason = (
            "Taxonomy review and audited-match repair are pushing the same weak mappings right now."
            if recommended_batch_key == "taxonomy_review"
            else "Match repair is still the lead task, but readiness work can continue in parallel."
            if recommended_batch_key != "monitor"
            else "Audited match is still below target, so mapping repair should move before staged expansion work."
        )
        next_steps = [
            f"Apply the strongest audited-match lever{f' ({primary_suggestion_type})' if primary_suggestion_type else ''}.",
            "Recheck the audited match rate against the 90% target.",
            _batch_step(),
        ]
    elif current_focus == "reduce_taxonomy_backlog":
        coordination_status = "same_track" if recommended_batch_key == "taxonomy_review" else "parallel_tracks"
        coordination_reason = (
            "The recommended batch and mapping focus both point at taxonomy blockers."
            if recommended_batch_key == "taxonomy_review"
            else "Taxonomy blockers remain primary, even if the current phase-1 batch is not pure taxonomy work."
        )
        next_steps = [
            f"Apply the strongest taxonomy reducer{f' ({primary_suggestion_type})' if primary_suggestion_type else ''}.",
            "Recheck blocked taxonomy names and overlap coverage.",
            _batch_step(),
        ]
    elif current_focus == "grow_ready_now":
        coordination_status = "same_track" if recommended_batch_key in {"ready_now", "daily_cache_prep"} else "parallel_tracks"
        coordination_reason = (
            "The recommended batch is aligned with increasing score-input-ready names."
            if recommended_batch_key in {"ready_now", "daily_cache_prep"}
            else "Ready-now growth is the focus, but some taxonomy cleanup is still happening in parallel."
        )
        next_steps = [
            f"Use the strongest ready-now lever{f' ({primary_suggestion_type})' if primary_suggestion_type else ''} to add promotable names.",
            _batch_step(),
            "Recheck ready-now count and the remaining gap to 1500.",
        ]
    else:
        coordination_status = "monitor"
        coordination_reason = "Current mapping quality and staged expansion look stable enough to monitor while collecting the next review batch."
        next_steps = [
            "Monitor the next checkpoint for drift.",
            _batch_step(),
            "Only escalate when audited match or taxonomy backlog moves the wrong way.",
        ]

    return {
        "current_focus": current_focus,
        "current_focus_reason": current_focus_reason,
        "coordination_status": coordination_status,
        "coordination_reason": coordination_reason,
        "primary_metric": primary_metric,
        "primary_suggestion_type": primary_suggestion_type,
        "primary_suggestion_apply_count": primary_suggestion_apply_count,
        "primary_suggestion_effect": primary_suggestion_effect,
        "recommended_batch_key": recommended_batch_key,
        "recommended_batch_count": recommended_batch_count,
        "recommended_batch_reason": recommended_batch_reason,
        "next_steps": next_steps,
    }


def _phase1500_progress_snapshot() -> dict[str, Any]:
    try:
        report = audit_longterm_universe(
            current_universe=_load_json_file_or_default(_UNIVERSE_CACHE_PATH, {"items": []}),
            all_stocks=_load_json_file_or_default(_ALL_STOCKS_PATH, []),
            taxonomy=_load_json_file_or_default(_LONGTERM_TAXONOMY_PATH, {}),
            daily_cache_dir=_DAILY_CACHE_DIR,
        )
        phase1500 = report.get("phase_target_1500") if isinstance(report.get("phase_target_1500"), dict) else {}
        return {
            "ready_now_count": int(phase1500.get("ready_now_count") or 0),
            "blocked_taxonomy_count": int(phase1500.get("blocked_taxonomy_count") or 0),
            "blocked_daily_cache_count": int(phase1500.get("blocked_daily_cache_count") or 0),
            "remaining_gap_after_ready_now": int(phase1500.get("remaining_gap_after_ready_now") or 0),
            "recommended_batch_key": str(phase1500.get("recommended_batch_key") or "").strip() or "monitor",
            "recommended_batch_count": int(phase1500.get("recommended_batch_count") or 0),
            "recommended_batch_reason": str(phase1500.get("recommended_batch_reason") or "").strip() or "No staged phase-1 batch is currently available.",
        }
    except Exception:
        return {
            "ready_now_count": 0,
            "blocked_taxonomy_count": 0,
            "blocked_daily_cache_count": 0,
            "remaining_gap_after_ready_now": 0,
            "recommended_batch_key": "monitor",
            "recommended_batch_count": 0,
            "recommended_batch_reason": "No staged phase-1 batch is currently available.",
        }


def _queue_payload_with_mapping_audit_snapshot(
    queue_payload: dict[str, Any],
    *,
    trigger: str,
    captured_at: str | None = None,
) -> dict[str, Any]:
    items = [_issue_response_item(item) for item in queue_payload.get("items", []) if isinstance(item, dict)]
    audit = _build_issue_mapping_audit(items)
    phase1500 = _phase1500_progress_snapshot()
    mapping_apply_impact_history = _normalize_mapping_apply_impact_history(queue_payload.get("mapping_apply_impact_history"))
    phase1500_batch_export_history = _normalize_phase1500_batch_export_history(queue_payload.get("phase1500_batch_export_history"))
    mapping_apply_impact_summary = _build_mapping_apply_impact_rollup(mapping_apply_impact_history)
    current_snapshot = _mapping_audit_history_entry(
        audit,
        captured_at=captured_at or _longterm_issue_now_iso(),
        trigger=trigger,
        total_count=len(items),
        phase1500=phase1500,
    )
    history = _normalize_mapping_audit_history(queue_payload.get("mapping_audit_history"))
    mapping_audit_trend_summary = _mapping_audit_trend_summary(
        history,
        current_snapshot,
        target_match_rate=float(audit.get("target_match_rate") or 0.9),
    )
    mapping_audit_action_summary = _build_mapping_audit_action_summary(
        audit,
        mapping_audit_trend_summary,
        mapping_apply_impact_summary,
        item_count=len(items),
        last_collect_summary=queue_payload.get("last_collect_summary") if isinstance(queue_payload.get("last_collect_summary"), dict) else None,
    )
    operator_workloop_summary = _build_operator_workloop_summary(
        mapping_audit_action_summary,
        phase1500,
    )
    operator_weekly_scorecard = _build_operator_weekly_scorecard(
        mapping_apply_impact_history,
        phase1500_batch_export_history,
    )
    operator_weekly_combo_calibration_rollup = _build_operator_weekly_combo_calibration_rollup(
        history,
        current_snapshot,
    )
    operator_weekly_combo_leaderboard = _build_operator_weekly_combo_leaderboard(
        operator_weekly_scorecard,
        operator_workloop_summary,
        calibration_rollup=operator_weekly_combo_calibration_rollup,
    )
    current_operator_snapshot = _mapping_audit_history_entry(
        audit,
        captured_at=captured_at or _longterm_issue_now_iso(),
        trigger="current",
        total_count=len(items),
        phase1500=phase1500,
    )
    operator_weekly_pipeline_leaderboard = _build_operator_weekly_pipeline_leaderboard(
        history,
        audit,
        _build_operator_pipeline_summary(
            audit,
            mapping_audit_action_summary,
        ),
    )
    operator_weekly_pipeline_combo_leaderboard = _build_operator_weekly_pipeline_combo_leaderboard(
        history,
        current_operator_snapshot,
        operator_weekly_combo_leaderboard,
        operator_weekly_pipeline_leaderboard,
        calibration_rollup=_build_operator_weekly_pipeline_combo_calibration_rollup(
            history,
            current_operator_snapshot,
        ),
    )
    operator_weekly_playbook_summary = _build_operator_weekly_playbook_summary(
        operator_weekly_combo_leaderboard,
        operator_workloop_summary,
    )
    operator_weekly_pipeline_combo_playbook_summary = _build_operator_weekly_pipeline_combo_playbook_summary(
        operator_weekly_pipeline_combo_leaderboard,
    )
    snapshot = _mapping_audit_history_entry(
        audit,
        captured_at=captured_at or _longterm_issue_now_iso(),
        trigger=trigger,
        total_count=len(items),
        phase1500=phase1500,
        playbook_summary=operator_weekly_playbook_summary,
        pipeline_combo_playbook_summary=operator_weekly_pipeline_combo_playbook_summary,
    )
    if not history or _mapping_audit_history_signature(history[-1]) != _mapping_audit_history_signature(snapshot):
        history.append(snapshot)
    payload = dict(queue_payload)
    payload["mapping_audit_history"] = history[-20:]
    return payload


def _build_issue_mapping_improvement_suggestions(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    suggestion_map: dict[tuple[str, str], dict[str, Any]] = {}
    for item in items:
        audit_status = str(item.get("mapping_audit_status") or "").strip()
        if audit_status not in {"rejected_match", "needs_taxonomy_update"}:
            continue

        company_aliases = _coerce_issue_string_list(item.get("matched_company_aliases"))
        topic_aliases = _coerce_issue_string_list(item.get("matched_aliases"))
        bridge_path = _coerce_issue_string_list(item.get("bridge_path"))
        affected_sub_industries = _coerce_issue_string_list(item.get("affected_sub_industries"))
        affected_industries = _coerce_issue_string_list(item.get("affected_industries"))

        if company_aliases:
            suggestion_type = "entity_alias_update"
            label = company_aliases[0]
            recommended_action = "Review entity alias coverage and direct-code mapping."
            aliases = company_aliases
        elif topic_aliases or str(item.get("news_topic_name") or item.get("news_topic_id") or "").strip():
            suggestion_type = "news_topic_alias_update"
            label = str(item.get("news_topic_name") or item.get("news_topic_id") or topic_aliases[0]).strip()
            recommended_action = "Review news-topic alias coverage and bridge path."
            aliases = topic_aliases
        elif affected_sub_industries or affected_industries:
            suggestion_type = "industry_override_update"
            label = (affected_sub_industries or affected_industries)[0]
            recommended_action = "Review industry keyword override and sub-industry mapping."
            aliases = topic_aliases
        else:
            suggestion_type = "manual_mapping_review"
            label = str(item.get("title") or item.get("item_id") or "manual review").strip()
            recommended_action = "Manual mapping review required."
            aliases = topic_aliases

        key = (suggestion_type, label.lower())
        bucket = suggestion_map.get(key)
        if bucket is None:
            bucket = {
                "suggestion_type": suggestion_type,
                "target_key": label.lower(),
                "label": label,
                "issue_ids": [],
                "sample_titles": [],
                "sample_codes": [],
                "aliases": [],
                "bridge_path": [],
                "news_topic_id": str(item.get("news_topic_id") or "").strip(),
                "news_topic_name": str(item.get("news_topic_name") or "").strip(),
                "affected_industries": [],
                "affected_sub_industries": [],
                "recommended_action": recommended_action,
            }
            suggestion_map[key] = bucket

        issue_id = str(item.get("issue_id") or item.get("item_id") or "").strip()
        if issue_id and issue_id not in bucket["issue_ids"]:
            bucket["issue_ids"].append(issue_id)
        title = str(item.get("title") or "").strip()
        if title and title not in bucket["sample_titles"]:
            bucket["sample_titles"].append(title)
        code = str(item.get("code") or "").strip()
        if code and code not in bucket["sample_codes"]:
            bucket["sample_codes"].append(code)
        for alias in aliases:
            if alias not in bucket["aliases"]:
                bucket["aliases"].append(alias)
        for path in bridge_path:
            if path not in bucket["bridge_path"]:
                bucket["bridge_path"].append(path)
        for value in _coerce_issue_string_list(item.get("affected_industries")):
            if value not in bucket["affected_industries"]:
                bucket["affected_industries"].append(value)
        for value in _coerce_issue_string_list(item.get("affected_sub_industries")):
            if value not in bucket["affected_sub_industries"]:
                bucket["affected_sub_industries"].append(value)

    suggestions = []
    for bucket in suggestion_map.values():
        suggestion_type = str(bucket.get("suggestion_type") or "")
        apply_supported = suggestion_type != "manual_mapping_review"
        proposal_target_file = "config/longterm_industry_taxonomy.json"
        proposal_payload: dict[str, Any]
        if suggestion_type == "entity_alias_update":
            proposal_target_file = "config/longterm_entity_aliases.json"
            code = str((bucket.get("sample_codes") or [""])[0] or "").strip()
            proposal_payload = {
                "aliases_by_code_entry": {
                    "code": code,
                    "aliases": list(bucket.get("aliases") or []),
                }
            }
        elif suggestion_type == "news_topic_alias_update":
            proposal_target_file = "config/longterm_news_topic_taxonomy.json"
            proposal_payload = {
                "news_topic_id": str(bucket.get("news_topic_id") or ""),
                "news_topic_name": str(bucket.get("news_topic_name") or bucket.get("label") or ""),
                "aliases_ko": list(bucket.get("aliases") or []),
                "bridge_path": list(bucket.get("bridge_path") or []),
            }
        elif suggestion_type == "industry_override_update":
            proposal_target_file = "config/longterm_industry_taxonomy.json"
            proposal_payload = {
                "keyword": str(bucket.get("label") or ""),
                "affected_industries": list(bucket.get("affected_industries") or []),
                "affected_sub_industries": list(bucket.get("affected_sub_industries") or []),
                "bridge_path": list(bucket.get("bridge_path") or []),
                "source": "mapping_audit_suggestion",
            }
        else:
            proposal_target_file = "config/longterm_industry_taxonomy.json"
            proposal_payload = {
                "label": str(bucket.get("label") or ""),
                "sample_titles": list(bucket.get("sample_titles") or []),
                "sample_codes": list(bucket.get("sample_codes") or []),
                "bridge_path": list(bucket.get("bridge_path") or []),
            }
        suggestions.append(
            {
                **bucket,
                "affected_issue_count": len(bucket["issue_ids"]),
                "apply_supported": apply_supported,
                "proposal_target_file": proposal_target_file,
                "proposal_payload": proposal_payload,
            }
        )
    suggestions.sort(key=lambda row: (-int(row.get("affected_issue_count") or 0), str(row.get("label") or "")))
    return suggestions[:20]


def _merge_unique_strings(*values: Any) -> list[str]:
    merged: list[str] = []
    for value in values:
        for item in _coerce_issue_string_list(value):
            if item not in merged:
                merged.append(item)
    return merged


def _bridge_path_parts(bridge_path: Any) -> dict[str, list[str]]:
    parts = {
        "mapped_theme_ids": [],
        "mapped_industries": [],
        "mapped_sub_industries": [],
        "mapped_value_chains": [],
    }
    for raw in _coerce_issue_string_list(bridge_path):
        prefix, _, value = raw.partition(":")
        token = value.strip()
        if not token:
            continue
        normalized = prefix.strip().lower()
        if normalized == "theme" and token not in parts["mapped_theme_ids"]:
            parts["mapped_theme_ids"].append(token)
        elif normalized == "industry" and token not in parts["mapped_industries"]:
            parts["mapped_industries"].append(token)
        elif normalized in {"sub", "sub_industry"} and token not in parts["mapped_sub_industries"]:
            parts["mapped_sub_industries"].append(token)
        elif normalized in {"chain", "value_chain"} and token not in parts["mapped_value_chains"]:
            parts["mapped_value_chains"].append(token)
    return parts


def _mapping_suggestion_target_path(target_file: str) -> Path:
    normalized = str(target_file or "").strip()
    mapping = {
        "config/longterm_entity_aliases.json": _LONGTERM_ENTITY_ALIAS_PATH,
        "config/longterm_news_topic_taxonomy.json": _LONGTERM_NEWS_TOPIC_TAXONOMY_PATH,
        "config/longterm_industry_taxonomy.json": _LONGTERM_TAXONOMY_PATH,
    }
    path = mapping.get(normalized)
    if path is None:
        raise _err(400, "LONGTERM_MAPPING_SUGGESTION_TARGET_UNKNOWN", "Unsupported mapping suggestion target file.")
    return path


def _apply_entity_alias_suggestion(config_payload: dict[str, Any], proposal_payload: dict[str, Any]) -> dict[str, Any]:
    payload = dict(config_payload or {})
    aliases_by_code = payload.get("aliases_by_code") if isinstance(payload.get("aliases_by_code"), dict) else {}
    entry = proposal_payload.get("aliases_by_code_entry") if isinstance(proposal_payload.get("aliases_by_code_entry"), dict) else {}
    code = str(entry.get("code") or "").strip()
    aliases = _merge_unique_strings(entry.get("aliases"))
    if not code or not aliases:
        raise _err(400, "LONGTERM_MAPPING_SUGGESTION_INVALID_ALIAS", "Alias proposal is missing a code or alias list.")
    aliases_by_code[code] = _merge_unique_strings(aliases_by_code.get(code), aliases)
    payload["schema_version"] = int(payload.get("schema_version") or 1)
    payload["aliases_by_code"] = aliases_by_code
    return payload


def _apply_news_topic_suggestion(config_payload: dict[str, Any], proposal_payload: dict[str, Any]) -> dict[str, Any]:
    payload = dict(config_payload or {})
    topics = [dict(item) for item in (payload.get("news_topics") if isinstance(payload.get("news_topics"), list) else []) if isinstance(item, dict)]
    news_topic_id = str(proposal_payload.get("news_topic_id") or "").strip()
    news_topic_name = str(proposal_payload.get("news_topic_name") or news_topic_id).strip()
    aliases_ko = _merge_unique_strings(proposal_payload.get("aliases_ko"))
    bridge_parts = _bridge_path_parts(proposal_payload.get("bridge_path"))
    if not news_topic_id and not news_topic_name:
        raise _err(400, "LONGTERM_MAPPING_SUGGESTION_INVALID_TOPIC", "News-topic proposal is missing topic identity.")
    index = next(
        (
            idx
            for idx, item in enumerate(topics)
            if str(item.get("news_topic_id") or "").strip() == news_topic_id
            or str(item.get("news_topic_name") or "").strip().lower() == news_topic_name.lower()
        ),
        None,
    )
    if index is None:
        topic = {
            "news_topic_id": news_topic_id or news_topic_name.lower().replace(" ", "_"),
            "news_topic_name": news_topic_name or news_topic_id,
            "aliases_ko": [],
            "aliases_en": [],
            "keywords_ko": [],
            "keywords_en": [],
            "mapped_theme_ids": [],
            "mapped_industries": [],
            "mapped_sub_industries": [],
            "mapped_value_chains": [],
        }
        topics.append(topic)
        index = len(topics) - 1
    topic = dict(topics[index])
    topic["news_topic_id"] = str(topic.get("news_topic_id") or news_topic_id or news_topic_name.lower().replace(" ", "_")).strip()
    topic["news_topic_name"] = str(topic.get("news_topic_name") or news_topic_name or topic["news_topic_id"]).strip()
    topic["aliases_ko"] = _merge_unique_strings(topic.get("aliases_ko"), aliases_ko)
    topic["aliases_en"] = _merge_unique_strings(topic.get("aliases_en"))
    topic["keywords_ko"] = _merge_unique_strings(topic.get("keywords_ko"))
    topic["keywords_en"] = _merge_unique_strings(topic.get("keywords_en"))
    for field in ("mapped_theme_ids", "mapped_industries", "mapped_sub_industries", "mapped_value_chains"):
        topic[field] = _merge_unique_strings(topic.get(field), bridge_parts.get(field))
    topics[index] = topic
    payload["schema_version"] = int(payload.get("schema_version") or 1)
    payload["news_topics"] = topics
    return payload


def _apply_industry_override_suggestion(config_payload: dict[str, Any], proposal_payload: dict[str, Any]) -> dict[str, Any]:
    payload = dict(config_payload or {})
    overrides = payload.get("industry_keyword_overrides") if isinstance(payload.get("industry_keyword_overrides"), dict) else {}
    keyword = str(proposal_payload.get("keyword") or proposal_payload.get("label") or "").strip()
    if not keyword:
        raise _err(400, "LONGTERM_MAPPING_SUGGESTION_INVALID_INDUSTRY", "Industry override proposal is missing a keyword.")
    bridge_parts = _bridge_path_parts(proposal_payload.get("bridge_path"))
    industries = _merge_unique_strings(proposal_payload.get("affected_industries"), bridge_parts.get("mapped_industries"))
    sub_industries = _merge_unique_strings(proposal_payload.get("affected_sub_industries"), bridge_parts.get("mapped_sub_industries"))
    value_chains = _merge_unique_strings(bridge_parts.get("mapped_value_chains"))
    theme_tags = _merge_unique_strings(bridge_parts.get("mapped_theme_ids"))
    existing = dict(overrides.get(keyword) or {})
    candidate_confidence = float(existing.get("confidence") or 0.0)
    override = {
        **existing,
        "sector": str(existing.get("sector") or keyword).strip() or keyword,
        "industry_group": str(existing.get("industry_group") or (industries[0] if industries else keyword)).strip() or keyword,
        "theme_tags": _merge_unique_strings(existing.get("theme_tags"), theme_tags),
        "source": str(proposal_payload.get("source") or existing.get("source") or "mapping_audit_suggestion"),
        "confidence": max(candidate_confidence, 0.74),
    }
    if industries:
        override["industry"] = industries[0]
    if sub_industries:
        override["sub_industry"] = sub_industries[0]
    if value_chains:
        override["value_chain"] = value_chains[0]
    overrides[keyword] = override
    payload["schema_version"] = int(payload.get("schema_version") or 2)
    payload["industry_keyword_overrides"] = overrides
    payload.setdefault("industries", [])
    payload.setdefault("code_overrides", {})
    payload.setdefault("sector_aliases", {})
    return payload


def _apply_mapping_suggestion_config(suggestion: dict[str, Any]) -> tuple[Path, dict[str, Any]]:
    suggestion_type = str(suggestion.get("suggestion_type") or "").strip()
    if suggestion_type == "manual_mapping_review":
        raise _err(
            409,
            "LONGTERM_MAPPING_SUGGESTION_MANUAL_ONLY",
            "Manual mapping review suggestions need operator judgment and cannot be auto-applied.",
        )
    proposal_target_file = str(suggestion.get("proposal_target_file") or "").strip()
    proposal_payload = suggestion.get("proposal_payload") if isinstance(suggestion.get("proposal_payload"), dict) else {}
    target_path = _mapping_suggestion_target_path(proposal_target_file)
    current_payload = _load_json_file_or_default(target_path, {})
    if suggestion_type == "entity_alias_update":
        updated = _apply_entity_alias_suggestion(current_payload if isinstance(current_payload, dict) else {}, proposal_payload)
    elif suggestion_type == "news_topic_alias_update":
        updated = _apply_news_topic_suggestion(current_payload if isinstance(current_payload, dict) else {}, proposal_payload)
    else:
        updated = _apply_industry_override_suggestion(current_payload if isinstance(current_payload, dict) else {}, proposal_payload)
    return target_path, updated


def _reclassify_issue_queue_after_mapping_apply(
    queue_payload: dict[str, Any],
    issue_ids: set[str],
    classifier: LongTermIssueClassifier,
) -> tuple[dict[str, Any], int]:
    if not issue_ids:
        return queue_payload, 0
    now_iso = _longterm_issue_now_iso()
    updated_items: list[dict[str, Any]] = []
    reclassified_count = 0
    for item in [entry for entry in queue_payload.get("items", []) if isinstance(entry, dict)]:
        copied = dict(item)
        issue_id = str(copied.get("issue_id") or "").strip()
        if issue_id and issue_id in issue_ids:
            for field in (
                "source_class",
                "news_topic_id",
                "news_topic_name",
                "entity_match_method",
                "affected_sector",
                "bridge_path",
                "matched_aliases",
                "matched_company_aliases",
                "affected_industries",
                "affected_sub_industries",
                "affected_themes",
                "affected_codes",
                "reference_codes",
                "mapping_method",
                "mapping_confidence",
                "review_required",
            ):
                copied.pop(field, None)
            copied["classification"] = classifier.classify_issue(copied)
            copied = _project_issue_classification_to_raw(copied, copied["classification"])
            copied["review_status"] = "operator_review"
            copied["mapping_audit_status"] = ""
            copied["mapping_audited_at"] = None
            copied["updated_at"] = now_iso
            reclassified_count += 1
        updated_items.append(copied)
    return _issue_queue_payload_with_items(queue_payload, updated_items), reclassified_count


def _longterm_issue_queue_response(
    queue_payload: dict[str, Any],
    classifier: LongTermIssueClassifier,
) -> dict[str, Any]:
    items = [_issue_response_item(item) for item in queue_payload.get("items", []) if isinstance(item, dict)]
    method_counts = dict(Counter(str(item.get("mapping_method") or "unknown") for item in items))
    mapping_audit = _build_issue_mapping_audit(items)
    mapping_audit_history = _normalize_mapping_audit_history(queue_payload.get("mapping_audit_history"))
    phase1500 = _phase1500_progress_snapshot()
    current_signature = _mapping_audit_history_signature(
        _mapping_audit_history_entry(
            mapping_audit,
            captured_at="current",
            trigger="current",
            total_count=len(items),
            phase1500=phase1500,
        )
    )
    current_snapshot = _mapping_audit_history_entry(
        mapping_audit,
        captured_at="current",
        trigger="current",
        total_count=len(items),
        phase1500=phase1500,
    )
    previous_snapshot: dict[str, Any] | None = None
    if mapping_audit_history:
        latest_index = None
        for index in range(len(mapping_audit_history) - 1, -1, -1):
            if _mapping_audit_history_signature(mapping_audit_history[index]) == current_signature:
                latest_index = index
                break
        if latest_index is None:
            previous_snapshot = mapping_audit_history[-1]
        elif latest_index > 0:
            previous_snapshot = mapping_audit_history[latest_index - 1]
    mapping_audit = {
        **mapping_audit,
        "latest_snapshot_at": mapping_audit_history[-1].get("captured_at") if mapping_audit_history else None,
        "previous_snapshot_at": previous_snapshot.get("captured_at") if previous_snapshot else None,
        "previous_audited_match_rate": previous_snapshot.get("audited_match_rate") if previous_snapshot else None,
        "previous_reviewed_coverage_rate": previous_snapshot.get("reviewed_coverage_rate") if previous_snapshot else None,
        "audited_match_rate_delta": (
            round(float(mapping_audit.get("audited_match_rate")) - float(previous_snapshot.get("audited_match_rate")), 3)
            if previous_snapshot and mapping_audit.get("audited_match_rate") is not None and previous_snapshot.get("audited_match_rate") is not None
            else None
        ),
        "reviewed_coverage_rate_delta": (
            round(float(mapping_audit.get("reviewed_coverage_rate")) - float(previous_snapshot.get("reviewed_coverage_rate")), 3)
            if previous_snapshot
            and mapping_audit.get("reviewed_coverage_rate") is not None
            and previous_snapshot.get("reviewed_coverage_rate") is not None
            else None
        ),
        "confirmed_count_delta": (
            int(mapping_audit.get("confirmed_count") or 0) - int(previous_snapshot.get("confirmed_count") or 0)
            if previous_snapshot
            else 0
        ),
        "rejected_count_delta": (
            int(mapping_audit.get("rejected_count") or 0) - int(previous_snapshot.get("rejected_count") or 0)
            if previous_snapshot
            else 0
        ),
        "needs_taxonomy_update_count_delta": (
            int(mapping_audit.get("needs_taxonomy_update_count") or 0) - int(previous_snapshot.get("needs_taxonomy_update_count") or 0)
            if previous_snapshot
            else 0
        ),
    }
    mapping_apply_impact_history = _normalize_mapping_apply_impact_history(queue_payload.get("mapping_apply_impact_history"))
    phase1500_batch_export_history = _normalize_phase1500_batch_export_history(queue_payload.get("phase1500_batch_export_history"))
    mapping_apply_impact_summary = _build_mapping_apply_impact_rollup(mapping_apply_impact_history)
    operator_weekly_scorecard = _build_operator_weekly_scorecard(
        mapping_apply_impact_history,
        phase1500_batch_export_history,
    )
    mapping_audit_trend_summary = _mapping_audit_trend_summary(
        mapping_audit_history,
        current_snapshot,
        target_match_rate=float(mapping_audit.get("target_match_rate") or 0.9),
    )
    mapping_audit_projection_summary = _build_mapping_audit_projection_summary(mapping_audit_trend_summary)
    mapping_audit_action_summary = _build_mapping_audit_action_summary(
        mapping_audit,
        mapping_audit_trend_summary,
        mapping_apply_impact_summary,
        item_count=len(items),
        last_collect_summary=queue_payload.get("last_collect_summary") if isinstance(queue_payload.get("last_collect_summary"), dict) else None,
    )
    operator_pipeline_summary = _build_operator_pipeline_summary(
        mapping_audit,
        mapping_audit_action_summary,
    )
    operator_weekly_pipeline_leaderboard = _build_operator_weekly_pipeline_leaderboard(
        mapping_audit_history,
        mapping_audit,
        operator_pipeline_summary,
    )
    operator_workloop_summary = _build_operator_workloop_summary(
        mapping_audit_action_summary,
        phase1500,
    )
    operator_weekly_mix_summary = _build_operator_weekly_mix_summary(
        operator_weekly_scorecard,
        operator_workloop_summary,
    )
    operator_weekly_combo_calibration_rollup = _build_operator_weekly_combo_calibration_rollup(
        mapping_audit_history,
        current_snapshot,
    )
    operator_weekly_combo_leaderboard = _build_operator_weekly_combo_leaderboard(
        operator_weekly_scorecard,
        operator_workloop_summary,
        calibration_rollup=operator_weekly_combo_calibration_rollup,
    )
    operator_weekly_playbook_summary = _build_operator_weekly_playbook_summary(
        operator_weekly_combo_leaderboard,
        operator_workloop_summary,
    )
    current_operator_snapshot = _mapping_audit_history_entry(
        mapping_audit,
        captured_at=_longterm_issue_now_iso(),
        trigger="current",
        total_count=len(items),
        phase1500=phase1500,
        playbook_summary=operator_weekly_playbook_summary,
    )
    operator_weekly_pipeline_combo_leaderboard = _build_operator_weekly_pipeline_combo_leaderboard(
        mapping_audit_history,
        current_operator_snapshot,
        operator_weekly_combo_leaderboard,
        operator_weekly_pipeline_leaderboard,
        calibration_rollup=_build_operator_weekly_pipeline_combo_calibration_rollup(
            mapping_audit_history,
            current_operator_snapshot,
        ),
    )
    operator_weekly_pipeline_combo_calibration_rollup = _build_operator_weekly_pipeline_combo_calibration_rollup(
        mapping_audit_history,
        current_operator_snapshot,
    )
    operator_weekly_pipeline_combo_playbook_summary = _build_operator_weekly_pipeline_combo_playbook_summary(
        operator_weekly_pipeline_combo_leaderboard,
    )
    current_pair_operator_snapshot = _mapping_audit_history_entry(
        mapping_audit,
        captured_at=_longterm_issue_now_iso(),
        trigger="current",
        total_count=len(items),
        phase1500=phase1500,
        playbook_summary=operator_weekly_playbook_summary,
        pipeline_combo_playbook_summary=operator_weekly_pipeline_combo_playbook_summary,
    )
    operator_weekly_pipeline_combo_playbook_calibration_summary = (
        _build_operator_weekly_pipeline_combo_playbook_calibration_summary(
            mapping_audit_history,
            current_pair_operator_snapshot,
        )
    )
    operator_weekly_playbook_calibration_summary = _build_operator_weekly_playbook_calibration_summary(
        mapping_audit_history,
        current_snapshot,
    )
    return _with_longterm_safety(
        {
            "schema_version": int(queue_payload.get("schema_version") or 1),
            "classifier_status": classifier.classifier_status(),
            "counts": {
                "total": len(items),
                "pending_review": sum(1 for item in items if item.get("review_required")),
                "seen": sum(1 for item in items if item.get("seen")),
                "hidden": sum(1 for item in items if item.get("hidden")),
                "promoted": sum(1 for item in items if item.get("promoted_at")),
                "high_confidence": sum(1 for item in items if float(item.get("mapping_confidence") or 0.0) >= 0.85),
                "exact_or_alias": sum(1 for item in items if str(item.get("mapping_method") or "") in {"exact_code", "alias_match"}),
                "issuer_clear_visible": sum(1 for item in items if str(item.get("bridge_audit_scope") or "") == "issuer-clear official update"),
                "issuer_clear_exact_code": sum(
                    1
                    for item in items
                    if str(item.get("bridge_audit_scope") or "") == "issuer-clear official update"
                    and str(item.get("mapping_method") or "") == "exact_code"
                ),
                "issuer_clear_alias_match": sum(
                    1
                    for item in items
                    if str(item.get("bridge_audit_scope") or "") == "issuer-clear official update"
                    and str(item.get("mapping_method") or "") == "alias_match"
                ),
                "issuer_clear_still_review": sum(
                    1
                    for item in items
                    if str(item.get("bridge_audit_scope") or "") == "issuer-clear official update"
                    and bool(item.get("review_required"))
                    and str(item.get("mapping_method") or "") not in {"exact_code", "alias_match"}
                ),
                "generic_official": sum(
                    1 for item in items if str(item.get("bridge_audit_scope") or "") == "generic official directory context"
                ),
            },
            "mapping_method_counts": method_counts,
            "mapping_audit": mapping_audit,
            "mapping_audit_history": mapping_audit_history,
            "mapping_audit_trend_summary": mapping_audit_trend_summary,
            "mapping_audit_projection_summary": mapping_audit_projection_summary,
            "mapping_audit_action_summary": mapping_audit_action_summary,
            "operator_pipeline_summary": operator_pipeline_summary,
            "operator_weekly_pipeline_leaderboard": operator_weekly_pipeline_leaderboard,
            "operator_weekly_pipeline_combo_leaderboard": operator_weekly_pipeline_combo_leaderboard,
            "operator_weekly_pipeline_combo_playbook_summary": operator_weekly_pipeline_combo_playbook_summary,
            "operator_weekly_pipeline_combo_calibration_rollup": operator_weekly_pipeline_combo_calibration_rollup,
            "operator_weekly_pipeline_combo_playbook_calibration_summary": operator_weekly_pipeline_combo_playbook_calibration_summary,
            "operator_workloop_summary": operator_workloop_summary,
            "operator_weekly_mix_summary": operator_weekly_mix_summary,
            "operator_weekly_combo_leaderboard": operator_weekly_combo_leaderboard,
            "operator_weekly_playbook_summary": operator_weekly_playbook_summary,
            "operator_weekly_playbook_calibration_summary": operator_weekly_playbook_calibration_summary,
            "last_mapping_apply_impact": queue_payload.get("last_mapping_apply_impact") if isinstance(queue_payload.get("last_mapping_apply_impact"), dict) else None,
            "mapping_apply_impact_history": mapping_apply_impact_history,
            "mapping_apply_impact_summary": mapping_apply_impact_summary,
            "phase1500_batch_export_history": phase1500_batch_export_history[-5:],
            "operator_weekly_scorecard": operator_weekly_scorecard,
            "last_collect_summary": queue_payload.get("last_collect_summary") if isinstance(queue_payload.get("last_collect_summary"), dict) else None,
            "saved_raw_queue_repair_status": queue_payload.get("saved_raw_queue_repair_status") if isinstance(queue_payload.get("saved_raw_queue_repair_status"), dict) else None,
            "mapping_improvement_suggestions": _build_issue_mapping_improvement_suggestions(items),
            "items": items,
        }
    )


def _build_longterm_universe_snapshot_payload() -> dict[str, Any]:
    payload = build_longterm_universe_snapshot(
        current_universe=_load_json_file_or_default(_UNIVERSE_CACHE_PATH, {"items": []}),
        all_stocks=_load_json_file_or_default(_ALL_STOCKS_PATH, []),
        taxonomy=_load_json_file_or_default(_LONGTERM_TAXONOMY_PATH, {}),
        daily_cache_dir=_DAILY_CACHE_DIR,
        generated_at=datetime.now(_KST).isoformat(timespec="seconds"),
    )
    _build_longterm_universe_snapshot_store().save(payload)
    return payload


def _load_or_build_longterm_universe_snapshot_payload(*, force_refresh: bool = False) -> dict[str, Any]:
    store = _build_longterm_universe_snapshot_store()
    if not force_refresh:
        cached = store.load()
        if isinstance(cached, dict):
            return cached
    return _build_longterm_universe_snapshot_payload()


def _longterm_universe_meta_by_code(*, force_refresh: bool = False) -> dict[str, dict[str, Any]]:
    payload = _load_or_build_longterm_universe_snapshot_payload(force_refresh=force_refresh)
    alias_payload = _load_json_file_or_default(_LONGTERM_ENTITY_ALIAS_PATH, {"aliases_by_code": {}})
    items = payload.get("items") if isinstance(payload, dict) else []
    if not isinstance(items, list):
        return {}
    aliases_by_code = alias_payload.get("aliases_by_code") if isinstance(alias_payload, dict) and isinstance(alias_payload.get("aliases_by_code"), dict) else {}
    results: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code") or "").strip()
        if code:
            manual_aliases = aliases_by_code.get(code) or aliases_by_code.get(code.upper()) or aliases_by_code.get(code.lower()) or []
            derived_aliases = [
                str(item.get("name") or "").strip(),
                str(item.get("name") or "").strip().replace(" ", ""),
            ]
            aliases = []
            seen: set[str] = set()
            for alias in [*derived_aliases, *(_coerce_issue_string_list(manual_aliases))]:
                text = str(alias or "").strip()
                if not text or text in seen:
                    continue
                seen.add(text)
                aliases.append(text)
            results[code] = {
                **item,
                "aliases": aliases,
            }
    return results


def _default_longterm_evidence_items() -> list[ResearchEvidence]:
    return [
        ResearchEvidence(
            claim="KRX ??戮곗궋??⑥щ턄??⑤베裕???⑥レ뵜嶺뚯솘??? 濾곌쑨?????? ??戮곗궋 ???繹먭퍒遊????戮곗궋 ??釉띾콦???筌먦끉逾??濡ル츎 ??ㅻ쾴???怨쀫츋????낅퉵??",
            source_url="https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd",
            source_tier="exchange",
            published_at=None,
            affected_sector="exchange",
            affected_industries=["Exchange"],
            affected_sub_industries=["Market breadth"],
            affected_codes=[],
            entity_match_method="source_directory",
            confidence=0.9,
            source_class="sector_news",
            news_topic_id="market_breadth_official",
            news_topic_name="Market breadth / trading value",
            bridge_path=["source:exchange", "topic:market_breadth_official", "industry:Exchange", "sub:Market breadth", "chain:Trading value"],
            bridge_upgrade_template="exchange bridge",
            bridge_upgrade_next_action="news-topic alias first",
            bridge_seed_target="seed market-breadth topic + exchange taxonomy",
            bridge_seed_followup="attach code only after company-level follow-on evidence",
            bridge_audit_scope="market-wide official context",
            bridge_scope_priority="outside initial 90% target",
            bridge_taxonomy_target="exchange > market breadth",
            bridge_code_rule="wait for issuer-linked follow-on evidence before attaching a stock code",
            research_note="??⑥レ뵜 ?β돦裕???怨력???リ옇?????⑥щ턄??⑤벡夷??????濡モ뵹 ???살┫ 嶺뚮씞?????ル쪇源덂슖???? ???용????덈펲.",
        ),
        ResearchEvidence(
            claim="KIND????⑤챷?????ㅻ쾴??? 濾곌쑨??????ㅻ쾴????筌먦끉逾??濡ル츎 KRX ??ㅻ쾴??嶺??х몭???낅퉵??",
            source_url="https://kind.krx.co.kr/",
            source_tier="exchange",
            published_at=None,
            affected_sector="disclosure",
            affected_industries=["Disclosure"],
            affected_sub_industries=["Issuer notice"],
            affected_codes=[],
            entity_match_method="source_directory",
            confidence=0.9,
            source_class="issuer_event",
            news_topic_id="issuer_notice_official",
            news_topic_name="Issuer notice / exchange disclosure",
            bridge_path=["source:exchange", "topic:issuer_notice_official", "industry:Disclosure", "sub:Issuer notice", "chain:Single-company exchange notice"],
            bridge_upgrade_template="exchange bridge",
            bridge_upgrade_next_action="collect issuer-clear row first",
            bridge_seed_target="seed issuer-notice topic + disclosure taxonomy",
            bridge_seed_followup="attach issuer code from the single-company exchange notice",
            bridge_audit_scope="generic official directory context",
            bridge_scope_priority="outside initial 90% target",
            bridge_taxonomy_target="disclosure > issuer notice",
            bridge_code_rule="wait for an issuer-clear exchange notice before attaching a stock code",
            research_note="??????꾩룇瑗???띠럾??繞③뇡????繹?筌? ?怨뺣뼺????얄뵛 ?熬곣뫖??濾곌쑨??????ㅻ쾴????誘る닔? ?筌먦끉逾??紐껊퉵??",
        ),
        ResearchEvidence(
            claim="OpenDART????亦???⑤챷???????ㅻ쾴????ㅻ쾴??嶺뚮∥????⑥щ턄??? ??????쒖굣?묐슚紐???蹂κ텢??紐껊퉵??",
            source_url="https://opendart.fss.or.kr/intro/main.do",
            source_tier="disclosure",
            published_at=None,
            affected_sector="disclosure",
            affected_industries=["Disclosure"],
            affected_sub_industries=["Filing"],
            affected_codes=[],
            entity_match_method="source_directory",
            confidence=0.9,
            source_class="issuer_event",
            news_topic_id="issuer_filing_official",
            news_topic_name="Issuer filing / disclosure",
            bridge_path=["source:disclosure", "topic:issuer_filing_official", "industry:Disclosure", "sub:Filing", "chain:Issuer filing document"],
            bridge_upgrade_template="disclosure bridge",
            bridge_upgrade_next_action="collect issuer-clear row first",
            bridge_seed_target="seed filing topic + disclosure taxonomy",
            bridge_seed_followup="attach issuer code from the filing company",
            bridge_audit_scope="generic official directory context",
            bridge_scope_priority="outside initial 90% target",
            bridge_taxonomy_target="disclosure > filing",
            bridge_code_rule="wait for an issuer-clear filing before attaching a stock code",
            research_note="?リ옇?ｆ캆?쇳돦???ㅻ쾴??? ?꾩룇裕됵쭛?????繹?筌? ?롪틵?嶺뚯빘鍮쒒뇡???リ옇????怨쀫츋?묎퇌???????紐껊퉵??",
        ),
        ResearchEvidence(
            claim="?リ옇?ｆ캆??꾩룆梨띰쭫???筌먦끉??? ?롪틵?嶺뚯빘鍮뽳쭕??筌먦끉?????異???嶺? ?꾩룇裕됵쭛????關留???ㅻ쾴???잙??딀뤃?살쾸? ??⑤슡????얄뵛 ?熬곥룊?긺춯?뼿????㉱嶺??熬곣뫗????낅퉵??",
            source_url="https://www.fsc.go.kr/eng/pr010101/81778",
            source_tier="government",
            published_at="2024-02-26T00:00:00+09:00",
            affected_sector="value_up_policy",
            affected_themes=["value_up_policy"],
            affected_codes=[],
            confidence=0.8,
            score_eligible=False,
            theme_id="value_up_policy",
            theme_name="Value-up policy",
            theme_type="verified_policy",
            watch_reason="?롪틵?嶺뚯빘鍮뽳쭕??筌먦끉?????異녕춯?뼿嶺??낅슣?뽪룇??嶺뚯쉳?????⑤슡???? ???용????덈펲.",
        ),
        ResearchEvidence(
            claim="??⑥レ뵜 嶺뚮ㅄ維筌???? ??쒖구???잙??딀뤃?살쾸? ???덈츎 ??⑤슢???띠럾????깅턄嶺뚯솘?嶺? ???덈뻿 ???????꾩렮維뽬떋?섏뿉?嶺뚣볝늾???? ??????꾩룇瑗??????곕뻣???잙??딀뤃???熬곣뫀六???덈펲.",
            source_url="https://colab.ws/articles/10.1111/0022-1082.00146",
            source_tier="other",
            published_at="1999-08-01T00:00:00+09:00",
            affected_sector=None,
            affected_codes=[],
            confidence=0.75,
            score_eligible=False,
            research_note="Moskowitz?? Grinblatt????⑥レ뵜 嶺뚮ㅄ維筌?????낅슣?? 嶺뚮ㅄ維筌??????뚮봽????븐슜爰뽩슖????닿뎄??紐껊퉵??",
        ),
        ResearchEvidence(
            claim="繞벿살탪???낅슣?? 嶺뚮ㅄ維筌???? 3~12?띠룇裕???怨뺣뾼???롪틵???ル∥????熬??????嶺? 嶺뚯쉳????낅슣?뽪룇 ?筌뤾봇遊뷸ㅀ袁㏉▽빳???? ???용????덈펲.",
            source_url="https://ideas.repec.org/a/bla/jfinan/v48y1993i1p65-91.html",
            source_tier="other",
            published_at="1993-03-01T00:00:00+09:00",
            affected_sector=None,
            affected_codes=[],
            confidence=0.72,
            score_eligible=False,
            research_note="Jegadeesh?? Titman???롪퍒?????꾩렮維뽬떋?섏뿉?嶺뚣볝늾???諭紐드슖?る츊壤??????紐껊퉵??",
        ),
        ResearchEvidence(
            claim="嶺뚮ㅄ維筌?? ?熬곣뫁??? ?ル留??鰲????μ쪚????뉗뎽 ??뚮뜆???????ル留??????堉???롪퍊援???????곗꽑, ???곤폏???곌떠????뉗뎽?? ??ｌ뫒???洹먮봾裕??餓??????怨룻뒍 ??紐껊퉵??",
            source_url="https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2632705",
            source_tier="other",
            published_at="2015-07-19T00:00:00+09:00",
            affected_sector=None,
            affected_codes=[],
            confidence=0.7,
            score_eligible=False,
            research_note="Daniel??Moskowitz???롪퍒???????곤폏???곌떠????뉗뎽??嶺뚮씞?????ル쪇源덃뤆?쎛 ?熬곣뫀鍮??洹먮봾裕????? ?????怨쀬Ŧ ?곌랜??떋???紐껊퉵??",
        ),
        ResearchEvidence(
            claim="?롪퍔?←뵳???щ꼶 ?リ옇?↑???⑥レ뵜 ?β돦裕???怨력?? ???곤폏 ?롪틵???ル∥????熬??????????嶺? ?熬곣뫗????戮곗젍 ?怨뺣뾼????釉띾쐡????⑥뎽????ｋ걠??v1 ???吏???????븐슜????遊붋??⑤갭???紐껊퉵??",
            source_url="https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3473907",
            source_tier="other",
            published_at="2019-09-30T00:00:00+09:00",
            affected_sector=None,
            affected_codes=[],
            confidence=0.62,
            score_eligible=False,
            research_note="??ㅻ쾴????⑥щ턄??嶺뚮씞?뗩뇡?㈑?outcome evidence?띠럾? ?癰?逾좂뼨??熬곥룊?긺춯?뼿??濾곌쑨?????????⑤슢?????㉱嶺???쒖굡???怨쀬Ŧ嶺??????紐껊퉵??",
        ),
    ]


def _longterm_universe_item_to_row(raw: dict[str, Any], *, scanned_at: str | None) -> RecommendationRowData:
    row = RecommendationRowData(
        rank=0,
        total_score=50.0,
        signal_state="RESEARCH_ONLY",
        code=str(raw.get("code") or "").strip(),
        name=str(raw.get("name") or "").strip(),
        group_key=str(raw.get("group_key") or "").strip(),
        pattern_name="LONGTERM_UNIVERSE",
        pattern_score=0.0,
        rs_score=50.0,
        quality_score=50.0,
        reason="longterm_universe_snapshot",
        gap20=0.0,
        gap60=0.0,
        atr=None,
        vol_ratio=None,
        scanned_at=scanned_at,
    )
    for key, value in raw.items():
        if key in {"code", "name", "group_key"}:
            continue
        try:
            setattr(row, key, value)
        except Exception:
            continue
    return row


def _longterm_rows_from_latest_snapshot(*, force_refresh: bool = False) -> tuple[list[Any], str | None]:
    payload = _load_or_build_longterm_universe_snapshot_payload(force_refresh=force_refresh)
    items = payload.get("items") if isinstance(payload, dict) else []
    if not isinstance(items, list):
        return [], None
    scanned_at = str(payload.get("generated_at") or "").strip() or None
    rows = [
        _longterm_universe_item_to_row(raw, scanned_at=scanned_at)
        for raw in items
        if isinstance(raw, dict) and str(raw.get("code") or "").strip()
    ]
    return rows, scanned_at


def _attach_longterm_review_delta(board: dict[str, Any], service: LongTermResearchService | None = None) -> dict[str, Any]:
    copied = dict(board)
    service = service or _build_longterm_service()
    journal = _build_longterm_review_journal()
    reviews = [item for item in journal.load().get("reviews", []) if isinstance(item, dict)]
    copied["latest_review_delta"] = service.compare_board_to_review(board=copied, review_entry=reviews[0] if reviews else None)
    copied["scenario_review"] = service.build_scenario_review(copied, latest_delta=copied["latest_review_delta"])
    return copied


def _load_longterm_issue_items_for_shared_workspace() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    classifier = _build_longterm_issue_classifier()
    queue_payload = _load_longterm_issue_queue_payload(_build_longterm_issue_queue_store(), persist_repairs=True)
    items = [_issue_response_item(item) for item in queue_payload.get("items", []) if isinstance(item, dict)]
    return items, classifier.classifier_status()


def _attach_longterm_shared_group_workspace(
    board: dict[str, Any],
    *,
    scan_rows: list[Any] | None = None,
) -> dict[str, Any]:
    copied = dict(board)
    if scan_rows is None:
        scan_rows, _ = _longterm_rows_from_latest_snapshot(force_refresh=False)
    issue_items, classifier_status = _load_longterm_issue_items_for_shared_workspace()
    store_payload = normalize_shared_group_store(_build_longterm_shared_group_store().load())
    copied["shared_group_workspace"] = build_shared_group_workspace(
        candidates=[item for item in copied.get("candidates", []) if isinstance(item, dict)],
        issue_items=issue_items,
        scan_rows=scan_rows,
        store_payload=store_payload,
        now=datetime.now(_KST),
        llm_assist_available=bool((classifier_status or {}).get("llm_configured")),
    )
    return copied


def _current_longterm_shared_group_workspace() -> dict[str, Any]:
    service = _build_longterm_service()
    rows, _ = _longterm_rows_from_latest_snapshot(force_refresh=False)
    board = _attach_longterm_shared_group_workspace(_load_or_build_longterm_board(service), scan_rows=rows)
    workspace = board.get("shared_group_workspace")
    return workspace if isinstance(workspace, dict) else {
        "schema_version": 1,
        "shadow_only": True,
        "hierarchy_depth_limit": 1,
        "parents": [],
        "issue_catalog": [],
        "group_catalog": [],
        "recent_changes": [],
        "counts": {
            "parent_count": 0,
            "child_count": 0,
            "user_parent_count": 0,
            "user_child_count": 0,
            "issue_count": 0,
            "official_issue_count": 0,
            "major_news_issue_count": 0,
            "pending_issue_count": 0,
        },
        "workflow": {
            "automatic_recommendation": "always_on",
            "review_cadence": "weekly",
            "llm_assist_available": False,
            "weekly_review_due_count": 0,
        },
        "labels": {
            "research_ctx": "?洹먮봽?ｇ뇖?CTX",
            "execution_ctx": "???덈뺄 CTX(???熬곣뫗??",
        },
    }


def _serialize_filter_preset(criteria: FilterCriteria) -> dict[str, Any]:
    return {
        "patterns": criteria.patterns,
        "ma_states": criteria.ma_states,
        "min_pattern_score": criteria.min_pattern_score,
        "min_rs_score": criteria.min_rs_score,
        "min_similarity": criteria.min_similarity,
        "group_keys": criteria.group_keys,
        "gap20_min": criteria.gap20_min,
        "gap20_max": criteria.gap20_max,
        "atr_max": criteria.atr_max,
        "gap60_min": criteria.gap60_min,
        "gap60_max": criteria.gap60_max,
        "pullback20_min": criteria.pullback20_min,
        "pullback20_max": criteria.pullback20_max,
        "rebound20_min": criteria.rebound20_min,
        "rebound20_max": criteria.rebound20_max,
        "vol_ratio_min": criteria.vol_ratio_min,
        "vol_ratio_max": criteria.vol_ratio_max,
        "recent_ma_event": criteria.recent_ma_event,
        "recent_drop_recovery_event": criteria.recent_drop_recovery_event,
        "comparison_rules": [
            {
                "enabled": rule.enabled,
                "left": rule.left,
                "operator": rule.operator,
                "right_mode": rule.right_mode,
                "right": rule.right,
                "value": rule.value,
                "within_days": rule.within_days,
            }
            for rule in criteria.comparison_rules
        ],
    }


# ??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫
# A. ??蹂μ쟽??嶺뚮ㅄ維뽨빳?API
# ??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫

@app.get("/api/signals/bullish", summary="List bullish signals")
def get_bullish_signals(
    n: int = Query(50, ge=1, le=500, description="Number of items to return"),
    preset: Optional[str] = Query(None, description="Optional preset filter"),
):
    rows = get_top_recommendations(n=n, signal_filter="bullish", preset=preset)
    return _ok([_row_to_dict(r) for r in rows], total=len(rows))


@app.get("/api/signals/bearish", summary="List bearish signals")
def get_bearish_signals(
    n: int = Query(50, ge=1, le=500),
):
    rows = get_top_recommendations(n=n, signal_filter="bearish")
    return _ok([_row_to_dict(r) for r in rows], total=len(rows))


@app.get("/api/signals/breakdown", summary="List breakdown signals")
def get_breakdown_signals(
    n: int = Query(50, ge=1, le=500),
):
    rows = get_top_recommendations(n=n, signal_filter="breakdown")
    return _ok([_row_to_dict(r) for r in rows], total=len(rows))


@app.get("/api/signals/search", summary="Search signals")
def search_signals(
    keyword: Optional[str] = Query(None, description="??リ턁???턀?븐뼔援????裕????藥????"),
    group: Optional[str] = Query(None, description="Group key filter"),
    pattern: Optional[str] = Query(None, description="????섊춯?(TIGHT_BASE ??"),
    min_score: float = Query(0.0, ge=0.0, description="Minimum total score"),
    signal_filter: str = Query("all", description="all / bullish / bearish / breakdown"),
):
    rows = search_recommendations(
        keyword=keyword, group=group, pattern=pattern,
        min_total_score=min_score, signal_filter=signal_filter,
    )
    return _ok([_row_to_dict(r) for r in rows], total=len(rows))


# ??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫
# B. ??リ턁????⑤㈇??API
# ??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫

@app.get("/api/scan/results", summary="Get scan results")
def get_scan_results(
    keyword: Optional[str] = Query(None, description="Keyword for code or name search"),
    signal_filter: str = Query("all", description="all / bullish / bearish / breakdown"),
    preset: Optional[str] = Query(None, description="Optional preset filter"),
):
    built_rows = _build_scan_rows()
    rows = [row for row, _ in built_rows]
    snapshot_lookup = {snapshot_row.code: snapshot_row for _, snapshot_row in built_rows}

    if preset and preset in FILTER_PRESETS:
        rows = apply_main_filter(rows, FILTER_PRESETS[preset])

    if keyword:
        needle = keyword.strip().lower()
        rows = [row for row in rows if needle in row.code.lower() or needle in row.name.lower()]

    if signal_filter == "bullish":
        rows = [row for row in rows if row.signal_state == "BULLISH_CANDIDATE"]
    elif signal_filter == "bearish":
        rows = [row for row in rows if row.signal_state == "BEARISH_WATCH"]
    elif signal_filter == "breakdown":
        rows = [row for row in rows if row.signal_state == "BREAKDOWN"]

    def _sort_key(item: MainRowData) -> tuple[float, float, float, str]:
        snapshot_row = snapshot_lookup.get(item.code)
        total_score = _raw_float(getattr(snapshot_row, "total_score", None)) or 0.0
        bullish_score = _raw_float(getattr(snapshot_row, "bullish_score", None)) or 0.0
        pattern_score = _raw_float(item.pattern_score) or 0.0
        return (total_score, bullish_score, pattern_score, item.code)

    rows.sort(key=_sort_key, reverse=True)
    payload = [_main_row_to_dict(row, snapshot_lookup[row.code]) for row in rows if row.code in snapshot_lookup]
    return _ok(payload, total=len(payload))


@app.get("/api/stocks/{code}", summary="??リ턁????⑤㈇??(???고돩???リ옇?↑?")
def get_stock(code: str):
    row = get_stock_detail(code.upper())
    if row is None:
        raise _err(404, "NOT_FOUND", "??リ턁???嶺뚢돦堉??????怨룸????덈펲.")
    payload = _row_to_dict(row)
    if not payload.get("scanned_at"):
        meta = get_snapshot_meta()
        if isinstance(meta, dict):
            payload["scanned_at"] = meta.get("scanned_at")
    return _ok(payload)


@app.get("/api/stocks/{code}/chart", summary="??リ턁??嶺뚢뼰維????⑥щ턄??(???고돩???リ옇?↑???瑜귣뭵)")
def get_stock_chart(
    code: str,
    period: int = Query(120, ge=20, le=3000, description="?브퀗?????源낅빢"),
):
    """
    嶺뚢뼰維??OHLCV ??⑥щ턄??

    ?낅슣??? ??? OpenAPI(32-bit COM)??FastAPI ???댁읉??戮?뱺??嶺뚯쉳????筌뤾쑵???釉띾쐝?.
         ?熬곣뫗??????고돩??룸갭????브퀗????띠럾??繞③뇡???瑜귣뭵 ??븐슜?뗧춯??꾩룇瑗???類ｋ펲.
         ???깆젷 OHLCV ?꾩룄?ｈ굢???熬곣뫗???濡?듆 PyQt5 ?繹먮끏????곌랙?х뙴?嶺?흮?????????熬곣뫗???濡ル펲.
    """
    code = code.upper()
    row = get_stock_detail(code)
    if row is None:
        raise _err(404, "NOT_FOUND", "??リ턁???嶺뚢돦堉??????怨룸????덈펲.")
    df = _load_chart_daily_df(code)
    candles = _to_chart_candles(df, period)

    if not candles:
        raise _err(404, "CHART_CACHE_MISSING", f"???⑥빵??嶺?흮??븍ご?繞벿뮻???들뇡?彛? 嶺뚮쪇沅?쭛???鍮?? cache/daily/{code}.pkl ???裕?live refresh ??⑤객臾???筌먦끉逾??琉얠돪??")

    closes = pd.to_numeric(df["close"], errors="coerce")
    box_upper = _safe_number(closes.tail(40).max(), 2)
    box_lower = _safe_number(closes.tail(40).min(), 2)
    foreign_avg, foreign_avg_source = _resolve_chart_foreign_avg(row, df)
    payload = {
        "code": code,
        "name": row.name,
        "period": period,
        "box_upper": box_upper,
        "box_lower": box_lower,
        "candles": candles,
        "foreign_avg": foreign_avg,
        "foreign_avg_source": foreign_avg_source,
    }
    if foreign_avg_source == "close_placeholder":
        payload["_note"] = "foreign_avg???熬곣뫗??close ?リ옇?↑?placeholder ????㎪뤆??????덈펲."
    return _ok(payload)

class _AccountCredentialBody(BaseModel):
    account_hint: str = ""
    password: str


class _LongTermRefreshBody(BaseModel):
    evidence_items: list[dict[str, Any]] = []


class _LongTermIssueQueueBody(BaseModel):
    items: list[dict[str, Any]] = []


class _LongTermIssueClassifyBody(BaseModel):
    items: list[dict[str, Any]] = []
    save_results: bool = True
    classify_only_pending: bool = False


class _LongTermIssueCollectBody(BaseModel):
    theme_ids: list[str] = []
    codes: list[str] = []
    include_theme_news: bool | None = None
    include_stock_events: bool | None = None
    max_themes: int = 5
    max_codes: int = 20
    save_results: bool = True


class _LongTermIssuePromoteBody(BaseModel):
    issue_ids: list[str] = []
    approve_before_promote: bool = True


class _LongTermIssueOperatorStateBody(BaseModel):
    issue_id: str
    seen: bool | None = None
    hidden: bool | None = None
    review_status: str | None = None
    mapping_audit_status: str | None = None


class _LongTermApplyMappingSuggestionBody(BaseModel):
    suggestion_type: str
    target_key: str
    issue_ids: list[str] = []


class _LongTermBatchExportLogBody(BaseModel):
    batch_key: str
    row_count: int
    codes: list[str] = []
    source: str = "ui_export"


class _LongTermReviewCaptureBody(BaseModel):
    note: str = ""
    max_candidates: int = 30


class _LongTermSharedGroupUpsertBody(BaseModel):
    group_id: str | None = None
    parent_group_id: str | None = None
    name: str
    description: str = ""
    display_order: int = 0


class _LongTermSharedGroupDeleteBody(BaseModel):
    group_id: str


class _LongTermSharedGroupMembershipBody(BaseModel):
    group_id: str
    codes: list[str] = []


class _LongTermSharedIssueMappingBody(BaseModel):
    issue_id: str
    linked_group_ids: list[str] = []
    approved_state: str = "suggested"
    matched_reason: str = ""
    confidence: float | None = None
    source_type: str = "other"
    age_days: float | None = None
    llm_assisted: bool = False


_LongTermRefreshBody.model_rebuild()
_LongTermIssueQueueBody.model_rebuild()
_LongTermIssueClassifyBody.model_rebuild()
_LongTermIssueCollectBody.model_rebuild()
_LongTermIssuePromoteBody.model_rebuild()
_LongTermIssueOperatorStateBody.model_rebuild()
_LongTermApplyMappingSuggestionBody.model_rebuild()
_LongTermBatchExportLogBody.model_rebuild()
_LongTermReviewCaptureBody.model_rebuild()
_LongTermSharedGroupUpsertBody.model_rebuild()
_LongTermSharedGroupDeleteBody.model_rebuild()
_LongTermSharedGroupMembershipBody.model_rebuild()
_LongTermSharedIssueMappingBody.model_rebuild()


@app.post("/api/account/runtime-credentials", summary="Runtime account credential update")
def account_runtime_credentials(body: _AccountCredentialBody):
    try:
        payload = _get_web_shell_service().set_runtime_account_credentials(
            account_hint=body.account_hint,
            password=body.password,
        )
    except ValueError as exc:
        raise _err(400, "INVALID_ACCOUNT_CREDENTIALS", str(exc))
    return _ok(payload)


class _WatchlistAddBody(BaseModel):
    code: str
    name: str = ""


class _AutotradeModeBody(BaseModel):
    mode: str


class _AutotradeStartBody(BaseModel):
    mode: str | None = None
    confirm_live: bool = False


class _AutotradeStopBody(BaseModel):
    source: str = "api"
    reason: str = "manual_stop"


class _AutotradeContextBrakeBody(BaseModel):
    enabled: bool
    confirm_disable: bool = False
    source: str = "api"


class _AutotradeNewBuysPauseBody(BaseModel):
    enabled: bool
    reason: str = "operator_risk_exit"
    source: str = "api"


class _AutotradeCancelLiveOrdersBody(BaseModel):
    confirm_live: bool = False
    reason: str = "operator_cancel"
    code: str | None = None
    side: str | None = None


class _GatewayQuotesBody(BaseModel):
    codes: list[str]
    mode: str = "cache"
    require_live: bool = False


class _GatewayOrderBody(BaseModel):
    side: str
    code: str
    qty: int
    price_type: str = "limit"
    limit_price: float | None = None
    strategy_ref: str = ""
    idempotency_key: str = ""
    confirm_live: bool = False
    account_no: str | None = None
    gateway_session_id: str | None = None


class _GatewayLiveOrdersConfigBody(BaseModel):
    enable_live_orders: bool = True
    max_order_qty: int
    max_order_value: float
    confirm_live_orders: bool = False


class _GatewayChejanEventsBody(BaseModel):
    limit: int = 200


@app.get("/api/watchlist/{user_id}", summary="Get watchlist")
def get_watchlist(user_id: str):
    items = _watchlist_store.get_watchlist(user_id)
    return _ok({
        "user_id": user_id,
        "total": len(items),
        "items": [{"code": it.code, "name": it.name, "added_at": it.added_at} for it in items],
    })


@app.post("/api/watchlist/{user_id}", summary="??㉱??鴉딅슪彛??怨뺣뼺?")
def add_watchlist(user_id: str, body: _WatchlistAddBody):
    added = _watchlist_store.add_item(user_id, body.code.upper(), body.name)
    if not added:
        raise _err(409, "ALREADY_EXISTS", "???? ??㉱??鴉딅슪彛?諛명뱺 ???곕????덈펲.")
    return _ok({"code": body.code.upper(), "name": body.name, "message": "??㉱??鴉딅슪彛?諛명뱺 ?怨뺣뼺???琉????鍮??"})


@app.delete("/api/watchlist/{user_id}/{code}", summary="Remove watchlist item")
def remove_watchlist(user_id: str, code: str):
    removed = _watchlist_store.remove_item(user_id, code.upper())
    if not removed:
        raise _err(404, "NOT_FOUND", "??㉱??鴉딅슪彛?諛명뱺????リ턁???嶺뚢돦堉??????怨룸????덈펲.")
    return _ok({"ok": True, "code": code.upper(), "message": "??㉱??鴉딅슪彛?諛명뱺????蹂ㅽ깴??琉????鍮??"})


@app.get("/api/watchlist/{user_id}/signals", summary="Get watchlist signals")
def get_watchlist_signals(
    user_id: str,
    include_events: bool = Query(True, description="???繹????븐슜???熬곣뫀援????????"),
    use_sample_data: bool = Query(False, description="?筌? provider 亦껋꼶梨룩굢寃쇱물?????臾먰깵 ??⑥щ턄?????????"),
    max_event_age_minutes: int = Query(30, ge=1, le=1440, description="???繹??嶺?흮??嶺뚣끉裕? ??ル쪇????蹂?뜟(??"),
):
    """??㉱??鴉딅슪彛?嶺뚮ㅄ維뽨빳?ぢ????고돩??룸?諭??브퀗????琉우뿰 ??蹂μ쟽???筌먲퐢沅???꾩룇瑗???類ｋ펲."""
    items = _watchlist_store.get_watchlist(user_id)
    snap = load_snapshot_json(DEFAULT_SNAPSHOT_PATH)
    snap_map = {r.code: r for r in snap.items} if snap else {}

    result = []
    for it in items:
        row = snap_map.get(it.code)
        entry: dict = {"code": it.code, "name": it.name, "added_at": it.added_at}
        if row:
            row_data = _row_to_dict(row)
            entry.update({
                "name": row.name or it.name or it.code,
                "signal_state": row_data.get("signal_state"),
                "bullish_score": row_data.get("bullish_score"),
                "bearish_score": row_data.get("bearish_score"),
                "breakdown_score": row_data.get("breakdown_score"),
                "total_score": row_data.get("total_score"),
                "pattern_name": row_data.get("pattern_name"),
                "pattern": row_data.get("pattern"),
                "rs_score": row_data.get("rs_score"),
                "risk_reasons": row_data.get("risk_reasons", []),
                "action_hint": row_data.get("action_hint"),
                "last_risk_summary": (row_data.get("risk_reasons") or [""])[0],
                "in_snapshot": True,
                "last_event_summary": "",  # placeholder
            })
        else:
            entry.update({
                "signal_state": None,
                "bearish_score": None,
                "breakdown_score": None,
                "risk_reasons": [],
                "action_hint": "??㉱嶺????",
                "last_risk_summary": "",
                "in_snapshot": False,
                "note": "Not present in the latest snapshot.",
            })
        result.append(entry)
    if include_events and result:
        result = build_watchlist_signal_entries_with_events(
            result,
            provider=_resolve_event_provider(use_sample_data=use_sample_data),
            cache_store=_event_store,
            max_age_minutes=max_event_age_minutes,
        )

    result.sort(key=_watchlist_signal_sort_key)
    scanned_at = snap.scanned_at if snap else None
    return _ok({"user_id": user_id, "scanned_at": scanned_at, "items": result, "total": len(result)})


@app.get("/api/watchlist/{user_id}/issues", summary="Get watchlist issues")
def get_watchlist_issues(
    user_id: str,
    use_sample_data: bool = Query(False, description="?筌? provider 亦껋꼶梨룩굢寃쇱물?????臾먰깵 ??⑥щ턄?????????"),
    max_age_minutes: int = Query(30, ge=1, le=1440, description="???繹??嶺?흮??嶺뚣끉裕? ??ル쪇????蹂?뜟(??"),
):
    items = _watchlist_store.get_watchlist(user_id)
    provider = _resolve_event_provider(use_sample_data=use_sample_data)

    out: list[dict[str, Any]] = []
    for it in items:
        req = StockEventRequest(code=it.code.upper(), name=it.name, group_key=None)
        payload = build_stock_event_payload_from_provider(
            req,
            provider=provider,
            cache_store=_event_store,
            max_age_minutes=max_age_minutes,
        )
        out.append({
            "code": it.code,
            "name": it.name,
            "added_at": it.added_at,
            "issue": payload,
        })

    out.sort(key=lambda x: (x["issue"].get("event_severity") or 0), reverse=True)
    return _ok({"user_id": user_id, "total": len(out), "items": out})


# ??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫
# D. 嶺뚮∥?? API
# ??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫

@app.get("/api/meta/snapshot", summary="Get snapshot metadata")
def meta_snapshot():
    meta = get_snapshot_meta()
    snap = load_snapshot_json(DEFAULT_SNAPSHOT_PATH)
    cache_summary = _read_universe_cache_summary(snapshot_scanned_at=meta.get("scanned_at") or (snap.scanned_at if snap else None))
    return _ok({
        "scanned_at": meta.get("scanned_at"),
        "total_scanned": meta.get("total_items", 0),
        "signal_counts": meta.get("signal_counts", {}),
        "weights": {
            "rs": snap.weights.rs,
            "pattern": snap.weights.pattern,
            "quality": snap.weights.quality,
        } if snap else None,
        "schema_version": snap.schema_version if snap else None,
        "universe_total": cache_summary["universe_total"],
        "universe_updated_at": cache_summary["universe_updated_at"],
        "snapshot_updated_at": cache_summary["snapshot_updated_at"],
        "snapshot_is_stale": cache_summary["snapshot_is_stale"],
        "snapshot_age_minutes": cache_summary["snapshot_age_minutes"],
        "snapshot_stale_delta_minutes": cache_summary["snapshot_stale_delta_minutes"],
        "snapshot_stale_guard_active": cache_summary["snapshot_stale_guard_active"],
    })


@app.get("/api/meta/filters", summary="Get filter metadata")
def meta_filters():
    weight_list = {
        name: {"rs": w.rs, "pattern": w.pattern, "quality": w.quality}
        for name, w in WEIGHT_PRESETS.items()
    }
    filter_list = {name: _serialize_filter_preset(c) for name, c in FILTER_PRESETS.items()}
    snap = load_snapshot_json(DEFAULT_SNAPSHOT_PATH)
    group_keys = sorted({r.group_key for r in snap.items}) if snap else []
    default_patterns = {"EARLY_TURN", "TIGHT_BASE", "BREAKOUT_READY", "UP_CHANNEL", "EXTENDED", "WEAK_MIXED", "NONE"}
    snapshot_patterns = {r.pattern_name for r in snap.items} if snap else set()
    pattern_names = sorted(default_patterns | snapshot_patterns)
    default_chart_conditions = {
        "BREAKOUT_READY",
        "EARLY_TURN",
        "TIGHT_BASE",
        "UP_CHANNEL",
        "WEAK_MIXED",
        "EXTENDED",
        "VOLUME_EXPANSION",
        "VOLATILITY_EXPANSION",
        "BOX_TOP_NEAR",
    }
    snapshot_chart_conditions = {
        condition
        for r in (snap.items if snap else [])
        for condition in (getattr(r, "chart_conditions", []) or [])
    }
    chart_conditions = sorted(default_chart_conditions | snapshot_chart_conditions)

    return _ok({
        "group_keys": group_keys,
        "pattern_names": pattern_names,
        "primary_chart_states": pattern_names,
        "chart_condition_options": chart_conditions,
        "signal_states": ["BULLISH_CANDIDATE", "BEARISH_WATCH", "BREAKDOWN", "NEUTRAL"],
        "sort_options": [
            {"value": "total_score", "label": "\uC885\uD569 \uC810\uC218"},
            {"value": "bullish_score", "label": "\uC0C1\uC2B9 \uC810\uC218"},
            {"value": "bearish_score", "label": "\uD558\uB77D \uACBD\uACE0 \uC810\uC218"},
            {"value": "breakdown_score", "label": "\uBD95\uAD34 \uACBD\uACE0 \uC810\uC218"},
            {"value": "rs_score", "label": "RS \uC810\uC218"},
            {"value": "pattern_score", "label": "\uCC28\uD2B8 \uC0C1\uD0DC\uAC12"},
            {"value": "gap20", "label": "20\uC77C\uC120 \uC774\uACA9"},
            {"value": "gap60", "label": "60\uC77C\uC120 \uC774\uACA9"},
            {"value": "ma120", "label": "120\uC77C\uC120"},
            {"value": "atr", "label": "ATR"},
            {"value": "vol_ratio", "label": "\uAC70\uB798\uB7C9 \uBE44\uC728"},
            {"value": "quality_score", "label": "\uD488\uC9C8 \uC810\uC218"},
            {"value": "scanned_at", "label": "\uC5C5\uB370\uC774\uD2B8"},
        ],
        "ma_state_options": _MA_STATE_OPTIONS,
        "recent_ma_event_options": _RECENT_MA_EVENT_OPTIONS,
        "recent_drop_event_options": _RECENT_DROP_EVENT_OPTIONS,
        "rule_field_options": _RULE_FIELD_OPTIONS,
        "rule_operator_options": _RULE_OPERATOR_OPTIONS,
        "within_day_options": _WITHIN_DAY_OPTIONS,
        "weight_presets": weight_list,
        "filter_presets": filter_list,
    })


@app.get("/api/dashboard", summary="Get dashboard payload")
def dashboard(
    user_id: str = Query("default", description="Watchlist user id"),
    preview: int = Query(5, ge=1, le=20, description="Number of preview items"),
):
    payload = _get_web_shell_service().get_dashboard(user_id=user_id, preview=preview)
    return _ok(payload)

@app.get("/api/account/auth-status", summary="Get account auth status")
def account_auth_status():
    return _ok(_get_web_shell_service().get_account_auth_status())


@app.get("/api/longterm/summary", summary="Long-term research board")
def longterm_summary():
    service = _build_longterm_service()
    rows, _ = _longterm_rows_from_latest_snapshot(force_refresh=False)
    board = _load_or_build_longterm_board(service)
    board = _attach_longterm_shared_group_workspace(board, scan_rows=rows)
    return _ok(_with_longterm_safety(board))


@app.post("/api/longterm/refresh", summary="Refresh long-term research board")
def longterm_refresh(body: _LongTermRefreshBody | None = None):
    service = _build_longterm_service()
    rows, scanned_at = _longterm_rows_from_latest_snapshot(force_refresh=True)
    evidence_items = _resolve_longterm_evidence_items(service, body)
    board = service.refresh_board(rows=rows, evidence_items=evidence_items, snapshot_scanned_at=scanned_at)
    board = _attach_longterm_review_delta(board, service)
    board = _attach_longterm_shared_group_workspace(board, scan_rows=rows)
    return _ok(_with_longterm_safety(board))


@app.get("/api/longterm/groups", summary="Shared RS/CTX group workspace")
def longterm_shared_groups():
    return _ok(_with_longterm_safety(_current_longterm_shared_group_workspace()))


@app.post("/api/longterm/groups/upsert", summary="Create or update a shared RS/CTX group")
def longterm_shared_group_upsert(body: _LongTermSharedGroupUpsertBody):
    store = _build_longterm_shared_group_store()
    before = normalize_shared_group_store(store.load())
    try:
        updated = upsert_shared_group(
            before,
            changed_at=datetime.now(_KST).isoformat(timespec="seconds"),
            group_id=body.group_id,
            parent_group_id=body.parent_group_id,
            name=body.name,
            description=body.description,
            display_order=int(body.display_order or 0),
        )
    except ValueError as exc:
        raise _err(400, "LONGTERM_GROUP_INVALID", str(exc)) from exc
    store.save(updated)
    group_id = body.group_id.strip() if isinstance(body.group_id, str) and body.group_id.strip() else ""
    if not group_id:
        before_ids = {
            item["group_id"]
            for item in before.get("groups", [])
            if isinstance(item, dict) and isinstance(item.get("group_id"), str) and item.get("group_id", "").strip()
        }
        after_ids = [
            item.get("group_id")
            for item in updated.get("groups", [])
            if isinstance(item, dict)
            and isinstance(item.get("group_id"), str)
            and item.get("group_id", "").strip()
            and item.get("group_id") not in before_ids
        ]
        if after_ids:
            group_id = after_ids[0].strip()
    return _ok(
        _with_longterm_safety(
            {
                "group_id": group_id or None,
                "workspace": _current_longterm_shared_group_workspace(),
            }
        )
    )


@app.post("/api/longterm/groups/delete", summary="Delete a shared RS/CTX group")
def longterm_shared_group_delete(body: _LongTermSharedGroupDeleteBody):
    store = _build_longterm_shared_group_store()
    updated = delete_shared_group(
        store.load(),
        changed_at=datetime.now(_KST).isoformat(timespec="seconds"),
        group_id=body.group_id,
    )
    store.save(updated)
    return _ok(_with_longterm_safety(_current_longterm_shared_group_workspace()))


@app.post("/api/longterm/groups/memberships", summary="Replace child-group memberships")
def longterm_shared_group_memberships(body: _LongTermSharedGroupMembershipBody):
    store = _build_longterm_shared_group_store()
    try:
        updated = replace_group_memberships(
            store.load(),
            changed_at=datetime.now(_KST).isoformat(timespec="seconds"),
            group_id=body.group_id,
            codes=body.codes,
        )
    except ValueError as exc:
        raise _err(400, "LONGTERM_GROUP_MEMBERSHIP_INVALID", str(exc)) from exc
    store.save(updated)
    return _ok(_with_longterm_safety(_current_longterm_shared_group_workspace()))


@app.post("/api/longterm/groups/issue-mapping", summary="Approve or adjust a shared group issue mapping")
def longterm_shared_group_issue_mapping(body: _LongTermSharedIssueMappingBody):
    store = _build_longterm_shared_group_store()
    updated = upsert_issue_mapping(
        store.load(),
        changed_at=datetime.now(_KST).isoformat(timespec="seconds"),
        issue_id=body.issue_id,
        linked_group_ids=body.linked_group_ids,
        approved_state=body.approved_state,
        matched_reason=body.matched_reason,
        confidence=body.confidence,
        source_type=body.source_type,
        age_days=body.age_days,
        llm_assisted=body.llm_assisted,
    )
    store.save(updated)
    return _ok(_with_longterm_safety(_current_longterm_shared_group_workspace()))


@app.get("/api/longterm/universe-audit", summary="Long-term universe and taxonomy audit")
def longterm_universe_audit():
    return _ok(_with_longterm_safety(_build_longterm_universe_audit()))


def _phase1500_lane_snapshot_for_export(
    report: dict[str, Any],
    *,
    lane_type: str | None,
    lane_label: str | None,
) -> dict[str, Any] | None:
    normalized_label = str(lane_label or "").strip() or None
    if normalized_label is None:
        return None
    normalized_type = str(lane_type or "").strip() or None
    phase1500 = report.get("phase_target_1500") if isinstance(report.get("phase_target_1500"), dict) else {}
    lanes = phase1500.get("daily_cache_priority_lanes") if isinstance(phase1500, dict) else []
    if not isinstance(lanes, list):
        return None
    for raw_lane in lanes:
        if not isinstance(raw_lane, dict):
            continue
        raw_label = str(raw_lane.get("lane_label") or "").strip() or None
        raw_type = str(raw_lane.get("lane_type") or "").strip() or None
        if raw_label != normalized_label:
            continue
        if normalized_type is not None and (raw_type or "lane") != normalized_type:
            continue
        return _normalize_phase1500_lane_snapshot(raw_lane)
    return None


@app.post("/api/longterm/universe-audit/log-batch-export", summary="Log a staged phase-1 batch export for operator tracking")
def longterm_universe_audit_log_batch_export(body: _LongTermBatchExportLogBody):
    before_report = _build_longterm_universe_audit()
    phase1500 = before_report.get("phase_target_1500") if isinstance(before_report.get("phase_target_1500"), dict) else {}
    source = str(body.source or "").strip()
    lane_source = source[len("ui_export:lane:") :] if source.startswith("ui_export:lane:") else ""
    lane_type = lane_source.split(":", 1)[0].strip() if lane_source else None
    lane_label = lane_source.split(":", 1)[1].strip() if lane_source and ":" in lane_source else None
    store = _build_longterm_issue_queue_store()
    queue_payload = _load_longterm_issue_queue_payload(store, persist_repairs=True)
    history = _normalize_phase1500_batch_export_history(queue_payload.get("phase1500_batch_export_history"))
    history.append(
        {
            "batch_key": str(body.batch_key or "").strip() or "unknown",
            "row_count": max(0, int(body.row_count or 0)),
            "exported_at": _longterm_issue_now_iso(),
            "source": source or "ui_export",
            "export_scope": "lane_export" if source.startswith("ui_export:lane:") else "ui_export",
            "lane_type": lane_type,
            "lane_label": lane_label,
            "sample_codes": _merge_unique_strings(body.codes)[:20],
            "recommended_batch_key": str(phase1500.get("recommended_batch_key") or "").strip() or None,
            "recommended_batch_count": int(phase1500.get("recommended_batch_count") or 0),
            "snapshot_before_export": _mapping_apply_metric_block(before_report),
            "lane_snapshot_before_export": _phase1500_lane_snapshot_for_export(
                before_report,
                lane_type=lane_type,
                lane_label=lane_label,
            ),
        }
    )
    queue_payload["phase1500_batch_export_history"] = history[-20:]
    queue_payload = _queue_payload_with_mapping_audit_snapshot(
        queue_payload,
        trigger="batch_export",
    )
    store.save(queue_payload)
    return _ok(_with_longterm_safety(_build_longterm_universe_audit()))


@app.get("/api/longterm/reviews", summary="Long-term review log with outcome tracking")
def longterm_reviews():
    service = _build_longterm_service()
    journal = _build_longterm_review_journal()
    payload = journal.load()
    reviews = [item for item in payload.get("reviews", []) if isinstance(item, dict)]
    enriched = []
    for item in reviews:
        copied = service.normalize_review_entry(item)
        copied["outcome"] = service.evaluate_review_outcomes(copied)
        enriched.append(copied)
    validation_gate = service.build_paper_validation_gate({"reviews": enriched})
    return _ok(
        _with_longterm_safety(
            {
                "schema_version": payload.get("schema_version", 1),
                "validation_gate": validation_gate,
                "reviews": enriched,
            }
        )
    )


@app.post("/api/longterm/reviews/capture", summary="Capture a manual long-term review snapshot")
def longterm_review_capture(body: _LongTermReviewCaptureBody | None = None):
    service = _build_longterm_service()
    board = service.load_cached_board()
    if board is None:
        rows, scanned_at = _longterm_rows_from_latest_snapshot(force_refresh=True)
        evidence_items = _longterm_evidence_from_config_file() or _default_longterm_evidence_items()
        board = service.build_board(rows=rows, evidence_items=evidence_items, snapshot_scanned_at=scanned_at)
    journal = _build_longterm_review_journal()
    body = body or _LongTermReviewCaptureBody()
    entry = service.capture_review_snapshot(
        board=board,
        journal=journal,
        note=body.note,
        max_candidates=max(1, min(100, int(body.max_candidates or 30))),
    )
    return _ok(_with_longterm_safety(entry))


@app.get("/api/longterm/taxonomy", summary="Long-term taxonomy")
def longterm_taxonomy():
    service = _build_longterm_service()
    board = _load_or_build_longterm_board(service)
    return _ok(_build_longterm_taxonomy_payload(board))


@app.get("/api/longterm/themes", summary="Long-term themes")
def longterm_themes():
    service = _build_longterm_service()
    board = _load_or_build_longterm_board(service)
    shared_state = _build_research_shared_service().load_state()
    payload = _with_longterm_freshness({"themes": list(shared_state.get("themes") or board.get("themes") or [])}, board)
    return _ok(_with_longterm_safety(payload))


@app.get("/api/longterm/theme-map", summary="Long-term theme map")
def longterm_theme_map():
    service = _build_longterm_service()
    board = _load_or_build_longterm_board(service)
    shared_state = _build_research_shared_service().load_state()
    payload = _build_longterm_theme_map_payload(board, shared_state=shared_state)
    return _ok(payload)


@app.get("/api/longterm/evidence", summary="Long-term evidence board")
def longterm_evidence():
    service = _build_longterm_service()
    board = _load_or_build_longterm_board(service)
    shared_state = _build_research_shared_service().load_state()
    return _ok(_build_longterm_evidence_payload(board, shared_state=shared_state))


@app.get("/api/longterm/issues", summary="Long-term weekly issue queue")
def longterm_issue_queue():
    classifier = _build_longterm_issue_classifier()
    shared_state = _build_research_shared_service().load_state()
    payload = _longterm_issue_queue_response(shared_state.get("issue_queue") or {"schema_version": 1, "items": []}, classifier)
    if not isinstance(payload.get("saved_evidence_repair_status"), dict) and isinstance(
        shared_state.get("saved_evidence_repair_status"), dict
    ):
        payload["saved_evidence_repair_status"] = shared_state.get("saved_evidence_repair_status")
    if not isinstance(payload.get("saved_raw_queue_repair_status"), dict):
        try:
            repaired_queue_payload = _load_longterm_issue_queue_payload(_build_longterm_issue_queue_store(), persist_repairs=True)
        except OSError:
            repaired_queue_payload = None
        if isinstance((repaired_queue_payload or {}).get("saved_raw_queue_repair_status"), dict):
            payload["saved_raw_queue_repair_status"] = repaired_queue_payload.get("saved_raw_queue_repair_status")
    return _ok(payload)


@app.post("/api/longterm/issues/upsert", summary="Upsert long-term weekly issue queue items")
def longterm_issue_queue_upsert(body: _LongTermIssueQueueBody | None = None):
    classifier = _build_longterm_issue_classifier()
    store = _build_longterm_issue_queue_store()
    queue_payload = _upsert_issue_queue_items(_load_longterm_issue_queue_payload(store, persist_repairs=True), body.items if body else [])
    queue_payload = _queue_payload_with_mapping_audit_snapshot(queue_payload, trigger="upsert")
    store.save(queue_payload)
    return _ok(_longterm_issue_queue_response(queue_payload, classifier))


@app.post("/api/longterm/issues/operator-state", summary="Update long-term weekly issue operator state")
def longterm_issue_queue_operator_state(body: _LongTermIssueOperatorStateBody):
    classifier = _build_longterm_issue_classifier()
    store = _build_longterm_issue_queue_store()
    queue_payload = _load_longterm_issue_queue_payload(store, persist_repairs=True)
    items = [item for item in queue_payload.get("items", []) if isinstance(item, dict)]
    issue_id = str(body.issue_id or "").strip()
    updated = False
    now_iso = _longterm_issue_now_iso()
    updated_items: list[dict[str, Any]] = []
    for item in items:
        copied = dict(item)
        if str(copied.get("issue_id") or "").strip() == issue_id:
            if body.seen is not None:
                copied["seen"] = bool(body.seen)
            if body.hidden is not None:
                copied["hidden"] = bool(body.hidden)
            if body.review_status is not None:
                copied["review_status"] = str(body.review_status).strip() or copied.get("review_status") or "pending"
            if body.mapping_audit_status is not None:
                audit_status = str(body.mapping_audit_status).strip()
                copied["mapping_audit_status"] = audit_status
                copied["mapping_audited_at"] = now_iso if audit_status else None
            copied["updated_at"] = now_iso
            updated = True
        updated_items.append(copied)
    if not updated:
        raise _err(404, "LONGTERM_ISSUE_NOT_FOUND", "Issue queue item was not found.")
    queue_payload = _issue_queue_payload_with_items(queue_payload, updated_items)
    queue_payload = _queue_payload_with_mapping_audit_snapshot(queue_payload, trigger="operator_state", captured_at=now_iso)
    store.save(queue_payload)
    return _ok(_longterm_issue_queue_response(queue_payload, classifier))


@app.post("/api/longterm/issues/apply-mapping-suggestion", summary="Apply an operator-approved mapping suggestion into research config")
def longterm_apply_mapping_suggestion(body: _LongTermApplyMappingSuggestionBody):
    before_report = _build_longterm_universe_audit()
    service = _build_longterm_service()
    classifier = _build_longterm_issue_classifier(service)
    store = _build_longterm_issue_queue_store()
    queue_payload = _load_longterm_issue_queue_payload(store, persist_repairs=True)
    queue_response = _longterm_issue_queue_response(queue_payload, classifier)
    suggestions = [
        item
        for item in queue_response.get("mapping_improvement_suggestions", [])
        if isinstance(item, dict)
    ]
    suggestion = next(
        (
            item
            for item in suggestions
            if str(item.get("suggestion_type") or "").strip() == str(body.suggestion_type or "").strip()
            and str(item.get("target_key") or "").strip() == str(body.target_key or "").strip().lower()
        ),
        None,
    )
    if suggestion is None:
        raise _err(404, "LONGTERM_MAPPING_SUGGESTION_NOT_FOUND", "Mapping suggestion was not found in the current issue queue.")
    if not bool(suggestion.get("apply_supported", False)):
        raise _err(
            409,
            "LONGTERM_MAPPING_SUGGESTION_MANUAL_ONLY",
            "This mapping suggestion requires manual operator review and cannot be auto-applied.",
        )

    target_path, updated_config = _apply_mapping_suggestion_config(suggestion)
    _write_json_file_best_effort(target_path, updated_config)

    selected_issue_ids = {
        str(value).strip()
        for value in (body.issue_ids or suggestion.get("issue_ids") or [])
        if str(value).strip()
    }
    refreshed_service = _build_longterm_service()
    refreshed_classifier = _build_longterm_issue_classifier(refreshed_service)
    updated_queue, reclassified_count = _reclassify_issue_queue_after_mapping_apply(
        queue_payload,
        selected_issue_ids,
        refreshed_classifier,
    )
    updated_queue = _queue_payload_with_mapping_audit_snapshot(updated_queue, trigger="apply_mapping_suggestion")
    store.save(updated_queue)
    after_report = _build_longterm_universe_audit()
    impact_summary = _build_mapping_apply_impact_summary(
        suggestion_type=str(suggestion.get("suggestion_type") or ""),
        target_key=str(suggestion.get("target_key") or ""),
        applied_at=_longterm_issue_now_iso(),
        before_report=before_report,
        after_report=after_report,
    )
    impact_history = _normalize_mapping_apply_impact_history(updated_queue.get("mapping_apply_impact_history"))
    impact_history.append(impact_summary)
    updated_queue["last_mapping_apply_impact"] = impact_summary
    updated_queue["mapping_apply_impact_history"] = impact_history[-10:]
    store.save(updated_queue)
    refreshed_queue = _longterm_issue_queue_response(updated_queue, refreshed_classifier)
    return _ok(
        {
            "applied": {
                "suggestion_type": str(suggestion.get("suggestion_type") or ""),
                "target_key": str(suggestion.get("target_key") or ""),
                "proposal_target_file": str(suggestion.get("proposal_target_file") or ""),
                "issue_ids": sorted(selected_issue_ids),
                "applied_issue_count": len(selected_issue_ids),
                "reclassified_count": reclassified_count,
            },
            "impact_summary": impact_summary,
            "queue": refreshed_queue,
        }
    )


@app.post("/api/longterm/issues/classify", summary="Classify long-term weekly issue queue items")
def longterm_issue_queue_classify(body: _LongTermIssueClassifyBody | None = None):
    classifier = _build_longterm_issue_classifier()
    store = _build_longterm_issue_queue_store()
    queue_payload = _load_longterm_issue_queue_payload(store, persist_repairs=True)
    if body and body.items:
        queue_payload = _upsert_issue_queue_items(queue_payload, body.items)
    items = [item for item in queue_payload.get("items", []) if isinstance(item, dict)]
    targets = items
    if body and body.classify_only_pending:
        targets = [item for item in items if not isinstance(item.get("classification"), dict) or str(item.get("review_status") or "pending") == "pending"]
    classified_by_id = {
        str(item.get("issue_id") or ""): classifier.classify_issue(item)
        for item in targets
        if str(item.get("issue_id") or "").strip()
    }
    updated_items: list[dict[str, Any]] = []
    now_iso = _longterm_issue_now_iso()
    for item in items:
        issue_id = str(item.get("issue_id") or "").strip()
        classification = classified_by_id.get(issue_id)
        if classification:
            copied = dict(item)
            copied["classification"] = classification
            copied = _project_issue_classification_to_raw(copied, classification)
            copied["review_status"] = "ai_draft"
            copied["classified_at"] = classification.get("classified_at") or now_iso
            copied["updated_at"] = now_iso
            updated_items.append(copied)
        else:
            updated_items.append(item)
    queue_payload = _issue_queue_payload_with_items(queue_payload, updated_items)
    queue_payload = _queue_payload_with_mapping_audit_snapshot(queue_payload, trigger="classify", captured_at=now_iso)
    if body is None or body.save_results:
        store.save(queue_payload)
    response = _longterm_issue_queue_response(queue_payload, classifier)
    response["classified_count"] = len(classified_by_id)
    return _ok(response)


@app.post("/api/longterm/issues/collect", summary="Collect long-term weekly issue queue items from rule-based search")
def longterm_issue_queue_collect(body: _LongTermIssueCollectBody | None = None):
    service = _build_longterm_service()
    classifier = _build_longterm_issue_classifier(service)
    collector = _build_longterm_issue_collector(service)
    store = _build_longterm_issue_queue_store()
    include_theme_news = True
    include_stock_events = False
    if body is not None:
        include_theme_news = bool(body.include_theme_news) if body.include_theme_news is not None else (bool(body.theme_ids) or not bool(body.codes))
        include_stock_events = bool(body.include_stock_events) if body.include_stock_events is not None else bool(body.codes)
    collection = collector.collect(
        theme_ids=body.theme_ids if body else None,
        codes=body.codes if body else None,
        include_theme_news=include_theme_news,
        include_stock_events=include_stock_events,
        max_themes=5 if body is None else int(body.max_themes),
        max_codes=20 if body is None else int(body.max_codes),
    )
    collected_items = [item for item in collection.get("items", []) if isinstance(item, dict)]
    queue_payload = _upsert_issue_queue_items(_load_longterm_issue_queue_payload(store, persist_repairs=True), collected_items)
    collected_issue_ids = {
        str(item.get("issue_id") or "").strip()
        for item in collected_items
        if str(item.get("issue_id") or "").strip()
    }
    now_iso = _longterm_issue_now_iso()
    classified_count = 0
    updated_items: list[dict[str, Any]] = []
    for item in queue_payload.get("items", []):
        copied = dict(item)
        issue_id = str(copied.get("issue_id") or "").strip()
        if issue_id and issue_id in collected_issue_ids:
            copied["classification"] = classifier.classify_issue(copied)
            copied = _project_issue_classification_to_raw(copied, copied["classification"])
            copied["review_status"] = "ai_draft"
            copied["classified_at"] = copied["classification"].get("classified_at") or now_iso
            copied["updated_at"] = now_iso
            classified_count += 1
        updated_items.append(copied)
    queue_payload = _issue_queue_payload_with_items(queue_payload, updated_items)
    collected_response_items = [
        _issue_response_item(item)
        for item in updated_items
        if str(item.get("issue_id") or "").strip() in collected_issue_ids
    ]
    collect_summary = _build_issue_collect_summary(
        collected_response_items,
        captured_at=str(collection.get("collected_at") or now_iso),
        collected_count=len(collected_items),
        classified_count=classified_count,
        collector_mode=str(collection.get("collector_mode") or "rule_based"),
        source_readiness=collection.get("source_readiness") if isinstance(collection.get("source_readiness"), dict) else None,
    )
    queue_payload["last_collect_summary"] = collect_summary
    queue_payload = _queue_payload_with_mapping_audit_snapshot(queue_payload, trigger="collect", captured_at=now_iso)
    if body is None or body.save_results:
        store.save(queue_payload)
    response = _longterm_issue_queue_response(queue_payload, classifier)
    response["collector"] = {
        "collected_at": collection.get("collected_at"),
        "collector_mode": collection.get("collector_mode") or "rule_based",
        "stats": collection.get("stats") or {},
        "source_readiness": collection.get("source_readiness") if isinstance(collection.get("source_readiness"), dict) else {},
        "scoped_summary": collect_summary,
    }
    response["collected_count"] = len(collected_items)
    response["classified_count"] = classified_count
    return _ok(response)


@app.post("/api/longterm/issues/promote", summary="Promote approved long-term issue queue items into board refresh")
def longterm_issue_queue_promote(body: _LongTermIssuePromoteBody | None = None):
    service = _build_longterm_service()
    classifier = _build_longterm_issue_classifier(service)
    store = _build_longterm_issue_queue_store()
    queue_payload = _load_longterm_issue_queue_payload(store, persist_repairs=True)
    issue_ids = {str(value).strip() for value in (body.issue_ids if body else []) if str(value).strip()}
    items = [item for item in queue_payload.get("items", []) if isinstance(item, dict)]
    selected: list[dict[str, Any]] = []
    now_iso = _longterm_issue_now_iso()
    updated_items: list[dict[str, Any]] = []
    for item in items:
        copied = dict(item)
        review_status = str(copied.get("review_status") or "pending")
        selected_now = bool(issue_ids and str(copied.get("issue_id") or "") in issue_ids) or (not issue_ids and review_status in {"approved", "operator_approved"})
        if selected_now and body and body.approve_before_promote:
            copied["review_status"] = "operator_approved"
            copied["updated_at"] = now_iso
        if selected_now and str(copied.get("review_status") or "") in {"approved", "operator_approved"}:
            copied["promoted_at"] = now_iso
            selected.append(copied)
        updated_items.append(copied)
    queue_payload = _issue_queue_payload_with_items(queue_payload, updated_items)
    queue_payload = _queue_payload_with_mapping_audit_snapshot(queue_payload, trigger="promote", captured_at=now_iso)
    store.save(queue_payload)

    promoted_payloads = [payload for payload in (_issue_queue_item_to_evidence_payload(item) for item in selected) if isinstance(payload, dict)]
    existing_payloads = [
        {
            "evidence_id": str(item.evidence_id or ""),
            "claim": item.claim,
            "title": item.title,
            "summary": item.summary,
            "source_name": item.source_name,
            "source_url": item.source_url,
            "source_tier": item.source_tier,
            "published_at": item.published_at,
            "affected_sector": item.affected_sector,
            "affected_industries": list(item.affected_industries or []),
            "affected_sub_industries": list(item.affected_sub_industries or []),
            "affected_themes": list(item.affected_themes or []),
            "affected_codes": list(item.affected_codes or []),
            "reference_codes": list(item.reference_codes or []),
            "confidence": item.confidence,
            "score_eligible": item.score_eligible,
            "source_eligible": item.source_eligible,
            "source_class": item.source_class,
            "theme_id": item.theme_id,
            "theme_name": item.theme_name,
            "theme_type": item.theme_type,
            "mapping_tier": item.mapping_tier,
            "watch_reason": item.watch_reason,
            "research_note": item.research_note,
        }
        for item in _resolve_longterm_evidence_items(service)
    ]
    merged: dict[str, dict[str, Any]] = {}
    for raw in existing_payloads + promoted_payloads:
        if not isinstance(raw, dict):
            continue
        key = str(raw.get("evidence_id") or "").strip() or f"{str(raw.get('source_url') or '').strip()}::{str(raw.get('claim') or '').strip()}"
        merged[key] = raw
    rows, scanned_at = _longterm_rows_from_latest_snapshot(force_refresh=True)
    board = service.refresh_board(
        rows=rows,
        evidence_items=_longterm_evidence_from_payload(list(merged.values())),
        snapshot_scanned_at=scanned_at,
    )
    board = _attach_longterm_review_delta(board, service)
    board = _attach_longterm_shared_group_workspace(board, scan_rows=rows)
    return _ok(
        {
            "promoted_count": len(promoted_payloads),
            "queue": _longterm_issue_queue_response(queue_payload, classifier),
            "board": _with_longterm_safety(board),
        }
    )


@app.post("/api/longterm/refresh-themes", summary="Refresh long-term theme map")
def longterm_refresh_themes(body: _LongTermRefreshBody | None = None):
    service = _build_longterm_service()
    rows, scanned_at = _longterm_rows_from_latest_snapshot(force_refresh=True)
    evidence_items = _resolve_longterm_evidence_items(service, body)
    board = service.refresh_board(rows=rows, evidence_items=evidence_items, snapshot_scanned_at=scanned_at)
    payload = _build_longterm_theme_map_payload(_attach_longterm_review_delta(board, service))
    _write_json_file_best_effort(_LONGTERM_THEME_MAP_PATH, payload)
    _write_json_file_best_effort(
        _LONGTERM_THEME_AUDIT_PATH,
        {
            "generated_at": datetime.now(_KST).isoformat(timespec="seconds"),
            "theme_count": len(payload.get("themes") or []),
            "research_only": True,
            "paper_only": True,
            "order_enabled": False,
            "autotrade_eligible": False,
            "live_trading_approved": False,
        },
    )
    return _ok(payload)


@app.get("/api/gateway/status", summary="Kiwoom session gateway status")
def gateway_status():
    return _ok(_get_web_shell_service().get_gateway_status())


@app.post("/api/gateway/live-orders/configure", summary="Configure Kiwoom gateway live order submit")
def gateway_live_orders_configure(body: _GatewayLiveOrdersConfigBody):
    payload = _get_web_shell_service().configure_gateway_live_orders(
        enable_live_orders=body.enable_live_orders,
        max_order_qty=body.max_order_qty,
        max_order_value=body.max_order_value,
        confirm_live_orders=body.confirm_live_orders,
    )
    if bool(payload.get("ok")):
        return _ok(payload)
    raise _err(
        409,
        str(payload.get("status") or "GATEWAY_LIVE_ORDER_CONFIG_BLOCKED"),
        str(payload.get("reason") or payload.get("error") or "Gateway live order configuration was blocked."),
    )


@app.get("/api/gateway/account-snapshot", summary="Kiwoom gateway cached account snapshot")
def gateway_account_snapshot():
    return _ok(_get_web_shell_service().get_gateway_account_snapshot())


@app.get("/api/gateway/order-history", summary="Kiwoom gateway cached order history")
def gateway_order_history(
    order_date: Optional[str] = Query(None, description="?브퀗????낅슣?뽪룇??YYYYMMDD; ?リ옇???泥롨첋? ???노츓"),
):
    return _ok(_get_web_shell_service().get_gateway_order_history(order_date=order_date))


@app.post("/api/gateway/chejan-events", summary="Kiwoom gateway chejan event drain")
def gateway_chejan_events(body: _GatewayChejanEventsBody | None = None):
    payload = body or _GatewayChejanEventsBody()
    return _ok(_get_web_shell_service().get_gateway_chejan_events(limit=payload.limit))


@app.post("/api/gateway/account-snapshot/refresh", summary="Refresh Kiwoom gateway account snapshot")
def gateway_account_snapshot_refresh():
    return _ok(_get_web_shell_service().refresh_gateway_account_snapshot())


@app.post("/api/gateway/quotes", summary="Kiwoom gateway quote request")
def gateway_quotes(body: _GatewayQuotesBody):
    return _ok(
        _get_web_shell_service().get_gateway_quotes(
            codes=body.codes,
            mode=body.mode,
            require_live=body.require_live,
        )
    )


@app.post("/api/gateway/orders/preview", summary="Kiwoom gateway order preview")
def gateway_order_preview(body: _GatewayOrderBody):
    return _ok(
        _get_web_shell_service().preview_gateway_order(
            side=body.side,
            code=body.code,
            qty=body.qty,
            price_type=body.price_type,
            limit_price=body.limit_price,
            idempotency_key=body.idempotency_key,
            strategy_ref=body.strategy_ref,
            account_no=body.account_no or "",
            gateway_session_id=body.gateway_session_id or "",
        )
    )


@app.post("/api/gateway/orders", summary="Kiwoom gateway live order submit")
def gateway_order_submit(body: _GatewayOrderBody):
    body_payload = body.model_dump() if hasattr(body, "model_dump") else body.dict()
    payload = _get_web_shell_service().submit_gateway_order(**body_payload)
    status = str(payload.get("status") or "").upper()
    acknowledged_statuses = {"ACCEPTED", "SUBMITTING", "RECONCILIATION_REQUIRED"}
    terminal_reconciled_statuses = {"FILLED", "CANCELLED", "CANCELED", "EXPIRED"}
    terminal_blocked_statuses = {
        "CANCEL_BLOCKED",
        "IDEMPOTENCY_KEY_CONFLICT",
        "LIVE_SUBMIT_BLOCKED",
        "NOT_IMPLEMENTED",
        "ORDER_REQUEST_TIMEOUT_NOT_SUBMITTED",
        "PREVIEW_BLOCKED",
        "REJECTED",
    }
    if bool(payload.get("accepted")) or status in acknowledged_statuses or status in terminal_reconciled_statuses or (
        bool(payload.get("submitted")) and status not in terminal_blocked_statuses
    ):
        return _ok(payload)
    blockers = [
        str(blocker).strip()
        for blocker in list(payload.get("blockers") or [])
        if str(blocker).strip()
    ]
    message = (
        str(payload.get("reason") or payload.get("error") or "").strip()
        or "; ".join(blockers)
        or "Gateway order submit was blocked."
    )
    raise _err(
        409,
        str(payload.get("status") or "GATEWAY_ORDER_SUBMIT_BLOCKED"),
        message,
    )


@app.get("/api/account/overview", summary="Get account overview")
def account_overview():
    return _ok(_get_web_shell_service().get_account_overview())


@app.post("/api/account/refresh", summary="Refresh account overview")
def account_refresh():
    return _ok(_get_web_shell_service().refresh_account_overview())


@app.post("/api/account/session-reset", summary="Reset Kiwoom account helper session")
def account_session_reset():
    return _ok(_get_web_shell_service().reset_account_session())


@app.post("/api/account/logout", summary="Clear Kiwoom account login state")
def account_logout():
    return _ok(_get_web_shell_service().logout_account_session())


@app.post("/api/account/show-account-window", summary="??ｌ뫒鴉??????뺢퀡??????깆젧嶺????⒱뵛")
def account_show_account_window():
    return _ok(_get_web_shell_service().show_account_window())


@app.post("/api/account/connect", summary="Connect account API session")
def account_connect():
    return _ok(_get_web_shell_service().connect_account_api())


@app.post("/api/account/prepare", summary="Prepare Kiwoom account session")
def account_prepare():
    return _ok(_get_web_shell_service().prepare_account_session())


@app.get("/api/autotrade/state", summary="Get autotrade state")
@app.get("/api/autotrade/status", summary="Get autotrade status")
def autotrade_state():
    return _ok(_get_web_shell_service().get_autotrade_state())


@app.get("/api/strategy/health", summary="Strategy engine health")
def strategy_health():
    return _ok(_get_web_shell_service().get_strategy_health())


@app.get("/api/strategy/config", summary="Strategy runtime config")
def strategy_config():
    return _ok(_get_web_shell_service().get_strategy_config())


@app.post("/api/autotrade/mode", summary="???吏쀧춯?뀀걞??嶺뚮ㅄ維獄????깆젧")
def autotrade_mode(body: _AutotradeModeBody):
    try:
        payload = _get_web_shell_service().set_autotrade_mode(mode=body.mode)
    except ValueError as exc:
        raise _err(400, "INVALID_AUTOTRADE_MODE", str(exc))
    except RuntimeError as exc:
        raise _err(409, "AUTOTRADE_MODE_CHANGE_BLOCKED", str(exc))
    return _ok(payload)


@app.post("/api/autotrade/start", summary="???吏쀧춯?뀀걞????戮곗굚")
def autotrade_start(body: _AutotradeStartBody):
    try:
        payload = _get_web_shell_service().start_autotrade(
            mode=body.mode,
            confirm_live=body.confirm_live,
        )
    except ValueError as exc:
        raise _err(400, "INVALID_AUTOTRADE_START", str(exc))
    except PermissionError as exc:
        raise _err(409, "AUTOTRADE_CONFIRMATION_REQUIRED", str(exc))
    except RuntimeError as exc:
        raise _err(409, "AUTOTRADE_NOT_READY", str(exc))
    return _ok(payload)


@app.post("/api/autotrade/refresh-scan", summary="Refresh autotrade candidate scan")
def autotrade_refresh_scan():
    return _ok(_get_web_shell_service().refresh_candidate_scan())


@app.post("/api/autotrade/context-brake", summary="CTX defensive brake toggle")
def autotrade_context_brake(body: _AutotradeContextBrakeBody):
    try:
        payload = _get_web_shell_service().set_context_brake_enabled(
            enabled=body.enabled,
            confirm_disable=body.confirm_disable,
            source=body.source,
        )
    except PermissionError as exc:
        raise _err(409, "AUTOTRADE_CONTEXT_BRAKE_CONFIRMATION_REQUIRED", str(exc))
    except RuntimeError as exc:
        raise _err(409, "AUTOTRADE_CONTEXT_BRAKE_CHANGE_BLOCKED", str(exc))
    return _ok(payload)


@app.patch("/api/strategy/config/context-brake", summary="Strategy CTX defensive brake toggle")
def strategy_context_brake(body: _AutotradeContextBrakeBody):
    try:
        payload = _get_web_shell_service().set_context_brake_enabled(
            enabled=body.enabled,
            confirm_disable=body.confirm_disable,
            source=body.source,
        )
    except PermissionError as exc:
        raise _err(409, "STRATEGY_CONTEXT_BRAKE_CONFIRMATION_REQUIRED", str(exc))
    except RuntimeError as exc:
        raise _err(409, "STRATEGY_CONTEXT_BRAKE_CHANGE_BLOCKED", str(exc))
    return _ok(payload)


@app.post("/api/autotrade/new-buys-pause", summary="Pause or resume new autotrade buys")
def autotrade_new_buys_pause(body: _AutotradeNewBuysPauseBody):
    payload = _get_web_shell_service().set_new_buys_paused(
        enabled=body.enabled,
        reason=body.reason,
        source=body.source,
    )
    return _ok(payload)


@app.post("/api/autotrade/stop", summary="???吏쀧춯?뀀걞??繞벿살탳?")
def autotrade_stop(body: _AutotradeStopBody | None = None):
    payload = body or _AutotradeStopBody()
    return _ok(
        _get_web_shell_service().stop_autotrade(
            source=payload.source,
            reason=payload.reason,
        )
    )


@app.post("/api/autotrade/cancel-live-orders", summary="Cancel submitted live working orders")
def autotrade_cancel_live_orders(body: _AutotradeCancelLiveOrdersBody):
    try:
        payload = _get_web_shell_service().cancel_live_working_orders(
            confirm_live=body.confirm_live,
            reason=body.reason,
            code=body.code,
            side=body.side,
        )
    except PermissionError as exc:
        raise _err(409, "AUTOTRADE_CANCEL_CONFIRMATION_REQUIRED", str(exc))
    except RuntimeError as exc:
        raise _err(409, "AUTOTRADE_CANCEL_NOT_READY", str(exc))
    except ValueError as exc:
        raise _err(400, "INVALID_AUTOTRADE_CANCEL", str(exc))
    return _ok(payload)


@app.get("/api/autotrade/candidates", summary="List autotrade candidates")
def autotrade_candidates(
    limit: int = Query(20, ge=1, le=100, description="Number of items to return"),
):
    rows = _get_web_shell_service().list_autotrade_candidates(limit=limit, allow_live_prices=True)
    return _ok(rows, total=len(rows))


@app.get("/api/autotrade/positions", summary="List autotrade positions")
def autotrade_positions():
    rows = _get_web_shell_service().list_positions(refresh_live=True)
    return _ok(rows, total=len(rows))


@app.get("/api/autotrade/orders", summary="List autotrade orders")
def autotrade_orders(
    limit: int = Query(50, ge=1, le=200, description="Number of items to return"),
):
    rows = _get_web_shell_service().list_orders(limit=limit)
    return _ok(rows, total=len(rows))


@app.get("/api/autotrade/summary", summary="Get autotrade summary")
def autotrade_summary(
    limit: int = Query(10, ge=1, le=50, description="Number of candidate/order preview items"),
):
    return _ok(_get_web_shell_service().get_autotrade_summary(limit=limit))


# ??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫
# ?猷먮쳜??/ ????뤵럸?袁㏃씩
# ??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫

@app.get("/", include_in_schema=False)
def root():
    _ensure_frontend_ready()
    return _file_response(_INDEX_HTML, headers=_SHELL_CACHE_HEADERS)


@app.get("/index.html", include_in_schema=False)
def index_html():
    _ensure_frontend_ready()
    return _file_response(_INDEX_HTML, headers=_SHELL_CACHE_HEADERS)


@app.get("/assets/{asset_path:path}", include_in_schema=False)
def serve_assets(asset_path: str):
    _ensure_frontend_ready()
    file_path = _resolve_static_file(_WEB_ROOT / "assets", asset_path)
    if file_path is not None:
        return _file_response(file_path, headers=_ASSET_CACHE_HEADERS)
    raise _err(404, "ASSET_NOT_FOUND", f"{asset_path}??嶺뚢돦堉??????怨룸????덈펲.")


@app.get("/manifest.webmanifest", include_in_schema=False)
def serve_manifest():
    _ensure_frontend_ready()
    file_path = _resolve_static_file(_WEB_ROOT, "manifest.webmanifest")
    if file_path is not None:
        return _file_response(
            file_path,
            media_type="application/manifest+json",
            headers=_SHELL_CACHE_HEADERS,
        )
    raise _err(404, "MANIFEST_NOT_FOUND", "manifest.webmanifest ???逾??嶺뚢돦堉??????怨룸????덈펲.")


@app.get("/sw.js", include_in_schema=False)
def serve_service_worker():
    _ensure_frontend_ready()
    file_path = _resolve_static_file(_WEB_ROOT, "sw.js")
    if file_path is not None:
        return _file_response(
            file_path,
            media_type="text/javascript",
            headers=_SHELL_CACHE_HEADERS,
        )
    raise _err(404, "SERVICE_WORKER_NOT_FOUND", "sw.js ???逾??嶺뚢돦堉??????怨룸????덈펲.")


@app.get("/health", summary="????뤵럸?袁㏃씩")
def health():
    snap = load_snapshot_json(DEFAULT_SNAPSHOT_PATH)
    snapshot_stale, snapshot_age_minutes = _snapshot_staleness_from_scanned_at(snap.scanned_at if snap else None)
    snapshot_stale = snapshot_stale if snap else True
    return {
        "ok": True,
        "snapshot_loaded": snap is not None,
        "snapshot_items": len(snap.items) if snap else 0,
        "snapshot_at": snap.scanned_at if snap else None,
        "snapshot_age_minutes": round(snapshot_age_minutes, 3) if snapshot_age_minutes is not None else None,
        "snapshot_data_status": "stale" if snapshot_stale else "fresh",
        "snapshot_is_stale": snapshot_stale,
        "server_time": datetime.now(_KST).isoformat(timespec="seconds"),
    }


@app.get("/_debug", include_in_schema=False)
def debug():
    """Debug endpoint."""
    return {
        "_ROOT": str(_ROOT),
        "_PWA_DIST_ROOT": str(_PWA_DIST_ROOT),
        "_WEB_ROOT": str(_WEB_ROOT),
        "_INDEX_HTML": str(_INDEX_HTML),
        "_INDEX_HTML.exists()": _INDEX_HTML.exists(),
        "frontend_build_required": not _INDEX_HTML.is_file(),
        "assets exists": (_WEB_ROOT / "assets").exists(),
    }




@app.get("/{frontend_path:path}", include_in_schema=False)
def frontend_fallback(frontend_path: str):
    if not frontend_path or frontend_path.startswith("api/"):
        raise _err(404, "NOT_FOUND", "??븐슙????롪퍔?δ빳?꾨ご?嶺뚢돦堉??????怨룸????덈펲.")
    _ensure_frontend_ready()
    if _is_legacy_static_path(frontend_path):
        raise _err(404, "LEGACY_STATIC_DISABLED", f"{frontend_path} route is disabled.")
    target = _resolve_static_file(_WEB_ROOT, frontend_path)
    if target is not None:
        headers = _ASSET_CACHE_HEADERS if frontend_path.startswith("assets/") else _SHELL_CACHE_HEADERS
        return _file_response(target, headers=headers)
    if Path(frontend_path).suffix:
        raise _err(404, "STATIC_NOT_FOUND", f"{frontend_path}??嶺뚢돦堉??????怨룸????덈펲.")
    return _file_response(_INDEX_HTML, headers=_SHELL_CACHE_HEADERS)


# ??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫
# Entry?筌뤿깶int 嶺뚯쉳??????덈뺄 嶺뚯솘???
# ??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫??믊삳쫫

if __name__ == "__main__":
    try:
        import uvicorn
    except ImportError:
        raise SystemExit("uvicorn ?????노뭵??琉우꽑 ??? ???용????덈펲. pip install uvicorn")
    uvicorn.run(app, host="127.0.0.1", port=8000)
