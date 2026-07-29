from __future__ import annotations

import json
import os
import tempfile
import threading
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

_KST = timezone(timedelta(hours=9))
_DEFAULT_EVENT_PATH = Path("cache/event_cache.json")


class EventStore:
    def __init__(self, path: str | Path = _DEFAULT_EVENT_PATH):
        self._path = Path(path)
        self._cache: dict[str, Any] | None = None
        self._lock = threading.RLock()

    def _load(self) -> dict[str, Any]:
        with self._lock:
            if self._cache is not None:
                return self._cache
            if self._path.is_file():
                try:
                    self._cache = json.loads(self._path.read_text(encoding="utf-8"))
                except Exception:
                    self._cache = {"items": {}}
            else:
                self._cache = {"items": {}}
            return self._cache

    def _save(self) -> None:
        with self._lock:
            store = self._load()
            self._path.parent.mkdir(parents=True, exist_ok=True)
            raw = json.dumps(store, ensure_ascii=False, indent=2)
            fd, tmp = tempfile.mkstemp(dir=str(self._path.parent), suffix=".tmp", prefix=".events_")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(raw)
                os.replace(tmp, str(self._path))
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise

    def get(self, code: str, max_age_minutes: int = 30) -> dict[str, Any] | None:
        with self._lock:
            item = self._load().get("items", {}).get(code.upper())
            if not item:
                return None
            ts = item.get("cached_at")
            if not ts:
                return None
            try:
                cached_at = datetime.fromisoformat(ts)
            except Exception:
                return None
            if (datetime.now(_KST) - cached_at).total_seconds() > max_age_minutes * 60:
                return None
            return item.get("payload")

    def set(self, code: str, payload: dict[str, Any]) -> None:
        with self._lock:
            store = self._load()
            store.setdefault("items", {})[code.upper()] = {
                "cached_at": datetime.now(_KST).isoformat(timespec="seconds"),
                "payload": payload,
            }
            self._save()
