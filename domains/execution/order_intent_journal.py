from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_KST = timezone(timedelta(hours=9))
TERMINAL_STATUSES = {"ACCEPTED", "REJECTED", "FILLED", "CANCELLED", "EXPIRED"}
RETRY_BLOCKED_STATUSES = {"SUBMITTING", "RECONCILIATION_REQUIRED", "ACCEPTED", "PARTIALLY_FILLED", "FILLED"}
ACTIVE_INTENT_STATUSES = RETRY_BLOCKED_STATUSES | {"PREPARED"}


def _now_iso() -> str:
    return datetime.now(_KST).isoformat(timespec="seconds")


def _normalize_code(code: Any) -> str:
    text = str(code or "").strip().upper()
    if text.startswith("A") and len(text) >= 7:
        text = text[1:]
    return text[-6:] if len(text) >= 6 else text


def _normalize_order_side(side: Any) -> str:
    text = str(side or "").strip().upper()
    if text in {"BUY", "B", "CANCEL_BUY", "BUY_CANCEL"}:
        return "BUY"
    if text in {"SELL", "S", "CANCEL_SELL", "SELL_CANCEL"}:
        return "SELL"
    return text


def _normalize_status(status: Any) -> str:
    text = str(status or "").strip().upper()
    if text == "CANCELED":
        return "CANCELLED"
    if text == "DONE":
        return "FILLED"
    return text


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


