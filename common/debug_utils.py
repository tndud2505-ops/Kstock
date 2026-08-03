from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict

from common.json_safety import make_json_safe


_ERROR_TOKENS = (
    "failed",
    "failure",
    "error",
    "rejected",
    "timeout",
    "invalid",
    "corrupt",
    "abort",
    "mismatch",
)
_WARNING_TOKENS = (
    "blocked",
    "stale",
    "missing",
    "skipped",
    "retry",
    "degraded",
    "overload",
    "partial",
    "empty",
)
_DURABLE_EVENT_TOKENS = (
    "order_actions",
    "submitted",
    "accepted",
    "filled",
    "cancelled",
    "canceled",
    "started",
    "finished",
    "stopped",
    "paused",
    "resumed",
    "toggled",
    "activated",
    "deactivated",
    "configured",
    "armed",
    "released",
    "brake",
    "recovered",
)
_SAMPLED_EVENTS = {
    ("autotrade_loop", "cycle_ok"),
    ("autotrade_decision", "cycle_summary"),
}
_SECRET_KEY_TOKENS = (
    "password",
    "secret",
    "access_token",
    "refresh_token",
    "authorization",
    "account_no",
    "account_hint",
    "resolved_account",
)
_MAX_STRING_LENGTH = 500
_MAX_LIST_ITEMS = 20
_MAX_DICT_ITEMS = 50
_MAX_EVENT_BYTES_DEFAULT = 8 * 1024
_MAX_DAILY_BYTES_DEFAULT = 10 * 1024 * 1024
_RETENTION_DAYS_DEFAULT = 14
_SAMPLE_SECONDS_DEFAULT = 600

_sample_buckets: dict[tuple[str, str, str], int] = {}
_pruned_days: set[tuple[str, str]] = set()


