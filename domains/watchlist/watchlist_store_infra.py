"""storage.watchlist_store — JSON-based per-user watchlist persistence.

Stores watchlists keyed by user_id in a single JSON file.
Supports add/remove/list operations with atomic save.

Schema:
{
  "schema_version": 1,
  "users": {
    "<user_id>": [
      {"code": "005930", "name": "삼성전자", "added_at": "..."}
    ]
  }
}
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

_KST = timezone(timedelta(hours=9))
_DEFAULT_WATCHLIST_PATH = Path("cache/watchlist.json")
_SCHEMA_VERSION = 1


@dataclass
class WatchlistItem:
    code: str
    name: str
    added_at: str = ""


@dataclass
class _Store:
    schema_version: int = _SCHEMA_VERSION
    users: dict[str, list[WatchlistItem]] = field(default_factory=dict)


class WatchlistStore:
    def __init__(self, path: str | Path = _DEFAULT_WATCHLIST_PATH):
        self._path = Path(path)
        self._store: _Store | None = None

    def _load(self) -> _Store:
        if self._store is not None:
            return self._store
        if self._path.is_file():
            try:
                with open(self._path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                users: dict[str, list[WatchlistItem]] = {}
                for uid, items in data.get("users", {}).items():
                    users[uid] = [
                        WatchlistItem(
                            code=it.get("code", ""),
                            name=it.get("name", ""),
                            added_at=it.get("added_at", ""),
                        )
                        for it in items
                    ]
                self._store = _Store(
                    schema_version=data.get("schema_version", 1),
                    users=users,
                )
            except (json.JSONDecodeError, TypeError, ValueError):
                self._store = _Store()
        else:
            self._store = _Store()
        return self._store

    def _save(self) -> None:
        store = self._load()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "schema_version": store.schema_version,
            "users": {
                uid: [
                    {"code": it.code, "name": it.name, "added_at": it.added_at}
                    for it in items
                ]
                for uid, items in store.users.items()
            },
        }
        raw = json.dumps(payload, ensure_ascii=False, indent=2)
        fd, tmp = tempfile.mkstemp(dir=str(self._path.parent), suffix=".tmp", prefix=".wl_")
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

    def get_watchlist(self, user_id: str) -> list[WatchlistItem]:
        return list(self._load().users.get(user_id, []))

    def add_item(self, user_id: str, code: str, name: str = "") -> bool:
        """Add code to user's watchlist. Returns False if already present."""
        store = self._load()
        items = store.users.setdefault(user_id, [])
        if any(it.code == code for it in items):
            return False
        items.append(WatchlistItem(
            code=code, name=name,
            added_at=datetime.now(_KST).isoformat(timespec="seconds"),
        ))
        self._save()
        return True

    def remove_item(self, user_id: str, code: str) -> bool:
        """Remove code from user's watchlist. Returns False if not found."""
        store = self._load()
        items = store.users.get(user_id, [])
        before = len(items)
        items = [it for it in items if it.code != code]
        if len(items) == before:
            return False
        store.users[user_id] = items
        self._save()
        return True

    def list_users(self) -> list[str]:
        return list(self._load().users.keys())

    def clear_cache(self) -> None:
        """Force reload from disk on next access."""
        self._store = None