class OrderIntentJournal:
    def __init__(self, path: str | Path = "cache/gateway_order_intents.json") -> None:
        self.path = Path(path)

    def load(self) -> dict[str, dict[str, Any]]:
        if not self.path.exists():
            return {}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {}
        if not isinstance(payload, dict):
            return {}
        return {str(key): dict(value) for key, value in payload.items() if isinstance(value, dict)}

    def save(self, entries: dict[str, dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(entries, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")

    def get(self, idempotency_key: str) -> dict[str, Any] | None:
        key = str(idempotency_key or "").strip()
        if not key:
            return None
        entry = self.load().get(key)
        return dict(entry) if isinstance(entry, dict) else None

    def active_entries(self) -> list[dict[str, Any]]:
        active: list[dict[str, Any]] = []
        for entry in self.load().values():
            status = str(entry.get("status") or "").upper()
            if status in ACTIVE_INTENT_STATUSES:
                active.append(dict(entry))
        return active

    def prepare(self, *, idempotency_key: str, request: dict[str, Any]) -> dict[str, Any]:
        key = str(idempotency_key or "").strip()
        if not key:
            raise ValueError("idempotency_key is required")
        entries = self.load()
        existing = entries.get(key)
        if isinstance(existing, dict):
            return dict(existing)
        entry = {
            "idempotency_key": key,
            "request_id": uuid.uuid4().hex,
            "status": "PREPARED",
            "request": dict(request),
            "created_at": _now_iso(),
            "updated_at": _now_iso(),
        }
        entries[key] = entry
        self.save(entries)
        return dict(entry)

    def update(self, idempotency_key: str, **updates: Any) -> dict[str, Any]:
        key = str(idempotency_key or "").strip()
        entries = self.load()
        entry = dict(entries.get(key) or {})
        if not entry:
            raise KeyError(key)
        entry.update(updates)
        entry["updated_at"] = _now_iso()
        entries[key] = entry
        self.save(entries)
        return dict(entry)

    def mark_submitting(self, idempotency_key: str) -> dict[str, Any]:
        return self.update(idempotency_key, status="SUBMITTING")

    def mark_accepted(self, idempotency_key: str, *, broker_response: dict[str, Any]) -> dict[str, Any]:
        return self.update(idempotency_key, status="ACCEPTED", broker_response=dict(broker_response))

    def mark_rejected(self, idempotency_key: str, *, reason: str, broker_response: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.update(idempotency_key, status="REJECTED", reason=reason, broker_response=dict(broker_response or {}))

    def mark_reconciliation_required(self, idempotency_key: str, *, reason: str) -> dict[str, Any]:
        return self.update(idempotency_key, status="RECONCILIATION_REQUIRED", reason=reason)

    def _cancel_request_signature(self, request: dict[str, Any]) -> tuple[str, str, str, str]:
        return (
            str(request.get("account_no") or "").strip(),
            _normalize_code(request.get("code")),
            _normalize_order_side(request.get("side")),
            str(request.get("order_no") or "").strip(),
        )

    def _matching_open_cancel_order(self, request: dict[str, Any], rows: list[dict[str, Any]]) -> bool:
        account_no, code, side, order_no = self._cancel_request_signature(request)
        if not account_no or not code or side not in {"BUY", "SELL"} or not order_no:
            return False
        for row in rows:
            if not isinstance(row, dict):
                continue
            row_account = str(row.get("account_no") or "").strip()
            row_code = _normalize_code(row.get("code") or row.get("symbol"))
            row_side = _normalize_order_side(row.get("side") or row.get("order_side") or row.get("trade_side"))
            row_order_no = str(row.get("order_no") or "").strip()
            remaining_qty = _safe_int(row.get("remaining_qty", row.get("unfilled_qty", row.get("qty", 0))))
            if row_account and row_account != account_no:
                continue
            if (row_code, row_side, row_order_no) != (code, side, order_no):
                continue
            if remaining_qty > 0:
                return True
        return False

    def _matching_terminal_cancel_status(
        self,
        request: dict[str, Any],
        rows: list[dict[str, Any]],
        *,
        source: str,
    ) -> tuple[str, str] | None:
        account_no, code, side, order_no = self._cancel_request_signature(request)
        if not account_no or not code or side not in {"BUY", "SELL"} or not order_no:
            return None
        for row in rows:
            if not isinstance(row, dict):
                continue
            row_account = str(row.get("account_no") or "").strip()
            row_code = _normalize_code(row.get("code") or row.get("symbol"))
            row_side = _normalize_order_side(row.get("side") or row.get("order_side") or row.get("trade_side"))
            row_order_no = str(row.get("order_no") or "").strip()
            if row_account and row_account != account_no:
                continue
            if (row_code, row_side, row_order_no) != (code, side, order_no):
                continue
            status = _normalize_status(row.get("status") or row.get("order_status") or row.get("state"))
            if status in {"FILLED", "CANCELLED", "REJECTED", "EXPIRED"}:
                return status, source
        return None

    def reconcile_cancel_intent(
        self,
        idempotency_key: str,
        *,
        open_orders: list[dict[str, Any]] | None = None,
        order_history: list[dict[str, Any]] | None = None,
        chejan_events: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        entry = self.get(idempotency_key)
        if not entry:
            raise KeyError(idempotency_key)
        status = _normalize_status(entry.get("status"))
        request = entry.get("request") if isinstance(entry.get("request"), dict) else {}
        if str(request.get("action") or "").strip().lower() != "order_cancel":
            return entry
        if status not in ACTIVE_INTENT_STATUSES:
            return entry
        open_order_rows = [dict(row) for row in list(open_orders or []) if isinstance(row, dict)]
        for rows, source in (
            (list(order_history or []), "order_history"),
            (list(chejan_events or []), "chejan_events"),
        ):
            matched = self._matching_terminal_cancel_status(request, rows, source=source)
            if matched is None:
                continue
            terminal_status, reconciliation_source = matched
            return self.update(
                idempotency_key,
                status=terminal_status,
                reconciliation_source=reconciliation_source,
                reconciled_at=_now_iso(),
            )
        if self._matching_open_cancel_order(request, open_order_rows):
            return entry
        return entry

    def retry_allowed(self, idempotency_key: str) -> bool:
        entry = self.get(idempotency_key)
        if not entry:
            return True
        return str(entry.get("status") or "").upper() not in RETRY_BLOCKED_STATUSES
