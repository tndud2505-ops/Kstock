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

    def retry_allowed(self, idempotency_key: str) -> bool:
        entry = self.get(idempotency_key)
        if not entry:
            return True
        return str(entry.get("status") or "").upper() not in RETRY_BLOCKED_STATUSES
