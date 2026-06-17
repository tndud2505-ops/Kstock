from __future__ import annotations

import importlib.util
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from shared.testing.market_context_review import MarketContextSnapshot, build_market_context_snapshot


KST = timezone(timedelta(hours=9))


def _detect_source_availability() -> dict[str, bool]:
    return {
        "pykrx": importlib.util.find_spec("pykrx") is not None,
        "FinanceDataReader": importlib.util.find_spec("FinanceDataReader") is not None,
    }


def _default_pykrx_fetcher(*, reference_date: str) -> list[dict[str, Any]]:
    from pykrx import stock

    results: list[dict[str, Any]] = []
    for market in ("KOSPI", "KOSDAQ"):
        table = stock.get_market_price_change_by_ticker(reference_date, market=market)
        if table is None or getattr(table, "empty", True):
            continue
        if "등락률" not in table.columns:
            continue
        changes = table["등락률"].astype(float)
        results.append(
            {
                "market": market,
                "advancing": int((changes > 0).sum()),
                "declining": int((changes < 0).sum()),
                "unchanged": int((changes == 0).sum()),
                "average_change_pct": float(changes.mean()) if len(changes) else 0.0,
                "source": "pykrx",
            }
        )
    return results


def _extract_fdr_series_row(symbol: str, name: str, frame: Any) -> dict[str, Any] | None:
    if frame is None or getattr(frame, "empty", True):
        return None
    close_col = "Close" if "Close" in frame.columns else "close" if "close" in frame.columns else None
    if close_col is None:
        return None
    close_series = frame[close_col]
    if len(close_series) == 0:
        return None
    close_value = float(close_series.iloc[-1])
    change_pct = None
    if len(close_series) >= 2:
        prev_close = float(close_series.iloc[-2])
        if prev_close != 0:
            change_pct = ((close_value - prev_close) / prev_close) * 100.0
    elif "Change" in frame.columns:
        change_pct = float(frame["Change"].iloc[-1]) * 100.0
    return {
        "symbol": symbol,
        "name": name,
        "close": close_value,
        "change_pct": change_pct,
        "source": "FinanceDataReader",
    }


def _default_fdr_fetcher(*, reference_date: str) -> dict[str, list[dict[str, Any]]]:
    import FinanceDataReader as fdr

    reference_dt = datetime.strptime(reference_date, "%Y%m%d").replace(tzinfo=KST)
    start = (reference_dt - timedelta(days=7)).strftime("%Y-%m-%d")
    end = reference_dt.strftime("%Y-%m-%d")
    series_specs = [
        ("KS11", "KOSPI", "indices"),
        ("KQ11", "KOSDAQ", "indices"),
        ("KS200", "KOSPI200", "indices"),
        ("USD/KRW", "USD/KRW", "fx"),
    ]
    payload: dict[str, list[dict[str, Any]]] = {"indices": [], "fx": []}
    for symbol, name, bucket in series_specs:
        frame = fdr.DataReader(symbol, start, end)
        row = _extract_fdr_series_row(symbol, name, frame)
        if row is not None:
            payload[bucket].append(row)
    return payload


def collect_market_context_snapshot(
    *,
    reference_date: str | None = None,
    source_availability: dict[str, bool] | None = None,
    pykrx_fetcher: Callable[..., list[dict[str, Any]]] | None = None,
    fdr_fetcher: Callable[..., dict[str, list[dict[str, Any]]]] | None = None,
    now_provider: Callable[[], datetime] | None = None,
) -> MarketContextSnapshot:
    now = (now_provider or (lambda: datetime.now(KST)))().astimezone(KST)
    resolved_reference_date = str(reference_date or now.strftime("%Y%m%d"))
    availability = dict(source_availability or _detect_source_availability())

    provider_status: dict[str, str] = {}
    indices: list[dict[str, Any]] = []
    fx: list[dict[str, Any]] = []
    breadth: list[dict[str, Any]] = []

    if availability.get("pykrx", False):
        try:
            breadth.extend(list((pykrx_fetcher or _default_pykrx_fetcher)(reference_date=resolved_reference_date) or []))
            provider_status["pykrx"] = "ok"
        except Exception:
            provider_status["pykrx"] = "error"
    else:
        provider_status["pykrx"] = "missing_optional_dependency"

    if availability.get("FinanceDataReader", False):
        try:
            payload = (fdr_fetcher or _default_fdr_fetcher)(reference_date=resolved_reference_date) or {}
            if isinstance(payload, dict):
                indices.extend(list(payload.get("indices") or []))
                fx.extend(list(payload.get("fx") or []))
            provider_status["FinanceDataReader"] = "ok"
        except Exception:
            provider_status["FinanceDataReader"] = "error"
    else:
        provider_status["FinanceDataReader"] = "missing_optional_dependency"

    return build_market_context_snapshot(
        captured_at=now.isoformat(timespec="seconds"),
        reference_date=resolved_reference_date,
        provider_status=provider_status,
        indices=indices,
        fx=fx,
        breadth=breadth,
    )
