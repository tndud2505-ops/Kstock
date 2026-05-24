"""api_server.py — Kiwoom Screener FastAPI 서버

얇은 API 어댑터 레이어.  모든 계산/로직은 기존 서비스 계층에 위임한다.

실행:
    # 프로젝트 루트에서 (venv 활성화 상태)
    uvicorn api_server:app --host 127.0.0.1 --port 8000 --reload

의존:
    pip install fastapi uvicorn

주의:
    - 키움 OpenAPI(32-bit) 연결은 PyQt5 메인 루프에서만 허용된다.
      → stock/chart 엔드포인트 중 live 조회는 제공하지 않으며,
        snapshot JSON 기반 조회만 제공한다.
    - 스냅샷은 PyQt5 앱(app.py) 에서 스캔 완료 시 자동 저장된다.
      (cache/latest_scan.json)
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import os
import json
import math
import pickle
import importlib.util
import subprocess
import sys
import threading
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Optional

import pandas as pd

# ── FastAPI import ────────────────────────────────────────────────────────
try:
    from fastapi import FastAPI, Query
    from fastapi.responses import FileResponse, JSONResponse
    from fastapi.middleware.cors import CORSMiddleware
    from pydantic import BaseModel
except ImportError as exc:
    raise SystemExit(
        "fastapi / uvicorn 패키지가 설치되어 있지 않습니다.\n"
        "pip install fastapi uvicorn 을 실행한 뒤 다시 시작해주세요."
    ) from exc

# ── 프로젝트 루트를 sys.path 에 추가 ─────────────────────────────────────
_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

# ── 기존 서비스 계층 ───────────────────────────────────────────────────────
from domains.recommendation.query_service_application import (
    get_snapshot_meta,
    get_stock_detail,
    get_top_recommendations,
    search_recommendations,
)
from domains.events.watchlist_event_service_application import (
    CallableSearchProvider,
    GoogleNewsRssProvider,
    SampleSamsungProvider,
    StockEventRequest,
    build_stock_event_payload_from_provider,
    build_watchlist_signal_entries_with_events,
)
from domains.events.event_store_infra import EventStore
from domains.scan.filter_logic_domain import apply_main_filter
from domains.scan.analysis_logic_domain import classify_pattern, score_pattern
from shared.config.presets import FILTER_PRESETS, WEIGHT_PRESETS
from shared.analysis.price_features import compute_feature_bundle, compute_ma_status
from shared.models import ComparisonRule, FilterCriteria, MainRowData
from storage.snapshot_store import DEFAULT_SNAPSHOT_PATH, load_snapshot_json
from domains.watchlist.watchlist_store_infra import WatchlistStore
from domains.execution.kiwoom_session_port import InProcessKiwoomSessionAdapter
from domains.execution.kiwoom_gateway_client import KiwoomGatewayClient
from kiwoom_client import KiwoomClient

# ── 상수 ────────────────────────────────────────────────────────────────
_KST = timezone(timedelta(hours=9))
_WATCHLIST_PATH = Path("cache/watchlist.json")
_EVENT_CACHE_PATH = Path("cache/event_cache.json")
_UNIVERSE_CACHE_PATH = Path("cache/universe_today.json")
_DAILY_CACHE_DIR = Path("cache/daily")
_REFRESH_DAILY_SCRIPT = _ROOT / "scripts" / "refresh_daily_cache.py"
_VENV_PYTHON = _ROOT / ".venv" / "Scripts" / "python.exe"
_UNIVERSE_STALE_GRACE_MINUTES = 15
_UNIVERSE_STALE_GUARD_START_MINUTES = 8 * 60 + 30
_UNIVERSE_STALE_GUARD_END_MINUTES = 15 * 60 + 30
_PWA_DIST_ROOT = _ROOT / "KIWOMWEB" / "dist"
_MA_STATE_OPTIONS = [
    {"value": "", "label": "전체"},
    {"value": "BULLISH", "label": "정배열"},
    {"value": "MIXED", "label": "혼합"},
]
_RECENT_MA_EVENT_OPTIONS = [
    {"value": "", "label": "전체"},
    {"value": "정배열 최근 5일", "label": "최근 5일 내 정배열 전환"},
    {"value": "정배열 최근 10일", "label": "최근 10일 내 정배열 전환"},
    {"value": "5일선 상향돌파 최근 5일", "label": "최근 5일 내 MA5 상향돌파"},
    {"value": "5일선 상향돌파 최근 10일", "label": "최근 10일 내 MA5 상향돌파"},
]
_RECENT_DROP_EVENT_OPTIONS = [
    {"value": "", "label": "전체"},
    {"value": "최근 큰하락후반등", "label": "최근 큰 하락 후 반등"},
    {"value": "최근 큰하락후정배열", "label": "최근 큰 하락 후 정배열"},
    {"value": "박스 상단 근접", "label": "박스 상단 근접"},
]
_RULE_FIELD_OPTIONS = [
    {"value": "", "label": "(사용 안 함)"},
    {"value": "현재가", "label": "현재가"},
    {"value": "MA5", "label": "5일선"},
    {"value": "MA20", "label": "20일선"},
    {"value": "MA60", "label": "60일선"},
    {"value": "MA120", "label": "120일선"},
    {"value": "gap5", "label": "5일선 이격"},
    {"value": "gap20", "label": "20일선 이격"},
    {"value": "gap60", "label": "60일선 이격"},
    {"value": "slope5", "label": "5일선 기울기"},
    {"value": "slope20", "label": "20일선 기울기"},
    {"value": "slope60", "label": "60일선 기울기"},
    {"value": "vol_ratio", "label": "거래량 비율"},
    {"value": "similarity", "label": "RS 유사도"},
    {"value": "box_width_pct", "label": "박스폭"},
    {"value": "breakout_proximity_pct", "label": "박스 상단까지 거리"},
    {"value": "recent_large_drop_pct_20d", "label": "최근 20일 최대 하락폭"},
    {"value": "recent_large_drop_pct_60d", "label": "최근 60일 최대 하락폭"},
]
_RULE_OPERATOR_OPTIONS = [
    {"value": ">", "label": ">"},
    {"value": ">=", "label": ">="},
    {"value": "<", "label": "<"},
    {"value": "<=", "label": "<="},
    {"value": "cross_up", "label": "상향돌파"},
    {"value": "cross_down", "label": "하향이탈"},
]
_WITHIN_DAY_OPTIONS = [
    {"value": None, "label": "현재"},
    {"value": 3, "label": "최근 3일"},
    {"value": 5, "label": "최근 5일"},
    {"value": 10, "label": "최근 10일"},
    {"value": 20, "label": "최근 20일"},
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

# watchlist 인스턴스 (프로세스 공유)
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
    if _web_shell_service is not None:
        return _web_shell_service
    if _web_shell_service_error is not None:
        raise _err(
            503,
            "WEB_SHELL_UNAVAILABLE",
            f"웹 셸 집계 서비스를 불러오지 못했습니다: {_web_shell_service_error}",
        )
    try:
        kwargs: dict[str, Any] = {"watchlist_store": _watchlist_store}
        if _main_thread_kiwoom_proxy is not None:
            kwargs["client"] = _main_thread_kiwoom_proxy
        elif _external_gateway_url():
            kwargs["client"] = _build_session_client_for_web_shell(loop=None)
        _web_shell_service = _load_web_shell_service()(**kwargs)
    except Exception as exc:
        _web_shell_service_error = exc
        raise _err(
            503,
            "WEB_SHELL_UNAVAILABLE",
            f"웹 셸 집계 서비스를 불러오지 못했습니다: {exc}",
        ) from exc
    return _web_shell_service


def _ensure_frontend_ready() -> None:
    if not _INDEX_HTML.is_file():
        raise _err(
            503,
            "FRONTEND_BUILD_REQUIRED",
            "KIWOMWEB 빌드 산출물이 없습니다. `cd KIWOMWEB && npm run build` 후 서버를 다시 시작해 주세요.",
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
    # 기본값: 실검색 RSS provider. 실패 시 내부에서 빈 목록으로 안전 처리.
    return GoogleNewsRssProvider()


# ════════════════════════════════════════════════════════════════════════════
# FastAPI 앱 설정
# ════════════════════════════════════════════════════════════════════════════

app = FastAPI(
    title="Kiwoom Screener API",
    description="KIWOM 스크리너 백엔드 API — 양방향 시그널 + 스냅샷 기반 조회",
    version="2.0.0",
)


@app.on_event("startup")
async def _prime_web_shell_service_on_startup() -> None:
    global _web_shell_service, _web_shell_service_error, _main_thread_kiwoom_proxy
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
    allow_origins=["*"],   # 개발용 전체 허용; 운영 시 특정 도메인으로 제한
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── 정적 파일 라우트 핸들러로 서빙 (GET /css/, /js/) ──────────────────────────


# ════════════════════════════════════════════════════════════════════════════
# JSON 직렬화 헬퍼
# ════════════════════════════════════════════════════════════════════════════

def _safe(v: Any) -> Any:
    """float NaN/Inf → None, 그 외는 그대로."""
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
        "date": ["일자", "날짜", "date", "Date"],
        "open": ["시가", "open", "Open"],
        "high": ["고가", "high", "High"],
        "low": ["저가", "low", "Low"],
        "close": ["현재가", "종가", "close", "Close"],
        "volume": ["거래량", "volume", "Volume"],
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
        reasons.extend(["지지선 이탈 경계", "구조 훼손 진행"])
        if gap20 is not None and gap20 < 0:
            reasons.append("20일선 하방 이격 확대")
        if rebound20 is None or rebound20 <= 0:
            reasons.append("반등 실패 후 재하락 가능성")
        elif rebound20 < 2.0:
            reasons.append("반등 탄력 부족")
    elif state == "BEARISH_WATCH":
        reasons.append("약세 전환 주의")
        if gap20 is not None and gap20 < 0:
            reasons.append("20일선 하방 이격 확대")
        if rs_score is not None and rs_score < 40.0:
            reasons.append("RS 약화")
        if pullback20 is not None and pullback20 >= 10.0:
            reasons.append("낙폭 확대 구간")
        if rebound20 is not None and rebound20 < 2.0:
            reasons.append("반등 탄력 부족")
        if vol_ratio is not None and vol_ratio >= 1.5 and bearish_score >= 40.0:
            reasons.append("거래량 동반 변동성 확대")

    if breakdown_score >= bearish_score and state in {"BREAKDOWN", "BEARISH_WATCH"}:
        reasons = [r for r in reasons if r != "약세 전환 주의"] + (["구조 훼손 진행"] if state == "BREAKDOWN" else [])
    elif bearish_score > breakdown_score and state == "BREAKDOWN":
        reasons.insert(0, "약세 전환 심화")

    fallback_reasons = data.get("signal_reasons") or []
    if not fallback_reasons:
        raw_reason = str(data.get("reason") or "").strip()
        if raw_reason:
            fallback_reasons = [chunk.strip() for chunk in raw_reason.split("/") if chunk.strip()]
    reasons.extend(fallback_reasons)

    trimmed = _limit_unique(reasons, limit=4)
    return trimmed[:4] if len(trimmed) >= 2 else _limit_unique(trimmed + ["관찰 필요", "추가 확인 필요"], limit=2)


def _build_action_hint(data: dict[str, Any]) -> str:
    state = str(data.get("signal_state") or "")
    bearish_score = _raw_float(data.get("bearish_score")) or 0.0
    breakdown_score = _raw_float(data.get("breakdown_score")) or 0.0

    if state == "BREAKDOWN":
        if breakdown_score >= 60.0:
            return "비중 축소 검토"
        return "이탈 경계"
    if state == "BEARISH_WATCH":
        if bearish_score >= 60.0:
            return "반등 확인 전 보수적 접근"
        return "신규 진입 보류"
    return "관찰 유지"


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


def _market_stale_guard_active(now: datetime | None = None) -> bool:
    current = now or datetime.now(_KST)
    if current.weekday() >= 5:
        return False
    minutes = current.hour * 60 + current.minute
    return _UNIVERSE_STALE_GUARD_START_MINUTES <= minutes <= _UNIVERSE_STALE_GUARD_END_MINUTES


def _read_universe_cache_summary() -> dict[str, Any]:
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
    snapshot_is_stale = bool(
        _market_stale_guard_active(now)
        and same_trade_day
        and stale_delta_minutes is not None
        and stale_delta_minutes > float(_UNIVERSE_STALE_GRACE_MINUTES)
    )
    return {
        "universe_total": universe_total,
        "universe_updated_at": universe_updated_at,
        "snapshot_updated_at": snapshot_updated_at,
        "snapshot_is_stale": snapshot_is_stale,
        "snapshot_stale_delta_minutes": stale_delta_minutes,
        "snapshot_stale_guard_active": _market_stale_guard_active(now),
    }


def _row_to_dict(row) -> dict:
    """RecommendationRowData dataclass → plain dict (JSON 안전)."""
    trade_plan = getattr(row, "trade_plan", None)
    data = {
        "rank": row.rank,
        "code": row.code,
        "name": row.name,
        "group_key": row.group_key,
        "group": row.group_key,  # 하위호환성 alias
        "signal_state": row.signal_state,
        "pattern_name": row.pattern_name,
        "pattern": row.pattern_name,  # 하위호환성 alias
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
        "atr": _safe(row.atr),
        "pullback20": _safe(row.pullback20),
        "rebound20": _safe(row.rebound20),
        "vol_ratio": _safe(row.vol_ratio),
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
    """표준 성공 응답 래퍼."""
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


# ════════════════════════════════════════════════════════════════════════════
# 공통 스냅샷 로드 헬퍼
# ════════════════════════════════════════════════════════════════════════════

def _require_snapshot():
    snap = load_snapshot_json(DEFAULT_SNAPSHOT_PATH)
    if snap is None:
        raise _err(503, "SNAPSHOT_NOT_READY", "스냅샷 없음. PyQt5 앱에서 스캔을 먼저 실행하세요.")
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


def _coalesce_metric(*values: Any) -> float | int | None:
    for value in values:
        number = _raw_float(value)
        if number is None:
            continue
        if float(number).is_integer():
            return int(number)
        return number
    return None


def _derive_pattern_from_features(ma_status: str, features: dict[str, Any]) -> tuple[str, float] | None:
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
    return pattern_name, pattern_score


def _snapshot_row_to_main_row(snapshot_row) -> MainRowData:
    df = _load_daily_cache_df(snapshot_row.code)
    features = compute_feature_bundle(df) if len(df) else {}
    ma_status = compute_ma_status(df) if len(df) else "INSUFFICIENT"
    base_data = _row_to_dict(snapshot_row)
    derived_pattern = _derive_pattern_from_features(ma_status, features) if features else None
    pattern_name = derived_pattern[0] if derived_pattern else (getattr(snapshot_row, "pattern_name", None) or "NONE")
    pattern_score = derived_pattern[1] if derived_pattern else (_raw_float(getattr(snapshot_row, "pattern_score", None)) or 0.0)
    return MainRowData(
        code=snapshot_row.code,
        name=snapshot_row.name,
        group_key=getattr(snapshot_row, "group_key", "") or "",
        signal_state=getattr(snapshot_row, "signal_state", "NEUTRAL") or "NEUTRAL",
        ma_status=ma_status,
        pattern_name=pattern_name,
        pattern_score=pattern_score,
        bullish_score=_raw_float(getattr(snapshot_row, "bullish_score", None)) or 0.0,
        bearish_score=_raw_float(getattr(snapshot_row, "bearish_score", None)) or 0.0,
        breakdown_score=_raw_float(getattr(snapshot_row, "breakdown_score", None)) or 0.0,
        signal_reasons=base_data.get("signal_reasons") or [],
        risk_reasons=base_data.get("risk_reasons") or [],
        action_hint=base_data.get("action_hint") or "관찰 유지",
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
        rows.append((_snapshot_row_to_main_row(snapshot_row), snapshot_row))
    return rows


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


# ════════════════════════════════════════════════════════════════════════════
# A. 시그널 목록 API
# ════════════════════════════════════════════════════════════════════════════

@app.get("/api/signals/bullish", summary="상승 후보 목록")
def get_bullish_signals(
    n: int = Query(50, ge=1, le=500, description="최대 반환 수"),
    preset: Optional[str] = Query(None, description="가중치 프리셋 이름"),
):
    rows = get_top_recommendations(n=n, signal_filter="bullish", preset=preset)
    return _ok([_row_to_dict(r) for r in rows], total=len(rows))


@app.get("/api/signals/bearish", summary="하락 주의 목록")
def get_bearish_signals(
    n: int = Query(50, ge=1, le=500),
):
    rows = get_top_recommendations(n=n, signal_filter="bearish")
    return _ok([_row_to_dict(r) for r in rows], total=len(rows))


@app.get("/api/signals/breakdown", summary="지지선 이탈 목록")
def get_breakdown_signals(
    n: int = Query(50, ge=1, le=500),
):
    rows = get_top_recommendations(n=n, signal_filter="breakdown")
    return _ok([_row_to_dict(r) for r in rows], total=len(rows))


@app.get("/api/signals/search", summary="시그널 검색")
def search_signals(
    keyword: Optional[str] = Query(None, description="종목코드 또는 이름 일부"),
    group: Optional[str] = Query(None, description="섹터 그룹 키"),
    pattern: Optional[str] = Query(None, description="패턴명 (TIGHT_BASE 등)"),
    min_score: float = Query(0.0, ge=0.0, description="TotalScore 최소값"),
    signal_filter: str = Query("all", description="all / bullish / bearish / breakdown"),
):
    rows = search_recommendations(
        keyword=keyword, group=group, pattern=pattern,
        min_total_score=min_score, signal_filter=signal_filter,
    )
    return _ok([_row_to_dict(r) for r in rows], total=len(rows))


# ════════════════════════════════════════════════════════════════════════════
# B. 종목 상세 API
# ════════════════════════════════════════════════════════════════════════════

@app.get("/api/scan/results", summary="원본 필터용 확장 스캔 결과")
def get_scan_results(
    keyword: Optional[str] = Query(None, description="종목코드 또는 이름 키워드"),
    signal_filter: str = Query("all", description="all / bullish / bearish / breakdown"),
    preset: Optional[str] = Query(None, description="필터 프리셋 이름"),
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


@app.get("/api/stocks/{code}", summary="종목 상세 (스냅샷 기반)")
def get_stock(code: str):
    row = get_stock_detail(code.upper())
    if row is None:
        raise _err(404, "NOT_FOUND", "종목을 찾을 수 없습니다.")
    payload = _row_to_dict(row)
    if not payload.get("scanned_at"):
        meta = load_snapshot_meta()
        if isinstance(meta, dict):
            payload["scanned_at"] = meta.get("scanned_at")
    return _ok(payload)


@app.get("/api/stocks/{code}/chart", summary="종목 차트 데이터 (스냅샷 기반 수치)")
def get_stock_chart(
    code: str,
    period: int = Query(120, ge=20, le=3000, description="조회 일수"),
):
    """
    차트 OHLCV 데이터.

    주의: 키움 OpenAPI(32-bit COM)는 FastAPI 스레드에서 직접 호출 불가.
         현재는 스냅샷에서 조회 가능한 수치 요약만 반환한다.
         실제 OHLCV 배열이 필요하면 PyQt5 앱에서 별도 캐시 저장이 필요하다.
    """
    code = code.upper()
    row = get_stock_detail(code)
    if row is None:
        raise _err(404, "NOT_FOUND", "종목을 찾을 수 없습니다.")
    df = _load_chart_daily_df(code)
    candles = _to_chart_candles(df, period)

    if not candles:
        raise _err(404, "CHART_CACHE_MISSING", f"실차트 캐시를 준비하지 못했습니다. cache/daily/{code}.pkl 또는 live refresh 상태를 확인하세요.")

    closes = pd.to_numeric(df["close"], errors="coerce")
    box_upper = _safe_number(closes.tail(40).max(), 2)
    box_lower = _safe_number(closes.tail(40).min(), 2)
    return _ok({
        "code": code,
        "name": row.name,
        "period": period,
        "box_upper": box_upper,
        "box_lower": box_lower,
        "candles": candles,
        "foreign_avg": _to_foreign_avg_placeholder(df),
        "_note": "foreign_avg는 현재 close 기반 placeholder 평균값입니다.",
    })


@app.get("/api/stocks/{code}/events", summary="종목 이벤트 브리핑")
def get_stock_events(
    code: str,
    use_sample_data: bool = Query(False, description="외부 provider 미연결 시 샘플 데이터 사용 여부"),
    max_age_minutes: int = Query(30, ge=1, le=1440, description="이벤트 캐시 최대 유효 시간(분)"),
):
    row = get_stock_detail(code.upper())
    req = StockEventRequest(
        code=code.upper(),
        name=(row.name if row else code),
        group_key=(getattr(row, "group_key", None) if row else None),
    )
    payload = build_stock_event_payload_from_provider(
        req,
        provider=_resolve_event_provider(use_sample_data=use_sample_data),
        cache_store=_event_store,
        max_age_minutes=max_age_minutes,
    )
    payload["provider_mode"] = "sample" if use_sample_data else "stub"
    if payload.get("total_events", 0) == 0:
        payload["_note"] = "외부 provider 미연결 상태입니다. use_sample_data=true로 샘플 동작을 확인할 수 있습니다."
    return _ok(payload)


# ════════════════════════════════════════════════════════════════════════════
# C. 관심종목 (Watchlist) API
# ════════════════════════════════════════════════════════════════════════════

class _AccountCredentialBody(BaseModel):
    account_hint: str = ""
    password: str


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


@app.get("/api/watchlist/{user_id}", summary="관심종목 목록 조회")
def get_watchlist(user_id: str):
    items = _watchlist_store.get_watchlist(user_id)
    return _ok({
        "user_id": user_id,
        "total": len(items),
        "items": [{"code": it.code, "name": it.name, "added_at": it.added_at} for it in items],
    })


@app.post("/api/watchlist/{user_id}", summary="관심종목 추가")
def add_watchlist(user_id: str, body: _WatchlistAddBody):
    added = _watchlist_store.add_item(user_id, body.code.upper(), body.name)
    if not added:
        raise _err(409, "ALREADY_EXISTS", "이미 관심종목에 있습니다.")
    return _ok({"code": body.code.upper(), "name": body.name, "message": "관심종목에 추가되었습니다."})


@app.delete("/api/watchlist/{user_id}/{code}", summary="관심종목 삭제")
def remove_watchlist(user_id: str, code: str):
    removed = _watchlist_store.remove_item(user_id, code.upper())
    if not removed:
        raise _err(404, "NOT_FOUND", "관심종목에서 종목을 찾을 수 없습니다.")
    return _ok({"ok": True, "code": code.upper(), "message": "관심종목에서 제거되었습니다."})


@app.get("/api/watchlist/{user_id}/signals", summary="관심종목의 현재 시그널 조회")
def get_watchlist_signals(
    user_id: str,
    include_events: bool = Query(True, description="이벤트 요약 필드 포함 여부"),
    use_sample_data: bool = Query(False, description="외부 provider 미연결 시 샘플 데이터 사용 여부"),
    max_event_age_minutes: int = Query(30, ge=1, le=1440, description="이벤트 캐시 최대 유효 시간(분)"),
):
    """관심종목 목록과 스냅샷을 조인하여 시그널 정보를 반환한다."""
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
                "action_hint": "관찰 유지",
                "last_risk_summary": "",
                "in_snapshot": False,
                "note": "최신 스냅샷에 포함되지 않은 종목",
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


@app.get("/api/watchlist/{user_id}/issues", summary="관심종목 이슈 요약 목록")
def get_watchlist_issues(
    user_id: str,
    use_sample_data: bool = Query(False, description="외부 provider 미연결 시 샘플 데이터 사용 여부"),
    max_age_minutes: int = Query(30, ge=1, le=1440, description="이벤트 캐시 최대 유효 시간(분)"),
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


# ════════════════════════════════════════════════════════════════════════════
# D. 메타 API
# ════════════════════════════════════════════════════════════════════════════

@app.get("/api/meta/snapshot", summary="스냅샷 메타 정보")
def meta_snapshot():
    meta = get_snapshot_meta()
    snap = load_snapshot_json(DEFAULT_SNAPSHOT_PATH)
    cache_summary = _read_universe_cache_summary()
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
        "snapshot_stale_delta_minutes": cache_summary["snapshot_stale_delta_minutes"],
        "snapshot_stale_guard_active": cache_summary["snapshot_stale_guard_active"],
    })


@app.get("/api/meta/filters", summary="필터 프리셋 & 가중치 프리셋 목록")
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

    return _ok({
        "group_keys": group_keys,
        "pattern_names": pattern_names,
        "signal_states": ["BULLISH_CANDIDATE", "BEARISH_WATCH", "BREAKDOWN", "NEUTRAL"],
        "sort_options": [
            {"value": "total_score", "label": "종합 점수"},
            {"value": "bullish_score", "label": "상승 점수"},
            {"value": "bearish_score", "label": "하락 점수"},
            {"value": "breakdown_score", "label": "이탈 점수"},
            {"value": "rs_score", "label": "RS 점수"},
            {"value": "pattern_score", "label": "패턴 점수"},
            {"value": "gap20", "label": "20일선 이격"},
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


@app.get("/api/dashboard", summary="웹 앱 대시보드 집계")
def dashboard(
    user_id: str = Query("default", description="관심종목 사용자 ID"),
    preview: int = Query(5, ge=1, le=20, description="섹션별 미리보기 개수"),
):
    payload = _get_web_shell_service().get_dashboard(user_id=user_id, preview=preview)
    return _ok(payload)

@app.get("/api/account/auth-status", summary="실계좌 인증 상태")
def account_auth_status():
    return _ok(_get_web_shell_service().get_account_auth_status())


@app.get("/api/gateway/status", summary="Kiwoom session gateway status")
def gateway_status():
    return _ok(_get_web_shell_service().get_gateway_status())


@app.get("/api/gateway/account-snapshot", summary="Kiwoom gateway cached account snapshot")
def gateway_account_snapshot():
    return _ok(_get_web_shell_service().get_gateway_account_snapshot())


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
    terminal_blocked_statuses = {
        "CANCEL_BLOCKED",
        "IDEMPOTENCY_KEY_CONFLICT",
        "LIVE_SUBMIT_BLOCKED",
        "NOT_IMPLEMENTED",
        "ORDER_REQUEST_TIMEOUT_NOT_SUBMITTED",
        "PREVIEW_BLOCKED",
        "REJECTED",
    }
    if bool(payload.get("accepted")) or status in acknowledged_statuses or (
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


@app.get("/api/account/overview", summary="실계좌 요약")
def account_overview():
    return _ok(_get_web_shell_service().get_account_overview())


@app.post("/api/account/refresh", summary="실계좌 요약 새로고침")
def account_refresh():
    return _ok(_get_web_shell_service().refresh_account_overview())


@app.post("/api/account/session-reset", summary="Reset Kiwoom account helper session")
def account_session_reset():
    return _ok(_get_web_shell_service().reset_account_session())


@app.post("/api/account/show-account-window", summary="계좌 비밀번호 설정창 열기")
def account_show_account_window():
    return _ok(_get_web_shell_service().show_account_window())


@app.post("/api/account/connect", summary="키움 로그인/API 연결")
def account_connect():
    return _ok(_get_web_shell_service().connect_account_api())


@app.post("/api/account/prepare", summary="Prepare Kiwoom account session")
def account_prepare():
    return _ok(_get_web_shell_service().prepare_account_session())


@app.get("/api/autotrade/state", summary="자동매매 상태 요약")
@app.get("/api/autotrade/status", summary="자동매매 상태 요약")
def autotrade_state():
    return _ok(_get_web_shell_service().get_autotrade_state())


@app.get("/api/strategy/health", summary="Strategy engine health")
def strategy_health():
    return _ok(_get_web_shell_service().get_strategy_health())


@app.get("/api/strategy/config", summary="Strategy runtime config")
def strategy_config():
    return _ok(_get_web_shell_service().get_strategy_config())


@app.post("/api/autotrade/mode", summary="자동매매 모드 설정")
def autotrade_mode(body: _AutotradeModeBody):
    try:
        payload = _get_web_shell_service().set_autotrade_mode(mode=body.mode)
    except ValueError as exc:
        raise _err(400, "INVALID_AUTOTRADE_MODE", str(exc))
    except RuntimeError as exc:
        raise _err(409, "AUTOTRADE_MODE_CHANGE_BLOCKED", str(exc))
    return _ok(payload)


@app.post("/api/autotrade/start", summary="자동매매 시작")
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


@app.post("/api/autotrade/refresh-scan", summary="자동매매 후보 스캔만 갱신")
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


@app.post("/api/autotrade/stop", summary="자동매매 중지")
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


@app.get("/api/autotrade/candidates", summary="자동매매 후보 목록")
def autotrade_candidates(
    limit: int = Query(20, ge=1, le=100, description="최대 반환 수"),
):
    rows = _get_web_shell_service().list_autotrade_candidates(limit=limit)
    return _ok(rows, total=len(rows))


@app.get("/api/autotrade/positions", summary="자동매매 보유 포지션 목록")
def autotrade_positions():
    rows = _get_web_shell_service().list_positions(refresh_live=True)
    return _ok(rows, total=len(rows))


@app.get("/api/autotrade/orders", summary="자동매매 주문/체결 이력")
def autotrade_orders(
    limit: int = Query(50, ge=1, le=200, description="최대 반환 수"),
):
    rows = _get_web_shell_service().list_orders(limit=limit)
    return _ok(rows, total=len(rows))


@app.get("/api/autotrade/summary", summary="자동매매 통합 요약")
def autotrade_summary(
    limit: int = Query(10, ge=1, le=50, description="후보/주문 미리보기 개수"),
):
    return _ok(_get_web_shell_service().get_autotrade_summary(limit=limit))


# ════════════════════════════════════════════════════════════════════════════
# 루트 / 헬스체크
# ════════════════════════════════════════════════════════════════════════════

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
    raise _err(404, "ASSET_NOT_FOUND", f"{asset_path}을 찾을 수 없습니다.")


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
    raise _err(404, "MANIFEST_NOT_FOUND", "manifest.webmanifest 파일을 찾을 수 없습니다.")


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
    raise _err(404, "SERVICE_WORKER_NOT_FOUND", "sw.js 파일을 찾을 수 없습니다.")


@app.get("/health", summary="헬스체크")
def health():
    snap = load_snapshot_json(DEFAULT_SNAPSHOT_PATH)
    snapshot_age_minutes = _age_minutes_from_iso(snap.scanned_at if snap else None)
    snapshot_stale = bool(snapshot_age_minutes is None or snapshot_age_minutes > 180.0) if snap else True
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
    """경로 디버깅"""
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
        raise _err(404, "NOT_FOUND", "요청한 경로를 찾을 수 없습니다.")
    _ensure_frontend_ready()
    if _is_legacy_static_path(frontend_path):
        raise _err(404, "LEGACY_STATIC_DISABLED", f"{frontend_path} route is disabled.")
    target = _resolve_static_file(_WEB_ROOT, frontend_path)
    if target is not None:
        headers = _ASSET_CACHE_HEADERS if frontend_path.startswith("assets/") else _SHELL_CACHE_HEADERS
        return _file_response(target, headers=headers)
    if Path(frontend_path).suffix:
        raise _err(404, "STATIC_NOT_FOUND", f"{frontend_path}을 찾을 수 없습니다.")
    return _file_response(_INDEX_HTML, headers=_SHELL_CACHE_HEADERS)


# ════════════════════════════════════════════════════════════════════════════
# Entry‑point 직접 실행 지원
# ════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    try:
        import uvicorn
    except ImportError:
        raise SystemExit("uvicorn 이 설치되어 있지 않습니다. pip install uvicorn")
    uvicorn.run(app, host="127.0.0.1", port=8000)
