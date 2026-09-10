from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable

from scripts.market_data_lifecycle import parse_closed_dates


KST = timezone(timedelta(hours=9))
_WORKING_BUY_STATUSES = {"ACCEPTED", "PARTIAL", "PENDING", "SUBMITTED", "WORKING"}
_RELEASED_BUY_STATUSES = {
    "CANCELED",
    "CANCELLED",
    "ERROR",
    "FAILED",
    "IDEMPOTENCY_KEY_CONFLICT",
    "LIVE_SUBMIT_BLOCKED",
    "NOT_IMPLEMENTED",
    "ORDER_REQUEST_TIMEOUT_NOT_SUBMITTED",
    "PREVIEW_BLOCKED",
    "PREVIEW_OK",
    "REJECTED",
    "ORDER_NOT_AUTHORIZED",
    "RISK_BLOCKED",
    "BLOCKED",
}


def _number(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _quantity(value: Any) -> int:
    parsed = _number(value)
    return max(0, int(abs(parsed or 0.0)))


def _session_date_from(row: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        text = str(row.get(key) or "").strip()
        if text:
            try:
                parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
            except ValueError:
                return text[:10]
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=KST)
            return parsed.astimezone(KST).date().isoformat()
    return ""


def _submitted_session_date(row: dict[str, Any]) -> str:
    return _session_date_from(row, ("ts", "created_at", "submitted_at"))


def _filled_session_date(row: dict[str, Any]) -> str:
    return _session_date_from(row, ("filled_at", "execution_at", "last_fill_at"))


def _price(row: dict[str, Any], *keys: str) -> float:
    for key in keys:
        parsed = _number(row.get(key))
        if parsed is not None and parsed > 0.0:
            return parsed
    return 0.0


def _strategy_scope(row: dict[str, Any]) -> str:
    metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    for value in (row.get("strategy_scope"), metadata.get("strategy_scope")):
        explicit = str(value or "").strip().lower()
        if explicit:
            return explicit
    # Historical ExecutionService BUY rows predate the persisted scope field.
    # Their exact engine-owned reason identifies the short-term lane. Count
    # fills/reservations at read time; never rewrite broker receipts or guess
    # the lane of unrelated/manual orders.
    if (
        str(row.get("action") or row.get("side") or "").strip().upper() == "BUY"
        and str(row.get("reason") or "").strip().lower() == "rule_engine_buy"
    ):
        return "shortterm"
    return ""


def _recent_business_session_dates(
    *,
    now: datetime,
    sessions: int,
) -> set[str]:
    remaining = max(1, int(sessions))
    cursor: date = now.astimezone(KST).date()
    closed_dates = parse_closed_dates(
        years=(cursor.year - 1, cursor.year, cursor.year + 1)
    )
    result: set[str] = set()
    while len(result) < remaining:
        if cursor.weekday() < 5 and cursor.strftime("%Y%m%d") not in closed_dates:
            result.add(cursor.isoformat())
        cursor -= timedelta(days=1)
    return result


def buy_budget_usage_for_recent_sessions(
    rows: Iterable[dict[str, Any]],
    *,
    sessions: int = 1,
    now: datetime | None = None,
    strategy_scope: str | None = None,
) -> dict[str, float]:
    """Return committed BUY notional for recent KST weekday sessions.

    A strategy scope filters only the lane usage. Omitting it returns total
    account usage across short-term, long-term, and unscoped orders.
    """

    current = now or datetime.now(KST)
    if current.tzinfo is None:
        current = current.replace(tzinfo=KST)
    session_dates = _recent_business_session_dates(
        now=current,
        sessions=sessions,
    )
    normalized_scope = str(strategy_scope or "").strip().lower()
    filled_total = 0.0
    reserved_total = 0.0
    for row in rows:
        if not isinstance(row, dict):
            continue
        if normalized_scope and _strategy_scope(row) != normalized_scope:
            continue
        if str(row.get("action") or row.get("side") or "").strip().upper() != "BUY":
            continue

        status = str(row.get("status") or row.get("normalized_status") or "").strip().upper()
        requested_qty = _quantity(row.get("qty") or row.get("order_qty"))
        filled_qty = _quantity(row.get("filled_qty") or row.get("filled_qty_total"))
        fill_price = _price(row, "fill_price", "price", "submitted_price")
        submitted_price = _price(row, "submitted_price", "price", "fill_price")

        fill_session = _filled_session_date(row) or _submitted_session_date(row)
        submit_session = _submitted_session_date(row)
        if filled_qty > 0 and fill_session in session_dates:
            filled_total += float(filled_qty) * fill_price

        working = bool(row.get("fill_pending")) or status in _WORKING_BUY_STATUSES
        if working and submit_session in session_dates:
            remaining_raw = row.get("remaining_qty")
            remaining_qty = (
                _quantity(remaining_raw)
                if remaining_raw not in (None, "")
                else max(0, requested_qty - filled_qty)
            )
            reserved_total += float(remaining_qty) * submitted_price
            continue

        if status in _RELEASED_BUY_STATUSES:
            continue
        if filled_qty <= 0 and requested_qty > 0 and submit_session in session_dates:
            reserved_total += float(requested_qty) * submitted_price

    filled = round(max(0.0, filled_total), 4)
    reserved = round(max(0.0, reserved_total), 4)
    return {
        "filled_krw": filled,
        "reserved_krw": reserved,
        "committed_krw": round(filled + reserved, 4),
    }


def _recycled_sell_notional_for_recent_sessions(
    rows: Iterable[dict[str, Any]],
    *,
    sessions: int,
    now: datetime,
    strategy_scope: str | None = None,
) -> float:
    """Return completed SELL proceeds reusable after their KST session closes."""

    session_dates = _recent_business_session_dates(now=now, sessions=sessions)
    current_session = now.astimezone(KST).date().isoformat()
    normalized_scope = str(strategy_scope or "").strip().lower()
    recycled_total = 0.0
    for row in rows:
        if not isinstance(row, dict):
            continue
        fill_session = _filled_session_date(row)
        if not fill_session or fill_session not in session_dates or fill_session >= current_session:
            continue
        if normalized_scope and _strategy_scope(row) != normalized_scope:
            continue
        if str(row.get("action") or row.get("side") or "").strip().upper() != "SELL":
            continue

        status = str(row.get("status") or row.get("normalized_status") or "").strip().upper()
        filled_qty = _quantity(row.get("filled_qty") or row.get("filled_qty_total"))
        if filled_qty <= 0 and status == "FILLED":
            filled_qty = _quantity(row.get("qty") or row.get("order_qty"))
        fill_price = _price(row, "fill_price", "price", "submitted_price")
        recycled_total += float(filled_qty) * fill_price

    return round(max(0.0, recycled_total), 4)


def daily_buy_budget_usage_today(
    rows: Iterable[dict[str, Any]],
    *,
    now: datetime | None = None,
    strategy_scope: str | None = None,
) -> dict[str, float]:
    return buy_budget_usage_for_recent_sessions(
        rows,
        sessions=1,
        now=now,
        strategy_scope=strategy_scope,
    )


def committed_buy_notional_today(
    rows: Iterable[dict[str, Any]],
    *,
    now: datetime | None = None,
    strategy_scope: str | None = None,
) -> float:
    return daily_buy_budget_usage_today(
        rows,
        now=now,
        strategy_scope=strategy_scope,
    )["committed_krw"]


def shared_buy_budget_limits(
    rows: Iterable[dict[str, Any]],
    *,
    daily_cap_krw: float,
    rolling_5_session_cap_krw: float | None = None,
    rolling_20_session_cap_krw: float | None = None,
    now: datetime | None = None,
    strategy_scope: str | None = None,
    strategy_share_ratio: float | None = None,
) -> dict[str, Any]:
    """Evaluate gross daily BUY and next-session recyclable rolling caps."""

    order_rows = [row for row in rows if isinstance(row, dict)]
    current = now or datetime.now(KST)
    if current.tzinfo is None:
        current = current.replace(tzinfo=KST)
    normalized_scope = str(strategy_scope or "").strip().lower()
    parsed_share = _number(strategy_share_ratio)
    lane_enabled = bool(
        normalized_scope
        and parsed_share is not None
    )
    lane_share = (
        max(0.0, min(1.0, float(parsed_share)))
        if lane_enabled
        else None
    )
    cap_specs = (
        ("daily", 1, daily_cap_krw),
        ("rolling_5_session", 5, rolling_5_session_cap_krw),
        ("rolling_20_session", 20, rolling_20_session_cap_krw),
    )
    periods: dict[str, Any] = {}
    effective_remaining: float | None = None
    for name, sessions, raw_cap in cap_specs:
        if raw_cap is None:
            continue
        parsed_cap = _number(raw_cap)
        total_cap = max(0.0, float(parsed_cap or 0.0))
        total_gross_usage = buy_budget_usage_for_recent_sessions(
            order_rows,
            sessions=sessions,
            now=current,
        )["committed_krw"]
        total_recycled = _recycled_sell_notional_for_recent_sessions(
            order_rows,
            sessions=sessions,
            now=current,
        )
        total_usage = max(0.0, total_gross_usage - total_recycled)
        total_remaining = max(0.0, total_cap - total_usage)
        period_remaining = total_remaining
        period: dict[str, Any] = {
            "sessions": sessions,
            "total_cap_krw": round(total_cap, 4),
            "total_gross_buy_committed_krw": round(total_gross_usage, 4),
            "total_recycled_sell_krw": round(total_recycled, 4),
            "total_committed_krw": round(total_usage, 4),
            "total_remaining_krw": round(total_remaining, 4),
        }
        if lane_enabled and lane_share is not None:
            lane_cap = total_cap * lane_share
            lane_gross_usage = buy_budget_usage_for_recent_sessions(
                order_rows,
                sessions=sessions,
                now=current,
                strategy_scope=normalized_scope,
            )["committed_krw"]
            lane_recycled = _recycled_sell_notional_for_recent_sessions(
                order_rows,
                sessions=sessions,
                now=current,
                strategy_scope=normalized_scope,
            )
            lane_usage = max(0.0, lane_gross_usage - lane_recycled)
            lane_remaining = max(0.0, lane_cap - lane_usage)
            period_remaining = min(period_remaining, lane_remaining)
            period.update(
                {
                    "lane_cap_krw": round(lane_cap, 4),
                    "lane_gross_buy_committed_krw": round(lane_gross_usage, 4),
                    "lane_recycled_sell_krw": round(lane_recycled, 4),
                    "lane_committed_krw": round(lane_usage, 4),
                    "lane_remaining_krw": round(lane_remaining, 4),
                }
            )
        period["effective_remaining_krw"] = round(period_remaining, 4)
        periods[name] = period
        effective_remaining = (
            period_remaining
            if effective_remaining is None
            else min(effective_remaining, period_remaining)
        )

    return {
        "policy_version": "shared-buy-turnover-budget-v3",
        "strategy_scope": normalized_scope or "all",
        "strategy_share_ratio": lane_share,
        "periods": periods,
        "effective_remaining_krw": round(
            max(0.0, effective_remaining or 0.0),
            4,
        ),
        "target_is_mandatory": False,
    }


def cap_buy_qty_to_remaining_budget(
    *,
    requested_qty: int,
    price: float,
    remaining_budget_krw: float,
) -> int:
    normalized_qty = max(0, int(requested_qty or 0))
    normalized_price = max(0.0, float(price or 0.0))
    remaining = max(0.0, float(remaining_budget_krw or 0.0))
    if normalized_qty <= 0 or normalized_price <= 0.0 or remaining < normalized_price:
        return 0
    return min(normalized_qty, int(math.floor(remaining / normalized_price)))
