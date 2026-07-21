from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


DEFAULT_LONGTERM_RESEARCH_PATH = Path("cache/longterm_research.json")
DEFAULT_LONGTERM_REVIEW_LOG_PATH = Path("cache/longterm_review_log.json")
DEFAULT_LONGTERM_ISSUE_QUEUE_PATH = Path("cache/longterm_issue_queue.json")
DEFAULT_LONGTERM_UNIVERSE_SNAPSHOT_PATH = Path("cache/longterm_universe_snapshot.json")
DEFAULT_LONGTERM_SHARED_GROUPS_PATH = Path("cache/longterm_shared_groups.json")


class LongTermResearchStore:
    def __init__(self, path: str | Path = DEFAULT_LONGTERM_RESEARCH_PATH) -> None:
        self.path = Path(path)

    def load(self) -> dict[str, Any] | None:
        if not self.path.is_file():
            return None
        try:
            with self.path.open("r", encoding="utf-8") as f:
                payload = json.load(f)
            return payload if isinstance(payload, dict) else None
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return None

    def save(self, payload: dict[str, Any]) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        body = json.dumps(payload, ensure_ascii=False, indent=2)
        fd, tmp_path = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp", prefix=".longterm_")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(body)
            os.replace(tmp_path, str(self.path))
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
        return self.path


class LongTermReviewJournal:
    def __init__(self, path: str | Path = DEFAULT_LONGTERM_REVIEW_LOG_PATH) -> None:
        self.path = Path(path)

    def load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {"schema_version": 1, "reviews": []}
        try:
            with self.path.open("r", encoding="utf-8") as f:
                payload = json.load(f)
            if not isinstance(payload, dict):
                return {"schema_version": 1, "reviews": []}
            reviews = payload.get("reviews")
            if not isinstance(reviews, list):
                reviews = []
            return {"schema_version": int(payload.get("schema_version") or 1), "reviews": reviews}
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return {"schema_version": 1, "reviews": []}

    def append(self, entry: dict[str, Any]) -> dict[str, Any]:
        payload = self.load()
        reviews = [item for item in payload.get("reviews", []) if isinstance(item, dict)]
        reviews.insert(0, entry)
        payload = {"schema_version": 1, "reviews": reviews[:120]}
        self.save(payload)
        return payload

    def save(self, payload: dict[str, Any]) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        body = json.dumps(payload, ensure_ascii=False, indent=2)
        fd, tmp_path = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp", prefix=".longterm_reviews_")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(body)
            os.replace(tmp_path, str(self.path))
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
        return self.path


class LongTermIssueQueueStore:
    def __init__(self, path: str | Path = DEFAULT_LONGTERM_ISSUE_QUEUE_PATH) -> None:
        self.path = Path(path)

    def load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {"schema_version": 1, "items": []}
        try:
            with self.path.open("r", encoding="utf-8") as f:
                payload = json.load(f)
            if not isinstance(payload, dict):
                return {"schema_version": 1, "items": []}
            items = payload.get("items")
            if not isinstance(items, list):
                items = []
            normalized = {
                key: value
                for key, value in payload.items()
                if key not in {"schema_version", "items"}
            }
            normalized["schema_version"] = int(payload.get("schema_version") or 1)
            normalized["items"] = [item for item in items if isinstance(item, dict)]
            return normalized
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return {"schema_version": 1, "items": []}

    def save(self, payload: dict[str, Any]) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        body = json.dumps(payload, ensure_ascii=False, indent=2)
        fd, tmp_path = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp", prefix=".longterm_issue_queue_")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(body)
            os.replace(tmp_path, str(self.path))
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
        return self.path


class LongTermUniverseSnapshotStore:
    def __init__(self, path: str | Path = DEFAULT_LONGTERM_UNIVERSE_SNAPSHOT_PATH) -> None:
        self.path = Path(path)

    def load(self) -> dict[str, Any] | None:
        if not self.path.is_file():
            return None
        try:
            with self.path.open("r", encoding="utf-8") as f:
                payload = json.load(f)
            return payload if isinstance(payload, dict) else None
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return None

    def save(self, payload: dict[str, Any]) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        body = json.dumps(payload, ensure_ascii=False, indent=2)
        fd, tmp_path = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp", prefix=".longterm_universe_")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(body)
            os.replace(tmp_path, str(self.path))
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
        return self.path


class LongTermSharedGroupStore:
    def __init__(self, path: str | Path = DEFAULT_LONGTERM_SHARED_GROUPS_PATH) -> None:
        self.path = Path(path)

    def load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {"schema_version": 1, "groups": [], "memberships": [], "issue_mappings": [], "recent_changes": []}
        try:
            with self.path.open("r", encoding="utf-8") as f:
                payload = json.load(f)
            if not isinstance(payload, dict):
                return {"schema_version": 1, "groups": [], "memberships": [], "issue_mappings": [], "recent_changes": []}
            return payload
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return {"schema_version": 1, "groups": [], "memberships": [], "issue_mappings": [], "recent_changes": []}

    def save(self, payload: dict[str, Any]) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        body = json.dumps(payload, ensure_ascii=False, indent=2)
        fd, tmp_path = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp", prefix=".longterm_shared_groups_")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(body)
            os.replace(tmp_path, str(self.path))
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
        return self.path