def _runtime_event_root() -> Path:
    configured = str(os.environ.get("KSTOCK_RUNTIME_EVENT_DIR") or "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    return Path(__file__).resolve().parent.parent / "cache" / "runtime-events"


def _positive_int_env(name: str, fallback: int) -> int:
    try:
        value = int(str(os.environ.get(name) or fallback))
    except (TypeError, ValueError):
        return fallback
    return max(1, value)


def _severity(event: str, payload: dict[str, Any]) -> str:
    explicit = str(payload.get("severity") or payload.get("level") or "").strip().upper()
    if explicit in {"ERROR", "WARN", "WARNING", "INFO"}:
        return "WARN" if explicit == "WARNING" else explicit
    normalized = event.lower()
    if any(token in normalized for token in _ERROR_TOKENS):
        return "ERROR"
    if any(token in normalized for token in _WARNING_TOKENS):
        return "WARN"
    return "INFO"


def _redact_and_bound(value: Any, *, depth: int = 0) -> Any:
    if depth >= 6:
        return "[MAX_DEPTH]"
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        items = list(value.items())
        for key, item in items[:_MAX_DICT_ITEMS]:
            key_text = str(key)
            normalized_key = key_text.lower()
            if any(token in normalized_key for token in _SECRET_KEY_TOKENS):
                result[key_text] = "[REDACTED]"
            else:
                result[key_text] = _redact_and_bound(item, depth=depth + 1)
        if len(items) > _MAX_DICT_ITEMS:
            result["_truncated_keys"] = len(items) - _MAX_DICT_ITEMS
        return result
    if isinstance(value, (list, tuple, set)):
        items = list(value)
        result = [_redact_and_bound(item, depth=depth + 1) for item in items[:_MAX_LIST_ITEMS]]
        if len(items) > _MAX_LIST_ITEMS:
            result.append({"_truncated_items": len(items) - _MAX_LIST_ITEMS})
        return result
    if isinstance(value, str) and len(value) > _MAX_STRING_LENGTH:
        return value[:_MAX_STRING_LENGTH] + "...[TRUNCATED]"
    return value


def _should_store(module_name: str, event: str, severity: str, now: datetime) -> bool:
    if severity in {"ERROR", "WARN"}:
        return True
    normalized_event = event.lower()
    if any(token in normalized_event for token in _DURABLE_EVENT_TOKENS):
        return True
    sample_key = (module_name, event)
    if sample_key not in _SAMPLED_EVENTS:
        return False
    sample_seconds = _positive_int_env("KSTOCK_RUNTIME_EVENT_SAMPLE_SECONDS", _SAMPLE_SECONDS_DEFAULT)
    bucket = int(now.timestamp()) // sample_seconds
    root_key = str(_runtime_event_root())
    state_key = (root_key, module_name, event)
    if _sample_buckets.get(state_key) == bucket:
        return False
    _sample_buckets[state_key] = bucket
    return True


def _prune_old_event_files(root: Path, now: datetime) -> None:
    day_key = (str(root), now.date().isoformat())
    if day_key in _pruned_days:
        return
    _pruned_days.add(day_key)
    retention_days = _positive_int_env("KSTOCK_RUNTIME_EVENT_RETENTION_DAYS", _RETENTION_DAYS_DEFAULT)
    cutoff = now - timedelta(days=retention_days)
    for path in root.glob("*.jsonl"):
        try:
            modified = datetime.fromtimestamp(path.stat().st_mtime, tz=now.tzinfo)
            if modified < cutoff:
                path.unlink()
        except OSError:
            continue


def _bounded_record(record: dict[str, Any], max_event_bytes: int) -> dict[str, Any]:
    encoded = json.dumps(record, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) <= max_event_bytes:
        return record
    payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
    compact_payload = {
        key: payload.get(key)
        for key in (
            "code",
            "status",
            "reason",
            "error",
            "candidate_count",
            "actionable_count",
            "buy_actions",
            "sell_actions",
        )
        if key in payload
    }
    compact_payload["payload_truncated"] = True
    compact_payload["original_record_bytes"] = len(encoded)
    return {**record, "payload": compact_payload}


def append_runtime_event(module_name: str, event: str, payload: Dict[str, Any] | None = None) -> None:
    try:
        now = datetime.now().astimezone()
        safe_payload = make_json_safe(payload or {})
        bounded_payload = _redact_and_bound(safe_payload)
        if not isinstance(bounded_payload, dict):
            bounded_payload = {"value": bounded_payload}
        severity = _severity(str(event or "unknown"), bounded_payload)
        module_text = str(module_name or "runtime")[:80]
        event_text = str(event or "unknown")[:120]
        if not _should_store(module_text, event_text, severity, now):
            return

        root = _runtime_event_root()
        root.mkdir(parents=True, exist_ok=True)
        _prune_old_event_files(root, now)
        path = root / f"{now.date().isoformat()}.jsonl"
        max_daily_bytes = _positive_int_env("KSTOCK_RUNTIME_EVENT_MAX_DAILY_BYTES", _MAX_DAILY_BYTES_DEFAULT)
        if path.exists() and path.stat().st_size >= max_daily_bytes:
            if severity == "INFO":
                return
            path = root / f"{now.date().isoformat()}.critical.jsonl"
            if path.exists() and path.stat().st_size >= max_daily_bytes:
                return
        record = {
            "ts": now.isoformat(timespec="seconds"),
            "module": module_text,
            "event": event_text,
            "severity": severity,
            "payload": bounded_payload,
        }
        max_event_bytes = _positive_int_env("KSTOCK_RUNTIME_EVENT_MAX_BYTES", _MAX_EVENT_BYTES_DEFAULT)
        record = _bounded_record(record, max_event_bytes)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
    except Exception:
        # Debug evidence must never interrupt trading, collection, or recovery.
        pass


def append_jsonl_debug(module_name: str, event: str, payload: Dict[str, Any] | None = None) -> None:
    """Compatibility wrapper for callers while the legacy per-module JSONL format is retired."""

    append_runtime_event(module_name, event, payload)
