from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

_KST = timezone(timedelta(hours=9))


@dataclass(frozen=True)
class GatewayOrderRequest:
    account_no: str
    code: str
    side: str
    qty: int
    price_type: str = "limit"
    limit_price: float | None = None
    idempotency_key: str = ""
    strategy_ref: str = ""


@dataclass(frozen=True)
class GatewayOrderPreviewResult:
    accepted: bool
    status: str
    blockers: list[str]
    warnings: list[str]
    normalized_request: dict[str, Any]
    reserved_exposure: dict[str, float]
    submitted: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "accepted": self.accepted,
            "status": self.status,
            "blockers": list(self.blockers),
            "warnings": list(self.warnings),
            "normalized_request": dict(self.normalized_request),
            "reserved_exposure": dict(self.reserved_exposure),
            "submitted": self.submitted,
        }


def _normalize_code(code: Any) -> str:
    text = str(code or "").strip().upper()
    if text.startswith("A") and len(text) >= 7:
        text = text[1:]
    return text[-6:] if len(text) >= 6 else text


def _normalize_side(side: Any) -> str:
    text = str(side or "").strip().upper()
    if text in {"BUY", "B"}:
        return "BUY"
    if text in {"SELL", "S"}:
        return "SELL"
    return text


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _parse_snapshot_time(snapshot: dict[str, Any]) -> datetime | None:
    raw = snapshot.get("generated_at") or snapshot.get("snapshot_at") or snapshot.get("last_account_sync_at")
    if not raw:
        return None
    try:
        text = str(raw).strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
    except Exception:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_KST)
    return parsed.astimezone(_KST)


def _is_working_order(row: dict[str, Any]) -> bool:
    status = str(row.get("status") or row.get("order_status") or "").strip().upper()
    if status in {"FILLED", "CANCELLED", "REJECTED", "EXPIRED", "DONE"}:
        return False
    remaining = _safe_int(row.get("remaining_qty", row.get("unfilled_qty", row.get("qty", 0))))
    return remaining > 0 or not status


def _order_side(row: dict[str, Any]) -> str:
    return _normalize_side(row.get("side") or row.get("action") or row.get("order_side") or row.get("trade_side"))


def _order_remaining_qty(row: dict[str, Any]) -> int:
    return _safe_int(row.get("remaining_qty", row.get("unfilled_qty", row.get("qty", 0))))


def _order_price(row: dict[str, Any]) -> float:
    return _safe_float(row.get("price", row.get("limit_price", row.get("order_price", 0.0))))


def _sellable_qty(snapshot: dict[str, Any], code: str) -> int:
    for row in list(snapshot.get("holdings") or []):
        if _normalize_code(row.get("code") or row.get("symbol")) != code:
            continue
        return _safe_int(row.get("sellable_qty", row.get("available_qty", row.get("qty", 0))))
    return 0


def _pending_buy_value(snapshot: dict[str, Any]) -> float:
    total = 0.0
    for row in list(snapshot.get("open_orders") or []):
        if not isinstance(row, dict) or not _is_working_order(row):
            continue
        if _order_side(row) != "BUY":
            continue
        total += _order_remaining_qty(row) * _order_price(row)
    return total


def preview_gateway_order(
    *,
    snapshot: dict[str, Any],
    request: GatewayOrderRequest,
    now: datetime | None = None,
    stale_after_sec: float = 300.0,
    max_order_qty: int | None = None,
    max_order_value: float | None = None,
) -> GatewayOrderPreviewResult:
    current = (now or datetime.now(_KST)).astimezone(_KST)
    normalized = {
        "account_no": str(request.account_no or "").strip(),
        "code": _normalize_code(request.code),
        "side": _normalize_side(request.side),
        "qty": _safe_int(request.qty),
        "price_type": str(request.price_type or "limit").strip().lower(),
        "limit_price": _safe_float(request.limit_price),
        "idempotency_key": str(request.idempotency_key or "").strip(),
        "strategy_ref": str(request.strategy_ref or "").strip(),
    }
    blockers: list[str] = []
    warnings: list[str] = []

    if not normalized["account_no"]:
        blockers.append("account_no is required")
    if normalized["side"] not in {"BUY", "SELL"}:
        blockers.append("side must be BUY or SELL")
    if not normalized["code"]:
        blockers.append("code is required")
    if normalized["qty"] <= 0:
        blockers.append("qty must be positive")
    if not normalized["idempotency_key"]:
        blockers.append("idempotency_key is required before live gateway submit")
    if normalized["price_type"] == "limit" and normalized["limit_price"] <= 0:
        blockers.append("positive limit_price is required for limit preview")
    if not bool(snapshot.get("financial_snapshot_ready")):
        blockers.append("financial snapshot is not ready")

    snapshot_time = _parse_snapshot_time(snapshot)
    if snapshot_time is None:
        blockers.append("gateway snapshot time is missing")
    elif (current - snapshot_time).total_seconds() > float(stale_after_sec):
        blockers.append("gateway snapshot is stale")

    for row in list(snapshot.get("open_orders") or []):
        if not isinstance(row, dict) or not _is_working_order(row):
            continue
        if _normalize_code(row.get("code") or row.get("symbol")) == normalized["code"] and _order_side(row) == normalized["side"]:
            blockers.append("working order already exists")
            break

    requested_value = float(normalized["qty"]) * float(normalized["limit_price"] or 0.0)
    pending_buy_value = _pending_buy_value(snapshot)
    orderable_cash = _safe_float(snapshot.get("orderable_cash", snapshot.get("cash")))
    if normalized["side"] == "BUY" and orderable_cash <= 0:
        blockers.append("orderable cash is unavailable")
    if normalized["side"] == "BUY" and orderable_cash > 0 and pending_buy_value + requested_value > orderable_cash:
        blockers.append("pending buy exposure exceeds orderable cash")
    if normalized["side"] == "SELL":
        sellable = _sellable_qty(snapshot, normalized["code"])
        if normalized["qty"] > sellable:
            blockers.append("sell quantity exceeds broker sellable quantity")
    if max_order_qty is not None and normalized["qty"] > int(max_order_qty):
        blockers.append("order quantity exceeds gateway max quantity")
    if max_order_value is not None and requested_value > float(max_order_value):
        blockers.append("order value exceeds gateway max value")

    return GatewayOrderPreviewResult(
        accepted=not blockers,
        status="PREVIEW_OK" if not blockers else "PREVIEW_BLOCKED",
        blockers=blockers,
        warnings=warnings,
        normalized_request=normalized,
        reserved_exposure={
            "requested_value": requested_value,
            "pending_buy_value": pending_buy_value,
            "total_buy_exposure": pending_buy_value + (requested_value if normalized["side"] == "BUY" else 0.0),
        },
    )
