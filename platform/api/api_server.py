"""api_server.py — Kiwoom Screener FastAPI 서버

얇은 API 어댑터 레이어.  모든 계산/로직은 기존 서비스 계층에 위임한다.

실행:
    # 프로젝트 루트에서 (venv 활성화 상태)
    uvicorn api_server:app --host 0.0.0.0 --port 8000 --reload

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

import math
import pickle
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Optional

import pandas as pd

# ── FastAPI import ────────────────────────────────────────────────────────
try:
    from fastapi import FastAPI, Query
    from fastapi.responses import FileResponse, JSONResponse
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.staticfiles import StaticFiles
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
from domains.recommendation.application.query_service import (
    get_snapshot_meta,
    get_stock_detail,
    get_top_recommendations,
    search_recommendations,
)
from domains.events.application.watchlist_event_service import (
    CallableSearchProvider,
    GoogleNewsRssProvider,
    SampleSamsungProvider,
    StockEventRequest,
    build_stock_event_payload_from_provider,
    build_watchlist_signal_entries_with_events,
)
from domains.events.infra.event_store import EventStore
from shared.config.presets import FILTER_PRESETS, WEIGHT_PRESETS
from storage.snapshot_store import DEFAULT_SNAPSHOT_PATH, load_snapshot_json
from domains.watchlist.infra.watchlist_store import WatchlistStore

# ── 상수 ────────────────────────────────────────────────────────────────
_KST = timezone(timedelta(hours=9))
_WATCHLIST_PATH = Path("cache/watchlist.json")
_EVENT_CACHE_PATH = Path("cache/event_cache.json")
# 웹 루트 결정: KIWOM에 index.html이 있으면 사용, 아니면 KIWOMWEB 사용
_WEB_ROOT_CHECK = _ROOT / "index.html"
_WEB_ROOT = _ROOT if _WEB_ROOT_CHECK.exists() else _ROOT.parent / "KIWOMWEB"
_INDEX_HTML = _WEB_ROOT / "index.html"

# watchlist 인스턴스 (프로세스 공유)
_watchlist_store = WatchlistStore(_WATCHLIST_PATH)
_event_store = EventStore(_EVENT_CACHE_PATH)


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


def _row_to_dict(row) -> dict:
    """RecommendationRowData dataclass → plain dict (JSON 안전)."""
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
    cache_path = Path("cache/daily") / f"{code}.pkl"
    if not cache_path.is_file():
        return pd.DataFrame()
    try:
        with cache_path.open("rb") as f:
            raw = pickle.load(f)
    except Exception:
        return pd.DataFrame()
    return _normalize_daily_df(raw)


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

@app.get("/api/stocks/{code}", summary="종목 상세 (스냅샷 기반)")
def get_stock(code: str):
    row = get_stock_detail(code.upper())
    if row is None:
        raise _err(404, "NOT_FOUND", "종목을 찾을 수 없습니다.")
    return _ok(_row_to_dict(row))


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
    df = _load_daily_cache_df(code)
    candles = _to_chart_candles(df, period)

    if not candles:
        raise _err(404, "CHART_CACHE_MISSING", f"차트 캐시가 없습니다. cache/daily/{code}.pkl 파일을 확인하세요.")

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

class _WatchlistAddBody(BaseModel):
    code: str
    name: str = ""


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
    })


@app.get("/api/meta/filters", summary="필터 프리셋 & 가중치 프리셋 목록")
def meta_filters():
    weight_list = {
        name: {"rs": w.rs, "pattern": w.pattern, "quality": w.quality}
        for name, w in WEIGHT_PRESETS.items()
    }
    filter_list = {
        name: {
            "patterns": c.patterns,
            "min_pattern_score": c.min_pattern_score,
            "min_rs_score": c.min_rs_score,
            "min_similarity": c.min_similarity,
            "gap20_min": c.gap20_min,
            "gap20_max": c.gap20_max,
            "atr_max": c.atr_max,
        }
        for name, c in FILTER_PRESETS.items()
    }
    snap = load_snapshot_json(DEFAULT_SNAPSHOT_PATH)
    group_keys = sorted({r.group_key for r in snap.items}) if snap else []
    pattern_names = sorted({r.pattern_name for r in snap.items}) if snap else [
        "EARLY_TURN", "TIGHT_BASE", "BREAKOUT_READY", "UP_CHANNEL", "EXTENDED", "WEAK_MIXED", "NONE"
    ]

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
        ],
        "weight_presets": weight_list,
        "filter_presets": filter_list,
    })


# ════════════════════════════════════════════════════════════════════════════
# 루트 / 헬스체크
# ════════════════════════════════════════════════════════════════════════════

@app.get("/", include_in_schema=False)
def root():
    if _INDEX_HTML.is_file():
        return FileResponse(str(_INDEX_HTML))
    return {"service": "Kiwoom Screener API", "version": "2.0.0",
            "docs": "/docs", "status": "ok"}


@app.get("/index.html", include_in_schema=False)
def index_html():
    if _INDEX_HTML.is_file():
        return FileResponse(str(_INDEX_HTML))
    raise _err(404, "FRONTEND_NOT_FOUND", "index.html 파일을 찾을 수 없습니다.")


@app.get("/css/{filename}", include_in_schema=False)
def serve_css(filename: str):
    """정적 CSS 파일 서빙"""
    file_path = _WEB_ROOT / "css" / filename
    if file_path.exists() and file_path.is_file():
        return FileResponse(str(file_path), media_type="text/css")
    raise _err(404, "CSS_NOT_FOUND", f"{filename}을 찾을 수 없습니다.")


@app.get("/js/{filename}", include_in_schema=False)
def serve_js(filename: str):
    """정적 JS 파일 서빙"""
    file_path = _WEB_ROOT / "js" / filename
    if file_path.exists() and file_path.is_file():
        return FileResponse(str(file_path), media_type="text/javascript")
    raise _err(404, "JS_NOT_FOUND", f"{filename}을 찾을 수 없습니다.")


@app.get("/health", summary="헬스체크")
def health():
    snap = load_snapshot_json(DEFAULT_SNAPSHOT_PATH)
    return {
        "ok": True,
        "snapshot_loaded": snap is not None,
        "snapshot_items": len(snap.items) if snap else 0,
        "snapshot_at": snap.scanned_at if snap else None,
        "server_time": datetime.now(_KST).isoformat(timespec="seconds"),
    }


@app.get("/_debug", include_in_schema=False)
def debug():
    """경로 디버깅"""
    return {
        "_ROOT": str(_ROOT),
        "_WEB_ROOT": str(_WEB_ROOT),
        "_INDEX_HTML": str(_INDEX_HTML),
        "_INDEX_HTML.exists()": _INDEX_HTML.exists(),
        "CSS exists": (_WEB_ROOT / "css").exists(),
        "JS exists": (_WEB_ROOT / "js").exists(),
        "main.css exists": (_WEB_ROOT / "css" / "main.css").exists(),
        "api.js exists": (_WEB_ROOT / "js" / "api.js").exists(),
    }


if (_WEB_ROOT / "css").is_dir():
    app.mount("/css", StaticFiles(directory=_WEB_ROOT / "css"), name="css")

if (_WEB_ROOT / "js").is_dir():
    app.mount("/js", StaticFiles(directory=_WEB_ROOT / "js"), name="js")


# ════════════════════════════════════════════════════════════════════════════
# Entry‑point 직접 실행 지원
# ════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    try:
        import uvicorn
    except ImportError:
        raise SystemExit("uvicorn 이 설치되어 있지 않습니다. pip install uvicorn")
    uvicorn.run("api_server:app", host="0.0.0.0", port=8000, reload=True)
