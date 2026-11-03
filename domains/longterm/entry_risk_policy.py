"""Approved long-term BUY run-up hold and independent conditional loss exit."""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from domains.longterm.execution_policy_domain import current_holding_qty, is_longterm_owned
from scripts.market_data_lifecycle import parse_closed_dates

ENTRY_RISK_POLICY = "longterm-runup-63-30-21-20-loss-exit-15-v1"
ADJUSTED_DAILY_BASIS = "kiwoom:ka10081:adjusted:1:KRX"
# A daily bar fetched within this margin after the close may not hold the
# closing auction result yet; treat it as provisional.
FINAL_DAILY_BAR_SETTLE = timedelta(minutes=10)
NOT_FINAL_SOURCE_BAR = "source_session_bar_not_final"


def session_date(value: Any) -> str:
    text = str(value or "")[:10].replace("-", "")
    if len(text) != 8 or not text.isdigit():
        return ""
    try:
        return date(int(text[:4]), int(text[4:6]), int(text[6:])).isoformat()
    except ValueError:
        return ""


def positive(value: Any) -> float | None:
    try:
        number = float(value)
        return number if not isinstance(value, bool) and math.isfinite(number) and number > 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def final_session_close(frame: Any, source_session_date: Any) -> float | None:
    """Close of a completed session, only when it was fetched after that session settled.

    The verified basis range alone also covers a bar captured during the
    session. On October 30 short-term facts saved such intraday captures as
    the anchor (030190: 17,350 vs final 17,320), so later evaluation read the
    difference as a price adjustment and dropped 28 of 35 samples.
    """
    source = session_date(source_session_date)
    attrs = dict(getattr(frame, "attrs", {}) or {})
    first = session_date(attrs.get("basis_verified_from"))
    if (not source or attrs.get("price_basis") != ADJUSTED_DAILY_BASIS or not first
            or not first <= source <= session_date(attrs.get("basis_verified_through"))):
        return None
    try:
        fetched = datetime.fromisoformat(str(attrs.get("basis_fetched_at") or ""))
    except ValueError:
        return None
    if fetched.tzinfo is None:
        return None
    from scripts.market_data_lifecycle import latest_completed_session_date
    if session_date(latest_completed_session_date(fetched - FINAL_DAILY_BAR_SETTLE)) < source:
        return None
    try:
        matches = frame[frame["date"].map(session_date) == source]
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    return positive(matches.iloc[0]["close"]) if len(matches) == 1 else None


def trading_sessions(start: str, end: str) -> list[str]:
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    closed = parse_closed_dates(years=range(first.year, last.year + 1))
    result = []
    while first <= last:
        if first.weekday() < 5 and first.strftime("%Y%m%d") not in closed:
            result.append(first.isoformat())
        first += timedelta(days=1)
    return result


def runup_guard(frame: Any, *, source_session_date: str) -> dict[str, Any]:
    source = session_date(source_session_date)
    result = {"policy_version": ENTRY_RISK_POLICY, "source_session_date": source,
              "state": "unknown", "buy_allowed": False, "return_21d_pct": None,
              "return_63d_pct": None, "reason": "daily_evidence_missing"}
    if frame is None or not hasattr(frame, "columns") or not {"date", "close"}.issubset(frame.columns):
        return result
    basis = dict(getattr(frame, "attrs", {}) or {})
    result["price_basis"] = basis.get("price_basis")
    if basis.get("price_basis") != ADJUSTED_DAILY_BASIS:
        return {**result, "reason": "price_adjustment_basis_unknown"}
    dates = [session_date(value) for value in frame["date"]]
    if not source or any(not value for value in dates) or len(dates) != len(set(dates)):
        return {**result, "reason": "invalid_or_duplicate_session"}
    if dates != sorted(dates):
        return {**result, "reason": "daily_sessions_unordered"}
    if not dates or dates[-1] != source:
        return {**result, "reason": "daily_bar_stale_or_incomplete"}
    if len(dates) < 64:
        return {**result, "reason": "insufficient_64_completed_bars"}
    window_dates = dates[-64:]
    if trading_sessions(window_dates[0], source) != window_dates:
        return {**result, "reason": "missing_trading_session"}
    if (session_date(basis.get("basis_verified_from")) > window_dates[0]
            or not session_date(basis.get("basis_verified_from"))
            or session_date(basis.get("basis_verified_through")) < source):
        return {**result, "reason": "adjustment_basis_coverage_missing"}
    prices = [positive(value) for value in list(frame["close"])[-64:]]
    if any(value is None for value in prices):
        return {**result, "reason": "daily_price_missing_or_invalid"}
    if "volume" in frame.columns:
        volumes = list(frame["volume"])[-64:]
        if any(positive(value) is None for value in volumes):
            return {**result, "reason": "daily_volume_missing_or_suspended"}
    if "price_basis" in frame.columns and any(value != ADJUSTED_DAILY_BASIS for value in list(frame["price_basis"])[-64:]):
        return {**result, "reason": "price_adjustment_basis_mismatch"}
    last, base21, base63 = (Decimal(str(prices[-1])), Decimal(str(prices[-22])), Decimal(str(prices[0])))
    ret21, ret63 = (last / base21 - 1) * 100, (last / base63 - 1) * 100
    blocked = ret21 >= Decimal("20") or ret63 >= Decimal("30")
    return {**result, "state": "hold" if blocked else "pass", "buy_allowed": not blocked,
            "return_21d_pct": float(ret21), "return_63d_pct": float(ret63),
            "reason": "runup_threshold_reached" if blocked else "both_runup_returns_below_threshold",
            "anchor_close": float(last), "base_21d_close": float(base21), "base_63d_close": float(base63),
            "basis_verified_from": basis["basis_verified_from"], "basis_verified_through": basis["basis_verified_through"]}


def load_runup_guard(cache_root: str | Path, code: str, *, source_session_date: str) -> dict[str, Any]:
    import pandas as pd
    if len(code) != 6 or not code.isdigit():
        return runup_guard(None, source_session_date=source_session_date)
    try:
        frame = pd.read_pickle(Path(cache_root) / f"{code}.pkl")
    except (OSError, ValueError, EOFError, TypeError):
        frame = None
    return runup_guard(frame, source_session_date=source_session_date)


def loss_exit_confirmation(candidate: dict[str, Any], position: dict[str, Any], *,
                           source_session_date: str, current_price: Any = None) -> dict[str, Any]:
    source = session_date(source_session_date)
    decision_valid = bool(source and str(candidate.get("trade_decision") or "").lower() == "exit"
        and session_date(candidate.get("feature_as_of_date")) == source
        and session_date(candidate.get("price_as_of_date")) == source)
    price = positive(current_price if current_price is not None else position.get("current_price"))
    average = positive(position.get("avg_price"))
    ready = bool(decision_valid and is_longterm_owned(position) and current_holding_qty(position) > 0
                 and price is not None and average is not None)
    pnl = ((Decimal(str(price)) / Decimal(str(average)) - 1) * 100) if ready else None
    return {"policy_version": ENTRY_RISK_POLICY, "valid_exit_decision": decision_valid,
            "data_ready": ready, "average_entry_price": average, "current_price": price,
            "current_qty": current_holding_qty(position), "pnl_pct": float(pnl) if pnl is not None else None,
            "loss_exit_confirmed": bool(pnl is not None and pnl <= Decimal("-15"))}
